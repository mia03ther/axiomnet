"""One-command terminal walkthrough of AxiomNet (see axiomnet/demo.py for options)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from axiomnet.demo import main

if __name__ == "__main__":
    raise SystemExit(main())
