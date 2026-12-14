"""Resolve which SocratexArchitecture / SocratexCodeStyle modules a project uses (`sox standards`).

Registry: modules/standards/registry.json. Selection: `code_standard` in the merged config layers.
`preset` names the language preset (modules/standards/presets/<name>.json): PHP is one, others (C# / Unity, ...) are added the same way.
Per standard (`architecture`, `style`): use all | none, `except` (all minus ids) or `only` (none plus ids).
Modules marked `opt_in` are left out of `use: all`; `also` (with use all) switches them on.
Short ids in the config (`import-rules`) or full ids (`architecture.import-rules`) both work.
Dependencies are pulled in, conflicts are errors."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "modules" / "standards" / "registry.json"


class StandardsError(Exception):
    pass


def load_registry(root: Path | None = None) -> dict:
    path = (root or ROOT) / "modules" / "standards" / "registry.json"
    try:
        reg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StandardsError(f"{path}: cannot read registry: {exc}") from exc
    ids = [m["id"] for m in reg["modules"]]
    if len(ids) != len(set(ids)):
        raise StandardsError(f"{path}: duplicate module ids")
    known = set(ids)
    for mod in reg["modules"]:
        for field in ("depends_on", "conflicts_with"):
            bad = [i for i in mod[field] if i not in known]
            if bad:
                raise StandardsError(f"{path}: {mod['id']} {field} names unknown module(s) {bad}")
        if mod["id"].split(".")[0] not in reg["standards"]:
            raise StandardsError(f"{path}: {mod['id']} has no standard in `standards`")
    return reg


def load_preset(name: str, root: Path | None = None) -> dict:
    """A language preset (modules/standards/presets/<name>.json): role words, framework suffixes, analyser tools."""
    path = (root or ROOT) / "modules" / "standards" / "presets" / f"{name}.json"
    try:
        preset = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StandardsError(f"unknown language preset '{name}' ({path}): {exc}") from exc
    if preset.get("schema") != "socratex-language-preset/v1" or preset.get("name") != name:
        raise StandardsError(f"{path}: not a socratex-language-preset/v1 file named '{name}'")
    return preset


def _full(standard: str, name: str, known: set[str]) -> str:
    full = name if "." in name else f"{standard}.{name}"
    if full not in known:
        raise StandardsError(f"unknown module id '{name}' for standard '{standard}'")
    if full.split(".")[0] != standard:
        raise StandardsError(f"module '{full}' listed under '{standard}'")
    return full


def resolve(selection: dict | None, root: Path | None = None) -> dict:
    """Return {enabled: [ids], added: {id: [pulled in by]}, conflicts: [..], overrides: {..}}. Raises StandardsError on bad input."""
    reg = load_registry(root)
    by_id = {m["id"]: m for m in reg["modules"]}
    known = set(by_id)
    selection = selection or {}
    enabled: set[str] = set()
    for standard in reg["standards"]:
        block = selection.get(standard)
        if not block:
            continue
        use = block.get("use", "none")
        mine = {i for i in known if i.startswith(standard + ".")}
        opt_in = {i for i in mine if by_id[i].get("opt_in")}
        if "only" in block and "except" in block:
            raise StandardsError(f"{standard}: `only` and `except` cannot be combined")
        if use == "all":
            if "only" in block:
                raise StandardsError(f"{standard}: `only` goes with use none")
            enabled |= mine - opt_in - {_full(standard, n, known) for n in block.get("except", [])}
            enabled |= {_full(standard, n, known) for n in block.get("also", [])}
        else:
            if "except" in block:
                raise StandardsError(f"{standard}: `except` goes with use all")
            enabled |= {_full(standard, n, known) for n in block.get("only", [])}
    added: dict[str, list[str]] = {}
    queue = list(enabled)
    while queue:
        mod = queue.pop()
        for dep in by_id[mod]["depends_on"]:
            if dep not in enabled:
                enabled.add(dep)
                queue.append(dep)
            if dep not in selected_roots(selection, dep, known, by_id):
                added.setdefault(dep, []).append(mod)
    conflicts = sorted({tuple(sorted((a, b))) for a in enabled for b in by_id[a]["conflicts_with"] if b in enabled})
    order = [m["id"] for m in reg["modules"] if m["id"] in enabled]
    preset = selection.get("preset")
    if preset:
        load_preset(preset, root)
    return {"preset": preset, "enabled": order, "added": {k: sorted(v) for k, v in added.items()},
            "conflicts": [list(c) for c in conflicts], "overrides": selection.get("overrides", {})}


def selected_roots(selection: dict, dep: str, known: set[str], by_id: dict) -> set[str]:
    """Modules the owner selected directly (not pulled in): used to report only real additions."""
    standard = dep.split(".")[0]
    block = selection.get(standard) or {}
    if block.get("use") == "all":
        mine = {i for i in known if i.startswith(standard + ".") and not by_id[i].get("opt_in")}
        return (mine - {_full(standard, n, known) for n in block.get("except", [])}) | {_full(standard, n, known) for n in block.get("also", [])}
    return {_full(standard, n, known) for n in block.get("only", [])}


def show_lines(selection: dict | None, root: Path | None = None) -> list[str]:
    result = resolve(selection, root)
    by_id = {m["id"]: m for m in load_registry(root)["modules"]}
    lines = [f"Language preset: {result['preset'] or 'none (rules only)'}"]
    lines += [f"Enabled modules ({len(result['enabled'])}):"]
    for mod in result["enabled"]:
        note = f"  (pulled in by {', '.join(result['added'][mod])})" if mod in result["added"] else ""
        lines.append(f"  {mod}  [{by_id[mod]['checkable']}]{note}")
    for a, b in result["conflicts"]:
        lines.append(f"  CONFLICT: {a} and {b} cannot both be on (drop one)")
    for key, item in result["overrides"].items():
        lines.append(f"  override {key} = {json.dumps(item['value'])}  why: {item['why']}")
    if not result["enabled"] and not result["preset"]:
        lines = ["No standards enabled (no `code_standard` in the project config)."]
    return lines


def context_lines(selection: dict | None, root: Path | None = None) -> list[str]:
    """Lines for `sox context`: which modules of the rule documents apply, and which sections to skip."""
    if not selection:
        return []
    result = resolve(selection, root)
    reg = load_registry(root)
    on = set(result["enabled"])
    off = [m for m in reg["modules"] if m["id"] not in on and m["id"].split(".")[0] in selection]
    lines = ["Code standard modules ON: " + ", ".join(result["enabled"])]
    if off:
        lines.append("Code standard modules OFF (skip these sections of the rule documents): "
                     + "; ".join(f"{m['id']} ({m['heading']})" for m in off))
    return lines


def bare_role_words(preset: dict, root: Path | None = None) -> list[str]:
    """Role words that must never be a whole class name: registry lists plus the preset's own (`rules.class_names`)."""
    naming = load_registry(root)["naming"]
    words: set[str] = set()
    for ref in preset["rules"]["class_names"]["bare_role_words_from"]:
        if ref.startswith("naming."):
            words |= set(naming[ref.split(".", 1)[1]])
        else:
            node = preset
            for key in ref.split("."):
                node = node[key]
            words |= set(node)
    return sorted(words)
