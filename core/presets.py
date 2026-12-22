"""Presets: the user's own preference layer between the SocratexAI defaults and a project (docs/specs/configurator-presets/SPEC.md).

    socratex    the shipped SocratexAI defaults (defaults/configurator.json); no preset file
    <id>        local/presets/<id>.json: preference keys and the display `name`; the id (a UUID) never changes
One preset is starred (local/overrides/presets.json, `default`; without that file SocratexAI). A project picks another with
`preset` in local/projects/<key>/project.json; no field means the starred one, and so do folders without a project.
local/overrides/config.json holds the machine keys; `migrate` moves older preference keys out of it into a preset.

Stdlib only."""

from __future__ import annotations

import contextlib
import contextvars
import json
import re
import uuid
from pathlib import Path

import core
import knowledge

SOCRATEX = "socratex"
SOCRATEX_NAME = "SocratexAI"
MIGRATED_NAME = "Mine"
NAME_LIMIT = 60
_OLD_DEFAULT = "default"          # the former name of the layer in local/overrides/config.json: read as "no preset field"
_FALLBACK = contextvars.ContextVar("preset_fallback", default=False)
MACHINE_KEYS = ("adapter", "profile", "safety", "startup", "visual")     # `profile`: the old name of `adapter`
MACHINE_COMPILE_KEYS = ("global_load",)
_BAD_ID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.I)     # device names Windows keeps for itself
_CONTROL = re.compile(r"[\x00-\x1f]")


def _base(root: Path | None) -> Path:
    return Path(root) if root else core.ROOT


def check_id(ident: object) -> str:
    """The id itself when it is `socratex` or can be a preset file name, else ConfigError."""
    if (not isinstance(ident, str) or not ident.strip() or ident != ident.strip() or ident.endswith(".") or set(ident) == {"."}
            or _BAD_ID.search(ident) or _RESERVED.fullmatch(ident)):
        raise core.ConfigError(f"preset id {ident!r} is empty or cannot be a file name")
    return ident


def presets_dir(root: Path | None = None) -> Path:
    return _base(root) / "local" / "presets"


def machine_file(root: Path | None = None) -> Path:
    return _base(root) / "local" / "overrides" / "config.json"


def star_file(root: Path | None = None) -> Path:
    return _base(root) / "local" / "overrides" / "presets.json"


def path(ident: str, root: Path | None = None) -> Path:
    """The config file of a user preset (it may not exist)."""
    if check_id(ident) == SOCRATEX:
        raise core.ConfigError(f"the preset '{SOCRATEX_NAME}' has no preset file")
    return presets_dir(root) / f"{ident}.json"


def exists(ident: str, root: Path | None = None) -> bool:
    return ident == SOCRATEX or path(ident, root).is_file()


