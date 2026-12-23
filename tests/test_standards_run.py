"""Tests for the standards runner pieces that need no external tool (core/standards_run.py)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))

import standards  # noqa: E402
import standards_run  # noqa: E402

PRESET = standards.load_preset("php")


def test_deptrac_config_has_layers_and_one_way_rules():
    text = standards_run.deptrac_config(PRESET, Path("/p"))
    for layer in ("Domain", "Application", "Infrastructure", "View", "Common"):
        assert f"name: {layer}" in text
    assert "Domain: [Common]" in text
    assert "Infrastructure: [Domain, Common]" in text
    assert "Application: [Domain, View, Common]" in text


def test_declarative_binding_is_dropped_but_real_import_is_kept():
    drop = standards_run._drop(PRESET, {"source": "#[Bind(DbX::class)]"}, ["declarative-binding"])
    keep = standards_run._drop(PRESET, {"source": "use App\\Infrastructure\\DbX;"}, ["declarative-binding"])
    assert drop and not keep


def test_framework_methods_filter():
    f = standards_run._drop
    assert f(PRESET, {"method": "handle", "class": "PruneCommand", "source": ""}, ["framework-methods"])
    assert f(PRESET, {"method": "handle", "class": "Timing", "source": "function handle(Request $r, Closure $next)"}, ["framework-methods"])
    assert not f(PRESET, {"method": "of", "class": "Pence", "source": ""}, ["framework-methods"])
    assert not f(PRESET, {"method": "handle", "class": "PaymentThing", "source": "function handle()"}, ["framework-methods"])


def test_hook_script_fixes_then_restages():
    text = standards_run.hook_script("/x/sox", Path("/p"))
    assert "standards fix" in text and "git add" in text and text.startswith("#!/bin/sh")


def test_test_command_picks_artisan_first(tmp_path):
    assert standards_run.test_command(tmp_path) is None
    (tmp_path / "artisan").write_text("")
    assert standards_run.test_command(tmp_path) == ["php", "artisan", "test"]


def test_arkitect_config_maps_suffix_to_layer(tmp_path):
    (tmp_path / "composer.json").write_text('{"autoload": {"psr-4": {"Acme\\\\": "app/"}}}')
    text = standards_run.arkitect_config(PRESET, tmp_path)
    assert "HaveNameMatching('*Controller')" in text
    assert "'Acme\\Contexts\\*\\View*'" in text and "'Acme\\Shared\\View*'" in text
    assert any("HaveNameMatching('*Service')" in line and "Application" in line for line in text.splitlines())


def test_rector_config_has_class_and_method_renames(tmp_path):
    text = standards_run.rector_config(tmp_path, {"classes": {"A\\Old": "A\\New"},
                                                  "methods": [{"class": "A\\New", "old": "of", "new": "fromString"}]}, "app")
    assert "'A\\\\Old' => 'A\\\\New'" in text
    assert "new MethodCallRename('A\\\\New', 'of', 'fromString')" in text


def test_fix_can_disable_both_steps(tmp_path):
    report = standards_run.fix(standards.load_preset("php"), tmp_path, ["a.php"], ["socratex-style", "project-style"])
    assert [line.split(":")[0] for line in report] == ["socratex-style", "project-style"]


def test_fix_without_php_files_does_nothing(tmp_path):
    assert len(standards_run.fix(standards.load_preset("php"), tmp_path, ["a.js"])) == 1


def test_class_names_config_bans_bare_role_words_and_stand_ins(tmp_path):
    preset = standards.load_preset("php")
    text = standards_run.arkitect_config(preset, tmp_path, "class-names")
    assert "HaveNameMatching('Handler')" in text and "NotHaveNameMatching('Demo*')" in text
    assert "Service" in text and "Command" in text


def test_suffix_layer_config_exempts_common(tmp_path):
    text = standards_run.arkitect_config(standards.load_preset("php"), tmp_path)
    assert "NotResideInTheseNamespaces('App\\Common*')" in text


def test_class_map_becomes_rename_map(tmp_path):
    rows = [{"from": "App\\A\\X", "to": "App\\B\\X"}, {"from": "App\\A\\Y", "to": "App\\A\\Y"},
            {"from": "App\\A\\Z", "to": "App\\B\\ZService", "old_method": "run", "new_method": "load"}]
    result = standards_run.map_from_class_map(rows)
    assert result["classes"] == {"App\\A\\X": "App\\B\\X", "App\\A\\Z": "App\\B\\ZService"}
    assert result["methods"] == [{"class": "App\\B\\ZService", "old": "run", "new": "load"}]
    path = tmp_path / "map.json"
    path.write_text(json.dumps({"rows": rows}))
    assert standards_run.load_rename_map(path) == result
    path.write_text(json.dumps({"classes": {"a": "b"}, "methods": []}))
    assert standards_run.load_rename_map(path)["classes"] == {"a": "b"}
