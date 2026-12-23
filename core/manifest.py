"""The configurator catalog: what the configurator shows, built in memory from records and settings.

Spec: docs/specs/single-source/SPEC.md. Three inputs, one catalog {schema, tree, entries}:
- records (core/records.py): the description of each thing, kept next to the thing;
- defaults/sections.json: the section tree (names, icons, order) and where rows without a record go;
- defaults/settings.json: only `default` and `editable`, only where they differ from the base value; written by the
  configurator page.
An absent `default` means the built-in value (BASE_DEFAULTS, or the source of a rule or skill); an absent `editable` means
true. The server is the only reader; the page never reads sources itself. Stdlib only."""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path

import core
import records

ROOT = Path(__file__).resolve().parents[1]
PATH = "defaults/settings.json"
SECTIONS_PATH = "defaults/sections.json"
SCHEMA = "socratex-configurator/v1"              # the catalog
SETTINGS_SCHEMA = "socratex-settings/v1"         # the settings file
SCHEMA_FILE = Path(__file__).resolve().parent / "configurator.schema.json"
KINDS = records.KINDS
INSTALL_KINDS = ("hook", "plugin", "pack")        # carry an `install` object (core/installdata.py); a hook is also an option
OPTION_KINDS = ("extension", "profile", "hook")   # a switch each
BASE_DEFAULTS = {"extension": False, "profile": False, "hook": True, "panel": False}   # a setting equal to it is not stored
FLOW_PREFIX = "flow-setting."
FLOW_FILES = "files."
# The base value of each flow setting (title and description live in the records). Choices and validation: core/flowcfg.py.
FLOW_SEEDS = {
    "small_tasks": "skip",
    "doc_channels": "configured",
    "files.intention": {"where": "repo", "path": "docs/tasks/_intentions/{date}_{name}/INTENTION.md", "commit": "ask"},
    "files.summary": {"where": "repo", "path": "docs/tasks/_intentions/{date}_{name}/SUMMARY.md", "commit": "ask"},
    "files.task-intention": {"where": "repo", "path": "docs/tasks/{date}_{name}/INTENTION.md", "commit": "ask"},
    "files.spec": {"where": "repo", "path": "docs/tasks/{date}_{name}/SPEC.md", "commit": "ask"},
    "files.plan": {"where": "repo", "path": "docs/tasks/{date}_{name}/PLAN.md", "commit": "ask"},
}
LEVELS = ("always", "on-demand", "off")
TEXT_KEYS = ("title", "description", "tooltip")     # hand-written text of a record (UCE style)
SHOWN_KEYS = TEXT_KEYS + ("covers",)                # what the page reads; `covers` is the hand-written list of the hover
EDITED_KEYS = ("default", "editable")          # the only fields `configure --defaults` may write, and the only settings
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


def entry_id(kind: str, name: str) -> str:
    """The manifest id of an option or flow setting: plain names (an extension `spec`, an action `spec`) would collide."""
    return f"{FLOW_PREFIX}{name}" if kind == "flow-setting" else f"{kind}.{name}"


def _problems(data: object, base: Path, check_sources: bool) -> list[str]:
    import core
    if not isinstance(data, dict):
        return ["top level must be an object"]
    out = core.validate(data, json.loads(SCHEMA_FILE.read_text(encoding="utf-8")), "$")
    if out:
        return out
    claimed: dict[str, str] = {}
    for ident, entry in data["entries"].items():
        if entry["kind"] == "rule" and "default" in entry and entry["default"] not in LEVELS:
            out.append(f"entry '{ident}': default must be one of {list(LEVELS)}")
        if entry["kind"] == "action" and "default" in entry and not isinstance(entry["default"], bool):
            out.append(f"entry '{ident}': an action default must be true or false")
        source = entry.get("source", "")
        if check_sources and _checkable(source) and not (base / source).exists():
            out.append(f"entry '{ident}': source '{source}' does not exist")
        out += _option_problems(ident, entry)
        out += _install_problems(ident, entry)
        if entry["kind"] == "rule" and source:
            other = claimed.setdefault(ident, source)
            if other != source:
                out.append(f"entry '{ident}' is claimed by two sources")
    return out


def _install_problems(ident: str, entry: dict) -> list[str]:
    kind = entry["kind"]
    if kind not in INSTALL_KINDS:
        return [f"entry '{ident}': only a hook, plugin or pack has install data"] if "install" in entry else []
    if not ident.startswith(kind + "."):
        return [f"entry '{ident}': the id of a {kind} starts with '{kind}.'"]
    if "install" not in entry:
        return [f"entry '{ident}': a {kind} needs install data"]
    import installdata
    return installdata.problems(kind, ident[len(kind) + 1:], entry["install"])


