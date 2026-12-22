"""Options of the configurator: profiles, extensions and packs with their state, their source and how a project changes them.

A list key (`extensions`, `profiles`) is stored in a project config as one of three shapes, which the page calls a mode:
  default   key absent: the lower layers decide
  append    {"$append": [...], "$remove": [...]}: the project adds to or drops from the lower layers
  replace   a plain list: the project decides alone
`plan` turns the wanted set of names into that shape and `verify` proves the merged result equals the wanted set, so a wrong
guess about the lower layers can never be saved. Packs are not config: they change the machine, so they only get a plan
(the pack's own `--plan` output) and an apply that runs the pack script after a backup. Stdlib only."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import extensions as ext
import hookswitch
import installdata
import manifest

ROOT = Path(__file__).resolve().parents[1]
LISTS = ("extensions", "profiles")
MAPS = ("hooks", "profile_variants")                   # name -> value keys: only the names changed in a request are written
MODES = ("default", "append", "replace")
NOT_VARIANTS = {"setup", "tests", "data"}


def variants_of(profile_dir: Path) -> list[str]:
    """Variant folders of a profile: one rule for the page and for the profile's own tools (no dot or dunder folders, no helper folders)."""
    return sorted(p.name for p in Path(profile_dir).iterdir()
                  if p.is_dir() and p.name not in NOT_VARIANTS and not p.name.startswith((".", "_")))
SUFFIXES = ("-tool", "-sync")


class OptionsError(Exception):
    """The request cannot be honoured (message says why)."""


def stem(name: str) -> str:
    """advisor-tool -> advisor: names that differ only by a suffix are providers of the same function."""
    for suffix in SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)]
    return name


def _base(root: Path | None) -> Path:
    return Path(root) if root else ROOT


def mode_of(raw: object) -> str:
    """How the project config stores one list key."""
    if raw is None:
        return "default"
    if isinstance(raw, list):
        return "replace"
    if isinstance(raw, dict) and set(raw) <= {"$append", "$remove"}:
        return "append"
    raise OptionsError("the key has a shape the page cannot edit (use a list or $append/$remove); change it by hand")


