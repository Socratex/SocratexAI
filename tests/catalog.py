"""Test helper: lay out a catalog {tree, entries} the way the repo stores it, in a temp root.

Records go to defaults/sox.json, `default` and `editable` to defaults/configurator.json, the tree to defaults/sections.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))

import manifest  # noqa: E402
import records  # noqa: E402


def _dump(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def put_settings(root: Path, settings: dict) -> None:
    _dump(root / manifest.PATH, {"schema": manifest.SCHEMA, "entries": settings})


def read_settings(root: Path) -> dict:
    return json.loads((root / manifest.PATH).read_text(encoding="utf-8"))["entries"]


def set_setting(root: Path, ident: str, **values: object) -> None:
    settings = read_settings(root)
    settings.setdefault(ident, {}).update(values)
    put_settings(root, settings)


def put(root: Path, entries: dict, tree: dict | None = None) -> None:
    """Replace the records, settings (and, when given, the tree) of the temp layout."""
    found, settings = {}, {}
    for ident, entry in entries.items():
        kept = {k: v for k, v in entry.items() if k not in manifest.EDITED_KEYS and k != "mode"}
        if "summary" in kept and kept["kind"] == "action":
            kept["description"] = kept.pop("summary")
        found[ident] = kept
        own = {k: entry[k] for k in manifest.EDITED_KEYS if k in entry}
        if own:
            settings[ident] = own
    _dump(root / "defaults" / "sox.json", {"schema": records.SCHEMA, "entries": found})
    put_settings(root, settings)
    if tree is not None:
        _dump(root / manifest.SECTIONS_PATH, {k: v for k, v in tree.items() if k != "map"})
