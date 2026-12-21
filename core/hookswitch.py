"""Run-time switch of a hook (defaults/hooks.json lists the hooks, config key `hooks`, default in defaults/configurator.json).

A hook that has a switch asks `enabled(name, project, root)` before it does anything. The answer comes from the merged config
(defaults, machine-wide overrides, group, project): `hooks.<name>: false` turns it off. With no answer the default of its entry
in the manifest applies (a bare checkout: on), and a choice for an entry with `editable: false` is ignored.
It fails open on purpose: a broken config read must never make a hook disappear silently, and the safety hooks do not ask at all.
Stdlib only; hooks run with `python -I`, so the caller puts the core folder on sys.path itself."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATH = "defaults/hooks.json"


def inventory(root: Path | None = None) -> list[dict]:
    path = Path(root or ROOT) / PATH
    if not path.is_file():                                  # a bare checkout has no inventory: nothing to switch
        return []
    hooks = json.loads(path.read_text(encoding="utf-8")).get("hooks")
    required = {"name": str, "event": str, "wired": bool, "switch": bool, "summary": str}
    if not isinstance(hooks, list) or not all(isinstance(h, dict) and all(isinstance(h.get(k), t) for k, t in required.items()) for h in hooks):
        raise ValueError(f"{PATH}: every hook needs name, event, summary (text) and wired, switch (true/false)")
    if any(not h["switch"] and not h.get("locked") for h in hooks):
        raise ValueError(f"{PATH}: a hook without a switch needs a `locked` reason")
    return hooks


def project_of(cwd: Path | str | None) -> Path | None:
    """The project a working folder belongs to: its git top folder (a subfolder has no project key of its own), else the folder."""
    if not cwd:
        return None
    here = Path(cwd)
    try:
        top = subprocess.run(["git", "-C", str(here), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=10)
        if top.returncode == 0 and top.stdout.strip():
            return Path(top.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return here


def switchable(root: Path | None = None) -> list[str]:
    return [h["name"] for h in inventory(root) if h["switch"]]


def default_of(name: str, root: Path | None = None) -> bool:
    import manifest
    return manifest.option_defaults("hook", root).get(name, True)


def enabled(name: str, project: Path | str | None, root: Path | None = None) -> bool:
    """False when the merged config says `hooks.<name>: false` (or, with no answer, the manifest default is off) for a hook that has a switch."""
    try:
        if name not in switchable(root):
            return True
        import core
        values = core.resolve(Path(project) if project else None, Path(root or ROOT))["values"]
        import manifest
        default = default_of(name, root)
        if name in manifest.option_locked("hook", root):
            return default
        return (values.get("hooks") or {}).get(name, default) is not False
    except Exception as exc:                                # fail open (see the module docstring), but never silently
        print(f"hookswitch: could not read the switch of '{name}' ({type(exc).__name__}: {exc}); the hook stays on", file=sys.stderr)
        return True
