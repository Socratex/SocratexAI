"""Tests for the CLAUDE.local.md delivery of compiled project instructions (core/delivery.py, `sox compile --project/--clean`, hook).

Everything runs on temp folders; no real project repo is touched."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_compiler import REPO, Done, hook, make_project, root, workspace  # noqa: E402,F401

SOX = [sys.executable, str(REPO / "core" / "sox")]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def git_repo(repo: Path) -> Path:
    git(repo, "init", "-q")
    (repo / "README.md").write_text("x\n", encoding="utf-8")
    git(repo, "add", "README.md")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
    return repo


def sox(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([*SOX, "compile", "--root", str(root), *args], capture_output=True, text=True)


def exclude_lines(repo: Path) -> list[str]:
    return (repo / ".git" / "info" / "exclude").read_text(encoding="utf-8").splitlines()


@pytest.mark.usefixtures("symlinks")
def test_compile_links_and_hides_and_git_stays_clean(root):
    repo = git_repo(make_project(root))
    done = sox(root, "--project", str(repo))
    assert done.returncode == 0, done.stderr
    link = repo / "CLAUDE.local.md"
    assert link.is_symlink() and link.resolve() == (root / "compiled" / "app" / "CLAUDE.md").resolve()   # D2
    assert "PROJECT-FACT" in link.read_text(encoding="utf-8")
    assert exclude_lines(repo).count("CLAUDE.local.md") == 1
    assert git(repo, "status", "--porcelain") == ""                                                       # D7


@pytest.mark.usefixtures("symlinks")
def test_second_compile_changes_nothing(root):
    repo = git_repo(make_project(root))
    sox(root, "--project", str(repo))
    before = ((repo / ".git" / "info" / "exclude").read_text(encoding="utf-8"), (repo / "CLAUDE.local.md").readlink())
    again = sox(root, "--project", str(repo))
    assert again.returncode == 0
    assert ((repo / ".git" / "info" / "exclude").read_text(encoding="utf-8"), (repo / "CLAUDE.local.md").readlink()) == before


def test_foreign_claude_local_md_is_never_overwritten(root):
    repo = git_repo(make_project(root))
    (repo / "CLAUDE.local.md").write_text("my own notes\n", encoding="utf-8")
    done = sox(root, "--project", str(repo))
    assert done.returncode == 0 and "CLAUDE.local.md" in done.stderr                                              # D3
    assert (repo / "CLAUDE.local.md").read_text(encoding="utf-8") == "my own notes\n"
    assert not (repo / "CLAUDE.local.md").is_symlink()
    assert "CLAUDE.local.md" not in "\n".join(exclude_lines(repo))
    clean = sox(root, "--clean", "--project", str(repo))
    assert clean.returncode == 0 and (repo / "CLAUDE.local.md").read_text(encoding="utf-8") == "my own notes\n"


@pytest.mark.usefixtures("symlinks")
def test_foreign_symlink_is_not_overwritten(root, tmp_path):
    repo = git_repo(make_project(root))
    other = tmp_path / "other.md"
    other.write_text("other\n", encoding="utf-8")
    (repo / "CLAUDE.local.md").symlink_to(other)
    sox(root, "--project", str(repo))
    assert (repo / "CLAUDE.local.md").resolve() == other.resolve()


@pytest.mark.usefixtures("symlinks")
def test_folder_without_git_names_the_git_setting_and_hides_nothing(root, tmp_path):
    repo = make_project(root, "plain")
    done = sox(root, "--project", str(repo))
    assert done.returncode == 0
    assert (repo / "CLAUDE.local.md").is_symlink()
    assert "core.excludesFile" in done.stderr                                                               # D4
    assert not (repo / ".git").exists()


def test_project_key_instead_of_folder_makes_no_link(root):
    make_project(root)
    done = sox(root, "--project", "app", "--json")
    assert done.returncode == 0
    assert json.loads(done.stdout)["link"]["status"] == "skipped"


def test_no_link_flag_and_dry_run_create_nothing(root):
    repo = git_repo(make_project(root))
    sox(root, "--project", str(repo), "--no-link")
    sox(root, "--project", str(repo), "--dry-run")
    assert not (repo / "CLAUDE.local.md").exists() and "CLAUDE.local.md" not in "\n".join(exclude_lines(repo))


def test_clean_removes_only_what_the_compiler_created(root):
    repo = git_repo(make_project(root))
    exclude = repo / ".git" / "info" / "exclude"
    exclude.write_text(exclude.read_text(encoding="utf-8") + "my-own-ignore\n", encoding="utf-8")
    sox(root, "--project", str(repo))
    done = sox(root, "--clean", "--project", str(repo))
    assert done.returncode == 0
    assert not (repo / "CLAUDE.local.md").exists() and not (repo / "CLAUDE.local.md").is_symlink()          # D6
    assert "CLAUDE.local.md" not in "\n".join(exclude_lines(repo)) and "my-own-ignore" in exclude_lines(repo)
    assert (root / "compiled" / "app" / "CLAUDE.md").is_file() and (repo / "README.md").is_file()
    after = exclude_lines(repo)
    assert sox(root, "--clean", "--project", str(repo)).returncode == 0 and exclude_lines(repo) == after      # second clean is a no-op


def test_clean_keeps_a_hand_written_exclude_entry(root):
    repo = git_repo(make_project(root))
    exclude = repo / ".git" / "info" / "exclude"
    exclude.write_text(exclude.read_text(encoding="utf-8") + "CLAUDE.local.md\n", encoding="utf-8")
    sox(root, "--project", str(repo))
    sox(root, "--clean", "--project", str(repo))
    assert "CLAUDE.local.md" in exclude_lines(repo)                                                         # not ours, stays


def test_clean_needs_a_repo_folder(root):
    assert sox(root, "--clean", "--project", "app").returncode == 2


# ---------- hook ----------

def hook_info(tmp_path: Path, changed: bool = False) -> dict:
    full = tmp_path / "compiled" / "CLAUDE.md"
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text("F" * 50, encoding="utf-8")
    digest = full.parent / "DIGEST.md"
    digest.write_text("short digest", encoding="utf-8")
    return {"key": "app", "file": str(full), "digest": str(digest), "changed": changed}


@pytest.mark.usefixtures("symlinks")
def test_hook_does_not_duplicate_content_when_the_link_is_current(tmp_path, monkeypatch):
    ws, sox_home = workspace(tmp_path)
    info = hook_info(tmp_path)
    (ws / "app" / "CLAUDE.local.md").symlink_to(info["file"])
    monkeypatch.setattr(hook, "_run", lambda s, *a: Done(0, json.dumps(info)))
    text = hook.build_context(str(ws / "app"), sox_home, ws)
    assert "F" * 50 not in text and "short digest" not in text and "CLAUDE.local.md" in text                        # D5


@pytest.mark.usefixtures("symlinks")
def test_hook_tells_that_a_recompile_applies_from_the_next_session(tmp_path, monkeypatch):
    ws, sox_home = workspace(tmp_path)
    info = hook_info(tmp_path)
    (ws / "app" / "CLAUDE.local.md").symlink_to(info["file"])
    texts = []
    for changed in (False, True):
        monkeypatch.setattr(hook, "_run", lambda s, *a: Done(0, json.dumps({**info, "changed": changed})))
        texts.append(hook.build_context(str(ws / "app"), sox_home, ws))
    assert texts[0] != texts[1]


@pytest.mark.usefixtures("symlinks")
def test_hook_behaves_as_before_without_a_link_or_with_a_stale_one(tmp_path, monkeypatch):
    ws, sox_home = workspace(tmp_path)
    info = hook_info(tmp_path)
    monkeypatch.setattr(hook, "_run", lambda s, *a: Done(0, json.dumps(info)))
    assert "F" * 50 in hook.build_context(str(ws / "app"), sox_home, ws)
    other = tmp_path / "other.md"
    other.write_text("o", encoding="utf-8")
    (ws / "app" / "CLAUDE.local.md").symlink_to(other)
    assert "F" * 50 in hook.build_context(str(ws / "app"), sox_home, ws)


def test_hook_compiles_without_creating_the_link(tmp_path, monkeypatch):
    ws, sox_home = workspace(tmp_path)
    seen = []
    monkeypatch.setattr(hook, "_run", lambda s, *a: (seen.append(a), Done(0, json.dumps(hook_info(tmp_path))))[1])
    hook.build_context(str(ws / "app"), sox_home, ws)
    assert "--no-link" in seen[0]
