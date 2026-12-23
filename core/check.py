"""`sox check`: every consistency problem of the things and their settings, each as `file: what is wrong`
(docs/specs/single-source/SPEC.md). Reads only. Stdlib only."""

from __future__ import annotations

from pathlib import Path

import actions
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
        if verdict is not None and not str(verdict.get("reason", "")).strip():
            out.append(f"{file}: '{ident}': verdict has no reason")
    return out


def _source_problems(root: Path) -> list[str]:
    """Things found on disk that have no record, then the validators of each kind."""
    out = [f"'{ident}' exists but has no record (add it next to the thing)" for ident in manifest.unregistered(root)]
    out += [f"rules: {line}" for line in rule_atoms.scan(root)[1]]
    for name, run in (("actions", actions.build), ("extensions", extensions.load_manifests),
                      ("panels", visual.inventory)):
        try:
            run(root)
        except (actions.ActionsError, core.ConfigError, visual.VisualError) as exc:
            out.append(f"{name}: {exc}")
    return out + [f"flow: {line}" for line in core.check_flow(None, root)]


def problems(root: Path | None = None) -> list[str]:
    base = Path(root) if root else ROOT
    entries, out, where = records.collect(base)
    out = list(out)
    try:
        sections = features.leaf_ids(features.load(base))
    except features.FeaturesError as exc:
        return out + [str(exc)]
    out += _record_problems(entries, where, sections)
    try:
        settings = manifest.read_settings(base)
        out += [f"{manifest.PATH}: setting '{ident}' points to an unknown id" for ident in settings if ident not in entries]
        manifest.load(base)
    except manifest.ManifestError as exc:
        return out + [str(exc)]
    return out + _source_problems(base)


def summary(root: Path | None = None) -> str:
    base = Path(root) if root else ROOT
    return f"{len(records.collect(base)[0])} things, {len(manifest.read_settings(base))} settings"
