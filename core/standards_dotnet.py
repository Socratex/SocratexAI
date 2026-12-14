"""Runner of the `csharp-unity` preset: the dotnet-specific parts of the three automatic layers.

Language-neutral work (ast-grep, filters, step order) lives in standards_pipeline.py and standards_run.py."""

from __future__ import annotations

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


def run_step(preset: dict, project: Path, step: dict, out: Path, with_types: bool = True) -> list[dict] | None:
    return None  # every csharp-unity checker is an ast-grep step; dispatched by standards_pipeline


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