def _front(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    match = re.match(r"---\n(.*?)\n---", text, re.S)
    out = {}
    for line in (match.group(1).splitlines() if match else []):
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


def profiles(root: Path | None = None) -> dict[str, dict]:
    found = {}
    folder = _base(root) / "modules" / "profiles"
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        if not path.is_dir():
            continue
        front = _front(path / "README.md")
        variants = variants_of(path)
        found[path.name] = {"summary": front.get("description") or "No description.", "variants": variants}
    return found


def packs(root: Path | None = None) -> dict[str, dict]:
    found = {}
    for path in sorted((_base(root) / "packs").glob("*/pack.json")):
        meta = json.loads(path.read_text(encoding="utf-8"))
        data = installdata.packs(root).get(meta["name"], {})      # what an install does lives in the manifest entry
        scripts = data.get("scripts", {})
        found[meta["name"]] = {"what": meta.get("what", ""), "when": meta.get("when", ""), "changes_config": bool(data.get("changes_config")),
                               "installs": list(data.get("installs", [])), "skills": list(meta.get("skills", [])),
                               "has_install": bool(scripts.get("install")) and (path.parent / scripts["install"]).is_file(),
                               "has_remove": bool(scripts.get("remove")) and (path.parent / scripts["remove"]).is_file()}
    return found


def _installed(root: Path | None, name: str, meta: dict) -> bool | None:
    """True when an old-style skill link is present; otherwise None: since skills became actions of `sox`, an install links
    nothing, so "not installed" cannot be told from "installed without a marker"."""
    if not meta["skills"]:
        return None
    sys.path.insert(0, str(_base(root) / "core"))
    import packskills
    return True if packskills.installed(_base(root) / "packs" / name) else None


def default_profiles(root: Path | None = None) -> list[str]:
    chosen = manifest.option_defaults("profile", root)
    return [n for n in sorted(profiles(root)) if chosen.get(n)]


def list_state(raw: dict, effective: dict, root: Path | None = None) -> dict:
    """Per list key: mode, wanted names now, base (what the lower layers give), and the appended/removed names."""
    out = {}
    manifests = ext.load_manifests(root)
    defaults = {"extensions": ext.default_enabled(root), "profiles": default_profiles(root)}
    for key in LISTS:
        value = raw.get(key)
        mode = mode_of(value)
        now = list(dict.fromkeys(effective.get(key, defaults[key])))
        added = list(dict.fromkeys(value.get("$append", []))) if mode == "append" else []
        dropped = list(dict.fromkeys(value.get("$remove", []))) if mode == "append" else []
        if mode == "default":
            base = now
        elif mode == "append":
            base = [n for n in now if n not in added] + [n for n in dropped if n not in now]
        else:
            base = defaults[key]                                   # the lower layers are not known once a list replaces them
        out[key] = {"mode": mode, "enabled": now, "base": base, "appended": added, "removed": dropped,
                    "known": sorted(manifests) if key == "extensions" else sorted(profiles(root))}
    for key in MAPS:
        stored = raw.get(key)
        if stored is not None and not isinstance(stored, dict):
            raise OptionsError(f"{key}: the project config has a shape the page cannot edit (use an object); change it by hand")
        out[key] = {"values": dict(effective.get(key) or {}), "set": sorted(stored or {}),
                    "known": hookswitch.switchable(root) if key == "hooks" else {n: p["variants"] for n, p in profiles(root).items() if p["variants"]}}
    return out


def rows(state: dict, root: Path | None = None) -> list[dict]:
    """One row per option with the facts the page shows; `group` joins providers of one function."""
    on = {k: set(state[k]["enabled"]) for k in LISTS}
    out = []
    chosen = state["profile_variants"]
    for name, meta in profiles(root).items():
        out.append({"kind": "profile", "id": name, "title": name, "summary": meta["summary"], "variants": meta["variants"], "source": "SocratexAI",
                    "group": stem(name), "enabled": name in on["profiles"], "origin": _origin(state["profiles"], name),
                    "control": "toggle", "category": "profile", "variant": chosen["values"].get(name, ""),
                    "variant_origin": "project" if name in chosen["set"] else "default"})
    hooks = state["hooks"]
    wiring = installdata.hooks(root)
    for meta in hookswitch.inventory(root):
        name = meta["name"]
        default = hookswitch.default_of(name, root)
        out.append({"kind": "hook", "id": name, "title": name, "summary": meta["summary"], "event": wiring.get(name, {}).get("event", ""), "wired": bool(wiring.get(name, {}).get("wired")),
                    "source": "SocratexAI", "group": name, "control": "switch" if meta["switch"] else "locked", "locked": meta.get("locked", ""), "owner_info": meta.get("owner_info", []),
                    "enabled": hooks["values"].get(name, default) is not False if meta["switch"] else True,
                    "origin": "project" if name in hooks["set"] else "default", "category": "hook"})
    defaults_on = set(ext.default_enabled(root))
    verdicts, reasons = ext.ledger_verdicts(root), ext.ledger_reasons(root)
    for name, meta in ext.load_manifests(_base(root)).items():
        out.append({"verdict": verdicts.get(meta.get("ledger"), ""), "reason": reasons.get(meta.get("ledger"), []), "kind": "extension", "id": name, "title": name, "summary": meta["when_to_use"], "category": meta["category"],
                    "status": meta["status"], "ext_kind": meta["kind"], "source": meta["source"].get("id") or meta["source"].get("url", ""),
                    "group": stem(name), "enabled": name in on["extensions"], "default": name in defaults_on,
                    "origin": _origin(state["extensions"], name), "control": "toggle", "context": meta["context_cost"]["level"], "context_note": meta["context_cost"]["note"]})
    for name, meta in packs(root).items():
        out.append({"kind": "pack", "id": name, "title": name, "summary": meta["what"], "when": meta["when"], "source": "SocratexAI",
                    "group": stem(name), "enabled": _installed(root, name, meta), "origin": "machine", "control": "install",
                    "changes_config": meta["changes_config"], "installs": meta["installs"],
                    "can_install": meta["has_install"], "can_remove": meta["has_remove"], "category": "pack"})
    return _with_entries(out, root)


def _with_entries(rows: list[dict], root: Path | None) -> list[dict]:
    """The text of an option comes from its manifest entry (title, description), the plain source text where it has none; `editable`
    is added only to a row whose entry is not editable (the page shows no control for it)."""
    try:
        texts = manifest.option_texts(root)
        entries = manifest.light(root)
    except manifest.ManifestError:
        return rows
    for row in rows:
        if row["kind"] not in manifest.OPTION_KINDS + ("pack",):
            continue
        ident = manifest.entry_id(row["kind"], row["id"])
        own = texts.get(ident, {})
        row["title"], row["summary"] = own.get("title", row["title"]), own.get("description", row["summary"])
        row["covers"] = own.get("covers", [])
        if entries.get(ident, {}).get("editable") is False and row.get("control") != "locked":
            row["editable"] = False
    return rows


def _origin(entry: dict, name: str) -> str:
    if name in entry["appended"]:
        return "append"
    if name in entry["removed"]:
        return "remove"
    return "replace" if entry["mode"] == "replace" else "default"


# ---------- writing ----------

def wanted_shape(mode: str, enabled: list[str], base: list[str]) -> object:
    """The value to store under the key, or None to delete the key."""
    if mode == "default":
        return None
    if mode == "replace":
        return list(dict.fromkeys(enabled))
    add = [n for n in dict.fromkeys(enabled) if n not in base]
    drop = [n for n in dict.fromkeys(base) if n not in enabled]
    value = {}
    if drop:
        value["$remove"] = drop
    if add:
        value["$append"] = add
    return value or None


def plan(raw: dict, state: dict, request: dict) -> tuple[dict, list[str]]:
    """`request` is {extensions: {mode, enabled}, profiles: {mode, enabled}} (a key may be missing). Returns the new project
    config data and one human line per change; raises OptionsError for an unknown name, a bad mode or a default that differs."""
    data = dict(raw)
    lines = []
    for key in LISTS:
        if key not in request:
            continue
        ask = request[key]
        if not isinstance(ask, dict) or ask.get("mode") not in MODES or not isinstance(ask.get("enabled"), list) \
                or not all(isinstance(n, str) for n in ask["enabled"]):
            raise OptionsError(f"{key}: expected {{mode: default|append|replace, enabled: [names]}}")
        stray = sorted(set(ask["enabled"]) - set(state[key]["known"]))
        if stray:
            raise OptionsError(f"{key}: unknown name(s): {', '.join(stray)}")
        mode, base = ask["mode"], state[key]["base"]
        if mode == "default" and set(ask["enabled"]) != set(base):
            raise OptionsError(f"{key}: mode default cannot keep changes; pick append or replace")
        shape = wanted_shape(mode, ask["enabled"], base)
        if shape == raw.get(key):
            continue
        if shape is None:
            data.pop(key, None)
        else:
            data[key] = shape
        was, now = set(state[key]["enabled"]), set(ask["enabled"])
        lines.append(f"{key}: mode {state[key]['mode']} -> {mode}" if state[key]["mode"] != mode else f"{key}: mode stays {mode}")
        for name in sorted(now - was):
            lines.append(f"  + enable {name}")
        for name in sorted(was - now):
            lines.append(f"  - disable {name}")
    for key in MAPS:
        if key not in request:
            continue
        ask, known = request[key], state[key]["known"]
        if not isinstance(ask, dict):
            raise OptionsError(f"{key}: expected an object of {{name: value}}")
        stored = dict(raw.get(key) or {})
        for name, want in ask.items():
            if name not in known:
                raise OptionsError(f"{key}: unknown name '{name}'" + (" (the safety hooks have no switch)" if key == "hooks" else ""))
            if key == "hooks":
                if want is None:                            # back to the default: drop the project's own switch
                    if name in stored:
                        stored.pop(name)
                        lines.append(f"hooks.{name}: project switch removed (the default applies)")
                    continue
                if not isinstance(want, bool):
                    raise OptionsError(f"hooks.{name} must be true, false or null (back to default)")
                now = state[key]["values"].get(name, True) is not False
            else:
                if not isinstance(want, str) or (want and want not in known[name]):
                    raise OptionsError(f"profile_variants.{name}: '{want}' is not a variant of {name}")
                now = state[key]["values"].get(name, "")
            if want == now:
                continue                                    # only what changed is written
            if key == "profile_variants" and not want:
                stored.pop(name, None)
            else:
                stored[name] = want
            shown = (lambda v: ("on" if v else "off") if key == "hooks" else (v or "(none)"))
            lines.append(f"{key}.{name}: {shown(now)} -> {shown(want)}")
        if stored != (raw.get(key) or {}):
            data = {**data, key: stored} if stored else {k: v for k, v in data.items() if k != key}
    return data, lines


def verify(effective: dict, request: dict) -> list[str]:
    """Differences between the merged config after the write and what was asked (empty: the write did what was meant)."""
    problems = []
    for key in LISTS:
        if key in request and set(effective.get(key, [])) != set(request[key]["enabled"]):
            problems.append(f"{key}: the merged result is {sorted(set(effective.get(key, [])))}, expected {sorted(set(request[key]['enabled']))}")
    for key in MAPS:
        for name, want in (request.get(key) or {}).items():
            if want is None:
                continue                                    # default: the lower layers decide, nothing to compare
            got = (effective.get(key) or {}).get(name, True if key == "hooks" else "")
            if got != want:
                problems.append(f"{key}.{name}: the merged result is {got!r}, expected {want!r} (a lower layer may set it)")
    return problems


def plan_id(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


# ---------- packs ----------

def pack_run(root: Path | None, name: str, action: str, apply: bool) -> tuple[int, str]:
    """Runs `core/pack.py install|remove <name>` (plan by default; with --yes it backs up first). Returns (exit code, output)."""
    if action not in ("install", "remove"):
        raise OptionsError("action must be install or remove")
    meta = packs(root)
    if name not in meta:
        raise OptionsError(f"unknown pack: {name}")
    if not meta[name]["has_install" if action == "install" else "has_remove"]:
        raise OptionsError(f"pack {name} has no {action} script")
    cmd = [sys.executable, str(_base(root) / "core" / "pack.py"), action, name] + (["--yes"] if apply else [])
    done = subprocess.run(cmd, cwd=_base(root), capture_output=True, text=True, timeout=300)
    return done.returncode, (done.stdout + done.stderr).strip()
