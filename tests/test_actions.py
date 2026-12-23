"""Tests for the action registry and the `sox` skill (phase 4): core/actions.py, `sox actions`, trigger lines in compiled,
the generated ~/.claude/CLAUDE.md stub and ~/.claude/skills after an install. Temp layouts only; the real ~/.claude is never touched."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import actions  # noqa: E402
import compiler  # noqa: E402
import install  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401  (the fixture builds a temp layout)

SOX = REPO / "core" / "sox"

META = {"schema": "socratex-actions/v1", "actions": {
    "spec": {"aliases": {"en": ["spec"], "pl": ["specyfikacja"]}, "synonyms": ["requirements interview"],
             "trigger": "the work is big"},
    "explain": {"aliases": {"en": ["explain"], "pl": ["wyjaśnij zmianę"]}, "synonyms": ["how it works"]},
    "jira-sync": {"file": "packs/jira-sync/README.md", "source": "pack:jira-sync", "summary": "Jira mirror",
                  "aliases": {"en": ["jira export"], "pl": ["exportuj jirę"]}, "synonyms": ["mirror"], "trigger": "Jira must be synced"},
    "see-edge": {"aliases": {"en": ["see edge"], "pl": ["zobacz edge"]}, "synonyms": ["how it works"]},
}}


def manifest_of(meta: dict) -> dict:
    """The manifest a temp layout needs for an action table written in the old curated form."""
    entries = {}
    for name, entry in meta["actions"].items():
        new = {"kind": "action", **{k: v for k, v in entry.items() if k not in ("file", "source")}}
        if entry.get("file"):
            new["source"] = entry["file"]
        entries[name] = new
    return {"schema": "socratex-configurator/v1", "tree": {"fallback": "other", "features": [], "map": []}, "entries": entries}


def skill(root: Path, where: str, name: str, description: str = "Does a thing. More text.") -> None:
    write(root / where / name / "SKILL.md", f"---\nname: {name}\ndescription: {description}\n---\n# {name}\n")


@pytest.fixture()
def registry(root):
    write(root / "defaults" / "configurator.json", manifest_of(META))
    skill(root, "skills", "spec")
    skill(root, "skills", "explain")
    skill(root, "skills", "sox", "The registry skill itself.")
    skill(root, "packs/edge/skills", "see-edge")
    write(root / "packs" / "edge" / "pack.json", {"default": "disabled"})
    write(root / "packs" / "jira-sync" / "README.md", "# jira-sync\n")
    return root


def run(*args: str, root: Path | None = None) -> subprocess.CompletedProcess:
    extra = ["--root", str(root)] if root else []
    return subprocess.run([sys.executable, str(SOX), "actions", *args, *extra], capture_output=True, text=True)


def resolve(root: Path, text: str, repo: Path, *flags: str) -> subprocess.CompletedProcess:
    return run("resolve", text, "--project", str(repo), *flags, root=root)


# ---------- index ----------

def test_index_joins_skills_with_curated_aliases_and_skips_sox(registry):
    index = actions.build(registry)
    assert sorted(index["actions"]) == ["explain", "jira-sync", "see-edge", "spec"]
    spec = index["actions"]["spec"]
    assert spec["file"] == "skills/spec/SKILL.md" and spec["source"] == "core" and spec["summary"] == "Does a thing."
    assert spec["aliases"]["pl"] == ["specyfikacja"] and spec["trigger"] == "the work is big"
    assert index["actions"]["see-edge"]["source"] == "pack:edge" and index["actions"]["see-edge"]["default"] is False
    assert index["actions"]["jira-sync"]["file"] == "packs/jira-sync/README.md"


def test_index_is_written_once_and_validated(registry):
    index, written = actions.write_index(registry)
    assert written and json.loads((registry / "state" / "actions-index.json").read_text(encoding="utf-8")) == index
    assert actions.write_index(registry)[1] is False
    done = run("index", root=registry)
    assert done.returncode == 0 and "unchanged" in done.stdout


def test_skill_without_aliases_fails_the_index(registry):
    skill(registry, "skills", "orphan")
    with pytest.raises(actions.ActionsError, match="skill 'orphan' has no entry"):
        actions.build(registry)
    done = run("index", root=registry)
    assert done.returncode == 1 and "orphan" in done.stderr


def test_duplicate_exact_alias_and_reserved_words_fail(registry):
    META2 = json.loads(json.dumps(META))
    META2["actions"]["explain"]["aliases"]["en"].append("Spec")
    META2["actions"]["spec"]["aliases"]["en"].append("list")
    write(registry / "defaults" / "configurator.json", manifest_of(META2))
    with pytest.raises(actions.ActionsError) as error:
        actions.build(registry)
    assert "already an exact alias of 'spec'" in str(error.value) and "reserved for /sox list" in str(error.value)


def test_real_registry_is_valid_and_covers_every_skill():
    index = actions.build()
    assert set(actions.discover()) <= set(index["actions"]) and "sox" not in index["actions"]
    assert "jira-sync" in index["actions"]


# ---------- resolving ----------

def names(index: dict) -> list[str]:
    return [i for i, a in index["actions"].items() if a["default"]]


def test_exact_alias_with_arguments_polish_alias_and_slash_prefix(registry):
    index = actions.build(registry)
    enabled = names(index)
    assert actions.resolve("spec", index, enabled)["action"] == "spec"
    hit = actions.resolve("/sox jira export PROJ-12", index, enabled)
    assert (hit["status"], hit["action"], hit["via"], hit["args"]) == ("ok", "jira-sync", "alias", "PROJ-12")
    assert actions.resolve("sox exportuj jire", index, enabled)["action"] == "jira-sync"          # no diacritics needed
    assert actions.resolve("Wyjaśnij zmianę", index, enabled)["action"] == "explain"
    assert actions.resolve("explain this change please", index, enabled)["args"] == "this change please"


def test_synonym_is_used_only_after_aliases(registry):
    index = actions.build(registry)
    hit = actions.resolve("I need a requirements interview now", index, ["spec", "explain"])
    assert (hit["status"], hit["action"], hit["via"]) == ("ok", "spec", "synonym")


def test_unknown_alias_lists_project_actions_and_exits_non_zero(registry):
    repo = make_project(registry)
    done = resolve(registry, "dance", repo)
    assert done.returncode == 2 and "Unknown action 'dance'" in done.stderr
    assert "explain, jira-sync, spec" in done.stderr and "see-edge" not in done.stderr and done.stdout == ""


def test_alias_matching_two_actions_asks_and_runs_nothing(registry):
    index = actions.build(registry)
    hit = actions.resolve("how it works", index, ["explain", "see-edge"])
    assert hit["status"] == "ambiguous" and hit["candidates"] == ["explain", "see-edge"] and "action" not in hit
    assert "more than one action" in hit["message"] and "see-edge (disabled here)" not in hit["message"]
    repo = make_project(registry)
    done = resolve(registry, "how it works", repo)
    assert done.returncode == 3 and "ACTION" not in done.stdout


def test_action_disabled_in_config_is_not_run(registry):
    repo = make_project(registry)
    write(repo / ".socratex" / "config.json", {"schema_version": 1, "compile": {"actions": {"enabled": ["spec"]}}})
    done = resolve(registry, "explain", repo)
    assert done.returncode == 4 and "disabled in this project" in done.stderr and "configurator" in done.stderr
    assert "ACTION" not in done.stdout
    assert resolve(registry, "spec", repo).returncode == 0


def test_default_enabled_are_core_skills_and_enabled_packs(registry):
    repo = make_project(registry)
    done = resolve(registry, "jira export", repo, "--json")
    data = json.loads(done.stdout)
    assert done.returncode == 0 and data["action"] == "jira-sync" and data["file"] == str(registry / "packs" / "jira-sync" / "README.md")
    assert resolve(registry, "see edge", repo).returncode == 4          # its pack is disabled by default


def test_unknown_id_in_enabled_list_is_an_error(registry):
    repo = make_project(registry)
    write(repo / ".socratex" / "config.json", {"schema_version": 1, "compile": {"actions": {"enabled": ["spec", "typo"]}}})
    done = resolve(registry, "spec", repo)
    assert done.returncode == 1 and "unknown action(s) typo" in done.stderr


def test_list_and_configure_are_special(registry):
    repo = make_project(registry)
    done = run("resolve", "list", "--project", str(repo), root=registry)
    assert done.returncode == 0 and "- spec:" in done.stdout and "Disabled in this project: see-edge" in done.stdout
    assert run("resolve", "/sox", "--project", str(repo), root=registry).stdout == done.stdout      # empty means list
    configure = run("resolve", "configure", "--project", str(repo), root=registry)
    assert configure.returncode == 0 and "sox\" configure" in configure.stdout


# ---------- trigger lines in compiled ----------

def project_text(root: Path) -> str:
    return (root / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")


def test_compiled_has_trigger_lines_only_for_enabled_actions_with_a_trigger(registry):
    repo = make_project(registry)
    compiler.compile_project(str(repo), registry)
    text = project_text(registry)
    assert "- when the work is big, run `/sox spec`" in text and "- when Jira must be synced, run `/sox jira-sync`" in text
    assert "explain" not in text and "see-edge" not in text            # no trigger / disabled: no cost
    write(repo / ".socratex" / "config.json", {"schema_version": 1, "compile": {"actions": {"enabled": ["explain", "spec"]}}})
    compiler.compile_project(str(repo), registry)
    text = project_text(registry)
    assert "run `/sox spec`" in text and "jira-sync" not in text


def test_no_actions_enabled_means_no_trigger_section(registry):
    repo = make_project(registry)
    write(repo / ".socratex" / "config.json", {"schema_version": 1, "compile": {"actions": {"enabled": []}}})
    compiler.compile_project(str(repo), registry)
    assert "Skill actions" not in project_text(registry)


def test_layout_without_registry_compiles_without_actions(root):
    repo = make_project(root)
    compiler.compile_project(str(repo), root)
    assert "Skill actions" not in project_text(root)


# ---------- stub and skills ----------

def test_stub_has_safety_inline_one_import_and_the_sox_pointer():
    block = install.claude_block()
    assert block.count("\n@") == 1 and f"@{install.SOCRATEX.as_posix()}/compiled/_GLOBAL/CLAUDE.md" in block
    assert all(line in block for line in install.STUB_SAFETY) and "/sox list" in block
    for old in ("core/INIT.md", "defaults/RULES.md", "defaults/STYLE.md", "claude/CLAUDE.md", "local/profile.md", "Enabled extensions"):
        assert old not in block


def test_global_compiled_carries_everything_the_old_stub_imported():
    text = compiler.render_global(compiler.global_sources())
    for rel in ("RULES.md", "STYLE.md", "CLAUDE.md"):
        assert f"## {rel} - " in text
    assert "Enabled extensions" in text or "extensions" in text


@pytest.mark.usefixtures("symlinks")
def test_install_leaves_only_sox_and_foreign_entries(tmp_path, monkeypatch):
    claude = tmp_path / ".claude"
    (claude / "skills" / "synced").mkdir(parents=True)                 # a real folder (plugin sync) stays
    outside = tmp_path / "plugin-skill"
    outside.mkdir()
    for name, target in (("spec", install.SHARED_SKILLS / "spec"), ("usage-optimize", install.CLAUDE_SKILLS / "usage-optimize"),
                         ("bugsink", install.SOCRATEX / "packs" / "bugsink" / "skills" / "bugsink"), ("theirs", outside)):
        (claude / "skills" / name).symlink_to(target, target_is_directory=True)
    monkeypatch.setattr(install, "CLAUDE", claude)
    plan: list[str] = []
    install.install_claude_links(plan, True)                           # check: reports, changes nothing
    assert sorted(p.name for p in (claude / "skills").iterdir()) == ["bugsink", "spec", "synced", "theirs", "usage-optimize"]
    assert sum(line.startswith("unlink ") for line in plan) == 3
    install.install_claude_links([], False)
    assert sorted(p.name for p in (claude / "skills").iterdir()) == ["sox", "synced", "theirs"]
    assert (claude / "skills" / "sox").resolve() == (install.SHARED_SKILLS / "sox").resolve()
    again: list[str] = []
    install.install_claude_links(again, False)
    assert again == []


def test_entry_install_writes_stub_and_skills_but_not_settings(tmp_path, monkeypatch):
    claude = tmp_path / ".claude"
    claude.mkdir()
    (claude / "CLAUDE.md").write_text("my own notes\n@RTK.md\n", encoding="utf-8")
    (claude / "settings.json").write_text('{"keep": true}\n', encoding="utf-8")
    monkeypatch.setattr(install, "CLAUDE", claude)
    monkeypatch.setattr(install, "ensure_global_compiled", lambda report, check: None)
    report: list[str] = []
    install.install_steps(sys.executable, report, False, only="claude-entry")
    text = (claude / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith(install.BEGIN) and "my own notes\n@RTK.md" in text and install.END in text
    assert (claude / "settings.json").read_text(encoding="utf-8") == '{"keep": true}\n'
    assert sorted(p.name for p in (claude / "skills").iterdir()) == ["sox"]
    assert not (claude / "INDEX.json").exists()


def test_sox_skill_is_short_and_resolves_through_the_registry():
    text = (REPO / "skills" / "sox" / "SKILL.md").read_text(encoding="utf-8")
    front = text.split("---")[1]
    assert "name: sox" in front and len(front) < 330
    assert "actions resolve" in text and "exit" in text.lower()
