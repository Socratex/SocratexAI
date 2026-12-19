#!/usr/bin/env python3
"""Link the account-switch skills into ~/.claude/skills.

    install.py --plan | --yes
Needs the owner's explicit yes (changes agent configuration); `sox pack install` backs up first.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET = Path.home() / ".claude" / "skills"
SKILLS = ("chat-handoff", "chat-import")


def main(argv: list[str]) -> int:
    print("install plan (account-switch):\n  " + "\n  ".join(f"link {TARGET / s} -> {HERE / 'skills' / s}" for s in SKILLS))
    if "--yes" not in argv:
        return 0
    TARGET.mkdir(parents=True, exist_ok=True)
    for name in SKILLS:
        link = TARGET / name
        if link.exists() or link.is_symlink():
            if link.is_symlink() and link.resolve() == (HERE / "skills" / name).resolve():
                continue
            print(f"skip {link}: already exists and is not ours", file=sys.stderr)
            return 1
        link.symlink_to(HERE / "skills" / name)
    print("installed. Start a new session to see the skills.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
