#!/usr/bin/env python3
"""`sox pack list|show|install|remove|run`: optional packs under packs/<name>/ (zero lines in the always-loaded core).

A pack has pack.json (name, what, when, entry, changes_config), README.md and optional install.py / remove.py that take
--plan (default, prints every change) or --yes (does it). A pack that changes agent configuration or systemd is backed up
first (modules/tools/scripts/backup.py); the agent passes --yes only after the owner's explicit yes in chat. Stdlib only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "packs"
USAGE = "usage: sox pack list | show <name> | install <name> [--yes] | remove <name> [--yes] | run <name> <args...>"


def load(name: str) -> dict:
    path = PACKS / name / "pack.json"
    if not path.is_file():
        raise SystemExit(f"unknown pack: {name} (see: sox pack list)")
    return json.loads(path.read_text(encoding="utf-8"))


def _script(name: str, script: str, flag: str, extra: list[str] | None = None) -> int:
    path = PACKS / name / script
    if not path.is_file():
        print(f"{name}: no {script}")
        return 0
    return subprocess.run([sys.executable, str(path), flag, *(extra or [])], cwd=ROOT, env=os.environ).returncode


def _change(name: str, script: str, rest: list[str]) -> int:
    yes, extra = "--yes" in rest, [a for a in rest[1:] if a != "--yes"]
    meta = load(name)
    rc = _script(name, script, "--plan", extra)
    if rc or not yes:
        if not yes and not rc:
            print("plan only: nothing changed. Get the owner's explicit yes, then run again with --yes")
        return rc
    if meta.get("changes_config"):
        sys.path.insert(0, str(ROOT / "modules" / "tools" / "scripts"))
        import backup

        print(f"backup: {backup.backup()}")
        os.environ["SOX_PACK_BACKED_UP"] = "1"
    return _script(name, script, "--yes", extra)


def main(argv: list[str]) -> int:
    cmd, rest = (argv[0], argv[1:]) if argv else ("", [])
    if cmd == "list":
        import packskills

        for path in sorted(PACKS.glob("*/pack.json")):
            meta = json.loads(path.read_text(encoding="utf-8"))
            mark = "on " if meta.get("skills") and packskills.installed(path.parent) else "-  "
            print(f"{mark}{meta['name']:<16} {meta['when']}")
        return 0
    if cmd in ("show", "install", "remove", "run") and not rest:
        print(USAGE, file=sys.stderr)
        return 2
    if cmd == "show":
        load(rest[0])
        print((PACKS / rest[0] / "README.md").read_text(encoding="utf-8"))
        return _script(rest[0], "install.py", "--plan")
    if cmd in ("install", "remove"):
        return _change(rest[0], "install.py" if cmd == "install" else "remove.py", rest)
    if cmd == "run":
        entry = load(rest[0]).get("entry")
        if not entry:
            print(f"{rest[0]}: pack has no entry command", file=sys.stderr)
            return 2
        return subprocess.run([sys.executable, str(PACKS / rest[0] / entry), *rest[1:]], cwd=ROOT).returncode
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
