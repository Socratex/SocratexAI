"""Tests for the configurator server (core/configurator.py, phase 5): state, preview, save, security checks, shutdown.

Every test works in the temp layout of test_compiler.py; the real config files and compiled/ are never touched."""

from __future__ import annotations

import http.client
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import compiler  # noqa: E402
import configurator  # noqa: E402
from test_compile_config import PROJECT, RULES  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401

SOX = REPO / "core" / "sox"
ALL = {"mode": "all", "groups": [], "ids": []}
RULE_REQUIRES = ("<!-- rule: arch.base -->\n## Base\nBASE\n\n<!-- rule: arch.top requires=arch.base -->\n## Top\nTOP\n\n"
                 "<!-- rule: arch.alt conflicts=arch.top -->\n## Alt\nALT\n\n"
                 "<!-- rule: arch.must required -->\n## Must\nMUST-FACT\n")


@pytest.fixture()
def app(root):
    write(root / "defaults" / "RULES.md", RULES)
    repo = make_project(root)
    write(root / "local" / "projects" / "app" / "PROJECT.md", PROJECT + "\n" + RULE_REQUIRES)
    return root, repo


@pytest.fixture()
def server(app):
    base, repo = app
    srv = configurator.ConfigServer(configurator.Session(repo, base), idle_timeout=60, heartbeat_timeout=60)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def call(srv, method, path, body=None, headers=None, host=None):
    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
    head = {"Host": host or f"127.0.0.1:{srv.port}", **(headers or {})}
    data = None
    if body is not None:
        data = json.dumps(body)
        head["Content-Type"] = "application/json"
    conn.request(method, path, data, head)
    res = conn.getresponse()
    raw = res.read()
    conn.close()
    try:
        return res.status, json.loads(raw)
    except ValueError:
        return res.status, raw.decode("utf-8")


# ---------- state ----------

def test_state_lists_rules_actions_and_schema(server):
    status, state = call(server, "GET", "/api/state")
    assert status == 200
    ids = {i["id"] for i in state["items"] if i["kind"] == "rule"}
    assert {"safety.rules", "style.short", "arch.top"} <= ids
    safety = next(i for i in state["items"] if i["id"] == "safety.rules")
    assert safety["required"] and safety["scope"] == "global"
    top = next(i for i in state["items"] if i["id"] == "arch.top")
    assert top["requires"] == ["arch.base"] and top["tokens"] == compiler.tokens(top["chars"])
    assert state["schema"]["properties"]["rules"]["properties"]["mode"]["enum"] == ["all", "include", "exclude"]
    assert state["choice"] == ALL and state["project"]["key"] == "app" and state["project"]["registered"]
    assert Path(state["project"]["config_path"]).as_posix().endswith("local/projects/app/config.json")
    assert state["limit"] == compiler.LIMIT


def test_total_matches_measure(app, server):
    base, repo = app
    _status, state = call(server, "GET", "/api/state")
    measured = compiler.measure_project("app", str(repo), base)
    shown = state["preview"]["total_chars"]
    assert abs(shown - measured["after"]) <= 0.05 * measured["after"]
    assert shown == measured["after"]                     # in fact the same arithmetic
    assert state["preview"]["global_chars"] == measured["global"] and state["preview"]["project_chars"] == measured["project"]


# ---------- preview ----------

def test_preview_shrinks_with_the_choice(server):
    _s, full = call(server, "POST", "/api/preview", {"rules": ALL})
    _s, part = call(server, "POST", "/api/preview", {"rules": {"mode": "include", "groups": [], "ids": ["style.short", "arch.must"]}})
    assert part["ok"] and part["project_chars"] < full["project_chars"]
    assert "style.short" in part["rules"] and "style.long" not in part["rules"]


def test_preview_reports_a_missing_required_rule_and_a_conflict(server):
    _s, result = call(server, "POST", "/api/preview", {"rules": {"mode": "exclude", "groups": [], "ids": ["arch.must"]}})
    assert not result["ok"] and "belong" not in result["errors"][0]
    _s, result = call(server, "POST", "/api/preview", {"rules": {"mode": "include", "groups": [], "ids": ["arch.top"]}})
    assert not result["ok"] and "requires 'arch.base'" in result["errors"][0]
    _s, result = call(server, "POST", "/api/preview", {"rules": {"mode": "include", "groups": [], "ids": ["arch.top", "arch.base", "arch.alt"]}})
    assert not result["ok"] and "conflicts" in result["errors"][0]


