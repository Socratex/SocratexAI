"""`sox configure --defaults` and saving the SocratexAI preset (core/configurator.py, core/actions.py, core/manifest.py).

Temp layouts only. The home project of a temp layout is the one whose repo folder is the layout root."""

from __future__ import annotations

import http.client
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))

import actions  # noqa: E402
import compiler  # noqa: E402
import configurator  # noqa: E402
import manifest  # noqa: E402
from test_compile_config import RULES  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401
from test_manifest import TREE  # noqa: E402

SOX = REPO / "core" / "sox"


def skill(base: Path, name: str) -> None:
    write(base / "skills" / name / "SKILL.md", f"---\nname: {name}\ndescription: Does {name}. More.\n---\n# {name}\n")


@pytest.fixture()
def home(root):
    """A layout whose SocratexAI project is the layout root itself, with a synced manifest, one open and one bound action."""
    write(root / "defaults" / "RULES.md", RULES)
    for name in ("alpha", "beta"):
        skill(root, name)
    write(root / "local" / "projects" / "SocratexAI" / "project.json", {"schema_version": 1, "name": "SocratexAI", "path": str(root)})
    write(root / "local" / "projects" / "SocratexAI" / "PROJECT.md", "# SocratexAI\nFACT\n")
    write(root / manifest.PATH, manifest.dumps({"schema": manifest.SCHEMA, "tree": TREE, "entries": {
        "alpha": {"kind": "action", "source": "skills/alpha/SKILL.md", "aliases": {"en": ["alpha"], "pl": []}},
        "beta": {"kind": "action", "source": "skills/beta/SKILL.md", "projects": ["SocratexAI"],
                 "aliases": {"en": ["beta"], "pl": []}}}}))
    manifest.sync(root)
    return root


