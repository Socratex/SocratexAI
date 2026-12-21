"""Install data of hooks, plugins and packs in defaults/configurator.json (spec phase 5): the installer and `sox pack` read it,
nothing else lists them. Reads the repo only; nothing is installed."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import hookswitch  # noqa: E402
import installdata  # noqa: E402
import manifest  # noqa: E402


def test_every_hook_and_pack_of_the_repo_has_install_data():
    assert set(installdata.hooks(REPO)) == {h["name"] for h in hookswitch.inventory(REPO)}
    assert set(installdata.packs(REPO)) == {p.parent.name for p in (REPO / "packs").glob("*/pack.json")}
    assert {"codex", "flow-panel", "lot-map", "usage-band"} <= set(installdata.plugins(REPO))


def test_the_old_sources_no_longer_hold_install_data():
    for hook in json.loads((REPO / "defaults" / "hooks.json").read_text(encoding="utf-8"))["hooks"]:
        assert not {"event", "wired"} & set(hook)
    for path in (REPO / "packs").glob("*/pack.json"):
        assert not {"changes_config", "installs", "commands", "entry"} & set(json.loads(path.read_text(encoding="utf-8"))), path
    fragment = json.loads((REPO / "claude" / "settings.json").read_text(encoding="utf-8"))
    assert not {"hooks", "extraKnownMarketplaces", "enabledPlugins"} & set(fragment)


def test_hook_settings_wire_only_wired_hooks_in_event_order():
    wired = installdata.hook_settings("py", "/home", REPO)
    assert list(wired) == ["SessionStart", "PreToolUse"]
    assert [g.get("matcher") for g in wired["PreToolUse"]] == ["Bash|Read|Edit|Write", "Bash|Read"]
    assert "uce_check" not in json.dumps(wired)


def test_install_data_is_validated():
    assert installdata.problems("hook", "x", {"wired": True})
    assert installdata.problems("pack", "x", {"changes_config": True, "installs": [], "scripts": {"run": "x.py"}})
    assert not installdata.problems("pack", "x", {"changes_config": False, "installs": [], "scripts": {}})


def test_sync_seeds_a_new_pack_on_the_safe_side(tmp_path):
    base = tmp_path / "sox"
    for rel in ("defaults", "packs/new"):
        (base / rel).mkdir(parents=True)
    shutil.copy(REPO / "defaults" / "configurator.json", base / "defaults" / "configurator.json")
    (base / "packs" / "new" / "pack.json").write_text(json.dumps({"name": "new", "what": "w", "when": "w"}), encoding="utf-8")
    (base / "packs" / "new" / "install.py").write_text("", encoding="utf-8")
    seeds = manifest.source_installs(base)
    assert seeds["pack.new"]["install"] == {"changes_config": True, "installs": [], "scripts": {"install": "install.py"}}


def test_pack_without_install_data_is_refused(tmp_path, monkeypatch):
    import pack
    monkeypatch.setattr(pack, "ROOT", tmp_path)
    with pytest.raises(SystemExit):
        pack.install_data("ghost")
