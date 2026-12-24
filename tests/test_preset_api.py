"""Tests for the preset API of the configurator (docs/specs/configurator-presets/SPEC.md, stage 2).

Every test works in the temp layout of test_compiler.py; nothing touches the real config files or compiled/."""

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

import actions  # noqa: E402
import catalog  # noqa: E402
import compiler  # noqa: E402
import configurator  # noqa: E402
import core  # noqa: E402
import flowcfg  # noqa: E402
import presets  # noqa: E402
from test_actions import META, manifest_of, skill  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401
from test_configurator import call  # noqa: E402
from test_extensions import manifest as extension  # noqa: E402
from test_presets import OFF_NOTE, ON_NOTE, RULES, layer, load_off, named_preset, project_config, use_preset  # noqa: E402


@pytest.fixture()
def app(root, monkeypatch):
    write(root / "defaults" / "RULES.md", RULES)
    meta = manifest_of(META)
    meta["entries"]["explain"]["editable"] = False
    catalog.put(root, meta["entries"])
    shutil.copy(REPO / "defaults" / "hooks.json", root / "defaults" / "hooks.json")
    for name in ("spec", "explain", "see-edge"):
        skill(root, "skills", name)
    write(root / "packs" / "jira-sync" / "README.md", "# jira-sync\n")
    write(root / "local" / "extensions" / "alpha.json", extension("alpha"))
    write(root / "local" / "extensions" / "beta.json", extension("beta"))
    plain = compiler.builtin_levels
    monkeypatch.setattr(compiler, "builtin_levels",
                        lambda base=None: {**plain(base), "per_project": {"core.misc", "core.extra"}})
    repo = make_project(root)
    make_project(root, "other")
    return root, repo


@pytest.fixture()
def session(app):
    base, repo = app
    return configurator.Session(repo, base)


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def preset_file(base: Path, name: str) -> Path:
    return base / "local" / "presets" / f"{name}.json"


def config_of(base: Path, key: str = "app") -> Path:
    return base / "local" / "projects" / key / "config.json"


def items(block: dict) -> dict:
    return {i["key"]: i for i in block["items"]}


def save_preset(session, name: str, changes: dict | None = None, reset: list | None = None, **more) -> dict:
    block = session.preset_view({"preset": name})
    return session.preset_save({"preset": name, "set": changes or {}, "reset": reset or [], "hash": block["hashes"]["preset"], **more})


def save_project(session, changes: dict | None = None, reset: list | None = None) -> dict:
    hashes = session.preset_view({"preset": "socratex"})["hashes"]
    return session.project_save({"set": changes or {}, "reset": reset or [], "hashes": hashes})


# ---------- state ----------

def test_block_lists_presets_users_and_every_chain_item(app, session):
    base, _repo = app
    named_preset(base, "work", compile=load_off("core.misc"))
    use_preset(base, "work", "other")
    block = session.preset_view({"preset": "work"})
    assert block["view"] == "work" and block["assigned"] == "socratex" and block["starred"] == "socratex"
    assert block["presets"] == [{"id": "socratex", "name": "SocratexAI", "users": ["app"]},
                                {"id": "work", "name": "work", "users": ["other"]}]
    assert block["projects"] == [{"key": "app", "available": True}, {"key": "other", "available": True}]
    assert block["project"] == "app" and block["followers"] == ["app"] and block["socratex_editable"] is False
    found = items(block)
    for key in ("rule:core.misc", "rules-choice", "action:spec", "ext:alpha", "hook:uce_check", "flow:small_tasks",
                "flow:files.spec", "flow:channels", "rule:project.project"):
        assert key in found, key
    misc = found["rule:core.misc"]
    assert misc["preset"] == {"own": True, "value": "off"} and misc["socratex"] == "always" and misc["per_project"]
    assert misc["project"] == {"own": False, "value": "always", "inherited": "always", "from": "socratex"}
    assert found["rule:project.project"]["presettable"] is False and found["rule:project.project"]["preset"] is None
    assert found["flow:channels"]["presettable"] is False
    assert found["action:explain"]["editable"] is False and found["action:spec"]["editable"] is True
    assert set(block["hashes"]) == {"preset", "project", "project_json", "flow_files", "channels", "machine", "star"}


