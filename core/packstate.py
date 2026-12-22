#!/usr/bin/env python3
"""Real state of an optional pack on this machine, read from files and links only (no subprocess, no network).

States: ready (nothing to install), installed, not-installed, unsupported (cannot be installed on this system).
A pack whose install.py really changes something needs a detector in DETECTORS; every other pack is `ready`. Stdlib only.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Callable

import packskills
import visual

LABELS = {"ready": "ready, nothing to install", "installed": "installed", "not-installed": "not installed",
          "unsupported": "not for this system"}
PANEL_ELEMENTS = ("lot_map", "side_stack")            # ids of defaults/visual.json


def _links(here: Path) -> list[bool]:
    """Per pack skill: a link of ours is in the skills folder the install scripts write to."""
    target = Path.home() / ".claude" / "skills"
    return [packskills.is_ours(target / n, here / "skills" / n) for n in packskills.skills(here)]


def _linked_skills(here: Path, root: Path | None) -> str:
    links = _links(here)
    return "installed" if links and all(links) else "not-installed"


def _panel_stack(here: Path, root: Path | None) -> str:
    """Both plugins present; a plugin switched off on the visual tab is still installed."""
    paths = visual.default_paths(root)
    try:
        settings = visual._read_json(paths.settings, "settings")
        found = [visual.element_state(e, paths, settings) != "not-installed"
                 for e in visual.inventory() if e["id"] in PANEL_ELEMENTS]
    except visual.VisualError:
        return "not-installed"                        # a broken settings file: Claude cannot load the plugins either
    return "installed" if all(found) else "not-installed"


def _teams_sync(here: Path, root: Path | None) -> str:
    if not sys.platform.startswith("linux") or shutil.which("systemctl") is None:
        return "unsupported"
    unit = Path.home() / ".config" / "systemd" / "user" / "socratex-teams-sync.service"
    return "installed" if unit.is_file() else "not-installed"


DETECTORS: dict[str, Callable[[Path, Path | None], str]] = {
    "account-switch": _linked_skills,
    "panel-stack": _panel_stack,
    "teams-sync": _teams_sync,
}


def state(here: Path, root: Path | None = None) -> str:
    detect = DETECTORS.get(here.name)
    return detect(here, root) if detect else "ready"


def old_links(here: Path) -> bool:
    """A `ready` pack that an older install linked into the skills folder: Remove still has work to do."""
    return here.name not in DETECTORS and any(_links(here))


def label(here: Path, root: Path | None = None) -> str:
    return LABELS[state(here, root)] + (", old links present" if old_links(here) else "")