def _option_problems(ident: str, entry: dict) -> list[str]:
    kind = entry["kind"]
    if kind in OPTION_KINDS:
        if not ident.startswith(kind + "."):
            return [f"entry '{ident}': the id of a {kind} starts with '{kind}.'"]
        return [] if isinstance(entry.get("default"), bool) else [f"entry '{ident}': default must be true or false (there is no built-in value)"]
    if kind != "flow-setting":
        return []
    import flowcfg
    name = ident[len(FLOW_PREFIX):] if ident.startswith(FLOW_PREFIX) else ""
    if name not in FLOW_SEEDS:
        return [f"entry '{ident}': unknown flow setting"]
    value = entry.get("default")
    if name == "small_tasks":
        ok = value in flowcfg.SMALL_TASKS
    elif name == "doc_channels":
        ok = value in flowcfg.CHANNEL_MODES
    else:
        kind_name = name[len(FLOW_FILES):]
        ok = isinstance(value, dict) and set(value) == {"where", "path", "commit"} and \
            not flowcfg.validate_policy({"files": {kind_name: value}}, ident)
    return [] if ok else [f"entry '{ident}': bad default {value!r}"]


def read_settings(root: Path | None = None) -> dict[str, dict]:
    """{id: {default?, editable?}} of defaults/settings.json; a bare checkout has none. Raises ManifestError."""
    try:
        text = path(root).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ManifestError(f"cannot read {path(root)}: {exc}") from exc
    data = parse(text)
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, dict) or not all(isinstance(e, dict) for e in entries.values()):
        raise ManifestError(f"{PATH}: expected {{\"entries\": {{id: {{default, editable}}}}}}")
    extra = [f"'{i}' ({', '.join(sorted(set(e) - set(EDITED_KEYS)))})" for i, e in entries.items() if set(e) - set(EDITED_KEYS)]
    if extra:
        raise ManifestError(f"{PATH} holds only {list(EDITED_KEYS)}; descriptions belong to the record of the thing: " + ", ".join(extra[:4]))
    return entries


def sections(root: Path | None = None) -> dict:
    """The tree of defaults/sections.json ({fallback, unlisted, rows, features}); empty when the file is absent."""
    target = _base(root) / SECTIONS_PATH
    if not target.is_file():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"), object_pairs_hook=_pairs)
    except (OSError, ValueError) as exc:
        raise ManifestError(f"cannot read {SECTIONS_PATH}: {exc}") from exc
    return {k: v for k, v in data.items() if k not in ("schema", "note")}


def _with_base(record: dict, ident: str) -> dict:
    kind = record["kind"]
    if kind in BASE_DEFAULTS:
        return {**record, "default": BASE_DEFAULTS[kind]}
    if kind == "flow-setting" and ident[len(FLOW_PREFIX):] in FLOW_SEEDS:
        return {**record, "default": FLOW_SEEDS[ident[len(FLOW_PREFIX):]]}
    return dict(record)


def _merge(root: Path | None) -> dict[str, dict]:
    """{id: record + settings}. A setting of an unknown id changes nothing (`sox check` reports it)."""
    found = records.collect(root)[0]
    settings = read_settings(root)
    return {i: {**_with_base(record, i), **settings.get(i, {})} for i, record in found.items()}


@core.memoized
def load(root: Path | None = None, check_sources: bool = True) -> dict:
    """The validated catalog {schema, tree, entries}. Raises ManifestError with the first problems; a record that cannot be
    read is left out and reported by records.problems."""
    tree = sections(root) or {"fallback": "other", "features": []}
    data = {"schema": SCHEMA, "tree": tree, "entries": _merge(root)}
    problems = _problems(data, _base(root), check_sources)
    if problems:
        raise ManifestError("the catalog is not valid:\n- " + "\n- ".join(problems[:10]))
    return data


@core.memoized
def rule_levels(root: Path | None = None) -> dict:
    """{ids: {id: level}, when: {id: condition}, locked: [id]} of the rule entries; a bare checkout (no manifest) has none."""
    if not exists(root):
        return {"ids": {}, "when": {}, "locked": [], "per_project": []}
    entries = load(root, check_sources=False)["entries"]
    rules = {i: e for i, e in entries.items() if e["kind"] == "rule"}
    return {"ids": {i: e["default"] for i, e in rules.items() if "default" in e},
            "when": {i: e["when"] for i, e in rules.items() if e.get("when")},
            "locked": sorted(i for i, e in entries.items() if e.get("editable") is False),
            "per_project": sorted(i for i, e in rules.items() if e.get("per_project"))}


def locked_ids(root: Path | None = None) -> set[str]:
    """Ids (rules and actions) whose entry says `editable: false`."""
    return set(rule_levels(root)["locked"]) if exists(root) else set()


