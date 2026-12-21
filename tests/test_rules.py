"""Tests for rule atoms (core/rules.py), `sox rules index`, rule selection in the compiler and per-rule measurement (phase 2).

Real-repo checks use only committed sources (defaults/, claude/); machine-local files (local/) are not required."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import compiler  # noqa: E402
import rules  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401  (the fixture builds a temp layout)

SOX = REPO / "core" / "sox"
# Only files that existed before the migration have a frozen baseline copy (rule files added later, e.g. FLOW-PIPELINE.md, do not).
COMMITTED = [rel for rel in ["defaults/RULES.md", "defaults/STYLE.md", "claude/CLAUDE.md"] + sorted(
    p.relative_to(REPO).as_posix() for p in (REPO / "defaults" / "rules").glob("*.md")) if (REPO / "tests" / "data" / "pre-migration" / rel).exists()]

MARKED = ("---\ntype: doc\n---\n# Title\n\nPreamble text.\n\n"
          "<!-- rule: safety.core required title=\"Core safety\" -->\n## Safety\n- Never push.\n\n"
          "<!-- rule: style.shape requires=safety.core conflicts=style.long -->\n## Shape\n- Short.\n\n"
          "<!-- rule: style.long -->\n## Long\n- Long lines.\n")


def lines_of(text: str) -> Counter:
    return Counter(line.strip() for line in text.splitlines() if line.strip())


# ---------- parsing ----------

def test_parse_rules_attributes_and_preamble():
    parsed = rules.parse_text(MARKED)
    core, shape, long_ = parsed["rules"]
    assert core["id"] == "safety.core" and core["required"] and core["title"] == "Core safety" and core["group"] == "safety"
    assert shape["requires"] == ["safety.core"] and shape["conflicts"] == ["style.long"]
    assert shape["title"] == "Shape" and long_["required"] is False
    assert core["text"] == "## Safety\n- Never push."
    assert parsed["preamble"] == "# Title\n\nPreamble text."          # frontmatter is gone, the rest stays out of the rules


def test_marker_inside_code_fence_is_not_a_rule():
    text = "# Doc\n\n```\n<!-- rule: a.b -->\n```\n\n<!-- rule: real.one -->\nBody.\n"
    assert [r["id"] for r in rules.parse_text(text)["rules"]] == ["real.one"]


def test_unknown_attribute_is_an_error():
    with pytest.raises(rules.RuleError):
        rules.parse_text("<!-- rule: a.b colour=red -->\nBody\n")


def test_file_without_markers_has_no_rules():
    assert rules.parse_text("# Plain\n\nText\n")["rules"] == []


# ---------- index and validation ----------

def scan_text(tmp_path: Path, text: str):
    write(tmp_path / "defaults" / "RULES.md", text)
    found, errors, _ = rules.scan(tmp_path)
    return found, errors + rules.validate(found)


def test_validation_flags_duplicates_missing_group_and_orphans(tmp_path):
    text = ("<!-- rule: a.one requires=a.ghost -->\nx\n<!-- rule: a.one -->\ny\n<!-- rule: nogroup -->\nz\n"
            "<!-- rule: a.three conflicts=a.three -->\nw\n<!-- rule: Bad.Id -->\nv\n")
    _, errors = scan_text(tmp_path, text)
    joined = "\n".join(errors)
    assert "duplicate rule id 'a.one'" in joined
    assert "unknown rule 'a.ghost'" in joined
    assert "'nogroup' has no group" in joined
    assert "conflicts itself" in joined
    assert "'Bad.Id' must match" in joined


def test_empty_rule_is_an_error(tmp_path):
    _, errors = scan_text(tmp_path, "<!-- rule: a.empty -->\n\n<!-- rule: a.full -->\nText\n")
    assert any("a.empty" in e and "no text" in e for e in errors)


def test_sox_rules_index_writes_and_is_idempotent(root):
    write(root / "defaults" / "RULES.md", MARKED)
    first = subprocess.run([sys.executable, str(SOX), "rules", "index", "--root", str(root)], capture_output=True, text=True)
    assert first.returncode == 0 and "written" in first.stdout
    index = json.loads((root / "state" / "rules-index.json").read_text(encoding="utf-8"))
    assert [r["id"] for r in index["rules"]] == ["safety.core", "style.shape", "style.long"] and index["groups"]["style"]["rules"] == 2
    second = subprocess.run([sys.executable, str(SOX), "rules", "index", "--root", str(root)], capture_output=True, text=True)
    assert second.returncode == 0 and "unchanged" in second.stdout


def test_sox_rules_index_fails_on_invalid_rules(root):
    write(root / "defaults" / "RULES.md", "<!-- rule: a.one requires=a.ghost -->\nx\n")
    run = subprocess.run([sys.executable, str(SOX), "rules", "index", "--root", str(root)], capture_output=True, text=True)
    assert run.returncode != 0 and "a.ghost" in run.stderr
    assert not (root / "state" / "rules-index.json").exists()


def test_real_repo_index_is_valid_and_marks_safety_and_routing_required():
    found, errors, _ = rules.scan(REPO)
    assert errors + rules.validate(found) == []
    required = {r["id"] for r in found if r["required"]}
    assert {"safety.rules", "safety.config-changes", "routing.core"} <= required


def test_every_committed_source_is_atomized_without_a_stray_preamble():
    for rel in COMMITTED:
        parsed = rules.parse_text((REPO / rel).read_text(encoding="utf-8"))
        assert parsed["rules"], f"{rel} has no rule markers"
        stray = [line for line in parsed["preamble"].splitlines() if line.strip() and not line.startswith("# ")]
        assert stray == [], f"{rel}: text before the first marker would be dropped: {stray[:2]}"


# ---------- R4: the default set reproduces the content from before the migration ----------

BASELINE_DIR = REPO / "tests" / "data" / "pre-migration"   # copies of the sources from before any rule marker (former commit 1f0a1fc)


def baseline_lines(rel: str, preamble: str) -> list[str]:
    """Non-blank lines of the pre-migration file: frontmatter gone and the H1 titles above the first marker gone, nothing else."""
    body = re.sub(r"\A---\n.*?\n---\n", "", (BASELINE_DIR / rel).read_text(encoding="utf-8"), count=1, flags=re.S)
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    for title in (line.strip() for line in preamble.splitlines() if line.strip()):
        assert title.startswith("# "), f"{rel}: only H1 titles may sit above the first marker, found {title!r}"
        lines.remove(title)
    return lines


def body_lines(rendered: str, generated: list[str], added: list[str] | None = None) -> list[str]:
    """`added`: lines of rules written after the migration (owner switches); the frozen baseline does not have them."""
    lines = [line.strip() for line in rendered.splitlines() if line.strip()]
    for line in generated + (added or []):
        lines.remove(line)
    return lines


def switch_lines(text: str) -> list[str]:
    """Body lines of the `switch` rules of a source (options added after the baseline was frozen)."""
    return [line.strip() for rule in rules.parse_text(text)["rules"] if rule["switch"] for line in rule["text"].splitlines() if line.strip()]


@pytest.mark.parametrize("rel", COMMITTED)
def test_default_set_reproduces_the_source_before_migration_in_both_renderers(rel):
    text = (REPO / rel).read_text(encoding="utf-8")
    expected = baseline_lines(rel, rules.parse_text(text)["preamble"])
    name = Path(rel).name
    glob = compiler.render_global(compiler._items_for(f"/x/{rel}", text, "why", None, True))
    assert body_lines(glob, ["# SocratexAI compiled: global", f"## {name} - why",
                             "Machine-wide rules, generated by `sox compile --global`. Do not edit; change the sources and recompile."],
                      switch_lines(text)) == expected
    proj = compiler.render_project("k", compiler._items_for(f"/x/{rel}", text, "why", "project", True))
    generated = ["# SocratexAI compiled: k", f"## [project] {name} - why"]
    generated += [line.strip() for line in proj.splitlines() if line.startswith("Project layers only")]
    assert body_lines(proj, generated, switch_lines(text)) == expected


def test_rules_of_one_file_render_under_one_heading():
    items = compiler._items_for("/x/RULES.md", MARKED, "core rules", None, True)
    out = compiler.render_global(items)
    assert out.count("## RULES.md - core rules") == 1 and "Preamble text." not in out
    assert out.index("- Never push.") < out.index("- Short.")


# ---------- selection and required rules (R3) ----------

def test_selection_without_required_rule_is_rejected_and_nothing_is_written(root):
    write(root / "defaults" / "RULES.md", MARKED)
    repo = make_project(root)
    with pytest.raises(compiler.CompileError, match="required rule 'safety.core' is omitted"):
        compiler.compile_project(str(repo), root, rules={"style.shape"})
    assert not (root / "compiled").exists()


def test_selection_keeps_only_chosen_rules_and_checks_dependencies(root):
    write(root / "defaults" / "RULES.md", MARKED)
    repo = make_project(root)
    with pytest.raises(compiler.CompileError, match="requires 'safety.core'|required rule"):
        compiler.compile_global(root, rules={"style.shape"})
    compiler.compile_global(root, rules={"safety.core", "style.long"})
    text = (root / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Never push." in text and "Long lines." in text and "- Short." not in text
    with pytest.raises(compiler.CompileError, match="conflicts with"):
        compiler.compile_global(root, rules={"safety.core", "style.shape", "style.long"})
    with pytest.raises(compiler.CompileError, match="unknown rule id 'nope.x'"):
        compiler.compile_project(str(repo), root, rules={"safety.core", "nope.x"})


def test_shared_rule_is_always_included():
    text = "<!-- rule: base.common shared -->\nAlways.\n<!-- rule: a.opt -->\nOptional.\n"
    items = compiler.select_items(compiler._items_for("/x/F.md", text, "why", None, True), set())
    assert [i["rule"] for i in items] == ["base.common"]


def test_unmarked_files_stay_whole_and_selection_ignores_them(root):
    repo = make_project(root)
    compiler.compile_project(str(repo), root, rules=set(), load={"layers": {"group": "always"}})   # fixture sources carry no markers
    assert "GROUP-FACT" in (root / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")


def test_digest_still_finds_safety_in_atomized_rules(root):
    write(root / "defaults" / "RULES.md", "# Rules\n\n<!-- rule: safety.core required -->\n## 🔒 Safety\n- Never push.\n\n"
                                          "<!-- rule: routing.core required -->\n## 🤖 Model routing\n- Route cheap.\n")
    repo = make_project(root)
    compiler.compile_project(str(repo), root)
    digest = (root / "compiled" / "app" / "DIGEST.md").read_text(encoding="utf-8")
    assert "Never push." in digest and "Route cheap." in digest


# ---------- R5: cost per rule and per group ----------

def test_measure_rules_reports_tokens_per_rule_and_group(root):
    write(root / "defaults" / "RULES.md", MARKED)
    cost = compiler.measure_rules(root)
    by_id = {r["id"]: r for r in cost["rules"]}
    assert by_id["safety.core"]["required"] and by_id["safety.core"]["tokens"] == round(by_id["safety.core"]["chars"] / 4)
    assert cost["groups"]["style"]["rules"] == 2
    assert cost["groups"]["style"]["chars"] == by_id["style.shape"]["chars"] + by_id["style.long"]["chars"]
    report = compiler.format_report([], "2026-01-01", cost)
    assert "## Koszt per grupa reguł" in report and "## Koszt per reguła" in report and "| style.shape |" in report


def test_measure_project_has_group_costs(root):
    write(root / "defaults" / "RULES.md", MARKED)
    make_project(root)
    row = compiler.measure_all(root)[0]
    assert row["groups"]["safety"] > 0 and "(whole files)" in row["groups"]


# ---------- review fixes: one scan scope, silent text loss, parser edges, required means compiled ----------

STRAY = "# Title\n\nText above the first marker.\n\n<!-- rule: a.one -->\nBody.\n"


def test_required_rule_in_project_knowledge_is_found_by_scan_and_blocks_a_selection(root):
    write(root / "defaults" / "RULES.md", MARKED)
    repo = make_project(root)
    write(root / "local" / "projects" / "app" / "PROJECT.md", "# app\n<!-- rule: team.local required -->\nPROJECT-FACT\n")
    found, errors, _ = rules.scan(root)
    assert "team.local" in {r["id"] for r in found if r["required"]} and errors == []
    with pytest.raises(compiler.CompileError, match="required rule 'team.local' is omitted"):
        compiler.compile_project(str(repo), root, rules={"safety.core"})
    compiler.compile_project(str(repo), root, rules={"safety.core", "team.local"})


def test_required_rule_in_the_repo_agents_file_is_checked(root):
    write(root / "defaults" / "RULES.md", MARKED)
    repo = make_project(root)
    write(repo / "AGENTS.md", "# Agents\n\n<!-- rule: team.guard required -->\nGuard the repo.\n")
    with pytest.raises(compiler.CompileError, match="required rule 'team.guard' is omitted"):
        compiler.compile_project(str(repo), root, rules={"safety.core"})
    compiler.compile_project(str(repo), root, rules={"safety.core", "team.guard"})
    assert "Guard the repo." in (root / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")


def test_duplicate_id_across_sources_is_rejected_even_without_a_selection(root):
    write(root / "defaults" / "RULES.md", MARKED)
    repo = make_project(root)
    write(repo / "AGENTS.md", "<!-- rule: safety.core -->\nDuplicate.\n")
    with pytest.raises(compiler.CompileError, match="duplicate rule id 'safety.core'"):
        compiler.compile_project(str(repo), root)


def test_agents_rule_with_unknown_dependency_is_rejected(root):
    write(root / "defaults" / "RULES.md", MARKED)
    repo = make_project(root)
    write(repo / "AGENTS.md", "<!-- rule: team.guard requires=team.ghost -->\nGuard.\n")
    with pytest.raises(compiler.CompileError, match="unknown rule 'team.ghost'"):
        compiler.compile_project(str(repo), root)


def test_text_above_the_first_marker_warns_in_committed_and_local_files(root):
    write(root / "defaults" / "RULES.md", STRAY)
    write(root / "local" / "profile.md", STRAY.replace("a.one", "b.two"))
    found, errors, warnings = rules.scan(root)
    assert errors == [] and len(found) == 2
    assert any(w.startswith("defaults/RULES.md:") and "chars" in w for w in warnings)
    assert any(w.startswith("local/profile.md:") for w in warnings)
    run = subprocess.run([sys.executable, str(SOX), "rules", "index", "--root", str(root)], capture_output=True, text=True)
    assert run.returncode == 0 and "warning: defaults/RULES.md" in run.stderr and "warning: local/profile.md" in run.stderr
    cost = compiler.measure_rules(root)
    assert len(cost["warnings"]) == 2
    assert "## Ostrzeżenia" in compiler.format_report([], "2026-01-01", cost)


def test_h1_title_above_the_first_marker_is_not_a_warning(tmp_path):
    write(tmp_path / "defaults" / "RULES.md", "---\ntype: doc\n---\n# Title\n\n<!-- rule: a.one -->\nBody.\n")
    assert rules.scan(tmp_path)[2] == []


def test_real_committed_sources_have_no_text_outside_rules():
    warnings = [w for w in rules.scan(REPO)[2] if w.split(":")[0] in COMMITTED]
    assert warnings == []


def test_measure_runs_full_index_validation(root):
    write(root / "defaults" / "RULES.md", "<!-- rule: a.one requires=a.ghost -->\nx\n")
    with pytest.raises(compiler.CompileError, match="unknown rule 'a.ghost'"):
        compiler.measure_rules(root)


def test_rule_text_starting_with_a_horizontal_rule_is_kept(root):
    text = "---\n\n<!-- rule: a.hr -->\n---\nAfter the line.\n\n<!-- rule: a.two -->\nTwo.\n"
    parsed = rules.parse_text(text)
    assert [r["id"] for r in parsed["rules"]] == ["a.hr", "a.two"] and parsed["rules"][0]["text"] == "---\nAfter the line."
    out = compiler.render_global(compiler._items_for("/x/F.md", text, "why", None, True))
    assert "---\nAfter the line." in out
    out_project = compiler.render_project("k", compiler._items_for("/x/F.md", text, "why", "project", True))
    assert "---\nAfter the line." in out_project


def test_frontmatter_is_only_at_the_start_and_needs_a_key():
    assert rules.parse_text("---\nplain: yes\n---\n<!-- rule: a.b -->\nT\n")["rules"][0]["text"] == "T"
    hr_first = rules.parse_text("---\nnot frontmatter\n---\n<!-- rule: a.b -->\nT\n")
    assert "not frontmatter" in hr_first["preamble"]


def test_tilde_fence_hides_example_markers():
    text = "<!-- rule: a.one -->\nText\n~~~\n<!-- rule: fake.one -->\n```\n<!-- rule: fake.two -->\n~~~\nAfter.\n<!-- rule: a.two -->\nTwo\n"
    parsed = rules.parse_text(text)
    assert [r["id"] for r in parsed["rules"]] == ["a.one", "a.two"]
    assert "After." in parsed["rules"][0]["text"]


def test_required_rules_of_the_repo_are_in_files_that_global_includes():
    found = rules.scan(REPO)[0]
    included = {rel for rel, _ in compiler.GLOBAL_FILES}
    required = [r for r in found if r["required"] and r["source"].split("/")[0] in ("defaults", "claude", "core")]
    assert {r["id"] for r in required} >= {"safety.rules", "safety.config-changes", "routing.core"}
    assert [r["id"] for r in required if r["source"] not in included] == []


def test_required_rule_in_a_global_file_that_is_not_compiled_is_an_error(root):
    write(root / "defaults" / "RULES.md", MARKED)
    write(root / "defaults" / "rules" / "EXTRA.md", "<!-- rule: extra.must required -->\nMust.\n")
    with pytest.raises(compiler.CompileError, match="extra.must.*does not include"):
        compiler.compile_global(root)


def test_safety_config_rule_text_reaches_the_global_part():
    items = compiler.global_sources(REPO)
    texts = {i["rule"]: i["text"] for i in items if "rule" in i}
    assert {"safety.rules", "safety.config-changes", "routing.core"} <= set(texts)
    assert "backup.py" in texts["safety.config-changes"]


def test_a_switch_rule_is_flagged_in_the_marker_and_the_index():
    parsed = rules.parse_text("<!-- rule: a.one switch -->\n- text\n")["rules"][0]
    assert parsed["switch"] is True
    assert rules.build_index([{**parsed, "source": "s", "chars": 1}])["rules"][0]["switch"] is True
