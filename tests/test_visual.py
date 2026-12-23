"""Tests for the machine-wide visual switches (phase 7): inventory, `sox visual list/apply`, key scope, backup, the install
integration and the configurator API. Everything works on copies in a temp folder; the real ~/.claude is never touched."""

from __future__ import annotations

import http.client
import json
import shutil
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import configurator  # noqa: E402
import core  # noqa: E402
import install  # noqa: E402
import visual  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401

LOT = "lot-map@sox-local"
SETTINGS = {
    "env": {"KEEP": "1", "CLAUDE_CODE_PLUGIN_DIRS": "{root}/claude/mods/flow-panel"},
    "permissions": {"deny": ["Read(**/.env)"]},
    "enabledPlugins": {"codex@openai-codex": True, "usage-band@cc-usage-band": True, "side-stack@sox-local": True, LOT: True},
    "pluginConfigs": {},
    "tui": "fullscreen",
    "theme": "dark",
}
INSTALLED = {"version": 2, "plugins": {"usage-band@cc-usage-band": [], "side-stack@sox-local": [], LOT: [], "codex@openai-codex": []}}


@pytest.fixture()
def box(root, tmp_path):
    """A temp SocratexAI root with the real inventory, plus a fake ~/.claude and side-stack folder."""
    for kind in ("panels", "mods"):
        for record in (REPO / "claude" / kind).glob("*/sox.json"):
            write(root / "claude" / kind / record.parent.name / "sox.json", record.read_text(encoding="utf-8"))
    # the defaults these tests expect, whatever the owner ships
    visual.ship_defaults({"lot_map": True, "side_stack": True, "usage_band": True, "flow_panel": True}, root)
    for mod in ("flow-panel", "task-bar"):
        (root / "claude" / "mods" / mod).mkdir(parents=True, exist_ok=True)
    claude, side = tmp_path / "home" / ".claude", tmp_path / "home" / "side"
    text = json.dumps(SETTINGS, indent=2).replace("{root}", root.as_posix())
    write(claude / "settings.json", text + "\n")
    write(claude / "plugins" / "installed_plugins.json", INSTALLED)
    write(side / "config.json", json.dumps({"order": ["lot-map", "flow-panel"], "open_on_start": True}, indent=2) + "\n")
    calls = []
    paths = visual.Paths(claude, side, root, backup_fn=lambda: calls.append("backup") or "backup.zip")
    paths.calls = calls
    return paths


def settings(paths):
    return json.loads(paths.settings.read_text(encoding="utf-8"))


# ---------- inventory ----------

def test_inventory_is_valid_and_matches_the_config_schema():
    ids = {e["id"] for e in visual.inventory(REPO) if visual.toggleable(e)}
    assert core.validate({i: True for i in ids}, core._schema()["properties"]["visual"], "$") == []
    assert {"lot_map", "flow_panel", "usage_band", "side_stack", "task_bar"} <= ids
    assert all(e["default"] in (True, False) for e in visual.inventory(REPO))


def test_listing_reports_state_wanted_and_install_command(box):
    rows = {r["id"]: r for r in visual.listing(box)}
    assert [rows[i]["state"] for i in ("lot_map", "flow_panel", "usage_band", "side_stack", "task_bar")] == ["on", "on", "on", "on", "off"]
    assert rows["tui"]["state"] == "info" and rows["tui"]["value"] == "fullscreen"
    assert not any(r["mismatch"] for r in rows.values())
    data = settings(box)
    del data["enabledPlugins"]["usage-band@cc-usage-band"]
    write(box.settings, json.dumps(data, indent=2) + "\n")
    box.installed_plugins.write_text(json.dumps({"version": 2, "plugins": {}}), encoding="utf-8")
    row = {r["id"]: r for r in visual.listing(box)}["usage_band"]
    assert row["state"] == "not-installed" and "claude plugin install usage-band@cc-usage-band" in row["note"]


