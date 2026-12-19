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
COMMITTED = ["defaults/RULES.md", "defaults/STYLE.md", "claude/CLAUDE.md"] + \
    sorted(p.relative_to(REPO).as_posix() for p in (REPO / "defaults" / "rules").glob("*.md"))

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
    found, errors = rules.scan(tmp_path)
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
    found, errors = rules.scan(REPO)
    assert errors + rules.validate(found) == []
    required = {r["id"] for r in found if r["required"]}
    assert {"safety.rules", "safety.config-changes", "routing.core"} <= required


def test_every_committed_source_is_atomized_without_a_stray_preamble():
    for rel in COMMITTED:
        parsed = rules.parse_text((REPO / rel).read_text(encoding="utf-8"))
        assert parsed["rules"], f"{rel} has no rule markers"
        stray = [line for line in parsed["preamble"].splitlines() if line.strip() and not line.startswith("# ")]
        assert stray == [], f"{rel}: text before the first marker would be dropped: {stray[:2]}"


# ---------- R4: the default set reproduces today's content ----------

def test_default_set_keeps_every_line_exactly_once():
    for rel in COMMITTED:
        text = (REPO / rel).read_text(encoding="utf-8")
        items = compiler._items_for(str(REPO / rel), text, "why", None, True, None)
        out = compiler.render_global(items)
        body = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S)
        def no_titles(raw: str) -> Counter:
            return lines_of("\n".join(l for l in raw.splitlines() if not l.startswith("# ") and not rules.MARKER.match(l)))
        source = no_titles(body)
        compiled = no_titles(out)
        for line in list(compiled):
            if line.startswith("## ") and line.endswith(" - why"):
                del compiled[line]
        compiled -= Counter(["Machine-wide rules, generated by `sox compile --global`. Do not edit; change the sources and recompile."])
        assert compiled == source, f"{rel}: lost {list((source - compiled))[:2]}, extra {list((compiled - source))[:2]}"


def test_rules_of_one_file_render_under_one_heading():
    items = compiler._items_for("/x/RULES.md", MARKED, "core rules", None, True, None)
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
    items = compiler._items_for("/x/F.md", text, "why", None, True, set())
    assert [i["rule"] for i in items] == ["base.common"]


def test_unmarked_files_stay_whole_and_selection_ignores_them(root):
    repo = make_project(root)
    compiler.compile_project(str(repo), root, rules=set())            # test fixture sources carry no markers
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
