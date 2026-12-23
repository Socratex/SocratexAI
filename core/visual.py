"""Visual switches (phase 7): which visual Claude elements are on, machine-wide.

The inventory is data (the panel records (claude/**/sox.json), schema core/visual.schema.json). The wanted state is the config section `visual`
(boolean per element id, owner layer); the real state is read from ~/.claude/settings.json, ~/.claude/plugins/installed_plugins.json
and ~/.config/side-stack/config.json. `plan` computes the exact changes, `apply` writes only these keys after a backup:
  - enabledPlugins[<plugin id>]                       (off = false, never uninstalls)
  - env.CLAUDE_CODE_PLUGIN_DIRS entries of known mods  (flow-panel, task-bar)
  - pluginConfigs["lot-map@sox-local"]                 (dropped when lot-map is off)
  - the `order` list of side-stack's config            (the managed names only)
Every other key of settings.json stays byte for byte (the file must be in the canonical 2-space JSON layout, else apply refuses).
A switch never installs; a missing plugin is reported as not installed with its install command."""

from __future__ import annotations

import hashlib
import json
import re
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import core
import manifest

ROOT = Path(__file__).resolve().parents[1]
LOT_MAP_CONFIG = {"options": {"guardedHooks": False}}
LOT_MAP_ID = "lot-map@sox-local"
CANONICAL_ORDER = ["lot-map", "flow-panel"]
ENV_CLAUDE_DIR = "SOX_CLAUDE_DIR"
ENV_SIDE_STACK_DIR = "SOX_SIDE_STACK_DIR"


class VisualError(Exception):
    pass


def _backup() -> object:
    import sys
    sys.path.insert(0, str(ROOT / "modules" / "tools" / "scripts"))
    import backup
    return backup.backup("visual")


@dataclass
class Paths:
    """Every place the module reads or writes; tests point all of it at a temp folder."""
    claude_dir: Path
    side_stack_dir: Path
    root: Path = ROOT
    backup_fn: Callable[[], object] = field(default=_backup)

    @property
    def settings(self) -> Path:
        return self.claude_dir / "settings.json"

    @property
    def installed_plugins(self) -> Path:
        return self.claude_dir / "plugins" / "installed_plugins.json"

    @property
    def side_stack_config(self) -> Path:
        return self.side_stack_dir / "config.json"

    @property
    def owner_config(self) -> Path:
        return self.root / "local" / "overrides" / "config.json"

    @property
    def install_prefs(self) -> Path:
        return self.root / "local" / "install.json"


def default_paths(root: Path | None = None) -> Paths:
    """Paths of this machine; the environment variables SOX_CLAUDE_DIR and SOX_SIDE_STACK_DIR redirect them (tests, copies)."""
    base = Path(root) if root else ROOT
    claude = os.environ.get(ENV_CLAUDE_DIR)
    if not claude:
        try:
            claude = json.loads((base / "local" / "install.json").read_text(encoding="utf-8")).get("claude_dir") or ""
        except (OSError, ValueError):
            claude = ""
    side = os.environ.get(ENV_SIDE_STACK_DIR) or str(Path.home() / ".config" / "side-stack")
    return Paths(Path(claude or Path.home() / ".claude"), Path(side), base)


# ---------- inventory and wanted state ----------

def inventory(root: Path | None = None) -> list[dict]:
    """The panel records (kind `panel`) in their `order`, each with its shipped default."""
    base = Path(root) if root else ROOT
    try:
        entries = manifest.light(base)
    except manifest.ManifestError as exc:
        raise VisualError(str(exc)) from exc
    panels = sorted(((i, e) for i, e in entries.items() if e.get("kind") == "panel"), key=lambda p: (p[1].get("order", 0), p[0]))
    elements = [{"id": i.split(".", 1)[1], "title": e.get("title", ""), "description": e.get("description", ""),
                 **({"covers": e["covers"]} if "covers" in e else {}), **e.get("element", {}), "default": bool(e.get("default"))}
                for i, e in panels]
    schema = json.loads((Path(__file__).resolve().parent / "visual.schema.json").read_text(encoding="utf-8"))
    problems = core.validate({"schema": "socratex-visual/v1", "elements": elements}, schema, "$")
    if problems:
        raise VisualError("panel records: " + "; ".join(problems))
    return elements


def toggleable(element: dict) -> bool:
    return element.get("toggle", True)


