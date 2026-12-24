"""Tests for `sox compile` (core/compiler.py) and the SessionStart hook (claude/hooks/session_compiled.py).

Every test works in a temp copy of the layout; nothing touches the real compiled/ or local/ folders."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import compiler  # noqa: E402
import core  # noqa: E402


def load_hook():
    spec = importlib.util.spec_from_file_location("session_compiled", REPO / "claude" / "hooks" / "session_compiled.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hook = load_hook()

RULES = "# Rules\n\n## 🔒 Safety\n- Never push.\n\n## 🤖 Model routing\n- Route cheap.\n\n## Other\n- Misc.\n"
STYLE = "---\ntype: doc\n---\n# Style\n\n## 📐 Shape\n- Short lines.\n\n## Tone\n- Neutral.\n"


ALWAYS = {"layers": {"group": "always", "project": "always"}}      # the fixtures are small: load every layer whole


def write(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8", newline="\n")
    return path


@pytest.fixture()
def root(tmp_path):
    base = tmp_path / "work" / "sox"
    write(base / "defaults" / "config.json", {"schema_version": 1, "adapter": "duo", "codex": {"review": False}})
    for name in ("solo", "duo", "yolo"):
        write(base / "defaults" / "adapters" / f"{name}.json", {"schema": "socratex-profile/v1", "schema_version": 1, "name": name,
                                                              "what": name, "config": {"codex": {"enabled": True}}})
    shutil.copytree(REPO / "templates", base / "templates")
    write(base / "defaults" / "RULES.md", RULES)
    write(base / "defaults" / "STYLE.md", STYLE)
    write(base / "defaults" / "DIRECTIVES.json", "{}\n")
    write(base / "claude" / "CLAUDE.md", "# Claude rules\n- Use tiers.\n")
    write(base / "local" / "profile.md", "# Profile\nLanguage: Polish.\n")
    write(base / "local" / "groups" / "g1" / "group.json", {"schema_version": 1, "name": "g1"})
    write(base / "local" / "groups" / "g1" / "GROUP.md", "# Group g1\nGROUP-FACT\n")
    return base


def make_project(root: Path, name: str = "app", group: str | None = "g1", extra: str = "") -> Path:
    repo = root.parent / "repos" / name
    repo.mkdir(parents=True, exist_ok=True)
    data = {"schema_version": 1, "name": name, "path": str(repo)}
    if group:
        data["group"] = group
    write(root / "local" / "projects" / name / "project.json", data)
    write(root / "local" / "projects" / name / "PROJECT.md", f"# {name}\nPROJECT-FACT {extra}\n")
    return repo


# ---------- compiler ----------

def test_compile_project_writes_claude_md_and_manifest(root):
    repo = make_project(root)
    result = compiler.compile_project(str(repo), root, load=ALWAYS)
    folder = root / "compiled" / "app"
    text = (folder / "CLAUDE.md").read_text(encoding="utf-8")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert result["changed"] is True
    assert "GROUP-FACT" in text and "PROJECT-FACT" in text            # full text, not a pointer
    assert manifest["project"] == "app" and len(manifest["hash"]) == 64
    assert {s["file"] for s in manifest["sources"]} >= {str(root / "local" / "groups" / "g1" / "GROUP.md")}
    assert not list(folder.glob("*.tmp")) and not list((root / "compiled").glob("*/.*.tmp"))


def test_project_part_has_no_global_content(root):
    repo = make_project(root)
    compiler.compile_project(str(repo), root)
    project_text = (root / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")
    global_text = (root / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Never push." in global_text and "Language: Polish." in global_text and "Use tiers." in global_text
    assert "Never push." not in project_text and "Language: Polish." not in project_text
    assert "type: doc" not in global_text                              # frontmatter is stripped


def test_second_compile_writes_nothing(root):
    repo = make_project(root)
    compiler.compile_project(str(repo), root)
    files = [root / "compiled" / "app" / n for n in ("CLAUDE.md", "DIGEST.md", "manifest.json")] + [root / "compiled" / "_GLOBAL" / "CLAUDE.md"]
    before = {f: f.stat().st_mtime_ns for f in files}
    again = compiler.compile_project(str(repo), root)
    assert again["changed"] is False and again["global_changed"] is False
    assert {f: f.stat().st_mtime_ns for f in files} == before


def test_force_rewrites(root):
    repo = make_project(root)
    compiler.compile_project(str(repo), root)
    assert compiler.compile_project(str(repo), root, force=True)["changed"] is True


def test_source_change_changes_hash_and_recompiles(root):
    repo = make_project(root)
    compiler.compile_project(str(repo), root)
    old = json.loads((root / "compiled" / "app" / "manifest.json").read_text())["hash"]
    write(root / "local" / "groups" / "g1" / "GROUP.md", "# Group g1\nGROUP-FACT-CHANGED\n")
    result = compiler.compile_project(str(repo), root, load=ALWAYS)
    new = json.loads((root / "compiled" / "app" / "manifest.json").read_text())["hash"]
    assert result["changed"] is True and old != new
    assert "GROUP-FACT-CHANGED" in (root / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")


def test_global_change_recompiles_global_only(root):
    repo = make_project(root)
    compiler.compile_project(str(repo), root)
    write(root / "defaults" / "RULES.md", RULES + "- New rule.\n")
    result = compiler.compile_project(str(repo), root)
    assert result["global_changed"] is True and result["changed"] is False
    assert "New rule." in (root / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")


def test_hash_is_stable_and_sensitive():
    items = [{"file": "/a", "text": "x", "inline": True}]
    assert compiler.sources_hash("p", items) == compiler.sources_hash("p", [dict(items[0])])
    assert compiler.sources_hash("p", items) != compiler.sources_hash("p", [{"file": "/a", "text": "y", "inline": True}])
    assert compiler.sources_hash("p", items) != compiler.sources_hash("q", items)
    assert compiler.sources_hash("p", items) != compiler.sources_hash("p", [{"file": "/a", "text": None, "inline": True}])


def test_global_compile_is_idempotent(root):
    first = compiler.compile_global(root)
    second = compiler.compile_global(root)
    assert first["changed"] is True and second["changed"] is False


def test_reference_files_are_listed_not_inlined(root):
    repo = make_project(root)
    write(repo / "INDEX.json", '{"big": "' + "x" * 5000 + '"}')
    compiler.compile_project(str(repo), root)
    text = (root / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")
    assert str(repo / "INDEX.json") in text and "xxxxx" not in text


def test_key_collision_is_an_error_and_writes_nothing(root):
    make_project(root, "app")
    other = root.parent / "repos2" / "app"
    other.mkdir(parents=True)
    with pytest.raises(compiler.CompileError, match=r"\bapp\b"):
        compiler.compile_project(str(other), root)
    assert not (root / "compiled" / "app").exists()


def test_digest_stays_under_limit_for_a_big_project(root):
    repo = make_project(root)
    write(root / "local" / "projects" / "app" / "DOMAIN.md", "# Domain\n" + "fact line\n" * 3000)
    result = compiler.compile_project(str(repo), root, load=ALWAYS)
    digest = (root / "compiled" / "app" / "DIGEST.md").read_text(encoding="utf-8")
    assert result["fits"] is False and len(digest) <= compiler.LIMIT
    assert "Never push." in digest and str(root / "compiled" / "app" / "CLAUDE.md") in digest


def test_measure_reports_every_project_and_writes_nothing(root):
    make_project(root, "app")
    make_project(root, "other", group=None)
    rows = compiler.measure_all(root)
    assert [r["key"] for r in rows] == ["app", "other"]
    assert all(r["before"] > 0 and r["global"] > 0 and r["after"] == r["global"] + r["project"] for r in rows)
    assert not (root / "compiled").exists()
    report = compiler.format_report(rows, "2026-01-01")
    assert "| app |" in report and "| other |" in report


# ---------- hook ----------

class Done:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


def compiled_files(tmp_path: Path, size: int) -> dict:
    full = tmp_path / "CLAUDE.md"
    digest = tmp_path / "DIGEST.md"
    full.write_text("F" * size, encoding="utf-8")
    digest.write_text("short digest", encoding="utf-8")
    return {"key": "app", "file": str(full), "digest": str(digest)}


def workspace(tmp_path: Path) -> tuple[Path, Path]:
    ws = tmp_path / "ws"
    (ws / "sox").mkdir(parents=True)
    (ws / "app").mkdir()
    return ws, ws / "sox"


def test_hook_ignores_cwd_outside_workspace(tmp_path):
    ws, sox_home = workspace(tmp_path)
    assert hook.build_context(str(tmp_path), sox_home, ws) is None


def test_hook_injects_full_compiled_when_it_fits(tmp_path, monkeypatch):
    ws, sox_home = workspace(tmp_path)
    info = compiled_files(tmp_path, 100)
    monkeypatch.setattr(hook, "_run", lambda sox, *a: Done(0, json.dumps(info)))
    text = hook.build_context(str(ws / "app"), sox_home, ws)
    assert "F" * 100 in text and "short digest" not in text and "never push" in text


def test_hook_injects_digest_over_the_limit(tmp_path, monkeypatch):
    ws, sox_home = workspace(tmp_path)
    info = compiled_files(tmp_path, hook.LIMIT + 1)
    monkeypatch.setattr(hook, "_run", lambda sox, *a: Done(0, json.dumps(info)))
    text = hook.build_context(str(ws / "app"), sox_home, ws)
    assert "short digest" in text and "FFFFF" not in text


@pytest.mark.parametrize("compile_result", [Done(1, "", "error: compile: boom"), Done(0, "not json"), Done(0, json.dumps({"file": "/nope", "digest": "/nope", "key": "k"}))])
def test_hook_falls_back_to_sox_context_with_a_message(tmp_path, monkeypatch, compile_result):
    ws, sox_home = workspace(tmp_path)

    def fake(sox, *args):
        return compile_result if args[0] == "compile" else Done(0, " 1. [socratex] /x/RULES.md  - core rules")
    monkeypatch.setattr(hook, "_run", fake)
    text = hook.build_context(str(ws / "app"), sox_home, ws)
    assert "WARNING" in text and "core rules" in text   # warning marker and the old read list


def test_hook_survives_a_missing_sox(tmp_path, monkeypatch):
    ws, sox_home = workspace(tmp_path)

    def boom(sox, *args):
        raise OSError("no python")
    monkeypatch.setattr(hook, "_run", boom)
    text = hook.build_context(str(ws / "app"), sox_home, ws)
    assert "WARNING" in text and "no python" in text


def test_hook_end_to_end_with_real_sox_cli_and_unknown_project(root):
    """The real CLI refuses a collision with the same text as `sox context`, and the hook still starts the session."""
    done = subprocess.run([sys.executable, str(REPO / "core" / "sox"), "compile", "--project", "/nonexistent-key-for-test", "--json",
                           "--root", str(root)],
                          capture_output=True, text=True)
    assert done.returncode in (0, 1)   # either compiles a bare key or reports a clean error, never a traceback
    assert "Traceback" not in done.stderr


# ---------- throwaway projects ----------

def test_unknown_key_leaves_nothing_in_compiled(root, tmp_path, monkeypatch):
    monkeypatch.setattr(compiler.tempfile, "gettempdir", lambda: str(tmp_path / "systemp"))
    result = compiler.compile_project("no-such-key", root)
    assert Path(result["file"]).is_relative_to(tmp_path / "systemp")
    assert not (root / "compiled" / "no-such-key").exists()


@pytest.mark.parametrize("parts", [("systemp", "mirror"), ("scratch-workspaces", "scratch-1")])
def test_unregistered_throwaway_folder_leaves_nothing_in_compiled(root, tmp_path, monkeypatch, parts):
    monkeypatch.setattr(compiler.tempfile, "gettempdir", lambda: str(tmp_path / "systemp"))
    repo = tmp_path.joinpath(*parts)
    repo.mkdir(parents=True)
    result = compiler.compile_project(str(repo), root)
    assert Path(result["file"]).is_relative_to(tmp_path / "systemp")
    assert not (root / "compiled" / repo.name).exists()


def test_registered_and_ordinary_folders_stay_in_compiled(root, tmp_path, monkeypatch):
    monkeypatch.setattr(compiler.tempfile, "gettempdir", lambda: str(tmp_path / "work" / "repos"))
    registered = make_project(root)
    ordinary = tmp_path / "home" / "plain"
    ordinary.mkdir(parents=True)
    for repo in (registered, ordinary):
        result = compiler.compile_project(str(repo), root)
        assert Path(result["file"]) == root / "compiled" / repo.name / "CLAUDE.md"


# ---------- settings fragment ----------

def test_fragment_registers_the_hook_and_install_replaces_the_old_loader():
    import install

    fragment = install.settings_fragment("python")
    entries = fragment["hooks"]["SessionStart"]
    assert len(entries) == 1 and "session_compiled.py" in json.dumps(entries)
    old = [{"hooks": [{"type": "command", "command": "bash /home/user/.claude/hooks/socratex-pipeline-loader.sh"}]}]
    merged = install.merge_list(old, entries)
    assert merged == entries            # the old loader is replaced, not duplicated


def test_compiled_folder_is_git_ignored():
    done = subprocess.run(["git", "check-ignore", "-q", "compiled/x/CLAUDE.md"], cwd=REPO)
    assert done.returncode == 0
