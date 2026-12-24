"""Section tree of the configurator: groups rows by what they do, not by where they live.

Source: defaults/sections.json (names and order); the section of a thing is the `section` of its own record
(core/records.py). A row without a record goes by its id (`rows`), then by its layer (`unlisted`), else to the `fallback`
section. Machine-wide or project scope is a badge on the row, never a branch of this tree. Stdlib only."""

from __future__ import annotations

from pathlib import Path

import core
import manifest

ROOT = Path(__file__).resolve().parents[1]
PATH = manifest.SECTIONS_PATH


_BARE = {"fallback": "other", "unlisted": {}, "rows": {}, "features": [{"id": "other", "title": "Other", "icon": "", "summary": "",
         "children": [{"id": "other.unsorted", "title": "Unsorted", "summary": ""}]}]}


class FeaturesError(Exception):
    """The tree of defaults/sections.json is inconsistent (message lists every problem)."""


@core.memoized
def load(root: Path | None = None) -> dict:
    """The validated section tree: {"fallback", "unlisted", "rows", "features" (two levels)}."""
    try:
        data = manifest.sections(root or ROOT)
    except manifest.ManifestError as exc:
        raise FeaturesError(str(exc)) from exc
    if not data:                                            # a bare checkout: everything is unsorted, nothing breaks
        return dict(_BARE)
    problems = _problems(data)
    if problems:
        raise FeaturesError(f"{PATH} is not valid:\n- " + "\n- ".join(problems))
    return data


def _problems(data: dict) -> list[str]:
    out, known = [], set()
    for top in data.get("features", []):
        if top.get("id") in known:
            out.append(f"duplicate feature '{top.get('id')}'")
        known.add(top.get("id"))
        for child in top.get("children", []):
            if child.get("id") in known:
                out.append(f"duplicate feature '{child.get('id')}'")
            if not str(child.get("id", "")).startswith(str(top.get("id")) + "."):
                out.append(f"'{child.get('id')}' must start with '{top.get('id')}.'")
            known.add(child.get("id"))
    leaves = leaf_ids(data)
    for where in ("unlisted", "rows"):
        out += [f"{where}.{k} points at an unknown sub-feature '{v}'" for k, v in data.get(where, {}).items() if v not in leaves]
    fallback = data.get("fallback")
    if not any(c == fallback or c.startswith(f"{fallback}.") for c in leaves):
        out.append(f"fallback '{fallback}' has no sub-feature")
    return out


def leaf_ids(data: dict) -> set[str]:
    return {c["id"] for t in data.get("features", []) for c in t.get("children", []) if "id" in c}


def feature_of(row_id: str, layer: str, data: dict, kind: str = "rule", root: Path | None = None) -> str:
    """The section id of one row. `kind` is rule (also whole files), action, profile, extension, pack or hook; `layer` is the
    config layer of a rule."""
    record = manifest.light(root or ROOT).get(row_id if kind in ("rule", "action") else manifest.entry_id(kind, row_id), {})
    section = record.get("section") if record.get("kind") == kind else None
    if section not in leaf_ids(data):
        section = data.get("rows", {}).get(row_id) or (data.get("unlisted", {}).get(layer) if kind == "rule" else None)
    if section:
        return section
    return next(c["id"] for t in data["features"] if t["id"] == data["fallback"] for c in t["children"])


def tree(data: dict) -> list[dict]:
    """What the page needs to draw the branches: id, title, icon, summary and the sub-features in order."""
    return [{"id": t["id"], "title": t["title"], "icon": t.get("icon", ""), "summary": t.get("summary", ""), "split": bool(t.get("split")),
             "pipeline": bool(t.get("pipeline")), "hint": t.get("hint", ""), "always": bool(t.get("always")), "folds": bool(t.get("folds")),
             "children": [{"id": c["id"], "title": c["title"], "icon": c.get("icon", ""), "summary": c.get("summary", ""),
                           "panel": c.get("panel", ""), "tools": bool(c.get("tools")), "empty": c.get("empty", ""), "source": c.get("source", "")} for c in t["children"]]}
            for t in data["features"]]
