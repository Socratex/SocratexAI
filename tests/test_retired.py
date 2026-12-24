"""Retired and renamed names: the rewrite of one config file and the completeness of defaults/migrations.json."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

import manifest  # noqa: E402
import retired  # noqa: E402


def _git(*args: str) -> list[str]:
    try:
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=60)
    except OSError:
        pytest.skip("git is not available")
    if done.returncode != 0:
        pytest.skip("not a git checkout")
    return done.stdout.splitlines()


def test_appended_extension_becomes_a_switched_on_rule():
    table = retired.load_map(ROOT)
    old = {"schema_version": 1, "profiles": ["gamedev"], "extensions": {"$append": ["socratex-code-style"]}}

    new, notes = retired.rewrite(old, table)

    assert new == {"schema_version": 1, "profiles": ["gamedev"],
                   "compile": {"load": {"ids": {"socratex-code-style.explicit": "on-demand"}}}}
    assert notes and retired.rewrite(new, table) == (new, [])


def test_plain_list_stays_and_owner_choice_wins():
    table = retired.load_map(ROOT)
    old = {"extensions": ["socratex-naming"], "compile": {"load": {"ids": {"socratex-naming.convention": "always"}}}}

    new, _ = retired.rewrite(old, table)

    assert new == {"extensions": [], "compile": {"load": {"ids": {"socratex-naming.convention": "always"}}}}


def test_every_removed_extension_and_skill_is_in_the_map():
    table = retired.load_map(ROOT)
    removed = _git("log", "--diff-filter=D", "--no-renames", "--name-only", "--format=", "--", "modules/extensions", "skills")
    removed += _git("diff", "--diff-filter=D", "--no-renames", "--name-only", "HEAD", "--", "modules/extensions", "skills")
    extensions = {Path(p).stem for p in removed if p.startswith("modules/extensions/") and p.count("/") == 2 and p.endswith(".json")}
    skills = {p.split("/")[1] for p in removed if p.startswith("skills/") and p.endswith("/SKILL.md")}

    missing_extensions = sorted(n for n in extensions - set(table["extensions"]) if not (ROOT / "modules" / "extensions" / f"{n}.json").is_file())
    missing_skills = sorted(n for n in skills - set(table["actions"]) if not (ROOT / "skills" / n / "SKILL.md").is_file())

    assert (missing_extensions, missing_skills) == ([], [])


def test_rules_named_by_the_map_exist():
    table = retired.load_map(ROOT)
    known = set(manifest.load(ROOT, check_sources=False)["entries"])
    named = {rule for entry in table["extensions"].values() for rule in entry.get("rules", {})}
    named |= set(table["rule_ids"].values())

    assert named - known == set()
