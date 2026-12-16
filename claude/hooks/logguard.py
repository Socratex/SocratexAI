#!/usr/bin/env python3
"""Claude Code PreToolUse hook: big logs are read through logdig.py, never dumped into the context.

A cost and quality rule, not a safety rule (the safety rules live in guard.py and core/safety.json). It blocks:
  - Read of a log file over 64 KB without a small `limit`,
  - Bash readers (cat, less, more, bat, tac, nl, strings, zcat, Get-Content, tail -f, head/tail -n over 300) on such a file,
    unless the output is piped into a filter (head, tail, rg, grep, wc, awk, sort, uniq, cut, sed, jq).
Everything else passes: tail -n 100, rg/grep, sed -n 'a,bp', logdig itself. The block message names the right command.
Exit 0 = allow, exit 2 = block (stderr goes to Claude). Any internal error allows the call (a cost guard must never stop work).
Owner-only switch, set outside the agent: SOCRATEX_LOGGUARD=0 turns it off for one session.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

BIG_BYTES = 64 * 1024
MAX_LINES = 300
LOG_NAME = re.compile(r"(?i)\.log(\.\d+)?(\.gz|\.bz2|\.xz)?$|\.log[-_.]\d{4}")
READERS = {"cat", "tac", "nl", "less", "more", "bat", "batcat", "view", "strings", "zcat", "gzcat", "bzcat", "xzcat", "zless", "type", "get-content", "gc"}
FILTERS = {"head", "tail", "rg", "grep", "egrep", "fgrep", "wc", "awk", "sort", "uniq", "cut", "sed", "jq", "tee", "xargs"}
HOME = Path(os.environ.get("SOCRATEX_HOME") or Path(__file__).resolve().parents[2])


def advice(name: str, size: int) -> str:
    tool = f'python3 "{HOME}/modules/tools/scripts/logdig.py"'
    return (
        f"{name} is a big log ({size // 1024} KB); do not dump it into the context. Use {tool} <file> with:\n"
        "  (no option)   digest of errors and warnings with line numbers\n"
        "  --trace TERM  everything about one entry (an id, order, user, session): timeline, kinds, time range\n"
        "  --between 'YYYY-MM-DD HH:MM' 'YYYY-MM-DD HH:MM'   what happened in a time window\n"
        "  --grep REGEX  raw matching records with context;  --line N --ctx K  raw lines around N\n"
        "Bounded reads still work: tail -n 100 FILE, rg PATTERN FILE | head -50, sed -n 'A,Bp' FILE. "
        f"Rules: {HOME}/defaults/rules/WORKFLOW-DETAILS.md (Context economy)."
    )


def big_log(token: str) -> tuple[str, int] | None:
    text = os.path.expanduser(os.path.expandvars(token.strip("\"'")))
    if not LOG_NAME.search(text):
        return None
    path = Path(text) if os.path.isabs(text) else Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()) / text
    try:
        size = path.stat().st_size
    except OSError:
        return None
    return (path.name, size) if path.is_file() and size > BIG_BYTES else None


def number_after(args: list[str], flags: tuple[str, ...]) -> int | None:
    for index, arg in enumerate(args):
        for flag in flags:
            if arg == flag and index + 1 < len(args) and args[index + 1].lstrip("+").isdigit():
                return int(args[index + 1].lstrip("+"))
            if arg.startswith(flag) and arg[len(flag):].lstrip("+").isdigit():
                return int(arg[len(flag):].lstrip("+"))
        if re.fullmatch(r"-\d+", arg):
            return int(arg[1:])
    return None


def reads_unbounded(tokens: list[str]) -> bool:
    """True when this one command would put a whole file (or far too many lines of it) into its output."""
    while tokens and (re.fullmatch(r"\w+=\S*", tokens[0]) or tokens[0] in ("sudo", "command", "env", "time")):
        tokens = tokens[1:]
    if not tokens:
        return False
    command, args = tokens[0].lower().rsplit("/", 1)[-1], tokens[1:]
    if command in READERS:
        if command in ("get-content", "gc"):
            return not any(a.lower() in ("-totalcount", "-tail", "-first", "-last", "-head") for a in args)
        return True
    if command == "gunzip" or command == "gzip":
        return any(a in ("-c", "--stdout", "-dc") for a in args)
    if command == "tail":
        if any(a in ("-f", "-F", "--follow") or a.startswith("--follow") for a in args):
            return True
        count = number_after(args, ("-n", "--lines="))
        return count is not None and count > MAX_LINES
    if command == "head":
        count = number_after(args, ("-n", "--lines="))
        return count is not None and count > MAX_LINES
    return False


def check_bash(command: str) -> int:
    for part in re.split(r"\|\||&&|;|\n", command):
        pipeline = [piece.strip() for piece in part.split("|")]
        later = {piece.split()[0].rsplit("/", 1)[-1].lower() for piece in pipeline[1:] if piece.split()}
        if later & FILTERS:
            continue  # the output is filtered before it reaches the context
        try:
            tokens = shlex.split(pipeline[0])
        except ValueError:
            continue
        if not reads_unbounded(tokens):
            continue
        for token in tokens[1:]:
            if token.startswith("-"):
                continue
            found = big_log(token)
            if found:
                sys.stderr.write("Blocked by logguard: " + advice(*found) + "\n")
                return 2
    return 0


def check_read(tool_input: dict) -> int:
    path = tool_input.get("file_path", "")
    found = big_log(path) if path else None
    if not found:
        return 0
    limit = tool_input.get("limit")
    if isinstance(limit, int) and limit <= MAX_LINES:
        return 0
    sys.stderr.write("Blocked by logguard: " + advice(*found) + "\n")
    return 2


def main() -> int:
    if os.environ.get("SOCRATEX_LOGGUARD") == "0":
        return 0
    try:
        data = json.load(sys.stdin)
        tool, tool_input = data.get("tool_name", ""), data.get("tool_input") or {}
        if tool == "Bash":
            return check_bash(tool_input.get("command", ""))
        if tool == "Read":
            return check_read(tool_input)
    except Exception:  # noqa: BLE001 - a cost guard fails open
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
