"""The override notes of a project: rules/OVERRIDES.md in the project data folder, one rule block per overridden rule.

The file is the only source. The configurator writes its blocks, and whatever an agent or the owner changes in it by hand
shows up as a note on the overridden rule. Blocks the file holds for other purposes are left alone. Standard library only."""

from __future__ import annotations

import re
from pathlib import Path

import rules as rule_atoms

PREFIX = "override."
NAME = "OVERRIDES.md"
MAX_TEXT = 4000
_MARKER = re.compile(r"^<!-- rule: ", re.M)
_HEAD = ("---\ntype: rules\ntitle: Project overrides\ndescription: Rules this project adds to or replaces, one block each\n---\n\n"
         "# Project overrides\n")


def path_of(data_dir: Path) -> Path:
    return data_dir / "rules" / NAME


def rule_id(project: str, target: str) -> str:
    """Unique over all projects: the rule index scans every project at once."""
    slug = re.sub(r"[^a-z0-9]+", "-", f"{project} {target}".lower()).strip("-")
    return PREFIX + slug


def _split(text: str) -> tuple[str, list[str]]:
    """(text above the first marker, one string per rule block)."""
    starts = [m.start() for m in _MARKER.finditer(text)]
    if not starts:
        return text, []
    return text[:starts[0]], [text[a:b] for a, b in zip(starts, starts[1:] + [len(text)])]


def _target(block: str) -> str:
    marker = block.split("\n", 1)[0]
    found = re.search(r"overrides=([a-z0-9.\-]+)", marker)
    return found.group(1) if found else ""


def read(path: Path) -> dict[str, dict]:
    """{target rule id: {mode, text}} of the file; the heading of a block is not part of its text."""
    if not path.is_file():
        return {}
    out = {}
    for atom in rule_atoms.parse_text(path.read_text(encoding="utf-8"))["rules"]:
        if atom.get("overrides"):
            lines = atom["text"].strip().split("\n")
            if lines and lines[0].startswith("#"):
                lines = lines[1:]
            out[atom["overrides"]] = {"mode": atom["mode"], "text": "\n".join(lines).strip()}
    return out


def render(old: str | None, project: str, target: str, mode: str, title: str, text: str) -> str | None:
    """The new file content with the block of `target` set, or removed for an empty text. None: the file can go."""
    head, blocks = _split(old or _HEAD)
    blocks = [b for b in blocks if _target(b) != target]
    if text.strip():
        verb = "Replaces" if mode == "replace" else "Adds to"
        heading = f"## {verb} \"{' '.join(title.split()) or target}\" (rule {target})"
        blocks.append(f"<!-- rule: {rule_id(project, target)} overrides={target} mode={mode} -->\n{heading}\n{text.strip()}\n")
    if not blocks and head.strip() == _HEAD.strip():
        return None
    return "\n\n".join([head.rstrip("\n"), *(b.rstrip("\n") for b in blocks)]) + "\n"


def problem(mode: object, text: object) -> str:
    if mode not in ("append", "replace"):
        return "mode must be append or replace"
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        return f"text must be at most {MAX_TEXT} characters"
    if "<!-- rule:" in text:
        return "text cannot hold a rule marker"
    return ""
