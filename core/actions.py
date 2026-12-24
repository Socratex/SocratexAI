"""Action registry: the SocratexAI skills as actions of the one `sox` skill (docs/specs/compiled-config/SPEC.md, phase 4).

Sources: skills found under skills/, claude/skills/ and packs/*/skills/ (summary, instruction file, source) joined with the
action entries of defaults/settings.json (aliases, synonyms, trigger, default, editable, projects; core/manifest.py). `sox actions index` validates and writes state/actions-index.json.
`resolve` maps free text to one action: exact alias (also with trailing arguments), then synonyms, never a guess.
An action is available in a project when the config layers enable it (`compile.actions.enabled`); without that key the
defaults apply: actions of core skills and of packs whose default is "enabled". Stdlib only."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import core
import manifest

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "socratex-actions/v1"
META_PATH = manifest.PATH
HOME = "SocratexAI"                              # the project whose repo folder is the SocratexAI root
INDEX_PATH = "state/actions-index.json"
SELF = "sox"                                   # the skill that serves the registry is never an action itself
SPECIAL = {"list": ("list", "ls", "actions", "lista", "pokaz akcje"),
           "configure": ("configure", "setup", "config", "konfiguruj", "konfigurator")}
ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")
EXIT = {"ok": 0, "special": 0, "unknown": 2, "ambiguous": 3, "disabled": 4}


class ActionsError(Exception):
    """The registry sources are inconsistent (message lists every problem)."""


def _base(root: Path | None) -> Path:
    return Path(root) if root else ROOT


def fold(text: str) -> str:
    """Lower case, no diacritics (also l with stroke), words separated by single spaces."""
    text = text.lower().replace("ł", "l")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9.]+", " ", text).split())


def _frontmatter(path: Path) -> dict:
    match = re.match(r"---\n(.*?)\n---", path.read_text(encoding="utf-8"), re.S)
    out = {}
    for line in (match.group(1) if match else "").splitlines():
        key, _, value = line.partition(":")
        if _ and not line.startswith(" "):
            out[key.strip()] = value.strip()
    return out


def _summary(description: str) -> str:
    first = re.split(r"(?<=[.!?])\s", description.strip(), maxsplit=1)[0]
    return first if len(first) <= 110 else first[:107].rstrip() + "..."


def discover(root: Path | None = None) -> dict[str, dict]:
    """{id: {file, source, default, summary}} for every skill folder (the `sox` skill itself is skipped)."""
    base = _base(root)
    found: dict[str, dict] = {}
    places = [("core", base / "skills"), ("claude", base / "claude" / "skills")]
    places += [(f"pack:{p.parent.name}", p) for p in sorted((base / "packs").glob("*/skills"))]
    for source, folder in places:
        if not folder.is_dir():
            continue
        pack_default = True
        if source.startswith("pack:"):
            try:
                meta = json.loads((folder.parent / "pack.json").read_text(encoding="utf-8"))
                pack_default = meta.get("default") == "enabled"
            except (OSError, ValueError):
                pack_default = False
        for skill in sorted(p for p in folder.iterdir() if (p / "SKILL.md").is_file() and p.name != SELF):
            front = _frontmatter(skill / "SKILL.md")
            found[skill.name] = {"file": (skill / "SKILL.md").relative_to(base).as_posix(), "source": source,
                                 "default": pack_default, "summary": _summary(front.get("description", ""))}
    return found


def _label(file: str) -> str:
    """The source label of an instruction file: pack:<name>, claude or core."""
    parts = Path(file).parts
    if parts[:1] == ("packs",) and len(parts) > 1:
        return f"pack:{parts[1]}"
    return "claude" if parts[:1] == ("claude",) else "core"


def _phrases(entry: dict) -> list[str]:
    langs = entry.get("aliases") or {}
    return [a for lang in ("en", "pl") for a in langs.get(lang, [])]


@core.memoized
def build(root: Path | None = None) -> dict:
    """The validated index. Raises ActionsError listing every problem."""
    base = _base(root)
    try:
        meta = manifest.action_entries(root)
    except manifest.ManifestError as exc:
        raise ActionsError(f"{META_PATH}: {exc}") from exc
    skills = discover(root)
    problems, actions = [], {}
    for name in skills:
        if name not in meta:
            problems.append(f"skill '{name}' has no record (add it to a sox.json next to the skill; aliases are required)")
    for name, entry in meta.items():
        found = skills.get(name)
        if found is None and not entry.get("source"):
            problems.append(f"action record '{name}' matches no skill and names no `source` file")
            continue
        info = dict(found or {"default": True})
        info.update({k: entry[k] for k in ("summary", "default") if k in entry})
        if entry.get("source"):
            info["file"] = entry["source"]
            info["source"] = found["source"] if found else _label(entry["source"])
        if not ID_RE.match(name):
            problems.append(f"action id '{name}' must match {ID_RE.pattern}")
        if not (base / info.get("file", "")).is_file():
            problems.append(f"action '{name}': instruction file '{info.get('file')}' does not exist")
        if not _phrases(entry):
            problems.append(f"action '{name}': at least one alias is required")
        actions[name] = {"id": name, "summary": info.get("summary", ""), "file": info.get("file", ""),
                         "source": info.get("source", "core"), "default": bool(info.get("default", True)),
                         "editable": entry.get("editable", True), "projects": list(entry.get("projects", [])),
                         "aliases": {lang: list(entry.get("aliases", {}).get(lang, [])) for lang in ("en", "pl")},
                         "synonyms": list(entry.get("synonyms", [])), "trigger": entry.get("trigger", "")}
    owners: dict[str, str] = {}
    reserved = {fold(w): k for k, words in SPECIAL.items() for w in words}
    for name, action in actions.items():
        for phrase in [name.replace("-", " ")] + _phrases(action):
            key = fold(phrase)
            if not key:
                problems.append(f"action '{name}': empty alias")
            elif key in reserved:
                problems.append(f"action '{name}': alias '{phrase}' is reserved for /sox {reserved[key]}")
            elif owners.setdefault(key, name) != name:
                problems.append(f"alias '{phrase}' of '{name}' is already an exact alias of '{owners[key]}'")
    if problems:
        raise ActionsError("; ".join(problems))
    return {"schema": SCHEMA, "actions": dict(sorted(actions.items()))}


def write_index(root: Path | None = None) -> tuple[dict, bool]:
    """Build, validate and write state/actions-index.json. Returns (index, written)."""
    index = build(root)
    path = _base(root) / INDEX_PATH
    text = json.dumps(index, indent=2, ensure_ascii=False) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return index, False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return index, True


# ---------- per project ----------

def is_home(repo: Path | str | None, root: Path | None = None) -> bool:
    """True for the SocratexAI project: the repo folder is the SocratexAI root itself (a copy elsewhere is not it)."""
    return repo is not None and Path(repo).expanduser().resolve() == _base(root).resolve()


def available_here(action: dict, repo: Path | str | None, root: Path | None = None) -> bool:
    """An action with `projects` exists only in those projects; without the field it exists everywhere."""
    projects = action.get("projects") or []
    if not projects:
        return True
    name = HOME if is_home(repo, root) else (Path(repo).name if repo is not None else "")
    return name in projects and (name != HOME or is_home(repo, root))


def _unknown_hint(unknown: list[str], root: Path | None) -> str:
    import retired
    gone = retired.load_map(root).get("actions", {})
    return "retired names: run `sox migrate`" if any(i in gone for i in unknown) else "see `sox actions list`"


def enabled_ids(values: dict, index: dict, repo: Path | str | None = None, root: Path | None = None) -> list[str]:
    """Actions switched on for a config: `compile.actions.enabled` when set, else the registry defaults. Unknown ids are errors.
    Actions limited to other projects (`projects`) are dropped, and ones limited to this project stay on beside an explicit list; an action with `editable: false` always has its default."""
    section = ((values.get("compile") or {}).get("actions")) or {}
    acts = index["actions"]
    if "enabled" not in section:
        chosen = [i for i, a in acts.items() if a["default"]]
    else:
        unknown = [i for i in section["enabled"] if i not in acts]
        if unknown:
            raise ActionsError(f"compile.actions.enabled: unknown action(s) {', '.join(unknown)} ({_unknown_hint(unknown, root)})")
        chosen = list(dict.fromkeys(section["enabled"]))
        chosen = [i for i in chosen if acts[i]["editable"]] + [i for i, a in acts.items() if not a["editable"] and a["default"]]
    # single switches on top of the list or the defaults (the configurator writes these; a reset removes one)
    switches = section.get("switches") or {}
    unknown = [i for i in switches if i not in acts]
    if unknown:
        raise ActionsError(f"compile.actions.switches: unknown action(s) {', '.join(unknown)} ({_unknown_hint(unknown, root)})")
    switches = {i: on for i, on in switches.items() if acts[i]["editable"]}
    chosen = [i for i in chosen if switches.get(i, True)] + [i for i, on in switches.items() if on and i not in chosen]
    # an action bound to a project (`projects`) belongs to that project: an explicit list of general actions does not switch it off
    chosen += [i for i, a in acts.items() if a["projects"] and a["default"] and i not in chosen and switches.get(i, True)]
    return [i for i in chosen if available_here(acts[i], repo, root)]


def trigger_lines(enabled: list[str], index: dict) -> list[str]:
    """Compiled lines for the enabled actions that have an auto trigger; nothing for the others (unused actions cost nothing)."""
    rows = [f"- when {index['actions'][i]['trigger']}, run `/sox {i}`" for i in enabled if index["actions"][i]["trigger"]]
    if not rows:
        return []
    return ["Skill actions of this project (run through the `sox` skill; `/sox list` shows all, `/sox <action>` runs one):"] + rows


# ---------- resolving ----------

def _tokens(words: list[str]) -> list[tuple[str, int]]:
    """(folded token, index of the raw word it came from)."""
    return [(tok, i) for i, word in enumerate(words) for tok in fold(word).split()]


def _find(tokens: list[tuple[str, int]], phrases: dict[str, list[str]], prefix: bool) -> tuple[list[str], dict[str, tuple[int, int]]]:
    """(action ids with the longest match, raw word range [first, last] of each match). prefix: the phrase must start the text."""
    spans: dict[str, tuple[int, int]] = {}
    length = 0
    words = [t for t, _ in tokens]
    for name, items in phrases.items():
        for phrase in items:
            parts = phrase.split()
            n = len(parts)
            if not n or n > len(words) or n < length:
                continue
            for at in ([0] if prefix else range(len(words) - n + 1)):
                if words[at:at + n] == parts:
                    if n > length:
                        spans, length = {}, n
                    spans.setdefault(name, (tokens[at][1], tokens[at + n - 1][1]))
                    break
    return sorted(spans), spans


def resolve(text: str, index: dict, enabled: list[str]) -> dict:
    """{status, action?, args, via, candidates, message}. status: ok, special, unknown, ambiguous, disabled."""
    raw_words = text.split()
    if raw_words and fold(raw_words[0]) == SELF:
        raw_words = raw_words[1:]
    raw = " ".join(raw_words)
    tokens = _tokens(raw_words) or [("list", 0)]
    available = ", ".join(enabled) or "(none)"
    for special, words in SPECIAL.items():
        if " ".join(t for t, _ in tokens) in {fold(w) for w in words}:
            return {"status": "special", "action": special, "args": "", "via": "special", "candidates": [], "message": ""}
    actions = index["actions"]
    exact = {n: [fold(n.replace("-", " "))] + [fold(p) for p in _phrases(a)] for n, a in actions.items()}
    synonyms = {n: [fold(s) for s in a["synonyms"]] for n, a in actions.items()}
    for via, table, prefix in (("alias", exact, True), ("synonym", synonyms, False)):
        names, spans = _find(tokens, table, prefix)
        if len(names) > 1:
            choices = ", ".join(f"{n}{'' if n in enabled else ' (disabled here)'}" for n in names)
            return {"status": "ambiguous", "args": "", "via": via, "candidates": names,
                    "message": f"'{raw}' matches more than one action: {choices}. Nothing was run; repeat with one of the names."}
        if names:
            name = names[0]
            first, last = spans[name]
            args = " ".join(raw_words[:first] + raw_words[last + 1:])
            if name not in enabled:
                if actions[name]["projects"]:
                    why = f"Action '{name}' is limited to the project {', '.join(actions[name]['projects'])}; it is not available here."
                else:
                    why = f"Action '{name}' is disabled in this project; enable it in the configurator (/sox configure)."
                return {"status": "disabled", "action": name, "args": args, "via": via, "candidates": [name], "message": why}
            return {"status": "ok", "action": name, "args": args, "via": via, "candidates": [name], "message": ""}
    return {"status": "unknown", "args": "", "via": "", "candidates": [],
            "message": f"Unknown action '{raw}'. Nothing was run and nothing was guessed. Actions available in this project: {available}. "
                       "(/sox list shows what each one does.)"}


def format_list(index: dict, enabled: list[str]) -> list[str]:
    lines = ["Actions available in this project (/sox <action> or any alias):"]
    for name in enabled:
        action = index["actions"][name]
        extra = ", ".join(action["aliases"]["en"][:1] + action["aliases"]["pl"][:1])
        lines.append(f"- {name}: {action['summary']} [{extra}]")
    off = [n for n, a in index["actions"].items() if n not in enabled and not a["projects"]]   # a limited action is not listed elsewhere
    if off:
        lines.append(f"Disabled in this project: {', '.join(off)} (enable them in the configurator, /sox configure).")
    lines.append("Also: /sox configure (project configurator, phase 5).")
    return lines