def test_preview_counts_the_chosen_actions(server):
    _s, state = call(server, "GET", "/api/state")
    with_triggers = [a["id"] for a in state["actions"]["all"] if a["trigger"]]
    if not with_triggers:
        pytest.skip("test layout has no actions registry")
    _s, none = call(server, "POST", "/api/preview", {"rules": ALL, "actions": []})
    _s, some = call(server, "POST", "/api/preview", {"rules": ALL, "actions": with_triggers[:1]})
    assert some["project_chars"] > none["project_chars"]


# ---------- save ----------

def test_save_writes_the_config_and_compiles(app, server):
    base, repo = app
    choice = {"mode": "include", "groups": [], "ids": ["arch.base", "arch.must", "arch.top", "style.short"]}
    status, result = call(server, "POST", "/api/save", {"rules": choice})
    assert status == 200 and result["compiled"]["chars"] > 0
    saved = json.loads((base / "local" / "projects" / "app" / "config.json").read_text(encoding="utf-8"))
    assert saved["schema_version"] == 1 and saved["compile"]["rules"] == choice
    text = (base / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "SHORT-FACT" in text and "TOP" in text and "LONG-FACT" not in text
    assert result["link"] is None and not (repo / "CLAUDE.local.md").exists()      # no new link is created


def test_state_exposes_levels_and_preview_splits_always_from_on_demand(server):
    _s, state = call(server, "GET", "/api/state")
    top = next(i for i in state["items"] if i["id"] == "arch.top")
    assert top["level"] in ("always", "on-demand", "off") and top["default_level"] in ("always", "on-demand", "off")
    must = next(i for i in state["items"] if i["id"] == "arch.must")
    assert must["level"] == "always"
    _s, base = call(server, "POST", "/api/preview", {"rules": ALL})
    _s, cold = call(server, "POST", "/api/preview", {"rules": ALL, "load": {"ids": {"arch.top": "on-demand"}}})
    assert cold["ok"] and cold["levels"]["arch.top"] == "on-demand"
    assert cold["on_demand_chars"] >= base["on_demand_chars"]
    assert cold["project_chars"] <= base["project_chars"] or "arch.top" in base["levels"]


def test_preview_rejects_a_stray_or_bad_load(server):
    status, _r = call(server, "POST", "/api/preview", {"rules": ALL, "load": {"bogus": {}}})
    assert status == 422
    status, _r = call(server, "POST", "/api/preview", {"rules": ALL, "load": {"ids": {"arch.top": "sometimes"}}})
    assert status == 422


def test_save_writes_the_load_choice(app, server):
    base, _repo = app
    load = {"ids": {"arch.top": "off"}}
    status, result = call(server, "POST", "/api/save", {"rules": {"mode": "all", "groups": [], "ids": []}, "load": load})
    assert status == 200
    saved = json.loads((base / "local" / "projects" / "app" / "config.json").read_text(encoding="utf-8"))
    assert saved["compile"]["load"]["ids"] == {"arch.top": "off"}


@pytest.mark.usefixtures("symlinks")
def test_save_keeps_other_keys_and_refreshes_an_existing_link(app, server):
    base, repo = app
    compiler.compile_project(str(repo), base)
    import delivery
    delivery.link(repo, base / "compiled" / "app" / "CLAUDE.md", base / "compiled")
    config = base / "local" / "projects" / "app" / "config.json"
    write(config, {"schema_version": 1, "codex": {"review": False}})
    status, result = call(server, "POST", "/api/save", {"rules": {"mode": "exclude", "groups": [], "ids": ["style.long", "arch.alt"]}})
    assert status == 200 and result["link"]["status"].startswith("unchanged")
    assert json.loads(config.read_text(encoding="utf-8"))["codex"] == {"review": False}


def test_save_rejects_a_choice_without_required_rules(app, server):
    base, _repo = app
    status, result = call(server, "POST", "/api/save", {"rules": {"mode": "include", "groups": ["style"], "ids": []}})
    assert status == 422 and any("arch.must" in line for line in [result["error"], *result["details"]])
    assert not (base / "local" / "projects" / "app" / "config.json").exists()


def test_save_rejects_schema_errors_with_a_readable_message(server):
    status, result = call(server, "POST", "/api/save", {"rules": {"mode": "some", "groups": [], "ids": []}})
    assert status == 422 and any("mode" in d for d in result["details"])
    status, result = call(server, "POST", "/api/save", {"rules": {"mode": "all", "bogus": 1}})
    assert status == 422 and any("bogus" in d for d in result["details"])
    status, _ = call(server, "POST", "/api/save", {"nothing": 1})
    assert status == 400


def test_save_never_takes_a_path_from_the_client(app, server):
    base, repo = app
    status, _ = call(server, "POST", "/api/save", {"rules": ALL, "path": "/tmp/evil.json", "config_path": str(repo / "x.json")})
    assert status == 200
    assert not Path("/tmp/evil.json").exists() and not (repo / "x.json").exists()
    assert (base / "local" / "projects" / "app" / "config.json").is_file()


def test_unregistered_project_cannot_be_saved(root, tmp_path):
    write(root / "defaults" / "RULES.md", RULES)
    repo = tmp_path / "loose"
    repo.mkdir()
    srv = configurator.ConfigServer(configurator.Session(repo, root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        status, result = call(srv, "POST", "/api/save", {"rules": ALL})
        assert status == 409 and "sox project init" in result["error"]
    finally:
        srv.shutdown()
        srv.server_close()


# ---------- security ----------

def test_page_and_api_need_no_token(server):
    status, page = call(server, "GET", "/")
    assert status == 200 and "<h1>SETUP</h1>" in page          # a reload must always work
    assert call(server, "GET", "/api/state")[0] == 200


def test_foreign_origin_and_host_are_rejected(server):
    assert call(server, "POST", "/api/preview", {"rules": ALL}, headers={"Origin": "https://evil.example"})[0] == 403
    assert call(server, "POST", "/api/preview", {"rules": ALL}, headers={"Origin": "http://127.0.0.1:1"})[0] == 403
    assert call(server, "GET", "/api/state", host="evil.example")[0] == 403          # DNS rebinding
    assert call(server, "POST", "/api/preview", {"rules": ALL}, headers={"Origin": f"http://127.0.0.1:{server.port}"})[0] == 200


def test_post_needs_json_and_a_bounded_body(server):
    conn = http.client.HTTPConnection("127.0.0.1", server.port)
    conn.request("POST", "/api/preview", "x", {"Host": f"127.0.0.1:{server.port}", "Content-Type": "text/plain"})
    assert conn.getresponse().status == 415
    conn.close()
    big = {"rules": {"mode": "include", "groups": [], "ids": ["x" * 100] * 4000}}
    assert call(server, "POST", "/api/preview", big)[0] == 413


def test_a_refused_post_still_gets_its_reply(server):
    """Windows resets a connection closed with unread bytes, so the server reads the body before it refuses."""
    big = "x" * 2_000_000
    assert call(server, "POST", "/api/preview", big, headers={"Origin": "https://evil.example"})[0] == 403
    assert call(server, "POST", "/api/bye", big)[0] == 200


def test_server_listens_on_loopback_only(server):
    assert server.server_address[0] == "127.0.0.1"


# ---------- shutdown ----------

def test_guard_stops_on_idle_bye_and_missing_heartbeat():
    g = configurator.Guard(idle_timeout=100, heartbeat_timeout=10, bye_grace=2)
    now = time.monotonic()
    assert g.reason(now + 5) is None
    assert g.reason(now + 101) == "idle"
    g.touch(ping=True)
    assert g.reason(time.monotonic() + 9) is None
    assert g.reason(time.monotonic() + 11) == "page stopped answering"
    g.bye()
    assert g.reason(time.monotonic() + 1) is None                 # a reload sends bye and comes right back
    assert g.reason(time.monotonic() + 3) == "page closed"
    g.touch()
    assert g.reason(time.monotonic() + 3) is None                 # a new request cancels the bye


def test_server_ends_after_idle_time(app):
    base, repo = app
    srv = configurator.ConfigServer(configurator.Session(repo, base), idle_timeout=0.4)
    started = time.monotonic()
    assert srv.run(poll=0.05) == "idle"
    assert time.monotonic() - started < 5


def test_server_ends_after_bye(app):
    base, repo = app
    srv = configurator.ConfigServer(configurator.Session(repo, base), idle_timeout=60, bye_grace=0.2)
    result = {}
    thread = threading.Thread(target=lambda: result.setdefault("why", srv.run(poll=0.05)))
    thread.start()
    time.sleep(0.2)
    assert call(srv, "POST", "/api/bye", {})[0] == 200
    thread.join(5)
    assert result.get("why") == "page closed"


# ---------- command line ----------

def test_cli_prints_the_address_and_stops_when_idle(app):
    base, repo = app
    done = subprocess.run([sys.executable, str(SOX), "configure", "--root", str(base), "--project", str(repo), "--no-open", "--idle-timeout", "1"],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0
    assert "http://127.0.0.1:" in done.stdout and "?t=" not in done.stdout and "stopped: idle" in done.stdout


def test_cli_rejects_a_missing_folder(app):
    base, _repo = app
    done = subprocess.run([sys.executable, str(SOX), "configure", "--root", str(base), "--project", str(base / "nope"), "--no-open"],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 1 and "not a project folder" in done.stderr


def test_save_writes_global_levels_to_the_machine_wide_layer(app, server, monkeypatch):
    monkeypatch.setattr(configurator.visual, "_backup", lambda: "backup.zip")
    base, _repo = app
    status, state = call(server, "GET", "/api/state")
    free = [i for i in state["items"] if i["scope"] == "global" and i["kind"] == "rule" and not i["required"] and i["inline"]]
    assert free, "the fixture needs a machine-wide rule that can change level"
    target = free[0]["id"]
    body = {"rules": ALL, "global_load": {"ids": {target: "off"}}}
    status, preview = call(server, "POST", "/api/preview", body)
    assert status == 200 and preview["levels"].get(target) in (None, "off")
    status, result = call(server, "POST", "/api/save", body)
    assert status == 200 and result["backup"] == "backup.zip"
    saved = json.loads((base / "local" / "overrides" / "config.json").read_text(encoding="utf-8"))
    assert saved["compile"]["global_load"]["ids"] == {target: "off"}
    assert "load" not in json.loads((base / "local" / "projects" / "app" / "config.json").read_text(encoding="utf-8")).get("compile", {})
    status, state = call(server, "GET", "/api/state")
    assert next(i for i in state["items"] if i["scope"] == "global" and i["id"] == target)["level"] == "off"


def test_server_ends_after_a_successful_save(app):
    base, repo = app
    srv = configurator.ConfigServer(configurator.Session(repo, base), idle_timeout=60)
    result = {}
    thread = threading.Thread(target=lambda: result.setdefault("why", srv.run(poll=0.05)))
    thread.start()
    time.sleep(0.2)
    assert call(srv, "POST", "/api/save", {"rules": ALL})[0] == 200
    thread.join(configurator.SAVED_GRACE + 5)
    assert result.get("why") == "saved"


def test_cli_registers_an_unregistered_project_first(root, tmp_path):
    repo = tmp_path / "loose"
    repo.mkdir()
    done = subprocess.run([sys.executable, str(SOX), "configure", "--root", str(root), "--project", str(repo), "--no-open", "--idle-timeout", "1"],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert "was not registered" in done.stdout and "stopped: idle" in done.stdout
    assert (root / "local" / "projects" / "loose" / "project.json").is_file()
    assert not (repo / ".socratex").exists()                    # storage local adds nothing to the repo


def test_a_broken_record_file_is_shown_and_nothing_is_saved(app, server):
    base, _repo = app
    write(base / "defaults" / "sox.json", "{broken")
    status, state = call(server, "GET", "/api/state")
    assert status == 200 and any("defaults/sox.json" in line for line in state["broken"])
    status, answer = call(server, "POST", "/api/save", {"rules": ALL, "actions": [], "explicit": False})
    assert status == 409 and any("defaults/sox.json" in line for line in answer["details"])


@pytest.mark.parametrize("broken", ["skills/spec/sox.json", "modules/extensions/one.json"])
def test_the_page_names_a_broken_file_wherever_it_lives(app, server, broken):
    base, _repo = app
    write(base / broken, "{broken")
    status, answer = call(server, "GET", "/api/state")
    if status == 200:
        assert any(broken in line for line in answer["broken"])
    else:
        assert any(broken in line for line in answer["details"])
