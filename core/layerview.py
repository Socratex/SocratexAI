"""The layers behind the PRESET and PROJECT tabs of the configurator (docs/specs/configurator-presets/SPEC.md).

Every chain item has one key, the same in both tabs:
    rule:<id>                     load level (always, on-demand, off) of a rule or whole file
    level-group:<g>, level-layer:<l>   load level of a rule group or layer
    rules-choice                  {mode, groups, ids} of compile.rules
    action:<id>, ext:<name>, profile:<name>, hook:<name>   on or off
    variant:<profile>             variant name
    flow:small_tasks, flow:doc_channels, flow:files.<kind>   Flow settings
    flow:channels                 documentation channels (project only: they have no default)
An item carries its value per stage of the chain; `change` writes or removes one key of one layer's file. Removing never writes
the inherited value. Stdlib only."""

from __future__ import annotations

import json
from pathlib import Path

import actions as action_registry
import compiler
import core
import extensions
import flowcfg
import hookswitch
import knowledge
import manifest
import options
import presets

STAGES = ("socratex", "preset", "group", "repo", "project")
_ABOVE = {"socratex": ("local", "preset"), "preset": (), "group": (), "repo": (), "project": ()}
_SKIPPED = {"socratex": ("group", "project", "project-private"), "preset": ("group", "project", "project-private"),
            "group": ("project", "project-private"), "repo": ("project-private",), "project": ()}
PRESET_LAYERS = ("preference",)                 # rule sources every project has, so a preset may set their level
LIST_KEYS = {"ext": "extensions", "profile": "profiles"}


