"""Presets: the user's own preference layer between the SocratexAI defaults and a project (docs/specs/configurator-presets/SPEC.md).

    default   local/overrides/config.json, which also holds the machine keys
    <name>    local/presets/<name>.json, preference keys only; it replaces the preference keys of `default`, never adds to them
A project picks one with `preset` in local/projects/<key>/project.json; no field means `default`.

Stdlib only."""

from __future__ import annotations

import contextlib
import contextvars
import json
import re
from pathlib import Path

import core
import knowledge

DEFAULT = "default"
_FALLBACK = contextvars.ContextVar("preset_fallback", default=False)
MACHINE_KEYS = ("adapter", "profile", "safety", "startup", "visual")     # `profile`: the old name of `adapter`
MACHINE_COMPILE_KEYS = ("global_load",)
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.I)     # device names Windows keeps for itself


def _base(root: Path | None) -> Path:
    return Path(root) if root else core.ROOT


def check_name(name: object) -> str:
    """The name itself when it can be a preset file name, else ConfigError."""
    if (not isinstance(name, str) or not name.strip() or name != name.strip() or name.endswith(".") or set(name) == {"."}
            or _BAD_NAME.search(name) or _RESERVED.fullmatch(name)):
        raise core.ConfigError(f"preset name {name!r} is empty or cannot be a file name")
    return name


def presets_dir(root: Path | None = None) -> Path:
    return _base(root) / "local" / "presets"


def path(name: str, root: Path | None = None) -> Path:
    """The config file of a preset (it may not exist)."""
    if check_name(name) == DEFAULT:
        return _base(root) / "local" / "overrides" / "config.json"
    return presets_dir(root) / f"{name}.json"


def of_project(key: str | None, root: Path | None = None) -> str:
    """The preset named in local/projects/<key>/project.json, `default` without one."""
    data = knowledge._quiet_project(knowledge.projects_dir(root) / key / "project.json") if key else None  # noqa: SLF001
    name = (data or {}).get("preset")
    if name is None:
        return DEFAULT
    if _FALLBACK.get() and isinstance(name, str) and name != DEFAULT and not (presets_dir(root) / f"{name}.json").is_file():
        return DEFAULT
    return name


@contextlib.contextmanager
def fallback():
    """Inside, a project that names a missing preset reads as `default`. For pages that must still open; compiling stays strict."""
    token = _FALLBACK.set(True)
    try:
        yield
    finally:
        _FALLBACK.reset(token)


def list_presets(root: Path | None = None) -> list[str]:
    """`default` first, then the named presets by name."""
    folder = presets_dir(root)
    names = [p.stem for p in folder.glob("*.json")] if folder.is_dir() else []
    return [DEFAULT] + sorted((n for n in names if n.casefold() != DEFAULT), key=str.casefold)


def users(name: str, root: Path | None = None) -> list[str]:
    """Keys of the registered projects (a folder of local/projects with a project.json) that use the preset."""
    folder = knowledge.projects_dir(root)
    keys = [p.parent.name for p in folder.glob("*/project.json")] if folder.is_dir() else []
    return sorted((k for k in keys if of_project(k, root) == name), key=str.casefold)


def machine_part(data: dict) -> dict:
    """What of the `default` file still applies to a project that uses a named preset."""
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


def load(file: Path) -> dict:
    """Read and validate a named preset file; ConfigError names the file and the key."""
    data = core.load_layer_file(file)
    bad = machine_keys_in(data)
    if bad:
        raise core.ConfigError(f"{file}: a preset cannot set the machine-wide key(s) {', '.join(bad)}; "
                               "they belong in local/overrides/config.json")
    return data


def create(name: str, source: str = DEFAULT, root: Path | None = None) -> Path:
    """A new preset with the preferences of `source`; returns its file."""
    check_name(name)
    taken = [n for n in list_presets(root) if n.casefold() == name.casefold()]
    if taken:
        raise core.ConfigError(f"preset '{taken[0]}' already exists")
    origin = path(source, root)
    if origin.is_file():
        data = preference_part(core.load_layer_file(origin)) if source == DEFAULT else load(origin)
    elif source == DEFAULT:
        data = {"schema_version": core.SUPPORTED_VERSION}
    else:
        raise core.ConfigError(f"{origin}: preset '{source}' does not exist")
    import compiler

    target = path(name, root)
    compiler._atomic_write(target, json.dumps(data, indent=2, ensure_ascii=False) + "\n")  # noqa: SLF001
    return target


def delete(name: str, root: Path | None = None) -> None:
    """Remove a named preset that no project uses."""
    if check_name(name).casefold() == DEFAULT:
        raise core.ConfigError("the preset 'default' cannot be deleted")
    file = path(name, root)
    if not file.is_file():
        raise core.ConfigError(f"{file}: preset '{name}' does not exist")
    used = users(name, root)
    if used:
        raise core.ConfigError(f"preset '{name}' is used by: {', '.join(used)}; choose another preset for them first")
    file.unlink()
