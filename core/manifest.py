"""The configurator manifest: defaults/configurator.json is the one data source of what the configurator shows.

Spec: docs/specs/configure-default/SPEC.md (phase 1). The file has two parts:
- `tree`: the feature tree (sections, icons, summaries) and the `map` that places rows in it (was defaults/features.json);
- `entries`: one entry per id (rule, action) with its `source`, optional `default`, `editable` and the data of its kind
  (rule: `when`; action: `summary`, `aliases`, `synonyms`, `trigger`, `projects`).
An absent `default` means the built-in value of the source; an absent `editable` means true. Instruction text stays in
markdown. The server is the only reader; the page never reads sources itself. Stdlib only."""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATH = "defaults/configurator.json"
SCHEMA = "socratex-configurator/v1"
SCHEMA_FILE = Path(__file__).resolve().parent / "configurator.schema.json"
KINDS = ("rule", "action")
LEVELS = ("always", "on-demand", "off")
TEXT_KEYS = ("title", "description", "tooltip")     # hand-edited text of an entry (UCE style); `sync` only fills missing ones
EDITED_KEYS = ("default", "editable")          # the only fields `configure --defaults` may write
PRIVATE_PREFIX = "local/"                      # owner-private sources are not tracked, so they never get an entry


class ManifestError(Exception):
    """The manifest is missing, invalid or inconsistent (message lists the first problems)."""


def _base(root: Path | None) -> Path:
    return Path(root) if root else ROOT


def _pairs(pairs: list[tuple[str, object]]) -> dict:
    seen: dict = {}
    for key, value in pairs:
        if key in seen:
            raise ManifestError(f"duplicate key '{key}' in {PATH}")
        seen[key] = value
    return seen


def dumps(data: dict) -> str:
    """The canonical text of a manifest (what `sync` and Apply write)."""
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def path(root: Path | None = None) -> Path:
    return _base(root) / PATH


def exists(root: Path | None = None) -> bool:
    return path(root).is_file()


def file_hash(root: Path | None = None) -> str:
    return hashlib.sha256(path(root).read_bytes()).hexdigest() if exists(root) else ""


def parse(text: str) -> dict:
    try:
        data = json.loads(text, object_pairs_hook=_pairs)
    except ValueError as exc:
        if isinstance(exc, ManifestError):
            raise
        raise ManifestError(f"{PATH} is not valid JSON: {exc}") from exc
    return data


def _checkable(source: str) -> bool:
    """A source file must exist unless it is a config pseudo-source `(...)` or an owner-private file (not tracked in git)."""
    return bool(source) and not source.startswith("(") and not source.startswith(PRIVATE_PREFIX)


def _problems(data: object, base: Path, check_sources: bool) -> list[str]:
    import core
    if not isinstance(data, dict):
        return ["top level must be an object"]
    out = core.validate(data, json.loads(SCHEMA_FILE.read_text(encoding="utf-8")), "$")
    if out:
        return out
    leaves = {c["id"] for t in data["tree"].get("features", []) for c in t.get("children", []) if "id" in c}
    for entry in data["tree"].get("map", []):
        if entry.get("to") not in leaves:
            out.append(f"tree.map entry {entry} points at an unknown sub-feature")
    claimed: dict[str, str] = {}
    for ident, entry in data["entries"].items():
        if entry["kind"] == "rule" and "default" in entry and entry["default"] not in LEVELS:
            out.append(f"entry '{ident}': default must be one of {list(LEVELS)}")
        if entry["kind"] == "action" and "default" in entry and not isinstance(entry["default"], bool):
            out.append(f"entry '{ident}': an action default must be true or false")
        source = entry.get("source", "")
        if check_sources and _checkable(source) and not (base / source).is_file():
            out.append(f"entry '{ident}': source '{source}' does not exist")
        if entry["kind"] == "rule" and source:
            other = claimed.setdefault(ident, source)
            if other != source:
                out.append(f"entry '{ident}' is claimed by two sources")
    return out


def load(root: Path | None = None, check_sources: bool = True) -> dict:
    """The validated manifest {schema, tree, entries}. Raises ManifestError with the path and the first problems."""
    base = _base(root)
    try:
        text = path(root).read_text(encoding="utf-8")
    except OSError as exc:
        raise ManifestError(f"cannot read {path(root)}: {exc}") from exc
    data = parse(text)
    problems = _problems(data, base, check_sources)
    if problems:
        raise ManifestError(f"{path(root)} is not valid:\n- " + "\n- ".join(problems[:8]))
    return data


# ---------- what the compiler and the page read ----------