class Rejected(Exception):
    """A change that names nothing, is locked or has a bad value; `problems` holds one line per change."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class Context:
    """What is the same for every stage of one page: the project's rules, the registries and what is locked."""

    def __init__(self, repo: Path, root: Path | None, key: str) -> None:
        self.repo, self.root, self.key = repo, root, key
        self.base = Path(root) if root else knowledge.ROOT
        self.data_dir = knowledge.data_dir_quiet(key, root, repo)
        wide = compiler.leveled_global(root)
        _key, mine = compiler.project_sources(str(repo), root)
        builtin = compiler.builtin_levels(root)
        wide_ids = {i["id"] for i in wide if "id" in i}
        self.items = compiler.apply_levels(mine, {}, "project", wide_ids, builtin)
        self.wide, self.builtin, self.wide_ids = wide, builtin, wide_ids
        self.mine = mine
        self.soft = builtin["per_project"] & wide_ids
        self.rules = {i["id"]: i for i in self.items if "id" in i and i.get("inline", True) and i["text"] is not None
                      and not i["source"].startswith("(") and not i["id"].startswith("override.")}
        self.index = action_registry.build(root) if (self.base / action_registry.META_PATH).is_file() else {"actions": {}}
        self.actions = [i for i, a in self.index["actions"].items() if action_registry.available_here(a, repo, root)]
        self.extensions = sorted(extensions.load_manifests(root))
        self.profiles = options.profiles(root)
        self.variants = {n: p["variants"] for n, p in self.profiles.items() if p["variants"]}
        self.hooks = hookswitch.switchable(root)
        self.locked_ids = manifest.locked_ids(root)
        self.locked = {kind: manifest.option_locked(kind, root) for kind in ("extension", "profile", "hook")}
        self.locked_flow = manifest.flow_locked(root)
        self.entries = manifest.light(root)

    # ----- what exists -----

    def keys(self) -> list[str]:
        rules = list(self.rules) + sorted(self.soft)
        groups = sorted({i["group"] for i in self.rules.values() if "group" in i})
        layers = sorted({i.get("layer", "global") for i in self.rules.values()})
        return ([f"rule:{r}" for r in rules] + [f"level-group:{g}" for g in groups] + [f"level-layer:{x}" for x in layers]
                + ["rules-choice"] + [f"action:{a}" for a in self.actions] + [f"ext:{n}" for n in self.extensions]
                + [f"profile:{n}" for n in sorted(self.profiles)] + [f"variant:{n}" for n in sorted(self.variants)]
                + [f"hook:{n}" for n in self.hooks] + ["flow:small_tasks", "flow:doc_channels"]
                + [f"flow:files.{k}" for k in flowcfg.KINDS] + ["flow:channels"])

    def presettable(self, key: str) -> bool:
        kind, _, name = key.partition(":")
        if key == "flow:channels":
            return False
        if kind == "rule":
            return name in self.soft or self.rules[name].get("layer") in PRESET_LAYERS
        if kind == "level-group":
            return any(i.get("group") == name and i.get("layer") in PRESET_LAYERS for i in self.rules.values())
        if kind == "level-layer":
            return name in PRESET_LAYERS
        return True

    def manifest_id(self, key: str) -> str | None:
        """The manifest entry whose `default` holds the SocratexAI value of an item; None when the manifest cannot hold it."""
        kind, _, name = key.partition(":")
        if kind == "flow":
            ident, wanted = manifest.entry_id("flow-setting", name), "flow-setting"
        elif kind in ("ext", "profile", "hook"):
            wanted = {"ext": "extension"}.get(kind, kind)
            ident = manifest.entry_id(wanted, name)
        elif kind in ("rule", "action"):
            ident, wanted = name, kind
        else:
            return None
        return ident if (self.entries.get(ident) or {}).get("kind") == wanted else None

    def editable(self, key: str) -> bool:
        kind, _, name = key.partition(":")
        if kind in ("rule", "action"):
            return name not in self.locked_ids
        if kind in ("ext", "profile", "hook"):
            return name not in self.locked[{"ext": "extension"}.get(kind, kind)]
        if kind == "variant":
            return name not in self.locked["profile"]
        if kind == "flow":
            return name not in self.locked_flow
        return True

    # ----- values -----

    def resolved(self, stage: str, preset: str) -> dict:
        """Merged config values of the chain up to and including `stage`."""
        return core.resolve(self.repo, self.root, preset=preset, skip=_SKIPPED[stage] + _ABOVE[stage])["values"]

    def values(self, values: dict, with_files: bool) -> dict:
        """{key: value} of every item for merged config `values`; `with_files` adds the two Flow files of the project."""
        known = set(self.rules) | self.wide_ids
        load = compiler.load_from_values(values)
        groups = {i["group"] for i in self.rules.values() if "group" in i}
        layers = {i.get("layer", "global") for i in self.rules.values()}
        chosen = {"ids": {k: v for k, v in load["ids"].items() if k in known and (k not in self.wide_ids or k in self.soft)
                          and not (k in self.soft and v == "on-demand")},
                  "groups": {k: v for k, v in load["groups"].items() if k in groups},
                  "layers": {k: v for k, v in load["layers"].items() if k in layers}}
        levels = {i["id"]: i["level"] for i in compiler.apply_levels(self.mine, chosen, "project", self.wide_ids, dict(self.builtin, notes=[]))
                  if "id" in i}
        off = compiler._off_ids(self.wide, chosen, self.soft)  # noqa: SLF001
        out: dict = {f"rule:{r}": levels[r] for r in self.rules}
        out.update({f"rule:{r}": "off" if r in off else "always" for r in self.soft})
        out.update({f"level-group:{g}": load["groups"].get(g, "") for g in groups})
        out.update({f"level-layer:{x}": load["layers"].get(x, "") for x in layers})
        out["rules-choice"] = compiler.choice_from_values(values)
        on = set(action_registry.enabled_ids(values, self.index, self.repo, self.root)) if self.actions else set()
        out.update({f"action:{a}": a in on for a in self.actions})
        out.update({f"ext:{n}": n in values.get("extensions", []) for n in self.extensions})
        out.update({f"profile:{n}": n in values.get("profiles", []) for n in self.profiles})
        out.update({f"variant:{n}": (values.get("profile_variants") or {}).get(n, "") for n in self.variants})
        hooks = values.get("hooks") or {}
        out.update({f"hook:{n}": hooks.get(n, hookswitch.default_of(n, self.root)) is not False for n in self.hooks})
        settings = flowcfg.settings(values, self.root)
        out.update({f"flow:{n}": v for n, v in settings.items()})
        folder = self.data_dir if with_files else self.base / "state" / "no-project"   # no file there: config values only
        policy = flowcfg.load_policy(folder, self.root, values)
        out.update({f"flow:files.{k}": v for k, v in policy.items()})
        out["flow:channels"] = flowcfg.load_channels(self.data_dir) if with_files else []
        return out

    # ----- what one layer sets itself -----

    def own(self, data: dict, project_files: bool = False, folder: Path | None = None) -> set[str]:
        """Keys a layer file sets; `project_files` adds what the two Flow files in `folder` (default: of this project) set."""
        out: set[str] = set()
        section = data.get("compile") or {}
        load = section.get("load") or {}
        out |= {f"rule:{k}" for k in load.get("ids") or {}}
        out |= {f"level-group:{k}" for k in load.get("groups") or {}}
        out |= {f"level-layer:{k}" for k in load.get("layers") or {}}
        if "rules" in section:
            out.add("rules-choice")
        acts = section.get("actions") or {}
        out |= {f"action:{a}" for a in (self.actions if "enabled" in acts else acts.get("switches") or {})}
        for kind, name in LIST_KEYS.items():
            value = data.get(name)
            if value is None:
                continue
            if isinstance(value, dict) and set(value) <= {"$append", "$remove"}:
                named = [*value.get("$append", []), *value.get("$remove", [])]
            else:
                named = self.extensions if kind == "ext" else list(self.profiles)
            out |= {f"{kind}:{n}" for n in named}
        out |= {f"variant:{n}" for n in data.get("profile_variants") or {}}
        out |= {f"hook:{n}" for n in data.get("hooks") or {}}
        flow = data.get("flow") or {}
        out |= {f"flow:{n}" for n in ("small_tasks", "doc_channels") if n in flow}
        out |= {f"flow:files.{k}" for k in flow.get("files") or {}}
        if project_files:
            folder = folder or self.data_dir
            policy = read_json(folder / flowcfg.FILES_NAME) or {}
            out |= {f"flow:files.{k}" for k in policy.get("files") or {}}
            if (folder / flowcfg.CHANNELS_NAME).is_file():
                out.add("flow:channels")
        return out


