"""Gracefully stop the Local RAG Document Assistant backend.

The launcher writes a random shutdown token into ``data/run/backend.json``.
This script uses the token-protected HTTP route so it also works when launched
from a different console (where Ctrl+Break cannot reach the server).  A forced
taskkill is only used as a last resort.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_ROOT))
# Avoid writing __pycache__ folders into an installed program directory.
sys.dont_write_bytecode = True

from launcher import bootstrap, process  # noqa: E402


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="stop.py", description="Stop the local assistant backend."
    )
    parser.add_argument("--data-dir", default=None, help="Persistent data directory.")
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Port to probe when no run metadata is available.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Skip the graceful shutdown request.",
    )
    parser.add_argument(
        "--no-pause",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser.parse_args(argv)


def _find_listener_pid(port: int) -> int | None:
    if os.name != "nt":
        return None
    try:
        result = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    suffix = f":{int(port)}"
    for line in (result.stdout or "").splitlines():
        fields = line.split()
        if len(fields) < 5 or fields[0].upper() != "TCP":
            continue
        if fields[3].upper() != "LISTENING":
            continue
        if not (fields[1].endswith(suffix) or fields[1].endswith(suffix + "]") ):
            continue
        try:
            return int(fields[4])
        except ValueError:
            continue
    return None


def _stop(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.data_dir:
        os.environ["LRA_DATA_DIR"] = str(Path(args.data_dir).expanduser().resolve())
    data_dir = bootstrap.data_dir()
    # Keep any future backend/config import in this process on the same data
    # directory instead of the default ``backend/../data`` location.
    os.environ["LRA_DATA_DIR"] = str(data_dir)

    info = process.read_run_info(data_dir)
    port = int(info.get("port") or 0) if info else 0
    if not port:
        port = args.port or int(os.environ.get("LRA_PORT", "8000") or 8000)
    token = str(info.get("shutdown_token") or "") if info else ""
    pid = int(info.get("pid") or 0) if info else 0

    # If run metadata is missing/stale but the app is listening, recover the PID.
    health = process.fetch_health(port, timeout=5.0)
    if process.is_our_backend(health) and not process.is_process_alive(pid):
        recovered = _find_listener_pid(port)
        if recovered:
            pid = recovered

    if not pid or not process.is_process_alive(pid):
        if process.is_our_backend(health):
            print(
                "The backend is running, but the launcher's PID file is missing. "
                "Restart the assistant, then use stop.bat again."
            )
            return 1
        print("The Local RAG Document Assistant is not running.")
        process.remove_run_info(data_dir)
        return 0

    print(f"Stopping the local backend (PID {pid}, port {port})...")
    result = process.stop_backend(
        pid,
        port=port or None,
        token=token or None,
        force=args.force,
        graceful_timeout=18.0,
    )
    if result.get("stopped"):
        process.remove_run_info(data_dir, expected_pid=pid)
        method = result.get("method", "unknown")
        print(f"Stopped gracefully ({method})." if method in {"http", "signal"} else "Stopped.")
        print("Your documents and chat history were left untouched.")
        return 0

    print(
        "The backend could not be stopped. Close the launcher window, then run "
        "stop.bat again or end python.exe in Task Manager."
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    return _stop(argv)


if __name__ == "__main__":
    raise SystemExit(main())
