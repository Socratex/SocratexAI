"""Configurator: `sox configure` serves one local page that edits the `compile` section of a project's config JSON
(docs/specs/compiled-config/SPEC.md, phase 5; design notes in CONFIGURATOR.md).

The page is generated from the config schema (core/config.schema.json) and the rule library; the server only reads the
sources, previews a choice with the compiler's dry run (the same arithmetic as `sox compile --measure`), and on save writes
the project's own config file, compiles, and refreshes a CLAUDE.local.md link only when the project already has one.

Security: 127.0.0.1 only, no token (a local overlay on local files), Host and Origin checks, the config
path is derived on the server (the client never sends a path), a request body limit, and a watchdog that ends the server when
the page is closed (heartbeat), the config is saved, or nothing happens for `idle_timeout` seconds. Standard library only."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import actions as action_registry
import compiler
import core
import delivery
import features
import flowcfg
import hookswitch
import knowledge
import layerview
import manifest
import extensions
import toolver
import options
import overridefile
import presets
import records
import rownotes
import rules as rule_atoms
import visual

PAGE = Path(__file__).resolve().parent / "configurator.html"
MAX_BODY = 256 * 1024
USUAL_PORT = 47615               # one address across launches keeps the browser cache of the page; busy: any free port
IDLE_TIMEOUT = 15 * 60            # seconds without any request
HEARTBEAT_TIMEOUT = 150           # seconds without a ping once the page has pinged (hidden tabs throttle timers to ~1/min)
SAVED_GRACE = 3                   # the server stops this long after a successful save (the page shows the result first)
BYE_GRACE = 3                     # a page that said bye is gone unless a new request arrives (a reload) within this time
# POST routes that write nothing: everything else is refused while a record file is broken
READ_ROUTES = {"/api/open", "/api/preview", "/api/visual/plan", "/api/options/plan", "/api/tool/check", "/api/pack/plan",
               "/api/storage/plan", "/api/preset/view"}
PRESET_ROUTES = {"/api/preset/view": "preset_view", "/api/preset/new": "preset_new", "/api/preset/delete": "preset_delete",
                 "/api/preset/rename": "preset_rename", "/api/preset/star": "preset_star",
                 "/api/preset/from-project": "preset_from_project",
                 "/api/preset/assign": "preset_assign", "/api/preset/save": "preset_save", "/api/project/save": "project_save",
                 "/api/global/save": "global_save", "/api/global/default": "global_default"}
LAYER_LABELS = {"preference": "Preferences", "group": "Group", "project": "Project", "project-repo": "Project repo files",
                "global": "Global"}


class ApiError(Exception):
    def __init__(self, status: int, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.status, self.message, self.details = status, message, details or []


class Session:
    """What the configurator knows about one project. Pure of HTTP, so tests call it directly."""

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
        self._siblings: dict[str, Session] = {}

    def sibling(self, key: str) -> "Session":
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
            found = self._siblings[key] = Session(folder, self.root, self.visual_paths, key=key, home=self.home)
        return found

    def _project_folder(self, key: str) -> Path | None:
        """The folder a project.json names, when it exists."""
        data = knowledge._quiet_project(knowledge.projects_dir(self.root) / key / "project.json") or {}  # noqa: SLF001
        path = data.get("path")
        folder = Path(path).expanduser() if isinstance(path, str) and path else None
        return folder if folder is not None and folder.is_dir() else None

    # ----- locations -----

    @property
    def project_json(self) -> Path:
        return knowledge.projects_dir(self.root) / self.key / "project.json"

    @property
    def config_path(self) -> Path:
        """The project's own config layer (storage local: local/projects/<key>/config.json, storage repo: <repo>/.socratex-ai)."""
        return knowledge.data_dir_quiet(self.key, self.root, self.repo) / "config.json"

    def _argument(self) -> str:
        return str(self.repo)

    # ----- state -----

    def _items(self, load: dict | None = None, global_load: dict | None = None) -> list[dict]:
        """One row per rule or whole file with its load level (`load`: a choice that is not saved yet)."""
        wide = compiler.leveled_global(self.root, None, global_load)
        _key, mine = compiler.project_sources(self._argument(), self.root)
        values = compiler.config_values(self._argument(), self.root)
        chosen = load if load is not None else compiler.load_from_values(values)
        builtin = compiler.builtin_levels(self.root)
        mine = compiler.apply_levels(mine, chosen, "project", {i["id"] for i in wide if "id" in i}, builtin)
        soft = set() if self.defaults else builtin["per_project"]      # listed as the project's own on/off switches
        out, tree = [], features.load(self.root)
        locked = manifest.locked_ids(self.root)
        known = set(self._rule_entries()) if self.defaults else set()
        texts = manifest.texts(self.root)
        records_of, file_titles = manifest.light(self.root), tree.get("file_titles", {})
        for scope, items in (("global", wide), ("project", mine)):
            for item in items:
                if item["text"] is None or item["source"] in ("(config) actions", "(config) flow"):
                    continue
                if self.defaults and item.get("id") not in known:
                    continue                        # defaults mode shows only what the manifest has an entry for
                chars = len(item["text"])
                row = {"scope": scope, "layer": item.get("layer", "global"), "source": _label(item["source"], self.base),
                       "chars": chars, "tokens": compiler.tokens(chars), "inline": bool(item.get("inline", True)),
                       "level": compiler.level_of(item), "default_level": item.get("default_level", "always"), "when": item.get("when", "")}
                if "rule" in item:
                    atom = item["atom"]
                    row.update({"kind": "rule", "id": item["rule"], "group": item["group"], "title": atom["title"],
                                "required": item["required"], "shared": item["shared"], "switch": bool(item["atom"].get("switch")),
                                "requires": atom["requires"], "conflicts": atom["conflicts"],
                                "overrides": item.get("overrides", ""), "override_mode": item.get("override_mode", "")})
                    custom = _custom(item, self.base)
                    if custom:
                        row["custom"] = custom
                    target = item.get("override_target")
                    if target and item.get("override_mode") == "replace":     # the replaced step keeps its name and place in the tree
                        row["title"] = target["title"] or row["title"]
                        row["replaces_feature"] = target
                else:
                    row.update({"kind": "file", "id": item.get("id", item["file"]), "title": item["why"]})
                    name = re.split(r"[\\/]", row["source"])[-1]
                    if name in file_titles:
                        row["file_title"] = file_titles[name]
                record = records_of.get(row["id"], {}) if row["kind"] == "rule" else {}
                row.update({k: record[k] for k in ("master", "writes_file", "why_on") if record.get(k)})
                if scope == "global" and row["id"] in soft:
                    off = (chosen.get("ids") or {}).get(row["id"]) == "off"
                    row.update({"scope": "project", "per_project": True, "switch": True, "default_level": "always",
                                "level": "off" if off else "always"})
                self._texts(row, item, texts.get(row["id"]))
                row["editable"] = row["id"] not in locked
                row["feature"] = features.feature_of(row["overrides"] if row.get("replaces_feature") else row["id"],
                                                     row["replaces_feature"]["layer"] if row.get("replaces_feature") else row["layer"], tree,
                                                     root=self.root)
                row.pop("replaces_feature", None)
                if row["kind"] == "rule" and row.get("overrides") and row["id"].startswith(overridefile.PREFIX):
                    if row["override_mode"] == "append":
                        continue                    # shown as the note of the rule it adds to
                    row["note_target"] = row["overrides"]
                out.append(row)
        return out

    @staticmethod
    def _texts(row: dict, item: dict, own: dict | None) -> None:
        """Title, description (`summary`) and tooltip: the manifest entry's text; a row without an entry (owner-private source) gets
        the automatic one. A replaced step keeps the title of the step it replaces."""
        auto = manifest.derive_texts(row["kind"], row["title"], item["text"] or "", row["source"])
        own = own or {}
        if not row.get("replaces_feature"):
            row["title"] = own.get("title", auto["title"])
        row["summary"] = own.get("description", auto["description"])
        row["tooltip"] = own.get("tooltip", auto["tooltip"])
        row["covers"] = own.get("covers") or manifest.derive_covers(item["text"] or "")

    def _rule_entries(self) -> list[str]:
        try:
            return [i for i, e in manifest.load(self.root, check_sources=False)["entries"].items() if e["kind"] == "rule"]
        except manifest.ManifestError:
            return []

    def _actions(self) -> dict:
        try:
            index = action_registry.build(self.root)
            values = compiler.config_values(self._argument(), self.root)
            enabled = action_registry.enabled_ids(values, index, self.repo, self.root)
        except (action_registry.ActionsError, compiler.CompileError) as exc:
            return {"error": str(exc), "all": [], "enabled": [], "explicit": False}
        section = ((values.get("compile") or {}).get("actions")) or {}
        rows, tree = [], features.load(self.root)
        texts = manifest.action_entries(self.root)
        manifests = extensions.load_manifests(self.root)
        if self.defaults:                          # the defaults page shows what a project without a choice gets
            enabled, section = [i for i, a in index["actions"].items() if a["default"]], {}
        for ident, entry in index["actions"].items():
            if not action_registry.available_here(entry, self.repo, self.root):
                continue                           # an action limited to other projects is not shown here
            lines = action_registry.trigger_lines([ident], index)
            line = lines[1] if len(lines) > 1 else ""
            learned = rownotes.learnings(self.base / entry["file"])
            notes = [f"📚 {len(learned)} logged corrections.", *("• " + _short(t) for t in learned[-3:])] if learned else []
            twin = {"twin": ident} if ident in manifests else {}
            rows.append({**twin, "notes": notes, "id": ident, "title": texts.get(ident, {}).get("title", ""), "covers": texts.get(ident, {}).get("covers", []), "summary": entry["summary"], "source": entry["source"], "default": entry["default"],
                         "trigger": entry["trigger"], "editable": entry["editable"], "chars": len(line) + 1 if line else 0,
                         "tokens": compiler.tokens(len(line) + 1) if line else 0,
                         "feature": features.feature_of(ident, "", tree, "action", self.root)})
        with_trigger = [i for i, a in index["actions"].items() if a["trigger"]][:1]
        header = len(action_registry.trigger_lines(with_trigger, index)[0]) if with_trigger else 0
        return {"all": rows, "enabled": enabled, "explicit": "enabled" in section, "header_chars": header}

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

    # ----- row helpers: the file behind a row and the owner's comments -----

    def _row_file(self, key: object) -> Path | None:
        if not isinstance(key, str) or ":" not in key:
            raise ApiError(400, "body needs a row key")
        items = self._items() if key.startswith(("rule:", "file:")) else []
        return rownotes.file_of(key, self.base, items, self.root, self.data_dir)

    def open_row(self, body: object) -> dict:
        path = self._row_file(body.get("key") if isinstance(body, dict) else None)
        if path is None:
            raise ApiError(404, "this row has no file")
        return {"opened": rownotes.open_file(path), "file": _label(str(path), self.base)}

    def comment(self, body: object) -> dict:
        if not isinstance(body, dict) or not isinstance(body.get("text"), str) or not isinstance(body.get("label"), str) \
                or len(body["text"]) > rownotes.MAX_TEXT or len(body["label"]) > 300:
            raise ApiError(400, f"body must be {{key, label, text}} with at most {rownotes.MAX_TEXT} characters of text")
        path = self._row_file(body.get("key"))
        rownotes.set_comment(self.base, self.key, body["key"], body["text"], body["label"],
                             _label(str(path), self.base) if path else "")
        return self.comments_state()

    def comments_state(self) -> dict:
        comments = rownotes.load(self.base, self.key)
        return {"items": comments, "prompt": rownotes.prompt(comments, self.key, self.repo) if comments else ""}

    def save_task(self) -> dict:
        try:
            path = rownotes.save_task(self.base, self.key, self.repo)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        return {"file": _label(str(path), self.base), "comments": self.comments_state()}

    # ----- overrides of the project: notes on rules, the list of other local changes, the storage mode -----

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

    def override(self, body: object) -> dict:
        """Write one override note and compile; a note the compiler rejects is taken back."""
        if not isinstance(body, dict) or not isinstance(body.get("target"), str):
            raise ApiError(400, "body must be {target, mode, text}")
        wrong = overridefile.problem(body.get("mode"), body.get("text"))
        if wrong:
            raise ApiError(400, wrong)
        rule = next((i for i in self._items() if i["kind"] == "rule" and body["target"] in (i.get("note_target"), i["id"])), None)
        if rule is None:
            raise ApiError(404, "no such rule on this page")
        if not self.project_json.is_file():
            raise ApiError(409, f"project '{self.key}' is not registered; run `sox project init` first")
        path = overridefile.path_of(self.data_dir)
        old = path.read_text(encoding="utf-8") if path.is_file() else None
        new = overridefile.render(old, self.key, body["target"], body["mode"], rule["title"], body["text"])
        self._put(path, new)
        try:
            self._compile()
        except (core.ConfigError, compiler.CompileError) as exc:
            self._put(path, old)
            raise ApiError(422, f"the note did not compile and was not kept: {exc}") from exc
        return self.overrides_state()

    @staticmethod
    def _put(path: Path, text: str | None) -> None:
        if text is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            compiler._atomic_write(path, text)

    def _compile(self) -> None:
        result = compiler.compile_project(self._argument(), self.root)
        target = self.repo / delivery.LINK_NAME
        if delivery._ours(target, compiler.compiled_dir(self.root)):
            delivery.link(self.repo, Path(result["file"]), compiler.compiled_dir(self.root))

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

    def storage_plan(self, body: object) -> dict:
        to = body.get("to") if isinstance(body, dict) else None
        try:
            lines = knowledge.migrate_storage(self.key, to, False, self.root)
        except core.ConfigError as exc:
            raise ApiError(409, str(exc)) from exc
        return {"to": to, "lines": lines, "id": options.plan_id(to, lines)}

    def storage_apply(self, body: object) -> dict:
        plan = self.storage_plan(body)
        if body.get("plan_id") != plan["id"]:
            raise ApiError(409, "the files changed since the preview; review the move again")
        try:
            lines = knowledge.migrate_storage(self.key, plan["to"], True, self.root)
            self._compile()
        except (core.ConfigError, compiler.CompileError, OSError) as exc:
            raise ApiError(409, f"the move failed: {exc}") from exc
        return {"lines": lines, "message": f"Project files now use storage {plan['to']}."}

    def project_info(self) -> dict:
        """Read-only facts about this project: the files SocratexAI looked for and the places it writes to."""
        context = knowledge.build_context(self._argument(), self.root)
        data = context.get("project") or {}
        compiled = compiler.compiled_dir(self.root)
        files = [{"file": _label(str(r["file"]), self.base), "why": r["why"], "found": bool(r["exists"])}
                 for r in context["rows"] if r["layer"] != "socratex"]
        places = [["Project folder", str(self.repo)], ["Project data", str(data.get("knowledge_dir") or "")],
                  ["Project config", str(self.config_path)], ["Compiled: this project", str(compiled / self.key / "CLAUDE.md")],
                  ["Compiled: all projects", str(compiled / "_GLOBAL" / "CLAUDE.md")]]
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
                "levels": list(compiler.LEVELS), "features": features.tree(features.load(self.root)), "options": self.options_state(values, tools=False),
                "flow": self.flow_state(values), "mode": "defaults" if self.defaults else "project",
                "home": self.home,
                "manifest": {"path": manifest.PATH, "hash": manifest.file_hash(self.root)},
                "preview": self.preview({"rules": choice, "load": load, "global_load": global_load, "actions": acts["enabled"]})}

    def details(self) -> dict:
        """The slow parts `state` leaves out, asked for after the page is drawn: the version of every outside tool (git calls)
        and the size of the project folder (a walk)."""
        try:
            tools = {name: toolver.version(found) for name, found in extensions.load_manifests(self.root).items()}
        except ext_errors():
            tools = {}
        return {"project": self.key, "tools": tools, "size_gb": None if self.defaults else self._size_gb()}

    # ----- defaults (sox configure --defaults) -----

    def defaults_apply(self, body: object) -> dict:
        """Write `default` and `editable` of existing manifest entries ({entries: {id: {default?, editable?}}, hash}). The path
        is fixed on the server; a body can name only entries, never a file."""
        if not self.defaults:
            raise ApiError(403, "defaults can be edited only through `sox configure --defaults` in the SocratexAI project")
        if not isinstance(body, dict) or set(body) - {"entries", "hash"} or not isinstance(body.get("entries"), dict) \
                or not isinstance(body.get("hash"), str):
            raise ApiError(400, "body must be {entries: {id: {default, editable}}, hash}")
        required = {a["id"] for a in rule_atoms.scan(self.root)[0] if a["required"]}
        required |= {manifest.entry_id("hook", h["name"]) for h in hookswitch.inventory(self.root) if not h["switch"]}   # the safety hooks
        try:
            result = manifest.apply_defaults(self.root, body["entries"], body["hash"], required)
        except manifest.ManifestError as exc:
            raise ApiError(409 if str(exc).startswith("conflict:") else 422, str(exc)) from exc
        return {**result, "hash": manifest.file_hash(self.root),
                "message": "Defaults written to defaults/settings.json. Nothing was recompiled: a project gets a changed default at its next compile."}

    # ----- visual switches (machine-wide, phase 7) -----

    def visual_state(self) -> dict:
        try:
            return {"rows": visual.listing(self.visual_paths), "restart": "Restart the app to apply.", "error": None}
        except (visual.VisualError, core.ConfigError) as exc:
            return {"rows": [], "restart": "Restart the app to apply.", "error": str(exc)}

    def _visual_choice(self, body: object) -> dict[str, bool]:
        """The client sends only {visual: {<element id>: bool}}; ids outside the inventory and non-booleans are refused."""
        if not isinstance(body, dict) or not isinstance(body.get("visual"), dict):
            raise ApiError(400, "body must be {visual: {<element id>: true|false}}")
        known = {e["id"] for e in visual.inventory(self.visual_paths.root) if visual.toggleable(e)}
        choice = body["visual"]
        stray = sorted(set(choice) - known)
        if stray:
            raise ApiError(422, "unknown visual element", [f"unknown key 'visual.{k}'" for k in stray])
        bad = [k for k, v in choice.items() if not isinstance(v, bool)]
        if bad:
            raise ApiError(422, "visual switches must be true or false", [f"visual.{k} is not a boolean" for k in bad])
        return choice

    def visual_plan(self, body: object) -> dict:
        choice = self._visual_choice(body)
        try:
            result = visual.plan(choice, self.visual_paths)
        except (visual.VisualError, core.ConfigError) as exc:
            raise ApiError(409, str(exc)) from exc
        config_change = {k: v for k, v in choice.items() if visual.configured(self.visual_paths.root).get(k) != v}
        return {"id": result["id"], "changes": result["changes"], "skipped": result["skipped"], "config_changes": config_change,
                "lines": visual.render_plan(result), "restart": "Restart the app to apply."}

    def visual_apply(self, body: object) -> dict:
        choice = self._visual_choice(body)
        plan_id = body.get("plan_id") if isinstance(body, dict) else None
        if not isinstance(plan_id, str) or not plan_id:
            raise ApiError(400, "plan_id is required: review the list of changes first")
        try:
            result = visual.apply(choice, self.visual_paths, expect_id=plan_id, save_config=True)
        except visual.VisualError as exc:
            raise ApiError(409, str(exc)) from exc
        return {"applied": result["applied"], "backup": result["backup"], "lines": visual.render_plan(result),
                "state": self.visual_state(), "message": "Saved. Restart the app to apply."}

    # ----- options: profiles, extensions, packs -----

    def _project_raw(self) -> dict:
        path = self.config_path
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except ValueError as exc:
            raise ApiError(409, f"{path} is not valid JSON ({exc}); fix it by hand first") from exc
        if not isinstance(data, dict):
            raise ApiError(409, f"{path}: top level must be an object")
        return data

    @core.read_memo()
    def options_state(self, values: dict | None = None, tools: bool = True) -> dict:
        try:
            if self.defaults:                      # no project choice: every option shows its manifest default
                values = {"extensions": ext_default_enabled(self.root), "profiles": options.default_profiles(self.root)}
                raw = {}
            else:
                values = values if values is not None else compiler.config_values(self._argument(), self.root)
                raw = self._project_raw()
            lists = options.list_state(raw, values, self.root)
            tree = features.load(self.root)
            rows = options.rows(lists, self.root)
            manifests = extensions.load_manifests(self.root)
            for row in rows:
                if tools and row["kind"] == "extension" and row["id"] in manifests:
                    row["tool"] = toolver.version(manifests[row["id"]])
            if self.defaults:
                rows = [self._default_row(r) for r in rows if r["kind"] != "pack"]
            for row in rows:
                row["feature"] = features.feature_of(row["id"], "", tree, row["kind"], self.root)
            self._mark_listed_elsewhere(rows)
            return {"lists": lists, "rows": rows, "error": None}
        except (options.OptionsError, ext_errors(), compiler.CompileError, ValueError) as exc:     # ValueError: a broken defaults/hooks.json
            return {"lists": {}, "rows": [], "error": str(exc)}

    def _mark_listed_elsewhere(self, rows: list[dict]) -> None:
        """`hidden` on a row the page must not draw a second switch for: "action" (the action of the same name switches it,
        project mode only), "pack" (its skills are listed as actions), "visual" (the Visual section switches it)."""
        actions = self._actions()
        sources = {a["source"] for a in actions["all"]}
        twins = set() if self.defaults else {a["twin"] for a in actions["all"] if "twin" in a}
        try:
            elements = visual.inventory(self.visual_paths.root)
        except (visual.VisualError, core.ConfigError):
            elements = []
        shown = not self.visual_state()["error"]
        in_visual = {("pack", e["pack"]) for e in elements if e.get("pack")}
        in_visual |= {("extension", e["extension"]) for e in elements if shown and e.get("extension")}
        for row in rows:
            if row["kind"] == "extension" and row["id"] in twins:
                row["hidden"] = "action"
            elif (row["kind"], row["id"]) in in_visual:
                row["hidden"] = "visual"
            elif row["kind"] == "pack" and row["state"] == "ready" and not row["old_links"] and "pack:" + row["id"] in sources:
                row["hidden"] = "pack"

    def _default_row(self, row: dict) -> dict:
        """Defaults mode: the row carries its entry id, the default it shows and whether projects may change it."""
        if row["kind"] in manifest.OPTION_KINDS:
            entry = manifest.light(self.root).get(manifest.entry_id(row["kind"], row["id"]), {})
            row["entry"] = manifest.entry_id(row["kind"], row["id"])
            row["editable"] = entry.get("editable") is not False
            row["hard_locked"] = row.get("control") == "locked"
        return row

    def _options_request(self, body: object) -> dict:
        keys = options.LISTS + options.MAPS
        if not isinstance(body, dict) or not (set(body) & set(keys)):
            raise ApiError(400, "body must be {extensions: {mode, enabled}, profiles: {mode, enabled}, hooks: {name: bool}, profile_variants: {profile: variant}}")
        request = {k: body[k] for k in keys if k in body}
        self._reject_locked_options(request)
        return request

    def _reject_locked_options(self, request: dict) -> None:
        """422 for an options write that changes an extension, profile or hook with `editable: false`. A value equal to the saved
        one passes (the page sends the whole draft back, and the config resolver ignores a stale one)."""
        try:
            state = options.list_state(self._project_raw(), compiler.config_values(self._argument(), self.root), self.root)
        except (options.OptionsError, ext_errors(), compiler.CompileError, ValueError):
            return
        bad = []
        for kind, key in (("extension", "extensions"), ("profile", "profiles")):
            ask = request.get(key)
            if not isinstance(ask, dict) or not isinstance(ask.get("enabled"), list):
                continue
            changed = set(ask["enabled"]) ^ set(state[key]["enabled"])
            bad += [f"{kind} '{n}' is not editable (editable: false in {manifest.PATH})" for n in sorted(changed & manifest.option_locked(kind, self.root))]
        hooks = request.get("hooks")
        if isinstance(hooks, dict):
            for name in sorted(set(hooks) & manifest.option_locked("hook", self.root)):
                if hooks[name] is not None and hooks[name] != (state["hooks"]["values"].get(name, hookswitch.default_of(name, self.root)) is not False):
                    bad.append(f"hook '{name}' is not editable (editable: false in {manifest.PATH})")
        if bad:
            raise ApiError(422, "the choice changes an entry that is not editable", bad)

    def options_plan(self, body: object) -> dict:
        request = self._options_request(body)
        try:
            state = options.list_state(self._project_raw(), compiler.config_values(self._argument(), self.root), self.root)
            _data, lines = options.plan(self._project_raw(), state, request)
        except options.OptionsError as exc:
            raise ApiError(422, str(exc)) from exc
        except compiler.CompileError as exc:
            raise ApiError(409, str(exc)) from exc
        return {"id": options.plan_id(request, lines, self._file_hash()), "lines": lines or ["Nothing changes."], "file": str(self.config_path)}

    def _file_hash(self) -> str:
        """Hash of the project config as it is on disk now: a plan is valid only for this exact file (no hand edit in between)."""
        return hashlib.sha256(self.config_path.read_bytes()).hexdigest() if self.config_path.is_file() else "absent"

    def options_apply(self, body: object) -> dict:
        request = self._options_request(body)
        plan_id = body.get("plan_id") if isinstance(body, dict) else None
        path, old_text = self.config_path, (self.config_path.read_text(encoding="utf-8") if self.config_path.is_file() else None)
        try:
            state = options.list_state(self._project_raw(), compiler.config_values(self._argument(), self.root), self.root)
            data, lines = options.plan(self._project_raw(), state, request)
        except options.OptionsError as exc:
            raise ApiError(422, str(exc)) from exc
        except compiler.CompileError as exc:
            raise ApiError(409, str(exc)) from exc
        if plan_id != options.plan_id(request, lines, self._file_hash()):
            raise ApiError(409, "the plan is out of date: review the changes again")
        if not lines:
            return {"lines": ["Nothing changes."], "state": self.options_state(), "backup": None}
        data.setdefault("schema_version", core.SUPPORTED_VERSION)
        compiler._atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        try:
            core.load_layer_file(path)
            problems = options.verify(compiler.config_values(self._argument(), self.root), request)
            if problems:
                raise ApiError(422, "the written config does not give the wanted result; the old file was restored", problems)
        except (core.ConfigError, compiler.CompileError) as exc:
            self._restore(path, old_text)
            raise ApiError(422, "the written config is invalid; the old file was restored", [str(exc)]) from exc
        except BaseException:                               # ApiError or anything unexpected: never leave an unchecked file behind
            self._restore(path, old_text)
            raise
        lines = lines + self._download_enabled()
        return {"lines": lines, "state": self.options_state(), "backup": None, "message": "Saved. The change applies from the next session."}

    def _download_enabled(self) -> list[str]:
        """A reference pack is downloaded when it is switched on, not before. A failed download never undoes the saved choice."""
        out = []
        for row in self.options_state().get("rows", []):
            if row.get("enabled") and row.get("tool", {}).get("version") == "not downloaded":
                try:
                    out.append(toolver.download(row["id"], self.root))
                except toolver.ToolError as exc:
                    out.append(f"Download failed: {exc}")
        return out

    def tool_check(self, body: object) -> dict:
        try:
            return toolver.check(self._tool_name(body), self.root)
        except toolver.ToolError as exc:
            raise ApiError(422, str(exc)) from exc

    def tool_update(self, body: object) -> dict:
        name = self._tool_name(body)
        try:
            lines = toolver.update(name, str(body.get("plan_id")), self.root)
        except toolver.ToolError as exc:
            raise ApiError(422, str(exc)) from exc
        return {"lines": lines, "state": self.options_state()}

    @staticmethod
    def _tool_name(body: object) -> str:
        if not isinstance(body, dict) or not isinstance(body.get("name"), str):
            raise ApiError(400, "body must be {name}")
        return body["name"]

    def pack_plan(self, body: object) -> dict:
        name, action = self._pack_args(body)
        try:
            code, out = options.pack_run(self.root, name, action, False)
        except options.OptionsError as exc:
            raise ApiError(422, str(exc)) from exc
        return {"id": options.plan_id(name, action, out), "lines": out.splitlines(), "ok": code == 0}

    def pack_apply(self, body: object) -> dict:
        name, action = self._pack_args(body)
        try:
            code, plan_out = options.pack_run(self.root, name, action, False)
            if body.get("plan_id") != options.plan_id(name, action, plan_out):
                raise ApiError(409, "the plan is out of date: review the changes again")
            if code:
                raise ApiError(422, f"the plan failed, nothing was changed:\n{plan_out}")
            code, out = options.pack_run(self.root, name, action, True)
        except options.OptionsError as exc:
            raise ApiError(422, str(exc)) from exc
        if code:
            raise ApiError(500, f"{action} {name} failed (exit {code})", out.splitlines())
        return {"lines": out.splitlines(), "state": self.options_state(), "message": f"{action} {name}: done."}

    @staticmethod
    def _pack_args(body: object) -> tuple[str, str]:
        if not isinstance(body, dict) or not isinstance(body.get("name"), str) or body.get("action") not in ("install", "remove"):
            raise ApiError(400, "body must be {name, action: install|remove}")
        return body["name"], body["action"]

    # ----- Flow settings (docs/specs/flow-pipeline/SPEC.md) -----

    @property
    def data_dir(self) -> Path:
        return self.config_path.parent

    def flow_state(self, values: dict | None = None) -> dict:
        """What the Flow panel edits: the two settings, the file policy per kind and the documentation channels. In defaults mode:
        the manifest defaults (no project file) and the flow-setting entries the panel edits."""
        try:
            base = flowcfg.defaults(self.root)
            if self.defaults:
                values = {}
            else:
                values = values if values is not None else compiler.config_values(self._argument(), self.root)
            out = {"error": None, "settings": flowcfg.settings(values, self.root), "master": flowcfg.master_on(values, self.root),
                   "files": base["files"] if self.defaults else flowcfg.load_policy(self.data_dir, self.root, values),
                   "channels": [] if self.defaults else flowcfg.load_channels(self.data_dir), **self._flow_lists(base)}
            out["about"] = {i[len(manifest.FLOW_PREFIX):]: {"description": e.get("description", ""), "covers": e.get("covers", [])}
                            for i, e in manifest.light(self.root).items() if e.get("kind") == "flow-setting"}
            if self.defaults:
                out["entries"] = self._flow_entries()
            else:
                locked = sorted(manifest.flow_locked(self.root))
                if locked:                         # only present when something is locked: the panel hides that control
                    out["locked"] = locked
            return out
        except (flowcfg.FlowCfgError, compiler.CompileError, manifest.ManifestError) as exc:
            return {"error": str(exc), "settings": {"small_tasks": "skip", "doc_channels": "configured"},
                    "master": False, "files": {}, "channels": [], **self._flow_lists(None)}

    @staticmethod
    def _flow_lists(base: dict | None) -> dict:
        return {"kinds": list(flowcfg.KINDS), "where": list(flowcfg.WHERE), "commit": list(flowcfg.COMMIT),
                "small_tasks": list(flowcfg.SMALL_TASKS), "doc_channels": list(flowcfg.CHANNEL_MODES),
                "channel_kinds": list(flowcfg.CHANNEL_KINDS), "channel_modes": list(flowcfg.CHANNEL_RW),
                "defaults": {k: v["path"] for k, v in base["files"].items()} if base else {},
                "files_name": flowcfg.FILES_NAME, "channels_name": flowcfg.CHANNELS_NAME}

    def _flow_entries(self) -> dict:
        """Defaults mode: {setting name: {id, title, description, default, editable}} of the flow-setting entries."""
        found = {}
        for ident, entry in manifest.light(self.root).items():
            if entry.get("kind") == "flow-setting":
                found[ident[len(manifest.FLOW_PREFIX):]] = {"id": ident, "title": entry.get("title", ident), "description": entry.get("description", ""),
                                                            "default": entry["default"], "editable": entry.get("editable") is not False}
        return found

    @staticmethod
    def _flow_payload(body: object) -> dict | None:
        """The optional `flow` part of a save: {small_tasks, doc_channels, files, channels}; any part may be absent (not changed)."""
        flow = body.get("flow") if isinstance(body, dict) else None
        if flow is None:
            return None
        if not isinstance(flow, dict) or set(flow) - {"small_tasks", "doc_channels", "files", "channels"}:
            raise ApiError(400, "flow must be {small_tasks, doc_channels, files, channels}")
        problems = []
        if flow.get("small_tasks", flowcfg.SMALL_TASKS[0]) not in flowcfg.SMALL_TASKS:
            problems.append(f"flow.small_tasks must be one of {list(flowcfg.SMALL_TASKS)}")
        if flow.get("doc_channels", flowcfg.CHANNEL_MODES[0]) not in flowcfg.CHANNEL_MODES:
            problems.append(f"flow.doc_channels must be one of {list(flowcfg.CHANNEL_MODES)}")
        if flow.get("files") is not None:
            problems += flowcfg.validate_policy({"files": flow["files"]}) if isinstance(flow["files"], dict) else ["flow.files must be an object"]
        if flow.get("channels") is not None:
            problems += flowcfg.validate_channels({"channels": flow["channels"]}) if isinstance(flow["channels"], list) else ["flow.channels must be a list"]
        if problems:
            raise ApiError(422, "the Flow settings are not valid", problems)
        return flow

    def _reject_locked_flow(self, flow: dict | None) -> None:
        """422 for a Flow setting with `editable: false` that the save changes (a value equal to the saved one passes)."""
        locked = manifest.flow_locked(self.root) if flow else set()
        if not locked:
            return
        try:
            now = self.flow_state()
        except ApiError:
            return
        bad = []
        for name in ("small_tasks", "doc_channels"):
            if name in locked and name in flow and flow[name] != now["settings"][name]:
                bad.append(f"flow setting '{name}' is not editable (editable: false in {manifest.PATH})")
        for kind, value in (flow.get("files") or {}).items():
            if f"files.{kind}" in locked and value != now["files"].get(kind):
                bad.append(f"flow setting 'files.{kind}' is not editable (editable: false in {manifest.PATH})")
        if bad:
            raise ApiError(422, "the choice changes an entry that is not editable", bad)

    def _write_flow(self, flow: dict, data: dict) -> list[tuple[Path, str | None]]:
        """Put the Flow settings into the config `data` and write the two project files; returns (path, old text) to restore."""
        data["flow"] = {**(data.get("flow") if isinstance(data.get("flow"), dict) else {}),
                        **{k: flow[k] for k in ("small_tasks", "doc_channels") if k in flow}}
        written = []
        for key, name, schema, field in (("files", flowcfg.FILES_NAME, flowcfg.FILES_SCHEMA, "files"),
                                         ("channels", flowcfg.CHANNELS_NAME, flowcfg.CHANNELS_SCHEMA, "channels")):
            if flow.get(key) is None:
                continue
            path = self.data_dir / name
            old = path.read_text(encoding="utf-8") if path.is_file() else None
            text = json.dumps({"schema": schema, field: flow[key]}, indent=2, ensure_ascii=False) + "\n"
            if text != old:
                compiler._atomic_write(path, text)
                written.append((path, old))
        return written

    # ----- presets (docs/specs/configurator-presets/SPEC.md): the PRESET and PROJECT layers -----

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

    def _unchanged(self, seen: object, view: str, *names: str) -> None:
        """409 when a file is no longer what the page loaded."""
        paths = self._tracked(view)
        stale = [_label(str(paths[n]), self.base) for n in names if not isinstance(seen, dict) or seen.get(n) != self._digest(paths[n])]
        if stale:
            raise ApiError(409, "changed on disk since the page loaded; nothing was saved: " + ", ".join(stale), stale)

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

    @staticmethod
    def _fields(body: object, *names: str) -> dict:
        if not isinstance(body, dict) or set(body) - set(names):
            raise ApiError(400, f"body must be {{{', '.join(names)}}}")
        return body

    def preset_view(self, body: object) -> dict:
        return self._block(self._preset_id(self._fields(body, "preset").get("preset")))

    def preset_new(self, body: object) -> dict:
        body = self._fields(body, "name", "source")
        source = self._preset_id(body.get("source", presets.SOCRATEX))
        try:
            made = presets.create(body.get("name"), source, self.root)
        except (core.ConfigError, OSError) as exc:
            raise ApiError(422, str(exc)) from exc
        return self._block(made)

    def preset_from_project(self, body: object) -> dict:
        """A new preset that holds what one project gets from its preset plus its own overrides."""
        body = self._fields(body, "name", "project")
        key = body.get("project")
        if self.defaults or key not in presets.project_keys(self.root):
            raise ApiError(404, f"'{key}' is not a registered project")
        other = self.sibling(key)
        with presets.fallback():
            ctx, assigned = other._context(), other._assigned()
            try:
                rows = layerview.items(ctx, assigned, assigned)
                own = {r["key"]: r["project"]["value"] for r in rows
                       if r["project"]["own"] and r["presettable"] and r["editable"]}
                base = None if assigned == presets.SOCRATEX else presets.load(presets.path(assigned, self.root))
                data = layerview.change(ctx, base, own, [], ctx.values(ctx.resolved("socratex", assigned), False))
                made = presets.add(body.get("name"), data, self.root)
            except layerview.Rejected as exc:
                raise ApiError(422, "the project's settings cannot be put into a preset", exc.problems) from exc
            except (compiler.CompileError, core.ConfigError, ValueError, OSError) as exc:
                raise ApiError(422, str(exc)) from exc
        return self._block(made)

    def preset_rename(self, body: object) -> dict:
        body = self._fields(body, "preset", "name", "hash")
        ident = self._preset_id(body.get("preset"))
        if ident != presets.SOCRATEX:
            self._unchanged({"preset": body.get("hash")}, ident, "preset")
        try:
            presets.rename(ident, body.get("name"), self.root)
        except (core.ConfigError, OSError) as exc:
            raise ApiError(422, str(exc)) from exc
        return self._block(ident)

    def preset_delete(self, body: object) -> dict:
        value = self._fields(body, "preset").get("preset")
        ident = self._preset_id(value, must_exist=False)
        try:
            presets.delete(ident, self.root)
        except (core.ConfigError, OSError) as exc:
            raise ApiError(409, str(exc)) from exc
        return self._block(self._assigned())

    def preset_star(self, body: object) -> dict:
        """Star a preset and recompile what follows the star."""
        body = self._fields(body, "preset", "hash")
        ident = self._preset_id(body.get("preset"))
        self._unchanged({"star": body.get("hash")}, ident, "star")
        path = presets.star_file(self.root)
        old = path.read_text(encoding="utf-8") if path.is_file() else None
        try:
            before, keys = self._lists(), self._star_affects(ident)
            presets.star(ident, self.root)
            after = self._lists()
            self._default_off()                      # the machine-wide part must still resolve with the new star
        except (compiler.CompileError, core.ConfigError, OSError) as exc:
            self._restore(path, old)
            raise ApiError(422, "that preset does not compile; the star was not moved", [str(exc)]) from exc
        results = self._recompile(keys) + self._compile_global()
        downloads = self._downloads(["ext:", "profile:"]) if before != after else []
        return {"saved": str(path), "results": results, "downloads": downloads, "block": self._block(ident)}

    def _star_affects(self, ident: str) -> list[str]:
        """The projects a star on `ident` recompiles: those that follow the star, or all of them when the machine-wide rules
        it switches off differ (every project part notes them)."""
        try:
            wide = compiler.leveled_global(self.root)
            soft = compiler.builtin_levels(self.root)["per_project"]
            load = compiler.load_from_values(core.resolve(None, self.root, preset=ident)["values"])
            differs = compiler._off_ids(wide, load, soft) != compiler.default_off(wide, soft, self.root)  # noqa: SLF001
        except (compiler.CompileError, core.ConfigError):
            differs = True
        return presets.project_keys(self.root) if differs else presets.followers(self.root)

    def _lists(self) -> list:
        """The extensions and profiles of a folder without a project (what a download check depends on)."""
        values = core.resolve(None, self.root)["values"]
        return [sorted(values.get("extensions", [])), sorted(values.get("profiles", []))]

    def _compile_global(self) -> list[dict]:
        """[] or the failure row of the machine-wide part (what folders without a project read)."""
        try:
            compiler.compile_global(self.root)
        except (compiler.CompileError, core.ConfigError, OSError) as exc:
            return [{"project": compiler.GLOBAL_KEY, "ok": False, "error": str(exc), "changed": False}]
        return []

    def preset_assign(self, body: object) -> dict:
        """Choose the preset of this project; choosing the starred one removes the field, so the project follows the star."""
        body = self._fields(body, "preset", "hash")
        ident = self._preset_id(body.get("preset"))
        path = self.project_json
        if not path.is_file():
            raise ApiError(409, f"project '{self.key}' has no local/projects/{self.key}/project.json; run `sox project init` first")
        self._unchanged({"project_json": body.get("hash")}, ident, "project_json")
        old = path.read_text(encoding="utf-8")
        data = json.loads(old)
        data.pop("preset", None)
        with presets.fallback():
            if ident != presets.starred(self.root):
                data["preset"] = ident
        compiler._atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        try:
            self._compile()
        except (core.ConfigError, compiler.CompileError, OSError) as exc:
            self._restore(path, old)
            raise ApiError(422, "the project does not compile with that preset; nothing was changed", [str(exc)]) from exc
        return self._block(ident)

    def _downloads(self, keys: list[str]) -> list[str]:
        """Downloads after a save that touched the extension or profile switches; a failure never hides the saved result."""
        if not any(k.startswith(("ext:", "profile:")) for k in keys):
            return []
        try:
            with presets.fallback():
                return self._download_enabled()
        except Exception as exc:
            return [f"Download check failed: {exc}"]

    def global_save(self, body: object) -> dict:
        """Write compile.global_load of the machine-wide file only; no project config is touched."""
        body = self._fields(body, "global_load", "hash")
        self._unchanged({"machine": body.get("hash")}, presets.SOCRATEX, "machine")
        gload = self._read_payload({"rules": {}, "global_load": body.get("global_load") or {}})[3]
        path = presets.machine_file(self.root)
        old = path.read_text(encoding="utf-8") if path.is_file() else None
        text = self._machine_wide_text(path, old, gload)
        backup = None
        if text != old:
            backup = str(visual._backup())
            compiler._atomic_write(path, text)
        try:
            result = compiler.compile_project(self._argument(), self.root)
        except (core.ConfigError, compiler.CompileError) as exc:
            self._restore(path, old)
            raise ApiError(422, "the saved config did not compile; the old file was restored", [str(exc)]) from exc
        target = self.repo / delivery.LINK_NAME
        if delivery._ours(target, compiler.compiled_dir(self.root)):
            delivery.link(self.repo, Path(result["file"]), compiler.compiled_dir(self.root))
        return {"saved": str(path), "backup": backup, "compiled": {"changed": result["changed"], "chars": result["chars"]}}

    def global_default(self, body: object) -> dict:
        """Ship the GLOBAL tab, as sent, as what a fresh install loads: the levels of the machine-wide rules become manifest
        defaults and the Visual switches the inventory defaults. The machine-wide file is never written. `left_out`: levels
        the manifest cannot ship."""
        if not self.home:
            raise ApiError(403, "the default global config can be changed only in a configurator opened in the SocratexAI project")
        body = self._fields(body, "global_load", "visual", "hash")
        self._unchanged({"preset": body.get("hash")}, presets.SOCRATEX, "preset")            # the manifest
        switches = body.get("visual") or {}
        if not isinstance(switches, dict):
            raise ApiError(400, "visual must be an object")
        gload = self._read_payload({"rules": {}, "global_load": body.get("global_load") or {}})[3]
        known, entries, left_out = set(self._rule_entries()), {}, []
        for row in self._items({k: {} for k in compiler.LOAD_KEYS}, gload):
            if row["scope"] != "global" or not row["inline"] or row["level"] == row["default_level"]:
                continue
            if row.get("required"):
                left_out.append(f"{row['id']}: a required rule ships switched on")
            elif row["id"] not in known:
                left_out.append(f"{row['id']}: no entry in {manifest.PATH}")
            else:
                entries[row["id"]] = {"default": row["level"]}
        try:
            shipped = bool(switches) and visual.ship_defaults(switches, self.root)
        except visual.VisualError as exc:
            raise ApiError(400, str(exc)) from exc
        changed, results = self._write_defaults(entries)
        files = [manifest.PATH] if changed or shipped else []
        return {"changed": changed + (["visual"] if shipped else []), "left_out": left_out, "repo_files": files, "results": results,
                "downloads": []}

    def _write_defaults(self, entries: dict) -> tuple[list[str], list[dict]]:
        """Write shipped defaults (the path of `sox configure --defaults`) and recompile everything that may get them."""
        if not entries:
            return [], []
        required = {a["id"] for a in rule_atoms.scan(self.root)[0] if a["required"]}
        try:
            changed = manifest.apply_defaults(self.root, entries, manifest.file_hash(self.root), required)["changed"]
        except manifest.ManifestError as exc:
            raise ApiError(409 if str(exc).startswith("conflict:") else 422, str(exc)) from exc
        results = self._recompile(presets.project_keys(self.root)) + self._compile_global() if changed else []
        return changed, results

    def _default_off(self) -> set[str]:
        wide = compiler.leveled_global(self.root)
        return compiler.default_off(wide, compiler.builtin_levels(self.root)["per_project"], self.root)

    def _recompile(self, keys: list[str]) -> list[dict]:
        """Compile every project of `keys`; a failure is reported and that project keeps its old text."""
        targets, out = dict(compiler.project_targets(self.root)), []
        for key in keys:
            try:
                argument = targets[key]
                result = compiler.compile_project(argument, self.root)
                repo = Path(argument)
                if repo.is_dir() and delivery._ours(repo / delivery.LINK_NAME, compiler.compiled_dir(self.root)):
                    delivery.link(repo, Path(result["file"]), compiler.compiled_dir(self.root))
                out.append({"project": key, "ok": True, "error": None, "changed": result["changed"]})
            except Exception as exc:                        # one broken project must not hide the result of the others
                out.append({"project": key, "ok": False, "error": str(exc) or type(exc).__name__, "changed": False})
        return out

    def preset_save(self, body: object) -> dict:
        """Write one preset and recompile its users. The SocratexAI preset is the repo defaults (`_save_defaults`)."""
        body = self._fields(body, "preset", "set", "reset", "hash")
        ident = self._preset_id(body.get("preset"))
        if ident == presets.SOCRATEX:
            return self._save_defaults(body)
        self._unchanged({"preset": body.get("hash")}, ident, "preset")
        ctx = self._context()
        path = presets.path(ident, self.root)
        try:
            changes, reset = layerview.check(ctx, body.get("set", {}), body.get("reset", []), preset=True)
            old = path.read_text(encoding="utf-8")
            data = layerview.read_json(path)
            name = data.pop("name", None)
            data = layerview.change(ctx, data, changes, reset, ctx.values(ctx.resolved("socratex", ident), False))
            if name is not None:
                data = {"schema_version": data.pop("schema_version"), "name": name, **data}
        except layerview.Rejected as exc:
            raise ApiError(422, "the choice is not valid; nothing was saved", exc.problems) from exc
        except (compiler.CompileError, core.ConfigError, ValueError) as exc:
            raise ApiError(409, str(exc)) from exc
        results = []
        if changes or reset:
            star = presets.starred(self.root) == ident
            try:
                off_before = self._default_off()
                compiler._atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
                off_changed = off_before != self._default_off()
            except (compiler.CompileError, core.ConfigError) as exc:
                self._restore(path, old)
                raise ApiError(422, "the preset does not compile; the old file was restored", [str(exc)]) from exc
            # every project part notes what the starred preset switches off
            results = self._recompile(presets.project_keys(self.root) if off_changed else presets.users(ident, self.root))
            if star:                                        # folders without a project read _GLOBAL only
                results += self._compile_global()
        return {"saved": str(path), "results": results, "downloads": self._downloads([*changes, *reset]), "block": self._block(ident)}

    def _save_defaults(self, body: dict) -> dict:
        """Write the changed values as the `default` of their manifest entries; every project may get them."""
        if not self.home:
            raise ApiError(403, f"the {presets.SOCRATEX_NAME} preset can be changed only in a configurator opened in the "
                                "SocratexAI project; copy it to a new preset instead")
        self._unchanged({"preset": body.get("hash")}, presets.SOCRATEX, "preset")
        ctx = self._context()
        try:
            changes, reset = layerview.check(ctx, body.get("set", {}), body.get("reset", []), preset=True)
        except layerview.Rejected as exc:
            raise ApiError(422, "the choice is not valid; nothing was saved", exc.problems) from exc
        problems = [f"'{k}' cannot be reset: nothing is below the {presets.SOCRATEX_NAME} preset" for k in reset]
        problems += [f"'{k}' is not held by {manifest.PATH}" for k in changes if ctx.manifest_id(k) is None]
        if problems:
            raise ApiError(422, "the choice is not valid; nothing was saved", problems)
        results = self._write_defaults({ctx.manifest_id(k): {"default": v} for k, v in changes.items()})[1]
        return {"saved": manifest.PATH, "results": results, "downloads": self._downloads(list(changes)),
                "block": self._block(presets.SOCRATEX)}

    def project_save(self, body: object) -> dict:
        """Write the project's own files only; everything is restored when the result does not compile."""
        body = self._fields(body, "set", "reset", "hashes")
        if self.defaults:
            raise ApiError(403, "this page edits the SocratexAI defaults; it never writes a project config")
        if not self.project_json.is_file():
            raise ApiError(409, f"project '{self.key}' has no local/projects/{self.key}/project.json; run `sox project init` first")
        assigned = self._assigned()
        self._unchanged(body.get("hashes"), assigned, "project", "flow_files", "channels")
        ctx = self._context()
        try:
            changes, reset = layerview.check(ctx, body.get("set", {}), body.get("reset", []), preset=False)
            asked = [*changes, *reset]
            changes, reset, writes = layerview.project_files(ctx, changes, reset)
            if changes or reset:
                below = ctx.values(ctx.resolved("repo", assigned), False)
                data = layerview.change(ctx, layerview.read_json(self.config_path), changes, reset, below)
                writes[self.config_path] = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        except layerview.Rejected as exc:
            raise ApiError(422, "the choice is not valid; nothing was saved", exc.problems) from exc
        except (compiler.CompileError, core.ConfigError, ValueError) as exc:
            raise ApiError(409, str(exc)) from exc
        old = {p: (p.read_text(encoding="utf-8") if p.is_file() else None) for p in writes}
        try:
            for path, text in writes.items():
                self._put(path, text)
            result = compiler.compile_project(self._argument(), self.root)
        except (core.ConfigError, compiler.CompileError, OSError) as exc:
            for path, text in old.items():
                self._restore(path, text)
            raise ApiError(422, "the saved config did not compile; the old files were restored", [str(exc)]) from exc
        link = None
        target = self.repo / delivery.LINK_NAME
        if delivery._ours(target, compiler.compiled_dir(self.root)):
            link = delivery.link(self.repo, Path(result["file"]), compiler.compiled_dir(self.root))
        return {"saved": [str(p) for p in writes], "link": link, "downloads": self._downloads(asked), "block": self._block(assigned),
                "compiled": {"changed": result["changed"], "chars": result["chars"], "file": result["file"], "fits": result["fits"]}}

    # ----- preview and save -----

    def _read_payload(self, body: object) -> tuple[dict, list[str] | None, dict | None, dict | None]:
        if not isinstance(body, dict) or not isinstance(body.get("rules"), dict):
            raise ApiError(400, "body must be {rules: {mode, groups, ids}, load: {layers, groups, ids}, actions: [...]}")
        rules = body["rules"]
        stray = sorted(set(rules) - {"mode", "groups", "ids"})
        if stray:
            raise ApiError(422, "the choice does not match the config schema", [f"unknown key 'compile.rules.{k}'" for k in stray])
        choice = {"mode": rules.get("mode", "all"), "groups": rules.get("groups", []), "ids": rules.get("ids", [])}
        acts = body.get("actions")
        if acts is not None and not (isinstance(acts, list) and all(isinstance(a, str) for a in acts)):
            raise ApiError(400, "actions must be a list of action names")
        fragment = {"schema_version": core.SUPPORTED_VERSION, "compile": {"rules": choice}}
        load = body.get("load")
        if load is not None:
            stray = sorted(set(load) - set(compiler.LOAD_KEYS)) if isinstance(load, dict) else ["(not an object)"]
            if stray:
                raise ApiError(422, "the choice does not match the config schema", [f"unknown key 'compile.load.{k}'" for k in stray])
            fragment["compile"]["load"] = load
        gload = body.get("global_load")
        if gload is not None:
            stray = sorted(set(gload) - set(compiler.LOAD_KEYS)) if isinstance(gload, dict) else ["(not an object)"]
            if stray:
                raise ApiError(422, "the choice does not match the config schema", [f"unknown key 'compile.global_load.{k}'" for k in stray])
            fragment["compile"]["global_load"] = gload
        if acts is not None:
            fragment["compile"]["actions"] = {"enabled": acts}
        problems = core.validate(fragment, core._schema(), "$")
        if problems:
            raise ApiError(422, "the choice does not match the config schema", problems)
        if not self.defaults:
            self._reject_locked(load, gload, acts)
        def norm(v):
            return {k: dict(v.get(k) or {}) for k in compiler.LOAD_KEYS} if v is not None else None
        return choice, acts, norm(load), norm(gload)

    def _reject_locked(self, load: dict | None, gload: dict | None, acts: list[str] | None) -> None:
        """422 for a write that changes an entry with `editable: false`. A value equal to the saved one passes (the page sends
        the whole choice back, and the compiler ignores a stale one)."""
        locked = manifest.locked_ids(self.root)
        if not locked:
            return
        try:
            values = compiler.config_values(self._argument(), self.root)
            index = action_registry.build(self.root)
        except (compiler.CompileError, action_registry.ActionsError):
            return
        saved = {"load": compiler.load_from_values(values)["ids"], "global_load": compiler.global_load(self.root)["ids"]}
        bad = []
        for name, part in (("load", load), ("global_load", gload)):
            for ident, level in ((part or {}).get("ids") or {}).items():
                if ident in locked and saved[name].get(ident) != level:
                    bad.append(f"'{ident}' is not editable (editable: false in {manifest.PATH}); compile.{name}.ids cannot change it")
        if acts is not None:
            now = set(action_registry.enabled_ids(values, index, self.repo, self.root))
            for ident in locked & set(index["actions"]):
                if (ident in acts) != (ident in now):
                    bad.append(f"action '{ident}' is not editable (editable: false in {manifest.PATH})")
        if bad:
            raise ApiError(422, "the choice changes an entry that is not editable", bad)

    @core.read_memo()
    def preview(self, body: object) -> dict:
        """Sizes of the compiled result for a choice that is not saved. Errors are returned, not raised (the page shows them)."""
        with presets.fallback():
            return self._preview(body)

    def _preview(self, body: object) -> dict:
        choice, acts, load, gload = self._read_payload(body)
        try:
            result = compiler.compile_project(self._argument(), self.root, choice=choice, dry_run=True, actions=acts, load=load,
                                              global_load_override=gload)
            items = self._items(load, gload)
        except compiler.CompileError as exc:
            return {"ok": False, "errors": [str(exc)]}
        glob = result["global_chars"]
        cold = result["on_demand_chars"] + result["global_on_demand_chars"]
        return {"ok": True, "errors": [], "project_chars": result["chars"], "global_chars": glob, "total_chars": glob + result["chars"],
                "project_tokens": compiler.tokens(result["chars"]), "global_tokens": compiler.tokens(glob),
                "total_tokens": compiler.tokens(glob + result["chars"]), "on_demand_chars": cold, "on_demand_tokens": compiler.tokens(cold),
                "fits": result["fits"], "rules": result["rules"], "levels": {i["id"]: i["level"] for i in items}}

    def save(self, body: object) -> dict:
        if self.defaults:
            raise ApiError(403, "this page edits the SocratexAI defaults; it never writes a project config")
        choice, acts, load, gload = self._read_payload(body)
        flow = self._flow_payload(body)
        self._reject_locked_flow(flow)
        if not self.project_json.is_file():
            raise ApiError(409, f"project '{self.key}' has no local/projects/{self.key}/project.json; run `sox project init` first")
        check = self.preview(body)
        if not check["ok"]:
            raise ApiError(422, "the choice cannot be compiled; nothing was saved", check["errors"])
        path = self.config_path
        old_text = path.read_text(encoding="utf-8") if path.is_file() else None
        try:
            data = json.loads(old_text) if old_text else {"schema_version": core.SUPPORTED_VERSION}
        except ValueError as exc:
            raise ApiError(409, f"{path} is not valid JSON ({exc}); fix it by hand first") from exc
        if not isinstance(data, dict):
            raise ApiError(409, f"{path}: top level must be an object")
        section = data.get("compile", {})
        if not isinstance(section, dict) or core._directive(section):
            raise ApiError(409, f"{path}: key 'compile' is not a plain object; edit it by hand")
        data["compile"] = section
        data["compile"]["rules"] = choice
        if load is not None:
            data["compile"]["load"] = load
        if acts is not None:
            data["compile"]["actions"] = {"enabled": list(dict.fromkeys(acts))}       # replaces the project's single switches
        flow_written = self._write_flow(flow, data) if flow is not None else []
        text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        wide_path = self.base / "local" / "overrides" / "config.json"
        wide_old = wide_path.read_text(encoding="utf-8") if wide_path.is_file() else None
        wide_text = self._machine_wide_text(wide_path, wide_old, gload) if gload is not None else None
        backup = None
        if wide_text is not None and wide_text != wide_old:
            backup = str(visual._backup())
            compiler._atomic_write(wide_path, wide_text)
        compiler._atomic_write(path, text)
        try:
            core.load_layer_file(path)
            result = compiler.compile_project(self._argument(), self.root)
        except (core.ConfigError, compiler.CompileError) as exc:
            self._restore(path, old_text)
            self._restore(wide_path, wide_old)
            for flow_path, flow_old in flow_written:
                self._restore(flow_path, flow_old)
            raise ApiError(422, "the saved config did not compile; the old file was restored", [str(exc)]) from exc
        link = None
        target = self.repo / delivery.LINK_NAME
        if delivery._ours(target, compiler.compiled_dir(self.root)):
            link = delivery.link(self.repo, Path(result["file"]), compiler.compiled_dir(self.root))
        return {"saved": str(path), "compiled": {"changed": result["changed"], "chars": result["chars"], "file": result["file"],
                                                  "fits": result["fits"]},
                "link": link, "preview": check, "backup": backup, "downloads": self._download_enabled(),
                "message": "Saved and compiled. The change applies from the next session."}

    @staticmethod
    def _machine_wide_text(path: Path, old_text: str | None, gload: dict) -> str:
        """The machine-wide override file with compile.global_load replaced; nothing else in it is touched."""
        try:
            data = json.loads(old_text) if old_text else {"schema_version": core.SUPPORTED_VERSION}
        except ValueError as exc:
            raise ApiError(409, f"{path} is not valid JSON ({exc}); fix it by hand first") from exc
        section = data.get("compile", {}) if isinstance(data, dict) else None
        if not isinstance(section, dict) or core._directive(section):
            raise ApiError(409, f"{path}: key 'compile' is not a plain object; edit it by hand")
        data["compile"] = section
        if any(gload.values()):
            section["global_load"] = gload
        else:
            section.pop("global_load", None)
            if not section:
                del data["compile"]
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"

    @staticmethod
    def _restore(path: Path, old_text: str | None) -> None:
        if old_text is None:
            path.unlink(missing_ok=True)
        else:
            compiler._atomic_write(path, old_text)


