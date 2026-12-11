"""One-click launcher for the Local RAG Document Assistant.

Run with ``python -m launcher.start``.  The script:

1. finds/repairs the private Python environment;
2. builds the frontend only when a source checkout needs it;
3. starts Ollama when it is installed (never downloads models);
4. starts uvicorn on a free local port and waits for health;
5. opens the browser and supervises the backend until Ctrl+C/stop.bat.
"""

from __future__ import annotations

import argparse
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

# Allow both ``python -m launcher.start`` and ``python launcher/start.py``.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from launcher import bootstrap, process  # noqa: E402

APP_TITLE = "Local RAG Document Assistant"

# The launcher itself needs the backend package for Ollama lifecycle checks.
if str(bootstrap.backend_dir()) not in sys.path:
    sys.path.insert(0, str(bootstrap.backend_dir()))


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="Local RAG Document Assistant",
        description="Start the local document assistant.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Preferred local port (default: 8000 or LRA_PORT).",
    )
    parser.add_argument(
        "--data-dir",
        type=str,
        default=None,
        help="Persistent data directory (default: LOCALAPPDATA).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open the default browser automatically.",
    )
    parser.add_argument(
        "--no-ollama",
        action="store_true",
        help="Do not try to start Ollama automatically.",
    )
    parser.add_argument(
        "--skip-setup",
        action="store_true",
        help="Skip the Python/frontend bootstrap (advanced).",
    )
    return parser.parse_args(argv)


def _same_python(left: str | Path, right: str | Path) -> bool:
    return os.path.normcase(os.path.realpath(str(left))) == os.path.normcase(
        os.path.realpath(str(right))
    )


def _reexec(python: Path) -> None:
    print(f"Switching to the application environment: {python}")
    sys.stdout.flush()
    sys.stderr.flush()
    # os.execv on Windows mishandles executable paths that contain spaces, so
    # run a child process and forward its exit code instead.
    result = subprocess.run(
        [str(python), "-m", "launcher.start", *sys.argv[1:]],
        cwd=str(bootstrap.APP_ROOT),
    )
    raise SystemExit(result.returncode)


def _already_running_message(
    data_dir: Path, preferred_port: int, *, no_browser: bool = False
) -> None:
    info = process.read_run_info(data_dir)
    port = int(info.get("port") or preferred_port) if info else preferred_port
    deadline = time.monotonic() + 35.0
    while time.monotonic() < deadline:
        info = process.read_run_info(data_dir)
        port = int(info.get("port") or port)
        health = process.fetch_health(port, timeout=5.0)
        if process.is_our_backend(health):
            url = f"http://127.0.0.1:{port}/"
            print(f"The application is already running at {url}")
            if not no_browser:
                process.open_browser(url)
            return
        time.sleep(0.8)
    print(
        "Another launcher is already starting. Wait a moment, then open "
        f"http://127.0.0.1:{port}/ manually."
    )


def _rotate_log(log_path: Path, max_bytes: int = 5 * 1024 * 1024) -> None:
    try:
        if log_path.is_file() and log_path.stat().st_size > max_bytes:
            backup = log_path.with_name(log_path.stem + ".1" + log_path.suffix)
            backup.unlink(missing_ok=True)
            log_path.replace(backup)
    except OSError:
        pass


def _start_ollama() -> None:
    try:
        from app.services.model_manager import (
            ModelManager,
            OllamaError,
        )
    except Exception as exc:  # pragma: no cover - defensive for broken installs
        print(f"Could not load the Ollama manager: {exc}")
        return

    manager = ModelManager()
    if manager.is_server_running():
        print("Ollama is running.")
        return
    if not manager.is_installed():
        print(
            "Ollama is not installed yet. The setup screen will offer the "
            "official installer after you consent."
        )
        return
    print("Starting Ollama locally...")
    try:
        manager.start_server(wait_seconds=30.0)
        print("Ollama is ready.")
    except OllamaError as exc:
        print(f"Ollama could not be started automatically: {exc}")
        print("The setup screen can start it again.")


def _choose_backend_port(preferred: int) -> int:
    health = process.fetch_health(preferred, timeout=5.0)
    if process.is_our_backend(health):
        return preferred
    if process.port_is_free(preferred):
        return preferred
    print(f"Port {preferred} is busy; looking for the next free local port...")
    try:
        return process.choose_port(preferred + 1)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc


def _open_ui(port: int, *, no_browser: bool) -> str:
    url = f"http://127.0.0.1:{int(port)}/"
    print(f"Open {url}")
    if not no_browser and not process.open_browser(url):
        print("The browser could not be opened automatically; use the URL above.")
    return url