def test_values_say_where_they_come_from(app, session):
    base, _repo = app
    named_preset(base, "work", compile={"load": {"ids": {"core.misc": "off"}}, "actions": {"switches": {"jira-sync": False}}},
                 extensions={"$append": ["alpha"]}, flow={"small_tasks": "ask"})
    write(base / "local" / "groups" / "g1" / "config.json", layer(flow={"small_tasks": "run"}))
    use_preset(base, "work")
    project_config(base, extensions={"$append": ["beta"]})
    found = items(session.preset_view({"preset": "work"}))
    assert found["ext:alpha"]["project"] == {"own": False, "value": True, "inherited": True, "from": "preset"}
    assert found["ext:beta"]["project"] == {"own": True, "value": True, "inherited": False, "from": "socratex"}
    assert found["action:jira-sync"]["project"]["from"] == "preset" and found["action:jira-sync"]["socratex"] is True
    assert found["flow:small_tasks"]["project"] == {"own": False, "value": "run", "inherited": "run", "from": "group"}
    assert found["flow:small_tasks"]["preset"] == {"own": True, "value": "ask"} and found["flow:small_tasks"]["socratex"] == "skip"
    assert found["rule:core.extra"]["project"]["value"] == "off"      # it needs core.misc


def test_state_carries_the_block_and_the_page_shape_is_kept(app):
    base, repo = app
    state = configurator.Session(repo, base).state()
    assert state["presets"]["view"] == "socratex" and state["items"] and state["preview"]["ok"]


# ---------- new, delete, assign ----------

def test_new_copies_the_viewed_preset_and_delete_refuses_a_used_one(app, session):
    base, _repo = app
    named_preset(base, "work", risk_rules=["x"])
    block = session.preset_new({"name": "copy", "source": "work"})
    made = block["view"]
    assert read(preset_file(base, made)) == layer(name="copy", risk_rules=["x"])
    assert read(preset_file(base, session.preset_new({"name": "empty", "source": "socratex"})["view"])) == layer(name="empty")
    use_preset(base, "work", "other")
    for name in ("work", "socratex"):
        with pytest.raises(configurator.ApiError) as caught:
            session.preset_delete({"preset": name})
        assert caught.value.status == 409
    assert session.preset_delete({"preset": made})["view"] == "socratex"
    assert not preset_file(base, made).exists()


@pytest.mark.parametrize("body", [{"name": "SocratexAI"}, {"name": ""}, {"name": "ok", "source": "../../x"}, {"name": "x" * 300}])
def test_bad_names_are_refused(session, body):
    with pytest.raises(configurator.ApiError):
        session.preset_new(body)


