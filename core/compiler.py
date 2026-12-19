"""Compiler: turns the SocratexAI layers into plain instruction files under compiled/ (see docs/specs/compiled-config/SPEC.md).

compiled/_GLOBAL/CLAUDE.md   machine-wide part: core rules, style, Claude rules, profile, enabled extensions
compiled/<key>/CLAUDE.md     project part only: preferences, group, project knowledge (no copy of _GLOBAL)
compiled/<key>/DIGEST.md     short form the SessionStart hook injects when the project part is over LIMIT chars
compiled/<dir>/manifest.json hash of all sources; an unchanged hash means nothing is written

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

VERSION = 1
LIMIT = 9000                      # chars the hook may inject whole (the hook context cap is about 10,000; measured)
GLOBAL_KEY = "_GLOBAL"
CHARS_PER_TOKEN = 4               # rough estimate; real tokenizers differ by language and content

# (path relative to the SocratexAI root, why). The order is the reading order.
GLOBAL_FILES = [
    ("defaults/RULES.md", "core rules"),
    ("defaults/STYLE.md", "reply style"),
    ("defaults/DIRECTIVES.json", "which rule document applies to what you do"),
    ("claude/CLAUDE.md", "Claude-specific rules"),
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

def global_sources(root: Path | None = None) -> list[dict]:
    """[{file, why, text}] for the machine-wide part; text is None for a missing file. Extension lines come last."""
    base = _base(root)
    items = [{"file": str(base / rel), "why": why, "text": _read(base / rel)} for rel, why in GLOBAL_FILES]
    try:
        lines = core.extension_block(core.resolve(None, root)["values"], root)
    except core.ConfigError as exc:
        raise CompileError(f"config: {exc}") from exc
    if lines:
        items.append({"file": "(config) extensions", "why": "enabled extensions", "text": "\n".join(lines)})
    return items


def project_sources(project: str, root: Path | None = None) -> tuple[str, list[dict]]:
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
        items.append({"file": row["file"], "why": row["why"], "layer": row["layer"], "text": text,
                      "inline": path.name not in REFERENCE_NAMES})
    extra = []
    repo, _ = knowledge._split_project_arg(project)
    if repo is not None:
        import standards
        try:
            extra = standards.context_lines(core.resolve(project, root)["values"].get("code_standard"), root)
        except (standards.StandardsError, core.ConfigError) as exc:
            raise CompileError(f"code_standard: {exc}") from exc
    if extra:
        items.append({"file": "(config) code_standard", "why": "code standard modules", "layer": "project",
                      "text": "\n".join(extra), "inline": True})
    key = result["project"]["key"] or (repo.name if repo else str(project))
    return key, items


def sources_hash(kind: str, items: list[dict]) -> str:
    rows = [[i["file"], _sha(i["text"]), bool(i.get("inline", True))] for i in items]
    return hashlib.sha256(json.dumps([VERSION, kind, rows], ensure_ascii=False).encode("utf-8")).hexdigest()


# ---------- rendering (pure: no disk access) ----------

def render_global(items: list[dict]) -> str:
    parts = ["# SocratexAI compiled: global", "",
             "Machine-wide rules, generated by `sox compile --global`. Do not edit; change the sources and recompile."]
    for item in items:
        if item["text"] is None:
            continue
        body = _strip_frontmatter(item["text"]).strip()
        parts += ["", f"## {Path(item['file']).name if item['file'].startswith('/') else item['file']} - {item['why']}", "", body]
    return "\n".join(parts).rstrip() + "\n"


def render_project(key: str, items: list[dict]) -> str:
    parts = [f"# SocratexAI compiled: {key}", "",
             "Project layers only (preferences, group, project knowledge); a later section wins on conflict. "
             "Machine-wide rules are in compiled/_GLOBAL/CLAUDE.md and are not repeated here."]
    reference = []
    for item in items:
        if item["text"] is None:
            continue
        if not item["inline"]:
            reference.append(f"- {item['file']} - {item['why']}")
            continue
        title = Path(item["file"]).name if item["file"].startswith("/") else item["file"]
        parts += ["", f"## [{item['layer']}] {title} - {item['why']}", "", _strip_frontmatter(item["text"]).strip()]
    if reference:
        parts += ["", "## Reference files (read on demand, not inlined)", ""] + reference
    return "\n".join(parts).rstrip() + "\n"


def render_digest(key: str, items: list[dict], full_path: str, global_items: list[dict]) -> str:
    """Short form (<= LIMIT chars): safety, routing, style from the core rules, then the list of project files."""
    rules = next((i["text"] for i in global_items if i["file"].endswith("defaults/RULES.md") and i["text"]), "")
    style = next((i["text"] for i in global_items if i["file"].endswith("defaults/STYLE.md") and i["text"]), "")
    head = [f"# SocratexAI digest: {key}", "",
            f"The full project instructions are too long to inject ({LIMIT}+ chars). Read them on demand: {full_path}",
            "Read the full file before work that touches project rules, deviations or domain facts."]
    blocks = [_section(rules, "Safety"), _section(rules, "Model routing"), _section(style, "Shape")]
    files = [f"- [{i['layer']}] {i['file']} ({len(i['text'])} chars){'' if i['inline'] else ' reference'}"
             for i in items if i["text"] is not None]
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


def compile_global(root: Path | None = None, force: bool = False) -> dict:
    items = global_sources(root)
    text = render_global(items)
    manifest = {"version": VERSION, "kind": "global", "hash": sources_hash("global", items), "chars": len(text),
                "sources": [{"file": i["file"], "sha256": _sha(i["text"])} for i in items]}
    folder = compiled_dir(root) / GLOBAL_KEY
    changed = _store(folder, {"CLAUDE.md": text}, manifest, force)
    return {"key": GLOBAL_KEY, "dir": str(folder), "changed": changed, "chars": len(text), "file": str(folder / "CLAUDE.md")}


def compile_project(project: str, root: Path | None = None, force: bool = False) -> dict:
    """Compile the project part (and refresh _GLOBAL). Raises CompileError; on error nothing of the project is touched."""
    key, items = project_sources(project, root)
    glob = compile_global(root, force)
    folder = compiled_dir(root) / _safe_dir_name(key)
    text = render_project(key, items)
    digest = render_digest(key, items, str(folder / "CLAUDE.md"), global_sources(root))
    manifest = {"version": VERSION, "kind": "project", "project": key, "hash": sources_hash("project:" + key, items),
                "chars": len(text), "digest_chars": len(digest), "limit": LIMIT,
                "sources": [{"file": i["file"], "sha256": _sha(i["text"]), "inline": i["inline"]} for i in items]}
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
    glob = render_global(global_sources(root))
    pkey, items = project_sources(argument, root)
    part = render_project(pkey, items)
    digest = render_digest(pkey, items, "<compiled>/CLAUDE.md", global_sources(root))
    return {"key": key, "before": always + listed, "global": len(glob), "project": len(part), "digest": len(digest),
            "after": len(glob) + len(part), "fits": len(part) <= LIMIT,
            "after_injected": len(glob) + (len(part) if len(part) <= LIMIT else len(digest))}


def measure_all(root: Path | None = None) -> list[dict]:
    return [measure_project(key, argument, root) for key, argument in project_targets(root)]


def format_report(rows: list[dict], date: str) -> str:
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
    return "\n".join(lines) + "\n"