def test_config_value_beats_the_default(box):
    write(box.root / "local" / "overrides" / "config.json", {"schema_version": 1, "visual": {"lot_map": False}})
    rows = {r["id"]: r for r in visual.listing(box)}
    assert rows["lot_map"]["wanted"] is False and rows["lot_map"]["mismatch"] is True
    assert rows["flow_panel"]["wanted"] is True


# ---------- apply ----------

def test_first_run_changes_nothing(box):
    before = box.settings.read_bytes()
    result = visual.apply(None, box)
    assert result["changes"] == [] and box.settings.read_bytes() == before and box.calls == []


def test_lot_map_off_touches_only_allowed_keys_and_keeps_flow(box):
    before = settings(box)
    result = visual.apply({"lot_map": False}, box)
    after = settings(box)
    assert box.calls == ["backup"]
    assert after["enabledPlugins"][LOT] is False
    assert LOT not in after["pluginConfigs"]
    assert after["env"]["CLAUDE_CODE_PLUGIN_DIRS"] == before["env"]["CLAUDE_CODE_PLUGIN_DIRS"]
    for key in before:
        if key not in ("enabledPlugins", "pluginConfigs"):
            assert after[key] == before[key]
    assert {k: v for k, v in after["enabledPlugins"].items() if k != LOT} == {k: v for k, v in before["enabledPlugins"].items() if k != LOT}
    assert json.loads(box.side_stack_config.read_text(encoding="utf-8")) == {"order": ["flow-panel"], "open_on_start": True}
    assert {c["key"] for c in result["changes"]} == {f"enabledPlugins[{LOT}]", "order"}


def test_unrelated_text_stays_byte_for_byte(box):
    before = box.settings.read_text(encoding="utf-8").splitlines()
    visual.apply({"usage_band": False}, box)
    after = box.settings.read_text(encoding="utf-8").splitlines()
    changed = [(a, b) for a, b in zip(before, after) if a != b]
    assert len(before) == len(after) and changed == [('    "usage-band@cc-usage-band": true,', '    "usage-band@cc-usage-band": false,')]


def test_off_pluginconfigs_entry_is_dropped(box):
    data = settings(box)
    data["pluginConfigs"] = {LOT: {"options": {"guardedHooks": False}}, "other@x": {"a": 1}}
    write(box.settings, json.dumps(data, indent=2) + "\n")
    visual.apply({"lot_map": False}, box)
    assert settings(box)["pluginConfigs"] == {"other@x": {"a": 1}}


def test_switching_back_on_is_idempotent_and_restores(box):
    box.install_prefs.parent.mkdir(parents=True, exist_ok=True)
    box.install_prefs.write_text(json.dumps({"panel_stack": True}), encoding="utf-8")
    original = settings(box)
    original["pluginConfigs"] = {LOT: {"options": {"guardedHooks": False}}}
    write(box.settings, json.dumps(original, indent=2) + "\n")
    start = box.settings.read_bytes()
    visual.apply({"lot_map": False}, box)
    visual.apply({"lot_map": True}, box)
    assert settings(box) == original
    assert box.settings.read_bytes() == start
    assert json.loads(box.side_stack_config.read_text(encoding="utf-8"))["order"] == ["lot-map", "flow-panel"]
    box.calls.clear()
    assert visual.apply({"lot_map": True}, box)["changes"] == [] and box.calls == []


def test_mods_are_switched_through_plugin_dirs_and_other_entries_survive(box):
    visual.apply({"task_bar": True}, box)
    dirs = settings(box)["env"]["CLAUDE_CODE_PLUGIN_DIRS"]
    assert dirs.split(visual.os.pathsep) == [f"{box.root.as_posix()}/claude/mods/flow-panel", f"{box.root.as_posix()}/claude/mods/task-bar"]
    visual.apply({"flow_panel": False, "task_bar": True}, box)
    assert settings(box)["env"]["CLAUDE_CODE_PLUGIN_DIRS"] == f"{box.root.as_posix()}/claude/mods/task-bar"
    assert json.loads(box.side_stack_config.read_text(encoding="utf-8"))["order"] == ["lot-map"]
    visual.apply({"task_bar": False, "flow_panel": False}, box)
    assert "CLAUDE_CODE_PLUGIN_DIRS" not in settings(box)["env"] and settings(box)["env"]["KEEP"] == "1"


