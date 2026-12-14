from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import standards  # noqa: E402
import standards_dotnet  # noqa: E402
import standards_pipeline  # noqa: E402

SELECTION = {"preset": "csharp-unity", "architecture": {"use": "all"}, "style": {"use": "all", "except": ["role-folders"]}}


def test_preset_loads_and_names_its_runner():
    preset = standards.load_preset("csharp-unity")
    assert preset["runner"] == "dotnet" and preset["source_extensions"] == [".cs"]


def test_pipeline_needs_a_preset_and_never_defaults_to_one():
    with pytest.raises(standards.StandardsError):
        standards_pipeline.check(Path("."), {"architecture": {"use": "all"}})


def test_pure_roots_are_csproj_dirs_outside_the_engine_folder(tmp_path):
    for rel in ("src/Core/Core.csproj", "tests/CoreTests/CoreTests.csproj", "Unity/Lib/Lib.csproj", "src/Core/obj/x.csproj"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("<Project/>")
    assert standards_dotnet.pure_roots(standards.load_preset("csharp-unity"), tmp_path) == ["src/Core", "tests/CoreTests"]


def test_class_names_rule_carries_registry_words(tmp_path):
    text = standards_dotnet.class_names_rule(standards.load_preset("csharp-unity"), tmp_path).read_text()
    assert "Handler" in text and "Behaviour" in text and "NotImplemented" in text and "language: csharp" in text


def test_test_command_and_hook(tmp_path):
    assert standards_dotnet.test_command(tmp_path) is None
    (tmp_path / "A.sln").write_text("")
    assert standards_dotnet.test_command(tmp_path)[:2] == ["dotnet", "test"]
    assert "*.cs" in standards_dotnet.hook_script("/x/sox", tmp_path)


def test_fix_reports_that_our_step_is_not_available(tmp_path):
    report = standards_dotnet.fix(standards.load_preset("csharp-unity"), tmp_path, ["A.cs"], ["project-style"])
    assert "not available" in report[0] and report[1] == "project-style: disabled"
    assert standards_dotnet.fix(standards.load_preset("csharp-unity"), tmp_path, ["a.js"]) == ["no C# files to fix"]


def test_check_finds_engine_using_bare_role_and_direct_time(tmp_path):
    import shutil
    if not shutil.which("ast-grep"):
        pytest.skip("ast-grep not installed")
    (tmp_path / "src/Core").mkdir(parents=True)
    (tmp_path / "src/Core/Core.csproj").write_text("<Project/>")
    (tmp_path / "src/Core/Handler.cs").write_text(
        "using UnityEngine;\nnamespace A { public sealed class Handler { public void Run() { var t = System.DateTime.UtcNow; } } }\n")
    modules = {f["module"] for f in standards_pipeline.check(tmp_path, SELECTION)}
    assert {"architecture.layers", "style.naming-path-independence", "style.method-verbs"} <= modules


def test_build_files_import_project_props_and_ban_symbols(tmp_path):
    preset = standards.load_preset("csharp-unity")
    files = standards_dotnet.build_files(preset, tmp_path, tmp_path)
    assert "DateTime.UtcNow" in (tmp_path / "BannedSymbols.txt").read_text()
    props = Path(files["props"]).read_text()
    assert "$(SocratexProjectProps)" in props and "BannedApiAnalyzers" in props


def test_build_command_redirects_every_output_outside_the_project(tmp_path):
    files = {"props": "/s/p.props", "targets": "/s/t.targets", "dir": "/s/"}
    cmd = standards_dotnet.build_command(Path("/p/src/A/A.csproj"), Path("/p"), files, tmp_path)
    joined = " ".join(cmd)
    for key in ("BaseIntermediateOutputPath", "MSBuildProjectExtensionsPath", "BaseOutputPath"):
        assert f"-p:{key}={tmp_path}" in joined


def test_on_request_step_runs_only_when_asked(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(standards_dotnet, "run_step", lambda *a, **k: calls.append(a[2]["id"]) or [])
    monkeypatch.setattr(standards_pipeline.standards_run, "_out_dir", lambda project: tmp_path)
    monkeypatch.setattr(standards_pipeline.standards_run, "run_ast_grep", lambda *a, **k: [])
    standards_pipeline.check(tmp_path, SELECTION)
    assert calls == []
    standards_pipeline.check(tmp_path, SELECTION, on_request=True)
    assert calls == ["types"]
