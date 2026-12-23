"""Versions and updates of outside tools (core/toolver.py). Upstreams are local git repos: no test touches the network."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import subrepos  # noqa: E402
import toolver  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def commit(repo, text):
    (repo / "a.txt").write_text(text, encoding="utf-8")
    git(repo, "add", "a.txt")
    git(repo, "commit", "-q", "-m", text)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def pack(tmp_path, monkeypatch):
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    git(upstream, "init", "-q", "-b", "main")
    git(upstream, "config", "uploadpack.allowAnySHA1InWant", "true")
    pin = commit(upstream, "first")
    root = tmp_path / "root"
    folder = root / "modules" / "extensions"
    folder.mkdir(parents=True)
    path = folder / "p.json"
    real = json.loads((REPO / "modules" / "extensions" / "superpowers.json").read_text(encoding="utf-8"))
    url = "https://example.invalid/p"
    for key, value in {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{upstream.as_uri()}.insteadOf",
                       "GIT_CONFIG_VALUE_0": url}.items():          # manifests take https only: git reads the local repo instead
        monkeypatch.setenv(key, value)
    real.update(name="p", source={"url": url, "branch": "main", "commit": pin})
    path.write_text(json.dumps(real), encoding="utf-8")
    monkeypatch.setattr(subrepos, "ROOT", root)
    monkeypatch.setenv("SOCRATEX_REFS", str(tmp_path / "refs"))
    monkeypatch.setattr(subrepos, "refs_dir", lambda: tmp_path / "refs")
    manifest = toolver.extensions.load_manifests(root)["p"]
    return {"upstream": upstream, "path": path, "manifest": manifest, "root": root}


def test_a_pack_is_missing_until_it_is_downloaded(pack):
    missing = toolver.version(pack["manifest"])
    assert missing["sort"] == "ref" and not re.fullmatch(r"\d{4}-\d\d-\d\d", missing["version"])
    plan = toolver.check("p", pack["root"])
    assert plan["state"] == "missing" and plan["can_update"]
    toolver.update("p", plan["id"], pack["root"])
    assert len(toolver.version(pack["manifest"])["version"]) == len("2026-01-01")
    assert toolver.check("p", pack["root"])["state"] == "current"


def test_an_update_shows_the_change_and_moves_the_pin_only_for_the_checked_version(pack):
    toolver.download("p", pack["root"])
    second = commit(pack["upstream"], "second")
    plan = toolver.check("p", pack["root"])
    assert plan["state"] == "update" and "second" in plan["lines"][0]
    third = commit(pack["upstream"], "third")
    before = pack["path"].read_text(encoding="utf-8")
    with pytest.raises(toolver.ToolError):
        toolver.update("p", plan["id"], pack["root"])
    assert pack["path"].read_text(encoding="utf-8") == before
    toolver.update("p", toolver.check("p", pack["root"])["id"], pack["root"])
    assert json.loads(pack["path"].read_text(encoding="utf-8"))["source"]["commit"] == third
    assert (subrepos.refs_dir() / "p" / "a.txt").read_text(encoding="utf-8") == "third"


def test_a_tool_without_a_version_cannot_be_checked(pack, monkeypatch):
    note = {"name": "n", "kind": "note", "source": {"url": "https://example.invalid"}, "install": []}
    monkeypatch.setattr(toolver.extensions, "load_manifests", lambda *a, **k: {"n": note})
    assert toolver.version(note) == {"sort": "", "version": ""}
    with pytest.raises(toolver.ToolError):
        toolver.check("n", pack["root"])
