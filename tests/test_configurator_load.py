"""Tests of loading in parts: the read memo of one request, the slow parts outside /api/state, the page's cache scope and
the usual port. Temp layout only."""

from __future__ import annotations

import pytest

import configurator
import core
from test_compiler import make_project, root, write  # noqa: F401
from test_configurator import app, call, server  # noqa: F401


def test_memo_reads_once_and_is_gone_after_the_block(tmp_path):
    seen = []

    @core.memoized
    def read(path):
        seen.append(path)
        return {"text": path.read_text(encoding="utf-8")}

    file = tmp_path / "a.txt"
    write(file, "old")
    with core.read_memo():
        read(file)["text"] = "changed by a caller"
        with core.read_memo():
            assert read(file) == {"text": "old"}
    assert len(seen) == 1
    write(file, "new")
    with core.read_memo():
        assert read(file) == {"text": "new"}
    assert read(file) == {"text": "new"} and len(seen) == 3


def test_an_edit_between_requests_is_seen(server):
    session = server.session
    before = call(server, "GET", "/api/state")[1]
    write(session.config_path, '{"schema_version": 1, "compile": {"load": {"ids": {"arch.alt": "off"}}}}')
    after = call(server, "GET", "/api/state")[1]
    assert after["load"] != before["load"] and after["load"]["ids"] == {"arch.alt": "off"}


def test_slow_parts_come_from_details_not_from_state(server, monkeypatch):
    asked = []
    monkeypatch.setattr(configurator.toolver, "version", lambda found: asked.append(found["name"]) or {"sort": "", "version": ""})
    state = call(server, "GET", "/api/state")[1]
    assert not asked and state["info"]["size_gb"] is None
    assert not [r for r in state["options"]["rows"] if "tool" in r]
    status, details = call(server, "GET", "/api/details")
    assert status == 200 and details["project"] == "app" and details["size_gb"] >= 0.01
    assert sorted(details["tools"]) == sorted(set(asked))


def test_page_carries_the_cache_scope(server):
    page = call(server, "GET", "/")[1]
    assert "__SOX_" not in page and 'data-project="app"' in page


def test_without_a_port_the_usual_one_is_taken_else_a_free_one(app, monkeypatch):
    base, repo = app
    first = configurator.serve(configurator.Session(repo, base))
    monkeypatch.setattr(configurator, "USUAL_PORT", first.port)
    second = configurator.serve(configurator.Session(repo, base))
    try:
        assert second.port != first.port
    finally:
        first.server_close()
        second.server_close()
