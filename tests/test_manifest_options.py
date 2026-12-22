"""Extensions, profiles, hooks and flow settings in defaults/configurator.json (spec phase 4): the entries are the one source of
their defaults and of `editable`; the run-time readers, the config resolver, the server and `sync` follow them. Temp layouts only."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))

import configurator  # noqa: E402
import core  # noqa: E402
import flowcfg  # noqa: E402
import hookswitch  # noqa: E402
import manifest  # noqa: E402
import options  # noqa: E402
from test_compiler import root, write  # noqa: E402,F401
from test_configure_default import home  # noqa: E402,F401
from test_extensions import manifest as ext_file  # noqa: E402
from test_manifest import app, put  # noqa: E402,F401


def hook_file(base: Path) -> None:
    (base / "defaults").mkdir(exist_ok=True)
    shutil.copy(REPO / "defaults" / "hooks.json", base / "defaults" / "hooks.json")


def hook(default: bool, **more: object) -> dict:
    return {"kind": "hook", "source": "defaults/hooks.json", "default": default, "install": {"event": "Stop", "wired": False}, **more}


def test_every_option_of_the_repo_has_a_valid_entry():
    data = manifest.load(REPO)
    assert manifest.unregistered(REPO) == []
    kinds = {e["kind"] for e in data["entries"].values()}
    assert {"extension", "profile", "hook", "flow-setting"} <= kinds
    assert all(isinstance(e["default"], bool) for e in data["entries"].values() if e["kind"] in manifest.OPTION_KINDS)


def test_a_hook_takes_its_default_and_its_lock_from_the_manifest(app):
    base, _repo = app
    hook_file(base)
    put(base, {"hook.uce_check": hook(False), "hook.session_compiled": hook(True, editable=False)})
    assert hookswitch.enabled("uce_check", ".", base) is False                    # the default is off: no choice needed
    write(base / "local" / "overrides" / "config.json", {"schema_version": 1, "hooks": {"uce_check": True, "session_compiled": False}})
    assert hookswitch.enabled("uce_check", ".", base) is True                     # a choice still wins over the default
    assert hookswitch.enabled("session_compiled", ".", base) is True              # editable: false: the choice is ignored
    assert hookswitch.enabled("guard", ".", base) is True                         # a safety hook has no switch


def test_a_locked_extension_keeps_its_default_and_a_shipped_file_default_is_ignored(app):
    base, _repo = app
    write(base / "modules" / "extensions" / "alpha.json", ext_file("alpha"))     # the file says default_enabled false: not read
    put(base, {"extension.alpha": {"kind": "extension", "source": "modules/extensions/alpha.json", "default": True, "editable": False}})
    assert "alpha" in core.resolve(None, base)["values"]["extensions"]
    write(base / "local" / "overrides" / "config.json", {"schema_version": 1, "extensions": {"$remove": ["alpha"]}})
    result = core.resolve(None, base)
    assert "alpha" in result["values"]["extensions"] and any("alpha" in n for n in result["notes"])


def test_a_locked_profile_and_flow_setting_ignore_a_layer_choice(app):
    base, _repo = app
    (base / "modules" / "profiles" / "p1").mkdir(parents=True)
    put(base, {"profile.p1": {"kind": "profile", "source": "modules/profiles/p1", "default": True, "editable": False},
               "flow-setting.small_tasks": {"kind": "flow-setting", "source": "(config) flow", "default": "ask", "editable": False}})
    write(base / "local" / "overrides" / "config.json", {"schema_version": 1, "profiles": [], "flow": {"small_tasks": "run"}})
    result = core.resolve(None, base)
    assert result["values"]["profiles"] == ["p1"] and result["values"]["flow"]["small_tasks"] == "ask" and len(result["notes"]) == 2


def test_flow_defaults_come_from_the_entries_and_a_bare_checkout_uses_the_seeds(app, tmp_path):
    base, _repo = app
    assert flowcfg.settings({}, base) == {"small_tasks": "skip", "doc_channels": "configured"}            # no manifest entry: seeds
    seed = manifest.FLOW_SEEDS["files.spec"][2]
    put(base, {"flow-setting.small_tasks": {"kind": "flow-setting", "source": "(config) flow", "default": "run"},
               "flow-setting.files.spec": {"kind": "flow-setting", "source": "(config) flow", "default": {**seed, "where": "local", "commit": "no"}}})
    assert flowcfg.settings({}, base)["small_tasks"] == "run" and flowcfg.settings({"flow": {"small_tasks": "lite"}}, base)["small_tasks"] == "lite"
    policy = flowcfg.load_policy(tmp_path, base)
    assert policy["spec"]["where"] == "local" and policy["spec"]["commit"] == "no" and policy["plan"]["where"] == "repo"
    write(tmp_path / flowcfg.FILES_NAME, {"schema": flowcfg.FILES_SCHEMA, "files": {"spec": {"commit": "yes"}}})
    assert flowcfg.load_policy(tmp_path, base)["spec"] == {**seed, "where": "local", "commit": "yes"}      # the project wins per field


def test_a_bad_option_entry_is_refused_by_the_loader(app):
    base, _repo = app
    for entries in ({"hook.x": {"kind": "hook", "source": "(config) flow"}},                                  # no default
                    {"extension.x": {"kind": "extension", "source": "(config) flow", "default": "yes"}},
                    {"x": {"kind": "hook", "source": "(config) flow", "default": True}},                      # id without the kind prefix
                    {"flow-setting.small_tasks": {"kind": "flow-setting", "source": "(config) flow", "default": "never"}},
                    {"flow-setting.nope": {"kind": "flow-setting", "source": "(config) flow", "default": "skip"}}):
        put(base, entries)
        with pytest.raises(manifest.ManifestError):
            manifest.load(base, check_sources=False)


def test_sync_seeds_new_options_once_and_reports_a_gone_source(app):
    base, _repo = app
    write(base / "modules" / "extensions" / "alpha.json", ext_file("alpha", default_enabled=True))
    hook_file(base)
    put(base, {})
    first = manifest.sync(base)
    assert {"extension.alpha", "hook.guard", "hook.uce_check", "flow-setting.small_tasks"} <= set(first["added"])
    entries = manifest.load(base, check_sources=False)["entries"]
    assert entries["extension.alpha"]["default"] is True and entries["extension.alpha"]["description"] == "use alpha when needed"
    assert entries["hook.guard"]["editable"] is False and entries["hook.uce_check"]["default"] is True
    text = (base / manifest.PATH).read_text(encoding="utf-8")
    assert manifest.sync(base)["added"] == [] and (base / manifest.PATH).read_text(encoding="utf-8") == text
    (base / "modules" / "extensions" / "alpha.json").unlink()
    assert "extension.alpha" in manifest.sync(base)["orphans"]


def test_the_server_refuses_a_write_to_a_locked_option(app):
    base, repo = app
    write(base / "modules" / "extensions" / "alpha.json", ext_file("alpha"))
    hook_file(base)
    put(base, {"extension.alpha": {"kind": "extension", "source": "modules/extensions/alpha.json", "default": True, "editable": False},
               "hook.uce_check": hook(True, editable=False)})
    session = configurator.Session(repo, base)
    for request in ({"extensions": {"mode": "append", "enabled": []}}, {"hooks": {"uce_check": False}}):
        with pytest.raises(configurator.ApiError) as err:
            session.options_plan(request)
        assert err.value.status == 422
    session.options_plan({"hooks": {"uce_check": True}})                          # the saved value passes
    state = session.options_state()
    assert {r["id"]: r["editable"] for r in state["rows"] if r.get("editable") is False} == {"alpha": False, "uce_check": False}
    flow = session.flow_state()
    assert "locked" not in flow and "entries" not in flow
    put(base, {"flow-setting.small_tasks": {"kind": "flow-setting", "source": "(config) flow", "default": "skip", "editable": False}})
    with pytest.raises(configurator.ApiError) as err:
        session._reject_locked_flow({"small_tasks": "run"})
    assert err.value.status == 422 and session.flow_state()["locked"] == ["small_tasks"]


def test_the_defaults_page_shows_options_and_flow_and_edits_them(home):
    hook_file(home)
    write(home / "modules" / "extensions" / "alpha.json", ext_file("alpha"))
    manifest.sync(home)
    session = configurator.Session(home, home, defaults=True)
    state = session.state()
    rows = {r["entry"]: r for r in state["options"]["rows"] if "entry" in r}
    assert rows["extension.alpha"]["enabled"] is False and rows["hook.guard"]["hard_locked"] and not rows["hook.uce_check"]["hard_locked"]
    assert state["flow"]["entries"]["small_tasks"]["default"] == "skip" and "pack" not in {r["kind"] for r in state["options"]["rows"]}
    result = session.defaults_apply({"hash": manifest.file_hash(home), "entries": {
        "extension.alpha": {"default": True}, "hook.uce_check": {"default": False, "editable": False},
        "flow-setting.small_tasks": {"default": "ask"}}})
    assert sorted(result["changed"]) == ["extension.alpha", "flow-setting.small_tasks", "hook.uce_check"]
    after = json.loads((home / manifest.PATH).read_text(encoding="utf-8"))["entries"]
    assert after["extension.alpha"]["default"] is True and after["hook.uce_check"] == {**after["hook.uce_check"], "default": False, "editable": False}
    for bad in ({"hook.guard": {"default": False}}, {"flow-setting.small_tasks": {"default": "never"}}, {"extension.alpha": {"default": None}}):
        with pytest.raises(configurator.ApiError) as err:
            session.defaults_apply({"hash": manifest.file_hash(home), "entries": bad})
        assert err.value.status == 422


def test_a_pack_row_shows_the_title_and_text_of_its_entry(monkeypatch):
    monkeypatch.setattr(manifest, "option_texts", lambda root=None: {"pack.alpha": {"title": "Alpha", "description": "Does alpha."}})
    monkeypatch.setattr(manifest, "light", lambda root=None: {})
    row = options._with_entries([{"kind": "pack", "id": "alpha", "title": "alpha", "summary": "raw"}], None)[0]
    assert (row["title"], row["summary"]) == ("Alpha", "Does alpha.")
