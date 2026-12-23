"""Rule overrides: `overrides=<id> mode=replace|append` in a rule marker (core/rules.py, compiler.apply_overrides)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))

import compiler  # noqa: E402
import rules  # noqa: E402
from test_configurator import app  # noqa: E402,F401
from test_compiler import root, write  # noqa: E402,F401


def _add(app, marker_line: str, body: str = "OVERRIDE-TEXT", first: bool = False) -> Path:
    base, _repo = app
    path = base / "local" / "projects" / "app" / "PROJECT.md"
    block = f"{marker_line}\n## Local\n{body}\n\n"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("<!-- rule: style.short", block + "<!-- rule: style.short", 1) if first else text + "\n\n" + block, encoding="utf-8")
    return base


def _texts(base: Path, repo: Path) -> dict[str, str]:
    _key, items = compiler.project_sources(str(repo), base)
    return {i["rule"]: i["text"] for i in items if "rule" in i}


def test_marker_needs_overrides_and_mode_together_and_a_known_mode():
    assert rules.parse_marker("a.b overrides=c.d mode=append")["overrides"] == "c.d"
    for bad in ("a.b overrides=c.d", "a.b mode=replace", "a.b overrides=c.d mode=merge"):
        with pytest.raises(rules.RuleError):
            rules.parse_marker(bad)


def test_replace_drops_the_target_and_marks_the_overriding_rule(app):
    base = _add(app, "<!-- rule: arch.local overrides=arch.alt mode=replace -->")
    _key, items = compiler.project_sources(str(app[1]), base)
    by_id = {i["rule"]: i for i in items if "rule" in i}
    assert "arch.alt" not in by_id and "OVERRIDE-TEXT" in by_id["arch.local"]["text"]
    assert by_id["arch.local"]["overrides"] == "arch.alt" and by_id["arch.local"]["override_mode"] == "replace"


def test_append_keeps_both_rules(app):
    base = _add(app, "<!-- rule: arch.local overrides=arch.alt mode=append -->")
    assert {"arch.alt", "arch.local"} <= set(_texts(base, app[1]))


def test_a_machine_wide_rule_can_only_be_appended_to(app):
    base = _add(app, "<!-- rule: arch.local overrides=safety.rules mode=replace -->")
    with pytest.raises(compiler.CompileError, match="'safety.rules'"):
        compiler.project_sources(str(app[1]), base)


def test_appending_to_a_machine_wide_rule_is_fine(app):
    base = _add(app, "<!-- rule: arch.other overrides=safety.rules mode=append -->")
    assert "arch.other" in _texts(base, app[1])


def test_an_unknown_target_is_an_error(app):
    base = _add(app, "<!-- rule: arch.local overrides=arch.nope mode=append -->")
    with pytest.raises(compiler.CompileError, match="'arch.nope'"):
        compiler.project_sources(str(app[1]), base)


def test_an_override_placed_before_its_target_is_an_error(app):
    base = _add(app, "<!-- rule: arch.local overrides=arch.alt mode=replace -->", first=True)
    with pytest.raises(compiler.CompileError, match="'arch.local'.*'arch.alt'"):
        compiler.project_sources(str(app[1]), base)


def test_validate_rejects_a_required_target_for_replace_and_an_override_chain():
    base = [{"id": "a.one", "source": "s", "line": 1, "group": "a", "text": "x", "required": True, "shared": False, "requires": [],
             "conflicts": [], "overrides": "", "mode": ""},
            {"id": "a.two", "source": "s", "line": 2, "group": "a", "text": "x", "required": False, "shared": False, "requires": [],
             "conflicts": [], "overrides": "a.one", "mode": "replace"},
            {"id": "a.three", "source": "s", "line": 3, "group": "a", "text": "x", "required": False, "shared": False, "requires": [],
             "conflicts": [], "overrides": "a.two", "mode": "append"}]
    errors = rules.validate(base)
    assert any("'a.two'" in e and "'a.one'" in e for e in errors) and any("'a.three'" in e and "'a.two'" in e for e in errors)


def _rows(base: Path, repo: Path) -> dict[str, dict]:
    import configurator
    return {r["id"]: r for r in configurator.Session(repo, base).state()["items"] if r["kind"] == "rule"}


def test_the_configurator_marks_a_replacing_rule_as_custom_and_keeps_the_name_and_place(app):
    base = _add(app, "<!-- rule: arch.local overrides=arch.alt mode=replace -->")
    rows = _rows(base, app[1])
    row = rows["arch.local"]
    assert row["custom"]["mode"] == "replace" and row["custom"]["target"] == "arch.alt" and "PROJECT.md:" in row["custom"]["where"]
    assert "arch.alt" not in rows
    assert all("custom" not in r for i, r in rows.items() if i not in ("arch.local", "arch.alt"))   # untouched rules have no custom info


def test_the_configurator_marks_an_appended_to_rule_as_custom_with_the_place(app):
    base = _add(app, "<!-- rule: arch.local overrides=arch.alt mode=append -->")
    rows = _rows(base, app[1])
    assert rows["arch.alt"]["custom"]["mode"] == "appended" and "PROJECT.md:" in rows["arch.alt"]["custom"]["where"]
    assert rows["arch.local"]["custom"]["target"] == "arch.alt"