def rule_levels(root: Path | None = None) -> dict:
    """{ids: {id: level}, when: {id: condition}, locked: [id]} of the rule entries; a bare checkout (no manifest) has none."""
    if not exists(root):
        return {"ids": {}, "when": {}, "locked": []}
    entries = load(root, check_sources=False)["entries"]
    rules = {i: e for i, e in entries.items() if e["kind"] == "rule"}
    return {"ids": {i: e["default"] for i, e in rules.items() if "default" in e},
            "when": {i: e["when"] for i, e in rules.items() if e.get("when")},
            "locked": sorted(i for i, e in entries.items() if e.get("editable") is False)}


def locked_ids(root: Path | None = None) -> set[str]:
    """Ids (rules and actions) whose entry says `editable: false`."""
    return set(rule_levels(root)["locked"]) if exists(root) else set()


def action_entries(root: Path | None = None) -> dict[str, dict]:
    if not exists(root):
        raise ManifestError(f"{PATH} is missing")
    return {i: e for i, e in load(root, check_sources=False)["entries"].items() if e["kind"] == "action"}


# ---------- sync ----------

def derive_summary(text: str) -> str:
    """First content line of a rule text (heading and markdown marks dropped), at most 170 chars. Only `sync` and rows
    that have no entry (owner-private sources) use it; a row with an entry shows the entry's own text."""
    for line in text.splitlines():
        line = line.strip().lstrip("-*> ").strip()
        if line and not line.startswith("#") and not line.startswith("|---"):
            line = line.replace("**", "").replace("`", "")
            return line if len(line) <= 170 else line[:167].rstrip() + "..."
    return ""


def derive_texts(kind: str, title: str, text: str, source: str = "") -> dict:
    """The automatic {title, description, tooltip} of a rule (kind `rule`) or a whole-file block (kind `file`)."""
    description = derive_summary(text)
    if kind == "rule":
        tooltip = "\U0001F4DC " + (description or source)
    else:
        tooltip = "\U0001F4C4 " + (title[:1].upper() + title[1:] if title else "File") + ". Loaded as one block, not split into rules."
    return {"title": title, "description": description, "tooltip": tooltip}


def source_info(root: Path | None = None) -> dict[str, dict]:
    """{id: {source, title, description, tooltip}} of every tracked rule: marker rules of the shared sources plus
    whole-file blocks of the global part."""
    import compiler
    import rules as rule_atoms
    base = _base(root)
    found: dict[str, dict] = {}
    atoms, _errors, _warnings = rule_atoms.scan(root)
    for atom in atoms:
        if not atom["source"].startswith(PRIVATE_PREFIX):
            found[atom["id"]] = {"source": atom["source"], **derive_texts("rule", atom["title"], atom["text"], atom["source"])}
    for item in compiler.leveled_global(root):
        if "id" not in item or "rule" in item:
            continue
        source = str(item["source"])
        if source.startswith("("):
            continue
        try:
            rel = Path(source).resolve().relative_to(base.resolve()).as_posix()
        except ValueError:
            continue
        if not rel.startswith(PRIVATE_PREFIX):
            found[item["id"]] = {"source": rel, **derive_texts("file", item["why"], item["text"] or "", rel)}
    return found


FACT_KEYS = ("required", "shared", "switch", "requires", "conflicts")     # rule facts the manifest owns (phase 3)


def source_facts(root: Path | None = None) -> dict[str, dict]:
    """{id: {required, shared, switch, requires, conflicts}} read from the marker attributes of the tracked rules, only the
    ones that are set. `sync` seeds a new entry with them; an existing entry is never touched."""
    import rules as rule_atoms
    out: dict[str, dict] = {}
    for atom in rule_atoms.scan(root)[0]:
        if not atom["source"].startswith(PRIVATE_PREFIX):
            out[atom["id"]] = {k: atom[k] for k in FACT_KEYS if atom[k]}
    return out


def source_rules(root: Path | None = None) -> dict[str, str]:
    """{rule id: source file} of every tracked rule."""
    return {i: info["source"] for i, info in source_info(root).items()}


def texts(root: Path | None = None) -> dict[str, dict]:
    """{id: {title, description, tooltip}} of the rule entries that carry text (what the page shows)."""
    if not exists(root):
        return {}
    return {i: {k: e[k] for k in TEXT_KEYS if k in e} for i, e in load(root, check_sources=False)["entries"].items()
            if e["kind"] == "rule"}


def source_actions(root: Path | None = None) -> dict[str, str]:
    """{action id: instruction file} of the skills found on disk."""
    import actions
    return {name: info["file"] for name, info in actions.discover(root).items()}


