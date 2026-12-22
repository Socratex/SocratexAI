"""Version and updates of an outside tool, for the configurator.

Three sorts can be versioned: a reference pack (kind `ref`: a pinned clone outside the repo), a Claude plugin (recorded in
~/.claude/plugins/installed_plugins.json) and an npm package (only checked, never updated from here). Reading a version is
local; `check` asks the upstream; `update` runs only for the exact latest version a check showed."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import extensions
import visual

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules" / "tools" / "scripts"))
import subrepos  # noqa: E402

PLUGINS_FILE = Path.home() / ".claude" / "plugins" / "installed_plugins.json"
TIMEOUT = 300


class ToolError(Exception):
    pass


def _run(args: list[str], cwd: Path | None = None) -> str:
    """The stdout of one command; ToolError with its last words when it cannot run or fails."""
    program = shutil.which(args[0])
    if not program:
        raise ToolError(f"{args[0]} is not installed")
    try:
        done = subprocess.run([program, *args[1:]], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ToolError(f"{args[0]}: {exc.__class__.__name__}") from exc
    if done.returncode:
        raise ToolError(f"{args[0]} failed: {(done.stderr or done.stdout).strip()[-200:]}")
    return done.stdout.strip()


def _manifest(name: str, root: Path | None) -> dict:
    manifests = extensions.load_manifests(root or subrepos.ROOT)
    if name not in manifests:
        raise ToolError(f"unknown tool '{name}'")
    return manifests[name]


def _npm_package(manifest: dict) -> str:
    """The package of an `npm install -g <pkg>@<version>` command, or ''."""
    for command in manifest.get("install", []):
        words = command.split()
        if words[:3] == ["npm", "install", "-g"] and len(words) == 4:
            return words[3].rsplit("@", 1)[0]
    return ""


def _sort(manifest: dict) -> str:
    source = manifest["source"]
    if manifest["kind"] == "ref":
        return "ref"
    if "@" in source.get("id", "") and source.get("url"):
        return "plugin"
    return "npm" if _npm_package(manifest) else ""


def _plugin(ident: str) -> dict:
    try:
        records = json.loads(PLUGINS_FILE.read_text(encoding="utf-8"))["plugins"].get(ident) or []
    except (OSError, ValueError, KeyError):
        return {}
    return records[0] if records else {}


def _clone(manifest: dict) -> Path | None:
    target = subrepos.refs_dir() / manifest["name"]
    return target if (target / ".git" / "HEAD").exists() and subrepos.head(target) else None


def _date(clone: Path, commit: str) -> str:
    done = subrepos.git(["log", "-1", "--format=%cs", commit], clone)
    return done.stdout.strip() if done.returncode == 0 else ""


def version(manifest: dict) -> dict:
    """{sort, version} from local files only; sort is '' for a tool that has no version of its own."""
    sort = _sort(manifest)
    text = ""
    if sort == "ref":
        clone = _clone(manifest)
        text = _date(clone, "HEAD") if clone else "not downloaded"
    elif sort == "plugin":
        text = _plugin(manifest["source"]["id"]).get("version") or "not installed"
    elif sort == "npm":
        text = manifest["source"].get("version", "")
    return {"sort": sort, "version": text}


def check(name: str, root: Path | None = None) -> dict:
    """Ask the upstream. state: current | update | missing (not downloaded or installed); can_update says whether the page may run it."""
    manifest = _manifest(name, root)
    sort, source = _sort(manifest), manifest["source"]
    if sort == "ref":
        clone, pin = _clone(manifest), source.get("commit", "")
        if not clone or subrepos.head(clone) != pin:
            latest, state = pin, "update" if clone else "missing"
            lines = [f"{'Move the local copy to' if clone else 'Download ' + source['url'] + ' at'} the pinned version."]
        else:
            tip = _run(["git", "ls-remote", source["url"], f"refs/heads/{source.get('branch', 'main')}"]).split()
            if not tip:
                raise ToolError(f"{name}: the upstream branch is gone")
            latest = tip[0]
            state = "current" if latest == source.get("commit") else "update"
            lines = []
            if state == "update":
                _run(["git", "fetch", "--depth", "1", "origin", latest], clone)
                lines = [f"{_date(clone, 'HEAD')} -> {_date(clone, latest)}: {_run(['git', 'log', '-1', '--format=%s', latest], clone)}",
                         _run(["git", "diff", "--shortstat", "HEAD", latest], clone) or "(no file changes)",
                         "Moves the pin in modules/extensions: commit that file to share it.",
                         "Third-party content: it is read, never run."]
    elif sort == "plugin":
        record = _plugin(source["id"])
        latest = (_run(["git", "ls-remote", source["url"], "HEAD"]).split() or [""])[0]
        state = "missing" if not record else "current" if latest == record.get("gitCommitSha") else "update"
        lines = [f"Updates the Claude plugin {source['id']}.", "This is third-party code that runs on this machine.",
                 f"Changes: {source['url']}/commits", "A backup of the agent config is made first."] if state == "update" else []
    elif sort == "npm":
        package = _npm_package(manifest)
        latest = _run(["npm", "view", package, "version"])
        state = "current" if latest == source.get("version") else "update"
        lines = [f"Newer: {package} {latest}. Update by hand: npm install -g {package}@{latest}"] if state == "update" else []
    else:
        raise ToolError(f"{name} has no version to check")
    can = state == "update" and sort != "npm" or state == "missing" and sort == "ref"
    return {"state": state, "latest": latest, "lines": lines, "can_update": can,
            "id": hashlib.sha256(f"{name}|{latest}|{state}".encode()).hexdigest()}


def download(name: str, root: Path | None = None) -> str:
    """Bring one reference pack to its pin."""
    repo = next((r for r in subrepos.load_manifest() if r["name"] == name), None)
    if not repo:
        raise ToolError(f"{name} is not a reference pack")
    status, message = subrepos.update_one(repo, subrepos.refs_dir())
    if status == "error":
        raise ToolError(f"{name}: {message}")
    return f"{name}: downloaded"


def update(name: str, plan_id: str, root: Path | None = None) -> list[str]:
    plan = check(name, root)
    if plan["id"] != plan_id:
        raise ToolError("the upstream changed since the check: check again")
    if not plan["can_update"]:
        raise ToolError(f"{name}: nothing to update from here")
    manifest = _manifest(name, root)
    if _sort(manifest) == "plugin":
        ident = manifest["source"]["id"]
        backup = visual._backup()
        _run(["claude", "plugin", "marketplace", "update", ident.split("@", 1)[1]])
        out = _run(["claude", "plugin", "update", ident])
        return [f"Backup: {backup}", *out.splitlines()]
    clone = _clone(manifest)
    if not clone or subrepos.head(clone) != manifest["source"].get("commit"):
        return [download(name, root)]
    repos = subrepos.load_manifest()
    repo = next(r for r in repos if r["name"] == name)
    status, message = subrepos.bump_one(repo, subrepos.refs_dir(), True)
    if status != "ok":
        raise ToolError(f"{name}: {message}")
    subrepos.save_manifest(repos)
    return [f"{name}: updated to {_date(clone, 'HEAD')} (commit modules/extensions to share it)"]