def ship_defaults(values: dict[str, bool], root: Path | None = None) -> bool:
    """Write the shipped default of the given switches into the settings file; True when changed."""
    base = Path(root) if root else ROOT
    known = {e["id"] for e in inventory(base) if toggleable(e)}
    if not set(values) <= known or not all(isinstance(v, bool) for v in values.values()):
        raise VisualError("visual: expected {switch id: true|false}")
    try:
        result = manifest.apply_defaults(base, {f"panel.{n}": {"default": v} for n, v in values.items()}, manifest.file_hash(base))
    except manifest.ManifestError as exc:
        raise VisualError(str(exc)) from exc
    return bool(result["changed"])


def wanted(root: Path | None = None) -> dict[str, bool]:
    """Config value (machine-wide layers only) per toggleable element, the inventory default where the config is silent."""
    values = core.resolve(None, Path(root) if root else None)["values"].get("visual", {})
    return {e["id"]: bool(values.get(e["id"], e["default"])) for e in inventory(root) if toggleable(e)}


def configured(root: Path | None = None) -> dict[str, bool]:
    """Only the elements the owner explicitly set (empty when the section is absent)."""
    return dict(core.resolve(None, Path(root) if root else None)["values"].get("visual", {}))


# ---------- reading the real state ----------

def _read_json(path: Path, what: str) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return {}
    except ValueError as exc:
        raise VisualError(f"{path} is not valid JSON ({exc}); fix it by hand first") from exc
    if not isinstance(data, dict):
        raise VisualError(f"{path}: top level must be an object")
    return data


def _norm(entry: str) -> str:
    return os.path.normpath(entry.strip()).replace("\\", "/").rstrip("/")


def split_dirs(value: str | None) -> list[str]:
    return [part for part in (value or "").split(os.pathsep) if part.strip()]


def merge_dirs(current: str | None, fragment: str | None) -> str | None:
    """CLAUDE_CODE_PLUGIN_DIRS after an install merge: the entries already there (also other mods) plus the ones the install adds."""
    have = split_dirs(current)
    for entry in split_dirs(fragment):
        if _norm(entry) not in {_norm(x) for x in have}:
            have.append(entry)
    return os.pathsep.join(have) or None


def _mod_entry(element: dict, paths: Paths) -> str:
    return (paths.root / element["mod_dir"]).as_posix()


def _plugin_installed(element: dict, paths: Paths, settings: dict) -> bool:
    plugins = _read_json(paths.installed_plugins, "plugins")
    if plugins:
        return element["plugin_id"] in (plugins.get("plugins") or {})
    return element["plugin_id"] in (settings.get("enabledPlugins") or {})


def element_state(element: dict, paths: Paths, settings: dict) -> str:
    """on, off, not-installed or info (a read-only setting)."""
    kind = element["kind"]
    if kind == "plugin":
        if not _plugin_installed(element, paths, settings):
            return "not-installed"
        return "on" if (settings.get("enabledPlugins") or {}).get(element["plugin_id"]) is True else "off"
    if kind == "mod":
        if not (paths.root / element["mod_dir"]).is_dir():
            return "not-installed"
        entries = {_norm(x) for x in split_dirs((settings.get("env") or {}).get("CLAUDE_CODE_PLUGIN_DIRS"))}
        return "on" if _norm(_mod_entry(element, paths)) in entries else "off"
    return "info"


def listing(paths: Paths | None = None) -> list[dict]:
    """The inventory with the real state, the wanted state and the mismatch (what `sox visual list` and the page show)."""
    paths = paths or default_paths()
    settings = _read_json(paths.settings, "settings")
    want = wanted(paths.root)
    rows = []
    for element in inventory(paths.root):
        state = element_state(element, paths, settings)
        row = {"id": element["id"], "title": element["title"], "kind": element["kind"], "key": element["settings_key"],
               "description": element["description"], "covers": element.get("covers", []), "depends": element["depends"], "install": element["install"],
               "toggle": toggleable(element), "state": state, "wanted": want.get(element["id"]), "default": element["default"], "extension": element.get("extension")}
        if element["kind"] == "setting":
            row["value"] = settings.get(element["setting_key"])
        row["mismatch"] = bool(row["toggle"] and state in ("on", "off") and (state == "on") != row["wanted"])
        row["note"] = _note(row, want)
        rows.append(row)
    return rows