def test_assign_writes_only_the_preset_field_and_compiles(app, session):
    base, repo = app
    named_preset(base, "work", compile=load_off("core.misc"))
    path = base / "local" / "projects" / "app" / "project.json"
    before = read(path)
    digest = session.preset_view({"preset": "work"})["hashes"]["project_json"]
    result = session.preset_assign({"preset": "work", "hash": digest})
    assert read(path) == {**before, "preset": "work"} and result["assigned"] == "work"
    assert OFF_NOTE in (base / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")
    with pytest.raises(configurator.ApiError) as caught:                      # the old hash is stale now
        session.preset_assign({"preset": "socratex", "hash": digest})
    assert caught.value.status == 409
    session.preset_assign({"preset": "socratex", "hash": result["hashes"]["project_json"]})
    assert read(path) == before
    with pytest.raises(configurator.ApiError):
        session.preset_assign({"preset": "gone", "hash": session.preset_view({"preset": "socratex"})["hashes"]["project_json"]})


# ---------- saving a preset ----------

def test_preset_save_writes_only_the_preset_and_recompiles_its_users(app, session):
    base, _repo = app
    named_preset(base, "work")
    use_preset(base, "work", "other")
    result = save_preset(session, "work", {"rule:core.misc": "off", "ext:alpha": True, "action:see-edge": True,
                                           "flow:small_tasks": "lite", "hook:uce_check": False,
                                           "flow:files.spec": {"where": "none", "path": "a/{name}.md", "commit": "no"}})
    assert [(r["project"], r["ok"]) for r in result["results"]] == [("other", True)]
    saved = read(preset_file(base, "work"))
    assert saved["compile"] == {"load": {"ids": {"core.misc": "off"}}, "actions": {"switches": {"see-edge": True}}}
    assert saved["extensions"] == {"$append": ["alpha"]} and saved["hooks"] == {"uce_check": False}
    assert saved["flow"]["files"]["spec"]["where"] == "none"
    assert OFF_NOTE in (base / "compiled" / "other" / "CLAUDE.md").read_text(encoding="utf-8")
    assert not (base / "compiled" / "app").exists() and not config_of(base).exists()
    assert not (base / "local" / "overrides" / "config.json").exists()
    assert items(result["block"])["rule:core.misc"]["preset"]["own"] is True


def test_reset_removes_the_key_and_the_value_follows_the_layer_below(app, session):
    base, _repo = app
    named_preset(base, "work")
    use_preset(base, "work")
    keys = ["rule:core.misc", "ext:alpha", "action:see-edge", "flow:small_tasks", "hook:uce_check"]
    save_preset(session, "work", dict(zip(keys, ["off", True, True, "ask", False])))
    result = save_preset(session, "work", reset=keys)
    assert read(preset_file(base, "work")) == {"schema_version": 1}
    assert not any(items(result["block"])[k]["preset"]["own"] for k in keys)


def test_socratexai_is_view_only_outside_the_socratexai_project(app, session):
    base, _repo = app
    manifest_before = (base / "defaults" / "settings.json").read_bytes()
    with pytest.raises(configurator.ApiError) as caught:
        save_preset(session, "socratex", {"action:spec": False})
    assert caught.value.status == 403 and (base / "defaults" / "settings.json").read_bytes() == manifest_before


def test_default_off_change_recompiles_every_project(app, session):
    base, _repo = app
    named_preset(base, "star")
    presets.star("star", base)
    named_preset(base, "work")
    use_preset(base, "work", "other")
    result = save_preset(session, "star", {"rule:core.misc": "off"})
    assert sorted(r["project"] for r in result["results"]) == ["app", "other"]
    assert ON_NOTE in (base / "compiled" / "other" / "CLAUDE.md").read_text(encoding="utf-8")
    assert OFF_NOTE in (base / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")


def test_a_failing_project_is_reported_and_keeps_its_old_text(app, session):
    base, _repo = app
    named_preset(base, "work")
    use_preset(base, "work")
    use_preset(base, "work", "other")
    save_preset(session, "work", {"rule:core.misc": "off"})
    old = (base / "compiled" / "other" / "CLAUDE.md").read_text(encoding="utf-8")
    project_config(base, "other", compile={"load": {"ids": {"nope.nope": "off"}}})
    result = save_preset(session, "work", reset=["rule:core.misc"])
    by_key = {r["project"]: r for r in result["results"]}
    assert by_key["app"]["ok"] and not by_key["other"]["ok"] and "nope.nope" in by_key["other"]["error"]
    assert (base / "compiled" / "other" / "CLAUDE.md").read_text(encoding="utf-8") == old
    assert read(preset_file(base, "work")) == {"schema_version": 1}


@pytest.mark.parametrize("changes", [
    {"action:explain": False}, {"rule:project.project": "off"}, {"rule:nope": "off"}, {"rule:core.misc": "sometimes"},
    {"ext:nope": True}, {"flow:channels": []}, {"safety:allow": ["x"]}, {"flow:files.spec": {"where": "moon"}},
])
def test_a_bad_or_locked_change_writes_nothing(app, session, changes):
    base, _repo = app
    path = named_preset(base, "work")
    with pytest.raises(configurator.ApiError) as caught:
        save_preset(session, "work", changes)
    assert caught.value.status == 422 and read(path) == {"schema_version": 1}


def test_a_stale_hash_writes_nothing(app, session):
    base, _repo = app
    path = named_preset(base, "work")
    digest = session.preset_view({"preset": "work"})["hashes"]["preset"]
    write(path, layer(risk_rules=["x"]))
    with pytest.raises(configurator.ApiError) as caught:
        session.preset_save({"preset": "work", "set": {"rule:core.misc": "off"}, "reset": [], "hash": digest})
    assert caught.value.status == 409 and read(path) == layer(risk_rules=["x"])
    hashes = session.preset_view({"preset": "work"})["hashes"]
    project_config(base, risk_rules=["y"])
    with pytest.raises(configurator.ApiError) as caught:
        session.project_save({"set": {"rule:core.misc": "off"}, "reset": [], "hashes": hashes})
    assert caught.value.status == 409 and read(config_of(base)) == layer(risk_rules=["y"])


# ---------- saving the project ----------

def test_project_save_writes_only_the_project_and_reset_follows_the_preset(app, session):
    base, repo = app
    named_preset(base, "work", compile=load_off("core.misc"), extensions={"$append": ["alpha"]})
    use_preset(base, "work")
    preset_before = read(preset_file(base, "work"))
    result = save_project(session, {"rule:core.misc": "always", "ext:alpha": False, "action:see-edge": True,
                                    "flow:files.spec": {"where": "none", "path": "a/{name}.md", "commit": "no"},
                                    "flow:channels": []})
    saved = read(config_of(base))
    assert saved["compile"]["load"]["ids"] == {"core.misc": "always"} and saved["extensions"] == {"$remove": ["alpha"]}
    assert read(config_of(base).with_name("flow-files.json"))["files"]["spec"]["where"] == "none"
    assert read(preset_file(base, "work")) == preset_before and result["compiled"]["chars"] > 0
    assert items(result["block"])["ext:alpha"]["project"]["own"] is True
    result = save_project(session, reset=["rule:core.misc", "ext:alpha", "action:see-edge", "flow:files.spec", "flow:channels"])
    assert read(config_of(base)) == {"schema_version": 1}
    assert not config_of(base).with_name("doc-channels.json").exists()
    assert items(result["block"])["rule:core.misc"]["project"] == {"own": False, "value": "off", "inherited": "off", "from": "preset"}


def test_a_project_save_that_does_not_compile_restores_the_files(app, session):
    base, _repo = app
    project_config(base, compile={"load": {"ids": {"nope.nope": "off"}}})
    with pytest.raises(configurator.ApiError) as caught:
        save_project(session, {"rule:core.misc": "off"})
    assert caught.value.status == 422
    assert read(config_of(base)) == layer(compile={"load": {"ids": {"nope.nope": "off"}}})


def test_a_full_action_list_becomes_switches_relative_to_what_is_inherited(app, session):
    base, repo = app
    project_config(base, compile={"actions": {"enabled": ["spec"]}})
    save_project(session, reset=["action:see-edge"])
    assert read(config_of(base))["compile"]["actions"] == {"switches": {"jira-sync": False}}
    on = actions.enabled_ids(compiler.config_values(str(repo), base), actions.build(base), repo, base)
    assert "see-edge" in on and "jira-sync" not in on


def test_a_later_full_action_list_replaces_earlier_switches(app):
    base, repo = app
    write(base / "local" / "overrides" / "config.json", layer(compile={"actions": {"switches": {"see-edge": True}}}))
    project_config(base, compile={"actions": {"enabled": ["spec"]}})
    for argument in (str(repo), "app"):
        on = actions.enabled_ids(compiler.config_values(argument, base), actions.build(base), repo, base)
        assert "spec" in on and "see-edge" not in on


def test_preset_file_policy_reaches_the_project(app):
    base, repo = app
    entry = {"where": "none", "path": "a/{name}.md", "commit": "no"}
    write(base / "local" / "overrides" / "config.json", layer(flow={"files": {"spec": entry}}))
    data_dir = base / "local" / "projects" / "app"
    assert flowcfg.load_policy(data_dir, base, core.resolve(repo, base)["values"])["spec"] == entry
    assert flowcfg.resolve_path("spec", "x", repo, data_dir, data_dir, root=base)["path"] is None


# ---------- HTTP ----------

def test_the_endpoints_answer_over_http_and_refuse_defaults_mode(app):
    base, repo = app
    srv = configurator.ConfigServer(configurator.Session(repo, base), idle_timeout=60, heartbeat_timeout=60)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        status, block = call(srv, "POST", "/api/preset/new", {"name": "work", "source": "socratex"})
        assert status == 200
        work = block["view"]
        status, block = call(srv, "POST", "/api/preset/view", {"preset": work})
        status, saved = call(srv, "POST", "/api/preset/save",
                             {"preset": work, "set": {"rule:core.misc": "off"}, "reset": [], "hash": block["hashes"]["preset"]})
        assert status == 200 and saved["results"] == []
        status, block = call(srv, "POST", "/api/preset/assign", {"preset": work, "hash": block["hashes"]["project_json"]})
        assert status == 200 and block["assigned"] == work
        status, saved = call(srv, "POST", "/api/project/save", {"set": {}, "reset": [], "hashes": block["hashes"]})
        assert status == 200
        status, _ = call(srv, "POST", "/api/preset/delete", {"preset": work})
        assert status == 409
        assert srv.guard.reason() is None                              # these saves do not stop the server
    finally:
        srv.shutdown()
        srv.server_close()


# ---------- what the page needs besides the layers ----------

def test_a_missing_assigned_preset_does_not_break_the_page(app, session):
    base, _repo = app
    named_preset(base, "work")
    use_preset(base, "work")
    preset_file(base, "work").unlink()
    state = session.state()
    assert "work" in state["preset_error"]
    assert state["presets"]["view"] == "socratex" and state["presets"]["assigned"] == "socratex"
    with pytest.raises(compiler.CompileError):
        compiler.compile_project(str(session.repo), base)      # compiling stays strict
    session.preset_assign({"preset": "socratex", "hash": state["presets"]["hashes"]["project_json"]})
    assert "preset_error" not in session.state()


def test_global_save_writes_machine_levels_only(app, session):
    base, _repo = app
    machine = base / "local" / "overrides" / "config.json"
    levels = {"layers": {}, "groups": {}, "ids": {"safety.rules": "always"}}
    block = session.preset_view({"preset": "socratex"})
    session.global_save({"global_load": levels, "hash": block["hashes"]["machine"]})
    assert read(machine)["compile"] == {"global_load": levels}
    assert not config_of(base).exists()
    with pytest.raises(configurator.ApiError) as error:        # the file changed since that hash
        session.global_save({"global_load": levels, "hash": block["hashes"]["machine"]})
    assert error.value.status == 409


# ---------- stars, names, info, one configurator for many projects ----------

def test_opening_the_page_migrates_the_old_default_preset(app):
    base, repo = app
    write(base / "local" / "overrides" / "config.json", layer(adapter="duo", risk_rules=["a"]))
    block = configurator.Session(repo, base).preset_view({"preset": "socratex"})
    mine = block["starred"]
    assert [p["id"] for p in block["presets"]] == ["socratex", mine] and block["assigned"] == mine
    assert read(base / "local" / "overrides" / "config.json") == layer(adapter="duo")


def test_star_recompiles_what_it_affects(app, session):
    base, _repo = app
    named_preset(base, "work", compile=load_off("core.misc"))
    named_preset(base, "pin")
    use_preset(base, "pin", "other")
    block = session.preset_view({"preset": "work"})
    result = session.preset_star({"preset": "work", "hash": block["hashes"]["star"]})
    assert sorted(r["project"] for r in result["results"]) == ["app", "other"]        # `other` notes what the star switches off
    assert all(r["ok"] for r in result["results"]) and result["block"]["starred"] == "work"
    assert result["block"]["followers"] == ["app"]
    assert OFF_NOTE in (base / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")
    with pytest.raises(configurator.ApiError) as caught:
        session.preset_star({"preset": "socratex", "hash": block["hashes"]["star"]})
    assert caught.value.status == 409
    with pytest.raises(configurator.ApiError) as caught:
        session.preset_delete({"preset": "work"})
    assert caught.value.status == 409
    with pytest.raises(configurator.ApiError) as caught:
        session.preset_star({"preset": "gone", "hash": result["block"]["hashes"]["star"]})
    assert caught.value.status == 404


def test_rename_keeps_the_identity(app, session):
    base, _repo = app
    named_preset(base, "work", risk_rules=["x"])
    use_preset(base, "work")
    digest = session.preset_view({"preset": "work"})["hashes"]["preset"]
    block = session.preset_rename({"preset": "work", "name": "Night shift", "hash": digest})
    assert block["view"] == "work" and block["assigned"] == "work"
    assert read(preset_file(base, "work")) == layer(name="Night shift", risk_rules=["x"])
    for body in ({"preset": "work", "name": "x", "hash": digest}, {"preset": "socratex", "name": "x", "hash": "absent"},
                 {"preset": "work", "name": "SocratexAI", "hash": block["hashes"]["preset"]}):
        with pytest.raises(configurator.ApiError):
            session.preset_rename(body)


def test_preset_info_counts_overrides_and_a_preset_can_be_made_from_a_project(app, session):
    base, _repo = app
    named_preset(base, "work", compile=load_off("core.misc"), risk_rules=["x"])
    use_preset(base, "work")
    use_preset(base, "work", "other")
    project_config(base, extensions={"$append": ["beta"]}, hooks={"uce_check": False})
    block = session.preset_view({"preset": "work"})
    assert block["info"] == [{"project": "app", "overrides": 2, "available": True},
                             {"project": "other", "overrides": 0, "available": True}]
    made = session.preset_from_project({"name": "From app", "project": "app"})["view"]
    data = read(preset_file(base, made))
    assert data["name"] == "From app" and data["risk_rules"] == ["x"] and data["compile"]["load"]["ids"] == {"core.misc": "off"}
    assert data["extensions"] == {"$append": ["beta"]} and data["hooks"] == {"uce_check": False}
    with pytest.raises(configurator.ApiError) as caught:
        session.preset_from_project({"name": "y", "project": "../app"})
    assert caught.value.status == 404


def test_one_server_edits_many_projects_by_key_only(app):
    base, repo = app
    gone = base / "local" / "projects" / "gone" / "project.json"
    write(gone, {"schema_version": 1, "name": "gone", "path": str(base / "not-there")})
    srv = configurator.ConfigServer(configurator.Session(repo, base), idle_timeout=60, heartbeat_timeout=60)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def ask(path, body=None, key="other"):
        conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=30)
        head = {"Host": f"127.0.0.1:{srv.port}", "X-Project": key, "Content-Type": "application/json"}
        conn.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), head)
        res = conn.getresponse()
        out = res.status, json.loads(res.read())
        conn.close()
        return out

    try:
        status, block = ask("/api/preset/view", {"preset": "socratex"})
        assert status == 200 and block["project"] == "other"
        assert {p["key"]: p["available"] for p in block["projects"]} == {"app": True, "gone": False, "other": True}
        status, _ = ask("/api/project/save", {"set": {"rule:core.misc": "off"}, "reset": [], "hashes": block["hashes"]})
        assert status == 200 and config_of(base, "other").is_file() and not config_of(base).exists()
        assert ask("/api/preset/view", {"preset": "socratex"}, key="nope")[0] == 404
        assert ask("/api/preset/view", {"preset": "socratex"}, key="../other")[0] == 404
        assert ask("/api/preset/view", {"preset": "socratex"}, key="gone")[0] == 409
        assert ask("/api/preset/view", {"preset": "socratex"}, key="app")[1]["project"] == "app"
    finally:
        srv.shutdown()
        srv.server_close()