def star_of(root: Path | None = None) -> str | None:
    """The starred preset as the star file says it; None when nothing was ever starred."""
    file = star_file(root)
    if not file.is_file():
        return None
    try:
        ident = json.loads(file.read_text(encoding="utf-8"))["default"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise core.ConfigError(f"{file}: expected {{\"default\": \"<preset id>\"}} ({exc})") from exc
    ident = check_id(ident)
    return SOCRATEX if _FALLBACK.get() and not exists(ident, root) else ident


def starred(root: Path | None = None) -> str:
    return star_of(root) or SOCRATEX


def _field(key: str | None, root: Path | None) -> str | None:
    """The `preset` field of a project; None when the project follows the starred preset."""
    data = knowledge._quiet_project(knowledge.projects_dir(root) / key / "project.json") if key else None  # noqa: SLF001
    name = (data or {}).get("preset")
    return None if name == _OLD_DEFAULT else name


def chosen(key: str | None, root: Path | None = None) -> str | None:
    """The preset that applies to a project (`key` None: a folder without one). None: no field and nothing was ever starred,
    so local/overrides/config.json still applies as a whole (before `migrate`)."""
    name = _field(key, root)
    if name is not None and _FALLBACK.get() and (not isinstance(name, str) or not exists(name, root)):
        name = None
    return name if name is not None else star_of(root)


def of_project(key: str | None, root: Path | None = None) -> str:
    """The preset of a project: its `preset` field, else the starred one."""
    return chosen(key, root) or SOCRATEX


@contextlib.contextmanager
def fallback():
    """Inside, a missing preset reads as the starred one, a missing starred one as SocratexAI. For pages that must still open;
    compiling stays strict."""
    token = _FALLBACK.set(True)
    try:
        yield
    finally:
        _FALLBACK.reset(token)


def _raw(file: Path) -> dict:
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise core.ConfigError(f"{file}: {exc}") from exc
    if not isinstance(data, dict):
        raise core.ConfigError(f"{file}: top level must be an object")
    return data


def label(ident: str, root: Path | None = None) -> str:
    """The display name of a preset; a file without a readable `name` shows its id."""
    if ident == SOCRATEX:
        return SOCRATEX_NAME
    try:
        name = _raw(path(ident, root)).get("name")
    except core.ConfigError:
        name = None
    return name if isinstance(name, str) and name.strip() else ident


def list_presets(root: Path | None = None) -> list[dict]:
    """[{id, name}]: SocratexAI first, then the user presets by display name."""
    folder = presets_dir(root)
    ids = [p.stem for p in folder.glob("*.json")] if folder.is_dir() else []
    rows = [{"id": i, "name": label(i, root)} for i in ids if i.casefold() != SOCRATEX]
    return [{"id": SOCRATEX, "name": SOCRATEX_NAME}] + sorted(rows, key=lambda r: (r["name"].casefold(), r["id"]))


def project_keys(root: Path | None = None) -> list[str]:
    """Keys of the registered projects (a folder of local/projects with a project.json)."""
    folder = knowledge.projects_dir(root)
    return sorted((p.parent.name for p in folder.glob("*/project.json")), key=str.casefold) if folder.is_dir() else []


def users(ident: str, root: Path | None = None) -> list[str]:
    """Keys of the registered projects the preset applies to, chosen by their field or through the star."""
    return [k for k in project_keys(root) if of_project(k, root) == ident]


def followers(root: Path | None = None) -> list[str]:
    """Keys of the registered projects without a `preset` field: they change when another preset is starred."""
    return [k for k in project_keys(root) if _field(k, root) is None]


def machine_part(data: dict) -> dict:
    """What of local/overrides/config.json applies under a preset."""
    out = {k: v for k, v in data.items() if k in MACHINE_KEYS or k == "schema_version"}
    section = data.get("compile")
    kept = {k: v for k, v in section.items() if k in MACHINE_COMPILE_KEYS} if isinstance(section, dict) else {}
    return {**out, "compile": kept} if kept else out


def machine_keys_in(data: dict) -> list[str]:
    """Dotted names of the machine keys a layer sets (a preset may set none)."""
    section = data.get("compile")
    nested = [f"compile.{k}" for k in MACHINE_COMPILE_KEYS if isinstance(section, dict) and k in section]
    return [k for k in MACHINE_KEYS if k in data] + nested


def preference_part(data: dict) -> dict:
    """The layer without its machine keys."""
    out = {k: v for k, v in data.items() if k not in MACHINE_KEYS}
    section = out.get("compile")
    if isinstance(section, dict):
        out["compile"] = {k: v for k, v in section.items() if k not in MACHINE_COMPILE_KEYS}
        if not out["compile"]:
            del out["compile"]
    return out


def preference_keys(data: dict) -> list[str]:
    return sorted(set(preference_part(data)) - {"schema_version", "$schema"})


@core.memoized
def load(file: Path) -> dict:
    """Read and validate a preset file, without its display name; ConfigError names the file and the key."""
    data = core._legacy_adapter_key(_raw(file), file)  # noqa: SLF001
    data.pop("name", None)
    data = core._check_file_header(file, data, "config.schema.json", allow_directives=True)  # noqa: SLF001
    bad = machine_keys_in(data)
    if bad:
        raise core.ConfigError(f"{file}: a preset cannot set the machine-wide key(s) {', '.join(bad)}; "
                               "they belong in local/overrides/config.json")
    return data


def _dump(file: Path, data: dict) -> None:
    import compiler

    compiler._atomic_write(file, json.dumps(data, indent=2, ensure_ascii=False) + "\n")  # noqa: SLF001


def check_label(name: object, root: Path | None = None, own: str | None = None) -> str:
    """The display name when it is usable and no other preset has it (`own`: the preset being renamed)."""
    if not isinstance(name, str) or not name.strip() or name != name.strip() or len(name) > NAME_LIMIT or _CONTROL.search(name):
        raise core.ConfigError(f"preset name {name!r} is empty, too long (over {NAME_LIMIT}) or has spaces around it")
    taken = [r["name"] for r in list_presets(root) if r["id"] != own and r["name"].casefold() == name.casefold()]
    if taken:
        raise core.ConfigError(f"preset '{taken[0]}' already exists")
    return name


def add(name: str, data: dict, root: Path | None = None) -> str:
    """Write a new preset with these preferences; returns its id."""
    check_label(name, root)
    ident = uuid.uuid4().hex
    rest = {k: v for k, v in data.items() if k not in ("schema_version", "name")}
    _dump(path(ident, root), {"schema_version": data.get("schema_version", core.SUPPORTED_VERSION), "name": name, **rest})
    return ident


def create(name: str, source: str = SOCRATEX, root: Path | None = None) -> str:
    """A new preset with the preferences of `source`; returns its id."""
    if source == SOCRATEX:
        return add(name, {}, root)
    origin = path(source, root)
    if not origin.is_file():
        raise core.ConfigError(f"{origin}: preset '{source}' does not exist")
    return add(name, load(origin), root)


def rename(ident: str, name: str, root: Path | None = None) -> None:
    if ident == SOCRATEX:
        raise core.ConfigError(f"the preset '{SOCRATEX_NAME}' cannot be renamed")
    file = path(ident, root)
    if not file.is_file():
        raise core.ConfigError(f"{file}: preset '{ident}' does not exist")
    data = _raw(file)
    data["name"] = check_label(name, root, own=ident)
    _dump(file, data)


def star(ident: str, root: Path | None = None) -> None:
    """Make a preset the one of new projects, of projects without a `preset` field and of folders without a project."""
    if not exists(check_id(ident), root):
        raise core.ConfigError(f"{path(ident, root)}: preset '{ident}' does not exist")
    _dump(star_file(root), {"default": ident})


def delete(ident: str, root: Path | None = None) -> None:
    """Remove a preset that no project uses and that is not starred."""
    if check_id(ident) == SOCRATEX:
        raise core.ConfigError(f"the preset '{SOCRATEX_NAME}' cannot be deleted")
    file = path(ident, root)
    if not file.is_file():
        raise core.ConfigError(f"{file}: preset '{ident}' does not exist")
    shown = label(ident, root)
    if starred(root) == ident:
        raise core.ConfigError(f"preset '{shown}' is the default one (starred); star another preset first")
    used = users(ident, root)
    if used:
        raise core.ConfigError(f"preset '{shown}' is used by: {', '.join(used)}; choose another preset for them first")
    file.unlink()


def migrate(root: Path | None = None) -> str | None:
    """Move the preference keys of local/overrides/config.json into a new starred preset, so the compiled output stays the
    same. Runs only while nothing was ever starred; returns the new id, or None when there was nothing to move. The old file
    is kept beside it as config.json.before-presets."""
    source = machine_file(root)
    if star_file(root).is_file() or not source.is_file():
        return None
    data = core.load_layer_file(source)          # an invalid file is an error before anything is written
    if not preference_keys(data):
        return None
    raw = _raw(source)
    name, number = MIGRATED_NAME, 1
    taken = {r["name"].casefold() for r in list_presets(root)}
    while name.casefold() in taken:
        number += 1
        name = f"{MIGRATED_NAME} {number}"
    source.with_name(source.name + ".before-presets").write_bytes(source.read_bytes())
    ident = add(name, preference_part(raw), root)
    star(ident, root)
    _dump(source, machine_part(raw))
    return ident
