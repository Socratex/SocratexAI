"""Retired and renamed names: the rewrite of one config file and the completeness of defaults/migrations.json."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

import actions  # noqa: E402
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


def test_merged_actions_keep_one_entry_and_the_newer_switch():
    old = {"compile": {"actions": {"enabled": ["chat-handoff", "spec", "chat-import"], "switches": {"chat-import": False, "account-switch": True}}}}

    new, _ = retired.rewrite(old, retired.load_map(ROOT))

    assert new["compile"]["actions"] == {"enabled": ["account-switch", "spec"], "switches": {"account-switch": True}}


def test_every_removed_extension_and_skill_is_in_the_map():
    table = retired.load_map(ROOT)
    places = ["modules/extensions", "skills", "claude/skills", "packs"]
    removed = _git("log", "--diff-filter=D", "--no-renames", "--name-only", "--format=", "--", *places)
    removed += _git("diff", "--diff-filter=D", "--no-renames", "--name-only", "HEAD", "--", *places)
    extensions = {Path(p).stem for p in removed if p.startswith("modules/extensions/") and p.count("/") == 2 and p.endswith(".json")}
    skills = {p.split("/")[-2] for p in removed if p.endswith("/SKILL.md")} - {"sox"}       # sox runs actions, it is none

    missing_extensions = sorted(n for n in extensions - set(table["extensions"]) if not (ROOT / "modules" / "extensions" / f"{n}.json").is_file())
    missing_skills = sorted(skills - set(table["actions"]) - set(actions.build(ROOT)["actions"]))

    assert (missing_extensions, missing_skills) == ([], [])


def test_rules_named_by_the_map_exist():
    table = retired.load_map(ROOT)
    known = set(manifest.load(ROOT, check_sources=False)["entries"])
    named = {rule for entry in table["extensions"].values() for rule in entry.get("rules", {})}
    named |= set(table["rule_ids"].values())

    assert named - known == set()