def action_entries(root: Path | None = None) -> dict[str, dict]:
    if not exists(root):
        raise ManifestError(f"{PATH} is missing")
    return {i: e for i, e in load(root, check_sources=False)["entries"].items() if e["kind"] == "action"}


_LIGHT: dict = {}


def light(root: Path | None = None) -> dict:
    """{id: entry} without the schema check, cached by file stamps: for run-time reads (hooks, config resolution) that must
    stay cheap. A broken settings file raises ManifestError (callers decide to fail open)."""
    try:
        stat = path(root).stat()
        own = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        own = ()
    key = (str(path(root)), own, records.stamp(root))
    if _LIGHT.get("key") != key:
        _LIGHT.update(key=key, entries=_merge(root))
    return _LIGHT["entries"]


def option_entries(kind: str, root: Path | None = None) -> dict[str, dict]:
    """{name: entry} of one option kind (extension, profile, hook)."""
    prefix = kind + "."
    return {i[len(prefix):]: e for i, e in light(root).items() if e.get("kind") == kind and i.startswith(prefix)}


def option_defaults(kind: str, root: Path | None = None) -> dict[str, bool]:
    return {n: bool(e["default"]) for n, e in option_entries(kind, root).items() if isinstance(e.get("default"), bool)}


def option_locked(kind: str, root: Path | None = None) -> set[str]:
    return {n for n, e in option_entries(kind, root).items() if e.get("editable") is False}


def flow_defaults(root: Path | None = None) -> dict:
    """{small_tasks, doc_channels, files: {kind: {where, path, commit}}} from the flow-setting entries; a setting without an entry
    (bare checkout) takes its seed."""
    entries = light(root)

    def value(name: str) -> object:
        entry = entries.get(FLOW_PREFIX + name)
        return entry["default"] if entry and "default" in entry else FLOW_SEEDS[name]
    files = {n[len(FLOW_FILES):]: dict(value(n)) for n in FLOW_SEEDS if n.startswith(FLOW_FILES)}
    return {"small_tasks": value("small_tasks"), "doc_channels": value("doc_channels"), "files": files}


def flow_locked(root: Path | None = None) -> set[str]:
    """Flow setting names (`small_tasks`, `doc_channels`, `files.spec`) whose entry says `editable: false`."""
    return {i[len(FLOW_PREFIX):] for i, e in light(root).items() if e.get("kind") == "flow-setting" and e.get("editable") is False}


def option_texts(root: Path | None = None) -> dict[str, dict]:
    """{entry id: {title, description}} of the option and pack entries (what the page shows)."""
    return {i: {k: e[k] for k in SHOWN_KEYS if k in e} for i, e in light(root).items() if e.get("kind") in OPTION_KINDS + ("pack",)}


# ---------- sync ----------

def derive_covers(text: str) -> list[str]:
    """Hover list of a row without an entry (owner-private source): its sub-headings, else its bullets, else its lines; at most 12."""
    lines = [line.strip() for line in text.splitlines()]
    found = [line.lstrip("#").strip() for line in lines if line.startswith("## ")]
    found = found or [line[2:] for line in lines if line.startswith("- ")]
    found = found or [line for line in lines if line and not line.startswith(("#", "---", "<!--", "{", "}"))]
    short = [" ".join(line.replace("**", "").replace("`", "").split()[:12]) for line in found]
    return [line for line in short if line][:12]


def derive_summary(text: str) -> str:
    """The frontmatter description, else the first content line (heading and markdown marks dropped), at most 170 chars;
    empty for JSON. Only `sync` and rows that have no entry (owner-private sources) use it."""
    lines = text.strip().splitlines()
    if lines and lines[0].startswith(("{", "[{")):
        return ""
    if lines and lines[0] == "---" and "---" in lines[1:]:
        end = lines.index("---", 1)
        front = [line.partition(":")[2].strip() for line in lines[1:end] if line.startswith("description:")]
        lines = front[:1] + lines[end + 1:]
    for line in lines:
        line = line.strip().lstrip("-*> ").strip()
        if line and not line.startswith("#") and not line.startswith("|---"):
            line = line.replace("**", "").replace("`", "")
            line = line[:-1] + "." if line.endswith(":") else line
            return line if len(line) <= 170 else line[:167].rstrip() + "..."
    return ""


def derive_texts(kind: str, title: str, text: str, source: str = "") -> dict:
    """The automatic {title, description, tooltip} of a rule (kind `rule`) or a whole-file block (kind `file`)."""
    description = derive_summary(text) or title
    if kind == "rule":
        tooltip = "\U0001F4DC " + (description or source)
    else:
        tooltip = "\U0001F4C4 " + (title[:1].upper() + title[1:] if title else "File") + "."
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


def source_rules(root: Path | None = None) -> dict[str, str]:
    """{rule id: source file} of every tracked rule."""
    return {i: info["source"] for i, info in source_info(root).items()}


