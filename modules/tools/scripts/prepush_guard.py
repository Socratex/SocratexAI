#!/usr/bin/env python3
"""Pre-push guard: block a push whose new commits carry employer or client names.

The names are NOT in this repository (it is public). They live in a private pattern file, one regex per line,
`#` starts a comment: default `$SOCRATEX_HOME/local/notes/leak-patterns.txt`, or the file named by
SOCRATEX_LEAK_PATTERNS. Without that file the guard only warns (it cannot know the names).

Used as the git `pre-push` hook (`python3 prepush_guard.py --install` writes the shim) or by hand:
`prepush_guard.py --check <rev-range>`. Reports commit, path and pattern number, never the matched text.
Only the owner bypasses it: SOCRATEX_PREPUSH_ALLOW=1 git push (the agent never sets it).
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

HOME = Path(os.environ.get("SOCRATEX_HOME") or Path(__file__).resolve().parents[3])
ZERO = "0" * 40
SHIM = '#!/bin/sh\nexec python3 "{script}" --hook "$@"\n'


def load_patterns() -> list[re.Pattern[str]]:
    path = Path(os.environ.get("SOCRATEX_LEAK_PATTERNS") or HOME / "local" / "notes" / "leak-patterns.txt")
    if not path.is_file():
        print(f"prepush guard: no pattern file ({path}); nothing checked", file=sys.stderr)
        return []
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    return [re.compile(line, re.IGNORECASE) for line in lines if line and not line.startswith("#")]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, errors="replace", check=True).stdout


def scan(patterns: list[re.Pattern[str]], rev_args: list[str]) -> list[str]:
    """Findings for the commits selected by `rev_args` (messages and added lines)."""
    findings: list[str] = []
    for sha in git("rev-list", *rev_args).split():
        short = sha[:8]
        message = git("show", "-s", "--format=%B", sha)
        findings += [f"{short} commit message: pattern {n}" for n, p in enumerate(patterns, 1) if p.search(message)]
        path = ""
        for line in git("show", "--format=", "--unified=0", "--no-color", sha).splitlines():
            if line.startswith("+++ "):
                path = line[6:] if line.startswith("+++ b/") else line[4:]
            elif line.startswith("+") and not line.startswith("+++"):
                for n, p in enumerate(patterns, 1):
                    if p.search(line):
                        findings.append(f"{short} {path}: pattern {n}")
    return sorted(set(findings))


def hook(remote: str, stdin_lines: list[str]) -> int:
    if os.environ.get("SOCRATEX_PREPUSH_ALLOW") == "1":
        print("prepush guard: bypassed by the owner (SOCRATEX_PREPUSH_ALLOW=1)", file=sys.stderr)
        return 0
    patterns = load_patterns()
    if not patterns:
        return 0
    findings: list[str] = []
    for line in stdin_lines:
        parts = line.split()
        if len(parts) < 4 or parts[1] == ZERO:                    # a delete has nothing to scan
            continue
        local_sha, remote_sha = parts[1], parts[3]
        rev = [local_sha, "--not", "--remotes"] if remote_sha == ZERO else [f"{remote_sha}..{local_sha}"]
        findings += scan(patterns, rev)
    if findings:
        print("prepush guard: BLOCKED, new commits contain names from the private pattern file:", file=sys.stderr)
        for finding in sorted(set(findings))[:40]:
            print(f"  {finding}", file=sys.stderr)
        print("Fix the commits (amend or rebase) and push again. Only the owner may bypass.", file=sys.stderr)
        return 1
    return 0


def install() -> int:
    hooks = Path(git("rev-parse", "--git-path", "hooks").strip())
    target = hooks / "pre-push"
    if target.exists() and "prepush_guard.py" not in target.read_text(errors="replace"):
        print(f"{target} exists and is not this guard; not touched", file=sys.stderr)
        return 1
    hooks.mkdir(parents=True, exist_ok=True)
    target.write_text(SHIM.format(script=Path(__file__).resolve()), encoding="utf-8")
    target.chmod(0o755)
    print(f"installed {target}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--hook", nargs="*", help="git pre-push mode (reads ref lines from stdin)")
    parser.add_argument("--check", metavar="REV_RANGE", help="scan a rev range or --all, print findings")
    parser.add_argument("--install", action="store_true", help="write .git/hooks/pre-push")
    args = parser.parse_args()
    if args.install:
        return install()
    if args.check:
        findings = scan(load_patterns(), [args.check] if args.check != "--all" else ["--all"])
        print("\n".join(findings) or "clean")
        return 1 if findings else 0
    if args.hook is not None:
        return hook(args.hook[0] if args.hook else "", sys.stdin.read().splitlines())
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