# ---------- compare ----------

def test_compare_preset_gives_the_values_of_the_other_preset_and_no_notes(app, session):
    base, _repo = app
    named_preset(base, "work", extensions={"$append": ["alpha"]}, flow={"small_tasks": "ask"})
    found = session.compare({"kind": "preset", "target": "work"})
    assert found["kind"] == "preset" and found["target"] == "work"
    assert found["values"]["ext:alpha"] is True and found["values"]["flow:small_tasks"] == "ask"
    assert found["comments"] == {} and found["overrides"] == {}


def test_compare_project_gives_its_values_and_its_notes(app, session):
    base, _repo = app
    project_config(base, "other", extensions={"$append": ["beta"]})
    write(base / "local" / "comments" / "other.json", {"comments": {"rule:project/core.misc": {"text": "ask me", "label": "x", "file": ""}}})
    found = session.compare({"kind": "project", "target": "other"})
    assert found["name"] == "other" and found["values"]["ext:beta"] is True
    assert found["comments"] == {"rule:project/core.misc": "ask me"}


@pytest.mark.parametrize("body", [{"kind": "group", "target": "x"}, {"kind": "project", "target": "nope"},
                                  {"kind": "preset", "target": "0" * 32}, {"kind": "preset"}])
def test_compare_refuses_bad_input(session, body):
    with pytest.raises(configurator.ApiError):
        session.compare(body)