def sync(root: Path | None = None, write: bool = True) -> dict:
    """Append an entry for every rule and skill the sources have and the manifest lacks (no values, so the built-in default
    applies). Never changes or deletes an existing entry. Returns {added, orphans, written}; orphans are entries whose
    source is gone or whose id the sources no longer have."""
    data = load(root, check_sources=False)
    entries = data["entries"]
    wanted = {**{i: ("rule", s) for i, s in source_rules(root).items()}, **{i: ("action", s) for i, s in source_actions(root).items()}}
    added = []
    info = source_info(root)
    facts = source_facts(root)
    for ident, (kind, source) in wanted.items():
        if ident not in entries:
            entries[ident] = {"kind": kind, "source": source, **facts.get(ident, {})} if kind == "rule" else \
                {"kind": kind, "source": source, "aliases": {"en": [ident.replace("-", " ")], "pl": []}}
            added.append(ident)
    for ident, entry in entries.items():          # fill missing texts; an existing text is never overwritten
        if entry["kind"] == "rule" and ident in info:
            for key in TEXT_KEYS:
                if key not in entry and info[ident][key]:
                    entry[key] = info[ident][key]
    base = _base(root)
    orphans = []
    for ident, entry in entries.items():
        source = entry.get("source", "")
        gone = _checkable(source) and not (base / source).is_file()
        stale = entry["kind"] == "rule" and ident not in wanted and not str(source).startswith(PRIVATE_PREFIX) and source
        if gone or stale:
            orphans.append(ident)
    text = dumps(data)
    written = False
    if write and text != path(root).read_text(encoding="utf-8"):
        path(root).write_text(text, encoding="utf-8", newline="\n")
        written = True
    return {"added": added, "orphans": orphans, "written": written}


def unregistered(root: Path | None = None) -> list[str]:
    """Ids found in the sources that have no entry (a test fails on a non-empty list)."""
    entries = load(root, check_sources=False)["entries"]
    wanted = set(source_rules(root)) | set(source_actions(root))
    return sorted(wanted - set(entries))


# ---------- editing the defaults ----------

def apply_defaults(root: Path | None, changes: dict, expect_hash: str, hard_locked: set[str] = frozenset()) -> dict:
    """Write `default` and `editable` of existing entries. `changes`: {id: {"default": value | None, "editable": bool}}
    (None removes `default`, so the built-in value applies). Nothing else of the file changes: the text is the canonical dump
    and an unknown id, key or value is an error before anything is written. A backup of the old file goes first.
    Raises ManifestError (message starts with 'conflict:' when the file changed since the page loaded)."""
    target = path(root)
    text = target.read_text(encoding="utf-8")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != expect_hash:
        raise ManifestError("conflict: the manifest changed on disk since the page loaded; reload the page")
    data = parse(text)
    if dumps(data) != text:
        raise ManifestError("conflict: the manifest is not in canonical format; run `sox manifest sync` and reload")
    entries = data["entries"]
    problems = []
    for ident, change in changes.items():
        entry = entries.get(ident)
        if entry is None:
            problems.append(f"unknown entry '{ident}'")
            continue
        if not isinstance(change, dict) or set(change) - set(EDITED_KEYS):
            problems.append(f"{ident}: only {list(EDITED_KEYS)} can be changed")
            continue
        if ident in hard_locked and change.get("default", entry.get("default")) not in (None, "always", True):
            problems.append(f"{ident}: this entry is locked by the code (required)")
        if "default" in change and change["default"] is not None:
            ok = change["default"] in LEVELS if entry["kind"] == "rule" else isinstance(change["default"], bool)
            if not ok:
                problems.append(f"{ident}: bad default {change['default']!r}")
        if "editable" in change and not isinstance(change["editable"], bool):
            problems.append(f"{ident}: editable must be true or false")
    if problems:
        raise ManifestError("; ".join(problems))
    touched = []
    for ident, change in changes.items():
        entry = entries[ident]
        before = dict(entry)
        if "default" in change:
            if change["default"] is None or change["default"] == _builtin(ident, entry, root):
                entry.pop("default", None)
            else:
                entry["default"] = change["default"]
        if "editable" in change:
            if change["editable"]:
                entry.pop("editable", None)
            else:
                entry["editable"] = False
        if entry != before:
            touched.append(ident)
    new_text = dumps(data)
    errors = _problems(parse(new_text), _base(root), False)
    if errors:
        raise ManifestError("the result is not valid: " + "; ".join(errors[:4]))
    backup = None
    if new_text != text:
        backup = _backup(target, _base(root))
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(new_text, encoding="utf-8", newline="\n")
        tmp.replace(target)
    return {"changed": touched, "backup": str(backup) if backup else None}


def _builtin(ident: str, entry: dict, root: Path | None) -> object:
    """The value an entry has without `default`: the plain level of its source, or the discovered availability of a skill."""
    if entry["kind"] == "action":
        import actions
        found = actions.discover(root).get(ident)
        return bool(found["default"]) if found else True
    import compiler
    for item in compiler.leveled_global(root):
        if item.get("id") == ident:
            return compiler.default_level({**item, "small_project": True}, "global")
    return "on-demand"


def _backup(target: Path, base: Path) -> Path:
    folder = base / "state" / "manifest-backups"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"configurator-{time.strftime('%Y%m%d-%H%M%S')}.json"
    shutil.copy2(target, out)
    return out