def _note(row: dict, want: dict[str, bool]) -> str:
    if row["state"] == "not-installed":
        return "not installed: " + ("; ".join(row["install"]) if row["install"] else "no install command known")
    if row["toggle"] and row["wanted"]:
        missing = [d for d in row["depends"] if want.get(d["id"]) is False]
        if missing:
            return "depends on " + ", ".join(d["id"] for d in missing) + " (switched off)"
    return ""


# ---------- planning ----------

def _canonical_text(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _read_canonical(path: Path) -> tuple[dict, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}, ""
    data = _read_json(path, "file")
    if _canonical_text(data) != text:
        raise VisualError(f"{path} is not in the canonical JSON layout (2 spaces, UTF-8, final newline); "
                          "applying would reformat other keys, so nothing was changed")
    return data, text


def _install_pref_panel_stack(paths: Paths) -> bool:
    try:
        return bool(json.loads(paths.install_prefs.read_text(encoding="utf-8")).get("panel_stack"))
    except (OSError, ValueError):
        return False


def plan(desired: dict[str, bool] | None = None, paths: Paths | None = None) -> dict:
    """What `apply` would change, without writing. Returns {changes, skipped, settings_text, side_stack_text, id}.
    `desired` maps element id -> bool; elements it does not name keep their wanted value from the config."""
    paths = paths or default_paths()
    known = {e["id"]: e for e in inventory(paths.root) if toggleable(e)}
    want = wanted(paths.root)
    for key, value in (desired or {}).items():
        if key not in known:
            raise VisualError(f"unknown visual element '{key}'")
        if not isinstance(value, bool):
            raise VisualError(f"visual element '{key}' must be true or false")
        want[key] = value
    settings, settings_text = _read_canonical(paths.settings)
    new = json.loads(json.dumps(settings))
    changes: list[dict] = []
    skipped: list[dict] = []

    def record(file: str, key: str, before: object, after: object) -> None:
        if before != after:
            changes.append({"file": file, "key": key, "before": before, "after": after})

    for ident, element in known.items():
        state = element_state(element, paths, settings)
        if state == "not-installed":
            skipped.append({"id": ident, "reason": "not installed", "install": element["install"]})
            continue
        on = want[ident]
        if element["kind"] == "plugin":
            _plan_plugin(element, on, state, new, paths, record)
        elif element["kind"] == "mod":
            _plan_mod(element, on, new, paths, record)
    side_data, side_text = _plan_side_stack(known, want, settings, paths, record)
    out_settings = _canonical_text(new) if new != settings else settings_text
    out_side = _canonical_text(side_data) if side_data is not None else None
    ident = hashlib.sha256(json.dumps(changes, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return {"changes": changes, "skipped": skipped, "settings_text": out_settings, "settings_before": settings_text,
            "side_stack_text": out_side, "side_stack_before": side_text, "id": ident, "wanted": want}


def _plan_plugin(element: dict, on: bool, state: str, new: dict, paths: Paths, record: Callable) -> None:
    key = element["plugin_id"]
    plugins = new.get("enabledPlugins") if isinstance(new.get("enabledPlugins"), dict) else {}
    if on and plugins.get(key) is not True:
        record("settings.json", f"enabledPlugins[{key}]", plugins.get(key, "(absent)"), True)
        new.setdefault("enabledPlugins", plugins)[key] = True
    elif not on and key in plugins and plugins[key] is not False:
        record("settings.json", f"enabledPlugins[{key}]", plugins[key], False)
        plugins[key] = False
    if key == LOT_MAP_ID:
        _plan_lot_map_config(on, state, new, paths, record)


def _plan_lot_map_config(on: bool, state: str, new: dict, paths: Paths, record: Callable) -> None:
    configs = new.get("pluginConfigs")
    if not on:
        if isinstance(configs, dict) and LOT_MAP_ID in configs:
            record("settings.json", f"pluginConfigs[{LOT_MAP_ID}]", configs[LOT_MAP_ID], "(removed)")
            del configs[LOT_MAP_ID]
    elif state == "off" and _install_pref_panel_stack(paths) and not (isinstance(configs, dict) and LOT_MAP_ID in configs):
        record("settings.json", f"pluginConfigs[{LOT_MAP_ID}]", "(absent)", LOT_MAP_CONFIG)
        new.setdefault("pluginConfigs", {})[LOT_MAP_ID] = LOT_MAP_CONFIG


def _plan_mod(element: dict, on: bool, new: dict, paths: Paths, record: Callable) -> None:
    entry = _mod_entry(element, paths)
    env = new.get("env") if isinstance(new.get("env"), dict) else {}
    before = split_dirs(env.get("CLAUDE_CODE_PLUGIN_DIRS"))
    present = _norm(entry) in {_norm(x) for x in before}
    if on == present:
        return
    after = before + [entry] if on else [x for x in before if _norm(x) != _norm(entry)]
    record("settings.json", "env.CLAUDE_CODE_PLUGIN_DIRS", os.pathsep.join(before) or "(absent)", os.pathsep.join(after) or "(removed)")
    env = new.setdefault("env", {})
    if after:
        env["CLAUDE_CODE_PLUGIN_DIRS"] = os.pathsep.join(after)
    else:
        env.pop("CLAUDE_CODE_PLUGIN_DIRS", None)


def _plan_side_stack(known: dict, want: dict, settings: dict, paths: Paths, record: Callable) -> tuple[dict | None, str]:
    path = paths.side_stack_config
    if not path.is_file():
        return None, ""
    data, text = _read_canonical(path)
    order = data.get("order")
    if not isinstance(order, list):
        return None, text
    managed = {e["stack_name"]: i for i, e in known.items() if "stack_name" in e}
    live = {name for name, ident in managed.items()
            if want[ident] and element_state(known[ident], paths, settings) != "not-installed"}
    new_order = [x for x in order if x not in managed or x in live]
    for name in reversed(CANONICAL_ORDER):
        if name in live and name not in new_order:
            new_order.insert(0, name)
    if new_order == order:
        return None, text
    record("side-stack config.json", "order", order, new_order)
    data = json.loads(json.dumps(data))
    data["order"] = new_order
    return data, text


# ---------- applying ----------

def _atomic_write(path: Path, text: str) -> None:
    import tempfile
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def apply(desired: dict[str, bool] | None = None, paths: Paths | None = None, expect_id: str | None = None,
          save_config: bool = False) -> dict:
    """Backup, then write exactly the planned changes. `expect_id` is the plan id the owner confirmed: a different plan is refused.
    `save_config` also stores `desired` in the owner's config layer (the configurator does; the CLI applies what the config says)."""
    paths = paths or default_paths()
    result = plan(desired, paths)
    if expect_id is not None and expect_id != result["id"]:
        raise VisualError("the state changed since the list of changes was shown; review it again")
    owner_text = _owner_config_text(desired, paths) if save_config and desired else None   # validated before anything is written
    backup = None
    if result["changes"]:
        backup = str(paths.backup_fn())
        if result["settings_text"] != result["settings_before"]:
            _atomic_write(paths.settings, result["settings_text"])
        if result["side_stack_text"] is not None:
            _atomic_write(paths.side_stack_config, result["side_stack_text"])
    if owner_text is not None:
        _atomic_write(paths.owner_config, owner_text)
    result["backup"] = backup
    result["applied"] = bool(result["changes"])
    return result


def _owner_config_text(desired: dict[str, bool], paths: Paths) -> str:
    """The owner config with `visual` updated, checked against the schema (directives like $remove are allowed)."""
    path = paths.owner_config
    try:
        old = path.read_text(encoding="utf-8")
        data = json.loads(old)
    except OSError:
        old, data = None, {"schema_version": core.SUPPORTED_VERSION}
    except ValueError as exc:
        raise VisualError(f"{path} is not valid JSON ({exc}); fix it by hand first") from exc
    if not isinstance(data, dict):
        raise VisualError(f"{path}: top level must be an object")
    section = data.get("visual", {})
    if not isinstance(section, dict):
        raise VisualError(f"{path}: key 'visual' is not an object; edit it by hand")
    section.update(desired)
    data["visual"] = section
    problems = core.validate(data, core._schema(), "$", allow_directives=True)
    if problems:
        raise VisualError("the config does not match its schema: " + "; ".join(problems))
    return _canonical_text(data)


def render_plan(result: dict) -> list[str]:
    lines = []
    for change in result["changes"]:
        lines.append(f"{change['file']}: {change['key']}: {json.dumps(change['before'], ensure_ascii=False)} -> "
                     f"{json.dumps(change['after'], ensure_ascii=False)}")
    for item in result["skipped"]:
        if item["install"]:
            lines.append(f"not installed: {item['id']} (install by hand: {'; '.join(item['install'])})")
    return lines or ["no changes: the files already match the wanted state"]
