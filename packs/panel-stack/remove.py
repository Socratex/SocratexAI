#!/usr/bin/env python3
"""Remove the panel stack. --plan prints, --yes does it."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_stack  # noqa: E402

if __name__ == "__main__":
    if "--yes" not in sys.argv[1:]:
        print("remove plan (panel-stack):\n  claude plugin uninstall side-stack, lot-map\n  delete " + str(panel_stack.MARKET))
        sys.exit(0)
    sys.exit(panel_stack.remove())
