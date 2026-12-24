"""Per-row helpers of the configurator: the file behind a row, opening it, the owner's comments and the task made of them.

A row is named by a key `<kind>:<id>` (rule and file rows: `<kind>:<scope>/<id>`). The page only ever sends keys; paths are
resolved here. Comments and tasks live under local/ (outside git), per project. Standard library only."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import actions as action_registry
import extensions

MAX_TEXT = 4000
FILELESS = ("visual", "flow")


def comments_path(base: Path, project: str) -> Path:
    return base / "local" / "comments" / f"{project}.json"


def load(base: Path, project: str) -> dict[str, dict]:
    path = comments_path(base, project)
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("comments", {})


def _store(base: Path, project: str, comments: dict) -> None:
    path = comments_path(base, project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"comments": comments}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def set_comment(base: Path, project: str, key: str, text: str, label: str, file: str) -> dict[str, dict]:
    """Keep one comment per row; an empty text removes it."""
    comments = load(base, project)
    if text.strip():
        comments[key] = {"text": text.strip(), "label": label, "file": file}
    else:
        comments.pop(key, None)
    _store(base, project, comments)
    return comments


def prompt(comments: dict[str, dict], project: str, repo: Path) -> str:
    lines = [f"Project: {project} ({repo})", "Apply each request below to the entry it names.", ""]
    for number, (key, item) in enumerate(comments.items(), 1):
        where = item.get("file") or "no file: a configurator switch"
        lines += [f"{number}. {item.get('label') or key} [{key}]", f"   File: {where}", f"   Request: {item['text']}", ""]
    return "\n".join(lines).rstrip() + "\n"


def save_task(base: Path, project: str, repo: Path) -> Path:
    """Write every comment of the project as one task file and clear them."""
    comments = load(base, project)
    if not comments:
        raise ValueError("there are no comments to save")
    folder = base / "local" / "tasks" / project
    folder.mkdir(parents=True, exist_ok=True)
    stamp, number = time.strftime("%Y%m%d-%H%M%S"), 1
    path = folder / f"{stamp}-configurator.md"
    while path.exists():
        number += 1
        path = folder / f"{stamp}-configurator-{number}.md"
    head = (f"---\ntype: task\ntitle: Configurator requests for {project}\ndescription: Requests written in the configurator\n"
            f"updated: {time.strftime('%Y-%m-%d')}\nstatus: todo\n---\n\n")
    path.write_text(head + prompt(comments, project, repo), encoding="utf-8")
    _store(base, project, {})
    return path


def file_of(key: str, base: Path, items: list[dict], root: Path | None, data_dir: Path | None = None) -> Path | None:
    """The file behind a row, None for a row without one. `items` are the rule and file rows of the page."""
    kind, _, ident = key.partition(":")
    path = None
    if kind in ("rule", "file"):
        for row in items:
            if f"{row['scope']}/{row['id']}" == ident and row["kind"] == kind and not row["source"].startswith("("):
                path = base / row["source"]                    # an absolute source stays absolute
    elif kind == "local" and data_dir:                          # a file of the project data folder
        found = (data_dir / ident).resolve()
        path = found if found.is_relative_to(data_dir.resolve()) else None
    elif kind == "action":
        entry = action_registry.build(root)["actions"].get(ident)
        path = base / entry["file"] if entry else None
    elif kind == "hook":
        path = _child(base / "claude" / "hooks", ident + ".py")
    elif kind == "extension":
        meta = extensions.load_manifests(base).get(ident)
        path = Path(meta["_file"]) if meta else None
    elif kind == "profile":
        path = _child(base / "modules" / "profiles", ident, "README.md")
    elif kind == "pack":
        path = _child(base / "packs", ident, "README.md")
        if path and not path.is_file():
            path = path.with_name("pack.json")
    return path if path and path.is_file() else None


def _child(folder: Path, name: str, *more: str) -> Path | None:
    """folder/name[/more], only for a plain name (no separators, no `..`)."""
    if not name or name != Path(name).name or name in (".", ".."):
        return None
    return folder.joinpath(name, *more)


def open_file(path: Path) -> str:
    """The system "Open with" dialog for a file; its folder where there is none (a folder opens itself). Returns what was opened."""
    if os.name == "nt":
        subprocess.Popen(["rundll32.exe", "shell32.dll,OpenAs_RunDLL", str(path)])
        return "dialog"
    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path if path.is_dir() else path.parent)])
    return "folder"


def learnings(skill_file: Path) -> list[str]:
    """Corrections logged next to a skill (LEARNINGS.jsonl), newest last."""
    path = skill_file.parent / "LEARNINGS.jsonl"
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        text = next((str(entry[k]) for k in ("lesson", "correction", "rule", "text", "note") if entry.get(k)), "")
        if text:
            out.append(text)
    return out
