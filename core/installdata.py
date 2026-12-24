"""Install data of the configurator manifest (spec docs/specs/configure-default/SPEC.md, phase 5).

Entries of kind `hook`, `plugin` and `pack` in defaults/settings.json carry an `install` object: what `sox install` and
`sox pack` do for them. This module only reads it; the installer (modules/tools/scripts/install.py) and core/pack.py apply it.
  hook:   {event, wired, matcher?, timeout?, script?, async?}   wired = `sox install` puts it into ~/.claude/settings.json
  plugin: {pref?, marketplaces?, enabled?, plugin_dir?, plugin_configs?, when?, suggest?}
  pack:   {changes_config, installs, scripts: {install?, remove?}, entry?}
Stdlib only."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import manifest  # noqa: E402


def entries(kind: str, root: Path | None = None) -> dict[str, dict]:
    """{name: install object} of the entries of one kind, in manifest order; an entry without `install` is left out."""
    prefix = kind + "."
    return {i[len(prefix):]: e["install"] for i, e in manifest.light(root).items()
            if e.get("kind") == kind and i.startswith(prefix) and isinstance(e.get("install"), dict)}


def hooks(root: Path | None = None) -> dict[str, dict]:
    return entries("hook", root)


def plugins(root: Path | None = None) -> dict[str, dict]:
    return entries("plugin", root)


def packs(root: Path | None = None) -> dict[str, dict]:
    return entries("pack", root)


EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "SubagentStop", "Stop")   # the order of the events in settings.json


def hook_settings(python: str, home: str, root: Path | None = None) -> dict:
    """The `hooks` part of the settings.json fragment: one group per wired hook; events in the order of EVENTS, hooks of one event in manifest order.
    `python` and `home` are already in the form the command line needs (forward slashes)."""
    out: dict[str, list] = {}
    for name, data in hooks(root).items():
        if not data.get("wired"):
            continue
        group: dict = {}
        if data.get("matcher"):
            group["matcher"] = data["matcher"]
        script = data.get("script") or f"claude/hooks/{name}.py"
        group["hooks"] = [{"type": "command", "command": f'"{python}" -I -B "{home}/{script}"', "timeout": data.get("timeout", 10)}]
        if data.get("async"):
            group["hooks"][0]["async"] = True                 # Claude Code does not wait for it
        out.setdefault(data["event"], []).append(group)
    return {event: out[event] for event in sorted(out, key=lambda e: EVENTS.index(e) if e in EVENTS else len(EVENTS))}


def problems(kind: str, name: str, data: dict) -> list[str]:
    """What is wrong with the install object of one entry (empty list = fine)."""
    where = f"entry '{kind}.{name}'"
    if kind == "hook":
        if not isinstance(data.get("wired"), bool) or not isinstance(data.get("event"), str) or not data.get("event"):
            return [f"{where}: install needs event (text) and wired (true/false)"]
        if data["wired"] and "timeout" in data and not isinstance(data["timeout"], int):
            return [f"{where}: install.timeout must be a number of seconds"]
    elif kind == "pack":
        scripts = data.get("scripts")
        if not isinstance(data.get("changes_config"), bool) or not isinstance(data.get("installs"), list) or not isinstance(scripts, dict) \
                or not set(scripts) <= {"install", "remove"}:
            return [f"{where}: install needs changes_config (true/false), installs (list) and scripts (install, remove)"]
    elif kind == "plugin" and not isinstance(data, dict):
        return [f"{where}: install must be an object"]
    return []