def ext_default_enabled(root: Path | None) -> list[str]:
    import extensions
    return extensions.default_enabled(root)


def ext_errors():
    import extensions
    return extensions.ExtensionError


def _custom(item: dict, base: Path) -> dict | None:
    """Where a rule was changed by this project: it overrides another rule, or another rule appends to it."""
    atom = item.get("atom") or {}
    if item.get("overrides"):
        return {"mode": item["override_mode"], "target": item["overrides"], "where": f"{_label(item['source'], base)}:{atom.get('line', 0)}"}
    by = item.get("overridden_by")
    if by:
        return {"mode": "appended", "target": "", "where": "; ".join(f"{_label(b['source'], base)}:{b['line']}" for b in by)}
    return None


def _short(text: str, limit: int = 110) -> str:
    line = " ".join(text.split())
    return line if len(line) <= limit else line[:limit - 1].rstrip() + "\u2026"


def _label(source: str, base: Path) -> str:
    if source.startswith("("):
        return source
    try:
        return Path(source).relative_to(base).as_posix()
    except ValueError:
        return source


# ---------- HTTP ----------

def page(launch: Session) -> bytes:
    """The page with the scope of its browser cache: the code version (a new shape of the state drops what was stored), the
    SocratexAI root and mode the server runs for, and the project the page was opened in."""
    code = hashlib.sha256()
    for source in [*sorted(Path(__file__).resolve().parent.glob("*.py")), PAGE]:
        code.update(source.read_bytes())
    where = hashlib.sha256(f"{launch.base.resolve()}|{launch.defaults}|{launch.home}".encode()).hexdigest()
    return (PAGE.read_bytes().replace(b"__SOX_CACHE__", f"{code.hexdigest()[:12]}:{where[:12]}".encode())
            .replace(b"__SOX_PROJECT__", html.escape(launch.key).encode("utf-8")))

class Guard:
    """Liveness of the page: when to stop the server."""

    def __init__(self, idle_timeout: float, heartbeat_timeout: float, bye_grace: float = BYE_GRACE) -> None:
        self.idle_timeout, self.heartbeat_timeout, self.bye_grace = idle_timeout, heartbeat_timeout, bye_grace
        now = time.monotonic()
        self.last_request = now
        self.last_ping: float | None = None
        self.bye_at: float | None = None
        self.saved_at: float | None = None

    def touch(self, ping: bool = False) -> None:
        now = time.monotonic()
        self.last_request, self.bye_at = now, None
        if ping:
            self.last_ping = now

    def bye(self) -> None:
        self.bye_at = time.monotonic()

    def saved(self) -> None:
        self.saved_at = time.monotonic()

    def reason(self, now: float | None = None) -> str | None:
        now = time.monotonic() if now is None else now
        if self.saved_at is not None and now - self.saved_at > SAVED_GRACE:
            return "saved"
        if self.bye_at is not None and now - self.bye_at > self.bye_grace:
            return "page closed"
        if self.last_ping is not None and now - self.last_ping > self.heartbeat_timeout:
            return "page stopped answering"
        if now - self.last_request > self.idle_timeout:
            return "idle"
        return None


class ConfigServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, session: Session, port: int = 0, idle_timeout: float = IDLE_TIMEOUT,
                 heartbeat_timeout: float = HEARTBEAT_TIMEOUT, bye_grace: float = BYE_GRACE) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.session = session
        self.guard = Guard(idle_timeout, heartbeat_timeout, bye_grace)
        self.stop_reason: str | None = None
        self.port = self.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def run(self, poll: float = 0.5) -> str:
        """Serve until the guard says stop; returns the reason."""
        thread = threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        thread.start()
        try:
            while True:
                reason = self.guard.reason()
                if reason:
                    self.stop_reason = reason
                    return reason
                time.sleep(poll)
        finally:
            self.shutdown()
            self.server_close()


