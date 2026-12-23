"""Options of the configurator (core/options.py): list shapes, planning, the verify safety net, and the API on a temp layout."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import core  # noqa: E402
import options  # noqa: E402
from test_configurator import app, call, server  # noqa: E402,F401
from test_compiler import make_project, root, write  # noqa: E402,F401


def test_mode_of_reads_the_three_shapes():
    assert options.mode_of(None) == "default"
    assert options.mode_of(["a"]) == "replace"
    assert options.mode_of({"$append": ["a"]}) == "append"
    with pytest.raises(options.OptionsError):
        options.mode_of({"$delete": True})


def test_stem_joins_suffix_variants_only():
    assert options.stem("advisor-tool") == options.stem("advisor") == "advisor"
    assert options.stem("teams-sync") == "teams" and options.stem("tool") == "tool"


@pytest.mark.parametrize("mode, enabled, base, want", [
    ("default", ["a"], ["a"], None),
    ("replace", ["a", "b", "a"], ["z"], ["a", "b"]),
    ("append", ["a", "b"], ["a", "c"], {"$remove": ["c"], "$append": ["b"]}),
    ("append", ["a"], ["a"], None),
])
def test_wanted_shape(mode, enabled, base, want):
    assert options.wanted_shape(mode, enabled, base) == want


def _state(base, mode="default", known=("a", "b", "c")):
    return {k: {"mode": mode, "enabled": list(base), "base": list(base), "appended": [], "removed": [], "known": list(known)}
            for k in options.LISTS}


def test_plan_describes_each_change_and_refuses_bad_requests():
    data, lines = options.plan({}, _state(["a"]), {"profiles": {"mode": "append", "enabled": ["a", "b"]}})
    assert data["profiles"] == {"$append": ["b"]}
    assert len(lines) == 2 and "append" in lines[0] and lines[1].endswith(" b")
    for bad in ({"profiles": {"mode": "x", "enabled": []}}, {"profiles": {"mode": "replace", "enabled": ["zz"]}},
                {"profiles": {"mode": "default", "enabled": ["b"]}}):
        with pytest.raises(options.OptionsError):
            options.plan({}, _state(["a"]), bad)


def test_verify_catches_a_wrong_merge():
    assert options.verify({"profiles": ["a"]}, {"profiles": {"mode": "replace", "enabled": ["a"]}}) == []
    assert options.verify({"profiles": ["a", "x"]}, {"profiles": {"mode": "replace", "enabled": ["a"]}})


@pytest.fixture()
def with_catalog(app):
    root, _repo = app
    folder = root / "modules" / "extensions"
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("advisor-tool",):
        shutil.copy(REPO / "modules" / "extensions" / f"{name}.json", folder / f"{name}.json")
    (root / "modules" / "profiles" / "advisor").mkdir(parents=True, exist_ok=True)
    return root / "local" / "projects" / "app" / "config.json"


def test_state_lists_providers_with_a_shared_group(with_catalog, server):
    _s, state = call(server, "GET", "/api/state")
    rows = {r["id"]: r for r in state["options"]["rows"]}
    assert rows["advisor"]["group"] == rows["advisor-tool"]["group"] == "advisor"
    assert state["options"]["lists"]["profiles"]["mode"] == "default"


def test_apply_appends_a_profile_and_the_merge_matches(with_catalog, server):
    request = {"profiles": {"mode": "append", "enabled": ["advisor"]}}
    status, plan = call(server, "POST", "/api/options/plan", request)
    assert status == 200 and any(line.endswith(" advisor") for line in plan["lines"])
    status, done = call(server, "POST", "/api/options/apply", {**request, "plan_id": plan["id"]})
    assert status == 200 and done["state"]["lists"]["profiles"]["mode"] == "append"
    written = json.loads(with_catalog.read_text(encoding="utf-8"))
    assert written["profiles"] == {"$append": ["advisor"]}


def test_apply_needs_the_current_plan(with_catalog, server):
    status, _ = call(server, "POST", "/api/options/apply", {"profiles": {"mode": "replace", "enabled": ["advisor"]}, "plan_id": "stale"})
    assert status == 409
    assert not with_catalog.is_file() or "profiles" not in json.loads(with_catalog.read_text(encoding="utf-8"))


def test_pack_apply_needs_the_current_plan(with_catalog, server):
    status, _ = call(server, "POST", "/api/pack/apply", {"name": "nope", "action": "install", "plan_id": "x"})
    assert status == 422


def test_apply_switches_a_hook_off_in_the_project_config(with_catalog, server, app):
    root, _repo = app
    (root / "defaults").mkdir(exist_ok=True)
    shutil.copy(REPO / "defaults" / "hooks.json", root / "defaults" / "hooks.json")
    request = {"hooks": {"session_compiled": False}}
    status, plan = call(server, "POST", "/api/options/plan", request)
    assert status == 200 and len(plan["lines"]) == 1 and "hooks.session_compiled" in plan["lines"][0]
    status, done = call(server, "POST", "/api/options/apply", {**request, "plan_id": plan["id"]})
    assert status == 200
    assert json.loads(with_catalog.read_text(encoding="utf-8"))["hooks"] == {"session_compiled": False}
    row = next(r for r in done["state"]["rows"] if r["id"] == "session_compiled")
    assert row["enabled"] is False and row["origin"] == "project"
    status, refused = call(server, "POST", "/api/options/plan", {"hooks": {"guard": False}})
    assert status == 422 and "'guard'" in refused["error"]


def test_a_hand_edit_between_plan_and_apply_makes_the_plan_stale(with_catalog, server, app):
    root, _repo = app
    (root / "defaults").mkdir(exist_ok=True)
    shutil.copy(REPO / "defaults" / "hooks.json", root / "defaults" / "hooks.json")
    with_catalog.parent.mkdir(parents=True, exist_ok=True)
    with_catalog.write_text(json.dumps({"schema_version": core.SUPPORTED_VERSION}), encoding="utf-8")
    request = {"hooks": {"uce_check": False}}
    _status, plan = call(server, "POST", "/api/options/plan", request)
    data = json.loads(with_catalog.read_text(encoding="utf-8"))
    data["hooks"] = {"session_compiled": False}
    with_catalog.write_text(json.dumps(data), encoding="utf-8")
    status, _ = call(server, "POST", "/api/options/apply", {**request, "plan_id": plan["id"]})
    assert status == 409
    assert json.loads(with_catalog.read_text(encoding="utf-8")).get("hooks") == {"session_compiled": False}


def test_an_unexpected_error_after_the_write_restores_the_file(with_catalog, server, app, monkeypatch):
    root, _repo = app
    (root / "defaults").mkdir(exist_ok=True)
    shutil.copy(REPO / "defaults" / "hooks.json", root / "defaults" / "hooks.json")
    with_catalog.parent.mkdir(parents=True, exist_ok=True)
    with_catalog.write_text(json.dumps({"schema_version": core.SUPPORTED_VERSION}), encoding="utf-8")
    before = with_catalog.read_text(encoding="utf-8")
    request = {"hooks": {"uce_check": False}}
    _status, plan = call(server, "POST", "/api/options/plan", request)
    def boom(*args, **kwargs):
        raise OSError("disk went away")
    monkeypatch.setattr(options, "verify", boom)
    try:
        call(server, "POST", "/api/options/apply", {**request, "plan_id": plan["id"]})
    except Exception:
        pass
    assert with_catalog.read_text(encoding="utf-8") == before
