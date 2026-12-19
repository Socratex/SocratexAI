"""Compiler: turns the SocratexAI layers into plain instruction files under compiled/ (see docs/specs/compiled-config/SPEC.md).

compiled/_GLOBAL/CLAUDE.md   machine-wide part: core rules, style, Claude rules, profile, enabled extensions
compiled/<key>/CLAUDE.md     project part only: preferences, group, project knowledge (no copy of _GLOBAL)
compiled/<key>/DIGEST.md     short form the SessionStart hook injects when the project part is over LIMIT chars
compiled/<dir>/manifest.json hash of all sources; an unchanged hash means nothing is written

Sources are rule atoms (core/rules.py): a Markdown file with `<!-- rule: group.name -->` markers yields one item per rule
(`file` is `<path>#<id>`, `source` the path); a file without markers stays one whole item. `rules=None` selects every rule;
a set of ids selects those (plus shared rules) and must keep every `required` rule, otherwise CompileError.

Everything under compiled/ is derived and git-ignored. Writes go through a temp file and rename."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

import core
import knowledge
import rules as rule_atoms

VERSION = 2
LIMIT = 9000                      # chars the hook may inject whole (the hook context cap is about 10,000; measured)
GLOBAL_KEY = "_GLOBAL"
CHARS_PER_TOKEN = 4               # rough estimate; real tokenizers differ by language and content

# (path relative to the SocratexAI root, why). The order is the reading order.
GLOBAL_FILES = [
    ("core/INIT.md", "initializer: where the flow table, config and rule documents are"),
    ("defaults/RULES.md", "core rules"),
    ("defaults/STYLE.md", "reply style"),
    ("defaults/DIRECTIVES.json", "which rule document applies to what you do"),
    ("claude/CLAUDE.md", "Claude-specific rules"),
    ("defaults/rules/SAFETY.md", "safety of configuration changes (required rule)"),
    ("local/profile.md", "owner profile (language, owner facts)"),
]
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


# ---------- sources ----------

def _items_for(path: str, text: str | None, why: str, layer: str | None, inline: bool) -> list[dict]:
    """One item per rule for a file with markers, else one whole-file item. Selection happens later (select_items), so the
    required and uniqueness checks see every rule of every compiled file."""
    base = {"why": why, "inline": inline, **({"layer": layer} if layer else {})}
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
    return [i for i in items if "rule" not in i or i["shared"] or i["rule"] in selection]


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


def global_sources(root: Path | None = None, rules: set[str] | None = None) -> list[dict]:
    """[{file, source, why, text, ...}] for the machine-wide part, one item per rule; text is None for a missing file.
    Extension lines come last. `rules` selects rule ids (None: all)."""
    base = _base(root)
    try:
        values = core.resolve(None, root)["values"]
    except core.ConfigError as exc:
        raise CompileError(f"config: {exc}") from exc
    dropped = set()
    if not values.get("startup", {}).get("load_rules", True):
        dropped.add("defaults/RULES.md")                 # config key startup.load_rules (transitional)
    try:
        if json.loads((base / "local" / "install.json").read_text(encoding="utf-8")).get("style", "uce") != "uce":
            dropped.add("defaults/STYLE.md")             # install answer: neutral replies
    except (OSError, ValueError):
        pass
    items = []
    for rel, why in GLOBAL_FILES:
        if rel not in dropped:
            items += _items_for(str(base / rel), _read(base / rel), why, None, True)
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
            return actions.trigger_lines(list(dict.fromkeys(enabled)), index)
        return actions.trigger_lines(actions.enabled_ids(config_values(project, root), index), index)
    except actions.ActionsError as exc:
        raise CompileError(f"actions: {exc}") from exc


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
        items += _items_for(row["file"], text, row["why"], row["layer"], path.name not in REFERENCE_NAMES)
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
    lines = action_lines(project, root, actions)
    if lines:
        items.append({"file": "(config) actions", "source": "(config) actions", "why": "skill action triggers", "layer": "project",
                      "text": "\n".join(lines), "inline": True})
    key = result["project"]["key"] or (repo.name if repo else str(project))
    return key, select_items(items, rules)


def sources_hash(kind: str, items: list[dict]) -> str:
    rows = [[i["file"], _sha(i["text"]), bool(i.get("inline", True))] for i in items]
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
    return Path(source).name if source.startswith("/") else source


def render_global(items: list[dict]) -> str:
    parts = ["# SocratexAI compiled: global", "",
             "Machine-wide rules, generated by `sox compile --global`. Do not edit; change the sources and recompile."]
    for item, body in _blocks(items):
        parts += ["", f"## {_title(item)} - {item['why']}", "", body]
    return "\n".join(parts).rstrip() + "\n"


def render_project(key: str, items: list[dict]) -> str:
    parts = [f"# SocratexAI compiled: {key}", "",
             "Project layers only (preferences, group, project knowledge); a later section wins on conflict. "
             "Machine-wide rules are in compiled/_GLOBAL/CLAUDE.md and are not repeated here."]
    reference = []
    for item, body in _blocks([i for i in items if i["inline"]]):
        parts += ["", f"## [{item['layer']}] {_title(item)} - {item['why']}", "", body]
    for item in items:
        if item["text"] is not None and not item["inline"]:
            reference.append(f"- {item['file']} - {item['why']}")
    if reference:
        parts += ["", "## Reference files (read on demand, not inlined)", ""] + reference
    return "\n".join(parts).rstrip() + "\n"


def _file_totals(items: list[dict]) -> list[tuple[dict, str]]:
    """(first item with `source`, joined text) per file, reference files included, for the digest listing."""
    out: list[tuple[dict, str]] = []
    for item in items:
        if item["text"] is None:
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
        return "\n\n".join(i["text"] for i in global_items if i.get("source", i["file"]).endswith(suffix) and i["text"])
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
    _atomic_write(folder / "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    return True


def compile_global(root: Path | None = None, force: bool = False, rules: set[str] | None = None, checked: bool = False) -> dict:
    """`checked=True`: the caller already ran check_rules over a wider library (compile_project, whose selection may name
    project rules that this global part does not know)."""
    everything = global_sources(root)
    if not checked:
        check_rules(rules, root, everything)
    items = select_items(everything, rules)
    text = render_global(items)
    manifest = {"version": VERSION, "kind": "global", "hash": sources_hash("global", items), "chars": len(text),
                "sources": [{"file": i["file"], "sha256": _sha(i["text"])} for i in items]}
    folder = compiled_dir(root) / GLOBAL_KEY
    changed = _store(folder, {"CLAUDE.md": text}, manifest, force)
    return {"key": GLOBAL_KEY, "dir": str(folder), "changed": changed, "chars": len(text), "file": str(folder / "CLAUDE.md")}


MODES = ("all", "include", "exclude")


def config_values(project: str | None, root: Path | None = None) -> dict:
    """Merged config values (layers: defaults, local overrides, group, project, project-private) for a repo folder or a
    project key. A key without a folder gets the group layers and local/projects/<key>/config.json by hand."""
    base = _base(root)
    try:
        repo, _ = knowledge._split_project_arg(project)
        if repo is not None or not project:
            return core.resolve(repo, root)["values"]
        values = core.resolve(None, root)["values"]
        data = knowledge._quiet_project(knowledge.projects_dir(root) / project / "project.json") or {}
        files = [knowledge.group_config_path(g, base) for g in knowledge.group_chain(data.get("group"), base)]
        files.append(knowledge.projects_dir(root) / project / "config.json")
        for path in files:
            if path.is_file():
                core._merge(values, {}, core.load_layer_file(path), "project", str(path), "")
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
                    choice: dict | None = None, dry_run: bool = False, actions: list[str] | None = None) -> dict:
    """Compile the project part (and refresh _GLOBAL). Raises CompileError; on error nothing of the project is touched.
    `rules` selects rule ids directly (None: all). Without it the choice decides: `choice` ({mode, groups, ids}, from the
    command line) or else the config layers (`compile.rules`); no config means mode all. A selection that omits a required
    rule is rejected before anything is written. `dry_run` computes and checks everything and writes nothing."""
    key, everything = project_sources(project, root, actions=actions)
    wide_items = global_sources(root)
    selected_by = "ids"
    if rules is None:
        choice = choice or choice_from_values(config_values(project, root))
        rules = resolve_choice(choice, wide_items, everything, root)
        selected_by = choice.get("mode", "all")
    check_rules(rules, root, wide_items + everything)
    items = select_items(everything, rules)
    folder = compiled_dir(root) / _safe_dir_name(key)
    text = render_project(key, items)
    digest = render_digest(key, items, str(folder / "CLAUDE.md"), global_sources(root, rules))
    if dry_run:
        return {"key": key, "dir": str(folder), "changed": False, "dry_run": True, "chars": len(text), "digest_chars": len(digest),
                "global_chars": len(render_global(select_items(wide_items, rules))), "fits": len(text) <= LIMIT, "mode": selected_by, "rules": sorted(i["rule"] for i in items if "rule" in i)}
    glob = compile_global(root, force, rules, checked=True)
    manifest = {"version": VERSION, "kind": "project", "project": key, "hash": sources_hash("project:" + key, items),
                "chars": len(text), "digest_chars": len(digest), "limit": LIMIT,
                "sources": [{"file": i["file"], "sha256": _sha(i["text"]), "inline": i["inline"]} for i in items],
                "rules": sorted(i["rule"] for i in items if "rule" in i)}
    changed = _store(folder, {"CLAUDE.md": text, "DIGEST.md": digest}, manifest, force)
    return {"key": key, "dir": str(folder), "changed": changed, "chars": len(text), "digest_chars": len(digest),
            "file": str(folder / "CLAUDE.md"), "digest": str(folder / "DIGEST.md"), "fits": len(text) <= LIMIT,
            "global_changed": glob["changed"], "global_file": glob["file"]}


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


def measure_project(key: str, argument: str, root: Path | None = None) -> dict:
    """Chars before (always-loaded imports + every file `sox context` lists) and after (_GLOBAL + project part), in memory."""
    base = _base(root)
    result = knowledge.build_context(argument, root)
    if result["errors"]:
        return {"key": key, "error": "; ".join(result["errors"])}
    always = sum(len(_read(base / rel) or "") for rel in LEGACY_IMPORTS)
    listed = sum(len(_read(Path(r["file"])) or "") for r in result["rows"] if r["exists"])
    gitems = global_sources(root)
    glob = render_global(gitems)
    pkey, items = project_sources(argument, root)
    part = render_project(pkey, items)
    digest = render_digest(pkey, items, "<compiled>/CLAUDE.md", global_sources(root))
    return {"key": key, "before": always + listed, "global": len(glob), "project": len(part), "digest": len(digest),
            "groups": group_chars(gitems + items),
            "after": len(glob) + len(part), "fits": len(part) <= LIMIT,
            "after_injected": len(glob) + (len(part) if len(part) <= LIMIT else len(digest))}


def group_chars(items: list[dict]) -> dict[str, int]:
    """Chars of the inlined text per rule group; whole files without markers count under '(whole files)'."""
    out: dict[str, int] = {}
    for item in items:
        if item["text"] is not None and item.get("inline", True):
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
_PLAN_COM_CORE = ["plan-com.git", "plan-com.no-hallucination", "plan-com.prs-and-jira", "plan-com.task-workflow"]
_STYLE_CORE = ["code-style.code-as-contract", "code-style.comments", "code-style.quality-rules"]
EXAMPLES = [
    ("Mule", "project knowledge only", {"mode": "include", "groups": ["project"], "ids": []}),
    ("Mule", "project knowledge and deviations, 3 code-style rules", {"mode": "include", "groups": ["project", "deviations"], "ids": _STYLE_CORE}),
    ("Mule", "also 4 plan-com rules", {"mode": "include", "groups": ["project", "deviations"], "ids": _PLAN_COM_CORE + _STYLE_CORE}),
    ("Stork", "project knowledge only", {"mode": "include", "groups": ["project"], "ids": []}),
    ("Stork", "project knowledge and deviations, 3 code-style rules", {"mode": "include", "groups": ["project", "deviations"], "ids": _STYLE_CORE}),
    ("Riftbound Vanguard", "3 code-style rules", {"mode": "include", "groups": [], "ids": _STYLE_CORE}),
    ("Riftbound Vanguard", "everything except the commits group", {"mode": "exclude", "groups": ["commits"], "ids": []}),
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
