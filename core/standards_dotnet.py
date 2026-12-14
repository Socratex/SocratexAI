"""Runner of the `csharp-unity` preset: the dotnet-specific parts of the three automatic layers.

Language-neutral work (ast-grep, filters, step order) lives in standards_pipeline.py and standards_run.py."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import standards
import standards_run


def pure_roots(preset: dict, project: Path) -> list[str]:
    """Directories holding a .csproj outside the engine folder: pure libraries (no engine namespace allowed)."""
    engine = preset["layout"]["engine_dir"]
    skip = {"obj", "bin", "Library", "Temp", "Packages", "Builds", "node_modules", engine}
    roots = set()
    for proj in project.rglob("*.csproj"):
        rel = proj.relative_to(project)
        if not skip & set(rel.parts[:-1]):
            roots.add(str(rel.parent) or ".")
    return sorted(roots)


def class_names_rule(preset: dict, out: Path) -> Path:
    """ast-grep rule for the bare role words and stand-in prefixes of `rules.class_names`; written to the state dir."""
    cfg = preset["rules"]["class_names"]
    words = "|".join(standards.bare_role_words(preset))
    prefixes = "|".join(cfg["banned_prefixes"])
    rule = (f"id: class-names\nlanguage: csharp\nseverity: error\n"
            f"message: \"Class name is a bare role word or a stand-in family: name the noun and the role\"\n"
            f"rule:\n  any:\n"
            + "".join(f"    - kind: {kind}\n      has:\n        field: name\n        regex: '^({words})$|^({prefixes})'\n"
                      for kind in ("class_declaration", "record_declaration", "struct_declaration")))
    path = out / "class-names.yml"
    path.write_text(rule, encoding="utf-8")
    return path


_WARNING = re.compile(r"^(?P<file>.+?)\((?P<line>\d+),\d+\): (?:warning|error) (?P<code>[A-Z]+\d+): (?P<msg>.*?) \[")


def build_files(preset: dict, project: Path, out: Path) -> dict[str, str]:
    """Files for the type-aware build, kept in the state dir: the project is never edited. Our props import the project's own
    Directory.Build.props first, then add the banned-symbols analyzer; the targets file drops the project's old obj/bin from compilation."""
    symbols = out / "BannedSymbols.txt"
    symbols.write_text("".join(f"{sym};{why}\n" for sym, why in preset["rules"]["banned_symbols"]), encoding="utf-8")
    props = out.resolve() / "socratex.props"
    props.write_text('<Project>\n  <Import Project="$(SocratexProjectProps)" Condition="\'$(SocratexProjectProps)\' != \'\' And Exists(\'$(SocratexProjectProps)\')" />\n'
                     f'  <ItemGroup>\n    <Compile Remove="obj/**;bin/**" />\n    <PackageReference Include="{preset["tools"]["analyzer_package"]}" Version="*" PrivateAssets="all" />\n'
                     '    <AdditionalFiles Include="$(SocratexDir)BannedSymbols.txt" />\n  </ItemGroup>\n</Project>\n', encoding="utf-8")
    targets = out.resolve() / "socratex.targets"
    targets.write_text('<Project>\n  <ItemGroup>\n    <Compile Remove="$(MSBuildProjectDirectory)/obj/**;$(MSBuildProjectDirectory)/bin/**" />\n  </ItemGroup>\n</Project>\n', encoding="utf-8")
    return {"props": str(props), "targets": str(targets), "dir": str(out.resolve()) + "/"}


def build_command(csproj: Path, project: Path, files: dict[str, str], out: Path) -> list[str]:
    build = (out / "build" / csproj.stem).resolve()
    return ["dotnet", "build", str(csproj), f"-p:DirectoryBuildPropsPath={files['props']}", f"-p:DirectoryBuildTargetsPath={files['targets']}",
            f"-p:SocratexDir={files['dir']}", f"-p:SocratexProjectProps={project / 'Directory.Build.props'}",
            f"-p:BaseIntermediateOutputPath={build}/obj/", f"-p:MSBuildProjectExtensionsPath={build}/obj/", f"-p:BaseOutputPath={build}/bin/",
            "-nologo", "-v", "q"]


def run_step(preset: dict, project: Path, step: dict, out: Path, with_types: bool = True) -> list[dict] | None:
    if step["tool"] != "dotnet-build":
        return None
    files = build_files(preset, project, out)
    shutil.rmtree(out / "build", ignore_errors=True)  # stale redirected obj/bin makes duplicate-attribute errors
    found, seen = [], set()
    for root in pure_roots(preset, project):
        for csproj in sorted((project / root).glob("*.csproj")):
            if "Microsoft.NET.Test.Sdk" in csproj.read_text(encoding="utf-8", errors="replace"):
                continue  # test projects reference the library; a shared redirected obj dir breaks that build (not solved)
            proc = subprocess.run(build_command(csproj, project, files, out), cwd=project, capture_output=True, text=True)
            for line in (proc.stdout + proc.stderr).splitlines():
                hit = _WARNING.match(line.strip())
                if hit and hit["code"].startswith("RS0030") and (hit["file"], hit["line"]) not in seen:
                    seen.add((hit["file"], hit["line"]))
                    found.append({"tool": "dotnet-build", "module": "style.clock-and-money", "file": hit["file"], "line": hit["line"], "message": hit["msg"]})
            if proc.returncode:
                found.append({"tool": "dotnet-build", "message": f"{csproj.name}: build failed: {(proc.stdout + proc.stderr).strip()[-300:]}"})
    return found


def find_solution(project: Path) -> Path | None:
    return next(iter(sorted(project.glob("*.sln"))), None)


def fix(preset: dict, project: Path, files: list[str], disable: list[str] | None = None) -> list[str]:
    off = set(disable or [])
    cs_files = [f for f in files if f.endswith(".cs")]
    if not cs_files:
        return ["no C# files to fix"]
    report = ["socratex-style: disabled" if "socratex-style" in off else
              "socratex-style: not available for csharp-unity yet (dotnet format cannot take our rules from outside the project)"]
    if "project-style" in off:
        report.append("project-style: disabled")
        return report
    solution = find_solution(project)
    if not solution:
        return report + ["project-style: no solution file, skipped"]
    proc = subprocess.run(["dotnet", "format", str(solution), "--no-restore", "--include", *cs_files],
                          cwd=project, capture_output=True, text=True)
    return report + [f"project-style (dotnet format): exit {proc.returncode}" + (f" {(proc.stdout + proc.stderr).strip()[-300:]}" if proc.returncode else "")]


def test_command(project: Path) -> list[str] | None:
    solution = find_solution(project)
    return ["dotnet", "test", str(solution), "--nologo"] if solution else None


def hook_script(sox_path: str, project: Path) -> str:
    return ("#!/bin/sh\n# pre-commit: fixers on staged C# files, then re-stage them. Checkers and tests are run by the AI.\n"
            "files=$(git diff --cached --name-only --diff-filter=ACM -- '*.cs')\n[ -z \"$files\" ] && exit 0\n"
            f"python3 {sox_path} standards fix --project \"$(git rev-parse --show-toplevel)\" $files || exit 1\n"
            "git add $files\n")


def rename(project: Path, map_file: Path, write: bool) -> list[str]:
    return ["rename: no automatic tool for csharp-unity yet (use the IDE refactoring, then the move script)"]
