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
