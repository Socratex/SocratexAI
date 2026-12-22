"""Tests for core/packstate.py: every pack has a known state, read from a temp HOME (the real ~/.claude is never touched)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))

import actions  # noqa: E402
import features  # noqa: E402
import options  # noqa: E402
import packskills  # noqa: E402
import packstate  # noqa: E402
import visual  # noqa: E402

PACKS = REPO / "packs"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    for name in (visual.ENV_CLAUDE_DIR, visual.ENV_SIDE_STACK_DIR):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".claude" / "skills").mkdir(parents=True)
    return tmp_path


def link(home: Path, pack: str, skill: str) -> None:
    """A stand-in for our skill link: real symlinks need extra rights on Windows."""
    (home / ".claude" / "skills" / skill).write_text(str(PACKS / pack / "skills" / skill), encoding="utf-8")


@pytest.fixture(autouse=True)
def fake_links(monkeypatch):
    monkeypatch.setattr(packskills, "is_ours", lambda link, source: link.is_file() and link.read_text(encoding="utf-8") == str(source))


def state(name: str, home: Path) -> str:
    return packstate.state(PACKS / name, home)          # home as root: no local/install.json redirects the claude dir


def test_a_pack_without_a_detector_really_installs_nothing():
    for path in PACKS.glob("*/pack.json"):
        if path.parent.name not in packstate.DETECTORS:
            text = (path.parent / "install.py").read_text(encoding="utf-8")
            assert "packskills.main(" in text or "no changes" in text, path.parent.name


def test_rows_never_have_an_unknown_state(home):
    for row in options.rows({**{k: {"mode": "default", "enabled": [], "base": [], "appended": [], "removed": [], "known": []}
                                for k in options.LISTS},
                             "hooks": {"set": [], "values": {}}, "profile_variants": {"set": [], "values": {}}}):
        if row["kind"] == "pack":
            assert row["state"] in packstate.LABELS
            assert row["enabled"] is (row["state"] in ("ready", "installed"))


def test_ready_pack_reports_old_links(home):
    assert state("bugsink", home) == "ready" and not packstate.old_links(PACKS / "bugsink")
    link(home, "bugsink", "bugsink")
    assert packstate.old_links(PACKS / "bugsink")
    assert packstate.label(PACKS / "bugsink", home) == "ready, nothing to install, old links present"


def test_account_switch_installs_nothing_and_still_removes_old_links(home):
    assert state("account-switch", home) == "ready"
    link(home, "account-switch", packskills.skills(PACKS / "account-switch")[0])
    assert packstate.old_links(PACKS / "account-switch")


def test_only_packs_that_really_install_are_under_to_install():
    tree = features.load(REPO)
    for path in PACKS.glob("*/pack.json"):
        name = path.parent.name
        want = "tools.install" if name in packstate.DETECTORS else "tools.ready"
        assert features.feature_of(name, "", tree, "pack") == want, name


def test_every_skill_action_is_a_ready_tool():
    tree = features.load(REPO)
    for ident in actions.build(REPO)["actions"]:
        assert features.feature_of(ident, "", tree, "action") == "tools.ready", ident


def test_panel_stack_needs_both_plugins_and_a_switched_off_one_counts(home):
    plugins = home / ".claude" / "plugins"
    plugins.mkdir()
    record = plugins / "installed_plugins.json"
    record.write_text(json.dumps({"plugins": {"lot-map@sox-local": []}}), encoding="utf-8")
    assert state("panel-stack", home) == "not-installed"
    record.write_text(json.dumps({"plugins": {"lot-map@sox-local": [], "side-stack@sox-local": []}}), encoding="utf-8")
    assert state("panel-stack", home) == "installed"
    (home / ".claude" / "settings.json").write_text("{broken", encoding="utf-8")
    assert state("panel-stack", home) == "not-installed"


def test_teams_sync_depends_on_the_system(home, monkeypatch):
    monkeypatch.setattr(packstate.sys, "platform", "win32")
    assert state("teams-sync", home) == "unsupported"
    monkeypatch.setattr(packstate.sys, "platform", "linux")
    monkeypatch.setattr(packstate.shutil, "which", lambda name: "/usr/bin/" + name)
    assert state("teams-sync", home) == "not-installed"
    unit = home / ".config" / "systemd" / "user" / "socratex-teams-sync.service"
    unit.parent.mkdir(parents=True)
    unit.write_text("", encoding="utf-8")
    assert state("teams-sync", home) == "installed"
