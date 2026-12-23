"""Install data of hooks, plugins and packs in their records (spec phase 5): the installer and `sox pack` read it,
nothing else lists them. Reads the repo only; nothing is installed."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import hookswitch  # noqa: E402
import installdata  # noqa: E402


def test_every_hook_and_pack_of_the_repo_has_install_data():
    assert set(installdata.hooks(REPO)) == {h["name"] for h in hookswitch.inventory(REPO)}
    assert set(installdata.packs(REPO)) == {p.parent.name for p in (REPO / "packs").glob("*/pack.json")}
    assert installdata.plugins(REPO)


def test_the_safety_hooks_are_wired_before_a_tool_runs():
    wired = json.dumps(installdata.hook_settings("py", "/home", REPO)["PreToolUse"])
    assert "guard.py" in wired and "logguard.py" in wired


def test_pack_without_install_data_is_refused(tmp_path, monkeypatch):
    import pack
    monkeypatch.setattr(pack, "ROOT", tmp_path)
    with pytest.raises(SystemExit):
        pack.install_data("ghost")
