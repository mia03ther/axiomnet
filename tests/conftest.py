"""Force UTF-8 pytest streams so Lean source can appear in assertion diffs."""

from __future__ import annotations

import sys


def pytest_configure() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue
