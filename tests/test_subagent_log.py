"""The SubagentStop hook (claude/hooks/subagent_log.py) and how routing_stats.py treats its lines."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "claude" / "hooks"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import subagent_log  # noqa: E402
import routing_log  # noqa: E402
import routing_stats  # noqa: E402

PAYLOAD = {"hook_event_name": "SubagentStop", "stop_hook_active": False, "agent_id": "a1", "agent_type": "implementer",
           "model": "claude-sonnet-5-6", "effort": {"level": "medium"}, "cwd": str(REPO),
           "agent_transcript_path": "/home/user/agent-a1.jsonl", "last_assistant_message": "private reply text"}


@pytest.fixture
def log(tmp_path, monkeypatch):
    path = tmp_path / "logs" / "routing_log.jsonl"
    monkeypatch.setattr(routing_log, "LOG_PATH", path)
    monkeypatch.setattr(subagent_log.hookswitch, "enabled", lambda *a: True)
    return path


def run(monkeypatch, raw: str) -> int:
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw.encode("utf-8")), encoding="utf-8"))
    return subagent_log.main()


def test_finished_subagent_appends_one_line_without_text_or_outcome(log, monkeypatch, capsys):
    assert run(monkeypatch, json.dumps(PAYLOAD)) == 0
    (line,) = log.read_text(encoding="utf-8").splitlines()
    entry = json.loads(line)
    assert (entry["agent"], entry["model"], entry["effort"]) == ("implementer", "claude-sonnet-5-6", "medium")
    assert entry["first_pass"] is None and entry["fixes"] is None and entry["escalated"] is None
    assert "private reply text" not in line and "someone" not in line
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("raw", ["not json", "[1]", "",
                                 json.dumps({**PAYLOAD, "agent_type": ""}),
                                 json.dumps({**PAYLOAD, "stop_hook_active": True})])
def test_nothing_to_record_never_fails(log, monkeypatch, raw):
    assert run(monkeypatch, raw) == 0
    assert not log.exists()


def test_switched_off_writes_nothing(log, monkeypatch):
    monkeypatch.setattr(subagent_log.hookswitch, "enabled", lambda *a: False)
    assert run(monkeypatch, json.dumps(PAYLOAD)) == 0
    assert not log.exists()


def test_install_registers_it_in_the_background():
    import install

    (group,) = install.settings_fragment("python")["hooks"]["SubagentStop"]
    (hook,) = group["hooks"]
    assert "claude/hooks/subagent_log.py" in hook["command"] and hook["async"] is True


def test_unknown_outcomes_are_neither_successes_nor_failures():
    known = [{"type": "docs", "tier": "standard", "effort": "medium", "level": "LIGHT", "first_pass": True, "fixes": 0,
              "escalated": False, "task": None, "regression_of": None, "areas": []}] * routing_stats.MIN_SAMPLE
    runs = [subagent_log.run_entry(PAYLOAD)] * routing_stats.MIN_SAMPLE
    mixed, plain = routing_stats.summarize(known + runs), routing_stats.summarize(known)
    assert mixed.pop("subagent_runs") == {"implementer": routing_stats.MIN_SAMPLE} and plain.pop("subagent_runs") == {}
    assert mixed == plain
    assert routing_stats.summarize(runs)["first_pass_rate"] is None
