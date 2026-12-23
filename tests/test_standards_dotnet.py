from __future__ import annotations

import re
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


def test_fix_without_solution_skips_both_steps(tmp_path):
    preset = standards.load_preset("csharp-unity")
    report = standards_dotnet.fix(preset, tmp_path, ["A.cs"])
    disabled = standards_dotnet.fix(preset, tmp_path, ["A.cs"], ["socratex-style", "project-style"])
    for step, unsolved, off in zip(("socratex-style", "project-style"), report, disabled, strict=True):
        assert unsolved.startswith(step) and off.startswith(step) and unsolved != off
    assert len(standards_dotnet.fix(preset, tmp_path, ["a.js"])) == 1


def test_editorconfig_carries_explicit_types_and_braces():
    text = standards_dotnet.editorconfig_text(standards.load_preset("csharp-unity"))
    assert text.startswith("root = true") and "[*.cs]" in text
    assert "csharp_style_var_elsewhere = false:warning" in text and "csharp_prefer_braces = true:warning" in text


def test_mirror_drops_project_editorconfigs_and_adds_ours(tmp_path):
    preset = standards.load_preset("csharp-unity")
    project = tmp_path / "p"
    (project / "src/Core").mkdir(parents=True)
    (project / "src/Core/A.cs").write_text("class A {}\n")
    (project / "src/Core/.editorconfig").write_text("[*.cs]\nindent_size = 2\n")
    (project / "Unity/Lib").mkdir(parents=True)
    (project / "Unity/Lib/B.cs").write_text("class B {}\n")
    (project / "X.sln").write_text('Project("{1}") = "Core", "src\\Core\\Core.csproj", "{2}"\nProject("{1}") = "Lib", "Unity\\Lib\\Lib.csproj", "{3}"\n')
    dirs = standards_dotnet.solution_dirs(project, project / "X.sln", "Unity")
    assert dirs == [Path("src/Core")]
    mirror = standards_dotnet.make_mirror(preset, project, project / "X.sln", dirs, tmp_path / "out")
    assert (mirror / "src/Core/A.cs").is_file() and not (mirror / "src/Core/.editorconfig").exists()
    assert "csharp_prefer_braces" in (mirror / ".editorconfig").read_text()
    assert not (mirror / "Unity").exists()
    assert (project / "src/Core/.editorconfig").is_file()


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
    assert "types" not in calls
    standards_pipeline.check(tmp_path, SELECTION, on_request=True)
    assert "types" in calls


def _asmdef(path: Path, name: str, refs=(), editor=False, no_engine=False, guid="aaaa"):
    import json
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"name": name, "references": list(refs), "includePlatforms": ["Editor"] if editor else [], "noEngineReferences": no_engine}))
    path.with_name(path.name + ".meta").write_text(f"guid: {guid}\n")


def test_assembly_direction_flags_back_references(tmp_path):
    preset = standards.load_preset("csharp-unity")
    (tmp_path / "Unity/Lib").mkdir(parents=True)
    (tmp_path / "Unity/Lib/Lib.csproj").write_text("<Project/>")
    (tmp_path / "src/Core").mkdir(parents=True)
    (tmp_path / "src/Core/Core.csproj").write_text(
        '<Project><ItemGroup><ProjectReference Include="..\\..\\Unity\\Lib\\Lib.csproj" /><Reference Include="UnityEngine.CoreModule" /></ItemGroup></Project>')
    _asmdef(tmp_path / "Unity/Assets/Ed/Ed.asmdef", "Ed", editor=True, guid="eeee")
    _asmdef(tmp_path / "Unity/Assets/Rt/Rt.asmdef", "Rt", refs=["GUID:eeee"])
    _asmdef(tmp_path / "Unity/Assets/Pure/Pure.asmdef", "Pure", refs=["Rt"], no_engine=True)
    messages = [f["message"] for f in standards_dotnet.assembly_direction(preset, tmp_path)]
    assert len(messages) == 4
    for pattern in (r"Lib\.csproj", r"UnityEngine\.CoreModule", r"\bRt\b.*\bEd\b", r"\bPure\b.*\bRt\b"):
        assert any(re.search(pattern, message) for message in messages), pattern


def test_assembly_direction_accepts_engine_to_library(tmp_path):
    preset = standards.load_preset("csharp-unity")
    (tmp_path / "src/Core").mkdir(parents=True)
    (tmp_path / "src/Core/Core.csproj").write_text("<Project/>")
    _asmdef(tmp_path / "Unity/Assets/Rt/Rt.asmdef", "Rt")
    _asmdef(tmp_path / "Unity/Assets/Ed/Ed.asmdef", "Ed", refs=["Rt"], editor=True, guid="eeee")
    assert standards_dotnet.assembly_direction(preset, tmp_path) == []


def test_formatting_checks_flag_var_and_missing_braces(tmp_path):
    import shutil
    if not shutil.which("ast-grep"):
        pytest.skip("ast-grep not installed")
    (tmp_path / "src/Core").mkdir(parents=True)
    (tmp_path / "src/Core/Core.csproj").write_text("<Project/>")
    (tmp_path / "src/Core/ShipHull.cs").write_text(
        "namespace A { public sealed class ShipHull { public int Count(int x) { var total = x; if (total > 0) return total; return 0; } } }\n")
    found = [f for f in standards_pipeline.check(tmp_path, SELECTION) if f.get("module") == "style.formatting"]
    assert len(found) == 2


def test_formatting_module_exists_and_php_maps_it():
    ids = {m["id"] for m in standards.load_registry()["modules"]}
    assert "style.formatting" in ids
    rules = standards.load_preset("php")["style_rules"]
    assert "trailing_comma_in_multiline" in rules and rules["binary_operator_spaces"] == {"default": "single_space"}
