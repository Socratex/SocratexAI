"""The pre-push guard blocks new commits that carry names from a private pattern file."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parents[1] / "modules" / "tools" / "scripts" / "prepush_guard.py"


def run(cwd: Path, *args: str, stdin: str = "", env: dict | None = None):
    return subprocess.run(["git", *args], cwd=cwd, input=stdin, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                               "GIT_COMMITTER_EMAIL": "t@t", **(env or {})})


@pytest.fixture()
def repo(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    run(work, "init", "-q", "-b", "main")
    (work / "a.txt").write_text("hello\n")
    run(work, "add", "a.txt")
    run(work, "commit", "-qm", "first")
    patterns = tmp_path / "patterns.txt"
    patterns.write_text("# private\nacme-corp\n\\bPRJ-\\d+\n")
    return work, {"SOCRATEX_LEAK_PATTERNS": str(patterns)}


def guard(work: Path, env: dict, *args: str, stdin: str = ""):
    return subprocess.run([sys.executable, str(GUARD), *args], cwd=work, input=stdin, capture_output=True, text=True,
                          env={**os.environ, **env})


def commit(work: Path, name: str, text: str, message: str = "change") -> str:
    (work / name).write_text(text)
    run(work, "add", name)
    run(work, "commit", "-qm", message)
    return run(work, "rev-parse", "HEAD").stdout.strip()


def test_clean_commits_pass(repo):
    work, env = repo
    base = run(work, "rev-parse", "HEAD").stdout.strip()
    tip = commit(work, "b.txt", "nothing special\n")
    done = guard(work, env, "--hook", "origin", stdin=f"refs/heads/main {tip} refs/heads/main {base}\n")
    assert done.returncode == 0, done.stderr


def test_a_name_in_an_added_line_blocks_without_printing_it(repo):
    work, env = repo
    base = run(work, "rev-parse", "HEAD").stdout.strip()
    tip = commit(work, "b.txt", "see ACME-Corp ticket\n")
    done = guard(work, env, "--hook", "origin", stdin=f"refs/heads/main {tip} refs/heads/main {base}\n")
    assert done.returncode == 1 and re.search(r"b\.txt\D*\b1\b", done.stderr)
    assert "acme" not in done.stderr.lower().replace("acme-corp", "") and "ACME-Corp" not in done.stderr


def test_a_name_in_a_commit_message_blocks(repo):
    work, env = repo
    base = run(work, "rev-parse", "HEAD").stdout.strip()
    tip = commit(work, "b.txt", "fine\n", message="fix PRJ-12 thing")
    done = guard(work, env, "--hook", "origin", stdin=f"refs/heads/main {tip} refs/heads/main {base}\n")
    assert done.returncode == 1 and re.search(r"\b2\b", done.stderr) and "PRJ-12" not in done.stderr


def test_a_new_branch_scans_what_the_remote_lacks(repo):
    work, env = repo
    tip = commit(work, "b.txt", "acme-corp\n")
    done = guard(work, env, "--hook", "origin", stdin=f"refs/heads/x {tip} refs/heads/x {'0' * 40}\n")
    assert done.returncode == 1


def test_deleting_a_ref_is_not_scanned(repo):
    work, env = repo
    done = guard(work, env, "--hook", "origin", stdin=f"(delete) {'0' * 40} refs/heads/x {'1' * 40}\n")
    assert done.returncode == 0


def test_owner_bypass_and_missing_pattern_file(repo):
    work, env = repo
    base = run(work, "rev-parse", "HEAD").stdout.strip()
    tip = commit(work, "b.txt", "acme-corp\n")
    line = f"refs/heads/main {tip} refs/heads/main {base}\n"
    assert guard(work, {**env, "SOCRATEX_PREPUSH_ALLOW": "1"}, "--hook", "origin", stdin=line).returncode == 0
    assert guard(work, {"SOCRATEX_LEAK_PATTERNS": str(work / "missing.txt")}, "--hook", "origin", stdin=line).returncode == 0


def test_install_writes_the_shim_and_refuses_a_foreign_hook(repo):
    work, env = repo
    assert guard(work, env, "--install").returncode == 0
    shim = work / ".git" / "hooks" / "pre-push"
    assert shim.is_file() and os.access(shim, os.X_OK) and "prepush_guard.py" in shim.read_text()
    shim.write_text("#!/bin/sh\necho mine\n")
    assert guard(work, env, "--install").returncode == 1 and "mine" in shim.read_text()