def read_json(path: Path) -> dict | None:
    """A layer file as it is written; None when there is none."""
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: top level must be an object")
    return data


def items(ctx: Context, view: str, assigned: str) -> list[dict]:
    """One row per chain item: {key, kind, editable, presettable, per_project, socratex, preset: {own, value} | None,
    project: {own, value, inherited, from}}. `preset` shows the preset `view`, `project` the chain of the `assigned` one."""
    socratex = ctx.values(ctx.resolved("socratex", assigned), False)
    viewed = ctx.values(ctx.resolved("preset", view), False)
    viewed_own = set() if view == presets.SOCRATEX else ctx.own(read_json(presets.path(view, ctx.root)) or {})
    group = knowledge.project_group(ctx.key, ctx.root)
    files = {"preset": [] if assigned == presets.SOCRATEX else [presets.path(assigned, ctx.root)],
             "group": [knowledge.group_config_path(g, ctx.base) for g in knowledge.group_chain(group, ctx.base)],
             "repo": [ctx.repo / ".socratex" / "config.json"]}
    stage_values, stage_own = [socratex], {}
    for stage in ("preset", "group", "repo"):
        stage_values.append(ctx.values(ctx.resolved(stage, assigned), False))
        stage_own[stage] = set().union(*[ctx.own(read_json(p) or {}) for p in files[stage]]) if files[stage] else set()
    full = ctx.values(ctx.resolved("project", assigned), True)
    mine = ctx.own(read_json(ctx.data_dir / "config.json") or {}, project_files=True)
    out = []
    for key in ctx.keys():
        source = "socratex"
        for stage, before, after in zip(("preset", "group", "repo"), stage_values, stage_values[1:]):
            if key in stage_own[stage] or before[key] != after[key]:
                source = stage
        can = ctx.presettable(key)
        kind, _, name = key.partition(":")
        row = {"key": key, "kind": kind, "editable": ctx.editable(key), "presettable": can, "socratex": socratex[key],
               "manifest": ctx.manifest_id(key) is not None,
               "preset": {"own": key in viewed_own, "value": viewed[key]} if can else None,
               "project": {"own": key in mine, "value": full[key], "inherited": stage_values[-1][key], "from": source}}
        if kind == "rule" and name in ctx.soft:
            row["per_project"] = True
        out.append(row)
    return out


