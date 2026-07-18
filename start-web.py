#!/usr/bin/env python3
"""Start the local SVG2CNC web UI."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.launcher import main

if __name__ == "__main__":
    raise SystemExit(main())
