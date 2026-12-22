"""Feature tree of the configurator: groups rules by what they do, not by where they live.

Source: the `tree` section of defaults/configurator.json (core/manifest.py). A row goes to the first `map` entry whose `id` glob and optional `layer` both match; no match
means the `fallback` feature. Machine-wide or project scope is a badge on the row, never a branch of this tree. Stdlib only."""

from __future__ import annotations

import fnmatch
from pathlib import Path

import core
import manifest

ROOT = Path(__file__).resolve().parents[1]
PATH = "defaults/configurator.json"


_BARE = {"fallback": "other", "map": [], "features": [{"id": "other", "title": "Other", "icon": "", "summary": "",
         "children": [{"id": "other.unsorted", "title": "Unsorted", "summary": ""}]}]}


class FeaturesError(Exception):
    """The tree of defaults/configurator.json is inconsistent (message lists every problem)."""


@core.memoized
def load(root: Path | None = None) -> dict:
    """The validated feature tree: {"fallback", "features" (two levels), "map"}."""
    path = Path(root or ROOT) / PATH
    if not path.exists():                                   # a bare checkout: everything is unsorted, nothing breaks
        return dict(_BARE)
    try:
        data = manifest.load(root, check_sources=False)["tree"]
    except manifest.ManifestError as exc:
        raise FeaturesError(str(exc)) from exc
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
    leaves = {c["id"] for t in data.get("features", []) for c in t.get("children", []) if "id" in c}
    for entry in data.get("map", []):
        if entry.get("to") not in leaves:
            out.append(f"map entry {entry} points at an unknown sub-feature")
        if entry.get("kind", "rule") not in ("rule",) + KINDS:
            out.append(f"map entry {entry} has an unknown kind")
        if not ({"id", "layer", "category"} & set(entry)) and entry.get("kind", "rule") == "rule":
            out.append(f"map entry {entry} has neither id nor layer")
    fallback = data.get("fallback")
    if not any(c == fallback or c.startswith(f"{fallback}.") for c in leaves):
        out.append(f"fallback '{fallback}' has no sub-feature")
    return out


KINDS = ("action", "profile", "extension", "pack", "hook")


def feature_of(row_id: str, layer: str, data: dict, kind: str = "rule", category: str = "", external: bool = False) -> str:
    """The sub-feature id of one row. `kind` is rule (also whole files), action, profile, extension, pack or hook; `layer` is the
    config layer of a rule, `category` the catalog category of an extension and `external` marks one that comes from outside the repo."""
    for entry in data["map"]:
        if entry.get("kind", "rule") != kind:
            continue
        if "id" in entry and not fnmatch.fnmatchcase(row_id, entry["id"]):
            continue
        if "layer" in entry and entry["layer"] != layer:
            continue
        if "category" in entry and entry["category"] != category:
            continue
        if entry.get("external") and not external:
            continue
        return entry["to"]
    return next(c["id"] for t in data["features"] if t["id"] == data["fallback"] for c in t["children"])


def tree(data: dict) -> list[dict]:
    """What the page needs to draw the branches: id, title, icon, summary and the sub-features in order."""
    return [{"id": t["id"], "title": t["title"], "icon": t.get("icon", ""), "summary": t.get("summary", ""), "split": bool(t.get("split")),
             "children": [{"id": c["id"], "title": c["title"], "icon": c.get("icon", ""), "summary": c.get("summary", "")} for c in t["children"]]}
            for t in data["features"]]
