"""Rule atoms: parse id markers in Markdown sources, build and validate the rule index (see docs/specs/compiled-config/SPEC.md, phase 2).

A rule starts at a line `<!-- rule: <group>.<name> [overrides=a.b mode=replace|append] -->`
and runs to the next marker or the end of the file. The group is the id prefix before the dot.
Text before the first marker (frontmatter, the H1 title) is not part of any rule and never reaches compiled output,
unless a rule marked `shared` carries it. A file without markers is not atomized: it stays one whole item (gradual migration).
Marker lines inside fenced code blocks are ignored, so docs can show the syntax.

Facts of a rule (`required`, `shared`, `switch`, `requires`, `conflicts`, `title`) live in the configurator manifest
(defaults/configurator.json, spec docs/specs/configure-default/SPEC.md, phase 3). A tracked marker is the id only;
`overrides` and `mode` stay in the marker because they are a per-project fact. The parser still reads the old attributes
(`[required] [shared] [switch] [requires=a.b,c.d] [conflicts=x.y] [title="..."]`) as a fallback for rules the manifest has
no entry for: owner-private sources under local/ are not tracked, so they never get an entry. An id with an entry takes
these facts from the manifest and ignores any such attribute in the marker (never two sources for one rule)."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import core
import knowledge
import manifest

INDEX_VERSION = 1
MARKER = re.compile(r"^<!--\s*rule:\s*(.+?)\s*-->\s*$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9-]*$")
FLAGS = {"required", "shared", "switch"}          # switch: an owner option, only on (always) or off, never on demand
OVERRIDE_MODES = ("replace", "append")
LISTS = {"requires", "conflicts"}
# Source files that may carry markers (relative to the SocratexAI root). The compiler reads the same kinds of files
# (global files, preferences, group and project knowledge); a project repo's own AGENTS.md is added by the compiler.
SOURCE_GLOBS = ["defaults/RULES.md", "defaults/STYLE.md", "defaults/rules/*.md", "claude/CLAUDE.md", "local/profile.md",
                "AGENTS.md", "local/groups/*/*.md", "local/groups/*/rules/*.md", "local/projects/*/*.md"]
FACT_KEYS = ("required", "shared", "switch", "requires", "conflicts", "title")   # the facts the manifest owns
FRONTMATTER_KEY = re.compile(r"^[A-Za-z0-9_-]+:")


class RuleError(Exception):
    """A marker or the index is invalid."""


def _frontmatter_end(lines: list[str]) -> int:
    """Index of the first line after the frontmatter block (0 when there is none). Frontmatter exists only at the very
    start of the file and its first line is `key: value`; a `---` rule line anywhere else is ordinary text."""
    if len(lines) > 1 and lines[0].strip() == "---" and FRONTMATTER_KEY.match(lines[1]):
        for number in range(1, len(lines)):
            if lines[number].strip() == "---":
                return number + 1
    return 0


def stray_chars(preamble: str) -> int:
    """Chars of text above the first marker that are not H1 titles: text that would silently stay out of compiled."""
    return sum(len(line.strip()) for line in preamble.splitlines() if line.strip() and not line.startswith("# "))


def parse_marker(body: str) -> dict:
    try:
        tokens = shlex.split(body)
    except ValueError as exc:
        raise RuleError(f"unreadable marker '{body}': {exc}") from exc
    if not tokens:
        raise RuleError("empty rule marker")
    rule = {"id": tokens[0], "required": False, "shared": False, "switch": False, "requires": [], "conflicts": [], "title": "", "overrides": "", "mode": ""}
    for token in tokens[1:]:
        key, sep, value = token.partition("=")
        if not sep and key in FLAGS:
            rule[key] = True
        elif sep and key in LISTS:
            rule[key] = [v for v in value.split(",") if v]
        elif sep and key == "title":
            rule["title"] = value
        elif sep and key in ("overrides", "mode"):
            rule[key] = value
        else:
            raise RuleError(f"rule {tokens[0]}: unknown marker attribute '{token}'")
    if bool(rule["overrides"]) != bool(rule["mode"]):
        raise RuleError(f"rule {tokens[0]}: 'overrides' and 'mode' go together (mode={'|'.join(OVERRIDE_MODES)})")
    if rule["mode"] and rule["mode"] not in OVERRIDE_MODES:
        raise RuleError(f"rule {tokens[0]}: mode must be {' or '.join(OVERRIDE_MODES)}, not '{rule['mode']}'")
    return rule


def _default_title(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip().lstrip("#").strip()
        if stripped:
            return stripped[:80]
    return ""


_FACTS_CACHE: dict[tuple, dict] = {}


def manifest_facts(root: Path | None = None) -> dict[str, dict]:
    """{id: {required, shared, switch, requires, conflicts, title?}} of the rule entries of the tracked manifest. Entries
    of owner-private sources (local/) are left out so their marker attributes keep working. No manifest: no facts."""
    base = Path(root) if root else knowledge.ROOT
    target = manifest.path(base)
    try:
        stat = target.stat()
    except OSError:
        return {}
    key = (str(target), stat.st_mtime_ns, stat.st_size)
    if key not in _FACTS_CACHE:
        _FACTS_CACHE.clear()
        entries = manifest.load(base, check_sources=False)["entries"]
        _FACTS_CACHE[key] = {
            ident: {"required": bool(e.get("required")), "shared": bool(e.get("shared")), "switch": bool(e.get("switch")),
                    "requires": list(e.get("requires", [])), "conflicts": list(e.get("conflicts", [])),
                    **({"title": e["title"]} if e.get("title") else {})}
            for ident, e in entries.items()
            if e["kind"] == "rule" and not str(e.get("source", "")).startswith(manifest.PRIVATE_PREFIX)}
    return _FACTS_CACHE[key]


def parse_text(text: str, facts: dict[str, dict] | None = None) -> dict:
    """{'preamble': str, 'rules': [rule + text + line]} for one document; raises RuleError on a bad marker.
    `facts` (see manifest_facts) replaces the marker attributes of the ids it names."""
    lines = text.splitlines()
    start = _frontmatter_end(lines)
    preamble: list[str] = []
    rules: list[dict] = []
    current: dict | None = None
    body: list[str] = []
    fence = ""                      # the opening fence run (``` or ~~~) while inside a code block

    def close() -> None:
        if current is not None:
            current["text"] = "\n".join(body).strip()
            current["chars"] = len(current["text"])
            current["title"] = current["title"] or _default_title(current["text"])
            current["group"] = current["id"].split(".", 1)[0] if "." in current["id"] else ""
            rules.append(current)

    for number in range(start, len(lines)):
        line = lines[number]
        opener = line.lstrip()[:3]
        if opener in ("```", "~~~") and (not fence or opener == fence):
            fence = "" if fence else opener
        match = None if fence else MARKER.match(line)
        if match:
            close()
            current = parse_marker(match.group(1))
            if facts and current["id"] in facts:
                current.update({"title": "", **facts[current["id"]]})
            current["line"] = number + 1
            body = []
        elif current is None:
            preamble.append(line)
        else:
            body.append(line)
    close()
    return {"preamble": "\n".join(preamble).strip(), "rules": rules}


def has_markers(text: str) -> bool:
    return bool(parse_text(text)["rules"])


def source_files(root: Path | None = None) -> list[Path]:
    base = Path(root) if root else knowledge.ROOT
    out: list[Path] = []
    for pattern in SOURCE_GLOBS:
        out += sorted(p for p in base.glob(pattern) if p.is_file())
    return out


@core.memoized
def scan(root: Path | None = None) -> tuple[list[dict], list[str], list[str]]:
    """(rules, errors, warnings) over every source file, in source order. Each rule gets `source` (path relative to the root).
    A warning names a file whose text above the first marker (besides H1 titles) is not part of any rule."""
    base = Path(root) if root else knowledge.ROOT
    rules: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []
    facts = manifest_facts(root)
    for path in source_files(root):
        rel = path.relative_to(base).as_posix()
        try:
            parsed = parse_text(path.read_text(encoding="utf-8"), facts)
        except (OSError, RuleError) as exc:
            errors.append(f"{rel}: {exc}")
            continue
        lost = stray_chars(parsed["preamble"]) if parsed["rules"] else 0
        if lost:
            warnings.append(f"{rel}: {lost} chars above the first rule marker are not part of any rule and stay out of compiled")
        for rule in parsed["rules"]:
            rule["source"] = rel
            rules.append(rule)
    return rules, errors, warnings


def validate(rules: list[dict]) -> list[str]:
    """Problems that make the index unusable: bad or duplicate ids, missing group, empty body, orphaned references."""
    errors: list[str] = []
    seen: dict[str, str] = {}
    for rule in rules:
        where = f"{rule['source']}:{rule['line']}"
        rid = rule["id"]
        if "." not in rid or not rule["group"]:
            errors.append(f"{where}: rule '{rid}' has no group (expected <group>.<name>)")
        elif not ID_RE.match(rid):
            errors.append(f"{where}: rule id '{rid}' must match <group>.<name> with lowercase letters, digits and dashes")
        if rid in seen:
            errors.append(f"{where}: duplicate rule id '{rid}' (first at {seen[rid]})")
        seen.setdefault(rid, where)
        if not rule["text"]:
            errors.append(f"{where}: rule '{rid}' has no text")
    ids = set(seen)
    for rule in rules:
        for kind in ("requires", "conflicts"):
            for other in rule[kind]:
                if other not in ids:
                    errors.append(f"{rule['source']}:{rule['line']}: rule '{rule['id']}' {kind} unknown rule '{other}'")
                elif other == rule["id"]:
                    errors.append(f"{rule['source']}:{rule['line']}: rule '{rule['id']}' {kind} itself")
    by_id = {r["id"]: r for r in rules}
    for rule in rules:
        target = rule.get("overrides")
        if not target:
            continue
        where = f"{rule['source']}:{rule['line']}"
        if target == rule["id"]:
            errors.append(f"{where}: rule '{rule['id']}' overrides itself")
        elif target not in by_id:
            errors.append(f"{where}: rule '{rule['id']}' overrides unknown rule '{target}'")
        elif by_id[target]["required"] and rule["mode"] == "replace":
            errors.append(f"{where}: rule '{rule['id']}' cannot replace the required rule '{target}' (use mode=append)")
        elif by_id[target].get("overrides"):
            errors.append(f"{where}: rule '{rule['id']}' overrides '{target}', which is itself an override (point at the original)")
    return errors


def build_index(rules: list[dict]) -> dict:
    """The index without rule bodies (the sources stay the single copy of the text)."""
    entries = [{"id": r["id"], "title": r["title"], "group": r["group"], "source": r["source"], "line": r["line"],
                "required": r["required"], "shared": r["shared"], "requires": r["requires"], "conflicts": r["conflicts"],
                "chars": r["chars"], **({"overrides": r["overrides"], "mode": r["mode"]} if r.get("overrides") else {}), **({"switch": True} if r.get("switch") else {})} for r in rules]
    groups: dict[str, dict] = {}
    for entry in entries:
        slot = groups.setdefault(entry["group"], {"rules": 0, "chars": 0})
        slot["rules"] += 1
        slot["chars"] += entry["chars"]
    return {"version": INDEX_VERSION, "rules": entries, "groups": groups}


def index_path(root: Path | None = None) -> Path:
    return (Path(root) if root else knowledge.ROOT) / "state" / "rules-index.json"


def write_index(root: Path | None = None) -> tuple[dict, list[str], list[str], bool]:
    """Scan, validate, and write state/rules-index.json when valid and changed. Returns (index, errors, warnings, written)."""
    rules, errors, warnings = scan(root)
    errors += validate(rules)
    index = build_index(rules)
    if errors:
        return index, errors, warnings, False
    path = index_path(root)
    text = json.dumps(index, indent=2, ensure_ascii=False) + "\n"
    try:
        same = path.read_text(encoding="utf-8") == text
    except OSError:
        same = False
    if not same:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return index, [], warnings, not same


def check_selection(rules: list[dict], selected: set[str]) -> list[str]:
    """Problems with a chosen set of rule ids: unknown ids, a required rule left out, a missing dependency, a conflict."""
    by_id = {r["id"]: r for r in rules}
    errors = [f"unknown rule id '{rid}'" for rid in sorted(selected - set(by_id))]
    chosen = {rid for rid in selected if rid in by_id} | {r["id"] for r in rules if r["shared"]}
    for rule in rules:
        if rule["required"] and rule["id"] not in chosen:
            errors.append(f"required rule '{rule['id']}' is omitted (required rules cannot be turned off)")
    for rid in sorted(chosen):
        for need in by_id[rid]["requires"]:
            if need not in chosen:
                errors.append(f"rule '{rid}' requires '{need}', which is not selected")
        for other in by_id[rid]["conflicts"]:
            if other in chosen:
                errors.append(f"rule '{rid}' conflicts with '{other}', both are selected")
    return errors
