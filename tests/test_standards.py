"""Tests for the standards registry, language presets and module selection (core/standards.py, `sox standards`)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))

import standards  # noqa: E402


def enabled(selection: dict | None) -> list[str]:
    return standards.resolve(selection)["enabled"]


def test_registry_is_valid():
    reg = standards.load_registry()
    assert all((REPO / m["doc"]).is_file() for m in reg["modules"])


def test_no_selection_means_nothing():
    assert enabled(None) == []
    assert enabled({}) == []


def test_use_all_takes_every_module_of_that_standard_only():
    got = enabled({"architecture": {"use": "all"}})
    assert got and all(i.startswith("architecture.") for i in got)


def test_all_except_drops_listed_modules_short_or_full_ids():
    got = enabled({"style": {"use": "all", "except": ["comments-uce", "style.tests"]}})
    assert "style.comments-uce" not in got and "style.tests" not in got
    assert "style.naming-roles" in got


def test_only_pulls_in_dependencies_and_reports_them():
    result = standards.resolve({"architecture": {"use": "none", "only": ["import-rules"]}})
    assert result["enabled"] == ["architecture.layers", "architecture.import-rules"]
    assert result["added"] == {"architecture.layers": ["architecture.import-rules"]}


def test_conflict_is_reported():
    result = standards.resolve({"architecture": {"use": "all"}, "style": {"use": "all"}})
    assert ["architecture.layers", "style.role-folders"] in result["conflicts"]
    ok = standards.resolve({"architecture": {"use": "all"}, "style": {"use": "all", "except": ["role-folders"]}})
    assert ok["conflicts"] == []


@pytest.mark.parametrize("block", [
    {"architecture": {"use": "all", "except": ["nope"]}},
    {"architecture": {"use": "all", "only": ["layers"]}},
    {"architecture": {"use": "none", "except": ["layers"]}},
    {"architecture": {"use": "none", "only": ["style.tests"]}},
])
def test_bad_input_raises(block):
    with pytest.raises(standards.StandardsError):
        standards.resolve(block)


def test_preset_is_validated_and_reported():
    result = standards.resolve({"preset": "php", "style": {"use": "all"}})
    assert result["preset"] == "php"
    assert standards.load_preset("php")["roles"]["extra_roles"]
    with pytest.raises(standards.StandardsError):
        standards.resolve({"preset": "cobol"})


def test_show_lines_lists_conflict_and_override():
    sel = {"architecture": {"use": "all"}, "style": {"use": "all"},
           "overrides": {"architecture.layers.x": {"value": 1, "why": "test"}}}
    lines = standards.show_lines(sel)
    assert any("architecture.layers" in line and "style.role-folders" in line for line in lines)
    assert any("architecture.layers.x" in line and "test" in line for line in lines)


def test_opt_in_modules_are_left_out_of_use_all_and_switched_on_by_also():
    base = standards.resolve({"architecture": {"use": "all"}})["enabled"]
    assert "architecture.domain-events" not in base and "architecture.aggregates" not in base
    assert "architecture.read-path" in base and "architecture.anti-corruption" in base
    plus = standards.resolve({"architecture": {"use": "all", "also": ["domain-events"]}})["enabled"]
    assert "architecture.domain-events" in plus


def test_context_lines_name_off_modules():
    lines = standards.context_lines({"architecture": {"use": "all", "except": ["migration"]}})
    assert "architecture.layers" in lines[0]
    assert "architecture.migration" in lines[1] and "architecture.domain-events" in lines[1]
    assert standards.context_lines(None) == []
