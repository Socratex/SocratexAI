#!/usr/bin/env python3
"""Install the panel stack (side-stack + lot-map). --plan prints, --yes does it; `sox pack install` backs up first."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_stack  # noqa: E402

if __name__ == "__main__":
    if not panel_stack.check():
        print("install plan (panel-stack): already set up, nothing to do")
        sys.exit(0)
    if "--yes" not in sys.argv[1:]:
        print("install plan (panel-stack):\n  build marketplace " + str(panel_stack.MARKET) + " from pinned upstream sources\n  claude plugin install side-stack, lot-map (patched)\n  write " + str(panel_stack.CONFIG))
        sys.exit(0)
    sys.exit(panel_stack.install())
