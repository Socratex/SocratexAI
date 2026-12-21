"""Tests for the project config of compiled instructions (phase 3): the `compile` section of core/config.schema.json,
rule choice by group and id (include / exclude), layer inheritance, required rules, defaults and the command line flags.

Every test works in the temp layout of test_compiler.py; nothing touches the real compiled/ or local/ folders."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import compiler  # noqa: E402
import core  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401  (the fixture builds a temp layout)

SOX = REPO / "core" / "sox"

RULES = ("<!-- rule: safety.rules required -->\n## Safety\n- Never push.\n\n"
         "<!-- rule: routing.core required -->\n## Model routing\n- Route cheap.\n\n"
         "<!-- rule: core.misc -->\n## Other\n- Misc.\n")
PROJECT = ("# app\n\n<!-- rule: style.short -->\n## Short\nSHORT-FACT\n\n<!-- rule: style.long -->\n## Long\nLONG-FACT\n\n"
           "<!-- rule: arch.layers -->\n## Layers\nLAYERS-FACT\n\n<!-- rule: arch.events -->\n## Events\nEVENTS-FACT\n")


@pytest.fixture()
def app(root):
    write(root / "defaults" / "RULES.md", RULES)
    repo = make_project(root)
    write(root / "local" / "projects" / "app" / "PROJECT.md", PROJECT)
    return root, repo


def set_config(repo: Path, rules: dict, name: str = ".socratex/config.json") -> None:
    write(repo / name, {"schema_version": 1, "compile": {"rules": rules}})


def project_text(root: Path) -> str:
    return (root / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")


def compiled_files(root: Path) -> list[str]:
    folder = root / "compiled"
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()) if folder.exists() else []


# ---------- schema ----------

def test_schema_has_form_friendly_compile_section():
    schema = json.loads((REPO / "core" / "config.schema.json").read_text(encoding="utf-8"))
    section = schema["properties"]["compile"]
    rules = section["properties"]["rules"]["properties"]
    assert rules["mode"]["enum"] == ["all", "include", "exclude"] and rules["mode"]["default"] == "all"
    assert rules["mode"]["x-widget"] == "select"
    for field in (rules["groups"], rules["ids"], section["properties"]["actions"]["properties"]["enabled"]):
        assert field["type"] == "array" and field["default"] == [] and field["x-widget"] == "checkboxes" and field["title"]
    assert section["additionalProperties"] is False and section["properties"]["rules"]["additionalProperties"] is False


def test_unknown_compile_field_is_rejected_with_a_readable_error(tmp_path):
    path = write(tmp_path / "config.json", {"schema_version": 1, "compile": {"rules": {"mode": "all", "bogus": 1}}})
    with pytest.raises(core.ConfigError, match=r"unknown key 'compile\.rules\.bogus'"):
        core.load_layer_file(path)
    path = write(tmp_path / "config2.json", {"schema_version": 1, "compile": {"rules": {"mode": "some"}}})
    with pytest.raises(core.ConfigError, match="not one of"):
        core.load_layer_file(path)
    path = write(tmp_path / "config3.json", {"schema_version": 1, "compile": {"actions": {"enabled": "spec"}}})
    with pytest.raises(core.ConfigError, match="expected array"):
        core.load_layer_file(path)


def test_choice_defaults_without_a_compile_section():
    assert compiler.choice_from_values({}) == {"mode": "all", "groups": [], "ids": []}


# ---------- default equals today (criterion 9) ----------

def test_project_without_config_compiles_like_mode_all_and_like_selection_none(app):
    base, repo = app
    compiler.compile_project(str(repo), base)
    default = project_text(base)
    compiler.compile_project(str(repo), base, force=True, choice={"mode": "all", "groups": [], "ids": []})
    assert project_text(base) == default
    assert all(fact in default for fact in ("SHORT-FACT", "LONG-FACT", "LAYERS-FACT", "EVENTS-FACT"))
    compiler.compile_project(str(repo), base, force=True, rules=None)
    assert project_text(base) == default


def test_default_compile_matches_the_snapshot_taken_before(app, tmp_path):
    base, repo = app
    folder = tmp_path / "snap"
    assert compiler.snapshot(folder, base) == []
    assert compiler.compare_snapshot(folder, base) == []
    write(base / "local" / "projects" / "app" / "PROJECT.md", PROJECT.replace("LONG-FACT", "CHANGED-FACT"))
    diff = compiler.compare_snapshot(folder, base)
    assert any(line.startswith("app: - LONG-FACT") for line in diff) and any(line.startswith("app: + CHANGED-FACT") for line in diff)


# ---------- choosing rules ----------

def test_include_keeps_named_rules_and_all_machine_wide_ones(app):
    base, repo = app
    set_config(repo, {"mode": "include", "groups": ["arch"], "ids": ["style.short"]})
    compiler.compile_project(str(repo), base)
    text = project_text(base)
    assert "SHORT-FACT" in text and "LAYERS-FACT" in text and "EVENTS-FACT" in text and "LONG-FACT" not in text
    glob = (base / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Never push." in glob and "Route cheap." in glob and "Misc." in glob


def test_exclude_drops_a_group_and_a_rule(app):
    base, repo = app
    set_config(repo, {"mode": "exclude", "groups": ["arch"], "ids": ["style.long"]})
    compiler.compile_project(str(repo), base)
    text = project_text(base)
    assert "SHORT-FACT" in text and "LONG-FACT" not in text and "LAYERS-FACT" not in text and "EVENTS-FACT" not in text


def test_manifest_lists_the_chosen_rules_and_the_hash_follows_the_choice(app):
    base, repo = app
    compiler.compile_project(str(repo), base)
    first = json.loads((base / "compiled" / "app" / "manifest.json").read_text(encoding="utf-8"))
    set_config(repo, {"mode": "include", "groups": ["style"]})
    result = compiler.compile_project(str(repo), base)
    second = json.loads((base / "compiled" / "app" / "manifest.json").read_text(encoding="utf-8"))
    assert result["changed"] and second["hash"] != first["hash"] and second["rules"] == ["style.long", "style.short"]


def test_second_compile_with_the_same_choice_writes_nothing(app):
    base, repo = app
    set_config(repo, {"mode": "include", "groups": ["style"]})
    compiler.compile_project(str(repo), base)
    assert compiler.compile_project(str(repo), base)["changed"] is False


def test_layers_inherit_and_the_project_overrides_the_group(app):
    base, repo = app
    write(base / "local" / "groups" / "g1" / "config.json", {"schema_version": 1, "compile": {"rules": {"mode": "exclude", "ids": ["style.long"]}}})
    compiler.compile_project(str(repo), base)
    assert "LONG-FACT" not in project_text(base) and "SHORT-FACT" in project_text(base)
    set_config(repo, {"mode": "all"})
    compiler.compile_project(str(repo), base)
    assert "LONG-FACT" in project_text(base)


def test_key_without_a_folder_reads_the_project_private_config(app):
    base, repo = app
    write(base / "local" / "projects" / "app" / "project.json", {"schema_version": 1, "name": "app", "group": "g1"})
    write(base / "local" / "projects" / "app" / "config.json", {"schema_version": 1, "compile": {"rules": {"mode": "include", "groups": ["arch"]}}})
    compiler.compile_project("app", base)
    text = project_text(base)
    assert "LAYERS-FACT" in text and "SHORT-FACT" not in text


def test_command_line_choice_overrides_the_config(app):
    base, repo = app
    set_config(repo, {"mode": "exclude", "groups": ["arch"]})
    compiler.compile_project(str(repo), base, choice={"mode": "include", "groups": ["arch"], "ids": []})
    text = project_text(base)
    assert "LAYERS-FACT" in text and "SHORT-FACT" not in text


# ---------- required rules and errors write nothing ----------

@pytest.mark.parametrize("rules, needle", [
    ({"mode": "exclude", "ids": ["safety.rules"]}, "machine-wide"),
    ({"mode": "exclude", "groups": ["routing"]}, "machine-wide"),
    ({"mode": "exclude", "groups": ["nope"]}, "unknown rule group 'nope'"),
    ({"mode": "include", "ids": ["style.nope"]}, "style.nope"),
    ({"mode": "include"}, "at least one group or id"),
])
def test_bad_choice_is_rejected_and_nothing_is_written(app, rules, needle):
    base, repo = app
    set_config(repo, rules)
    with pytest.raises(compiler.CompileError, match=needle):
        compiler.compile_project(str(repo), base)
    assert compiled_files(base) == []


def test_required_rule_in_the_project_part_cannot_be_left_out(app):
    base, repo = app
    write(base / "local" / "projects" / "app" / "PROJECT.md", PROJECT + "\n<!-- rule: arch.must required -->\n## Must\nMUST-FACT\n")
    set_config(repo, {"mode": "include", "groups": ["style"]})
    with pytest.raises(compiler.CompileError, match="required rule 'arch.must' is omitted"):
        compiler.compile_project(str(repo), base)
    assert compiled_files(base) == []
    set_config(repo, {"mode": "exclude", "groups": ["arch"]})
    with pytest.raises(compiler.CompileError, match="required rule 'arch.must' is omitted"):
        compiler.compile_project(str(repo), base)
    set_config(repo, {"mode": "include", "groups": ["style", "arch"]})
    compiler.compile_project(str(repo), base)
    assert "MUST-FACT" in project_text(base)


def test_invalid_config_file_is_a_compile_error_naming_the_file(app):
    base, repo = app
    write(repo / ".socratex" / "config.json", {"schema_version": 1, "compile": {"rules": {"mode": "include", "group": ["x"]}}})
    with pytest.raises(compiler.CompileError, match=r"config\.json.*unknown key 'compile\.rules\.group'"):
        compiler.compile_project(str(repo), base)
    assert compiled_files(base) == []


def test_dry_run_checks_and_writes_nothing(app):
    base, repo = app
    set_config(repo, {"mode": "include", "groups": ["style"]})
    result = compiler.compile_project(str(repo), base, dry_run=True)
    assert result["dry_run"] and result["rules"] == ["style.long", "style.short"] and compiled_files(base) == []
    set_config(repo, {"mode": "exclude", "ids": ["safety.rules"]})
    with pytest.raises(compiler.CompileError):
        compiler.compile_project(str(repo), base, dry_run=True)


# ---------- command line ----------

def sox(base: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SOX), "compile", "--root", str(base), *args], capture_output=True, text=True)


def test_cli_rules_mode_flags_choose_rules_and_dry_run_writes_nothing(app):
    base, repo = app
    done = sox(base, "--project", str(repo), "--dry-run", "--rules-mode", "include", "--group", "arch", "--rule", "style.short", "--json")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["rules"] == ["arch.events", "arch.layers", "style.short"]
    assert compiled_files(base) == []
    done = sox(base, "--project", str(repo), "--rules-mode", "exclude", "--rule", "safety.rules")
    assert done.returncode == 1 and "machine-wide" in done.stderr and compiled_files(base) == []
    done = sox(base, "--project", str(repo), "--group", "arch")
    assert done.returncode == 2 and "--rules-mode" in done.stderr


def test_cli_snapshot_and_compare(app, tmp_path):
    base, repo = app
    folder = tmp_path / "snap"
    assert sox(base, "--snapshot", str(folder)).returncode == 0
    done = sox(base, "--compare", str(folder))
    assert done.returncode == 0 and "no differences" in done.stdout
    write(base / "local" / "projects" / "app" / "PROJECT.md", PROJECT.replace("LAYERS-FACT", ""))
    done = sox(base, "--compare", str(folder))
    assert done.returncode == 1 and "app: - " in done.stdout


# ---------- measurement ----------

def test_measure_examples_report_an_error_row_for_an_unknown_project(app):
    base, _ = app
    rows = compiler.measure_examples(base)
    assert rows and all("error" in r for r in rows)
    assert "błąd" in "\n".join(compiler.format_examples(rows))


# ---------- the real repository ----------

def test_real_schema_defaults_make_a_valid_empty_config():
    data = {"schema_version": 1, "compile": {"rules": {"mode": "all", "groups": [], "ids": []}, "actions": {"enabled": []}}}
    schema = json.loads((REPO / "core" / "config.schema.json").read_text(encoding="utf-8"))
    assert core.validate(data, schema, "$") == []