def test_missing_plugin_is_skipped_with_its_command(box):
    box.installed_plugins.write_text(json.dumps({"version": 2, "plugins": {}}), encoding="utf-8")
    result = visual.plan({"usage_band": False}, box)
    skipped = {s["id"]: s for s in result["skipped"]}
    assert "usage_band" in skipped and skipped["usage_band"]["install"]
    assert not any("usage-band" in c["key"] for c in result["changes"])


def test_unknown_element_and_non_boolean_are_refused(box):
    with pytest.raises(visual.VisualError):
        visual.plan({"evil": True}, box)
    with pytest.raises(visual.VisualError):
        visual.plan({"lot_map": "no"}, box)
    with pytest.raises(visual.VisualError):
        visual.plan({"tui": False}, box)


def test_non_canonical_settings_are_refused_untouched(box):
    box.settings.write_text(json.dumps(SETTINGS).replace("{root}", "x"), encoding="utf-8")
    before = box.settings.read_bytes()
    with pytest.raises(visual.VisualError, match="canonical"):
        visual.apply({"lot_map": False}, box)
    assert box.settings.read_bytes() == before and box.calls == []


def test_plan_id_mismatch_is_refused(box):
    with pytest.raises(visual.VisualError, match="state changed"):
        visual.apply({"lot_map": False}, box, expect_id="0000")
    assert box.calls == []


def test_cli_default_is_plan_only(box, capsys, monkeypatch):
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("sox_cli", str(REPO / "core" / "sox"))
    spec = importlib.util.spec_from_loader("sox_cli", loader)
    sox = importlib.util.module_from_spec(spec)
    loader.exec_module(sox)
    write(box.root / "local" / "overrides" / "config.json", {"schema_version": 1, "visual": {"usage_band": False}})
    monkeypatch.setattr(visual, "default_paths", lambda root=None: box)
    before = box.settings.read_bytes()
    assert sox.main(["visual", "apply"]) == 0
    assert "usage-band" in capsys.readouterr().out and box.settings.read_bytes() == before
    assert sox.main(["visual", "apply", "--yes"]) == 0
    assert settings(box)["enabledPlugins"]["usage-band@cc-usage-band"] is False and box.calls == ["backup"]
    assert sox.main(["visual", "list"]) == 0


# ---------- install integration ----------

def test_install_keeps_lot_map_off_and_adds_no_pluginconfigs(box, monkeypatch):
    monkeypatch.setitem(install.PREFS, "panel_stack", True)
    monkeypatch.setitem(install.PREFS, "flow_panel", True)
    monkeypatch.setattr(install, "visual_switches", lambda: {"lot_map": True})
    assert LOT in install.settings_fragment("python")["pluginConfigs"]
    monkeypatch.setattr(install, "visual_switches", lambda: {"lot_map": False})
    assert "pluginConfigs" not in install.settings_fragment("python")


def test_install_does_not_bring_back_a_switched_off_flow_panel_or_drop_task_bar(box, monkeypatch):
    monkeypatch.setitem(install.PREFS, "merge_settings", True)
    monkeypatch.setitem(install.PREFS, "flow_panel", True)
    monkeypatch.setattr(install, "CLAUDE", box.claude_dir)
    visual.apply({"flow_panel": False, "task_bar": True}, box)
    monkeypatch.setattr(install, "visual_switches", lambda: {"flow_panel": False, "task_bar": True})
    report: list[str] = []
    install.install_claude_settings("python", report, False)
    dirs = settings(box)["env"]["CLAUDE_CODE_PLUGIN_DIRS"]
    assert dirs == f"{box.root.as_posix()}/claude/mods/task-bar"
    assert settings(box)["enabledPlugins"][LOT] is True  # install never flips plugin switches


