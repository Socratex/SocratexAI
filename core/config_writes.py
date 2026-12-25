"""Everything the configurator writes: saves, presets, packs and notes. Standard library only."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import actions as action_registry
import compiler
import core
import delivery
import flowcfg
import hookswitch
import knowledge
import layerview
import manifest
import toolver
import options
import overridefile
import presets
import rownotes
import rules as rule_atoms
import visual
from config_base import ApiError, ext_errors, _label


class Writes:
    def open_row(self, body: object) -> dict:
        path = self._row_file(body.get("key") if isinstance(body, dict) else None)
        if path is None:
            raise ApiError(404, "this row has no file")
        mode = body.get("mode", "file")
        if mode not in ("file", "folder"):
            raise ApiError(400, "mode is file or folder")
        if mode == "folder" and path.is_file():
            path = path.parent                                  # the file's own folder; a folder opens itself
        return {"opened": rownotes.open_file(path), "file": _label(str(path), self.base)}

    def comment(self, body: object) -> dict:
        if not isinstance(body, dict) or not isinstance(body.get("text"), str) or not isinstance(body.get("label"), str) \
                or len(body["text"]) > rownotes.MAX_TEXT or len(body["label"]) > 300:
            raise ApiError(400, f"body must be {{key, label, text}} with at most {rownotes.MAX_TEXT} characters of text")
        path = self._row_file(body.get("key"))
        rownotes.set_comment(self.base, self.key, body["key"], body["text"], body["label"],
                             _label(str(path), self.base) if path else "")
        return self.comments_state()

    def save_task(self) -> dict:
        try:
            path = rownotes.save_task(self.base, self.key, self.repo)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        return {"file": _label(str(path), self.base), "comments": self.comments_state()}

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

    def _unchanged(self, seen: object, view: str, *names: str) -> None:
        """409 when a file is no longer what the page loaded."""
        paths = self._tracked(view)
        stale = [_label(str(paths[n]), self.base) for n in names if not isinstance(seen, dict) or seen.get(n) != self._digest(paths[n])]
        if stale:
            raise ApiError(409, "changed on disk since the page loaded; nothing was saved: " + ", ".join(stale), stale)

    @staticmethod
    def _fields(body: object, *names: str) -> dict:
        if not isinstance(body, dict) or set(body) - set(names):
            raise ApiError(400, f"body must be {{{', '.join(names)}}}")
        return body

    def preset_view(self, body: object) -> dict:
        return self._block(self._preset_id(self._fields(body, "preset").get("preset")))

    def compare(self, body: object) -> dict:
        """What another preset or project holds, for the compare mode of the page (read only):
        {kind, target, name, values: {item key: value}, comments: {row key: text}, overrides: {rule id: {mode, text}}}.
        Presets carry no notes; a project's notes are its row comments and the rule notes of its OVERRIDES.md."""
        body = self._fields(body, "kind", "target")
        kind, target = body.get("kind"), body.get("target")
        if kind not in ("preset", "project"):
            raise ApiError(400, "kind must be 'preset' or 'project'")
        with presets.fallback():
            try:
                if kind == "preset":
                    ident = self._preset_id(target)
                    ctx = self._context()
                    return {"kind": kind, "target": ident, "name": presets.label(ident, self.root), "comments": {}, "overrides": {},
                            "values": ctx.values(ctx.resolved("preset", ident), False)}
                other = self.sibling(target)
                ctx = other._context()
                notes = rownotes.load(other.base, other.key)
                return {"kind": kind, "target": other.key, "name": other.key,
                        "values": ctx.values(ctx.resolved("project", other._assigned()), True),
                        "comments": {k: v.get("text", "") for k, v in notes.items()},
                        "overrides": {t: {"mode": o.get("mode", ""), "text": o.get("text", "")} for t, o in other.overrides_state().items()}}
            except (compiler.CompileError, core.ConfigError, action_registry.ActionsError, flowcfg.FlowCfgError, ValueError) as exc:
                raise ApiError(500, f"cannot read what to compare with: {exc}") from exc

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

    def _read_payload(self, body: object, writing: bool = True) -> tuple[dict, list[str] | None, dict | None, dict | None]:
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
        if writing and not self.defaults:                    # costs half a preview, which writes nothing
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
