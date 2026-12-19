#!/usr/bin/env python3
"""Remove the account-switch skill links (the skills stay in the pack).

    remove.py --plan | --yes
"""

from __future__ import annotations

import sys

from install import HERE, SKILLS, TARGET


def main(argv: list[str]) -> int:
    print("remove plan (account-switch):\n  " + "\n  ".join(f"unlink {TARGET / s}" for s in SKILLS))
    if "--yes" not in argv:
        return 0
    for name in SKILLS:
        link = TARGET / name
        if link.is_symlink() and link.resolve() == (HERE / "skills" / name).resolve():
            link.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
