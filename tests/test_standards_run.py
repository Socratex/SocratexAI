"""Tests for the standards runner pieces that need no external tool (core/standards_run.py)."""

from __future__ import annotations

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
