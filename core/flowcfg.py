"""Flow settings of a project (docs/specs/flow-pipeline/SPEC.md): where the pipeline files go, which documentation channels exist,
what Flow does with small tasks, and the one `Flow settings` line the compiler adds when the master switch is on.

Two files live in the project's data folder (`.socratex-ai/` for storage repo, `local/projects/<key>/` for storage local):
  flow-files.json     schema socratex-flow-files/v1: per kind where it is written (repo, local, none), a path template, a commit policy
  doc-channels.json   schema socratex-doc-channels/v1: the documentation channels (skill, folder, command) read and written by Flow
Both are optional: without them every file goes to `docs/tasks/` in the repo. Stdlib only."""

from __future__ import annotations

import json
import re
from datetime import date as _date
from pathlib import Path

import knowledge
import manifest

FILES_NAME = "flow-files.json"
CHANNELS_NAME = "doc-channels.json"
FILES_SCHEMA = "socratex-flow-files/v1"
CHANNELS_SCHEMA = "socratex-doc-channels/v1"
KINDS = ("intention", "task-intention", "spec", "plan", "summary")
WHERE = ("repo", "local", "none")
COMMIT = ("yes", "no", "ask")
SMALL_TASKS = ("skip", "ask", "run", "lite")
CHANNEL_MODES = ("configured", "auto")
CHANNEL_KINDS = ("skill", "folder", "command")
CHANNEL_RW = ("read", "write", "both")
MASTER = "flow.master"
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]*")           # used with fullmatch: no trailing newline slips through
TOKENS = ("{date}", "{name}", "{kind}")
LEVELS = ("always", "on-demand", "off")


class FlowCfgError(Exception):
    """A Flow setting or one of the two project files is invalid (the message names the file and the field)."""


# ---------- settings from the config ----------

def defaults(root: Path | None = None) -> dict:
    """{small_tasks, doc_channels, files: {kind: {where, path, commit}}}: the flow-setting entries of defaults/configurator.json."""
    try:
        return manifest.flow_defaults(root)
    except manifest.ManifestError as exc:
        raise FlowCfgError(str(exc)) from exc


def settings(values: dict, root: Path | None = None) -> dict:
    """{small_tasks, doc_channels}: the config over the manifest defaults; the config schema already limits the values."""
    section = values.get("flow") or {}
    base = defaults(root)
    small = section.get("small_tasks", base["small_tasks"])
    channels = section.get("doc_channels", base["doc_channels"])
    if small not in SMALL_TASKS:
        raise FlowCfgError(f"flow.small_tasks must be one of {list(SMALL_TASKS)}, not '{small}'")
    if channels not in CHANNEL_MODES:
        raise FlowCfgError(f"flow.doc_channels must be one of {list(CHANNEL_MODES)}, not '{channels}'")
    return {"small_tasks": small, "doc_channels": channels}


def master_on(values: dict, root: Path | None = None) -> bool:
    """Whether flow.master is always on: its own id in the config, else the built-in table. Groups and layers never switch it."""
    load = ((values.get("compile") or {}).get("load")) or {}
    level = (load.get("ids") or {}).get(MASTER)
    try:
        table = manifest.rule_levels(root)
    except manifest.ManifestError:
        table = {"ids": {}, "locked": []}
    if level and MASTER not in table["locked"]:          # a choice for a not editable master is ignored
        return level == "always"
    return table["ids"].get(MASTER, "off") == "always"


# ---------- the two project files ----------

def _read(path: Path, schema: str) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FlowCfgError(f"{path}: not valid JSON ({exc})") from exc
    if not isinstance(data, dict) or data.get("schema") != schema:
        raise FlowCfgError(f"{path}: top level must be an object with schema '{schema}'")
    return data


