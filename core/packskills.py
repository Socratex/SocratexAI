#!/usr/bin/env python3
"""Shared install/remove for packs that only link skills into ~/.claude/skills (pack.json key `skills`).

A pack's install.py / remove.py call `main(HERE, argv, remove=...)`. `--plan` (default) prints every change; `--yes` does it.
Skill sources live in packs/<pack>/skills/<skill>. Never touches a link or directory that is not ours. Stdlib only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

TARGET = Path.home() / ".claude" / "skills"


def skills(here: Path) -> list[str]:
    meta = json.loads((here / "pack.json").read_text(encoding="utf-8"))
    return list(meta.get("skills", [])) + list(meta.get("old_skills", []))   # old names: their links still need removing


def is_ours(link: Path, source: Path) -> bool:
    return link.is_symlink() and link.resolve() == source.resolve()


def installed(here: Path) -> bool:
    names = skills(here)
    return bool(names) and all(is_ours(TARGET / n, here / "skills" / n) for n in names)


def main(here: Path, argv: list[str], remove: bool = False) -> int:
    """Install no longer links skills: since phase 4 they are actions of the one `sox` skill (`sox actions list`).
    Remove still deletes links of older installs that point at this pack."""
    names, verb = skills(here), "unlink" if remove else "link"
    if not remove:
        print(f"install ({here.name}): its skills ({', '.join(names)}) are actions of the `sox` skill; nothing is linked into {TARGET}.")
        print("Run `/sox list` to see them; `compile.actions.enabled` in the project config switches them per project.")
        return 0
    print(f"{'remove' if remove else 'install'} plan ({here.name}):")
    for name in names:
        print(f"  {verb} {TARGET / name}" + ("" if remove else f" -> {here / 'skills' / name}"))
    if "--yes" not in argv:
        return 0
    TARGET.mkdir(parents=True, exist_ok=True)
    for name in names:
        link, source = TARGET / name, here / "skills" / name
        if remove:
            if is_ours(link, source):
                link.unlink()
            continue
        if is_ours(link, source):
            continue
        if link.exists() or link.is_symlink():
            print(f"skip {link}: already exists and is not ours", file=sys.stderr)
            return 1
        link.symlink_to(source)
    print("done. Start a new session to see the change." if names else "done.")
    return 0
