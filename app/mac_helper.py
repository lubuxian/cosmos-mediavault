#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

APP_DIR = str(Path(__file__).resolve().parent)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from client_helper import main  # noqa: E402

if __name__ == "__main__":
    main()