def _run(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.data_dir:
        os.environ["LRA_DATA_DIR"] = str(Path(args.data_dir).expanduser().resolve())

    data_dir = bootstrap.data_dir()
    # The launcher imports backend services for the Ollama/model check. Those
    # imports read ``LRA_DATA_DIR``; set it before any such import so logs and
    # index folders are never created under the program installation directory.
    os.environ["LRA_DATA_DIR"] = str(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    logs_dir = bootstrap.logs_dir()
    logs_dir.mkdir(parents=True, exist_ok=True)

    preferred_port = args.port or int(os.environ.get("LRA_PORT", "8000") or 8000)
    if not 1 <= preferred_port <= 65535:
        print("The requested port is invalid.")
        return 2

    print(f"{APP_TITLE} - starting")
    print(f"Data directory: {data_dir}")

    try:
        if not args.skip_setup:
            paths = bootstrap.ensure_environment()
            if not _same_python(paths.python, sys.executable):
                _reexec(paths.python)
            bootstrap.ensure_frontend()
        else:
            if not (bootstrap.frontend_dist() / "index.html").is_file():
                print("Frontend build not found. Remove --skip-setup to build it.")
                return 1
    except bootstrap.BootstrapError as exc:
        print("\nEnvironment setup failed:")
        print(str(exc))
        return 1
    except KeyboardInterrupt:
        print("\nSetup cancelled.")
        return 130

    created, mutex = process.acquire_launcher_mutex()
    if not created:
        _already_running_message(
            data_dir, preferred_port, no_browser=args.no_browser
        )
        return 0

    child: subprocess.Popen | None = None
    log_handle = None
    shutdown_token = ""
    backend_port: int | None = None
    try:
        existing = process.read_run_info(data_dir)
        if existing:
            existing_port = int(existing.get("port") or 0)
            health = process.fetch_health(existing_port, timeout=5.0) if existing_port else None
            if process.is_our_backend(health):
                _open_ui(existing_port, no_browser=args.no_browser)
                return 0
            process.remove_run_info(data_dir, expected_pid=int(existing["pid"]))

        if not args.no_ollama:
            _start_ollama()

        port = _choose_backend_port(preferred_port)
        backend_port = port
        health = process.fetch_health(port, timeout=5.0)
        if process.is_our_backend(health):
            _open_ui(port, no_browser=args.no_browser)
            return 0

        shutdown_token = secrets.token_urlsafe(32)
        log_path = logs_dir / "backend.log"
        _rotate_log(log_path)
        log_handle = open(log_path, "a", encoding="utf-8", buffering=1)
        log_handle.write(
            "\n" + "=" * 78 + "\n"
            + time.strftime("Launcher session %Y-%m-%d %H:%M:%S")
            + f" - port {port}\n"
        )
        log_handle.flush()

        environment = bootstrap.backend_environment(
            port=port, shutdown_token=shutdown_token
        )
        creation_flags = 0
        start_new_session = False
        if os.name == "nt":
            creation_flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            start_new_session = True

        print(f"Starting the backend on port {port}...")
        child = subprocess.Popen(
            [sys.executable, "-m", "run_server"],
            cwd=str(bootstrap.backend_dir()),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            creationflags=creation_flags,
            start_new_session=start_new_session,
        )

        process.write_run_info(
            data_dir,
            {
                "pid": child.pid,
                "port": port,
                "url": f"http://127.0.0.1:{port}/",
                "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "app_root": str(bootstrap.APP_ROOT),
                "data_dir": str(data_dir),
                "python": sys.executable,
                "shutdown_token": shutdown_token,
            },
        )

        print("Waiting for the local server to become ready...")
        health = process.wait_for_backend(port, expected_pid=child.pid, timeout=90.0)
        if not health:
            if child.poll() is not None:
                print(f"The backend exited with code {child.returncode}.")
            else:
                print("The backend did not become ready in time. Stopping it.")
                process.stop_backend(
                    child.pid,
                    port=backend_port,
                    token=shutdown_token,
                    graceful_timeout=8.0,
                )
            tail = process.tail_file(log_path, 30)
            if tail:
                print("\nLast backend log lines:\n" + tail)
            return 1

        status = health.get("status", "unknown")
        print(f"Backend ready (health: {status}).")
        _open_ui(port, no_browser=args.no_browser)
        print("Press Ctrl+C in this window to stop the assistant.")

        try:
            while True:
                try:
                    exit_code = child.wait(timeout=1.0)
                    break
                except subprocess.TimeoutExpired:
                    continue
        except KeyboardInterrupt:
            print("\nStopping the local server...")
            process.stop_backend(
                child.pid,
                port=backend_port,
                token=shutdown_token,
                graceful_timeout=15.0,
            )
            try:
                exit_code = child.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                child.kill()
                exit_code = 1

        if exit_code not in (0, None):
            tail = process.tail_file(log_path, 25)
            print(f"\nThe backend stopped unexpectedly (exit code {exit_code}).")
            if tail:
                print("Last log lines:\n" + tail)
            return int(exit_code or 1)
        print("Backend stopped.")
        return 0
    except OSError as exc:
        print(f"Could not start the local backend: {exc}")
        return 1
    except KeyboardInterrupt:
        if child is not None and child.poll() is None:
            print("\nStopping the local server...")
            process.stop_backend(
                child.pid,
                port=backend_port,
                token=shutdown_token,
                graceful_timeout=12.0,
            )
        return 0
    finally:
        if child is not None:
            process.remove_run_info(data_dir, expected_pid=child.pid)
        if log_handle is not None:
            try:
                log_handle.close()
            except OSError:
                pass
        process.release_launcher_mutex(mutex)


def main(argv: list[str] | None = None) -> int:
    return _run(argv)


if __name__ == "__main__":
    raise SystemExit(main())
