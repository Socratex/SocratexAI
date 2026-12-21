"""Language-neutral entry of `sox standards check|fix|test|hook|rename`: picks the runner by `preset.runner`.

A preset names its runner (`php` -> standards_run.py, `dotnet` -> standards_dotnet.py). The pipeline order, step switches
(`code_standard.disable`), module gating and the ast-grep steps are the same for every language."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import standards
import standards_run

RUNNERS = {"php": "standards_run", "dotnet": "standards_dotnet"}


def _preset(selection: dict | None) -> dict:
    name = (selection or {}).get("preset")
    if not name:
        raise standards.StandardsError("no language preset: set code_standard.preset (for example \"php\" or \"csharp-unity\")")
    return standards.load_preset(name)


def runner(preset: dict):
    try:
        return importlib.import_module(RUNNERS[preset["runner"]])
    except KeyError as exc:
        raise standards.StandardsError(f"preset '{preset['name']}': unknown runner '{preset.get('runner')}'") from exc


def check(project: Path, selection: dict | None, with_types: bool = True, on_request: bool = False) -> list[dict]:
    preset = _preset(selection)
    mod = runner(preset)
    result = standards.resolve(selection)
    enabled = set(result["enabled"])
    off = set((selection or {}).get("disable", []))
    out = standards_run._out_dir(project)
    found: list[dict] = []
    for step in preset["pipeline"]["checkers"]["steps"]:
        if step["id"] in off or (step.get("on_request") and not on_request) or (step["modules"] and not enabled & set(step["modules"])):
            continue
        if step["tool"] == "ast-grep":
            rules, roots = step.get("rules"), None
            if step.get("kind") == "class-names":
                rules = str(mod.class_names_rule(preset, out)) if hasattr(mod, "class_names_rule") else None
            if step.get("roots_from") == "pure_roots":
                roots = mod.pure_roots(preset, project)
                if not roots:
                    continue
            if rules is None:
                found.append({"tool": "ast-grep", "message": f"step {step['id']}: this runner has no rule for it"})
                continue
            found += standards_run.run_ast_grep(preset, project, rules, step.get("filters", []), step.get("module", "style.method-verbs"), roots)
            continue
        got = mod.run_step(preset, project, step, out, with_types)
        if got is None:
            found.append({"tool": step["tool"], "message": f"step {step['id']}: no implementation in runner '{preset['runner']}'"})
        else:
            found += got
    (out / "findings.json").write_text(json.dumps(found, indent=2), encoding="utf-8")
    return found


def fix(project: Path, selection: dict | None, files: list[str]) -> list[str]:
    preset = _preset(selection)
    return runner(preset).fix(preset, project, files, (selection or {}).get("disable"))


def test_command(project: Path, selection: dict | None) -> list[str] | None:
    return runner(_preset(selection)).test_command(project)


def hook_script(sox_path: str, project: Path, selection: dict | None) -> str:
    return runner(_preset(selection)).hook_script(sox_path, project)


def rename(project: Path, selection: dict | None, map_file: Path, write: bool) -> list[str]:
    return runner(_preset(selection)).rename(project, map_file, write)
