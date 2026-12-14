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


def _psr4_namespace(project: Path, source_root: str) -> str:
    try:
        psr4 = json.loads((project / "composer.json").read_text(encoding="utf-8"))["autoload"]["psr-4"]
    except (OSError, ValueError, KeyError):
        return "App\\"
    return next((ns for ns, path in psr4.items() if path.rstrip("/") == source_root), "App\\")


def _bare_roles(preset: dict) -> list[str]:
    words = set()
    for ref in preset["rules"]["class_names"]["bare_role_words_from"]:
        if ref.startswith("naming."):
            words |= set(standards.load_registry()["naming"][ref.split(".", 1)[1]])
        else:
            node = preset
            for key in ref.split("."):
                node = node[key]
            words |= set(node)
    return sorted(words)


def arkitect_config(preset: dict, project: Path, kind: str = "suffix-layer") -> str:
    """PHPArkitect rules from the preset. suffix-layer: a role suffix must sit in its layer. class-names: no bare role word, no stand-in family."""
    lay = preset["layout"]
    base = _psr4_namespace(project, lay["source_root"])
    lines = ["<?php", "declare(strict_types=1);", "use Arkitect\\ClassSet;", "use Arkitect\\CLI\\Config;",
             "use Arkitect\\Expression\\ForClasses\\HaveNameMatching;", "use Arkitect\\Expression\\ForClasses\\NotResideInTheseNamespaces;",
             "use Arkitect\\Expression\\ForClasses\\ResideInOneOfTheseNamespaces;",
             "use Arkitect\\Rules\\Rule;", "return static function (Config $config): void {",
             f"    $classSet = ClassSet::fromDir('{project / lay['source_root']}');", "    $rules = [];"]
    if kind == "class-names":
        cfg = preset["rules"]["class_names"]
        lines.insert(4, "use Arkitect\\Expression\\ForClasses\\NotHaveNameMatching;")
        for word in _bare_roles(preset):
            lines.append(f"    $rules[] = Rule::allClasses()->that(new HaveNameMatching('{word}'))->should(new NotHaveNameMatching('{word}'))"
                         f"->because('bare role word: name the noun and the role (path independence)');")
        for prefix in cfg["banned_prefixes"]:
            lines.append(f"    $rules[] = Rule::allClasses()->that(new HaveNameMatching('{prefix}*'))->should(new NotHaveNameMatching('{prefix}*'))"
                         f"->because('stand-in family: build the real boundary');")
        lines += ["    $config->add($classSet, ...$rules);", "};"]
        return "\n".join(lines) + "\n"
    for layer, suffixes in preset["rules"]["suffix_layer"].items():
        folder = lay["layer_dirs"][layer]
        spaces = []
        for root in lay["context_roots"]:
            spaces.append("'" + base + root.replace("[^/]+", "*").replace("/", "\\") + "\\" + folder + "*'")
        for suffix in suffixes:
            lines.append(f"    $rules[] = Rule::allClasses()->that(new HaveNameMatching('*{suffix}'))"
                         f"->andThat(new NotResideInTheseNamespaces('{base}{lay['common_dir']}*'))"
                         f"->should(new ResideInOneOfTheseNamespaces({', '.join(spaces)}))"
                         f"->because('a {suffix} belongs to the {layer} layer');")
    lines += ["    $config->add($classSet, ...$rules);", "};"]
    return "\n".join(lines) + "\n"


def run_arkitect(preset: dict, project: Path, out: Path, kind: str = "suffix-layer", module: str = "architecture.layers") -> list[dict]:
    tool = _tool(preset, "phparkitect", project)
    if not tool:
        return [{"tool": "phparkitect", "message": "not installed (state/tools/php)"}]
    config = out / f"phparkitect-{kind}.php"
    config.write_text(arkitect_config(preset, project, kind), encoding="utf-8")
    proc = subprocess.run(tool + ["check", f"--config={config}", "--format=json"],
                          cwd=project, capture_output=True, text=True)
    try:
        data = json.loads(proc.stdout[proc.stdout.index("{"):])
    except ValueError:
        return [] if proc.returncode == 0 else [{"tool": "phparkitect", "message": (proc.stdout + proc.stderr)[-300:]}]
    return [{"tool": "phparkitect", "module": module, "file": "", "line": "",
             "message": f"{fqcn}: {item['error']}"} for fqcn, items in (data.get("details") or {}).items() for item in items]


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
    files = json.loads(report.read_text(encoding="utf-8")).get("files") or {}   # an empty PHP array is a JSON list
    for file, info in files.items():
        for msg in info["messages"]:
            item = {"tool": "deptrac", "module": "architecture.import-rules", "file": file, "line": msg["line"],
                    "message": msg["message"], "source": _source_line(file, msg["line"])}
            if not _drop(preset, item, filters):
                found.append(item)
    return found