class _Handler(BaseHTTPRequestHandler):
    server: ConfigServer
    server_version = "sox-configure"

    def log_message(self, *_args: object) -> None:       # quiet: the terminal shows only what `sox configure` prints
        return

    # ----- checks -----

    def _allowed_hosts(self) -> set[str]:
        return {f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}"}

    def _check_origin(self) -> None:
        if self.headers.get("Host", "") not in self._allowed_hosts():
            raise ApiError(403, "unexpected Host header")
        origin = self.headers.get("Origin")
        if origin is not None and origin not in {f"http://{h}" for h in self._allowed_hosts()}:
            raise ApiError(403, "unexpected Origin")

    # ----- replies -----

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                                    "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: object) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, exc: ApiError) -> None:
        self._json(exc.status, {"error": exc.message, "details": exc.details})

    # ----- routes -----

    def do_GET(self) -> None:
        try:
            self._check_origin()
            url = urlsplit(self.path)
            if url.path == "/":
                self.server.guard.touch()
                self._send(200, page(self.server.session), "text/html; charset=utf-8")
            elif url.path == "/api/state":
                self.server.guard.touch()
                self._json(200, self._session().state())
            elif url.path == "/api/details":
                self.server.guard.touch()
                self._json(200, self._session().details())
            else:
                raise ApiError(404, "not found")
        except ApiError as exc:
            self._error(exc)

    def _session(self) -> Session:
        """The session of the project the page shows (header X-Project: a registered key, nothing else)."""
        launch, key = self.server.session, unquote(self.headers.get("X-Project", ""))
        return launch if launch.defaults or not key else launch.sibling(key)

    def do_POST(self) -> None:
        try:
            self._check_origin()
            url = urlsplit(self.path)
            if url.path == "/api/bye":
                self.server.guard.bye()
                self._json(200, {"ok": True})
                return
            body = self._body()
            self.server.guard.touch(ping=url.path == "/api/ping")
            if url.path == "/api/ping":
                self._json(200, {"ok": True})
            else:
                self._post(url.path, body)
        except ApiError as exc:
            self._error(exc)

    def _post(self, path: str, body: object) -> None:
        if path not in READ_ROUTES:                        # a broken record hides its thing: saving now could drop its setting
            broken = records.collect(self.server.session.root)[1]
            if broken:
                raise ApiError(409, "a record file is broken: fix it before anything is saved", broken)
        session = self._session()
        if path == "/api/open":
            self._json(200, session.open_row(body))
        elif path == "/api/comment" and not session.defaults:
            self._json(200, session.comment(body))
        elif path == "/api/task" and not session.defaults:
            self._json(200, session.save_task())
        elif path == "/api/override" and not session.defaults:
            self._json(200, session.override(body))
        elif path == "/api/storage/plan" and not session.defaults:
            self._json(200, session.storage_plan(body))
        elif path == "/api/storage/apply" and not session.defaults:
            self._json(200, session.storage_apply(body))
        elif path in PRESET_ROUTES and not session.defaults:
            self._json(200, getattr(session, PRESET_ROUTES[path])(body))
        elif path == "/api/preview":
            self._json(200, session.preview(body))
        elif path == "/api/visual/plan":
            self._json(200, session.visual_plan(body))
        elif path == "/api/visual/apply":
            self._json(200, session.visual_apply(body))
        elif path == "/api/options/plan":
            self._json(200, session.options_plan(body))
        elif path == "/api/options/apply":
            self._json(200, session.options_apply(body))
        elif path == "/api/tool/check":
            self._json(200, session.tool_check(body))
        elif path == "/api/tool/update":
            self._json(200, session.tool_update(body))
        elif path == "/api/pack/plan":
            self._json(200, session.pack_plan(body))
        elif path == "/api/pack/apply":
            self._json(200, session.pack_apply(body))
        elif path == "/api/defaults/apply":
            self._json(200, session.defaults_apply(body))
        elif path == "/api/save":
            self._json(200, session.save(body))
            self.server.guard.saved()                    # the server stops a moment after a successful save
        else:
            raise ApiError(404, "not found")

    def _body(self) -> object:
        if "application/json" not in self.headers.get("Content-Type", ""):
            raise ApiError(415, "Content-Type must be application/json")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ApiError(400, "bad Content-Length") from None
        if length < 0 or length > MAX_BODY:
            left = min(max(length, 0), 16 * MAX_BODY)    # read it away, else Windows resets the connection before the reply
            while left and (chunk := self.rfile.read(min(left, 65536))):
                left -= len(chunk)
            raise ApiError(413, "request body too large")
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except ValueError as exc:
            raise ApiError(400, f"body is not valid JSON: {exc}") from exc


def serve(session: Session, port: int = 0, **options: float) -> ConfigServer:
    """The server on the asked port; without one on the usual port, else on a free one."""
    if not port:
        try:
            return ConfigServer(session, USUAL_PORT, **options)
        except OSError:
            pass
    return ConfigServer(session, port, **options)


def open_browser(url: str) -> bool:
    import webbrowser
    try:
        return bool(webbrowser.open(url))
    except webbrowser.Error:
        return False
