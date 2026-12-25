"""The catalog of the configurator: one row per thing the page draws. Standard library only."""

from __future__ import annotations

import re

import actions as action_registry
import compiler
import core
import features
import flowcfg
import manifest
import extensions
import toolver
import options
import overridefile
import rownotes
import visual
from config_base import ext_default_enabled, ext_errors, _custom, _short, _label


class Catalog:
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
                                "loads": compiler.level_of(item),             # what "on" means for this rule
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

    def visual_state(self) -> dict:
        try:
            return {"rows": visual.listing(self.visual_paths), "restart": "Restart the app to apply.", "error": None}
        except (visual.VisualError, core.ConfigError) as exc:
            return {"rows": [], "restart": "Restart the app to apply.", "error": str(exc)}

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
