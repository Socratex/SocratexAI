#!/usr/bin/env python3
"""Update registry: which follow-up actions of a SocratexAI update are done or still pending, per project and per device.

Actions live in defaults/actions.json (ordered, ids never reused). What this device already did is the device-local
ledger state/actions-ledger.json (gitignored), so a new device starts with everything pending. Projects are the
entries of the project registry (core/knowledge.py) plus the pseudo-project SocratexAI (this checkout).

Usage:
    update_actions.py status [--project P] [--brief] [--json]     # read only
    update_actions.py apply [--project P] [--id ID] [--yes] [--dry-run]
    update_actions.py mark --project P --id ID --result ok|skipped
An action with consent:true runs only with --yes; otherwise apply only reports it. A failed action is recorded
and retried on the next apply. Projects whose folder is missing on this device are skipped.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

SOCRATEX = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOCRATEX / "core"))

import advice  # noqa: E402
import knowledge  # noqa: E402
import retired  # noqa: E402

LEDGER_SCHEMA = "socratex-actions-ledger/v1"
SELF_KEY = "SocratexAI"
DONE = ("ok", "skipped")
RUN_TIMEOUT = 300


def actions_file(root: Path) -> Path:
    return root / "defaults" / "actions.json"


def ledger_file(root: Path) -> Path:
    return root / "state" / "actions-ledger.json"


def load_actions(root: Path) -> list[dict]:
    data = json.loads(actions_file(root).read_text(encoding="utf-8"))
    if data.get("schema") != "socratex-actions/v1":
        raise ValueError(f"{actions_file(root)}: schema must be socratex-actions/v1")
    ids = [item["id"] for item in data["actions"]]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{actions_file(root)}: duplicate action id")
    return data["actions"]


def load_ledger(root: Path) -> dict:
    path = ledger_file(root)
    if not path.is_file():
        return {"schema": LEDGER_SCHEMA, "projects": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("projects", {})
    return data


def save_ledger(root: Path, ledger: dict) -> None:
    path = ledger_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def project_list(root: Path) -> list[dict]:
    """[{key, path: Path|None, on_device}]: every registry project plus the SocratexAI checkout."""
    found = [{"key": SELF_KEY, "path": root, "on_device": True}]
    for entry in knowledge.project_entries(root):
        if entry["key"] == SELF_KEY:
            continue
        raw = (entry["data"] or {}).get("path")
        path = Path(raw).expanduser() if raw else None
        found.append({"key": entry["key"], "path": path, "on_device": bool(path and path.is_dir())})
    return found


def find_projects(root: Path, arg: str | None) -> list[dict]:
    projects = project_list(root)
    if not arg:
        return projects
    wanted = Path(arg).expanduser()
    resolved = wanted.resolve() if wanted.is_dir() else None
    return [p for p in projects if p["key"] == arg or (resolved and p["path"] and p["path"].is_dir() and p["path"].resolve() == resolved)]


def state_of(ledger: dict, key: str, action_id: str) -> dict:
    record = ledger["projects"].get(key, {}).get(action_id)
    return {"state": record["result"] if record else "pending", "note": record.get("note", "") if record else ""}


def build_status(root: Path, arg: str | None = None) -> list[dict]:
    actions, ledger = load_actions(root), load_ledger(root)
    rows = []
    for project in find_projects(root, arg):
        rows.append({"key": project["key"], "path": str(project["path"]) if project["path"] else None,
                     "on_device": project["on_device"],
                     "actions": [{"id": a["id"], "consent": a["consent"], **state_of(ledger, project["key"], a["id"])} for a in actions]})
    return rows


def open_ids(row: dict) -> list[str]:
    return [a["id"] for a in row["actions"] if a["state"] not in DONE]


def pending_projects(root: Path, arg: str | None = None) -> list[str]:
    """Keys of projects on this device with at least one action not done."""
    return [row["key"] for row in build_status(root, arg) if row["on_device"] and open_ids(row)]


def brief_line(root: Path) -> str:
    """One line when something is pending, else an empty string (used after a pull)."""
    try:
        count = len(pending_projects(root))
        old = len(retired.scan(root))
    except (OSError, ValueError, KeyError):
        return ""
    parts = ([f"{count} projects have pending actions"] if count else []) + ([f"{old} config files use retired names"] if old else [])
    return ", ".join(parts) + ": run sox updates status" if parts else ""


def migration_lines(root: Path, yes: bool, dry_run: bool) -> list[str]:
    """Retired names go first: an action may need the project config to resolve again."""
    rows = retired.scan(root)
    if rows and yes and not dry_run:
        return retired.apply(rows, root)
    tag = "[dry-run]" if dry_run else "[consent]"
    return [f"{tag} migrate {retired.describe(row)}" + ("" if dry_run else " (needs --yes)") for row in rows]


def context_line(root: Path, arg: str | None) -> str:
    """One line for `sox context` when the given project has pending actions, else an empty string."""
    try:
        rows = [r for r in build_status(root, arg) if r["on_device"] and open_ids(r)]
    except (OSError, ValueError, KeyError):
        return ""
    if len(rows) != 1:
        return ""
    return f"Pending SocratexAI update actions for {rows[0]['key']}: {', '.join(open_ids(rows[0]))} (run sox updates status)"


def expand(argv: list[str], root: Path, project: dict) -> list[str]:
    values = {"python": sys.executable, "root": str(root).replace("\\", "/"), "project": str(project["path"]), "key": project["key"]}
    out = []
    for part in argv:
        for name, value in values.items():
            part = part.replace("{" + name + "}", value)
        out.append(part)
    return out


def run_action(action: dict, root: Path, project: dict) -> tuple[bool, str]:
    """Run one action in the project folder; returns (ok, last output line or error)."""
    try:
        done = subprocess.run(expand(action["run"], root, project), cwd=project["path"], capture_output=True, text=True, timeout=RUN_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"{error.__class__.__name__}: {error}"[:300]
    lines = [line for line in (done.stdout or "").splitlines() + (done.stderr or "").splitlines() if line.strip()]
    tail = (lines[-1] if lines else "")[:300]
    return done.returncode == 0, tail or f"exit {done.returncode}"


def record(ledger: dict, key: str, action_id: str, result: str, note: str) -> None:
    stamp = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    ledger["projects"].setdefault(key, {})[action_id] = {"at": stamp, "result": result, "note": note}


def apply(root: Path, arg: str | None, only_id: str | None, yes: bool, dry_run: bool) -> list[str]:
    actions = load_actions(root)
    if only_id and only_id not in {a["id"] for a in actions}:
        return [f"error: unknown action id {only_id}"]
    ledger = load_ledger(root)
    lines = [] if only_id else migration_lines(root, yes, dry_run)
    for project in find_projects(root, arg):
        if not project["on_device"]:
            lines.append(f"[skip   ] {project['key']}: not on this device")
            continue
        for action in actions:
            if only_id and action["id"] != only_id:
                continue
            if state_of(ledger, project["key"], action["id"])["state"] in DONE:
                continue
            tag = f"{project['key']}: {action['id']}"
            if action["consent"] and not yes:
                lines.append(f"[consent] {tag} needs --yes ({action['title']})")
            elif dry_run:
                lines.append(f"[dry-run] {tag} would run: {' '.join(expand(action['run'], root, project))}")
            else:
                ok, note = run_action(action, root, project)
                record(ledger, project["key"], action["id"], "ok" if ok else "failed", note)
                save_ledger(root, ledger)   # saved per action: a crash later keeps what is done
                lines.append(f"[{'ok     ' if ok else 'failed '}] {tag}: {note}")
    return lines or ["nothing to do"]


def mark(root: Path, arg: str, action_id: str, result: str) -> str:
    if action_id not in {a["id"] for a in load_actions(root)}:
        return f"error: unknown action id {action_id}"
    projects = find_projects(root, arg)
    if len(projects) != 1:
        return f"error: project '{arg}' not found in the registry" if not projects else f"error: '{arg}' is ambiguous"
    ledger = load_ledger(root)
    record(ledger, projects[0]["key"], action_id, result, "marked by hand")
    save_ledger(root, ledger)
    return f"{projects[0]['key']}: {action_id} -> {result}"


def format_status(rows: list[dict]) -> list[str]:
    lines = []
    for row in rows:
        if not row["on_device"]:
            lines.append(f"{row['key']}: not on this device")
            continue
        parts = [f"{a['id']}={a['state']}" for a in row["actions"]]
        lines.append(f"{row['key']}: " + (", ".join(parts) if parts else "no actions"))
        lines += [f"    {a['id']}: {a['note']}" for a in row["actions"] if a["state"] == "failed" and a["note"]]
    return lines


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update registry: follow-up actions per project and device.")
    parser.add_argument("--root", type=Path, default=SOCRATEX, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)
    p_status = sub.add_parser("status", help="Per project: pending, done or failed actions (read only).")
    p_status.add_argument("--project", help="Project key or folder.")
    p_status.add_argument("--brief", action="store_true", help="One line, only when something is pending.")
    p_status.add_argument("--json", action="store_true")
    p_apply = sub.add_parser("apply", help="Run pending actions in order.")
    p_apply.add_argument("--project")
    p_apply.add_argument("--id", help="Only this action.")
    p_apply.add_argument("--yes", action="store_true", help="The owner's yes for actions with consent.")
    p_apply.add_argument("--dry-run", action="store_true")
    p_mark = sub.add_parser("mark", help="Record an action as done by hand.")
    p_mark.add_argument("--project", required=True)
    p_mark.add_argument("--id", required=True)
    p_mark.add_argument("--result", choices=DONE, required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.root
    if args.command == "status":
        if args.brief:
            line = brief_line(root)
            if line:
                print(line)
            return 0
        rows = build_status(root, args.project)
        if args.project and not rows:
            print(f"error: project '{args.project}' not found in the registry", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps({"schema": LEDGER_SCHEMA, "projects": rows}, indent=2, ensure_ascii=False))
        else:
            print("\n".join(format_status(rows) + [f"migration pending: {retired.describe(row)}" for row in retired.scan(root)]))
        return 0
    if args.command == "apply":
        lines = apply(root, args.project, args.id, args.yes, args.dry_run)
        print("\n".join(lines))
        if any(line.startswith("[ok") for line in lines):
            print(advice.CONFIGURE_HINT)
        return 2 if lines[0].startswith("error:") else (1 if any(line.startswith("[failed") for line in lines) else 0)
    line = mark(root, args.project, args.id, args.result)
    print(line)
    return 2 if line.startswith("error:") else 0


if __name__ == "__main__":
    sys.exit(main())