# ---------- writing ----------

def _value_problem(ctx: Context, key: str, value: object) -> str | None:
    kind, _, name = key.partition(":")
    if kind == "rule" and name in ctx.soft:
        return None if value in ("always", "off") else "must be 'always' or 'off'"
    if kind in ("rule", "level-group", "level-layer"):
        return None if value in compiler.LEVELS else f"must be one of {list(compiler.LEVELS)}"
    if kind in ("action", "ext", "profile", "hook"):
        return None if isinstance(value, bool) else "must be true or false"
    if kind == "variant":
        return None if value == "" or value in ctx.variants[name] else "is not a variant of this profile"
    if key == "rules-choice":
        ok = isinstance(value, dict) and set(value) <= {"mode", "groups", "ids"} and value.get("mode") in compiler.MODES
        return None if ok else "must be {mode, groups, ids}"
    if key == "flow:small_tasks":
        return None if value in flowcfg.SMALL_TASKS else f"must be one of {list(flowcfg.SMALL_TASKS)}"
    if key == "flow:doc_channels":
        return None if value in flowcfg.CHANNEL_MODES else f"must be one of {list(flowcfg.CHANNEL_MODES)}"
    if key == "flow:channels":
        if not isinstance(value, list):
            return "must be a list"
        return "; ".join(flowcfg.validate_channels({"channels": value})) or None
    if not isinstance(value, dict) or set(value) != {"where", "path", "commit"}:
        return "must be {where, path, commit}"
    return "; ".join(flowcfg.validate_policy({"files": {name[len("files."):]: value}})) or None


def check(ctx: Context, changes: object, reset: object, preset: bool) -> tuple[dict, list[str]]:
    """The validated (set, reset) of a save; Rejected lists every bad, unknown or locked key."""
    if not isinstance(changes, dict) or not isinstance(reset, list) or not all(isinstance(k, str) for k in reset):
        raise Rejected(["body needs set: {key: value} and reset: [key]"])
    known, problems = set(ctx.keys()), []
    for key in [*changes, *reset]:
        if key not in known:
            problems.append(f"'{key}' is not an item of this page")
        elif not ctx.editable(key):
            problems.append(f"'{key}' is not editable (editable: false in {manifest.PATH})")
        elif preset and not ctx.presettable(key):
            problems.append(f"'{key}' belongs to the project; a preset cannot set it")
    if not problems:
        problems = [f"'{k}' {p}" for k, v in changes.items() if (p := _value_problem(ctx, k, v))]
    if problems:
        raise Rejected(problems)
    return changes, reset


