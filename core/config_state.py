"""What the configurator page reads: where the project is, the state and the preview. Standard library only."""

from __future__ import annotations

import json
import os
from pathlib import Path

import actions as action_registry
import budget
import compiler
import core
import delivery
import features
import flowcfg
import knowledge
import layerview
import manifest
import extensions
import toolver
import overridefile
import presets
import records
import rownotes
import visual
from config_base import LAYER_LABELS, ApiError, ext_errors, _short, _label


class State:
    def __init__(self, repo: Path | str, root: Path | None = None, visual_paths: visual.Paths | None = None,
                 defaults: bool = False, key: str | None = None, home: bool | None = None) -> None:
        """`key` and `home` are set for the further projects of one server (`sibling`): `home` says whether the page was
        OPENED in the SocratexAI project, which is what allows changing the SocratexAI preset."""
        self.visual_paths = visual_paths or visual.default_paths(Path(root) if root else None)
        self.repo = Path(repo).expanduser().resolve()
        if not self.repo.is_dir():
            raise ApiError(400, f"{repo} is not a project folder")
        self.defaults = defaults                  # `sox configure --defaults`: edits defaults/settings.json, never a project
        if defaults and not action_registry.is_home(self.repo, root):
            raise ApiError(403, f"configure --defaults works only in the SocratexAI project (the repo folder is the SocratexAI root); "
                                f"{self.repo} is not it")
        self.root = Path(root) if root else None
        self.base = self.root or knowledge.ROOT
        try:
            self.key = key or knowledge.project_key(self.repo, self.root) or self.repo.name
            if not defaults and home is None:
                presets.migrate(self.root)
        except (core.ConfigError, OSError) as exc:
            raise ApiError(400, str(exc)) from exc
        self.home = not defaults and action_registry.is_home(self.repo, self.root) if home is None else home
        self._size: float | None = None
        self._siblings: dict[str, State] = {}

    def sibling(self, key: str) -> State:
        """The session of another registered project. The client names a key only; the folder comes from its project.json."""
        if key == self.key:
            return self
        if key not in presets.project_keys(self.root):
            raise ApiError(404, f"'{key}' is not a registered project")
        folder = self._project_folder(key)
        if folder is None:
            raise ApiError(409, f"the folder of project '{key}' does not exist")
        found = self._siblings.get(key)
        if found is None or found.repo != folder.resolve():
            found = self._siblings[key] = type(self)(folder, self.root, self.visual_paths, key=key, home=self.home)
        return found

    def _project_folder(self, key: str) -> Path | None:
        """The folder a project.json names, when it exists."""
        data = knowledge._quiet_project(knowledge.projects_dir(self.root) / key / "project.json") or {}  # noqa: SLF001
        path = data.get("path")
        folder = Path(path).expanduser() if isinstance(path, str) and path else None
        return folder if folder is not None and folder.is_dir() else None

    @property
    def project_json(self) -> Path:
        return knowledge.projects_dir(self.root) / self.key / "project.json"

    @property
    def config_path(self) -> Path:
        """The project's own config layer (storage local: local/projects/<key>/config.json, storage repo: <repo>/.socratex-ai)."""
        return knowledge.data_dir_quiet(self.key, self.root, self.repo) / "config.json"

    def _argument(self) -> str:
        return str(self.repo)

    def _size_gb(self) -> float:
        """Size of the project folder in GB, never below 0.01; counted once per session."""
        if self._size is None:
            total, todo = 0, [str(self.repo)]
            while todo:
                try:
                    with os.scandir(todo.pop()) as entries:
                        for entry in entries:
                            if entry.is_dir(follow_symlinks=False) and not getattr(os.path, "isjunction", lambda _: False)(entry.path):
                                todo.append(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                total += entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
            self._size = max(round(total / 1024 ** 3, 2), 0.01)
        return self._size

    def _row_file(self, key: object) -> Path | None:
        if not isinstance(key, str) or ":" not in key:
            raise ApiError(400, "body needs a row key")
        kind, _, ident = key.partition(":")
        if kind == "place":                                        # Project info: a place SocratexAI writes to (file or folder)
            found = dict(self._places()).get(ident)
            return Path(found) if found and Path(found).exists() else None
        if kind == "detected":                                     # Project info: a file SocratexAI looked for
            for r in knowledge.build_context(self._argument(), self.root)["rows"]:
                if r["layer"] != "socratex" and _label(str(r["file"]), self.base) == ident:
                    return Path(r["file"]) if Path(r["file"]).is_file() else None
            return None
        if kind == "preset" and not self.defaults:                 # the file of a preset
            try:
                path = manifest.path(self.root) if ident == presets.SOCRATEX else presets.path(presets.check_id(ident), self.root)
            except (core.ConfigError, OSError) as exc:
                raise ApiError(422, str(exc)) from exc
            return path if path.is_file() else None
        if kind == "docs" and not self.defaults:                   # Project > Docs: the entry of docs.json behind a key
            return self.docs_file(ident)
        items = self._items() if key.startswith(("rule:", "file:")) else []
        return rownotes.file_of(key, self.base, items, self.root, self.data_dir)

    def comments_state(self) -> dict:
        comments = rownotes.load(self.base, self.key)
        return {"items": comments, "prompt": rownotes.prompt(comments, self.key, self.repo) if comments else ""}

    @property
    def data_dir(self) -> Path:
        return self.config_path.parent

    def overrides_state(self) -> dict:
        """{rule id: {mode, text, file, editable}}: the notes of OVERRIDES.md, then overrides written in other files (read only)."""
        path = overridefile.path_of(self.data_dir)
        out = {t: {**o, "file": _label(str(path), self.base), "editable": True} for t, o in overridefile.read(path).items()}
        _key, mine = compiler.project_sources(self._argument(), self.root)
        for item in mine:
            target = item.get("overrides")
            if target and target not in out and Path(item["source"]) != path:
                out[target] = {"mode": item["override_mode"], "text": _short(item.get("text") or "", 600),
                               "file": _label(item["source"], self.base), "editable": False}
        return out

    def local_changes(self) -> list[dict]:
        """What this project changes outside the switches and notes: {name, detail, key} with a file key to open it."""
        out, folder = [], self.data_dir
        if (folder / "DEVIATIONS.md").is_file():
            out.append({"name": "DEVIATIONS.md", "detail": "Where the project differs from the standards.", "key": "local:DEVIATIONS.md"})
        config = folder / "config.json"
        try:
            data = json.loads(config.read_text(encoding="utf-8")) if config.is_file() else {}
        except ValueError:
            data = {}
        for name, value in data.items():
            if name not in ("schema_version", "compile"):
                out.append({"name": f"config: {name}", "detail": _short(json.dumps(value, ensure_ascii=False)), "key": "local:config.json"})
        for name, about in (("flow.json", "Flow settings of this project."), ("review.json", "Review settings of this project."),
                            ("planning.json", "Planning settings of this project.")):
            if (folder / name).is_file():
                out.append({"name": name, "detail": about, "key": "local:" + name})
        return out

    def _places(self) -> list[list[str]]:
        """[name, absolute path] of what SocratexAI writes for this project."""
        data = knowledge.build_context(self._argument(), self.root).get("project") or {}
        compiled = compiler.compiled_dir(self.root)
        return [["Project folder", str(self.repo)], ["Project data", str(data.get("knowledge_dir") or "")],
                ["Project config", str(self.config_path)], ["Compiled: this project", str(compiled / self.key / "CLAUDE.md")],
                ["Compiled: all projects", str(compiled / "_GLOBAL" / "CLAUDE.md")]]

    def project_info(self) -> dict:
        """Read-only facts about this project: the files SocratexAI looked for and the places it writes to."""
        context = knowledge.build_context(self._argument(), self.root)
        data = context.get("project") or {}
        files = [{"file": _label(str(r["file"]), self.base), "why": r["why"], "found": bool(r["exists"])}
                 for r in context["rows"] if r["layer"] != "socratex"]
        places = self._places()
        return {"size_gb": self._size, "files": files, "places": [{"name": n, "path": p if n == "Project folder" else _label(p, self.base)} for n, p in places if p],
                "git": (self.repo / ".git").exists(), "group": data.get("group") or ""}

    def _missing_preset(self) -> str:
        """The id of the project's preset when its file is gone, else ""."""
        if self.defaults:
            return ""
        try:
            ident = str(self._assigned())
            return "" if presets.exists(ident, self.root) else ident
        except core.ConfigError:
            return ""                        # a broken value: the state below reports it

    @core.read_memo()
    def state(self) -> dict:
        missing = self._missing_preset()
        with presets.fallback():
            state = self._state()
        if missing:
            state["preset_error"] = (f"The preset of this project is missing (local/presets/{missing}.json); the page shows "
                                     f"another one instead. Pick a preset in the PROJECT tab.")
        return state

    def _state(self) -> dict:
        try:
            values = compiler.config_values(self._argument(), self.root)
            if self.defaults:                      # no project choice: every row shows its manifest default
                values = {k: v for k, v in values.items() if k != "compile"}
            blank = {k: {} for k in compiler.LOAD_KEYS}
            items = self._items(blank, blank) if self.defaults else self._items()
        except compiler.CompileError as exc:
            raise ApiError(500, f"cannot read the project sources: {exc}") from exc
        schema = core._schema()["properties"]["compile"]
        choice = compiler.choice_from_values(values)
        load = compiler.load_from_values(values)
        global_load = compiler.global_load(self.root) if not self.defaults else blank
        link = self.repo / delivery.LINK_NAME
        project = {"key": self.key, "repo": str(self.repo), "config_path": str(self.config_path),
                   "registered": self.project_json.is_file(), "storage": knowledge.storage_mode(
                       knowledge._quiet_project(self.project_json) or {}) or "local",
                   "link": "linked" if delivery._ours(link, compiler.compiled_dir(self.root)) else
                   ("foreign file" if link.exists() or link.is_symlink() else "none")}
        acts = self._actions()
        return {"broken": records.collect(self.root)[1],
                **({} if self.defaults else {"presets": self._block(self._assigned())}), "visual": self.visual_state(), "info": {} if self.defaults else self.project_info(),
                "comments": {"items": {}, "prompt": ""} if self.defaults else self.comments_state(),
                "overrides": {} if self.defaults else self.overrides_state(),
                "local": [] if self.defaults else self.local_changes(), "project": project, "schema": schema, "choice": choice, "load": load, "global_load": global_load, "items": items,
                "actions": acts, "limit": compiler.LIMIT, "chars_per_token": compiler.CHARS_PER_TOKEN, "layer_labels": LAYER_LABELS,
                "levels": list(compiler.LEVELS), "norm": self._norm(), "features": features.tree(features.load(self.root)), "options": self.options_state(values, tools=False),
                "flow": self.flow_state(values), "docs": {} if self.defaults else self.docs_state(), "mode": "defaults" if self.defaults else "project",
                "home": self.home,
                "manifest": {"path": manifest.PATH, "hash": manifest.file_hash(self.root)},
                "preview": self.preview({"rules": choice, "load": load, "global_load": global_load, "actions": acts["enabled"]})}

    def _norm(self) -> dict:
        norm = budget.load(self.root)
        return {**norm, "total_tokens": compiler.tokens(norm["global_chars"] + norm["project_chars"])}

    def details(self) -> dict:
        """The slow parts `state` leaves out, asked for after the page is drawn: the version of every outside tool (git calls)
        and the size of the project folder (a walk)."""
        try:
            tools = {name: toolver.version(found) for name, found in extensions.load_manifests(self.root).items()}
        except ext_errors():
            tools = {}
        return {"project": self.key, "tools": tools, "size_gb": None if self.defaults else self._size_gb()}

    def _project_raw(self) -> dict:
        path = self.config_path
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except ValueError as exc:
            raise ApiError(409, f"{path} is not valid JSON ({exc}); fix it by hand first") from exc
        if not isinstance(data, dict):
            raise ApiError(409, f"{path}: top level must be an object")
        return data

    def _assigned(self) -> str:
        return presets.of_project(self.key, self.root)

    def _preset_id(self, value: object, must_exist: bool = True) -> str:
        """A preset id from the client: checked, and (by default) known."""
        if self.defaults:
            raise ApiError(403, "this page edits the SocratexAI defaults; it has no presets")
        try:
            ident = presets.check_id(value)
            if must_exist and not presets.exists(ident, self.root):
                raise ApiError(404, f"preset '{ident}' does not exist")
        except (core.ConfigError, OSError) as exc:
            raise ApiError(422, str(exc)) from exc
        return ident

    def _tracked(self, view: str) -> dict[str, Path]:
        preset = manifest.path(self.root) if view == presets.SOCRATEX else presets.path(view, self.root)
        return {"preset": preset, "project": self.config_path, "project_json": self.project_json,
                "flow_files": self.data_dir / flowcfg.FILES_NAME, "channels": self.data_dir / flowcfg.CHANNELS_NAME,
                "machine": presets.machine_file(self.root), "star": presets.star_file(self.root)}

    @staticmethod
    def _digest(path: Path) -> str:
        return core.file_hash(path) if path.is_file() else "absent"

    def _context(self) -> layerview.Context:
        try:
            return layerview.Context(self.repo, self.root, self.key)
        except (compiler.CompileError, core.ConfigError, action_registry.ActionsError, ext_errors(), flowcfg.FlowCfgError,
                manifest.ManifestError, ValueError) as exc:
            raise ApiError(500, f"cannot read the project sources: {exc}") from exc

    def _info(self, ctx: layerview.Context, keys: list[str]) -> list[dict]:
        """Per project of `keys`: how many settings it overrides (None: its files cannot be read)."""
        out = []
        for key in keys:
            folder = self._project_folder(key)
            data_dir = knowledge.data_dir_quiet(key, self.root, folder)
            try:
                count = len(ctx.own(layerview.read_json(data_dir / "config.json") or {}, project_files=True, folder=data_dir))
            except (OSError, ValueError, AttributeError, TypeError):
                count = None
            out.append({"project": key, "overrides": count, "available": folder is not None})
        return out

    @core.read_memo()
    def _block(self, view: str) -> dict:
        """What the PRESET and PROJECT tabs show for the preset `view`."""
        with presets.fallback():
            listed = [{**row, "users": presets.users(row["id"], self.root)} for row in presets.list_presets(self.root)]
            ctx, assigned = self._context(), self._assigned()
            try:
                rows = layerview.items(ctx, view, assigned)
            except (compiler.CompileError, core.ConfigError, action_registry.ActionsError, flowcfg.FlowCfgError, ValueError) as exc:
                raise ApiError(500, f"cannot read the layers: {exc}") from exc
            starred, followers = presets.starred(self.root), presets.followers(self.root)
            affects = [] if view == starred else self._star_affects(view)
        used = next((row["users"] for row in listed if row["id"] == view), [])
        return {"view": view, "assigned": assigned, "starred": starred, "followers": followers, "star_affects": affects,
                "presets": listed,
                "project": self.key, "socratex_editable": self.home, "info": self._info(ctx, used),
                "projects": [{"key": k, "available": self._project_folder(k) is not None} for k in presets.project_keys(self.root)],
                "items": rows, "hashes": {n: self._digest(p) for n, p in self._tracked(view).items()}}

    def _lists(self) -> list:
        """The extensions and profiles of a folder without a project (what a download check depends on)."""
        values = core.resolve(None, self.root)["values"]
        return [sorted(values.get("extensions", [])), sorted(values.get("profiles", []))]

    def _default_off(self) -> set[str]:
        wide = compiler.leveled_global(self.root)
        return compiler.default_off(wide, compiler.builtin_levels(self.root)["per_project"], self.root)

    @core.read_memo()
    def preview(self, body: object) -> dict:
        """Sizes of the compiled result for a choice that is not saved. Errors are returned, not raised (the page shows them)."""
        with presets.fallback():
            return self._preview(body)

    def _preview(self, body: object) -> dict:
        choice, acts, load, gload = self._read_payload(body, writing=False)
        try:
            result = compiler.compile_project(self._argument(), self.root, choice=choice, dry_run=True, actions=acts, load=load,
                                              global_load_override=gload)
            items = self._items(load, gload)
        except compiler.CompileError as exc:
            return {"ok": False, "errors": [str(exc)]}
        glob = result["global_chars"]
        over = budget.over(glob, result["chars"], self.root)
        cold = result["on_demand_chars"] + result["global_on_demand_chars"]
        return {"ok": True, "errors": [], "project_chars": result["chars"], "global_chars": glob, "total_chars": glob + result["chars"],
                "project_tokens": compiler.tokens(result["chars"]), "global_tokens": compiler.tokens(glob),
                "total_tokens": compiler.tokens(glob + result["chars"]), "on_demand_chars": cold, "on_demand_tokens": compiler.tokens(cold),
                "over": over, "fits": result["fits"], "rules": result["rules"], "levels": {i["id"]: i["level"] for i in items}}
