#!/usr/bin/env python3
"""Python 3.9+ UDS sidecar entrypoint delegating to :mod:`virtuoso_agent_daemon`."""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from virtuoso_agent_daemon import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
