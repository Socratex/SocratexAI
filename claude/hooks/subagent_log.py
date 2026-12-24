#!/usr/bin/env python3
"""Claude Code SubagentStop hook: append one finished subagent run to logs/routing_log.jsonl.

Records only what the hook input states (date, agent type and id, model, effort). The outcome of the run is not known here,
so type, tier, risk, first_pass, fixes and escalated stay null; routing_stats.py never counts such a line as a success or
a failure. No prompt, reply, path or project name is stored. The hook prints nothing on stdout and always exits 0.
Switch off with `hooks.subagent_log: false`.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "modules" / "tools" / "scripts"))

import hookswitch  # noqa: E402
import routing_log  # noqa: E402


def run_entry(data: dict) -> dict | None:
    """The log line for one SubagentStop input, or None when there is no new finished subagent to record."""
    agent = data.get("agent_type")
    # an empty agent_type is an internal Claude Code agent; stop_hook_active is a continuation of a run already recorded
    if not isinstance(agent, str) or not agent or data.get("stop_hook_active"):
        return None
    effort = data.get("effort")
    return {
        "date": dt.date.today().isoformat(),
        "source": routing_log.RUN_SOURCE,
        "agent": agent,
        "agent_id": data.get("agent_id"),
        "model": data.get("model"),                         # sent by Claude Code 2.1.345 and later
        "effort": effort.get("level") if isinstance(effort, dict) else None,
        "task": None,
        "type": None,
        "tier": None,
        "risk": None,
        "level": None,
        "first_pass": None,
        "fixes": None,
        "escalated": None,
        "regression_of": None,
        "areas": [],
    }


def main() -> int:
    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        data = json.loads(sys.stdin.read() or "{}")
        entry = run_entry(data)
        if entry and hookswitch.enabled("subagent_log", hookswitch.project_of(data.get("cwd") or os.getcwd()), ROOT):
            routing_log.append(entry, routing_log.LOG_PATH)
    except Exception as exc:                                # a log line is never worth failing a session
        print(f"subagent_log: run not recorded ({type(exc).__name__}: {exc})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