def run_ast_grep(preset: dict, project: Path, rules: str, filters: list[str], module: str = "style.method-verbs") -> list[dict]:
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
        item = {"tool": "ast-grep", "module": module, "file": str(path), "line": hit["range"]["start"]["line"] + 1,
                "message": hit.get("message") or "banned name", "method": method.group(1) if method else "",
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
    off = set((selection or {}).get("disable", []))
    found: list[dict] = []
    for step in preset["pipeline"]["checkers"]["steps"]:
        if step["id"] in off or (step["modules"] and not enabled & set(step["modules"])):
            continue
        if step["tool"] == "deptrac":
            found += run_deptrac(preset, project, out, step.get("filters", []))
        elif step["tool"] == "phparkitect":
            found += run_arkitect(preset, project, out, step.get("kind", "suffix-layer"), step["modules"][0])
        elif step["tool"] == "ast-grep":
            found += run_ast_grep(preset, project, step["rules"], step.get("filters", []), step.get("module", "style.method-verbs"))
        elif step["tool"] == "phpstan" and with_phpstan:
            found += run_phpstan(preset, project)
    (out / "findings.json").write_text(json.dumps(found, indent=2), encoding="utf-8")
    return found


def _run_fixer(cmd: list[str], project: Path, name: str) -> str:
    proc = subprocess.run(cmd, cwd=project, capture_output=True, text=True)
    return f"{name}: exit {proc.returncode}" + ("" if proc.returncode == 0 else "\n" + (proc.stdout + proc.stderr).strip()[-300:])


def fix(project: Path, files: list[str], disable: list[str] | None = None) -> list[str]:
    """Fixers in order: SocratexAI style first (our rules, our config), then the project's own fixer. Writes in place."""
    preset = standards.load_preset("php")
    off = set(disable or [])
    php_files = [f for f in files if f.endswith(".php")]
    if not php_files:
        return ["no PHP files to fix"]
    report: list[str] = []
    ours = {**preset, "tools": {**preset["tools"], "prefer_project_binary": []}}
    if "socratex-style" in off:
        report.append("socratex-style: disabled")
    else:
        tool = _tool(ours, "php-cs-fixer", project)
        if not tool:
            report.append("socratex-style: php-cs-fixer not installed")
        else:
            config = _out_dir(project) / "php-cs-fixer.php"
            rules = json.dumps(preset["style_rules"])
            config.write_text("<?php\nreturn (new PhpCsFixer\\Config())->setRules(json_decode('" + rules + "', true))->setRiskyAllowed(false);\n", encoding="utf-8")
            report.append(_run_fixer(tool + ["fix", f"--config={config}", "--using-cache=no", "--quiet"] + php_files, project, "socratex-style"))
    if "project-style" in off:
        report.append("project-style: disabled")
    elif (project / "vendor" / "bin" / "pint").is_file():
        report.append(_run_fixer(["php", str(project / "vendor" / "bin" / "pint"), "--quiet"] + php_files, project, "project-style (pint)"))
    else:
        own = next((project / n for n in (".php-cs-fixer.php", ".php-cs-fixer.dist.php") if (project / n).is_file()), None)
        tool = _tool(ours, "php-cs-fixer", project)
        if own and tool:
            report.append(_run_fixer(tool + ["fix", f"--config={own}", "--using-cache=no", "--quiet"] + php_files, project, "project-style (php-cs-fixer)"))
        else:
            report.append("project-style: project has no fixer, skipped")
    return report


def rector_config(project: Path, rename_map: dict, source_root: str) -> str:
    """Rector config from a rename map: classes {old FQCN: new FQCN}, methods [{class, old, new}]."""
    def q(text: str) -> str:
        return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"
    classes = ", ".join(f"{q(a)} => {q(b)}" for a, b in rename_map.get("classes", {}).items())
    methods = ", ".join(f"new MethodCallRename({q(m['class'])}, {q(m['old'])}, {q(m['new'])})" for m in rename_map.get("methods", []))
    return ("<?php\ndeclare(strict_types=1);\nuse Rector\\Config\\RectorConfig;\n"
            "use Rector\\Renaming\\Rector\\MethodCall\\RenameMethodRector;\n"
            "use Rector\\Renaming\\Rector\\Name\\RenameClassRector;\nuse Rector\\Renaming\\ValueObject\\MethodCallRename;\n"
            f"return RectorConfig::configure()->withPaths([{q(str(project / source_root))}])\n"
            f"    ->withConfiguredRule(RenameClassRector::class, [{classes}])\n"
            f"    ->withConfiguredRule(RenameMethodRector::class, [{methods}]);\n")


def map_from_class_map(rows: list[dict]) -> dict:
    """Rename map from a migration class map: rows {from, to} (full names), optional {class, old_method, new_method}."""
    classes, methods = {}, []
    for row in rows:
        if "from" in row and row["from"] != row.get("to"):
            classes[row["from"]] = row["to"]
        if "old_method" in row:
            methods.append({"class": row.get("to") or row["class"], "old": row["old_method"], "new": row["new_method"]})
    return {"classes": classes, "methods": methods}


def load_rename_map(path: Path) -> dict:
    """A rename map file, or a class map (a JSON list of rows, or {rows: [...]}) which is converted."""
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("rows")
    return map_from_class_map(rows) if rows is not None else data


def rename(project: Path, map_file: Path, write: bool) -> list[str]:
    preset = standards.load_preset("php")
    tool = _tool(preset, "rector", project)
    if not tool:
        return ["rector not installed (state/tools/php)"]
    config = _out_dir(project) / "rector.php"
    config.write_text(rector_config(project, load_rename_map(map_file), preset["layout"]["source_root"]), encoding="utf-8")
    cmd = tool + ["process", f"--config={config}", "--no-progress-bar", "--clear-cache"] + ([] if write else ["--dry-run"])
    proc = subprocess.run(cmd, cwd=project, capture_output=True, text=True)
    return [("written" if write else "dry-run") + f": exit {proc.returncode}", (proc.stdout + proc.stderr).strip()[-800:]]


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
