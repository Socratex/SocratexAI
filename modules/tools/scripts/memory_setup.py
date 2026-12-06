#!/usr/bin/env python3
"""Point a project's agent memory at its per-project folder (defaults/rules/MEMORY.md).

Memory folder: storage repo -> <repo>/.socratex-ai/memory, otherwise -> <SocratexAI>/local/projects/<key>/memory
(the pseudo-project SocratexAI always uses local/projects/SocratexAI/memory). The folder is created and its absolute
path is written as `autoMemoryDirectory` into <repo>/.claude/settings.local.json; every other key is kept, an invalid
JSON file is never touched, and the old file is saved as settings.local.json.pre-memory.bak first. A second run changes
nothing. Files of the old default memory folder (~/.claude/projects/<mangled path>/memory) are only counted, never
copied: the agent has to compact them per MEMORY.md.

Usage:
    memory_setup.py --project <repo folder or key> [--dry-run]
Exit codes: 0 done or unchanged, 1 refused (invalid settings file), 2 bad arguments.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

SOCRATEX = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOCRATEX / "core"))

import core  # noqa: E402
import knowledge  # noqa: E402

SELF_KEY = "SocratexAI"
SETTING = "autoMemoryDirectory"
SETTINGS_REL = Path(".claude") / "settings.local.json"
BACKUP_SUFFIX = ".pre-memory.bak"


class SetupError(Exception):
    """A problem the owner has to see; the script exits with a message instead of guessing."""


def resolve_project(arg: str, root: Path) -> tuple[str, Path]:
    """(key, repo folder) from a repo folder or a registry key."""
    given = Path(arg).expanduser()
    if given.is_dir():
        repo = given.resolve()
        if repo == root.resolve():
            return SELF_KEY, repo
        try:
            return knowledge.project_key(repo, root) or repo.name, repo
        except core.ConfigError as error:
            raise SetupError(str(error)) from error
    if arg == SELF_KEY:
        return SELF_KEY, root.resolve()
    for entry in knowledge.project_entries(root):
        if entry["key"] == arg:
            raw = (entry["data"] or {}).get("path")
            if not raw or not Path(raw).expanduser().is_dir():
                raise SetupError(f"project {arg}: folder not found on this device ({raw})")
            return arg, Path(raw).expanduser().resolve()
    raise SetupError(f"project '{arg}' is neither a folder nor a registry key")


def project_mode(key: str, root: Path) -> str | None:
    """`storage.mode` of the project.json, else the legacy `knowledge.mode`."""
    path = knowledge.projects_dir(root) / key / "project.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return knowledge.storage_mode(data) or (data.get("knowledge") or {}).get("mode")


def memory_dir(key: str, repo: Path, root: Path) -> Path:
    if key == SELF_KEY:
        return knowledge.projects_dir(root) / SELF_KEY / "memory"
    if project_mode(key, root) == "repo":
        return repo / core.STORAGE_DIR / "memory"
    return knowledge.projects_dir(root) / key / "memory"


def mangled_name(path: Path) -> str:
    """Claude Code's project folder name: every non-alphanumeric character becomes '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def old_memory_files(repo: Path, claude_home: Path) -> int:
    folder = claude_home / "projects" / mangled_name(repo) / "memory"
    return sum(1 for item in folder.rglob("*") if item.is_file()) if folder.is_dir() else 0


def update_settings(repo: Path, target: Path, dry_run: bool) -> str:
    """Write the setting; returns 'changed' or 'unchanged'. Raises SetupError for an unreadable settings file."""
    path = repo / SETTINGS_REL
    wanted = str(target).replace("\\", "/")
    data: dict = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise SetupError(f"{path} is not valid JSON ({error}); fix or remove it, nothing was changed") from error
        if not isinstance(data, dict):
            raise SetupError(f"{path} is not a JSON object; nothing was changed")
    if data.get(SETTING) == wanted:
        return "unchanged"
    if dry_run:
        return "changed"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        shutil.copy2(path, path.with_name(path.name + BACKUP_SUFFIX))
    data[SETTING] = wanted
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return "changed"


def setup(arg: str, root: Path, claude_home: Path, dry_run: bool) -> list[str]:
    """Do the work; returns report lines whose last line is the one-line summary used as the action note."""
    key, repo = resolve_project(arg, root)
    target = memory_dir(key, repo, root)
    outcome = update_settings(repo, target, dry_run)
    if not dry_run:
        target.mkdir(parents=True, exist_ok=True)
    old = old_memory_files(repo, claude_home)
    summary = f"{key}: {SETTING} {outcome}" + (" (dry run)" if dry_run else "") + f" -> {str(target).replace(chr(92), '/')}"
    summary += f"; needs compaction: {old} files in the old memory folder" if old else "; old memory folder empty"
    return [f"memory folder: {target}", f"settings file: {repo / SETTINGS_REL}", summary]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Point a project's agent memory at its per-project folder.")
    parser.add_argument("--project", required=True, help="Repo folder or project key.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--root", type=Path, default=SOCRATEX, help=argparse.SUPPRESS)
    parser.add_argument("--claude-home", type=Path, default=Path.home() / ".claude", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        lines = setup(args.project, args.root, args.claude_home, args.dry_run)
    except SetupError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
