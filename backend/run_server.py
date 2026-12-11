"""Production entry point used by the launcher.

Unlike the ``uvicorn`` command line this keeps a reference to the server
object.  The authenticated shutdown endpoint can therefore set
``server.should_exit`` and receive a normal, graceful exit code of zero.

Environment variables (set by the launcher):

``LRA_HOST``      loopback host, default ``127.0.0.1``
``LRA_PORT``      TCP port, default ``8000``
``LRA_LOG_LEVEL`` uvicorn log level, default ``info``
"""

from __future__ import annotations

import os

from uvicorn import Config, Server

from app.runtime_control import register_shutdown_callback


def main() -> int:
    host = os.environ.get("LRA_HOST", "127.0.0.1")
    port = int(os.environ.get("LRA_PORT", "8000") or 8000)
    log_level = os.environ.get("LRA_LOG_LEVEL", "info")

    config = Config(
        "app.main:app",
        host=host,
        port=port,
        log_level=log_level,
        access_log=False,
    )
    server = Server(config)
    register_shutdown_callback(lambda: setattr(server, "should_exit", True))
    try:
        server.run()
    finally:
        register_shutdown_callback(None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
