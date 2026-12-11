"""In-process shutdown coordination for the backend.

The launcher starts ``run_server.py``, which registers a callback that sets
uvicorn's ``should_exit`` flag.  The token-protected shutdown endpoint uses
that callback, so stopping the application never relies on console control
events (which Windows delivers inconsistently across consoles).
"""

from __future__ import annotations

import threading
from collections.abc import Callable

_lock = threading.Lock()
_callback: Callable[[], None] | None = None


def register_shutdown_callback(callback: Callable[[], None] | None) -> None:
    global _callback
    with _lock:
        _callback = callback


def request_shutdown() -> bool:
    """Ask the registered server to stop. Returns True when handled."""
    with _lock:
        callback = _callback
    if callback is None:
        return False
    try:
        callback()
    except Exception:
        return False
    return True
