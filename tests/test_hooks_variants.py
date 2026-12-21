"""Hook switches (core/hookswitch.py, defaults/hooks.json), profile variants and their planning in core/options.py."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
ADVISOR_TOOLS = REPO / "modules" / "profiles" / "advisor" / "setup" / "tools"

import core  # noqa: E402
import hookswitch  # noqa: E402
import options  # noqa: E402


def _config(monkeypatch, values):
    monkeypatch.setattr(core, "resolve", lambda project, root: {"values": values})


def test_inventory_marks_the_safety_hooks_as_locked():
    by_name = {h["name"]: h for h in hookswitch.inventory()}
    assert not by_name["guard"]["switch"] and by_name["guard"]["locked"]
    assert not by_name["logguard"]["switch"] and by_name["logguard"]["locked"]
    assert hookswitch.switchable() == ["session_compiled", "uce_check"]


def test_a_hook_is_on_unless_the_config_says_false(monkeypatch):
    _config(monkeypatch, {})
    assert hookswitch.enabled("session_compiled", ".")
    _config(monkeypatch, {"hooks": {"session_compiled": False}})
    assert not hookswitch.enabled("session_compiled", ".") and hookswitch.enabled("uce_check", ".")


def test_a_safety_hook_ignores_the_config(monkeypatch):
    _config(monkeypatch, {"hooks": {"guard": False, "logguard": False}})
    assert hookswitch.enabled("guard", ".") and hookswitch.enabled("logguard", ".")


def test_a_broken_config_read_leaves_the_hook_on(monkeypatch):
    def boom(project, root):
        raise core.ConfigError("broken")
    monkeypatch.setattr(core, "resolve", boom)
    assert hookswitch.enabled("session_compiled", ".")


def test_the_session_hook_does_nothing_when_switched_off(monkeypatch, tmp_path):
    sys.path.insert(0, str(REPO / "claude" / "hooks"))
    import session_compiled
    monkeypatch.setattr(hookswitch, "enabled", lambda name, project, root=None: False)
    assert session_compiled.build_context(str(tmp_path), REPO, tmp_path) is None


def test_the_stop_hook_passes_when_switched_off(monkeypatch):
    sys.path.insert(0, str(REPO / "claude" / "hooks"))
    import uce_check
    monkeypatch.delenv("SOCRATEX_UCE", raising=False)
    payload = json.dumps({"last_assistant_message": "no emoji here at all", "cwd": str(REPO)})
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(payload.encode())))
    monkeypatch.setattr(hookswitch, "enabled", lambda name, project, root=None: False)
    assert uce_check.main() == 0
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(payload.encode())))
    monkeypatch.setattr(hookswitch, "enabled", lambda name, project, root=None: True)
    assert uce_check.main() == 2


def _state(hooks=None, variants=None):
    base = {k: {"mode": "default", "enabled": [], "base": [], "appended": [], "removed": [], "known": []} for k in options.LISTS}
    base["hooks"] = {"values": hooks or {}, "set": sorted(hooks or {}), "known": ["session_compiled", "uce_check"]}
    base["profile_variants"] = {"values": variants or {}, "set": sorted(variants or {}), "known": {"advisor": ["SocratexDev"]}}
    return base


def test_plan_writes_only_what_changed():
    data, lines = options.plan({}, _state(), {"hooks": {"session_compiled": False, "uce_check": True},
                                              "profile_variants": {"advisor": "SocratexDev"}})
    assert data["hooks"] == {"session_compiled": False} and data["profile_variants"] == {"advisor": "SocratexDev"}
    assert lines == ["hooks.session_compiled: on -> off", "profile_variants.advisor: (none) -> SocratexDev"]


def test_plan_clears_a_variant_and_refuses_unknown_names():
    data, _ = options.plan({"profile_variants": {"advisor": "SocratexDev"}}, _state(variants={"advisor": "SocratexDev"}),
                           {"profile_variants": {"advisor": ""}})
    assert "profile_variants" not in data
    for bad in ({"hooks": {"guard": False}}, {"hooks": {"uce_check": "no"}}, {"profile_variants": {"advisor": "Nope"}},
                {"profile_variants": {"gamedev": "x"}}):
        with pytest.raises(options.OptionsError):
            options.plan({}, _state(), bad)


def test_verify_checks_hooks_and_variants_after_the_merge():
    request = {"hooks": {"session_compiled": False}, "profile_variants": {"advisor": "SocratexDev"}}
    assert options.verify({"hooks": {"session_compiled": False}, "profile_variants": {"advisor": "SocratexDev"}}, request) == []
    assert options.verify({"hooks": {"session_compiled": True}, "profile_variants": {}}, request)


@pytest.fixture()
def advisor_profile(monkeypatch):
    monkeypatch.syspath_prepend(str(ADVISOR_TOOLS))
    monkeypatch.delenv("ADVISOR_PROFILE", raising=False)
    import advisor_profile
    return advisor_profile


def test_the_advisor_tools_follow_the_configured_variant(advisor_profile, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _config(monkeypatch, {"profile_variants": {"advisor": "SocratexDev"}})
    assert advisor_profile.profile_dir() == advisor_profile.ADVISOR / "SocratexDev"
    monkeypatch.setenv("ADVISOR_PROFILE", str(tmp_path))
    assert advisor_profile.profile_dir() == tmp_path.resolve()          # the env var still wins


def test_an_unknown_variant_is_an_error_not_a_fallback(advisor_profile, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _config(monkeypatch, {"profile_variants": {"advisor": "Missing"}})
    with pytest.raises(SystemExit, match="not a profile variant folder"):
        advisor_profile.profile_dir()
    _config(monkeypatch, {})
    assert advisor_profile.profile_dir() == tmp_path


def test_hook_inventory_is_validated(tmp_path):
    (tmp_path / "defaults").mkdir()
    (tmp_path / "defaults" / "hooks.json").write_text(json.dumps({"hooks": [{"name": "x", "event": "Stop", "wired": True}]}))
    with pytest.raises(ValueError, match="every hook needs"):
        hookswitch.inventory(tmp_path)
    (tmp_path / "defaults" / "hooks.json").write_text(json.dumps({"hooks": [
        {"name": "x", "event": "Stop", "wired": True, "switch": False, "summary": "s"}]}))
    with pytest.raises(ValueError, match="locked"):
        hookswitch.inventory(tmp_path)


def test_a_broken_switch_read_leaves_the_hook_on_but_says_so(monkeypatch, capsys):
    def boom(project, root):
        raise RuntimeError("bad json")
    monkeypatch.setattr(core, "resolve", boom)
    assert hookswitch.enabled("uce_check", ".")
    assert "bad json" in capsys.readouterr().err


def test_a_subfolder_belongs_to_its_git_project():
    assert hookswitch.project_of(REPO / "core") == REPO


def test_the_variant_rule_is_shared(tmp_path):
    for name in ("SocratexDev", ".cache", "__pycache__", "setup", "tests"):
        (tmp_path / name).mkdir()
    assert options.variants_of(tmp_path) == ["SocratexDev"]


def test_a_hook_goes_back_to_default():
    state = _state(hooks={"session_compiled": False})
    data, lines = options.plan({"hooks": {"session_compiled": False}}, state, {"hooks": {"session_compiled": None}})
    assert "hooks" not in data and lines == ["hooks.session_compiled: project switch removed (the default applies)"]
    assert options.verify({}, {"hooks": {"session_compiled": None}}) == []


def test_the_configured_project_variant_is_found_from_a_project_subfolder(advisor_profile, monkeypatch):
    seen = {}
    def fake(project, root):
        seen["project"] = project
        return {"values": {}}
    monkeypatch.setattr(core, "resolve", fake)
    monkeypatch.delenv("SOCRATEX_PROJECT", raising=False)
    monkeypatch.chdir(REPO / "core")
    advisor_profile.profile_dir()
    assert seen["project"] == REPO
