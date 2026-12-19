#!/usr/bin/env python3
"""Per-task progress state files, read by a UI mod that draws one progress row per running task.

One JSON file per task in SOCRATEX_PROGRESS_DIR (default ~/.socratex/progress/). Files whose
`updated` is older than the TTL (SOCRATEX_PROGRESS_TTL_S, default 30 minutes) are stale.

Usage:
    progress.py start --title T --steps "a,b,c" [--project P] [--id ID]   (prints the id)
    progress.py step --id ID [--current LABEL] [--no-advance] [--set-done N]
    progress.py fail --id ID [--reason R]
    progress.py finish --id ID
    progress.py list [--project P] [--json]
    progress.py gc
"""

from __future__ import annotations

import argparse
import json
import os
import random
import string
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_TTL_S = 30 * 60
ID_LENGTH = 6
BAR_WIDTH = 8


def state_dir() -> Path:
    override = os.environ.get("SOCRATEX_PROGRESS_DIR")
    return Path(override) if override else Path.home() / ".socratex" / "progress"


def ttl_s() -> float:
    try:
        return float(os.environ.get("SOCRATEX_PROGRESS_TTL_S", DEFAULT_TTL_S))
    except ValueError:
        return DEFAULT_TTL_S


def _path(task_id: str) -> Path:
    return state_dir() / f"{task_id}.json"


def _write(task: dict) -> None:
    directory = state_dir()
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(task, handle, ensure_ascii=False)
    os.replace(tmp, _path(task["id"]))


def _read(path: Path) -> dict | None:
    """Return the state object, or None for an unreadable or malformed file."""
    try:
        task = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(task, dict) or not isinstance(task.get("updated"), (int, float)):
        return None
    return task


def _load(task_id: str) -> dict:
    task = _read(_path(task_id))
    if task is None:
        raise KeyError(task_id)
    return task


def start_task(title: str, steps: list[str], project: str | None = None, task_id: str | None = None) -> str:
    task_id = task_id or "".join(random.choices(string.ascii_lowercase + string.digits, k=ID_LENGTH))
    _write({
        "id": task_id, "title": title, "project": project or os.path.basename(os.getcwd()),
        "steps": steps, "done": 0, "current": steps[0] if steps else "",
        "status": "running", "updated": time.time(),
    })
    return task_id


def step_task(task_id: str, current: str | None = None, advance: bool = True, set_done: int | None = None) -> dict:
    task = _load(task_id)
    total = len(task["steps"])
    if set_done is not None:
        task["done"] = max(0, min(total, set_done))
    elif advance:
        task["done"] = min(total, task["done"] + 1)
    if current is not None:
        task["current"] = current
    elif advance or set_done is not None:
        task["current"] = task["steps"][task["done"]] if task["done"] < total else ""
    task["updated"] = time.time()
    _write(task)
    return task


def fail_task(task_id: str, reason: str | None = None) -> dict:
    task = _load(task_id)
    task["status"] = "failed"
    if reason:
        task["current"] = reason
    task["updated"] = time.time()
    _write(task)
    return task


def finish_task(task_id: str) -> None:
    _path(task_id).unlink(missing_ok=True)


def gc() -> int:
    """Delete stale and corrupt files; return how many were removed."""
    removed = 0
    for path in state_dir().glob("*.json"):
        task = _read(path)
        if task is None or time.time() - task["updated"] > ttl_s():
            path.unlink(missing_ok=True)
            removed += 1
    return removed


def list_tasks(project: str | None = None) -> list[dict]:
    gc()
    tasks = [t for p in state_dir().glob("*.json") if (t := _read(p)) is not None]
    if project:
        tasks = [t for t in tasks if t.get("project") == project]
    return sorted(tasks, key=lambda t: t["updated"])


def format_row(task: dict) -> str:
    total = max(len(task["steps"]), 1)
    filled = round(BAR_WIDTH * task["done"] / total)
    bar = "#" * filled + "-" * (BAR_WIDTH - filled)
    return f"{task['title']} [{bar}] {task['done']}/{len(task['steps'])} {task['current']}".rstrip()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start")
    p.add_argument("--title", required=True)
    p.add_argument("--steps", required=True, help="comma-separated step names")
    p.add_argument("--project")
    p.add_argument("--id")
    p = sub.add_parser("step")
    p.add_argument("--id", required=True)
    p.add_argument("--current")
    p.add_argument("--no-advance", action="store_true", help="only update the label")
    p.add_argument("--set-done", type=int)
    p = sub.add_parser("fail")
    p.add_argument("--id", required=True)
    p.add_argument("--reason")
    sub.add_parser("finish").add_argument("--id", required=True)
    p = sub.add_parser("list")
    p.add_argument("--project")
    p.add_argument("--json", action="store_true")
    sub.add_parser("gc")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "start":
            steps = [s.strip() for s in args.steps.split(",") if s.strip()]
            print(start_task(args.title, steps, args.project, args.id))
        elif args.cmd == "step":
            step_task(args.id, args.current, not args.no_advance, args.set_done)
        elif args.cmd == "fail":
            fail_task(args.id, args.reason)
        elif args.cmd == "finish":
            finish_task(args.id)
        elif args.cmd == "gc":
            print(gc())
        else:
            tasks = list_tasks(args.project)
            print(json.dumps(tasks, ensure_ascii=False) if args.json else "\n".join(format_row(t) for t in tasks))
    except KeyError:
        print(f"progress: unknown task id '{args.id}'", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
