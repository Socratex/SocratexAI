"""Tests for the row buttons of the configurator (core/rownotes.py): file lookup, opening, comments, tasks."""

from __future__ import annotations

from test_compiler import root  # noqa: F401
from test_configurator import app, call, server  # noqa: F401  (puts core/ on sys.path)
import rownotes


def comment(srv, key, text, label="Style > Why"):
    return call(srv, "POST", "/api/comment", {"key": key, "label": label, "text": text})


def rule_key(srv) -> str:
    row = next(i for i in call(srv, "GET", "/api/state")[1]["items"] if i["kind"] == "rule")
    return f"rule:{row['scope']}/{row['id']}"


def test_comment_is_kept_cleared_and_saved_as_a_task(app, server):
    base, _repo = app
    key = rule_key(server)
    status, body = comment(server, key, "push after every commit")
    assert status == 200 and body["items"][key]["file"]
    assert "push after every commit" in body["prompt"]
    assert call(server, "GET", "/api/state")[1]["comments"]["items"][key]["text"] == "push after every commit"

    assert comment(server, key, "  ")[1]["items"] == {}
    assert call(server, "POST", "/api/task", {})[0] == 400

    comment(server, key, "upload with a script")
    status, body = call(server, "POST", "/api/task", {})
    assert status == 200 and body["comments"]["items"] == {}
    assert "upload with a script" in (base / body["file"]).read_text(encoding="utf-8")


def test_open_resolves_the_file_on_the_server_only(server, monkeypatch):
    opened = []
    monkeypatch.setattr(rownotes, "open_file", lambda path: opened.append(path) or "dialog")
    assert call(server, "POST", "/api/open", {"key": rule_key(server)})[0] == 200
    assert opened and opened[0].is_file()
    for key in ("hook:../../core/sox", "pack:..", "profile:/etc", "visual:flow"):
        assert call(server, "POST", "/api/open", {"key": key})[0] == 404
    assert call(server, "POST", "/api/open", {})[0] == 400
    assert len(opened) == 1


def test_project_size_has_a_floor(server):
    assert call(server, "GET", "/api/state")[1]["info"]["size_gb"] == 0.01


def override(srv, target, text, mode="append"):
    return call(srv, "POST", "/api/override", {"target": target, "mode": mode, "text": text})


def test_override_note_is_compiled_shown_and_read_back_from_the_file(app, server):
    base, _repo = app
    status, body = override(server, "arch.base", "PUSH-AT-ONCE")
    assert status == 200 and body["arch.base"]["text"] == "PUSH-AT-ONCE" and body["arch.base"]["editable"]
    path = base / "local" / "projects" / "app" / "rules" / "OVERRIDES.md"
    assert "PUSH-AT-ONCE" in (base / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")

    path.write_text(path.read_text(encoding="utf-8").replace("PUSH-AT-ONCE", "EDITED-BY-HAND"), encoding="utf-8")
    state = call(server, "GET", "/api/state")[1]
    assert state["overrides"]["arch.base"]["text"] == "EDITED-BY-HAND"
    assert not [i for i in state["items"] if i["id"].startswith("override.")]

    assert override(server, "arch.base", "")[1] == {}
    assert not path.exists()


def test_override_that_cannot_work_is_refused(app, server):
    assert override(server, "arch.must", "no", mode="replace")[0] == 422
    assert override(server, "arch.none", "x")[0] == 404
    assert override(server, "arch.base", "<!-- rule: a.b -->")[0] == 400
    assert call(server, "GET", "/api/state")[1]["overrides"] == {}


def test_storage_moves_only_after_a_preview(app, server):
    base, repo = app
    override(server, "arch.base", "KEPT")
    plan = call(server, "POST", "/api/storage/plan", {"to": "repo"})[1]
    assert call(server, "POST", "/api/storage/apply", {"to": "repo", "plan_id": "stale"})[0] == 409
    status, _ = call(server, "POST", "/api/storage/apply", {"to": "repo", "plan_id": plan["id"]})
    assert status == 200
    state = call(server, "GET", "/api/state")[1]
    assert state["project"]["storage"] == "repo" and state["overrides"]["arch.base"]["text"] == "KEPT"
