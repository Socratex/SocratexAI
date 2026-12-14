"""Runner of the `csharp-unity` preset: the dotnet-specific parts of the three automatic layers.

Language-neutral work (ast-grep, filters, step order) lives in standards_pipeline.py and standards_run.py."""

from __future__ import annotations

import json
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


_SKIP = {"obj", "bin", "Library", "Temp", "Packages", "Builds", "node_modules"}


def _walk(project: Path, pattern: str) -> list[Path]:
    return [p for p in sorted(project.rglob(pattern)) if not _SKIP & set(p.relative_to(project).parts[:-1])]


def _asmdefs(project: Path) -> dict[str, dict]:
    """Every asmdef by name: {name, file, refs [names], editor (editor-only), no_engine}. GUID references are resolved via the .meta files."""
    by_guid, found = {}, {}
    for path in _walk(project, "*.asmdef"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        meta = path.with_name(path.name + ".meta")
        guid = re.search(r"^guid:\s*(\w+)", meta.read_text(encoding="utf-8"), re.M) if meta.is_file() else None
        found[data["name"]] = {"name": data["name"], "file": str(path), "refs": data.get("references", []),
                               "editor": data.get("includePlatforms") == ["Editor"], "no_engine": bool(data.get("noEngineReferences"))}
        if guid:
            by_guid[guid.group(1)] = data["name"]
    for item in found.values():
        item["refs"] = [by_guid.get(ref[5:], ref) if ref.startswith("GUID:") else ref for ref in item["refs"]]
    return found


def assembly_direction(preset: dict, project: Path) -> list[dict]:
    """References go one way: engine -> pure library, never back. Read from .csproj and .asmdef files; nothing is built."""
    engine = preset["layout"]["engine_dir"]
    module = "architecture.layers"
    found = []

    def hit(file: str, message: str) -> None:
        found.append({"tool": "assembly-files", "module": module, "file": file, "line": "", "message": message})

    engine_projects = {p.resolve() for p in (project / engine).rglob("*.csproj") if not _SKIP & set(p.relative_to(project).parts[:-1])}
    for csproj in (p for p in _walk(project, "*.csproj") if p.resolve() not in engine_projects and engine not in p.relative_to(project).parts):
        text = csproj.read_text(encoding="utf-8", errors="replace")
        for ref in re.findall(r'<ProjectReference\s+Include="([^"]+)"', text):
            target = (csproj.parent / ref.replace("\\", "/")).resolve()
            if target in engine_projects or engine in target.relative_to(project.resolve()).parts[:1]:
                hit(str(csproj), f"pure library references an engine project: {ref}")
        for ref in re.findall(r'<Reference\s+Include="(Unity(?:Engine|Editor)[^"]*)"', text):
            hit(str(csproj), f"pure library references the engine assembly {ref}")
    asm = _asmdefs(project)
    for item in asm.values():
        for ref in item["refs"]:
            other = asm.get(ref)
            if not other:
                continue
            if other["editor"] and not item["editor"]:
                hit(item["file"], f"runtime assembly {item['name']} references editor-only assembly {ref}")
            if item["no_engine"] and not other["no_engine"]:
                hit(item["file"], f"engine-free assembly {item['name']} references engine assembly {ref}")
    return found


def run_step(preset: dict, project: Path, step: dict, out: Path, with_types: bool = True) -> list[dict] | None:
    if step["tool"] == "assembly-files":
        return assembly_direction(preset, project)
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


def editorconfig_text(preset: dict) -> str:
    cfg = dict(preset["style_editorconfig"])
    lines = [f"root = {str(cfg.pop('root')).lower()}", ""]
    for section, options in cfg.items():
        lines += [section] + [f"{key} = {value}" for key, value in options.items()] + [""]
    return "\n".join(lines)


def solution_dirs(project: Path, solution: Path, engine: str) -> list[Path]:
    """Directories of the solution's projects (outside the engine folder), relative to the project."""
    dirs = set()
    for ref in re.findall(r'"([^"]+\.csproj)"', solution.read_text(encoding="utf-8", errors="replace")):
        rel = Path(ref.replace("\\", "/")).parent
        if engine not in rel.parts:
            dirs.add(rel)
    return sorted(dirs)


def make_mirror(preset: dict, project: Path, solution: Path, dirs: list[Path], out: Path) -> Path:
    """Copy of the solution without any .editorconfig, plus ours at the root. The project is never written here."""
    mirror = out.resolve() / "mirror"
    shutil.rmtree(mirror, ignore_errors=True)
    mirror.mkdir(parents=True)
    ignore = shutil.ignore_patterns("bin", "obj", ".git", "Library", "state", ".editorconfig")
    for rel in dirs:
        shutil.copytree(project / rel, mirror / rel, ignore=ignore, dirs_exist_ok=True)
    for name in (solution.name, "Directory.Build.props", "Directory.Build.targets", "Directory.Packages.props", "global.json", "nuget.config", "NuGet.Config"):
        if (project / name).is_file():
            shutil.copy2(project / name, mirror / name)
    (mirror / ".editorconfig").write_text(editorconfig_text(preset), encoding="utf-8")
    return mirror


def fix(preset: dict, project: Path, files: list[str], disable: list[str] | None = None) -> list[str]:
    off = set(disable or [])
    cs_files = [f for f in files if f.endswith(".cs")]
    if not cs_files:
        return ["no C# files to fix"]
    solution = find_solution(project)
    report = []
    if "socratex-style" in off:
        report.append("socratex-style: disabled")
    elif not solution:
        report.append("socratex-style: no solution file (engine-generated projects), skipped")
    else:
        report.append(_socratex_style(preset, project, solution, cs_files))
    if "project-style" in off:
        report.append("project-style: disabled")
        return report
    if not solution:
        return report + ["project-style: no solution file, skipped"]
    proc = subprocess.run(["dotnet", "format", str(solution), "--no-restore", "--include", *cs_files],
                          cwd=project, capture_output=True, text=True)
    return report + [f"project-style (dotnet format): exit {proc.returncode}" + (f" {(proc.stdout + proc.stderr).strip()[-300:]}" if proc.returncode else "")]


def _socratex_style(preset: dict, project: Path, solution: Path, cs_files: list[str]) -> str:
    dirs = solution_dirs(project, solution, preset["layout"]["engine_dir"])
    inside = [f for f in cs_files if any(Path(f).is_relative_to(d) for d in dirs)]
    if not inside:
        return "socratex-style: none of the files belongs to a solution project, skipped"
    out = standards_run._out_dir(project)
    mirror = make_mirror(preset, project, solution, dirs, out)
    base = ["dotnet", "format"]
    errors = []
    for sub, extra in (("whitespace", []), ("style", ["--severity", "info", "--diagnostics", *preset["style_diagnostics"]])):
        proc = subprocess.run(base + [sub, str(mirror / solution.name), *extra, "--include", *inside], cwd=mirror, capture_output=True, text=True)
        if proc.returncode:
            errors.append(f"{sub}: exit {proc.returncode} {(proc.stdout + proc.stderr).strip()[-200:]}")
    changed = 0
    for rel in inside:
        new, old = (mirror / rel), (project / rel)
        if new.is_file() and old.is_file() and new.read_bytes() != old.read_bytes():
            old.write_bytes(new.read_bytes())
            changed += 1
    return f"socratex-style (mirror): {changed} file(s) changed" + ("; " + "; ".join(errors) if errors else "")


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
