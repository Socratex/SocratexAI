"""Tests for modules/tools/scripts/progress.py: per-task progress state files."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import progress  # noqa: E402

SCRIPT = Path(progress.__file__)


@pytest.fixture(autouse=True)
def progress_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("SOCRATEX_PROGRESS_DIR", str(tmp_path))
    monkeypatch.delenv("SOCRATEX_PROGRESS_TTL_S", raising=False)
    return tmp_path


def age(task_id: str, seconds: float) -> None:
    path = progress.state_dir() / f"{task_id}.json"
    task = json.loads(path.read_text(encoding="utf-8"))
    task["updated"] -= seconds
    path.write_text(json.dumps(task), encoding="utf-8")


def test_start_creates_file_with_defaults():
    task_id = progress.start_task("T", ["a", "b"])
    assert len(task_id) == 6
    task = json.loads((progress.state_dir() / f"{task_id}.json").read_text(encoding="utf-8"))
    assert (task["done"], task["current"], task["status"]) == (0, "a", "running")
    assert task["project"] == os.path.basename(os.getcwd())


def test_step_advances_to_end_and_caps():
    task_id = progress.start_task("T", ["a", "b"], task_id="x1")
    assert progress.step_task(task_id)["current"] == "b"
    last = progress.step_task(task_id)
    assert (last["done"], last["current"]) == (2, "")
    assert progress.step_task(task_id)["done"] == 2


def test_no_advance_only_changes_label():
    task_id = progress.start_task("T", ["a", "b"])
    task = progress.step_task(task_id, current="adding masks", advance=False)
    assert (task["done"], task["current"]) == (0, "adding masks")


def test_set_done_is_explicit():
    task_id = progress.start_task("T", ["a", "b", "c"])
    task = progress.step_task(task_id, set_done=2)
    assert (task["done"], task["current"]) == (2, "c")


def test_fail_keeps_row():
    task_id = progress.start_task("T", ["a"])
    progress.fail_task(task_id, "boom")
    (row,) = progress.list_tasks()
    assert (row["status"], row["current"]) == ("failed", "boom")


def test_finish_removes_row_and_missing_id_is_ok():
    task_id = progress.start_task("T", ["a"])
    progress.finish_task(task_id)
    progress.finish_task("nope")
    assert progress.list_tasks() == []


def test_gc_removes_stale_only():
    old = progress.start_task("old", ["a"])
    fresh = progress.start_task("fresh", ["a"])
    age(old, progress.DEFAULT_TTL_S + 60)
    assert progress.gc() == 1
    assert [t["id"] for t in progress.list_tasks()] == [fresh]


def test_ttl_env_override(monkeypatch):
    task_id = progress.start_task("T", ["a"])
    age(task_id, 10)
    monkeypatch.setenv("SOCRATEX_PROGRESS_TTL_S", "5")
    assert progress.list_tasks() == []


def test_corrupt_file_ignored_by_list_and_removed_by_gc():
    progress.start_task("ok", ["a"])
    bad = progress.state_dir() / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert len(progress.list_tasks()) == 1
    assert not bad.exists()  # list runs gc first


def test_list_sorted_and_filtered_by_project():
    first = progress.start_task("one", ["a"], project="p1")
    second = progress.start_task("two", ["a"], project="p2")
    age(second, 100)
    assert [t["id"] for t in progress.list_tasks()] == [second, first]
    assert [t["id"] for t in progress.list_tasks("p1")] == [first]


def test_unknown_id_exit_code_2():
    assert progress.main(["step", "--id", "missing"]) == 2
    assert progress.main(["fail", "--id", "missing"]) == 2


def test_plain_row_format():
    task = {"title": "Build", "steps": list("abcdefghij"), "done": 3, "current": "d"}
    assert progress.format_row(task) == "Build [##------] 3/10 d"


def test_cli_smoke_start_list_finish(progress_dir):
    env = {**os.environ, "SOCRATEX_PROGRESS_DIR": str(progress_dir)}

    def run(*args: str) -> str:
        done = subprocess.run([sys.executable, str(SCRIPT), *args], env=env, capture_output=True, text=True, check=True)
        return done.stdout.strip()

    task_id = run("start", "--title", "T", "--steps", "a,b")
    rows = json.loads(run("list", "--json"))
    assert [r["id"] for r in rows] == [task_id]
    run("finish", "--id", task_id)
    assert json.loads(run("list", "--json")) == []
    assert time.time() - rows[0]["updated"] < 60