@core.memoized
def texts(root: Path | None = None) -> dict[str, dict]:
    """{id: {title, description, tooltip}} of the rule entries that carry text (what the page shows)."""
    if not exists(root):
        return {}
    return {i: {k: e[k] for k in SHOWN_KEYS if k in e} for i, e in load(root, check_sources=False)["entries"].items()
            if e["kind"] == "rule"}


def source_actions(root: Path | None = None) -> dict[str, str]:
    """{action id: instruction file} of the skills found on disk."""
    import actions
    return {name: info["file"] for name, info in actions.discover(root).items()}


def source_options(root: Path | None = None) -> set[str]:
    """Entry ids of every tracked extension, profile, hook, pack and flow setting the sources have."""
    import extensions as ext
    import hookswitch
    import options
    base = _base(root)
    out = {entry_id("extension", n) for n, meta in ext.load_manifests(root).items() if meta["_layer"] == "shipped"}
    out |= {entry_id("profile", n) for n in options.profiles(root)}
    out |= {entry_id("hook", meta["name"]) for meta in hookswitch.inventory(root)}
    out |= {entry_id("pack", p.parent.name) for p in (base / "packs").glob("*/pack.json")}
    return out | {entry_id("flow-setting", name) for name in FLOW_SEEDS}


def unregistered(root: Path | None = None) -> list[str]:
    """Ids found in the sources that have no record."""
    entries = records.collect(root)[0]
    wanted = set(source_rules(root)) | set(source_actions(root)) | set(source_options(root))
    return sorted(wanted - set(entries))


# ---------- editing the defaults ----------

def apply_defaults(root: Path | None, changes: dict, expect_hash: str, hard_locked: set[str] = frozenset()) -> dict:
    """Write `default` and `editable` of existing entries. `changes`: {id: {"default": value | None, "editable": bool}}
    (None removes `default`, so the built-in value applies). Nothing else of the file changes: the text is the canonical dump
    and an unknown id, key or value is an error before anything is written. A backup of the old file goes first.
    Raises ManifestError (message starts with 'conflict:' when the file changed since the page loaded)."""
    target = path(root)
    text = target.read_text(encoding="utf-8") if target.is_file() else dumps({"schema": SETTINGS_SCHEMA, "entries": {}})
    if file_hash(root) != expect_hash:
        raise ManifestError("conflict: the manifest changed on disk since the page loaded; reload the page")
    data = parse(text)
    stored = read_settings(root)
    if dumps(data) != text:
        raise ManifestError(f"conflict: {PATH} is not in the canonical JSON format (2 spaces, UTF-8, final newline)")
    entries = load(root, check_sources=False)["entries"]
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
        if "default" in change and change["default"] is None and (entry["kind"] in OPTION_KINDS or entry["kind"] == "flow-setting"):
            problems.append(f"{ident}: this entry has no built-in value; give a default")
        elif "default" in change and change["default"] is not None:
            if entry["kind"] in OPTION_KINDS + ("flow-setting",):
                problems += _option_problems(ident, {**entry, "default": change["default"]})
                if entry["kind"] == "extension" and change["default"] is True and _extension_kind(ident, root) == "ref":
                    problems.append(f"{ident}: a reference pack is never enabled by default")
            else:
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
        if "default" in change and entry["kind"] in OPTION_KINDS + ("flow-setting", "panel"):
            entry["default"] = change["default"]                # no built-in value to compare with: the default is always stored
        elif "default" in change:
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
            _store(stored, ident, entry)
    new_text = dumps({**data, "entries": stored})
    errors = _problems({"schema": SCHEMA, "tree": sections(root) or {"fallback": "other", "features": []}, "entries": entries},
                       _base(root), False)
    if errors:
        raise ManifestError("the result is not valid: " + "; ".join(errors[:4]))
    backup = None
    if new_text != text:
        backup = _backup(target, _base(root)) if target.is_file() else None
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(new_text, encoding="utf-8", newline="\n")
        tmp.replace(target)
    return {"changed": touched, "backup": str(backup) if backup else None}


def _store(stored: dict, ident: str, entry: dict) -> None:
    """Keep only what differs from the base value of the kind."""
    base = _with_base({"kind": entry["kind"]}, ident)
    kept = {k: entry[k] for k in EDITED_KEYS if k in entry and (k != "default" or k not in base or entry[k] != base[k])}
    if kept:
        stored[ident] = kept
    else:
        stored.pop(ident, None)


def _extension_kind(ident: str, root: Path | None) -> str:
    import extensions as ext
    name = ident.split(".", 1)[1]
    return ext.load_manifests(root).get(name, {}).get("kind", "")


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
    out = folder / f"settings-{time.strftime('%Y%m%d-%H%M%S')}.json"
    shutil.copy2(target, out)
    return out
