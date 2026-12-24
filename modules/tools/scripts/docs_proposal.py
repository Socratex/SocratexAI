#!/usr/bin/env python3
"""Write the documentation proposal of a project (`/sox docs-detect`): docs.proposal.json in the project data folder, nothing else.

The agent reads the repo, writes its entries to a JSON file in the scratchpad ({"entries": [{path, title, description, level,
reason}]}) and runs this script. The script checks every entry (paths stay inside the repo, level is on-demand or off, no 'always')
and writes docs.proposal.json. It never touches docs.json: only the configurator, after the owner approves, does that.

Usage:
    docs_proposal.py --project <repo folder> --entries <json file> [--dry-run]
Exit codes: 0 written (or valid with --dry-run), 1 refused (invalid entries, broken docs.json), 2 bad arguments.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SOCRATEX = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOCRATEX / "core"))

import compiler  # noqa: E402
import core  # noqa: E402
import knowledge  # noqa: E402
import projectdocs  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--project", required=True, help="repo folder of the project")
    ap.add_argument("--entries", required=True, help="JSON file with {\"entries\": [...]} or a plain list")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--root", help=argparse.SUPPRESS)          # a SocratexAI checkout other than this one (tests)
    args = ap.parse_args(argv)
    root = Path(args.root) if args.root else None
    repo = Path(args.project).expanduser().resolve()
    if not repo.is_dir():
        print(f"{repo} is not a folder", file=sys.stderr)
        return 2
    try:
        raw = json.loads(Path(args.entries).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {args.entries}: {exc}", file=sys.stderr)
        return 2
    entries = raw.get("entries") if isinstance(raw, dict) else raw
    try:
        data_dir = knowledge.data_dir_quiet(knowledge.project_key(repo, root), root, repo)
        known = projectdocs.load(repo, data_dir) or []
    except (core.ConfigError, projectdocs.DocsError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    if not isinstance(entries, list):
        print("refused: entries must be a list", file=sys.stderr)
        return 1
    entries = [{"description": "", "level": "on-demand", "source": "ai", **e, "source": "ai"} if isinstance(e, dict) else e for e in entries]
    problems = projectdocs.validate(repo, entries, projectdocs.PROPOSAL_KEYS)
    problems += [f"'{e['path']}' matches no file" for e in entries if isinstance(e, dict) and isinstance(e.get("path"), str)
                 and not projectdocs.path_problem(repo, e["path"]) and not projectdocs.files_of(repo, e["path"])]
    if problems:
        print("refused:\n- " + "\n- ".join(problems), file=sys.stderr)
        return 1
    fixed = {k["path"] for k in known if k.get("source") != "scan"}          # a scan entry nobody edited may be replaced
    fresh = [e for e in entries if e["path"] not in fixed]
    target = data_dir / projectdocs.PROPOSAL_NAME
    if not args.dry_run:
        data_dir.mkdir(parents=True, exist_ok=True)
        compiler._atomic_write(target, projectdocs.dump(fresh, projectdocs.PROPOSAL_SCHEMA))
    print(f"{'would write' if args.dry_run else 'wrote'} {len(fresh)} proposed entries to {target}"
          f" ({len(entries) - len(fresh)} already listed, left out)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