def serve(session):
    srv = configurator.ConfigServer(session, idle_timeout=60, heartbeat_timeout=60)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def call(srv, path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
    head = {"Host": f"127.0.0.1:{srv.port}"}
    data = None
    if body is not None:
        data, head["Content-Type"] = json.dumps(body), "application/json"
    conn.request("POST" if body is not None else "GET", path, data, head)
    res = conn.getresponse()
    raw = res.read()
    conn.close()
    return res.status, json.loads(raw)


@pytest.fixture()
def defaults_server(home):
    srv = serve(configurator.Session(home, home, defaults=True))
    yield srv
    srv.shutdown()
    srv.server_close()


def manifest_text(base: Path) -> str:
    return (base / manifest.PATH).read_text(encoding="utf-8")


# ---------- who may open it ----------

def test_defaults_mode_refuses_a_project_that_is_not_the_socratexai_root(home):
    other = make_project(home, "app")
    with pytest.raises(configurator.ApiError) as err:
        configurator.Session(other, home, defaults=True)
    assert err.value.status == 403 and "SocratexAI project" in err.value.message


def test_the_command_exits_non_zero_and_serves_nothing_elsewhere(home):
    other = make_project(home, "app")
    run = subprocess.run([sys.executable, str(SOX), "configure", "--defaults", "--no-open", "--project", str(other), "--root", str(home)],
                         capture_output=True, text=True, timeout=30)
    assert run.returncode != 0 and "Configurator for" not in run.stdout and "SocratexAI project" in run.stderr


def test_a_copy_of_the_repo_is_not_the_socratexai_project(home, tmp_path):
    copy = tmp_path / "copy"
    copy.mkdir()
    assert not actions.is_home(copy, home) and actions.is_home(home, home)


# ---------- state ----------

def test_the_state_is_the_defaults_without_project_choices(defaults_server):
    status, state = call(defaults_server, "/api/state")
    assert status == 200 and state["mode"] == "defaults" and state["manifest"]["hash"]
    assert state["load"] == {"layers": {}, "groups": {}, "ids": {}}
    assert {i["id"] for i in state["items"] if i["kind"] == "rule"} <= set(manifest.load(REPO)["entries"]) | {"core.misc", "routing.core", "safety.rules"}
    assert "beta" in {a["id"] for a in state["actions"]["all"]}
    page = Path(configurator.PAGE).read_text(encoding="utf-8")
    assert "Editing SocratexAI defaults, not a project" in page


# ---------- apply ----------

def apply(srv, entries, expect=None):
    state = call(srv, "/api/state")[1]
    return call(srv, "/api/defaults/apply", {"entries": entries, "hash": expect or state["manifest"]["hash"]})


def test_apply_writes_only_default_and_editable_of_existing_entries_after_a_backup(home, defaults_server):
    before = json.loads(manifest_text(home))
    status, result = apply(defaults_server, {"core.misc": {"default": "off", "editable": False}, "alpha": {"default": False}})
    assert status == 200 and sorted(result["changed"]) == ["alpha", "core.misc"] and Path(result["backup"]).is_file()
    after = json.loads(manifest_text(home))
    assert after["entries"]["core.misc"] == {**before["entries"]["core.misc"], "default": "off", "editable": False}
    assert after["entries"]["alpha"] == {**before["entries"]["alpha"], "default": False}
    assert after["tree"] == before["tree"] and list(after["entries"]) == list(before["entries"])      # no id, order or tree change
    untouched = {k: v for k, v in after["entries"].items() if k not in ("core.misc", "alpha")}
    assert untouched == {k: v for k, v in before["entries"].items() if k not in ("core.misc", "alpha")}
    assert manifest.load(home, check_sources=True)                                                     # still valid
    assert Path(result["backup"]).read_text(encoding="utf-8") == json.dumps(before, indent=2, ensure_ascii=False) + "\n"


def test_a_default_equal_to_the_built_in_value_is_dropped(home, defaults_server):
    apply(defaults_server, {"core.misc": {"default": "off"}})
    assert apply(defaults_server, {"core.misc": {"default": "always"}})[0] == 200            # core.misc is always when nobody chose
    assert "default" not in json.loads(manifest_text(home))["entries"]["core.misc"]


def test_a_stale_page_gets_409_and_nothing_is_written(home, defaults_server):
    text = manifest_text(home)
    status, body = apply(defaults_server, {"core.misc": {"default": "off"}}, expect="0" * 64)
    assert status == 409 and "changed on disk" in body["error"] and manifest_text(home) == text


@pytest.mark.parametrize("entries", [
    {"../../etc/passwd": {"default": "off"}},
    {"no.such.id": {"default": "off"}},
    {"core.misc": {"source": "/etc/passwd"}},
    {"core.misc": {"kind": "action"}},
    {"core.misc": {"default": "sometimes"}},
    {"core.misc": {"editable": "no"}},
    {"alpha": {"default": "always"}},
])
def test_a_hostile_body_is_refused_and_writes_nothing(home, defaults_server, entries):
    text = manifest_text(home)
    status, _body = apply(defaults_server, entries)
    assert status == 422 and manifest_text(home) == text


def test_a_body_cannot_name_a_path(home, defaults_server):
    state = call(defaults_server, "/api/state")[1]
    status, _ = call(defaults_server, "/api/defaults/apply", {"entries": {}, "hash": state["manifest"]["hash"], "path": "/tmp/evil"})
    assert status == 400
    assert not Path("/tmp/evil").exists()


def test_a_required_rule_cannot_get_a_lower_default(home, defaults_server):
    status, body = apply(defaults_server, {"safety.rules": {"default": "off"}})
    assert status == 422 and "locked by the code" in body["error"]


def test_a_project_page_cannot_use_the_defaults_endpoint_or_the_other_way_round(home):
    srv = serve(configurator.Session(home, home))
    try:
        assert call(srv, "/api/defaults/apply", {"entries": {}, "hash": ""})[0] == 403
    finally:
        srv.shutdown()
        srv.server_close()
    srv = serve(configurator.Session(home, home, defaults=True))
    try:
        assert call(srv, "/api/save", {"rules": {"mode": "all"}})[0] == 403
    finally:
        srv.shutdown()
        srv.server_close()


# ---------- editable false on a project page ----------

def lock(base: Path, ident: str) -> None:
    data = manifest.load(base, check_sources=False)
    data["entries"][ident]["editable"] = False
    write(base / manifest.PATH, manifest.dumps(data))


def test_a_not_editable_entry_has_no_control_and_a_write_gets_422(home):
    lock(home, "core.misc")
    lock(home, "alpha")
    srv = serve(configurator.Session(home, home))
    try:
        state = call(srv, "/api/state")[1]
        assert {i["id"]: i["editable"] for i in state["items"] if i["id"] == "core.misc"} == {"core.misc": False}
        assert {a["id"]: a["editable"] for a in state["actions"]["all"] if a["id"] == "alpha"} == {"alpha": False}
        body = {"rules": {"mode": "all", "groups": [], "ids": []}, "load": {"layers": {}, "groups": {}, "ids": {"core.misc": "off"}}}
        status, answer = call(srv, "/api/save", body)
        assert status == 422 and "not editable" in json.dumps(answer)
        status, answer = call(srv, "/api/preview", {**body, "load": None, "actions": []})
        assert status == 422 and "alpha" in json.dumps(answer)
        assert not (home / "local" / "projects" / "SocratexAI" / "config.json").exists()
    finally:
        srv.shutdown()
        srv.server_close()


def test_the_defaults_page_may_still_edit_a_not_editable_entry(home):
    lock(home, "core.misc")
    srv = serve(configurator.Session(home, home, defaults=True))
    try:
        status, _ = apply(srv, {"core.misc": {"editable": True}})
        assert status == 200 and "editable" not in json.loads(manifest_text(home))["entries"]["core.misc"]
    finally:
        srv.shutdown()
        srv.server_close()


# ---------- saving the SocratexAI preset writes the repo defaults ----------

def test_saving_the_socratexai_preset_writes_the_defaults(home, monkeypatch):
    plain = compiler.builtin_levels
    monkeypatch.setattr(compiler, "builtin_levels", lambda base=None: {**plain(base), "per_project": {"core.misc"}})
    session = configurator.Session(home, home)
    block = session.preset_view({"preset": "socratex"})
    rows = {r["key"]: r for r in block["items"]}
    assert block["socratex_editable"] is True and rows["action:alpha"]["manifest"] and not rows["rules-choice"]["manifest"]
    result = session.preset_save({"preset": "socratex", "set": {"action:alpha": False, "rule:core.misc": "off"}, "reset": [],
                                  "hash": block["hashes"]["preset"]})
    assert manifest.light(home)["alpha"]["default"] is False and manifest.light(home)["core.misc"]["default"] == "off"
    assert [r["project"] for r in result["results"] if r["ok"]] == ["SocratexAI"] and all(r["ok"] for r in result["results"])
    assert {r["key"]: r for r in result["block"]["items"]}["action:alpha"]["preset"]["value"] is False
    with pytest.raises(configurator.ApiError) as caught:                      # the manifest changed since that hash
        session.preset_save({"preset": "socratex", "set": {"action:alpha": True}, "reset": [], "hash": block["hashes"]["preset"]})
    assert caught.value.status == 409


@pytest.mark.parametrize("body", [{"set": {"rules-choice": {"mode": "all", "groups": [], "ids": []}}, "reset": []},
                                  {"set": {}, "reset": ["action:alpha"]}])
def test_the_socratexai_preset_refuses_what_the_manifest_cannot_hold(home, body):
    session = configurator.Session(home, home)
    before = manifest_text(home)
    digest = session.preset_view({"preset": "socratex"})["hashes"]["preset"]
    with pytest.raises(configurator.ApiError) as caught:
        session.preset_save({"preset": "socratex", "hash": digest, **body})
    assert caught.value.status == 422 and manifest_text(home) == before


def test_the_launch_project_decides_who_may_change_socratexai(home):
    other = make_project(home, "app")
    session = configurator.Session(other, home)
    block = session.preset_view({"preset": "socratex"})
    assert block["socratex_editable"] is False
    with pytest.raises(configurator.ApiError) as caught:
        session.preset_save({"preset": "socratex", "set": {"action:alpha": False}, "reset": [], "hash": block["hashes"]["preset"]})
    assert caught.value.status == 403


# ---------- "Save default global": what a fresh install loads ----------

def ship(session, gload: dict) -> dict:
    return session.global_default({"global_load": gload, "hash": manifest.file_hash(session.root)})


def test_the_default_global_config_is_picked_up_by_a_fresh_install(home, tmp_path):
    srv = serve(configurator.Session(home, home))
    try:
        state = call(srv, "/api/state")[1]
        status, result = call(srv, "/api/global/default", {"global_load": {"ids": {"core.misc": "off", "safety.rules": "off"}},
                                                           "hash": state["manifest"]["hash"]})
    finally:
        srv.shutdown()
        srv.server_close()
    assert status == 200 and result["changed"] == ["core.misc"] and result["repo_files"] == [manifest.PATH]
    assert len(result["left_out"]) == 1 and result["left_out"][0].startswith("safety.rules:")
    assert manifest.light(home)["core.misc"]["default"] == "off" and all(r["ok"] for r in result["results"])
    assert not (home / "local" / "overrides" / "config.json").exists()
    fresh = tmp_path / "fresh"
    shutil.copytree(home, fresh, ignore=shutil.ignore_patterns("local", "compiled", "state"))
    levels = {i["id"]: compiler.level_of(i) for i in compiler.leveled_global(fresh) if "id" in i}
    assert levels["core.misc"] == "off" and levels["safety.rules"] == "always"


def test_an_unchanged_global_tab_writes_nothing(home):
    before = manifest_text(home)
    result = ship(configurator.Session(home, home), {})
    assert result["changed"] == [] and result["repo_files"] == [] and manifest_text(home) == before


def test_only_the_socratexai_launch_may_save_the_default_global_config(home):
    other = make_project(home, "app")
    before = manifest_text(home)
    with pytest.raises(configurator.ApiError) as caught:
        ship(configurator.Session(other, home), {"ids": {"core.misc": "off"}})
    assert caught.value.status == 403 and manifest_text(home) == before
    srv = serve(configurator.Session(home, home, defaults=True))
    try:
        assert call(srv, "/api/global/default", {"global_load": {}, "hash": ""})[0] == 404
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_stale_page_cannot_save_the_default_global_config(home):
    before = manifest_text(home)
    with pytest.raises(configurator.ApiError) as caught:
        configurator.Session(home, home).global_default({"global_load": {"ids": {"core.misc": "off"}}, "hash": "0" * 64})
    assert caught.value.status == 409 and manifest_text(home) == before


def test_ship_defaults_rewrites_only_the_named_visual_switch(tmp_path):
    import visual
    real = Path(__file__).resolve().parents[1] / "defaults" / "visual.json"
    (tmp_path / "defaults").mkdir()
    (tmp_path / "defaults" / "visual.json").write_bytes(real.read_bytes())
    before = {e["id"]: e["default"] for e in visual.inventory(tmp_path)}
    assert visual.ship_defaults({"side_stack": not before["side_stack"]}, tmp_path) is True
    after = {e["id"]: e["default"] for e in visual.inventory(tmp_path)}
    assert after == {**before, "side_stack": not before["side_stack"]}
    assert visual.ship_defaults({"side_stack": after["side_stack"]}, tmp_path) is False
