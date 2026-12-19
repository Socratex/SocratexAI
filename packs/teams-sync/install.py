#!/usr/bin/env python3
"""Install the Teams sync pack: systemd user service (daemon kept attached, restarts on failure) and the archive folder.

    install.py --plan            print what would change, change nothing (default)
    install.py --yes             write ~/.config/systemd/user/socratex-teams-sync.service, daemon-reload, enable --now
    install.py --yes --desktop   also write the Teams launcher (~/.local/share/applications/Teams.desktop)
Needs the owner's explicit yes (changes systemd user config). Backs up agent config first unless `sox pack install` did.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
UNIT = Path.home() / ".config" / "systemd" / "user" / "socratex-teams-sync.service"
DESKTOP = Path.home() / ".local" / "share" / "applications" / "Teams.desktop"
ARCHIVE = ROOT / "local" / "teams"


def render(template: str) -> str:
    return template.replace("@PYTHON@", sys.executable).replace("@ROOT@", str(ROOT))


def plan(desktop: bool) -> list[str]:
    lines = [f"create folder {ARCHIVE} (0700, outside git)",
             f"write {UNIT} (ExecStart: sox pack run teams-sync run; Restart=always)",
             "systemctl --user daemon-reload && systemctl --user enable --now socratex-teams-sync"]
    if desktop:
        lines.append(f"write {DESKTOP} (launches Teams with the debug port)")
    return lines


def main(argv: list[str]) -> int:
    yes, desktop = "--yes" in argv, "--desktop" in argv
    print("install plan (teams-sync):\n  " + "\n  ".join(plan(desktop)))
    if not yes:
        return 0
    if not os.environ.get("SOX_PACK_BACKED_UP"):
        sys.path.insert(0, str(ROOT / "modules" / "tools" / "scripts"))
        import backup

        print(f"backup: {backup.backup()}")
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    ARCHIVE.chmod(0o700)
    UNIT.parent.mkdir(parents=True, exist_ok=True)
    UNIT.write_text(render((HERE / "service" / "socratex-teams-sync.service").read_text(encoding="utf-8")), encoding="utf-8")
    if desktop:
        DESKTOP.parent.mkdir(parents=True, exist_ok=True)
        DESKTOP.write_text(render((HERE / "service" / "Teams.desktop").read_text(encoding="utf-8")), encoding="utf-8")
    for cmd in (["daemon-reload"], ["enable", "--now", "socratex-teams-sync"]):
        rc = subprocess.run(["systemctl", "--user", *cmd]).returncode
        if rc:
            print(f"systemctl --user {' '.join(cmd)} failed ({rc})", file=sys.stderr)
            return rc
    print("installed. Start Teams with the debug port: sox pack run teams-sync launch (or the launcher), then: sox pack run teams-sync status")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
