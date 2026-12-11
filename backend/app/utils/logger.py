"""Central logging setup with rotating file output."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from app.config import get_config

_CONFIGURED = False
_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def setup_logging() -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return

    config = get_config()
    config.ensure_directories()
    root = logging.getLogger()
    root.setLevel(getattr(logging, config.log_level, logging.INFO))
    root.handlers.clear()

    formatter = logging.Formatter(_FORMAT)

    file_handler = RotatingFileHandler(
        config.log_path,
        maxBytes=2_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root.addHandler(console)

    # Chroma/HTTP libraries are noisy at DEBUG and INFO.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("chromadb").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    setup_logging()
    return logging.getLogger(name)
