"""Token-protected local shutdown endpoint used by stop.bat.

The server only binds to loopback by default, but any local process could call
an unprotected shutdown route.  The launcher therefore creates a random token
and stores it in the user-only run metadata; the endpoint is disabled entirely
when no token is configured.
"""

from __future__ import annotations

import os
import secrets
import signal
import threading
import time

from fastapi import APIRouter, HTTPException, Request

from app.runtime_control import request_shutdown
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/admin", tags=["system"])

SHUTDOWN_ENV = "LRA_SHUTDOWN_TOKEN"


def trigger_shutdown() -> None:
    """Ask uvicorn to exit gracefully from a daemon thread."""
    def _stop() -> None:
        # Small delay so the HTTP response reaches stop.bat first.
        time.sleep(0.35)
        if request_shutdown():
            return
        # Development fallback when the app was started with plain uvicorn:
        # ask uvicorn's own SIGBREAK/SIGTERM handler to exit. (The launcher
        # uses run_server.py, which provides the direct callback above.)
        try:
            if os.name == "nt":
                signal.raise_signal(signal.SIGBREAK)
            else:
                os.kill(os.getpid(), signal.SIGTERM)
        except OSError:
            logger.warning("Could not signal the backend to shut down", exc_info=True)

    threading.Thread(target=_stop, name="lra-shutdown", daemon=True).start()


@router.post("/shutdown", status_code=202)
def shutdown(request: Request) -> dict[str, str]:
    expected = os.environ.get(SHUTDOWN_ENV, "")
    if not expected:
        raise HTTPException(status_code=404, detail="Not found.")

    provided = request.headers.get("X-Shutdown-Token", "")
    if not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Invalid shutdown token.")

    logger.info("Authorized local shutdown requested")
    trigger_shutdown()
    return {"status": "shutting_down"}
