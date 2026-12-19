"""Delivery of the compiled project part: a `CLAUDE.local.md` link in the project folder (docs/specs/compiled-config/SPEC.md, phase 3a).

Claude Code loads `CLAUDE.local.md` of the project folder whole (no hook size limit). The compiler links it to
compiled/<key>/CLAUDE.md and hides it with a line in the repo's local `info/exclude` (no tracked file changes).
It only ever removes what it created: a link into the compiled folder, and the exclude line it marked."""

from __future__ import annotations

import subprocess
from pathlib import Path

LINK_NAME = "CLAUDE.local.md"
MARK = "# sox: compiled instructions link (remove with `sox compile --clean --project`)"


def _exclude_file(repo: Path) -> Path | None:
    """The repo's `info/exclude`, or None when `repo` is not inside a git work tree."""
    try:
        done = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-path", "info/exclude"],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0 or not done.stdout.strip():
        return None
    path = Path(done.stdout.strip())
    return path if path.is_absolute() else (repo / path)


def points_at(link: Path, target: Path) -> bool:
    return link.is_symlink() and link.resolve() == target.resolve()


def _ours(link: Path, compiled_root: Path) -> bool:
    """A symlink whose target is a compiled/<key>/CLAUDE.md file (possibly a stale key or a missing file)."""
    if not link.is_symlink():
        return False
    target = Path(link.readlink())
    target = target if target.is_absolute() else link.parent / target
    return target.name == "CLAUDE.md" and compiled_root.resolve() in Path(target).absolute().parents


def link(repo: Path, target: Path, compiled_root: Path) -> dict:
    """Create or refresh <repo>/CLAUDE.local.md -> target and hide it. Returns {status, message}; never overwrites a foreign file."""
    path = repo / LINK_NAME
    if path.exists() or path.is_symlink():
        if points_at(path, target):
            status = "unchanged"
        elif _ours(path, compiled_root):
            path.unlink()
            path.symlink_to(target)
            status = "relinked"
        else:
            return {"status": "foreign", "message": f"warning: {path} exists and is not a link to a compiled file; left unchanged "
                                                     f"(move it away or merge it into the project notes to enable delivery)"}
    else:
        path.symlink_to(target)
        status = "created"
    exclude = _exclude_file(repo)
    if exclude is None:
        return {"status": status + "-visible", "message": f"warning: {repo} has no git work tree, so {LINK_NAME} cannot be hidden with info/exclude; "
                f"nothing was hidden. Owner decision: add `{LINK_NAME}` to that folder's own ignore file, or to your global core.excludesFile "
                f"(this tool never edits global git settings)"}
    lines = exclude.read_text(encoding="utf-8").splitlines() if exclude.is_file() else []
    if LINK_NAME not in (line.strip() for line in lines):
        exclude.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(lines) + ("\n" if lines else "")
        exclude.write_text(f"{text}{MARK}\n{LINK_NAME}\n", encoding="utf-8")
        status = status if status != "unchanged" else "hidden"
    return {"status": status, "message": f"{LINK_NAME}: {status} -> {target}"}


def unlink(repo: Path, compiled_root: Path) -> dict:
    """Remove the link (only when it points into compiled/) and the exclude line this tool marked. Nothing else."""
    path = repo / LINK_NAME
    done = []
    if _ours(path, compiled_root):
        path.unlink()
        done.append("link removed")
    elif path.exists() or path.is_symlink():
        done.append(f"{LINK_NAME} is not ours: left unchanged")
    exclude = _exclude_file(repo)
    if exclude is not None and exclude.is_file():
        lines = exclude.read_text(encoding="utf-8").splitlines()
        for i in range(len(lines) - 1):
            if lines[i] == MARK and lines[i + 1].strip() == LINK_NAME:
                del lines[i:i + 2]
                exclude.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
                done.append("exclude entry removed")
                break
    return {"status": "cleaned" if len(done) else "nothing", "message": f"{LINK_NAME}: " + ("; ".join(done) or "nothing to clean")}