def test_install_keeps_extra_mods_when_flow_panel_is_on(box, monkeypatch):
    monkeypatch.setitem(install.PREFS, "merge_settings", True)
    monkeypatch.setattr(install, "CLAUDE", box.claude_dir)
    monkeypatch.setattr(install, "visual_switches", lambda: {})
    visual.apply({"task_bar": True}, box)
    install.install_claude_settings("python", [], False)
    assert "task-bar" in settings(box)["env"]["CLAUDE_CODE_PLUGIN_DIRS"]


# ---------- configurator API ----------

@pytest.fixture()
def server(box, root):
    repo = make_project(root)
    srv = configurator.ConfigServer(configurator.Session(repo, root, visual_paths=box), idle_timeout=60, heartbeat_timeout=60)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def call(srv, path, body=None, method="POST"):
    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
    head = {"Host": f"127.0.0.1:{srv.port}"}
    data = None
    if body is not None:
        data = json.dumps(body)
        head["Content-Type"] = "application/json"
    conn.request(method, path, data, head)
    res = conn.getresponse()
    out = json.loads(res.read() or b"{}")
    conn.close()
    return res.status, out


def test_state_carries_the_visual_rows(server):
    status, state = call(server, "/api/state", method="GET")
    assert status == 200 and [r["id"] for r in state["visual"]["rows"]][:2] == ["lot_map", "flow_panel"]


def test_api_rejects_foreign_keys_and_paths(server, box):
    status, out = call(server, "/api/visual/plan", {"visual": {"lot_map": False, "settings_path": "/etc/passwd"}})
    assert status == 422 and "settings_path" in " ".join(out["details"])
    assert call(server, "/api/visual/plan", {"visual": {"lot_map": "yes"}})[0] == 422
    assert call(server, "/api/visual/plan", {"visual": {"tui": False}})[0] == 422
    assert call(server, "/api/visual/plan", {"path": "/tmp/x"})[0] == 400
    assert call(server, "/api/visual/apply", {"visual": {"lot_map": False}})[0] == 400
    assert box.calls == [] and box.root.joinpath("local", "overrides", "config.json").exists() is False


def test_api_plan_then_apply_writes_only_after_confirmation(server, box):
    before = box.settings.read_bytes()
    status, plan = call(server, "/api/visual/plan", {"visual": {"lot_map": False}})
    assert status == 200 and plan["changes"] and box.settings.read_bytes() == before
    assert call(server, "/api/visual/apply", {"visual": {"lot_map": False}, "plan_id": "stale"})[0] == 409
    assert box.settings.read_bytes() == before
    status, done = call(server, "/api/visual/apply", {"visual": {"lot_map": False}, "plan_id": plan["id"]})
    assert status == 200 and done["applied"] and box.calls == ["backup"]
    assert settings(box)["enabledPlugins"][LOT] is False
    saved = json.loads(box.root.joinpath("local", "overrides", "config.json").read_text(encoding="utf-8"))
    assert saved["visual"]["lot_map"] is False
    row = {r["id"]: r for r in done["state"]["rows"]}["lot_map"]
    assert row["state"] == "off" and row["wanted"] is False and not row["mismatch"]


def test_apply_saves_the_choice_into_an_owner_config_that_uses_directives(box):
    box.owner_config.parent.mkdir(parents=True, exist_ok=True)
    box.owner_config.write_text(json.dumps({"schema_version": 1, "extensions": {"$remove": ["codex"]}}), encoding="utf-8")
    result = visual.apply({"lot_map": False}, box, save_config=True)
    assert result["applied"]
    saved = json.loads(box.owner_config.read_text(encoding="utf-8"))
    assert saved["extensions"] == {"$remove": ["codex"]} and saved["visual"]["lot_map"] is False


def test_a_bad_owner_config_stops_apply_before_any_file_is_written(box):
    box.owner_config.parent.mkdir(parents=True, exist_ok=True)
    box.owner_config.write_text(json.dumps({"schema_version": 1, "visual": 5}), encoding="utf-8")
    before = box.settings.read_text(encoding="utf-8")
    with pytest.raises((visual.VisualError, core.ConfigError)):
        visual.apply({"lot_map": False}, box, save_config=True)
    assert box.settings.read_text(encoding="utf-8") == before and box.calls == []