def validate_policy(data: dict, where: str = FILES_NAME) -> list[str]:
    """Problems of a flow-files.json document (empty list: valid)."""
    errors = [f"{where}: unknown key '{k}'" for k in sorted(set(data) - {"schema", "files"})]
    files = data.get("files", {})
    if not isinstance(files, dict):
        return errors + [f"{where}: 'files' must be an object"]
    for kind, entry in files.items():
        if kind not in KINDS:
            errors.append(f"{where}: unknown kind '{kind}' (allowed: {', '.join(KINDS)})")
            continue
        if not isinstance(entry, dict):
            errors.append(f"{where}: files.{kind} must be an object")
            continue
        errors += [f"{where}: files.{kind}: unknown key '{k}'" for k in sorted(set(entry) - {"where", "path", "commit"})]
        if entry.get("where", "repo") not in WHERE:
            errors.append(f"{where}: files.{kind}.where must be one of {list(WHERE)}")
        if entry.get("commit", "ask") not in COMMIT:
            errors.append(f"{where}: files.{kind}.commit must be one of {list(COMMIT)}")
        path = entry.get("path")
        if path is not None:
            if not isinstance(path, str) or not path.strip():
                errors.append(f"{where}: files.{kind}.path must be a non-empty string")
            elif path.startswith(("/", "\\")) or ".." in Path(path).parts or re.match(r"^[A-Za-z]:", path):
                errors.append(f"{where}: files.{kind}.path must be relative and stay inside its folder")
            elif re.sub("|".join(re.escape(t) for t in TOKENS), "", path).count("{") or re.sub("|".join(re.escape(t) for t in TOKENS), "", path).count("}"):
                errors.append(f"{where}: files.{kind}.path may only use the plain tokens {{date}}, {{name}}, {{kind}}")
    return errors


def validate_channels(data: dict, where: str = CHANNELS_NAME) -> list[str]:
    """Problems of a doc-channels.json document (empty list: valid)."""
    errors = [f"{where}: unknown key '{k}'" for k in sorted(set(data) - {"schema", "channels"})]
    channels = data.get("channels", [])
    if not isinstance(channels, list):
        return errors + [f"{where}: 'channels' must be a list"]
    names = set()
    for number, entry in enumerate(channels, 1):
        tag = f"{where}: channels[{number}]"
        if not isinstance(entry, dict):
            errors.append(f"{tag} must be an object")
            continue
        errors += [f"{tag}: unknown key '{k}'" for k in sorted(set(entry) - {"name", "kind", "ref", "mode"})]
        if not isinstance(entry.get("name"), str) or not entry.get("name", "").strip():
            errors.append(f"{tag}: name is required")
        elif entry["name"] in names:
            errors.append(f"{tag}: duplicate name '{entry['name']}'")
        names.add(entry.get("name"))
        if entry.get("kind") not in CHANNEL_KINDS:
            errors.append(f"{tag}: kind must be one of {list(CHANNEL_KINDS)}")
        if not isinstance(entry.get("ref"), str) or not entry.get("ref", "").strip():
            errors.append(f"{tag}: ref is required")
        if entry.get("mode") not in CHANNEL_RW:
            errors.append(f"{tag}: mode must be one of {list(CHANNEL_RW)}")
    return errors


def load_policy(data_dir: Path, root: Path | None = None, values: dict | None = None) -> dict:
    """{kind: {where, path, commit}} for every kind: the project's entries over `flow.files` of the config `values` (preset,
    group) over the manifest defaults."""
    path = Path(data_dir) / FILES_NAME
    data = _read(path, FILES_SCHEMA) or {"files": {}}
    errors = validate_policy(data, str(path))
    if errors:
        raise FlowCfgError("; ".join(errors))
    out, base = {}, defaults(root)["files"]
    chosen = ((values or {}).get("flow") or {}).get("files") or {}
    errors = validate_policy({"files": chosen}, "flow.files")
    if errors:
        raise FlowCfgError("; ".join(errors))
    base = {kind: {**entry, **(chosen.get(kind) or {})} for kind, entry in base.items()}
    for kind in KINDS:
        entry = (data.get("files") or {}).get(kind) or {}
        out[kind] = {key: entry.get(key, base[kind][key]) for key in ("where", "path", "commit")}
    return out


def load_channels(data_dir: Path) -> list[dict]:
    path = Path(data_dir) / CHANNELS_NAME
    data = _read(path, CHANNELS_SCHEMA)
    if data is None:
        return []
    errors = validate_channels(data, str(path))
    if errors:
        raise FlowCfgError("; ".join(errors))
    return list(data.get("channels") or [])


