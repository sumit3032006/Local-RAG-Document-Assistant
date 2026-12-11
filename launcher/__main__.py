"""Allow ``python -m launcher`` as a shortcut for the launcher."""

from __future__ import annotations

import sys

from launcher.start import main

if __name__ == "__main__":
    sys.exit(main())
