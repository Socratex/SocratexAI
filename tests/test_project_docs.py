"""Tests for the project documentation list (docs/specs/project-docs/SPEC.md): schema, scan, path safety, compiled lines and
the configurator API. Works in the temp layout of test_compiler.py."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from test_preset_api import app, config_of, read, session  # noqa: F401  (fixtures)
from test_compiler import root, write  # noqa: F401

import compiler  # noqa: E402
import configurator  # noqa: E402
import projectdocs  # noqa: E402


def entry(path: str, level: str = "on-demand", source: str = "manual", title: str = "T", description: str = "D") -> dict:
    return {"path": path, "title": title, "description": description, "level": level, "source": source}


def touch(repo: Path, rel: str, text: str = "# Title\n\nbody\n") -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def docs_file(base: Path) -> Path:
    return base / "local" / "projects" / "app" / projectdocs.NAME


def compiled(base: Path) -> str:
    folder = base / "compiled" / "app"
    pointers = folder / "rules" / "project.config-docs.md"     # on demand: the main file only points at it
    return "".join(f.read_text(encoding="utf-8") for f in (folder / "CLAUDE.md", pointers) if f.is_file())


# ---------- scan ----------

def test_scan_finds_readme_claude_md_and_docs_and_skips_the_rest(tmp_path):
    for rel in ("README.md", "README.rst", "CLAUDE.md", "AGENTS.md", "docs/a.md", "docs/sub/b.md", "doc/c.md", "wiki/d.md",
                "docs/node_modules/x.md", "docs/vendor/y.md", "docs/logs/z.md", "docs/.hidden/h.md", "src/readme.md", "docs/e.txt"):
        touch(tmp_path, rel)
    touch(tmp_path, "docs/big.md", "x" * (projectdocs.MAX_BYTES + 1))
    touch(tmp_path, "docs/gen.md", "<!-- auto-generated, do not edit -->\n# G\n")
    paths = [e["path"] for e in projectdocs.scan(tmp_path)]
    assert sorted(paths) == sorted(["CLAUDE.md", "README.md", "README.rst", "docs/a.md", "docs/sub/b.md", "doc/c.md", "wiki/d.md"])
    assert {e["source"] for e in projectdocs.scan(tmp_path)} == {"scan"}
    assert projectdocs.scan(tmp_path)[0]["title"] == "Title"          # first line of the file


def test_scan_of_a_huge_folder_proposes_globs(tmp_path, monkeypatch):
    monkeypatch.setattr(projectdocs, "MAX_FILES", 5)
    for n in range(4):
        touch(tmp_path, f"docs/api/f{n}.md")
        touch(tmp_path, f"docs/guide/g{n}.md")
    touch(tmp_path, "README.md")
    found = {e["path"] for e in projectdocs.scan(tmp_path)}
    assert found == {"README.md", "docs/api/**/*.md", "docs/guide/**/*.md"}


def test_a_new_scan_skips_what_the_list_already_covers(tmp_path):
    touch(tmp_path, "README.md")
    touch(tmp_path, "docs/a.md")
    listed = [entry("docs/*.md")]
    assert [e["path"] for e in projectdocs.new_entries(tmp_path, projectdocs.scan(tmp_path), listed)] == ["README.md"]


# ---------- validation and path safety ----------

@pytest.mark.parametrize("path", ["../x.md", "/etc/passwd", "docs/../../x.md", "", "~/x.md", "C:/x.md", "a\\b.md"])
def test_paths_leaving_the_repo_are_refused(tmp_path, path):
    assert projectdocs.validate(tmp_path, [entry(path)])


def test_a_symlink_out_of_the_repo_is_refused(tmp_path):
    repo, outside = tmp_path / "repo", tmp_path / "outside"
    repo.mkdir()
    touch(outside, "secret.md")
    os.symlink(outside, repo / "docs")
    assert any("symlink" in p for p in projectdocs.validate(repo, [entry("docs/secret.md")]))
    assert projectdocs.file_to_open(repo, "docs/secret.md") is None
    assert projectdocs.files_of(repo, "docs/*.md") == []


def test_schema_checks(tmp_path):
    good = entry("a.md")
    assert projectdocs.validate(tmp_path, [good]) == []
    assert projectdocs.validate(tmp_path, [{**good, "level": "always"}])            # never always
    assert projectdocs.validate(tmp_path, [{**good, "source": "web"}])
    assert projectdocs.validate(tmp_path, [{**good, "extra": 1}])
    assert projectdocs.validate(tmp_path, [good, good])                              # listed twice
    assert projectdocs.validate(tmp_path, "nope")


def test_two_entries_on_one_file_list_it_once_by_the_more_specific(tmp_path):
    touch(tmp_path, "docs/a.md")
    touch(tmp_path, "docs/b.md")
    rows = projectdocs.rows(tmp_path, [entry("docs/*.md"), entry("docs/a.md")])
    assert {r["path"]: r["count"] for r in rows} == {"docs/*.md": 1, "docs/a.md": 1}
    assert len(projectdocs.lines(tmp_path, [entry("docs/*.md"), entry("docs/a.md")])) == 2


def test_missing_and_empty_entries_have_a_status_and_no_line(tmp_path):
    rows = projectdocs.rows(tmp_path, [entry("gone.md"), entry("none/*.md")])
    assert [r["status"] for r in rows] == ["missing", "empty"] and projectdocs.block(tmp_path, [entry("gone.md")]) == ""


# ---------- compiled lines ----------

def test_a_project_without_docs_json_compiles_as_before(app):
    base, repo = app
    compiler.compile_project(str(repo), base)
    assert "Project documents" not in compiled(base)


def test_level_off_removes_only_its_line(session, app):
    base, repo = app
    touch(repo, "docs/a.md")
    touch(repo, "docs/b.md")
    state = session.docs_state()
    session.docs_save({"entries": [entry("docs/a.md", description="about a"), entry("docs/b.md", description="about b")],
                       "hash": state["hash"]})
    text = compiled(base)
    assert "docs/a.md" in text and "docs/b.md" in text and "about a" in text
    session.docs_save({"entries": [entry("docs/a.md", description="about a"), entry("docs/b.md", "off")],
                       "hash": session.docs_state()["hash"]})
    text = compiled(base)
    assert "docs/a.md" in text and "docs/b.md" not in text
    session.docs_save({"entries": [entry("docs/a.md", description="about a"), entry("docs/b.md")], "hash": session.docs_state()["hash"]})
    assert "docs/b.md" in compiled(base)


# ---------- configurator API ----------

def test_state_without_the_file_offers_a_scan(session, app):
    state = session.docs_state()
    assert state["exists"] is False and state["rows"] == [] and state["error"] == ""
    assert configurator.Session.state(session)["docs"]["exists"] is False


def test_scan_then_save_writes_a_valid_file_and_rows(session, app):
    base, repo = app
    touch(repo, "README.md")
    touch(repo, "docs/a.md")
    touch(repo, "docs/node_modules/x.md")
    found = session.docs_scan({})["proposal"]
    assert [e["path"] for e in found] == ["README.md", "docs/a.md"]
    assert not docs_file(base).exists()                                              # a scan writes nothing
    result = session.docs_save({"entries": found, "hash": session.docs_state()["hash"]})
    data = read(docs_file(base))
    assert data["schema"] == projectdocs.SCHEMA and [e["path"] for e in data["entries"]] == ["README.md", "docs/a.md"]
    assert [r["path"] for r in result["docs"]["rows"]] == ["README.md", "docs/a.md"]


def test_edit_persists_after_reload(session, app):
    base, repo = app
    touch(repo, "docs/a.md")
    session.docs_save({"entries": [entry("docs/a.md")], "hash": session.docs_state()["hash"]})
    session.docs_save({"entries": [entry("docs/a.md", title="New title", description="New text")], "hash": session.docs_state()["hash"]})
    again = configurator.Session(repo, base).docs_state()["rows"][0]
    assert (again["title"], again["description"]) == ("New title", "New text")


def test_save_refuses_a_bad_path_and_writes_nothing(session, app):
    base, _repo = app
    with pytest.raises(configurator.ApiError) as err:
        session.docs_save({"entries": [entry("../x.md")], "hash": session.docs_state()["hash"]})
    assert err.value.status == 422 and not docs_file(base).exists()


def test_a_save_on_a_stale_page_is_refused(session, app):
    base, repo = app
    touch(repo, "docs/a.md")
    seen = session.docs_state()["hash"]
    session.docs_save({"entries": [entry("docs/a.md")], "hash": seen})
    with pytest.raises(configurator.ApiError) as err:
        session.docs_save({"entries": [], "hash": seen})
    assert err.value.status == 409 and "docs/a.md" in docs_file(base).read_text(encoding="utf-8")


def test_a_broken_file_is_shown_and_never_overwritten(session, app):
    base, repo = app
    write(docs_file(base), "{not json")
    state = session.docs_state()
    assert state["error"] and state["rows"] == []
    with pytest.raises(configurator.ApiError) as err:
        session.docs_save({"entries": [], "hash": state["hash"]})
    assert err.value.status == 409 and docs_file(base).read_text(encoding="utf-8") == "{not json"
    compiler.compile_project(str(repo), base)                                         # a broken list does not stop the compile


def test_open_uses_a_key_and_resolves_the_file_on_the_server(session, app, monkeypatch):
    base, repo = app
    touch(repo, "docs/a.md")
    touch(repo, "docs/b/c.md")
    session.docs_save({"entries": [entry("docs/a.md"), entry("docs/b/*.md")], "hash": session.docs_state()["hash"]})
    opened = []
    monkeypatch.setattr("rownotes.open_file", lambda path: opened.append(path) or "file")
    rows = session.docs_state()["rows"]
    session.open_row({"key": rows[0]["key"]})
    session.open_row({"key": rows[1]["key"]})
    assert opened == [repo / "docs" / "a.md", repo / "docs" / "b"]                    # a glob opens its folder
    for key in ("docs:nope", "docs:", "docs"):
        with pytest.raises(configurator.ApiError):
            session.open_row({"key": key})


def test_open_refuses_an_entry_whose_path_became_unsafe(session, app, monkeypatch):
    base, repo = app
    touch(repo, "docs/a.md")
    session.docs_save({"entries": [entry("docs/a.md")], "hash": session.docs_state()["hash"]})
    key = session.docs_state()["rows"][0]["key"]
    (repo / "docs" / "a.md").unlink()
    (repo / "docs").rmdir()
    outside = repo.parent / "outside"
    touch(outside, "a.md")
    os.symlink(outside, repo / "docs")
    monkeypatch.setattr("rownotes.open_file", lambda path: pytest.fail("opened a file outside the repo"))
    with pytest.raises(configurator.ApiError):
        session.open_row({"key": key})


def test_storage_repo_writes_to_the_repo_data_folder(app, session):
    base, repo = app
    meta = base / "local" / "projects" / "app" / "project.json"
    data = json.loads(meta.read_text(encoding="utf-8"))
    data["storage"] = {"mode": "repo"}
    meta.write_text(json.dumps(data), encoding="utf-8")
    touch(repo, "docs/a.md")
    (repo / ".socratex-ai").mkdir(exist_ok=True)
    s = configurator.Session(repo, base)
    s.docs_save({"entries": [entry("docs/a.md")], "hash": s.docs_state()["hash"]})
    assert (s.data_dir / projectdocs.NAME).is_file() and s.data_dir != base / "local" / "projects" / "app"
    assert not docs_file(base).exists()


# ---------- proposal ----------

def proposal(base: Path, *entries: dict) -> None:
    write(base / "local" / "projects" / "app" / projectdocs.PROPOSAL_NAME,
          {"schema": projectdocs.PROPOSAL_SCHEMA, "entries": list(entries)})


def test_proposal_is_pending_and_approving_adds_it_as_ai(session, app):
    base, repo = app
    touch(repo, "docs/a.md")
    touch(repo, "docs/b.md")
    proposal(base, {**entry("docs/a.md", source="ai"), "reason": "ops guide"}, {**entry("docs/b.md", source="ai"), "reason": "api"})
    state = session.docs_state()
    assert [p["path"] for p in state["proposal"]] == ["docs/a.md", "docs/b.md"] and state["rows"] == []
    result = session.docs_proposal({"action": "approve", "paths": ["docs/a.md"], "hash": state["hash"]})
    assert [(r["path"], r["source"]) for r in result["docs"]["rows"]] == [("docs/a.md", "ai")]
    assert [p["path"] for p in result["docs"]["proposal"]] == ["docs/b.md"]


def test_a_stale_proposal_entry_is_skipped_and_named(session, app):
    base, repo = app
    touch(repo, "docs/a.md")
    proposal(base, entry("docs/a.md", source="ai"), entry("docs/gone.md", source="ai"))
    result = session.docs_proposal({"action": "approve", "paths": ["docs/a.md", "docs/gone.md"], "hash": session.docs_state()["hash"]})
    assert result["skipped"] == ["docs/gone.md"] and [r["path"] for r in result["docs"]["rows"]] == ["docs/a.md"]


def test_dismissing_a_proposal_changes_no_list(session, app):
    base, repo = app
    touch(repo, "docs/a.md")
    proposal(base, entry("docs/a.md", source="ai"))
    result = session.docs_proposal({"action": "dismiss", "paths": ["docs/a.md"], "hash": session.docs_state()["hash"]})
    assert result["docs"]["proposal"] == [] and not docs_file(base).exists()


def test_http_routes_exist(session):
    assert set(configurator.DOCS_ROUTES) == {"/api/docs/scan", "/api/docs/save", "/api/docs/proposal"}
    assert "/api/docs/scan" in configurator.READ_ROUTES


# ---------- /sox docs-detect ----------

def test_the_action_is_registered_with_its_skill():
    import actions
    index = actions.build()
    result = actions.resolve("docs-detect", index, list(index["actions"]))
    assert result["status"] == "ok" and result["action"] == "docs-detect"
    assert index["actions"]["docs-detect"]["file"].endswith("skills/docs-detect/SKILL.md")


def run_proposal(base: Path, repo: Path, entries: object, tmp: Path, *extra: str) -> int:
    sys_path = str(Path(__file__).resolve().parents[1] / "modules" / "tools" / "scripts")
    import importlib
    import sys
    sys.path.insert(0, sys_path)
    try:
        script = importlib.import_module("docs_proposal")
    finally:
        sys.path.remove(sys_path)
    file = tmp / "entries.json"
    file.write_text(json.dumps(entries), encoding="utf-8")
    return script.main(["--root", str(base), "--project", str(repo), "--entries", str(file), *extra])


def test_detect_script_writes_only_the_proposal_file(app, tmp_path):
    base, repo = app
    touch(repo, "docs/a.md")
    before = sorted(p for p in (base / "local" / "projects" / "app").rglob("*") if p.is_file())
    assert run_proposal(base, repo, {"entries": [{"path": "docs/a.md", "title": "A", "reason": "ops"}]}, tmp_path) == 0
    after = sorted(p for p in (base / "local" / "projects" / "app").rglob("*") if p.is_file())
    assert [p.name for p in after if p not in before] == [projectdocs.PROPOSAL_NAME] and not docs_file(base).exists()
    data = read(base / "local" / "projects" / "app" / projectdocs.PROPOSAL_NAME)
    assert data["entries"][0]["source"] == "ai" and data["entries"][0]["level"] == "on-demand"


@pytest.mark.parametrize("bad", [{"path": "../x.md", "title": "x"}, {"path": "/etc/passwd", "title": "x"},
                                 {"path": "docs/gone.md", "title": "x"}, {"path": "docs/a.md", "title": "x", "level": "always"}])
def test_detect_script_refuses_bad_entries(app, tmp_path, bad):
    base, repo = app
    touch(repo, "docs/a.md")
    assert run_proposal(base, repo, [bad], tmp_path) == 1
    assert not (base / "local" / "projects" / "app" / projectdocs.PROPOSAL_NAME).exists()


def test_clear_empties_the_list_and_keeps_the_files(session, app):
    base, repo = app
    touch(repo, "docs/a.md")
    session.docs_save({"entries": [entry("docs/a.md")], "hash": session.docs_state()["hash"]})
    result = session.docs_save({"entries": [], "hash": session.docs_state()["hash"]})
    assert result["docs"]["rows"] == [] and (repo / "docs/a.md").is_file()


def test_a_proposal_overwrites_listed_entries_and_keeps_their_level(session, app):
    base, repo = app
    touch(repo, "docs/a.md")
    touch(repo, "docs/b.md")
    listed = [entry("docs/a.md", title="type: doc", source="scan"), entry("docs/b.md", title="My own", source="manual", level="off")]
    session.docs_save({"entries": listed, "hash": session.docs_state()["hash"]})
    proposal = [entry("docs/a.md", title="📄 Short A", description="About A", source="ai"),
                entry("docs/b.md", title="📄 Short B", description="About B", source="ai")]
    (session.data_dir / projectdocs.PROPOSAL_NAME).write_text(projectdocs.dump(proposal, projectdocs.PROPOSAL_SCHEMA), encoding="utf-8")
    state = session.docs_state()
    assert {e["path"]: e["status"] for e in state["proposal"]} == {"docs/a.md": "new", "docs/b.md": "new"}
    session.docs_proposal({"action": "approve", "paths": ["docs/a.md", "docs/b.md"], "hash": state["hash"]})
    rows = {r["path"]: r for r in session.docs_state()["rows"]}
    assert (rows["docs/a.md"]["title"], rows["docs/a.md"]["description"]) == ("📄 Short A", "About A")
    assert rows["docs/b.md"]["title"] == "📄 Short B" and rows["docs/b.md"]["level"] == "off"
    assert len(rows) == 2
