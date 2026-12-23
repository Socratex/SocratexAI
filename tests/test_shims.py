"""Tests for the tools/ redirect shims and `sox shims`: forwarding, usage log, failure silence, template drift."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CORE_DIR = REPO / "core"
sys.path.insert(0, str(CORE_DIR))

import shims  # noqa: E402

_loader = importlib.machinery.SourceFileLoader("sox_cli_shims", str(CORE_DIR / "sox"))
_spec = importlib.util.spec_from_loader("sox_cli_shims", _loader)
sox = importlib.util.module_from_spec(_spec)
_loader.exec_module(sox)

TARGET_BODY = "import sys\nprint('args:' + ','.join(sys.argv[1:]))\nsys.exit(7)\n"


def fake_root(tmp_path: Path, name: str = "risk_score") -> Path:
    """A repo-shaped folder with one shim and a tiny target script that echoes its args and exits 7."""
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / f"{name}.py").write_text(shims.render(name), encoding="utf-8")
    target = tmp_path / "modules" / "tools" / "scripts"
    target.mkdir(parents=True)
    (target / f"{name}.py").write_text(TARGET_BODY, encoding="utf-8")
    return tmp_path


def run_shim(root: Path, name: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(root / "tools" / f"{name}.py"), *args], capture_output=True, text=True)


def test_shims_in_repo_match_the_template():
    assert shims.problems() == []


def test_shim_forwards_argv_and_exit_code(tmp_path):
    root = fake_root(tmp_path)
    result = run_shim(root, "risk_score", "--commit", "HEAD")
    assert result.returncode == 7
    assert "args:--commit,HEAD" in result.stdout


def test_shim_appends_one_usage_line_per_call(tmp_path):
    root = fake_root(tmp_path)
    run_shim(root, "risk_score")
    run_shim(root, "risk_score", "x")
    rows = [json.loads(line) for line in (root / "state" / "shim-usage.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["shim"] for r in rows] == ["risk_score", "risk_score"]
    assert set(rows[0]) == {"ts", "shim", "argv0"}
    assert rows[0]["argv0"].endswith("risk_score.py")


def test_shim_never_fails_when_state_is_unwritable(tmp_path):
    root = fake_root(tmp_path)
    (root / "state").write_text("a file where the folder should be", encoding="utf-8")
    result = run_shim(root, "risk_score", "a")
    assert result.returncode == 7 and "args:a" in result.stdout
    assert result.stderr == ""


def test_usage_counts_per_shim_and_skips_bad_lines(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    lines = [json.dumps({"ts": "2026-01-01 10:00:00", "shim": "backup", "argv0": "tools/backup.py"}),
             "not json", json.dumps({"ts": "2026-01-02 10:00:00", "shim": "backup", "argv0": "/x/tools/backup.py"}),
             json.dumps({"shim": "unknown"}), json.dumps({"ts": "t", "shim": "update", "argv0": "u"})]
    (state / "shim-usage.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    counts = shims.usage(tmp_path)
    assert counts["backup"]["calls"] == 2 and counts["backup"]["last"] == "2026-01-02 10:00:00"
    assert counts["backup"]["callers"] == ["tools/backup.py", "/x/tools/backup.py"]
    assert counts["update"]["calls"] == 1 and counts["risk_score"]["calls"] == 0


def test_problems_reports_missing_edited_and_stray_files(tmp_path):
    root = fake_root(tmp_path)
    (root / "tools" / "risk_score.py").write_text("# edited\n", encoding="utf-8")
    (root / "tools" / "stray.py").write_text("x", encoding="utf-8")
    found = shims.problems(root)
    for name in ("tools/risk_score.py", "stray.py", "tools/backup.py"):
        assert any(name in problem for problem in found), name


def test_regenerate_writes_every_shim_once(tmp_path):
    changed = shims.regenerate(tmp_path)
    assert len(changed) == len(shims.SHIM_NAMES)
    assert shims.regenerate(tmp_path) == []


def test_sox_shims_lists_and_counts(monkeypatch, tmp_path, capsys):
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "shim-usage.jsonl").write_text(
        json.dumps({"ts": "2026-02-03 04:05:06", "shim": "json_read", "argv0": "tools/json_read.py"}) + "\n", encoding="utf-8")
    monkeypatch.setattr(shims, "ROOT", tmp_path)
    assert sox.main(["shims"]) == 0
    both = capsys.readouterr().out
    row = next(line for line in both.splitlines() if "tools/json_read.py" in line)
    assert "modules/tools/scripts/json_read.py" in row and "2026-02-03 04:05:06" in row
    assert sox.main(["shims", "--list"]) == 0
    listing = capsys.readouterr().out
    assert "modules/tools/scripts/json_read.py" in listing and "2026-02-03" not in listing
    assert sox.main(["shims", "--usage"]) == 0
    counts = capsys.readouterr().out
    assert "2026-02-03 04:05:06" in counts and "modules/tools/scripts" not in counts
    assert str(len(shims.SHIM_NAMES) - 1) in counts


def test_sox_shims_regenerate_writes_into_the_root(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(shims, "ROOT", tmp_path)
    assert sox.main(["shims", "--regenerate"]) == 0
    left = shims.problems(tmp_path)
    assert len(left) == len(shims.SHIM_NAMES)
    assert all(f"modules/tools/scripts/{n}.py" in problem for n, problem in zip(shims.SHIM_NAMES, left))


@pytest.mark.parametrize("name", ["json_read", "improvements_check"])
def test_real_shim_runs_the_real_script(name):
    result = subprocess.run([sys.executable, "-B", str(REPO / "tools" / f"{name}.py"), "--help"], capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout.strip()