def test_compare_writes_nothing(app, session):
    base, _repo = app
    named_preset(base, "work")
    before = sorted(p.name for p in (base / "local").rglob("*") if p.is_file())
    session.compare({"kind": "preset", "target": "work"})
    assert before == sorted(p.name for p in (base / "local").rglob("*") if p.is_file())


# ---------- open the file behind a Project info line ----------

def test_places_presets_and_detected_files_can_be_opened(app, session, monkeypatch):
    base, repo = app
    named_preset(base, "work")
    opened = []
    monkeypatch.setattr("rownotes.open_file", lambda path: opened.append(path) or "file")
    assert session.open_row({"key": "place:Project folder"})["opened"] == "file"
    assert opened == [repo]
    session.open_row({"key": "preset:work"})
    assert opened[-1] == preset_file(base, "work")
    detected = [i for i in session.project_info()["files"] if i["found"]]
    if detected:
        session.open_row({"key": "detected:" + detected[0]["file"]})
    for key in ("place:nope", "detected:nope", "preset:" + "0" * 32):
        with pytest.raises(configurator.ApiError):
            session.open_row({"key": key})


def test_open_asks_file_or_folder(app, session, monkeypatch):
    base, repo = app
    named_preset(base, "work")
    opened = []
    monkeypatch.setattr("rownotes.open_file", lambda path: opened.append(path) or "x")
    session.open_row({"key": "preset:work", "mode": "file"})
    session.open_row({"key": "preset:work", "mode": "folder"})
    assert opened[0] == preset_file(base, "work") and opened[1] == preset_file(base, "work").parent
    with pytest.raises(configurator.ApiError):
        session.open_row({"key": "preset:work", "mode": "both"})
