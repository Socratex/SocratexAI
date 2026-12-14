"""Run the three automatic layers of a standards preset against a project (`sox standards check|fix|test|hook`).

fixers   : change files in place (style fixer, ast-grep rewrites, Rector with a rename map); meant for a pre-commit hook.
checkers : read-only; print findings the AI then fixes (deptrac layers, ast-grep banned names, the project's phpstan).
tests    : the project's own tests; failures go to the AI.
Generated configs live in state/standards/<project>/ (never inside the project). Tools come from the preset's install dir."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import standards

ROOT = Path(__file__).resolve().parents[1]


def _out_dir(project: Path) -> Path:
    path = ROOT / "state" / "standards" / project.name
    path.mkdir(parents=True, exist_ok=True)
    return path


def _tool(preset: dict, name: str, project: Path) -> list[str] | None:
    """Project's own binary first (Larastan, Pint need its vendor), then the shared install dir."""
    if name in preset["tools"].get("prefer_project_binary", []) and (project / "vendor" / "bin" / name).is_file():
        return ["php", str(project / "vendor" / "bin" / name)]
    shared = ROOT / preset["tools"]["install_dir"] / "vendor" / "bin" / name
    return ["php", str(shared)] if shared.is_file() else None


def deptrac_config(preset: dict, project: Path) -> str:
    lay = preset["layout"]
    ctx = "(" + "|".join(lay["context_roots"]) + ")"
    root = lay["source_root"]
    rules = {"Domain": ["Common"], "Application": ["Domain", "View", "Common"], "Infrastructure": ["Domain", "Common"],
             "View": ["Application", "Domain", "Common"], "Common": []}
    lines = ["deptrac:", "  paths:", f"    - {project / root}", "  layers:"]
    for layer, folder in lay["layer_dirs"].items():
        lines += [f"    - name: {layer}", "      collectors:", f"        - {{type: directory, value: '{root}/{ctx}/{folder}/.*'}}"]
    lines += ["    - name: Common", "      collectors:", f"        - {{type: directory, value: '{root}/{lay['common_dir']}/.*'}}", "  ruleset:"]
    lines += [f"    {k}: [{', '.join(v)}]" for k, v in rules.items()]
    return "\n".join(lines) + "\n"


def _drop(preset: dict, finding: dict, filters: list[str]) -> bool:
    for name in filters:
        spec = preset["filters"][name]
        if "drop_if_source_line_contains" in spec and finding.get("source"):
            if any(s in finding["source"] for s in spec["drop_if_source_line_contains"]):
                return True
        cond = spec.get("drop_if")
        if cond and finding.get("method") in cond["method"]:
            if any(finding.get("class", "").endswith(s) for s in cond["class_suffix"]):
                return True
            if any(s in finding.get("source", "") for s in cond.get("source_contains", [])):
                return True
    return False


def _source_line(path: str, line: int) -> str:
    try:
        return Path(path).read_text(encoding="utf-8").split("\n")[line - 1]
    except (OSError, IndexError):
        return ""


def run_deptrac(preset: dict, project: Path, out: Path, filters: list[str]) -> list[dict]:
    tool = _tool(preset, "deptrac", project)
    if not tool:
        return [{"tool": "deptrac", "message": "not installed (state/tools/php)"}]
    config = out / "deptrac.yaml"
    config.write_text(deptrac_config(preset, project), encoding="utf-8")
    report = out / "deptrac.json"
    subprocess.run(tool + ["analyse", f"--config-file={config}", "--no-progress", "--formatter=json", f"--output={report}"],
                   cwd=project, capture_output=True, text=True)
    found = []
    for file, info in json.loads(report.read_text(encoding="utf-8")).get("files", {}).items():
        for msg in info["messages"]:
            item = {"tool": "deptrac", "module": "architecture.import-rules", "file": file, "line": msg["line"],
                    "message": msg["message"], "source": _source_line(file, msg["line"])}
            if not _drop(preset, item, filters):
                found.append(item)
    return found