def _put(data: dict, path: tuple[str, ...], value: object) -> None:
    """Set data[a][b]..; value None removes the key and then every object it leaves empty."""
    node = data
    for part in path[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            if value is None:
                return
            child = node[part] = {}
        node = child
    if value is None:
        node.pop(path[-1], None)
        if not node and len(path) > 1:
            _put(data, path[:-1], None)
    else:
        node[path[-1]] = value


def _put_member(data: dict, key: str, name: str, value: bool | None, inherited: set[str]) -> None:
    """Switch one name of a list key on or off with $append/$remove against `inherited`; None drops this layer's word on it."""
    current = data.get(key)
    if isinstance(current, dict) and set(current) <= {"$append", "$remove"}:
        add, drop = list(current.get("$append", [])), list(current.get("$remove", []))
    elif current is None:
        add, drop = [], []
    else:                                                     # a full list (or $delete): keep only what differs from below
        listed = current if isinstance(current, list) else []
        add, drop = [n for n in listed if n not in inherited], sorted(inherited - set(listed))
    add, drop = [n for n in add if n != name], [n for n in drop if n != name]
    if value is not None:
        (add if value else drop).append(name)
    shape = extensions._directive_value(add, drop)  # noqa: SLF001
    _put(data, (key,), shape)


def _put_action(ctx: Context, data: dict, name: str, value: bool | None, inherited: dict) -> None:
    section = (data.get("compile") or {}).get("actions") or {}
    if "enabled" in section:                                  # a full list becomes switches: only what differs from below
        listed = set(section["enabled"])
        switches = {a: a in listed for a in ctx.actions
                    if ctx.index["actions"][a]["editable"] and (a in listed) != inherited[f"action:{a}"]}
        _put(data, ("compile", "actions", "enabled"), None)
        _put(data, ("compile", "actions", "switches"), switches or None)
    _put(data, ("compile", "actions", "switches", name), value)


def change(ctx: Context, data: dict, changes: dict, reset: list[str], inherited: dict) -> dict:
    """`data` (a layer file) with the changes applied. `inherited` = the item values below this layer. Flow files and channels of a
    project are not part of it (see `project_files`)."""
    out = json.loads(json.dumps(data or {"schema_version": core.SUPPORTED_VERSION}))
    for key, value in [*((k, None) for k in reset), *changes.items()]:
        kind, _, name = key.partition(":")
        if kind == "rule":
            _put(out, ("compile", "load", "ids", name), value)
        elif kind in ("level-group", "level-layer"):
            _put(out, ("compile", "load", "groups" if kind == "level-group" else "layers", name), value)
        elif key == "rules-choice":
            _put(out, ("compile", "rules"), value)
        elif kind == "action":
            _put_action(ctx, out, name, value, inherited)
        elif kind in LIST_KEYS:
            names = ctx.extensions if kind == "ext" else ctx.profiles
            _put_member(out, LIST_KEYS[kind], name, value, {n for n in names if inherited[f"{kind}:{n}"]})
        elif kind == "variant":
            _put(out, ("profile_variants", name), value)
        elif kind == "hook":
            _put(out, ("hooks", name), value)
        elif name in ("small_tasks", "doc_channels"):
            _put(out, ("flow", name), value)
        elif name.startswith("files."):
            _put(out, ("flow", "files", name[len("files."):]), value)
    problems = core.validate(out, core._schema(), "$", allow_directives=True)  # noqa: SLF001
    if problems:
        raise Rejected(problems)
    return out


def project_files(ctx: Context, changes: dict, reset: list[str]) -> tuple[dict, list[str], dict[Path, str | None]]:
    """Split a project save: (set, reset) for config.json and {path: new text, None = delete} for flow-files.json and
    doc-channels.json."""
    mine = [k for k in [*changes, *reset] if k.startswith("flow:files.") or k == "flow:channels"]
    writes: dict[Path, str | None] = {}

    def dump(schema: str, field: str, value: object) -> str:
        return json.dumps({"schema": schema, field: value}, indent=2, ensure_ascii=False) + "\n"

    kinds = [k for k in mine if k != "flow:channels"]
    if kinds:
        path = ctx.data_dir / flowcfg.FILES_NAME
        files = dict((read_json(path) or {}).get("files") or {})
        for key in kinds:
            kind = key.removeprefix("flow:files.")
            if key in changes:
                files[kind] = changes[key]
            else:
                files.pop(kind, None)
        writes[path] = dump(flowcfg.FILES_SCHEMA, "files", files) if files else None
    if "flow:channels" in mine:
        path = ctx.data_dir / flowcfg.CHANNELS_NAME
        writes[path] = dump(flowcfg.CHANNELS_SCHEMA, "channels", changes["flow:channels"]) if "flow:channels" in changes else None
    return ({k: v for k, v in changes.items() if k not in mine}, [k for k in reset if k not in mine], writes)
