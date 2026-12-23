"""Snapshot of what the configurator serves and what the compiler builds, to compare before and after a refactor.

  snapshot.py save FILE          write the snapshot of this checkout (machine state included, so keep it out of git)
  snapshot.py diff OLD NEW       print the paths that differ; exit 1 when any do
Spec: docs/specs/single-source/SPEC.md (stage 1). Stdlib only."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "modules" / "tools" / "scripts"))

# change on every read or with every edit of a source file, so they say nothing about behaviour
VOLATILE = {"hash", "hashes", "size_gb", "mtime", "generated_at"}
SHOWN_DIFFS = 80


def _clean(value: object) -> object:
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items() if k not in VOLATILE}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, set):
        return sorted(_clean(v) for v in value)
    if isinstance(value, Path):
        return value.as_posix()
    return value


def _try(call):
    try:
        return _clean(call())
    except Exception as exc:                      # a failing part is part of the picture too
        return {"raised": f"{type(exc).__name__}: {exc}"}


def _page() -> dict:
    import configurator
    import presets
    out = {}
    sessions = {"home": configurator.Session(ROOT), "defaults": configurator.Session(ROOT, defaults=True)}
    for key in presets.project_keys(None):
        sessions[f"project:{key}"] = _try(lambda k=key: sessions["home"].sibling(k))
    for name, session in sessions.items():
        if isinstance(session, dict):
            out[name] = session
            continue
        out[name] = {"state": _try(session.state), "details": _try(session.details)}
    for row in presets.list_presets(None):
        ident = row["id"]
        out[f"preset:{ident}"] = _try(lambda i=ident: sessions["home"].preset_view({"preset": i}))
    return out


def _compiled() -> dict:
    import compiler
    wide = compiler.leveled_global(None)
    out = {"global": _try(lambda: compiler.render_global(wide + compiler.switched_off_note(wide, compiler.builtin_levels(None)["per_project"], None)))}
    for key, argument in compiler.project_targets(None):
        def one(argument=argument):
            pkey, items = compiler.project_sources(argument, None)
            items = compiler.apply_levels(items, compiler.load_from_values(compiler.config_values(argument, None)), "project",
                                          {i["id"] for i in wide if "id" in i}, compiler.builtin_levels(None))
            return {"text": compiler.render_project(pkey, items, "rules"), "rules": compiler.rule_files(items),
                    "digest": compiler.render_digest(pkey, items, "CLAUDE.md", compiler.global_sources(None))}
        out[f"project:{key}"] = _try(one)
    return out


def _install() -> dict:
    import actions
    import core
    import install
    import installdata
    return {"hooks": _try(lambda: installdata.hooks(None)), "plugins": _try(lambda: installdata.plugins(None)),
            "packs": _try(lambda: installdata.packs(None)), "settings": _try(lambda: install.settings_fragment("python")),
            "codex": _try(install.codex_agents_md), "actions": _try(lambda: actions.build(None)),
            "values": _try(lambda: core.resolve(ROOT, None)["values"])}


def take() -> dict:
    return {"page": _page(), "compiled": _compiled(), "install": _install()}


def differences(old: object, new: object, at: str = "") -> list[str]:
    if type(old) is not type(new):
        return [f"{at}: {json.dumps(old, ensure_ascii=False)[:120]} -> {json.dumps(new, ensure_ascii=False)[:120]}"]
    if isinstance(old, dict):
        out = [f"{at}.{k}: removed" for k in old if k not in new] + [f"{at}.{k}: added {json.dumps(new[k], ensure_ascii=False)[:120]}" for k in new if k not in old]
        for key in old:
            if key in new:
                out += differences(old[key], new[key], f"{at}.{key}")
        return out
    if isinstance(old, list):
        if len(old) != len(new):
            return [f"{at}: {len(old)} items -> {len(new)}"] + [d for i, (a, b) in enumerate(zip(old, new)) for d in differences(a, b, f"{at}[{i}]")][:5]
        return [d for i, (a, b) in enumerate(zip(old, new)) for d in differences(a, b, f"{at}[{i}]")]
    if old != new:
        return [f"{at}: {json.dumps(old, ensure_ascii=False)[:120]} -> {json.dumps(new, ensure_ascii=False)[:120]}"]
    return []


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 2 and args[0] == "save":
        target = Path(args[1])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(take(), indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8", newline="\n")
        print(f"written: {target}")
        return 0
    if len(args) == 3 and args[0] == "diff":
        found = differences(*(json.loads(Path(p).read_text(encoding="utf-8")) for p in args[1:]))
        for line in found[:SHOWN_DIFFS]:
            print(line)
        print(f"{len(found)} differences")
        return 1 if found else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