def run_ast_grep(preset: dict, project: Path, rules: str, filters: list[str]) -> list[dict]:
    if not shutil.which("ast-grep"):
        return [{"tool": "ast-grep", "message": "not installed"}]
    rule = ROOT / "modules" / "standards" / rules
    proc = subprocess.run(["ast-grep", "scan", "--rule", str(rule), preset["layout"]["source_root"], "--json=stream"],
                          cwd=project, capture_output=True, text=True)
    found = []
    for raw in proc.stdout.splitlines():
        if not raw.startswith("{"):
            continue
        hit = json.loads(raw)
        text = hit["text"]
        method = re.search(r"function\s+(\w+)", text)
        path = project / hit["file"]
        klass = re.search(r"^\s*(?:final\s+|abstract\s+)*class\s+(\w+)", path.read_text(encoding="utf-8"), re.M)
        item = {"tool": "ast-grep", "module": "style.method-verbs", "file": str(path), "line": hit["range"]["start"]["line"] + 1,
                "message": hit.get("message") or "banned method name", "method": method.group(1) if method else "",
                "class": klass.group(1) if klass else "",
                "source": _source_line(str(path), hit["range"]["start"]["line"] + 1)}
        if not _drop(preset, item, filters):
            found.append(item)
    return found


def run_phpstan(preset: dict, project: Path) -> list[dict]:
    tool = _tool(preset, "phpstan", project)
    if not tool or not any((project / n).is_file() for n in ("phpstan.neon", "phpstan.neon.dist")):
        return []
    proc = subprocess.run(tool + ["analyse", "--no-progress", "--error-format=json", "--memory-limit=1G"],
                          cwd=project, capture_output=True, text=True)
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        return [{"tool": "phpstan", "message": (proc.stdout + proc.stderr)[-300:]}]
    return [{"tool": "phpstan", "file": f, "line": m["line"], "message": m["message"]}
            for f, info in data.get("files", {}).items() for m in info["messages"]]


def check(project: Path, selection: dict | None, with_phpstan: bool = True) -> list[dict]:
    result = standards.resolve(selection)
    preset = standards.load_preset(result["preset"] or "php")
    enabled = set(result["enabled"])
    out = _out_dir(project)
    found: list[dict] = []
    for step in preset["pipeline"]["checkers"]["steps"]:
        if step["modules"] and not enabled & set(step["modules"]):
            continue
        if step["tool"] == "deptrac":
            found += run_deptrac(preset, project, out, step.get("filters", []))
        elif step["tool"] == "ast-grep":
            found += run_ast_grep(preset, project, step["rules"], step.get("filters", []))
        elif step["tool"] == "phpstan" and with_phpstan:
            found += run_phpstan(preset, project)
    (out / "findings.json").write_text(json.dumps(found, indent=2), encoding="utf-8")
    return found


def fix(project: Path, files: list[str]) -> list[str]:
    """Style fixer on the given files (project Pint first, else PHP-CS-Fixer); writes in place."""
    preset = standards.load_preset("php")
    php_files = [f for f in files if f.endswith(".php")]
    if not php_files:
        return ["no PHP files to fix"]
    pint = project / "vendor" / "bin" / "pint"
    if pint.is_file():
        cmd = ["php", str(pint)] + php_files
        name = "pint"
    else:
        tool = _tool(preset, "php-cs-fixer", project)
        if not tool:
            return ["no style fixer installed"]
        config = _out_dir(project) / "php-cs-fixer.php"
        config.write_text("<?php\nreturn (new PhpCsFixer\\Config())->setRules(['@PSR12' => true, 'no_unused_imports' => true, 'ordered_imports' => true])->setRiskyAllowed(false);\n", encoding="utf-8")
        cmd = tool + ["fix", f"--config={config}", "--using-cache=no"] + php_files
        name = "php-cs-fixer"
    proc = subprocess.run(cmd, cwd=project, capture_output=True, text=True)
    return [f"{name}: exit {proc.returncode}", (proc.stdout + proc.stderr).strip()[-400:]]


def test_command(project: Path) -> list[str] | None:
    if (project / "artisan").is_file():
        return ["php", "artisan", "test"]
    if (project / "vendor" / "bin" / "phpunit").is_file():
        return ["php", "vendor/bin/phpunit"]
    return None


def hook_script(sox_path: str, project: Path) -> str:
    return ("#!/bin/sh\n# pre-commit: fixers on staged PHP files, then re-stage them. Checkers and tests are run by the AI.\n"
            f"files=$(git diff --cached --name-only --diff-filter=ACM -- '*.php')\n[ -z \"$files\" ] && exit 0\n"
            f"python3 {sox_path} standards fix --project \"$(git rev-parse --show-toplevel)\" $files || exit 1\n"
            "git add $files\n")