# ---------- paths ----------

def resolve_path(kind: str, name: str, repo: Path, data_dir: Path, local_dir: Path, day: str | None = None,
                 new: bool = False, root: Path | None = None) -> dict:
    """Where one pipeline file goes. `where: none` -> path None. `new`: the folder is for a new task or intention, so a folder
    that already exists gets a numeric suffix (-2, -3) instead of being reused. A name or date outside the safe set is refused."""
    if kind not in KINDS:
        raise FlowCfgError(f"unknown kind '{kind}' (allowed: {', '.join(KINDS)})")
    if not NAME_RE.fullmatch(name or ""):
        raise FlowCfgError(f"name '{name}' must be lowercase letters, digits and dashes")
    day = day or _date.today().isoformat()
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise ValueError(day)
        _date.fromisoformat(day)
    except ValueError as exc:
        raise FlowCfgError(f"date '{day}' must be a real date, YYYY-MM-DD") from exc
    import core

    try:
        values = core.resolve(repo, root)["values"]
    except core.ConfigError as exc:
        raise FlowCfgError(str(exc)) from exc
    entry = load_policy(data_dir, root, values)[kind]
    result = {"kind": kind, "where": entry["where"], "commit": entry["commit"], "path": None}
    if entry["where"] == "none":
        return result
    base = Path(repo) if entry["where"] == "repo" else Path(local_dir)
    parts = entry["path"].split("/")
    unit = next((i for i, part in enumerate(parts) if "{name}" in part), len(parts) - 1)      # the folder or file named after the task
    for suffix in [""] + [f"-{n}" for n in range(2, 100)]:
        rel = entry["path"].replace("{date}", day).replace("{name}", name + suffix).replace("{kind}", kind)
        target = base / rel
        taken = base.joinpath(*rel.split("/")[:unit + 1])
        if not new or not taken.exists():
            break
    else:
        raise FlowCfgError(f"no free folder for '{name}' on {day}")
    result["path"] = str(target)
    result["exists"] = target.is_file()
    return result


def project_dirs(project: str, root: Path | None = None) -> tuple[str, Path, Path, Path]:
    """(key, repo, data folder, local folder) for a project argument (repo folder or key)."""
    repo, given = knowledge._split_project_arg(project)
    key = knowledge.project_key(repo, root) if repo is not None else given
    if not key:
        raise FlowCfgError(f"cannot tell which project '{project}' is (run `sox project init` first)")
    data_dir = knowledge.data_dir_quiet(key, root, repo)
    local_dir = knowledge.projects_dir(root) / key
    if repo is None:
        raise FlowCfgError("a repo folder is needed to resolve pipeline files (pass --project <repo folder>)")
    return key, Path(repo), data_dir, local_dir


# ---------- the Flow settings line ----------

def lines(values: dict, data_dir: Path, root: Path | None = None) -> list[str]:
    """Text lines for the compiled instructions: the settings the Flow steps refer to."""
    cfg = settings(values, root)
    policy = load_policy(data_dir, root, values)
    out = ["Flow settings (project):", f"- small tasks: {cfg['small_tasks']} (skip: do directly; ask: ask once; run: full pipeline; lite: PLAN, implementation, automated tests)"]
    if cfg["doc_channels"] == "auto":
        out.append("- documentation channels: auto (find them yourself: skills, ticket tools, doc folders; say which you used)")
    else:
        channels = load_channels(data_dir)
        if channels:
            out.append("- documentation channels (configured):")
            out += [f"  - {c['name']}: {c['kind']} `{c['ref']}`, {c['mode']}" for c in channels]
        else:
            out.append("- documentation channels: configured, none listed (skip documentation inject and update, say so in one line)")
    out.append("- pipeline files (resolve a path with `sox flow paths --project <repo> --kind <kind> --name <name> [--new]`):")
    for kind in KINDS:
        entry = policy[kind]
        where = "not written (summarize in chat only)" if entry["where"] == "none" else f"{entry['where']}: {entry['path']}, commit: {entry['commit']}"
        out.append(f"  - {kind}: {where}")
    return out
