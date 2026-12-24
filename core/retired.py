#!/usr/bin/env python3
"""Retired and renamed names (defaults/migrations.json): rewrite the config files that still use them.

`rewrite` is pure: one parsed config file in, the new content and one note per change out. `scan` finds the files of every
registered project and owner layer that need it, `apply` writes them after copying the old file to state/migration-backups.
There is no "done" ledger: a file needs migrating exactly while it still holds a retired name.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import shutil
from pathlib import Path

import core
import knowledge


def load_map(root: Path | None = None) -> dict:
    path = (Path(root) if root else core.ROOT) / "defaults" / "migrations.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "socratex-migrations/v1":
        raise ValueError(f"{path}: schema must be socratex-migrations/v1")
    return data


def rewrite(data: dict, table: dict) -> tuple[dict, list[str]]:
    new, notes = copy.deepcopy(data), []
    _rename_rule_ids(new, table.get("rule_ids", {}), notes)
    _retire_extensions(new, table.get("extensions", {}), notes)
    _retire_actions(new, table.get("actions", {}), notes)
    new = _rename_files(new, table.get("files", {}), notes)
    return new, notes


def _retire_extensions(data: dict, retired: dict, notes: list[str]) -> None:
    value = data.get("extensions")
    for operator, names in _name_lists(value):
        for name in [n for n in names if n in retired]:
            names.remove(name)
            entry = retired[name]
            for rule, level in entry.get("rules", {}).items():
                _set_level(data, rule, "off" if operator == "$remove" else level)
                notes.append(f"extension '{name}' is now rule '{rule}'")
            if "pack" in entry:
                notes.append(f"extension '{name}' moved to a pack: install it with `sox pack show {entry['pack']}`")
    _drop_empty_directive(data, "extensions")


def _retire_actions(data: dict, retired: dict, notes: list[str]) -> None:
    actions = data.get("compile", {}).get("actions", {})
    _retire_switches(actions.get("switches"), retired, notes)
    names = actions.get("enabled")
    if not isinstance(names, list):
        return
    kept: list[str] = []
    for name in names:
        entry = retired.get(name)
        if entry is None:
            kept.append(name)
            continue
        if "to" in entry:
            kept.append(entry["to"])
        notes.append(_action_note(name, entry))
    actions["enabled"] = list(dict.fromkeys(kept))


def _retire_switches(switches: object, retired: dict, notes: list[str]) -> None:
    """A single on/off switch moves to the new name; a switch already set for the new name wins."""
    if not isinstance(switches, dict):
        return
    for name in [n for n in switches if n in retired]:
        on = switches.pop(name)
        if "to" in retired[name]:
            switches.setdefault(retired[name]["to"], on)
        notes.append(_action_note(name, retired[name]))


def _action_note(name: str, entry: dict) -> str:
    change = f"is now '{entry['to']}'" if "to" in entry else f"moved to pack '{entry['pack']}'" if "pack" in entry else "was removed"
    return f"action '{name}' {change}"


def _rename_rule_ids(data: dict, renamed: dict, notes: list[str]) -> None:
    compile_section = data.get("compile", {})
    listed = compile_section.get("rules", {}).get("ids")
    if isinstance(listed, list):
        compile_section["rules"]["ids"] = list(dict.fromkeys(_new_rule_id(i, renamed, notes) for i in listed))
    for section in ("load", "global_load"):
        levels = compile_section.get(section, {}).get("ids")
        if not isinstance(levels, dict):
            continue
        moved: dict = {}
        for ident, level in levels.items():
            target = _new_rule_id(ident, renamed, notes)
            if target == ident or target not in moved:          # the current id wins over an old one folded into it
                moved[target] = level
        compile_section[section]["ids"] = moved


def _new_rule_id(ident: str, renamed: dict, notes: list[str]) -> str:
    for old, new in renamed.items():
        matches = ident.startswith(old[:-1]) if old.endswith("*") else ident == old
        if matches and ident != new:
            notes.append(f"rule '{ident}' is now '{new}'")
            return new
    return ident


def _rename_files(value: object, renamed: dict, notes: list[str]) -> object:
    if isinstance(value, dict):
        return {key: _rename_files(item, renamed, notes) for key, item in value.items()}
    if isinstance(value, list):
        return [_rename_files(item, renamed, notes) for item in value]
    if isinstance(value, str) and value in renamed:
        notes.append(f"file '{value}' is now '{renamed[value]}'")
        return renamed[value]
    return value


def _name_lists(value: object) -> list[tuple[str, list]]:
    """The editable name lists of a list setting: the plain list, or the list behind each `$...` directive."""
    if isinstance(value, list):
        return [("", value)]
    if isinstance(value, dict):
        return [(key, item) for key, item in value.items() if isinstance(item, list)]
    return []


def _drop_empty_directive(data: dict, key: str) -> None:
    """An emptied `$append` or `$remove` says nothing and goes; an empty plain list still replaces the defaults and stays."""
    value = data.get(key)
    if not isinstance(value, dict):
        return
    for operator in ("$append", "$remove"):
        if value.get(operator) == []:
            del value[operator]
    if not value:
        del data[key]


def _set_level(data: dict, rule: str, level: str) -> None:
    ids = data.setdefault("compile", {}).setdefault("load", {}).setdefault("ids", {})
    ids.setdefault(rule, level)                                  # a choice the owner already made stays


def config_files(root: Path | None = None) -> list[Path]:
    """Every owner and project config file on this device, broken or not (shipped defaults are not rewritten)."""
    base = Path(root) if root else core.ROOT
    found = [base / "local" / "overrides" / "config.json"]
    found += sorted((base / "local" / "presets").glob("*.json"))
    found += sorted((base / "local" / "groups").glob("*/config.json"))
    for folder in [base] + _project_folders(base):
        found += [Path(layer["path"]) for layer in core._config_layers(folder, base)
                  if layer["name"] in ("project", "project-private")]
    return [path for path in dict.fromkeys(found) if path.is_file()]


def _project_folders(base: Path) -> list[Path]:
    paths = [(entry["data"] or {}).get("path") for entry in knowledge.project_entries(base)]
    return [Path(p).expanduser() for p in paths if p and Path(p).expanduser().is_dir()]


def scan(root: Path | None = None) -> list[dict]:
    """One row per file that still holds a retired name: {file, notes, data}; an unreadable file is `sox migrate`'s job."""
    table = load_map(root)
    rows = []
    for path in config_files(root) if table else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        new, notes = rewrite(data, table) if isinstance(data, dict) else (data, [])
        if new != data:
            rows.append({"file": str(path), "notes": list(dict.fromkeys(notes)), "data": new})
    return rows


def describe(row: dict) -> str:
    return f"{row['file']}: " + "; ".join(row["notes"])


def apply(rows: list[dict], root: Path | None = None) -> list[str]:
    """Back up and rewrite each scanned file. Returns one line per file."""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backups = (Path(root) if root else core.ROOT) / "state" / "migration-backups" / stamp
    lines = []
    for number, row in enumerate(rows):
        path = Path(row["file"])
        backups.mkdir(parents=True, exist_ok=True)
        backup = backups / f"{number}-{path.name}"
        shutil.copy2(path, backup)
        path.write_text(json.dumps(row["data"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        lines.append(f"migrated {describe(row)} (backup: {backup})")
    return lines
