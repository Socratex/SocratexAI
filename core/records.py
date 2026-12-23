"""Records: the description of each thing, kept next to the thing (docs/specs/single-source/SPEC.md).

A record is found in one of three places:
  - a marker block of a rule in its Markdown document:  <!-- rule: group.name ... / key: value / -->
  - a `sox.json` in the folder of the thing (RECORD_GLOBS):  {"schema": "socratex-record/v1", "entries": {id: record}}
  - the manifest of an add-on:  modules/extensions/<name>.json
The catalog is built from them in memory; there is no generated file. A broken record is skipped and reported by
`problems`, so the page still starts. Stdlib only."""

from __future__ import annotations

import json
from pathlib import Path

import core
import rules as rule_atoms

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "socratex-record/v1"
RECORD_GLOBS = ("core/sox.json", "defaults/sox.json", "claude/sox.json", "claude/mods/*/sox.json", "claude/panels/*/sox.json",
                "claude/skills/*/sox.json", "skills/*/sox.json", "packs/*/sox.json", "packs/*/skills/*/sox.json",
                "modules/profiles/*/sox.json")
EXTENSION_GLOB = "modules/extensions/*.json"
KINDS = ("rule", "action", "extension", "profile", "hook", "flow-setting", "plugin", "pack", "panel")
MODES = {"extension": "toggle", "profile": "toggle", "hook": "switch", "flow-setting": "choice"}
TOOLTIP_MARKS = {"rule": "\U0001F4DC ", "file": "\U0001F4C4 "}     # a rule in a document; a whole file as one rule
RULE_KEYS = ("title", "description", "tooltip", "section", "covers", "when", "per_project", "verdict", "master", "writes_file", "why_on")
EXTENSION_KEYS = ("title", "description", "section", "covers", "verdict")
FACT_KEYS = ("required", "shared", "switch", "requires", "conflicts")


def _rel(path: Path, base: Path) -> str:
    return path.relative_to(base).as_posix()


def rule_sources(base: Path) -> list[Path]:
    """The tracked documents that may hold rule records (owner-private files under local/ never do)."""
    return [p for p in rule_atoms.source_files(base) if not _rel(p, base).startswith("local/")]


def files(root: Path | None = None) -> list[Path]:
    """Every file a record can live in, in catalog order."""
    base = Path(root) if root else ROOT
    found = rule_sources(base)
    for pattern in RECORD_GLOBS:
        found += sorted(base.glob(pattern))
    return found + sorted(p for p in base.glob(EXTENSION_GLOB) if p.name != "module.json")


@core.memoized
def stamp(root: Path | None = None) -> tuple:
    """Cache key: changes when any record file is added, removed or edited."""
    out = []
    for path in files(root):
        try:
            stat = path.stat()
        except OSError:
            continue
        out.append((str(path), stat.st_mtime_ns, stat.st_size))
    return tuple(out)


def _tooltip(record: dict, mark: str) -> None:
    if "tooltip" not in record and record.get("description"):
        record["tooltip"] = TOOLTIP_MARKS[mark] + record["description"]


def _from_document(path: Path, base: Path, problems: list[str]) -> dict[str, dict]:
    out = {}
    for atom in rule_atoms.parse_text(path.read_text(encoding="utf-8"))["rules"]:
        block = atom["record"]
        if not block:
            continue
        for key in sorted(set(block) - set(RULE_KEYS) - set(FACT_KEYS)):     # "requird: true" must not pass as silence
            problems.append(f"{_rel(path, base)}: '{atom['id']}': unknown key '{key}' in the rule block")
        record = {"kind": "rule", "source": _rel(path, base), **{k: block[k] for k in RULE_KEYS if k in block}}
        record.update({k: atom[k] for k in FACT_KEYS if atom[k]})
        _tooltip(record, "rule")
        out[atom["id"]] = record
    return out


def _default_source(path: Path, base: Path) -> str:
    folder = path.parent
    for name in ("SKILL.md", "pack.json"):
        if (folder / name).is_file():
            return _rel(folder / name, base)
    return _rel(folder if folder.parent.name == "profiles" else path, base)


def _pack_what(folder: Path) -> str:
    meta = folder / "pack.json"
    what = json.loads(meta.read_text(encoding="utf-8")).get("what", "") if meta.is_file() else ""
    return what + "." if what and not what.endswith(".") else what


def _from_record_file(path: Path, base: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("entries"), dict):
        raise ValueError(f"expected {{\"schema\": \"{SCHEMA}\", \"entries\": {{...}}}}")
    out = {}
    for ident, record in data["entries"].items():
        if not isinstance(record, dict) or record.get("kind") not in KINDS:
            raise ValueError(f"entry '{ident}': 'kind' must be one of {list(KINDS)}")
        source = record.get("source") or _default_source(path, base)
        if record["kind"] != "action" or not source.endswith(".json"):    # an action record is no instruction file
            record = {"source": source, **record}
        if record["kind"] == "pack":                          # its one description is `what` of pack.json
            record.setdefault("description", _pack_what(path.parent))
        if record["kind"] in MODES:
            record["mode"] = MODES[record["kind"]]
        if record["kind"] == "action" and "description" in record:
            record["summary"] = record.pop("description")
        if record["kind"] == "rule":
            _tooltip(record, "file")
        out[ident] = record
    return out


def _from_extension(path: Path, base: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
    if not isinstance(data, dict) or "title" not in data:
        return {}
    record = {"kind": "extension", "source": _rel(path, base), "mode": MODES["extension"],
              **{k: data[k] for k in EXTENSION_KEYS if k in data}}
    return {f"extension.{path.stem}": record}


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key '{key}'")
        out[key] = value
    return out


@core.memoized
def collect(root: Path | None = None) -> tuple[dict[str, dict], list[str], dict[str, str]]:
    """({id: record}, problems, {id: record file}). A file that cannot be read and a repeated id are problems, named with their file."""
    base = Path(root) if root else ROOT
    entries: dict[str, dict] = {}
    where: dict[str, str] = {}
    problems: list[str] = []
    for path in files(base):
        rel = _rel(path, base)
        reader = _from_document if path.suffix == ".md" else _from_record_file if path.name == "sox.json" else _from_extension
        try:
            found = reader(path, base, problems) if reader is _from_document else reader(path, base)
        except (OSError, ValueError, rule_atoms.RuleError) as exc:
            problems.append(f"{rel}: {exc}")
            continue
        for ident, record in found.items():
            if ident in entries:
                problems.append(f"{rel}: id '{ident}' is already used by {where[ident]}")
                continue
            entries[ident], where[ident] = record, rel
    return entries, problems, where


def problems(root: Path | None = None) -> list[str]:
    return collect(root)[1]
