"""`sox check`: every consistency problem of the things and their settings, each as `file: what is wrong`
(docs/specs/single-source/SPEC.md). Reads only. Stdlib only."""

from __future__ import annotations

from pathlib import Path

import actions
import budget
import compiler
import core
import extensions
import features
import manifest
import records
import rules as rule_atoms
import visual

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ("title", "description")
SECTIONED = ("rule", "action", "extension", "profile", "hook", "flow-setting", "pack")     # kinds shown in a section
TEXT_OF = {"action": {"description": "summary"}}                                            # field name in the catalog


def _record_problems(entries: dict, where: dict, sections: set[str]) -> list[str]:
    out = []
    for ident, record in entries.items():
        file, kind = where[ident], record["kind"]
        private = str(record.get("source", "")).startswith(manifest.PRIVATE_PREFIX)
        for field in REQUIRED:
            if not record.get(TEXT_OF.get(kind, {}).get(field, field)) and not private:
                out.append(f"{file}: '{ident}' has no {field}")
        section = record.get("section")
        if section is None and kind in SECTIONED and not private:
            out.append(f"{file}: '{ident}' has no section")
        elif section is not None and section not in sections:
            out.append(f"{file}: '{ident}': section '{section}' does not exist in {manifest.SECTIONS_PATH}")
        verdict = record.get("verdict")
        if verdict is not None and not verdict.get("reason"):
            out.append(f"{file}: '{ident}': verdict has no reason")
    return out


def _source_problems(root: Path) -> list[str]:
    """Things found on disk that have no record, then the validators of each kind."""
    out: list[str] = []
    try:
        out += [f"'{ident}' exists but has no record (add it next to the thing)" for ident in manifest.unregistered(root)]
    except Exception as exc:                  # noqa: BLE001 - a broken file is a finding, never a traceback
        out.append(str(exc))
    out += [f"rules: {line}" for line in rule_atoms.scan(root)[1]]
    for name, run in (("actions", actions.build), ("extensions", extensions.load_manifests),
                      ("panels", visual.inventory)):
        try:
            run(root)
        except (actions.ActionsError, core.ConfigError, visual.VisualError) as exc:
            out.append(f"{name}: {exc}")
    try:
        out += [f"flow: {line}" for line in core.check_flow(None, root)]
    except Exception as exc:                  # noqa: BLE001
        out.append(f"flow: {exc}")
    return out


def _ledger_problems(root: Path, entries: dict, where: dict) -> list[str]:
    """A ledger number lives in one place."""
    path = extensions.ledger_path(root)
    if not path.is_file():
        return []
    try:
        data = extensions._read_ledger(root)[0]     # noqa: SLF001 - the raw file, without the verdicts
    except core.ConfigError as exc:
        return [str(exc)]
    taken = {item.get("id"): "docs/IMPROVEMENTS.json" for item in data.get("items", [])}
    out = []
    for ident, record in entries.items():
        number = (record.get("verdict") or {}).get("id")
        if number is None:
            continue
        if number in taken:
            out.append(f"{where[ident]}: '{ident}': verdict id {number} is already used by {taken[number]}")
        taken[number] = where[ident]
    return out


def _with_files(message: str, where: dict) -> str:
    """A catalog error names an entry; add the file that entry lives in."""
    named = [ident for ident in sorted(where, key=len, reverse=True) if f"entries.{ident}" in message or f"'{ident}'" in message]
    return message + "".join(f"\n  ({where[ident]}: '{ident}')" for ident in named[:5])


def problems(root: Path | None = None) -> list[str]:
    base = Path(root) if root else ROOT
    entries, out, where = records.collect(base)
    out = list(out)
    try:
        sections = features.leaf_ids(features.load(base))
    except features.FeaturesError as exc:
        return out + [str(exc)]
    out += _record_problems(entries, where, sections) + _ledger_problems(base, entries, where)
    try:
        settings = manifest.read_settings(base)
        out += [f"{manifest.PATH}: setting '{ident}' points to an unknown id" for ident in settings if ident not in entries]
        manifest.load(base)
    except manifest.ManifestError as exc:
        return out + [_with_files(str(exc), where)]
    return out + _source_problems(base)


def summary(root: Path | None = None) -> str:
    base = Path(root) if root else ROOT
    counts = f"{len(records.collect(base)[0])} things, {len(manifest.read_settings(base))} settings"
    return counts + "".join(f"\nwarning: {line}" for line in _size_warnings(base))


def _size_warnings(base: Path) -> list[str]:
    """A size above the norm is a warning, not a consistency problem: the exit code stays 0."""
    try:
        sizes = compiler.compile_project(str(base), base, dry_run=True)
    except (compiler.CompileError, core.ConfigError) as exc:
        return [f"always-loaded size not measured: {exc}"]
    return budget.over(sizes["global_chars"], sizes["chars"], base)
