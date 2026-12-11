"""Entry point for ``python -m model_manager``."""

from __future__ import annotations

import sys

from model_manager.cli import main

if __name__ == "__main__":
    sys.exit(main())
