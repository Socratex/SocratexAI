"""Compiler: turns the SocratexAI layers into plain instruction files under compiled/ (see docs/specs/compiled-config/SPEC.md).

compiled/_GLOBAL/CLAUDE.md   machine-wide part: core rules, style, Claude rules, profile, enabled extensions
compiled/_CODEX/rules/       on-demand rule files of the Codex entry (~/.codex/AGENTS.md, written by `sox install`)
compiled/<key>/CLAUDE.md     project part only: preferences, group, project knowledge (no copy of _GLOBAL)
compiled/<key>/DIGEST.md     short form the SessionStart hook injects when the project part is over LIMIT chars
compiled/<dir>/manifest.json hash of all sources; an unchanged hash means nothing is written

Sources are rule atoms (core/rules.py): a Markdown file with `<!-- rule: group.name -->` markers yields one item per rule
(`file` is `<path>#<id>`, `source` the path); a file without markers stays one whole item. `rules=None` selects every rule;
a set of ids selects those (plus shared rules) and must keep every `required` rule, otherwise CompileError.

Load levels (SPEC decision 21): every rule or whole file is `always` (full text in compiled), `on-demand` (one index line in
compiled, full text in <folder>/rules/<id>.md, read when the condition holds) or `off`. Defaults rebuild 3.1: core, style,
routing and PROJECT.md always, the rest on demand; `compile.load` overrides per layer, group or id; `required` stays always.

Everything under compiled/ is derived and git-ignored. Writes go through a temp file and rename. Unregistered throwaway
projects (bare unknown key, temp or scratch folder) are written under the system temp folder instead, so compiled/ keeps no junk."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

import core
import knowledge
import manifest
import rules as rule_atoms

VERSION = 3
LIMIT = 9000                      # chars the hook may inject whole (the hook context cap is about 10,000; measured)
GLOBAL_KEY = "_GLOBAL"
CODEX_KEY = "_CODEX"
CHARS_PER_TOKEN = 4               # rough estimate; real tokenizers differ by language and content

# (path relative to the SocratexAI root, why). The order is the reading order.
GLOBAL_FILES = [
    ("core/INIT.md", "task start"),
    ("defaults/RULES.md", "core rules"),
    ("defaults/STYLE.md", "reply style"),
    ("defaults/DIRECTIVES.json", "which rule document applies to what you do"),
    ("claude/CLAUDE.md", "Claude-specific rules"),
    ("defaults/rules/SAFETY.md", "safety of configuration changes (required rule)"),
    ("local/profile.md", "owner profile (language, owner facts)"),
]
CLAUDE_ONLY_FILE = "claude/CLAUDE.md"
CODEX_FILE = ("codex/AGENTS.md", "Codex-specific rules")          # Codex reads it where Claude reads CLAUDE_ONLY_FILE
# What a session loads today before any project work: the always-imported files of ~/.claude/CLAUDE.md.
LEGACY_IMPORTS = ["core/INIT.md", "defaults/RULES.md", "defaults/STYLE.md", "claude/CLAUDE.md", "local/profile.md"]
# Rows of `sox context` that are lookup maps, not instructions: listed, never inlined.
REFERENCE_NAMES = {"INDEX.json", "project.json"}
# Layers of `sox context` that belong to _GLOBAL (the project part skips them).
GLOBAL_LAYERS = {"socratex", "global"}


class CompileError(Exception):
    """A source is missing or inconsistent; the caller falls back to `sox context`."""


def _base(root: Path | None) -> Path:
    return Path(root) if root else knowledge.ROOT


def compiled_dir(root: Path | None = None) -> Path:
    return _base(root) / "compiled"


@core.memoized
def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def _strip_frontmatter(text: str) -> str:
    return re.sub(r"\A---\n.*?\n---\n+", "", text, count=1, flags=re.S)


def _sha(text: str | None) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text is not None else "missing"


def _safe_dir_name(key: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "_", key).strip() or "project"


def _is_throwaway(repo: Path | None, root: Path | None) -> bool:
    """A project whose output nobody needs later: no folder at all, a scratch session folder, or a folder in the system temp
    folder (unless the SocratexAI root is there too, as in a test layout)."""
    if repo is None or "scratch-workspaces" in repo.parts:
        return True
    temp = Path(tempfile.gettempdir()).resolve()
    return temp in repo.parents and temp not in _base(root).resolve().parents


def project_output_dir(key: str, repo: Path | None, root: Path | None = None) -> Path:
    """Where the project part of `key` is written: compiled/<key>, or a temp folder for an unregistered throwaway project."""
    name = _safe_dir_name(key)
    if not (knowledge.projects_dir(root) / key).is_dir() and _is_throwaway(repo, root):
        return Path(tempfile.gettempdir()) / "socratex-compiled" / name
    return compiled_dir(root) / name


def _section(text: str, needle: str) -> str:
    """The block that starts at the first `## ` heading containing `needle`, up to the next `## ` heading."""
    out, on = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            if on:
                break
            on = needle.lower() in line.lower()
        if on:
            out.append(line)
    return "\n".join(out).strip()


LEVELS = ("always", "on-demand", "off")
PROJECT_ALWAYS_MAX = 3000         # chars: a PROJECT.md above this is not worth its place in every session; it goes on demand
LOAD_KEYS = ("layers", "groups", "ids")
_WHEN_BY_FILE = {"DOMAIN.md": "changing business logic or a domain term is unclear",
                 "DEVIATIONS.md": "writing or reviewing code (where this project differs from the standards)",
                 "AGENTS.md": "the work touches this repo's own rules",
                 "GROUP.md": "the work touches the shared facts of the project group",
                 "(config) extensions": "using or choosing an optional tool, extension or its slash command",
                 "(config) docs": "the task needs a project document (overview, design spec, notes)"}
_ON_DEMAND_CONFIG = {"(config) extensions", "(config) docs"}     # lists that only matter once their subject comes up


# ---------- sources ----------

def _items_for(path: str, text: str | None, why: str, layer: str | None, inline: bool, when: str = "", root: Path | None = None) -> list[dict]:
    """One item per rule for a file with markers, else one whole-file item. Selection happens later (select_items), so the
    required and uniqueness checks see every rule of every compiled file."""
    base = {"why": why, "inline": inline, **({"layer": layer} if layer else {}), **({"when": when} if when else {})}
    try:
        atoms = rule_atoms.parse_text(text)["rules"] if text and inline and path.endswith(".md") else []
    except rule_atoms.RuleError as exc:
        raise CompileError(f"{path}: {exc}") from exc
    if not atoms:
        return [{"file": path, "source": path, "text": text, **base}]
    return [{"file": f"{path}#{a['id']}", "source": path, "rule": a["id"], "group": a["group"], "required": a["required"],
             "shared": a["shared"], "atom": {**a, "source": path}, "text": a["text"], **base} for a in atoms]


def select_items(items: list[dict], selection: set[str] | None) -> list[dict]:
    """Keep whole-file items, shared rules and the rules named in `selection` (None: everything)."""
    if selection is None:
        return items
    return [i for i in items if "rule" not in i or i["shared"] or i["rule"] in selection
            or i["rule"].startswith("override.")]       # a note of the project is never filtered by the rule choice


def check_rules(selection: set[str] | None, root: Path | None, items: list[dict]) -> None:
    """One rule library for the index, the checks and the compiler: every scanned source plus the atoms of the files this
    compile actually reads (a project repo's AGENTS.md, for example). Rejects duplicate ids and orphaned references always;
    with a `selection` also an omitted required rule, an unknown id, a missing dependency or a conflict. A required rule
    in a global source that `_GLOBAL` does not include is an error too: the flag must match the compiled content."""
    base = _base(root)
    library, errors, _warnings = rule_atoms.scan(root)
    scanned = {str(p) for p in rule_atoms.source_files(root)}
    seen = {(r["source"], r["id"]) for r in library}
    for item in items:
        atom = item.get("atom")
        if atom is not None and item["source"] not in scanned and (item["source"], atom["id"]) not in seen:
            library.append({**atom, "source": item["source"]})
            seen.add((item["source"], atom["id"]))
    problems = errors + rule_atoms.validate(library)
    compiled = {str(base / rel) for rel, _ in GLOBAL_FILES}
    for rule in library:
        absolute = str(base / rule["source"]) if not Path(rule["source"]).is_absolute() else rule["source"]
        if rule["required"] and rule["source"].split("/")[0] in ("defaults", "claude", "core") and absolute not in compiled:
            problems.append(f"required rule '{rule['id']}' lives in {rule['source']}, which _GLOBAL does not include")
    if selection is not None:
        problems += rule_atoms.check_selection(library, set(selection))
    if problems:
        raise CompileError("rules: " + "; ".join(problems))


def _dropped_files(values: dict, root: Path | None) -> set[str]:
    """The machine-wide files the owner switched off as a whole (config key and install answer)."""
    dropped = set()
    if not values.get("startup", {}).get("load_rules", True):
        dropped.add("defaults/RULES.md")                 # config key startup.load_rules (transitional)
    try:
        if json.loads((_base(root) / "local" / "install.json").read_text(encoding="utf-8")).get("style", "uce") != "uce":
            dropped.add("defaults/STYLE.md")             # install answer: neutral replies
    except (OSError, ValueError):
        pass
    return dropped


@core.memoized
def global_sources(root: Path | None = None, rules: set[str] | None = None, codex: bool = False,
                   dropped: frozenset[str] | None = None) -> list[dict]:
    """[{file, source, why, text, ...}] for the machine-wide part, one item per rule; text is None for a missing file.
    Extension lines come last. `rules` selects rule ids (None: all). `codex` adds the Codex file (the Claude file stays in,
    so levels chosen for its rules still validate; leveled_codex removes it). `dropped` replaces the switched-off files."""
    base = _base(root)
    try:
        values = core.resolve(None, root)["values"]
    except core.ConfigError as exc:
        raise CompileError(f"config: {exc}") from exc
    if dropped is None:
        dropped = _dropped_files(values, root)
    files = list(GLOBAL_FILES)
    if codex:
        files.insert([rel for rel, _ in files].index(CLAUDE_ONLY_FILE) + 1, CODEX_FILE)
    items = []
    for rel, why in files:
        if rel not in dropped:
            items += _items_for(str(base / rel), _read(base / rel), why, None, True, root=root)
    try:
        lines = core.extension_block(values, root)
    except core.ConfigError as exc:
        raise CompileError(f"config: {exc}") from exc
    if lines:
        items.append({"file": "(config) extensions", "source": "(config) extensions", "why": "enabled extensions", "text": "\n".join(lines)})
    return select_items(items, rules)


def action_lines(project: str, root: Path | None = None, enabled: list[str] | None = None) -> list[str]:
    """Trigger lines of the actions enabled in this project (`compile.actions.enabled`, else the registry defaults). Only
    enabled actions with a trigger get a line, so unused actions cost nothing. `enabled` overrides the config (the
    configurator previews a choice that is not saved yet)."""
    import actions
    if not (_base(root) / actions.META_PATH).is_file():
        return []                      # a layout without a registry (test folders) has no actions
    try:
        index = actions.build(root)
        if enabled is not None:
            unknown = [i for i in enabled if i not in index["actions"]]
            if unknown:
                raise actions.ActionsError(f"unknown action(s) {', '.join(unknown)}")
            repo, _given = knowledge._split_project_arg(project)
            return actions.trigger_lines([i for i in dict.fromkeys(enabled) if actions.available_here(index["actions"][i], repo, root)], index)
        repo, _given = knowledge._split_project_arg(project)
        return actions.trigger_lines(actions.enabled_ids(config_values(project, root), index, repo, root), index)
    except actions.ActionsError as exc:
        raise CompileError(f"actions: {exc}") from exc


def flow_settings_lines(project: str, root: Path | None = None) -> list[str]:
    """The `Flow settings` lines (small tasks, documentation channels, pipeline file policy); empty while flow.master is off."""
    import flowcfg
    values = config_values(project, root)
    if not flowcfg.master_on(values, root):
        return []
    repo, given = knowledge._split_project_arg(project)
    try:
        key = knowledge.project_key(repo, root) if repo is not None else given
        data_dir = knowledge.data_dir_quiet(key, root, repo)
        return flowcfg.lines(values, data_dir, root)
    except (flowcfg.FlowCfgError, core.ConfigError) as exc:
        raise CompileError(f"flow: {exc}") from exc


def project_docs_block(project: str, root: Path | None = None) -> str:
    """The generated pointer lines of the project's docs.json ('' without the file, with a broken one, or without lines):
    a broken list is reported by the configurator, it must not stop the compile."""
    import projectdocs
    repo, _given = knowledge._split_project_arg(project)
    if repo is None:
        return ""
    try:
        data_dir = knowledge.data_dir_quiet(knowledge.project_key(repo, root), root, repo)
        return projectdocs.block(repo, projectdocs.load(repo, data_dir))
    except (projectdocs.DocsError, core.ConfigError, OSError):
        return ""


@core.memoized
def project_sources(project: str, root: Path | None = None, rules: set[str] | None = None,
                    actions: list[str] | None = None) -> tuple[str, list[dict]]:
    """(key, items) for the project part. Raises CompileError with the same wording as `sox context` on any error."""
    result = knowledge.build_context(project, root)
    if result["errors"]:
        raise CompileError("; ".join(dict.fromkeys(e.removeprefix("config: ") for e in result["errors"])))
    items = []
    for row in result["rows"]:
        if row["layer"] in GLOBAL_LAYERS:
            continue
        path = Path(row["file"])
        text = _read(path) if row["exists"] else None
        if row["exists"] and text is None:
            raise CompileError(f"cannot read {path}")
        items += _items_for(row["file"], text, row["why"], row["layer"], path.name not in REFERENCE_NAMES,
                            row.get("load_when") or row.get("when") or "", root=root)
    extra = []
    repo, _ = knowledge._split_project_arg(project)
    if repo is not None:
        import standards
        try:
            extra = standards.context_lines(core.resolve(project, root)["values"].get("code_standard"), root)
        except (standards.StandardsError, core.ConfigError) as exc:
            raise CompileError(f"code_standard: {exc}") from exc
    if extra:
        items.append({"file": "(config) code_standard", "source": "(config) code_standard", "why": "code standard modules",
                      "layer": "project", "text": "\n".join(extra), "inline": True})
    flow_lines = flow_settings_lines(project, root)
    if flow_lines:
        items.append({"file": "(config) flow", "source": "(config) flow", "why": "Flow settings", "layer": "project",
                      "text": "\n".join(flow_lines), "inline": True})
    docs = project_docs_block(project, root)
    if docs:
        items.append({"file": "(config) docs", "source": "(config) docs", "why": "project documentation pointers", "layer": "project",
                      "text": docs, "inline": True})
    lines = action_lines(project, root, actions)
    if lines:
        items.append({"file": "(config) actions", "source": "(config) actions", "why": "skill action triggers", "layer": "project",
                      "text": "\n".join(lines), "inline": True})
    key = result["project"]["key"] or (repo.name if repo else str(project))
    return key, select_items(apply_overrides(items, root), rules)


def apply_overrides(items: list[dict], root: Path | None = None) -> list[dict]:
    """Rules that carry `overrides=<id> mode=replace|append`. A replace drops the overridden rule from the project part and
    the overriding rule takes its place; an append keeps both. The overriding rule must come from a later layer than the one
    it overrides (items are in layer order), and a machine-wide rule can only be appended to, because every project shares
    the machine-wide part. Each overriding item gets `overrides` and `override_mode` so the configurator can show it."""
    wide = {i["rule"] for i in global_sources(root) if "rule" in i}
    position = {i["rule"]: n for n, i in enumerate(items) if "rule" in i}
    dropped: set[str] = set()
    out = [dict(i) for i in items]
    for n, item in enumerate(out):
        atom = item.get("atom") or {}
        target, mode = atom.get("overrides"), atom.get("mode")
        if not target:
            continue
        if target in wide:
            if mode == "replace":
                raise CompileError(f"rule '{item['rule']}' cannot replace the machine-wide rule '{target}': every project shares it; "
                                   "use mode=append or switch the rule off at machine level")
        elif target not in position:
            raise CompileError(f"rule '{item['rule']}' overrides '{target}', which is not part of this project's rules")
        elif position[target] >= n:
            raise CompileError(f"rule '{item['rule']}' comes before '{target}', which it overrides: "
                               "an override must come after the rule it overrides (a later layer or a later place in the file)")
        item["overrides"], item["override_mode"] = target, mode
        if target in position:
            origin = out[position[target]]
            item["override_target"] = {"title": (origin.get("atom") or {}).get("title", ""), "layer": origin.get("layer", "")}
            if mode == "append":      # the target stays: it learns who changed it (the configurator shows it as custom)
                origin.setdefault("overridden_by", []).append({"rule": item["rule"], "source": item["source"], "line": atom.get("line", 0)})
        if mode == "replace" and target in position:
            dropped.add(target)
    return [i for i in out if i.get("rule") not in dropped]


# ---------- load levels ----------

def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "file"


def _whole_id(item: dict) -> str:
    """Stable id of a whole-file item (no rule markers): <group>.<file> for group files, else <layer>.<file>."""
    parts = Path(item["source"]).parts
    stem = _slug(Path(item["source"]).stem)
    if "groups" in parts and parts.index("groups") + 1 < len(parts) - 1:
        return f"{_slug(parts[parts.index('groups') + 1])}.{stem}"
    return f"{_slug(item.get('layer') or 'global')}.{stem}"


def default_level(item: dict, scope: str) -> str:
    """The 3.1 behaviour: machine-wide rules, config lines, required rules and PROJECT.md always; everything else on demand,
    the config lists of `_ON_DEMAND_CONFIG` included."""
    if item["source"] in _ON_DEMAND_CONFIG:
        return "on-demand"
    if item.get("required") or scope == "global" or item["source"].startswith("("):
        return "always"
    return "always" if Path(item["source"]).name == "PROJECT.md" and item.get("small_project", True) else "on-demand"


def load_from_values(values: dict) -> dict:
    """The `compile.load` section with its defaults: {layers, groups, ids}."""
    section = ((values.get("compile") or {}).get("load")) or {}
    return {k: dict(section.get(k) or {}) for k in LOAD_KEYS}


@core.memoized
def builtin_levels(root: Path | None = None) -> dict:
    """The rule entries of defaults/settings.json: {ids: {id: level}, when: {id: condition}, locked: [id], notes: []} that
    replace the plain default for single rules. `locked` ids have `editable: false`; `notes` collects ignored project choices."""
    try:
        data = manifest.rule_levels(root)
    except manifest.ManifestError as exc:
        raise CompileError(str(exc)) from exc
    return {"ids": dict(data["ids"]), "when": dict(data["when"]), "locked": set(data["locked"]),
            "per_project": set(data["per_project"]), "notes": []}


def apply_levels(items: list[dict], load: dict | None, scope: str, wide_ids: set[str] = frozenset(),
                 builtin: dict | None = None) -> list[dict]:
    """Copies of the inline items with `id`, `level` and `when`. Precedence: config ids, groups, layers, then the built-in
    table (defaults/settings.json), then the plain default; `required` rules stay always (an explicit id below always is
    an error). Unknown layers, groups and ids are errors, so a typo cannot pass; naming a machine-wide id in a project
    choice is an error too."""
    builtin = builtin or {"ids": {}, "when": {}}
    locked = builtin.get("locked") or set()          # `editable: false` in the manifest: a choice for the id is ignored and reported
    soft = (builtin.get("per_project") or set()) & set(wide_ids)     # machine-wide text a project may switch off (switched_off)
    load = {k: dict((load or {}).get(k) or {}) for k in LOAD_KEYS}
    out, seen = [], set()
    for item in items:
        if not item.get("inline", True) or item["text"] is None:
            out.append(dict(item))
            continue
        ident = item.get("rule") or _whole_id(item)
        while ident in seen and "rule" not in item:
            ident += "-2"
        seen.add(ident)
        out.append({**item, "id": ident})
    layers = {i.get("layer", "global") for i in out if "id" in i}
    groups = {i["group"] for i in out if "id" in i and "group" in i}
    ids = {i["id"] for i in out if "id" in i}
    problems = [f"load.layers: unknown layer '{k}' (this part has: {', '.join(sorted(layers))})" for k in load["layers"] if k not in layers]
    problems += [f"load.groups: unknown rule group '{k}' (this part has: {', '.join(sorted(groups))})" for k in load["groups"] if k not in groups]
    problems += [f"load.ids: rule '{k}' belongs to the machine-wide rules, which every project shares" if k in wide_ids else
                 f"load.ids: '{k}' is not part of this part's sources (see `sox rules index`)" for k in load["ids"] if k not in ids and k not in soft]
    problems += [f"load.ids: machine-wide rule '{k}' can only be 'off' (or 'always') in a project, not '{v}'"
                 for k, v in load["ids"].items() if k in soft and v == "on-demand"]
    problems += [f"load.{kind}: '{k}' must be one of {list(LEVELS)}, not '{v}'" for kind in LOAD_KEYS for k, v in load[kind].items() if v not in LEVELS]
    sizes: dict[str, int] = {}
    for item in out:
        if "id" in item and Path(item["source"]).name == "PROJECT.md":
            sizes[item["source"]] = sizes.get(item["source"], 0) + len(item["text"])
    for item in out:
        if "id" in item and item["source"] in sizes:
            item["small_project"] = sizes[item["source"]] <= PROJECT_ALWAYS_MAX
    if problems:
        raise CompileError("compile.load: " + "; ".join(problems))
    for item in out:
        if "id" not in item:
            continue
        if item["id"].startswith("override."):     # a note of the project: in every session, like the request it was
            item["level"] = item["default_level"] = "always"
            item["when"] = ""
            continue
        if item["id"] in locked:
            if item["id"] in load["ids"]:
                builtin.setdefault("notes", []).append(
                    f"ignored the choice '{load['ids'][item['id']]}' for '{item['id']}': it is not editable (defaults/settings.json)")
            level = builtin["ids"].get(item["id"]) or default_level(item, scope)
        elif item["id"] == "flow.master":          # the master is switched by its own id only: a group or layer level never turns Flow on
            level = load["ids"].get(item["id"]) or builtin["ids"].get(item["id"]) or default_level(item, scope)
        else:
            level = load["ids"].get(item["id"]) or load["groups"].get(item.get("group", "")) or load["layers"].get(item.get("layer", "global")) \
                or builtin["ids"].get(item["id"]) or default_level(item, scope)
        # a required rule is moved only by its own id (the page warns), never by a group or a layer
        item["level"] = load["ids"].get(item["id"], "always") if item.get("required") else level
        item["when"] = item.get("when") or builtin["when"].get(item["id"]) or _WHEN_BY_FILE.get(Path(item["source"]).name, "")
        item["default_level"] = builtin["ids"].get(item["id"]) or default_level(item, scope)
    _switch_off_dependents(out)
    return out


def _switch_off_dependents(items: list[dict]) -> None:
    """A rule whose `requires` names a rule that is off is off too (a step of a switched-off feature, e.g. flow.* behind
    flow.master). Required rules stay always. Repeats until nothing changes, so a chain of dependencies is followed."""
    level = {i["id"]: i for i in items if "id" in i}
    changed = True
    while changed:
        changed = False
        for item in level.values():
            if item["level"] == "off" or item.get("required"):
                continue
            needs = (item.get("atom") or {}).get("requires") or []
            if any(n in level and level[n]["level"] == "off" for n in needs):
                item["level"], changed = "off", True


def _off_ids(wide: list[dict], load: dict, soft: set[str]) -> set[str]:
    """The machine-wide `per_project` rules that `load` switches off, with the rules that need one of them."""
    names = {i for i in soft if (load.get("ids") or {}).get(i) == "off"}
    mine = [i for i in wide if i.get("id") in soft]
    while more := {i["id"] for i in mine if i["id"] not in names and set((i.get("atom") or {}).get("requires") or []) & names}:
        names |= more                                # a rule that needs a switched-off one goes with it
    return {i["id"] for i in mine if i["id"] in names}


def _rule_note(name: str, why: str, head: str, wide: list[dict], ids: set[str]) -> list[dict]:
    """A `(config) <name>` item listing the rules `ids` of the machine-wide part (none: no item)."""
    listed = [i for i in wide if i.get("id") in ids]
    if not listed:
        return []
    lines = [head] + [f"- {i['id']}: {_item_title(i)}" for i in listed]
    return [{"file": f"(config) {name}", "source": f"(config) {name}", "why": why, "layer": "project", "text": "\n".join(lines),
             "inline": True, "level": "always"}]


def switched_off(wide: list[dict], load: dict, soft: set[str]) -> list[dict]:
    """The project's note on machine-wide rules it switched off (manifest `per_project`). Their text stays in the shared
    _GLOBAL part, so folders without a project keep them; the project part tells the agent not to apply them here."""
    return _rule_note("switched off", "machine-wide rules switched off here",
                      "Do not apply these machine-wide rules (compiled/_GLOBAL) in this project:", wide, _off_ids(wide, load, soft))


def default_off(wide: list[dict], soft: set[str], root: Path | None = None) -> set[str]:
    """The rules the starred preset switches off; it also applies to folders without a registered project."""
    return _off_ids(wide, load_from_values(config_values(None, root)), soft)


def switched_off_note(wide: list[dict], soft: set[str], root: Path | None = None) -> list[dict]:
    """The note of _GLOBAL on the rules switched off by the starred preset."""
    return _rule_note("switched off", "machine-wide rules switched off by the default preset",
                      "Do not apply these machine-wide rules unless the project instructions say to apply them again:",
                      wide, default_off(wide, soft, root))


def switched_on(wide: list[dict], load: dict, soft: set[str], root: Path | None = None) -> list[dict]:
    """The project's note on rules that _GLOBAL says not to apply and that this project (or its preset) does not switch off."""
    again = default_off(wide, soft, root) - _off_ids(wide, load, soft)
    return _rule_note("switched on", "machine-wide rules switched on again here",
                      "Apply these machine-wide rules again in this project (compiled/_GLOBAL switches them off by default):",
                      wide, {i["id"] for i in wide if i.get("id") in again and i["level"] != "off"})


FLOW_ADVICE = ("# 🧭 Flow (on demand)\n"
               "- A big task (over about an hour, or touching architecture, data, saves, payments or auth): before starting, ask the "
               "owner whether to run Flow for it. Yes: `/sox flow`. Never start it unasked. Smaller tasks: just do them.")


def flow_advice(items: list[dict]) -> list[dict]:
    """flow.master at on-demand: the pipeline stays out of the context and one short always-loaded note makes the agent offer it."""
    master = next((i for i in items if i.get("id") == "flow.master" and i["level"] == "on-demand"), None)
    if not master:
        return items
    steps = [i for i in items if i is not master and str(i.get("id", "")).startswith("flow.")]
    skipped = [i["id"].removeprefix("flow.") for i in steps if i["level"] == "off"]
    text = FLOW_ADVICE + (f"\n- Steps switched off here: {', '.join(skipped)}." if skipped else "")
    for item in steps:
        item["level"] = "off"
    master.update(level="always", text=text)
    return items


def _item_title(item: dict) -> str:
    """A short title: the marker title, else the first line of the text that is not a quote; a whole file uses its description."""
    atom = item.get("atom")
    title = atom["title"] if atom and atom.get("title") else item["why"]
    if title.lstrip().startswith(">"):
        title = next((ln.strip().lstrip("#").strip() for ln in item["text"].splitlines()
                      if ln.strip() and not ln.lstrip().startswith(">")), "")
    return re.sub(r"\s+", " ", title).strip()[:60]


def _title_adds(item: dict) -> bool:
    """False when every word of the title already appears in the id (ids are mostly slugs of the title): the index line then
    shows the id alone."""
    words = set(_slug(item["id"].split(".", 1)[-1]).split("-")) | set(_slug(item["id"].split(".", 1)[0]).split("-"))
    return not set(_slug(_item_title(item)).split("-")) <= words


def level_of(item: dict) -> str:
    return item.get("level", "always")


def on_demand(items: list[dict]) -> list[dict]:
    return [i for i in items if i.get("text") is not None and level_of(i) == "on-demand" and i.get("inline", True)]


def visible(items: list[dict]) -> list[dict]:
    """The items that are rendered inline: not off, not on demand."""
    return [i for i in items if level_of(i) == "always"]


def rule_files(items: list[dict]) -> dict[str, str]:
    """{rules/<id>.md: full text} of the on-demand items (the rule text, byte for byte as in the source, frontmatter of whole files stripped)."""
    return {f"rules/{i['id']}.md": ((i["text"] if "rule" in i else _strip_frontmatter(i["text"])).strip() + "\n") for i in on_demand(items)}


def sources_hash(kind: str, items: list[dict]) -> str:
    rows = [[i["file"], _sha(i["text"]), bool(i.get("inline", True)), level_of(i)] for i in items]
    return hashlib.sha256(json.dumps([VERSION, kind, rows], ensure_ascii=False).encode("utf-8")).hexdigest()


# ---------- rendering (pure: no disk access) ----------

def _blocks(items: list[dict]) -> list[tuple[dict, str]]:
    """(first item, body) per source file: the rules of one file are joined back under a single heading."""
    out: list[tuple[dict, str]] = []
    for item in items:
        if item["text"] is None:
            continue
        # a rule's text may start with a `---` line; only whole files can carry frontmatter
        body = (item["text"] if "rule" in item else _strip_frontmatter(item["text"])).strip()
        source = item.get("source", item["file"])
        if out and out[-1][0].get("source", out[-1][0]["file"]) == source:
            out[-1] = (out[-1][0], out[-1][1] + "\n\n" + body)
        else:
            out.append((item, body))
    return out


def _title(item: dict) -> str:
    source = item.get("source", item["file"])
    return Path(source).name if Path(source).is_absolute() or source.startswith("/") else source


def _index_lines(items: list[dict], rules_dir: str) -> list[str]:
    """The on-demand index: one line per rule (id, title, when to read, path of the full text)."""
    by_when: dict[str, list[dict]] = {}
    for i in on_demand(items):
        by_when.setdefault(i["when"], []).append(i)
    if not by_when:
        return []
    out = ["", "## Rules on demand (not loaded)", "",
           f"Rule <id> = file {rules_dir}/<id>.md: Read it when the condition holds, never guess it. `p{{a,b}}` = p+a, p+b."]
    for when, group in by_when.items():
        out += ["", f"Read when {when}:" if when else "Read when the task touches the topic of the id:"] + _index_run(group)
    return out


def _boundary_prefix(first: str, second: str) -> str:
    """The common prefix of two ids, cut after its last `-` or `.`."""
    prefix = os.path.commonprefix([first, second])
    return prefix[:max(prefix.rfind("-"), prefix.rfind(".")) + 1]


def _index_run(group: list[dict]) -> list[str]:
    """Index lines for one condition: neighbours with a common id prefix of 12+ chars become one `prefix{a,b,c}` line."""
    lines: list[str] = []
    run: list[dict] = []
    prefix = ""

    def flush() -> None:
        if len(run) >= 3 and len(prefix) >= 12:
            lines.append(f"- {prefix}{{" + ",".join(i["id"][len(prefix):] for i in run) + "}")
        else:
            lines.extend(f"- {i['id']}" + (f" | {_item_title(i)}" if _title_adds(i) else "") for i in run)
        run.clear()

    for item in group:
        merged = _boundary_prefix(prefix or item["id"], item["id"]) if run else item["id"]
        if run and len(merged) < 12:
            flush()
            merged = item["id"]
        run.append(item)
        prefix = merged
    flush()
    return lines


def render_global(items: list[dict], rules_dir: str = "rules") -> str:
    head = ["# SocratexAI compiled: global", "",
            "Machine-wide rules, generated by `sox compile --global`. Do not edit; change the sources and recompile."]
    return _render_machine_wide(head, items, rules_dir)


def _render_machine_wide(head: list[str], items: list[dict], rules_dir: str) -> str:
    parts = list(head)
    for item, body in _blocks(visible(items)):
        parts += ["", f"## {_title(item)} - {item['why']}", "", _directives_text(item, body)]
    return "\n".join(parts + _index_lines(items, rules_dir)).rstrip() + "\n"


def _directives_text(item: dict, body: str) -> str:
    """defaults/DIRECTIVES.json as one line per row (`when -> follow`): the same rows, without the JSON punctuation."""
    if not item["source"].endswith("DIRECTIVES.json"):
        return body
    try:
        data = json.loads(body)
    except ValueError:
        return body
    if not data.get("rows"):
        return body
    lines = ["Row: what you are about to do -> which document applies (paths relative to the SocratexAI root unless `project:`)."]
    lines += [f"- {r['when']} -> {r['follow']}" for r in data.get("rows", [])]
    if data.get("enforced_by_hooks"):
        lines.append(data["enforced_by_hooks"])
    return "\n".join(lines) if lines else body


def render_project(key: str, items: list[dict], rules_dir: str = "rules") -> str:
    parts = [f"# SocratexAI compiled: {key}", "",
             "Project layers only (preferences, group, project knowledge); a later section wins on conflict. "
             "Machine-wide rules: compiled/_GLOBAL/CLAUDE.md."]
    reference = []
    for item, body in _blocks([i for i in visible(items) if i["inline"]]):
        parts += ["", f"## [{item['layer']}] {_title(item)} - {item['why']}", "", body]
    for item in items:
        if item["text"] is not None and not item["inline"]:
            reference.append(f"- {item['file']} - {item['why']}")
    parts += _index_lines(items, rules_dir)
    if reference:
        parts += ["", "## Reference files (read on demand, not inlined)", ""] + reference
    return "\n".join(parts).rstrip() + "\n"


def _file_totals(items: list[dict]) -> list[tuple[dict, str]]:
    """(first item with `source`, joined text) per file, reference files included, for the digest listing."""
    out: list[tuple[dict, str]] = []
    for item in items:
        if item["text"] is None or level_of(item) == "off":
            continue
        source = item.get("source", item["file"])
        if out and out[-1][0]["source"] == source:
            out[-1] = (out[-1][0], out[-1][1] + item["text"])
        else:
            out.append(({**item, "source": source}, item["text"]))
    return out


def render_digest(key: str, items: list[dict], full_path: str, global_items: list[dict]) -> str:
    """Short form (<= LIMIT chars): safety, routing, style from the core rules, then the list of project files."""
    def of(suffix: str) -> str:
        return "\n\n".join(i["text"] for i in global_items if i.get("source", i["file"]).replace("\\", "/").endswith(suffix) and i["text"])
    rules, style = of("defaults/RULES.md"), of("defaults/STYLE.md")
    head = [f"# SocratexAI digest: {key}", "",
            f"The full project instructions are too long to inject ({LIMIT}+ chars). Read them on demand: {full_path}",
            "Read the full file before work that touches project rules, deviations or domain facts."]
    blocks = [_section(rules, "Safety"), _section(rules, "Model routing"), _section(style, "Shape")]
    files = [f"- [{b['layer']}] {b['source']} ({len(body)} chars){'' if b['inline'] else ' reference'}"
             for b, body in _file_totals(items)]
    listing = ["## Files in the full compiled text", ""] + files
    for drop in (0, 1, 2, 3):          # drop the least critical blocks first (style, routing, safety last)
        kept = [b for n, b in enumerate(blocks) if b and n < len(blocks) - drop]
        text = "\n".join(head + [""] + [x for b in kept for x in (b, "")] + listing) + "\n"
        if len(text) <= LIMIT:
            return text
    short = "\n".join(head + [""] + listing)
    return short[:LIMIT - 1].rsplit("\n", 1)[0] + "\n"


# ---------- writing ----------

def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _store(folder: Path, files: dict[str, str], manifest: dict, force: bool) -> bool:
    """Write the files and then the manifest, each atomically. False (nothing written) when the manifest hash matches and
    every file is there. The manifest goes last, so a half-written folder never looks current."""
    current = _read(folder / "manifest.json")
    if not force and current:
        try:
            same = json.loads(current).get("hash") == manifest["hash"] and json.loads(current).get("version") == VERSION
        except ValueError:
            same = False
        if same and all((folder / name).is_file() for name in files):
            return False
    for name, text in files.items():
        _atomic_write(folder / name, text)
    for stale in (folder / "rules").glob("*.md") if (folder / "rules").is_dir() else []:
        if f"rules/{stale.name}" not in files:
            stale.unlink()
    _atomic_write(folder / "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    return True


def global_load(root: Path | None = None) -> dict:
    """`compile.global_load` of the machine-wide config layers (a project cannot change how the shared _GLOBAL part loads)."""
    section = ((config_values(None, root).get("compile") or {}).get("global_load")) or {}
    return {k: dict(section.get(k) or {}) for k in LOAD_KEYS}


def leveled_global(root: Path | None = None, rules: set[str] | None = None, load: dict | None = None,
                   builtin: dict | None = None) -> list[dict]:
    """The machine-wide items with load levels applied (`load`: preview override of the global choice; `builtin`: the manifest
    levels, whose `notes` collect ignored choices)."""
    return apply_levels(global_sources(root, rules), load if load is not None else global_load(root), "global",
                        builtin=builtin or builtin_levels(root))


def compile_global(root: Path | None = None, force: bool = False, rules: set[str] | None = None, checked: bool = False) -> dict:
    """`checked=True`: the caller already ran check_rules over a wider library (compile_project, whose selection may name
    project rules that this global part does not know)."""
    everything = global_sources(root)
    if not checked:
        check_rules(rules, root, everything)
    folder = compiled_dir(root) / GLOBAL_KEY
    items = leveled_global(root, rules)
    items += switched_off_note(items, builtin_levels(root)["per_project"], root)
    text = render_global(items, str(folder / "rules"))
    manifest = {"version": VERSION, "kind": "global", "hash": sources_hash("global", items), "chars": len(text),
                "sources": [{"file": i["file"], "sha256": _sha(i["text"]), "level": level_of(i)} for i in items],
                "on_demand": sorted(i["id"] for i in on_demand(items))}
    changed = _store(folder, {"CLAUDE.md": text, **rule_files(items)}, manifest, force)
    return {"key": GLOBAL_KEY, "dir": str(folder), "changed": changed, "chars": len(text), "file": str(folder / "CLAUDE.md")}


def leveled_codex(root: Path | None = None, dropped: frozenset[str] | None = None) -> list[dict]:
    """The machine-wide items of the Codex entry: the same load levels and switched-off note as _GLOBAL, without the rules
    that are only about Claude Code."""
    builtin = builtin_levels(root)
    items = apply_levels(global_sources(root, codex=True, dropped=dropped), global_load(root), "global", builtin=builtin)
    claude_only = str(_base(root) / CLAUDE_ONLY_FILE)
    items = [i for i in items if i["source"] != claude_only]
    return items + switched_off_note(items, builtin["per_project"], root)


def render_codex(items: list[dict], head: list[str], root: Path | None = None) -> str:
    """The text of the Codex entry under `head`; on-demand rules point into compiled/_CODEX/rules."""
    return _render_machine_wide(head, items, str(compiled_dir(root) / CODEX_KEY / "rules"))


def store_codex_rules(items: list[dict], root: Path | None = None, dry_run: bool = False) -> bool:
    """Write the on-demand rule files the Codex entry points at. True when they were missing or stale (`dry_run`: only
    tell)."""
    folder = compiled_dir(root) / CODEX_KEY
    files = rule_files(items)
    on_disk = {f"rules/{p.name}" for p in (folder / "rules").glob("*.md")}
    stale = on_disk != set(files) or any((folder / name).read_text(encoding="utf-8") != text for name, text in files.items())
    if stale and not dry_run:
        manifest = {"version": VERSION, "kind": "codex", "hash": sources_hash("codex", items),
                    "on_demand": sorted(i["id"] for i in on_demand(items))}
        _store(folder, files, manifest, force=True)
    return stale


MODES = ("all", "include", "exclude")


@core.memoized
def config_values(project: str | None, root: Path | None = None) -> dict:
    """Merged config values (layers: defaults, local overrides, group, project, project-private) for a repo folder or a
    project key. A key without a folder gets the group layers and local/projects/<key>/config.json by hand."""
    base = _base(root)
    try:
        repo, _ = knowledge._split_project_arg(project)
        if repo is not None or not project:
            return core.resolve(repo, root)["values"]
        data = knowledge._quiet_project(knowledge.projects_dir(root) / project / "project.json") or {}
        values = core.resolve(None, root, preset=data.get("preset"))["values"]
        files = [knowledge.group_config_path(g, base) for g in knowledge.group_chain(data.get("group"), base)]
        files.append(knowledge.projects_dir(root) / project / "config.json")
        for path in files:
            if path.is_file():
                core.merge_layer(values, {}, core.load_layer_file(path), "project", str(path))
        return values
    except core.ConfigError as exc:
        raise CompileError(f"config: {exc}") from exc


def choice_from_values(values: dict) -> dict:
    """The `compile.rules` section with its defaults: {mode, groups, ids}."""
    section = ((values.get("compile") or {}).get("rules")) or {}
    return {"mode": section.get("mode", "all"), "groups": list(section.get("groups", [])), "ids": list(section.get("ids", []))}


def resolve_choice(choice: dict, global_items: list[dict], project_items: list[dict], root: Path | None = None) -> set[str] | None:
    """Turn {mode, groups, ids} into the rule-id set for compile (None: every rule).

    The machine-wide rules (_GLOBAL) are shared by all projects, so a project choice only filters the project part: they
    always stay in. Naming one of them in `exclude` is an error. Unknown groups and ids are errors (typos must not pass)."""
    mode = choice.get("mode", "all")
    if mode not in MODES:
        raise CompileError(f"compile.rules.mode '{mode}' is not one of {list(MODES)}")
    if mode == "all":
        return None
    groups, ids = list(choice.get("groups", [])), list(choice.get("ids", []))
    if mode == "include" and not groups and not ids:
        raise CompileError("compile.rules.mode include needs at least one group or id (required rules are not added by themselves)")
    mine = {i["rule"]: i for i in project_items if "rule" in i}
    wide = {i["rule"]: i for i in global_items if "rule" in i}
    known_groups = {i["group"] for i in list(mine.values()) + list(wide.values())}
    problems = [f"unknown rule group '{g}' (this project has: {', '.join(sorted(known_groups))})" for g in groups if g not in known_groups]
    problems += [f"rule '{r}' is not part of this project's sources (see `sox rules index`)" for r in ids if r not in mine and r not in wide]
    if problems:
        raise CompileError("compile.rules: " + "; ".join(problems))
    named = {r for r, i in mine.items() if i["group"] in groups or r in ids}
    if mode == "include":
        chosen = set(wide) | named
    else:
        blocked = [r for r in ids if r in wide] + [g for g in groups if not any(i["group"] == g for i in mine.values())]
        if blocked:
            raise CompileError("compile.rules: " + ", ".join(blocked) + " belong to the machine-wide rules (_GLOBAL), "
                               "which every project shares; they cannot be excluded per project")
        chosen = (set(mine) | set(wide)) - named
    # required rules of other projects' sources are not this compile's business: keep them out of the omitted-rule check
    library, _errors, _warnings = rule_atoms.scan(root)
    return chosen | {r["id"] for r in library if r["required"] and r["id"] not in mine and r["id"] not in wide}


def compile_project(project: str, root: Path | None = None, force: bool = False, rules: set[str] | None = None,
                    choice: dict | None = None, dry_run: bool = False, actions: list[str] | None = None,
                    load: dict | None = None, global_load_override: dict | None = None) -> dict:
    """Compile the project part (and refresh _GLOBAL). Raises CompileError; on error nothing of the project is touched.
    `rules` selects rule ids directly (None: all). Without it the choice decides: `choice` ({mode, groups, ids}, from the
    command line) or else the config layers (`compile.rules`); no config means mode all. `load` ({layers, groups, ids}) sets
    the load levels instead of the config (`compile.load`). A selection that omits a required rule is rejected before
    anything is written. `dry_run` computes and checks everything and writes nothing."""
    key, everything = project_sources(project, root, actions=actions)
    wide_items = global_sources(root)
    selected_by = "ids"
    values = None
    if rules is None or load is None:
        values = config_values(project, root)
    if rules is None:
        choice = choice or choice_from_values(values)
        rules = resolve_choice(choice, wide_items, everything, root)
        selected_by = choice.get("mode", "all")
    check_rules(rules, root, wide_items + everything)
    folder = project_output_dir(key, knowledge._split_project_arg(project)[0], root)
    builtin = builtin_levels(root)
    wide = leveled_global(root, rules, global_load_override, builtin)
    chosen = load if load is not None else load_from_values(values)
    items = apply_levels(select_items(everything, rules), chosen, "project", {i["id"] for i in wide if "id" in i}, builtin)
    notes_on_wide = switched_off(wide, chosen, builtin["per_project"]) + switched_on(wide, chosen, builtin["per_project"], root)
    items = flow_advice(items) + notes_on_wide
    notes = list(dict.fromkeys(builtin["notes"]))
    text = render_project(key, items, str(folder / "rules"))
    digest = render_digest(key, items, str(folder / "CLAUDE.md"), global_sources(root, rules))
    if notes_on_wide:                                # the digest repeats core blocks, so it needs the notes up front
        digest = "\n\n".join([i["text"] for i in notes_on_wide] + [digest])[:LIMIT]
    if dry_run:
        glob_text = render_global(wide + switched_off_note(wide, builtin["per_project"], root),
                                  str(compiled_dir(root) / GLOBAL_KEY / "rules"))
        return {"key": key, "dir": str(folder), "changed": False, "dry_run": True, "chars": len(text), "digest_chars": len(digest),
                "global_chars": len(glob_text), "fits": len(text) <= LIMIT, "mode": selected_by,
                "rules": sorted(i["rule"] for i in items if "rule" in i and level_of(i) != "off"),
                "on_demand_chars": sum(len(i["text"]) for i in on_demand(items)),
                "global_on_demand_chars": sum(len(i["text"]) for i in on_demand(wide)), "notes": notes}
    glob = compile_global(root, force, rules, checked=True)
    manifest = {"version": VERSION, "kind": "project", "project": key, "hash": sources_hash("project:" + key, items),
                "chars": len(text), "digest_chars": len(digest), "limit": LIMIT,
                "sources": [{"file": i["file"], "sha256": _sha(i["text"]), "inline": i["inline"], "level": level_of(i)} for i in items],
                "rules": sorted(i["rule"] for i in items if "rule" in i), "on_demand": sorted(i["id"] for i in on_demand(items))}
    changed = _store(folder, {"CLAUDE.md": text, "DIGEST.md": digest, **rule_files(items)}, manifest, force)
    return {"key": key, "dir": str(folder), "changed": changed, "chars": len(text), "digest_chars": len(digest),
            "file": str(folder / "CLAUDE.md"), "digest": str(folder / "DIGEST.md"), "fits": len(text) <= LIMIT,
            "global_changed": glob["changed"], "global_file": glob["file"], "notes": notes}


# ---------- measurement ----------

def tokens(chars: int) -> int:
    return round(chars / CHARS_PER_TOKEN)


def project_targets(root: Path | None = None) -> list[tuple[str, str]]:
    """(key, --project argument) for every folder in local/projects: the project's own path when it exists, else the key."""
    out = []
    for entry in sorted(knowledge.project_entries(root), key=lambda e: e["key"].lower()):
        path = (entry["data"] or {}).get("path")
        out.append((entry["key"], str(Path(path).expanduser()) if path and Path(path).expanduser().is_dir() else entry["key"]))
    return out


# Fixed text the 3.1 SessionStart hook wrapped around the `sox context` listing (the hook itself is not in the repo; this is
# the same frame the fallback in claude/hooks/session_compiled.py prints, so the size is an estimate of that frame).
HOOK_FRAME_CHARS = 700


def measure_project(key: str, argument: str, root: Path | None = None) -> dict:
    """Sizes in chars, in memory. `before`: always-loaded imports + every file `sox context` lists. `v31_always`: what 3.1 put in
    the context for sure (the five imported files + the `sox context` listing the hook printed). `after`: _GLOBAL + project
    part as compiled now (always text plus the on-demand index); `on_demand`: text that is read only when a rule is needed."""
    base = _base(root)
    result = knowledge.build_context(argument, root)
    if result["errors"]:
        return {"key": key, "error": "; ".join(result["errors"])}
    imports = sum(len(_read(base / rel) or "") for rel in LEGACY_IMPORTS)
    listed = sum(len(_read(Path(r["file"])) or "") for r in result["rows"] if r["exists"])
    listing = len("\n".join(knowledge.format_context(result)))
    wide = leveled_global(root)
    glob = render_global(wide + switched_off_note(wide, builtin_levels(root)["per_project"], root),
                         str(compiled_dir(root) / GLOBAL_KEY / "rules"))
    pkey, items = project_sources(argument, root)
    items = apply_levels(items, load_from_values(config_values(argument, root)), "project", {i["id"] for i in wide if "id" in i},
                         builtin_levels(root))
    folder = compiled_dir(root) / _safe_dir_name(pkey)
    part = render_project(pkey, items, str(folder / "rules"))
    digest = render_digest(pkey, items, str(folder / "CLAUDE.md"), global_sources(root))
    cold = sum(len(i["text"]) for i in on_demand(wide + items))
    return {"key": key, "before": imports + listed, "global": len(glob), "project": len(part), "digest": len(digest),
            "groups": group_chars(wide + items), "v31_always": imports + listing + HOOK_FRAME_CHARS, "on_demand": cold,
            "after": len(glob) + len(part), "fits": len(part) <= LIMIT,
            "after_injected": len(glob) + (len(part) if len(part) <= LIMIT else len(digest))}


def group_chars(items: list[dict]) -> dict[str, int]:
    """Chars of the inlined text per rule group; whole files without markers count under '(whole files)'."""
    out: dict[str, int] = {}
    for item in items:
        if item["text"] is not None and item.get("inline", True) and level_of(item) == "always":
            name = item.get("group", "(whole files)")
            out[name] = out.get(name, 0) + len(item["text"])
    return dict(sorted(out.items()))


def measure_rules(root: Path | None = None) -> dict:
    """Cost of every rule in the library: {'rules': [{id, group, required, chars, tokens}], 'groups': {group: {rules, chars, tokens}}}."""
    library, errors, warnings = rule_atoms.scan(root)
    errors += rule_atoms.validate(library)
    if errors:
        raise CompileError("rules: " + "; ".join(errors))
    rows = [{"id": r["id"], "group": r["group"], "required": r["required"], "chars": r["chars"], "tokens": tokens(r["chars"])}
            for r in library]
    groups: dict[str, dict] = {}
    for row in rows:
        slot = groups.setdefault(row["group"], {"rules": 0, "chars": 0})
        slot["rules"] += 1
        slot["chars"] += row["chars"]
    for slot in groups.values():
        slot["tokens"] = tokens(slot["chars"])
    return {"rules": rows, "groups": dict(sorted(groups.items())), "warnings": warnings}


def snapshot(folder: Path, root: Path | None = None) -> list[str]:
    """Write the rendered project part (default selection) of every project in local/projects to `folder/<key>.md`, plus
    `_GLOBAL.md`. Returns the projects that could not be rendered. Taken before a migration, compared after it."""
    folder.mkdir(parents=True, exist_ok=True)
    failed = []
    for key, argument in project_targets(root):
        try:
            pkey, items = project_sources(argument, root)
        except CompileError as exc:
            failed.append(f"{key}: {exc}")
            continue
        (folder / f"{_safe_dir_name(key)}.md").write_text(render_project(pkey, items), encoding="utf-8", newline="\n")
    (folder / "_GLOBAL.md").write_text(render_global(global_sources(root)), encoding="utf-8", newline="\n")
    return failed


def compare_snapshot(folder: Path, root: Path | None = None) -> list[str]:
    """Differences between a snapshot and the default compile now: one line per text line lost (`-`) or added (`+`) per
    project. Compared as multisets of stripped non-empty lines, so moved markers and blank lines are no difference.
    An empty list means nothing was lost."""
    from collections import Counter

    def lines(text: str) -> Counter:
        return Counter(line.strip() for line in text.splitlines() if line.strip())

    out: list[str] = []
    now = {}
    for key, argument in project_targets(root):
        try:
            pkey, items = project_sources(argument, root)
        except CompileError as exc:
            out.append(f"{key}: cannot compile now: {exc}")
            continue
        now[_safe_dir_name(key)] = render_project(pkey, items)
    now["_GLOBAL"] = render_global(global_sources(root))
    for old_file in sorted(folder.glob("*.md")):
        name = old_file.stem
        if name not in now:
            out.append(f"{name}: in the snapshot, not compiled now")
            continue
        before, after = lines(old_file.read_text(encoding="utf-8")), lines(now[name])
        out += [f"{name}: - {line[:100]}" for line in (before - after)]
        out += [f"{name}: + {line[:100]}" for line in (after - before)]
    return out


# Example trimmed choices for the measurement report: (project key, what the choice is, choice). The same id lists work
# as `sox compile --project <p> --rules-mode include --group ... --rule ...`.
_WORK_CORE = ["work.git", "work.no-hallucination", "work.prs-and-jira", "work.task-workflow"]
_STYLE_CORE = ["code-style.code-as-contract", "code-style.comments", "code-style.quality-rules"]
EXAMPLES = [
    ("Mule", "project knowledge only", {"mode": "include", "groups": ["project"], "ids": []}),
    ("Mule", "project knowledge and deviations, 3 code-style rules", {"mode": "include", "groups": ["project", "deviations"], "ids": _STYLE_CORE}),
    ("Mule", "also 4 work rules", {"mode": "include", "groups": ["project", "deviations"], "ids": _WORK_CORE + _STYLE_CORE}),
    ("Stork", "project knowledge only", {"mode": "include", "groups": ["project"], "ids": []}),
    ("Stork", "project knowledge and deviations, 3 code-style rules", {"mode": "include", "groups": ["project", "deviations"], "ids": _STYLE_CORE}),
]


def measure_examples(root: Path | None = None) -> list[dict]:
    """Size of the project part (and of the digest) under each example choice, computed in memory with `dry_run`."""
    targets = dict(project_targets(root))
    rows = []
    for key, what, choice in EXAMPLES:
        row = {"key": key, "what": what}
        try:
            default = compile_project(targets[key], root, dry_run=True, choice={"mode": "all", "groups": [], "ids": []})
            result = compile_project(targets[key], root, dry_run=True, choice=choice)
            rows.append({**row, "default": default["chars"], "chars": result["chars"], "digest": result["digest_chars"],
                         "fits": result["fits"], "rules": len(result["rules"])})
        except (CompileError, KeyError) as exc:
            rows.append({**row, "error": str(exc)[:160]})
    return rows


def format_examples(rows: list[dict]) -> list[str]:
    def cell(chars: int) -> str:
        return f"{chars:,} (~{tokens(chars):,})".replace(",", " ")
    lines = ["", "## Przykładowe okrojone wybory reguł", "",
             f"Część projektowa po wyborze reguł (`compile.rules` w config albo `--rules-mode` w `sox compile`), limit hooka {LIMIT} znaków. "
             "Pliki bez markerów (AGENTS.md repo, reguły repo) zostają w całości i nie podlegają wyborowi. Wybory są przykładami, nie zaleceniem.", "",
             "| Projekt | Wybór | Domyślnie | Po wyborze | Mieści się | Reguły projektu |", "|---|---|---|---|---|---|"]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['key']} | {r['what']} | błąd: {r['error']} | | | |")
        else:
            lines.append(f"| {r['key']} | {r['what']} | {cell(r['default'])} | {cell(r['chars'])} | {'tak' if r['fits'] else 'nie'} | {r['rules']} |")
    return lines


def measure_all(root: Path | None = None) -> list[dict]:
    return [measure_project(key, argument, root) for key, argument in project_targets(root)]


def format_rules_report(cost: dict) -> list[str]:
    """Markdown lines: cost per group, then per rule (all rules of the library, chars and estimated tokens)."""
    lines = []
    if cost.get("warnings"):
        lines += ["", "## Ostrzeżenia: tekst poza regułami", ""] + [f"- {w}" for w in cost["warnings"]]
    lines += ["", "## Koszt per grupa reguł", "", "Grupa to prefiks id reguły. Tokeny szacunkowo (znaki / %d)." % CHARS_PER_TOKEN, "",
             "| Grupa | Reguły | Znaki | Tokeny |", "|---|---|---|---|"]
    for name, slot in cost["groups"].items():
        lines.append(f"| {name} | {slot['rules']} | {slot['chars']:,} | ~{slot['tokens']:,} |".replace(",", " "))
    lines += ["", "## Koszt per reguła", "", "| Reguła | Grupa | Wymagana | Znaki | Tokeny |", "|---|---|---|---|---|"]
    for row in cost["rules"]:
        lines.append(f"| {row['id']} | {row['group']} | {'tak' if row['required'] else ''} | {row['chars']:,} | ~{row['tokens']:,} |".replace(",", " "))
    return lines


def format_report(rows: list[dict], date: str, cost: dict | None = None, examples: list[dict] | None = None) -> str:
    def cell(chars: int) -> str:
        return f"{chars:,} (~{tokens(chars):,})".replace(",", " ")
    lines = ["---", "type: measurement", "title: Pomiar compiled przed i po", "description: Rozmiar instrukcji sesji dla każdego projektu z local/projects, dziś i po kompilacji",
             f"updated: {date}", "---", "", "# Pomiar compiled przed i po", "",
             f"Wygenerowano `sox compile --measure`. Rozmiary w znakach, w nawiasie tokeny szacunkowo (znaki / {CHARS_PER_TOKEN}).", "",
             "- **Przed**: pliki zawsze importowane przez `~/.claude/CLAUDE.md` (INIT, RULES, STYLE, reguły Claude, profil) plus wszystkie pliki z `sox context` (RULES i STYLE liczą się dwa razy, bo dziś są w obu miejscach).",
             "- **_GLOBAL**: compiled całej maszyny, jedna kopia na sesję (import w `~/.claude/CLAUDE.md`).",
             "- **Projekt**: sama część projektowa; gdy przekracza limit hooka, hook wstrzykuje skrót, a pełny plik jest czytany na żądanie.",
             f"- **Po**: _GLOBAL + część projektowa (pełny tekst). **Po, wstrzyknięte**: _GLOBAL + to, co hook naprawdę podaje (cała część albo skrót, limit {LIMIT} znaków).", "",
             "| Projekt | Przed | _GLOBAL | Projekt | Skrót | Po | Po, wstrzyknięte | Zmiana (po wstrzyknięciu) |", "|---|---|---|---|---|---|---|---|"]
    ok = [r for r in rows if "error" not in r]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['key']} | błąd: {r['error'][:120]} | | | | | | |")
            continue
        delta = round(100 * (r["after_injected"] - r["before"]) / r["before"]) if r["before"] else 0
        lines.append(f"| {r['key']} | {cell(r['before'])} | {cell(r['global'])} | {cell(r['project'])}{'' if r['fits'] else ' ponad limit'} | {cell(r['digest'])} | {cell(r['after'])} | {cell(r['after_injected'])} | {delta:+d}% |")
    lines += ["", "Uwaga o wiarygodności: „Przed” zakłada, że model czyta wszystkie pliki z listy (dziś hook podaje tylko listę, więc realny koszt bywa niższy). "
              "„Po, wstrzyknięte” liczy skrót zamiast pełnej części projektowej; gdy sesja i tak czyta pełny plik, koszt wraca do kolumny „Po”. "
              "Duże projekty są ponad limit głównie przez DEVIATIONS, DOMAIN i reguły grupy."]
    if ok:
        over =[r["key"] for r in ok if not r["fits"]]
        lines += ["", f"Projekty ponad limit hooka ({LIMIT} znaków części projektowej): {', '.join(over) if over else 'brak'}."]
    if examples:
        lines += format_examples(examples)
    if cost:
        lines += format_rules_report(cost)
    return "\n".join(lines) + "\n"
