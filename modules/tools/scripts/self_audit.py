#!/usr/bin/env python3
"""Index of rule lines removed from CLAUDE.md / AGENTS.md by the self-audit skill, with counters.

Every removed line is stored verbatim, so the owner can add it back when the model fails again.
Counters per entry: `deleted` (removed again), `restored` (added back), `reworded` (the same rule came back in other words).
A rule that was restored or keeps coming back reworded is evidence it must stay.

Where the index lives follows the project storage mode (`core/knowledge.py`): storage `repo` -> <repo>/.socratex-ai/self-audit.json,
storage `local` (or no project.json) -> local/projects/<key>/self-audit.json.

Usage:
    self_audit.py remove --file CLAUDE.md --text "Always run tests" --reason fixed-by-model
    self_audit.py restore --id a1b2c3
    self_audit.py check --text "Always run the tests"
    self_audit.py list [--json]
    self_audit.py status
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import sys
from pathlib import Path

SOCRATEX = Path(__file__).resolve().parents[3]
INDEX_NAME = "self-audit.json"
REASONS = ("fixed-by-model", "derivable", "duplicate", "stale")
SIMILARITY = 0.85
MAX_NOTE = 240
KEEP_RESTORED = 1   # restored this many times or more: the rule must stay
KEEP_REWORDED = 2   # reworded this many times or more: the rule keeps coming back


def index_path(project: Path | None = None, root: Path | None = None) -> Path:
    """The index file of a project; the folder follows the project storage mode (reuses core/knowledge.py)."""
    base = Path(root) if root else SOCRATEX   # `root` only moves the data (local/projects); the code is always ours
    sys.path.insert(0, str(SOCRATEX / "core"))
    try:
        import knowledge  # noqa: PLC0415
    finally:
        sys.path.remove(str(SOCRATEX / "core"))
    repo = (project or Path.cwd()).resolve()
    key = knowledge.project_key(repo, base)
    return knowledge.data_dir_quiet(key, base, repo) / INDEX_NAME


def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", text.lower()).strip()


def similar(left: str, right: str) -> bool:
    return difflib.SequenceMatcher(None, normalize(left), normalize(right)).ratio() >= SIMILARITY


def entry_id(text: str) -> str:
    return hashlib.sha1(normalize(text).encode()).hexdigest()[:6]


def load(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("entries", [])


def save(path: Path, entries: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"entries": entries}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def find_similar(entries: list[dict], text: str) -> tuple[dict, bool] | None:
    """(entry, same_text) of the first stored entry equal or similar to `text`; same text wins over similar."""
    for entry in entries:
        if normalize(entry["text"]) == normalize(text):
            return entry, True
    for entry in entries:
        if similar(entry["text"], text):
            return entry, False
    return None


def remove(entries: list[dict], file: str, text: str, reason: str, note: str, today: str) -> tuple[dict, str]:
    """Record a removed line. Returns (entry, outcome) with outcome added | deleted-again | reworded."""
    text = text.rstrip("\r\n")
    found = find_similar(entries, text)
    if found:
        entry, same = found
        entry["deleted" if same else "reworded"] += 1
        entry["last"] = today
        if entry["status"] == "restored":
            entry["status"] = "removed"
        return entry, "deleted-again" if same else "reworded"
    entry = {"id": entry_id(text), "text": text, "file": file, "reason": reason,
             "note": " ".join(note.split())[:MAX_NOTE], "deleted": 1, "restored": 0, "reworded": 0,
             "first": today, "last": today, "status": "removed"}
    entries.append(entry)
    return entry, "added"


def restore(entries: list[dict], wanted_id: str, today: str) -> dict | None:
    for entry in entries:
        if entry["id"] == wanted_id:
            entry["restored"] += 1
            entry["last"] = today
            entry["status"] = "restored"
            return entry
    return None


def must_keep(entry: dict) -> bool:
    return entry["restored"] >= KEEP_RESTORED or entry["reworded"] >= KEEP_REWORDED


def counters(entry: dict) -> str:
    return f"deleted {entry['deleted']}, restored {entry['restored']}, reworded {entry['reworded']}"


def status_line(entry: dict) -> str:
    flag = " KEEP this rule: it keeps coming back" if must_keep(entry) else ""
    short = entry["text"] if len(entry["text"]) <= 70 else entry["text"][:67] + "..."
    return f"{entry['id']} [{entry['status']}] {counters(entry)} ({entry['reason']}, {entry['file']}): {short}{flag}"


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Index of rule lines removed by the self-audit skill.")
    parser.add_argument("--project", type=Path, help="Project folder; default is the cwd.")
    parser.add_argument("--root", type=Path, help=argparse.SUPPRESS)  # SocratexAI checkout override, for tests
    sub = parser.add_subparsers(dest="command", required=True)
    p_rm = sub.add_parser("remove", help="Record a removed rule line (verbatim backup).")
    p_rm.add_argument("--file", required=True, help="Source file, relative to the project.")
    p_rm.add_argument("--text", required=True, help="The full removed line, verbatim.")
    p_rm.add_argument("--reason", choices=REASONS, required=True)
    p_rm.add_argument("--note", default="")
    p_re = sub.add_parser("restore", help="Print a stored line so it can be added back; counts the restore.")
    p_re.add_argument("--id", required=True)
    p_ls = sub.add_parser("list", help="All entries.")
    p_ls.add_argument("--json", action="store_true")
    sub.add_parser("status", help="One line per entry.")
    p_ck = sub.add_parser("check", help="Was a similar line removed before?")
    p_ck.add_argument("--text", required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    path = index_path(args.project, args.root)
    entries = load(path)
    today = dt.date.today().isoformat()

    if args.command == "remove":
        entry, outcome = remove(entries, args.file, args.text, args.reason, args.note, today)
        save(path, entries)
        print(f"{outcome} {entry['id']} ({counters(entry)})")
    elif args.command == "restore":
        entry = restore(entries, args.id, today)
        if entry is None:
            print(f"unknown id '{args.id}'", file=sys.stderr)
            return 2
        save(path, entries)
        print(entry["text"])
        print(f"# restored {entry['id']} ({counters(entry)}); add the line back to {entry['file']}", file=sys.stderr)
    elif args.command == "list":
        print(json.dumps(entries, ensure_ascii=False, indent=2) if args.json else "\n".join(status_line(e) for e in entries) or "no removed rules")
    elif args.command == "status":
        print("\n".join(status_line(e) for e in entries) or "no removed rules")
    elif args.command == "check":
        found = find_similar(entries, args.text)
        if not found:
            print("no match")
        else:
            entry = found[0]
            print(f"MATCH {entry['id']} [{entry['status']}] {counters(entry)}" + (" KEEP: it keeps coming back" if must_keep(entry) else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
