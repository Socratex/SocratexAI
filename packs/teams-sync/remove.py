#!/usr/bin/env python3
"""Remove the Teams sync service and launcher. The archive under local/teams is kept (delete by hand if wanted).

    remove.py --plan | --yes
"""

from __future__ import annotations

import subprocess
import sys

from install import DESKTOP, UNIT


def main(argv: list[str]) -> int:
    print(f"remove plan (teams-sync):\n  systemctl --user disable --now socratex-teams-sync\n  delete {UNIT}\n  delete {DESKTOP} if present\n  keep local/teams")
    if "--yes" not in argv:
        return 0
    subprocess.run(["systemctl", "--user", "disable", "--now", "socratex-teams-sync"])
    UNIT.unlink(missing_ok=True)
    DESKTOP.unlink(missing_ok=True)
    subprocess.run(["systemctl", "--user", "daemon-reload"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
