"""Tests for the load levels of compiled instructions (SPEC phase 8, decision 21, criteria L1-L6).

Every test works in the temp layout of test_compiler.py; nothing touches the real compiled/ or local/ folders."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import compiler  # noqa: E402
import core  # noqa: E402
import knowledge  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401  (the fixture builds a temp layout)

RULES = ("<!-- rule: safety.rules required -->\n## Safety\n- Never push.\n\n"
         "<!-- rule: routing.core required -->\n## Model routing\n- Route cheap.\n\n"
         "<!-- rule: core.misc -->\n## Other\n- Misc.\n")
PROJECT = "# app\n\n<!-- rule: facts.main -->\n## Facts\nMAIN-FACT\n"
DOMAIN = "# Domain\n\n<!-- rule: domain.money -->\n## Money\nMONEY-FACT line one\nline two\n"
GROUP_RULE = "<!-- rule: g1.git -->\n## Git\nGIT-FACT\n"


@pytest.fixture()
def app(root):
    write(root / "defaults" / "RULES.md", RULES)
    repo = make_project(root)
    write(root / "local" / "projects" / "app" / "PROJECT.md", PROJECT)
    write(root / "local" / "projects" / "app" / "DOMAIN.md", DOMAIN)
    write(root / "local" / "groups" / "g1" / "rules" / "git.md", GROUP_RULE)
    return root, repo


def project_text(root: Path) -> str:
    return (root / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")


# ---------- L1: levels and their defaults ----------

def test_defaults_rebuild_3_1_project_always_the_rest_on_demand(app):
    base, repo = app
    compiler.compile_project(str(repo), base)
    text = project_text(base)
    assert "MAIN-FACT" in text                                         # PROJECT.md: always
    assert "MONEY-FACT" not in text and "GIT-FACT" not in text and "GROUP-FACT" not in text    # DOMAIN, group: on demand
    assert "domain.money" in text and "g1.git" in text                 # ... as index lines
    manifest = json.loads((base / "compiled" / "app" / "manifest.json").read_text(encoding="utf-8"))
    assert {"domain.money", "g1.git"} <= set(manifest["on_demand"])


def test_required_rules_stay_always_when_their_group_or_layer_is_switched_off(app):
    items = compiler.apply_levels(compiler.global_sources(app[0]), {"groups": {"safety": "off", "routing": "off"}}, "global")
    levels = {i["id"]: i["level"] for i in items if "id" in i and "rule" in i}
    assert levels["safety.rules"] == "always" and levels["routing.core"] == "always" and levels["core.misc"] == "always"


def test_required_rule_can_be_lowered_by_its_own_id(app):
    items = compiler.global_sources(app[0])
    out = compiler.apply_levels(items, {"ids": {"safety.rules": "off"}}, "global")
    levels = {i["id"]: i["level"] for i in out if "id" in i}
    assert levels["safety.rules"] == "off" and levels["routing.core"] == "always"


@pytest.mark.parametrize("load, message", [
    ({"ids": {"nope.nope": "off"}}, "not part of this part's sources"),
    ({"groups": {"nope": "off"}}, "unknown rule group"),
    ({"layers": {"nope": "off"}}, "unknown layer"),
    ({"ids": {"domain.money": "sometimes"}}, "must be one of"),
])
def test_unknown_names_and_levels_are_errors(app, load, message):
    base, repo = app
    with pytest.raises(compiler.CompileError, match=message):
        compiler.compile_project(str(repo), base, load=load)


def test_precedence_ids_over_groups_over_layers(app):
    base, repo = app
    load = {"layers": {"project": "off"}, "groups": {"domain": "always"}, "ids": {"domain.money": "on-demand"}}
    compiler.compile_project(str(repo), base, load=load)
    text = project_text(base)
    assert "MAIN-FACT" not in text                                     # layer project: off (PROJECT.md too)
    assert "domain.money" in text and "MONEY-FACT" not in text         # id beats the group
    compiler.compile_project(str(repo), base, load={"groups": {"domain": "always"}})
    assert "MONEY-FACT" in project_text(base)


def test_off_is_not_compiled_at_all(app):
    base, repo = app
    compiler.compile_project(str(repo), base, load={"ids": {"domain.money": "off"}, "layers": {"group": "off"}})
    text = project_text(base)
    assert "domain.money" not in text and "g1.git" not in text
    assert not (base / "compiled" / "app" / "rules" / "domain.money.md").exists()


def test_old_include_exclude_config_still_works_with_levels(app):
    base, repo = app
    write(repo / ".socratex" / "config.json", {"schema_version": 1, "compile": {
        "rules": {"mode": "exclude", "ids": ["domain.money"]}, "load": {"ids": {"g1.git": "always"}}}})
    compiler.compile_project(str(repo), base)
    text = project_text(base)
    assert "domain.money" not in text and "GIT-FACT" in text and "MAIN-FACT" in text


def test_config_load_section_is_validated_by_the_schema(app):
    base, repo = app
    write(repo / ".socratex" / "config.json", {"schema_version": 1, "compile": {"load": {"ids": {"domain.money": "later"}}}})
    with pytest.raises(compiler.CompileError, match="config"):
        compiler.compile_project(str(repo), base)


def test_big_project_file_goes_on_demand_by_default(app):
    base, repo = app
    write(base / "local" / "projects" / "app" / "PROJECT.md", "# app\n\n<!-- rule: facts.main -->\n## Facts\n" + "fact " * 1000)
    compiler.compile_project(str(repo), base)
    assert "fact fact" not in project_text(base) and "facts.main" in project_text(base)


# ---------- L2: index and files ----------

def test_on_demand_files_equal_the_source_rule_and_the_index_points_at_them(app):
    base, repo = app
    compiler.compile_project(str(repo), base)
    folder = base / "compiled" / "app"
    atom = next(a for a in compiler.rule_atoms.parse_text(DOMAIN)["rules"] if a["id"] == "domain.money")
    assert (folder / "rules" / "domain.money.md").read_text(encoding="utf-8").strip() == atom["text"]
    git_text = (folder / "rules" / "g1.git.md").read_text(encoding="utf-8").strip()
    assert git_text == compiler.rule_atoms.parse_text(GROUP_RULE)["rules"][0]["text"]
    assert f"{folder}/rules/<id>.md" in project_text(base)             # the index says where the files live
    assert (folder / "rules" / "domain.money.md").is_file()


def test_changed_levels_remove_stale_rule_files(app):
    base, repo = app
    compiler.compile_project(str(repo), base)
    assert (base / "compiled" / "app" / "rules" / "domain.money.md").is_file()
    compiler.compile_project(str(repo), base, load={"groups": {"domain": "always"}})
    assert not (base / "compiled" / "app" / "rules" / "domain.money.md").exists()


def test_recompile_without_change_writes_nothing(app):
    base, repo = app
    compiler.compile_project(str(repo), base)
    again = compiler.compile_project(str(repo), base)
    assert again["changed"] is False and again["global_changed"] is False


def test_levels_change_the_hash(app):
    base, repo = app
    compiler.compile_project(str(repo), base)
    old = json.loads((base / "compiled" / "app" / "manifest.json").read_text(encoding="utf-8"))["hash"]
    compiler.compile_project(str(repo), base, load={"groups": {"domain": "always"}})
    assert json.loads((base / "compiled" / "app" / "manifest.json").read_text(encoding="utf-8"))["hash"] != old


def test_global_rules_can_be_on_demand_through_the_builtin_table(app):
    base, repo = app
    write(base / "defaults" / "configurator.json", {"schema": "socratex-configurator/v1", "tree": {"fallback": "other", "features": [], "map": []},
          "entries": {"core.misc": {"kind": "rule", "default": "on-demand", "when": "doing misc work"}}})
    compiler.compile_project(str(repo), base)
    text = (base / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Misc." not in text and "core.misc" in text and "doing misc work" in text
    assert (base / "compiled" / "_GLOBAL" / "rules" / "core.misc.md").read_text(encoding="utf-8").strip().endswith("Misc.")


# ---------- L3: DIRECTIVES rows ----------

def test_every_directives_row_is_in_the_compiled_global_part():
    data = json.loads((REPO / "defaults" / "DIRECTIVES.json").read_text(encoding="utf-8"))
    text = compiler.render_global(compiler.leveled_global(REPO))
    for row in data["rows"]:
        assert row["when"] in text and row["follow"] in text, row["when"]
    assert any("SECURITY-REVIEW.md" in r["follow"] for r in data["rows"])      # the security review row is back
    assert any("stages/review/run.py" in r["follow"] for r in data["rows"])    # and the review stage row


# ---------- L6: load_when and memory-review ----------

def test_preference_load_when_becomes_the_condition_of_its_index_lines():
    key, items = compiler.project_sources(str(REPO))
    items = compiler.apply_levels(items, None, "project", builtin=compiler.builtin_levels(REPO))
    style = [i for i in items if i.get("id", "").startswith("code-style.")]
    assert style and all(i["level"] == "on-demand" and i["when"] for i in style)
    text = compiler.render_project(key, items, "/x/rules")
    assert "Read when writing, changing or reviewing code" in text and "code-style.comments" in text


def test_memory_review_has_a_trigger_line():
    assert any("memory-review" in line for line in compiler.action_lines(str(REPO)))


# ---------- L4: the default always-loaded size is not above 3.1 ----------

def test_every_real_project_loads_no_more_than_3_1_always():
    rows = [r for r in compiler.measure_all(REPO) if "error" not in r]
    if not rows:
        pytest.skip("no local/projects on this machine")
    for r in rows:
        assert r["after"] <= r["v31_always"], (r["key"], r["after"], r["v31_always"])


# ---------- machine-wide rules a project may switch off (manifest `per_project`) ----------

def test_a_project_switches_a_per_project_rule_off_with_a_note(app, monkeypatch):
    base, repo = app
    plain = compiler.builtin_levels
    monkeypatch.setattr(compiler, "builtin_levels", lambda root=None: {**plain(root), "per_project": {"core.misc"}})
    compiler.compile_project(str(repo), base, load={"ids": {"core.misc": "off"}})
    assert "- core.misc: Other" in project_text(base)
    assert "Misc." in (base / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")   # other projects keep it
    compiler.compile_project(str(repo), base, load={"ids": {}})
    assert "core.misc" not in project_text(base)


@pytest.mark.parametrize("ident, level, message", [
    ("core.misc", "on-demand", "can only be 'off'"),
    ("routing.core", "off", "belongs to the machine-wide rules"),
])
def test_only_on_or_off_and_only_for_per_project_rules(app, monkeypatch, ident, level, message):
    base, repo = app
    plain = compiler.builtin_levels
    monkeypatch.setattr(compiler, "builtin_levels", lambda root=None: {**plain(root), "per_project": {"core.misc"}})
    with pytest.raises(compiler.CompileError, match=message):
        compiler.compile_project(str(repo), base, load={"ids": {ident: level}})
