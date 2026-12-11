"""Process, port and health helpers shared by the launcher and stop script."""

from __future__ import annotations

import ctypes
import http.client
import json
import os
import signal
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

APP_HEALTH_NAME = "Local RAG Document Assistant"
RUN_INFO_NAME = "backend.json"


def run_info_path(data_dir: Path) -> Path:
    return Path(data_dir) / "run" / RUN_INFO_NAME


def read_run_info(data_dir: Path) -> dict[str, Any] | None:
    path = run_info_path(data_dir)
    try:
        payload = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or not payload.get("pid"):
        return None
    return payload


def write_run_info(data_dir: Path, payload: dict[str, Any]) -> Path:
    path = run_info_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2), "utf-8")
    temporary.replace(path)
    return path


def remove_run_info(data_dir: Path, *, expected_pid: int | None = None) -> None:
    path = run_info_path(data_dir)
    if expected_pid is not None:
        current = read_run_info(data_dir)
        if current and int(current.get("pid") or 0) != int(expected_pid):
            return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def fetch_health(port: int, timeout: float = 6.0) -> dict[str, Any] | None:
    connection = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout)
    try:
        connection.request("GET", "/api/health", headers={"Accept": "application/json"})
        response = connection.getresponse()
        data = response.read(200_000)
        if response.status != 200:
            return None
        payload = json.loads(data.decode("utf-8", "replace"))
        return payload if isinstance(payload, dict) else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        connection.close()


def is_our_backend(payload: dict[str, Any] | None) -> bool:
    if not isinstance(payload, dict):
        return False
    return payload.get("app") == APP_HEALTH_NAME and bool(payload.get("version"))


def wait_for_backend(
    port: int, *, expected_pid: int | None = None, timeout: float = 90.0
) -> dict[str, Any] | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if expected_pid is not None and not is_process_alive(expected_pid):
            return None
        payload = fetch_health(port, timeout=6.0)
        if is_our_backend(payload):
            return payload
        time.sleep(0.6)
    return None


def port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name == "nt":
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except (AttributeError, OSError):
                pass
        try:
            sock.bind(("127.0.0.1", int(port)))
        except OSError:
            return False
    return True


def choose_port(preferred: int, *, attempts: int = 100) -> int:
    for port in range(int(preferred), int(preferred) + max(1, attempts)):
        if port_is_free(port):
            return port
    raise RuntimeError(
        f"No free local port was found between {preferred} and "
        f"{int(preferred) + attempts - 1}."
    )


# ------------------------------------------------------------------ Windows
if os.name == "nt":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _SYNCHRONIZE = 0x00100000
    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _WAIT_OBJECT_0 = 0x00000000

    _kernel32.OpenProcess.argtypes = [
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_ulong,
    ]
    _kernel32.OpenProcess.restype = ctypes.c_void_p
    _kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    _kernel32.CloseHandle.restype = ctypes.c_int
    _kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    _kernel32.WaitForSingleObject.restype = ctypes.c_ulong

    def _open_sync_handle(pid: int) -> int | None:
        handle = _kernel32.OpenProcess(_SYNCHRONIZE, 0, int(pid))
        return int(handle) if handle else None

    def is_process_alive(pid: int) -> bool:
        if not pid or int(pid) <= 0:
            return False
        handle = _open_sync_handle(pid)
        if not handle:
            return False
        try:
            return _kernel32.WaitForSingleObject(handle, 0) != _WAIT_OBJECT_0
        finally:
            _kernel32.CloseHandle(handle)

    def wait_for_exit(pid: int, timeout: float) -> bool:
        handle = _open_sync_handle(pid)
        if not handle:
            return True
        try:
            milliseconds = max(0, int(timeout * 1000))
            return _kernel32.WaitForSingleObject(handle, milliseconds) == _WAIT_OBJECT_0
        finally:
            _kernel32.CloseHandle(handle)

else:
    def is_process_alive(pid: int) -> bool:
        if not pid or int(pid) <= 0:
            return False
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    def wait_for_exit(pid: int, timeout: float) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        while time.monotonic() < deadline:
            if not is_process_alive(pid):
                return True
            time.sleep(0.15)
        return not is_process_alive(pid)


def request_shutdown_http(port: int, token: str, timeout: float = 3.0) -> bool:
    """Call the token-protected local shutdown route (works across consoles)."""
    if not port or not token:
        return False
    connection = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout)
    try:
        connection.request(
            "POST",
            "/api/admin/shutdown",
            body=b"",
            headers={"X-Shutdown-Token": token},
        )
        response = connection.getresponse()
        response.read(4096)
        return response.status in (200, 202)
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def request_graceful_stop(pid: int) -> bool:
    """Ask uvicorn to shut down. Returns False if the signal could not be sent."""
    if not is_process_alive(pid):
        return True
    try:
        if os.name == "nt":
            # The launcher starts uvicorn in its own process group; Python maps
            # CTRL_BREAK_EVENT to SIGBREAK, which uvicorn handles. This only
            # works from the launcher's console, so the HTTP route is preferred.
            os.kill(int(pid), signal.CTRL_BREAK_EVENT)
        else:
            os.kill(int(pid), signal.SIGTERM)
        return True
    except OSError:
        return False


def force_stop(pid: int) -> bool:
    if not is_process_alive(pid):
        return True
    try:
        if os.name == "nt":
            result = subprocess.run(
                ["taskkill", "/PID", str(int(pid)), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            return result.returncode == 0
        os.kill(int(pid), signal.SIGKILL)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def stop_backend(
    pid: int,
    *,
    port: int | None = None,
    token: str | None = None,
    graceful_timeout: float = 15.0,
    force: bool = False,
) -> dict[str, Any]:
    if not is_process_alive(pid):
        return {"stopped": True, "method": "already-stopped"}
    if force:
        stopped = force_stop(pid)
        return {"stopped": stopped, "method": "forced"}

    requested = False
    method = ""
    if port and token and request_shutdown_http(int(port), token):
        requested = True
        method = "http"
    if not requested:
        requested = request_graceful_stop(pid)
        method = "signal"
    if requested and wait_for_exit(pid, graceful_timeout):
        return {"stopped": True, "method": method}
    stopped = force_stop(pid)
    return {
        "stopped": bool(stopped and wait_for_exit(pid, 5.0)),
        "method": "forced-after-timeout" if stopped else "failed",
    }


def acquire_launcher_mutex() -> tuple[bool, Any]:
    """Return (created, handle). Windows named mutex prevents double launch."""
    if os.name != "nt":
        return True, None
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    handle = kernel32.CreateMutexW(
        None, 0, "Local\\LocalRAGDocumentAssistant.Launcher"
    )
    if not handle:
        return True, None
    already_exists = ctypes.get_last_error() == 183
    return (not already_exists), int(handle)


def release_launcher_mutex(handle: Any) -> None:
    if os.name == "nt" and handle:
        try:
            ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(int(handle)))
        except OSError:
            pass


def open_browser(url: str) -> bool:
    try:
        import webbrowser

        return bool(webbrowser.open(url, new=2))
    except Exception:
        return False


def tail_file(path: Path, lines: int = 30) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            content = handle.readlines()
    except OSError:
        return ""
    return "".join(content[-max(1, lines) :]).strip()
