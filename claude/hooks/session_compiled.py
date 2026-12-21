#!/usr/bin/env python3
"""SessionStart hook: inject the compiled instructions of the project the session starts in.

Flow (docs/specs/compiled-config/SPEC.md, decisions 5-7 and 15):
1. cwd outside the workspace (the parent folder of SocratexAI): print nothing.
2. `sox compile --project <repo> --json` (recompiles only when the source hash changed).
3. <repo>/CLAUDE.local.md already links to compiled/<key>/CLAUDE.md (phase 3a): Claude Code loads it whole, so inject only a short note.
   Otherwise compiled/<key>/CLAUDE.md fits LIMIT chars: inject it whole; else inject DIGEST.md (the full file stays on disk).
4. Any failure: fall back to the old `sox context` read list with a visible message. A session never starts empty.

The machine-wide part (compiled/_GLOBAL) is not injected here: ~/.claude/CLAUDE.md imports it (phase 3)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

LIMIT = 9000
TIMEOUT = 25


def _run(sox: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", "-B", str(sox), *args], capture_output=True, text=True, timeout=TIMEOUT)


def _fallback(sox: Path, repo: str, reason: str) -> str:
    try:
        done = _run(sox, "context", "--project", repo)
        listing = (done.stdout or "").strip() or f"(sox context printed nothing: {(done.stderr or '').strip()[:300]})"
    except (OSError, subprocess.SubprocessError) as exc:
        listing = f"(sox context failed: {exc}; run `python3 {sox} context --project {repo}` by hand)"
    return "\n".join([
        f"WARNING: compiled instructions unavailable ({reason[:400]}). Using the read list from `sox context` instead.",
        f"Read these files in this order (output of `sox context --project {repo}`; a later row wins on conflict; rows marked conditional only when their condition holds):",
        listing])


def build_context(cwd: str, sox_home: Path, workspace: Path) -> str | None:
    """The additionalContext text for a session started in `cwd`, or None when cwd is outside the workspace."""
    here = Path(cwd).resolve()
    if here != workspace and workspace not in here.parents:
        return None
    sox = sox_home / "core" / "sox"
    try:
        top = subprocess.run(["git", "-C", str(here), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=10)
        repo = top.stdout.strip() if top.returncode == 0 and top.stdout.strip() else str(here)
    except (OSError, subprocess.SubprocessError):
        repo = str(here)
    sys.path.insert(0, str(sox_home / "core"))
    import hookswitch
    if not hookswitch.enabled("session_compiled", repo, sox_home):
        return None                                         # switched off in config (hooks.session_compiled: false)
    try:
        done = _run(sox, "compile", "--project", repo, "--json", "--no-link")
        if done.returncode != 0:
            body = _fallback(sox, repo, (done.stderr or done.stdout or f"exit {done.returncode}").strip())
        else:
            info = json.loads(done.stdout)
            full = Path(info["file"]).read_text(encoding="utf-8")
            link = Path(repo) / "CLAUDE.local.md"
            if link.is_symlink() and link.resolve() == Path(info["file"]).resolve():
                body = (f"Compiled project instructions for {info['key']} are loaded natively from CLAUDE.local.md "
                        f"(link to {info['file']}; global rules are loaded separately).")
                if info.get("changed"):
                    body += " The sources changed and were recompiled just now: the new text applies from the next session, not this one."
            elif len(full) <= LIMIT:
                body = f"Compiled project instructions for {info['key']} (global rules are loaded separately):\n\n{full}"
            else:
                body = Path(info["digest"]).read_text(encoding="utf-8")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        body = _fallback(sox, repo, f"{type(exc).__name__}: {exc}")
    return "\n".join([
        body, "",
        f"Workspace pointer: {workspace}/CLAUDE.md. Ticket memory: {sox_home}/local/tickets/<PREFIX>/<TICKET>/ (ticket = first [A-Z]{{2,}}-\\d+ in the branch name).",
        "Git: commit own work per the core rules; the owner pushes, never push.",
        "After loading, give one short line confirming it is active."])


def main() -> int:
    sox_home = Path(os.environ.get("SOCRATEX_HOME") or Path(__file__).resolve().parents[2]).resolve()
    workspace = Path(os.environ.get("SOCRATEX_WORKSPACE") or sox_home.parent).resolve()
    cwd = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    text = build_context(cwd, sox_home, workspace)
    if text is not None:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
