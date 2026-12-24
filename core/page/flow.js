
// ---------- Flow settings panel (small tasks, where the files go, documentation channels) ----------
function flowSelect(values, current, label, onpick) {
  const el = h("select", { class: "level", "aria-label": label, onchange: e => onpick(e.target.value) }, values.map(v => h("option", { value: v }, v)));
  el.value = current; return el;
}
function flowEdit(part, fn) { fn(); S.flowDirty = true; S.flowParts.add(part); changed(); }
// the project's local folder: the config file sits in it when the storage is local; else only the name is known
const localDir = () => { const p = S.data.project; return p.storage === "local" ? p.config_path.replace(/\/[^/]*$/, "") : `(${p.key} local folder)`; };
// header control of a column: set that value for every file at once
function setAll(X, label, values, apply) {
  return h("select", { class: "level", "aria-label": label, title: "✓ Set all files at once.\n(Each file can still differ.)",
    onchange: e => { const v = e.target.value; if (v) flowEdit("files", () => { for (const k of X.kinds) apply(k, v); }); } },
    h("option", { value: "" }, "all\u2026"), values.map(v => h("option", { value: v }, v)));
}
function flowPanel() {
  const F = S.flowDraft, X = S.data.flow;
  if (!F) return null;
  if (X.error) return h("div", { class: "banner bad" }, "Flow settings cannot be read: " + X.error);
  const settings = h("table", {}, h("tbody", {},
    h("tr", { "data-key": "flow:small-tasks" }, h("td", {}, h("div", {}, h("span", { class: "id", title: tip("⏭️ What to do with a small task.", ["skip: just do it", "ask: ask once", "run: full pipeline", "lite: plan, build and automated tests"]) }, "⏭️ Small tasks"))),
      h("td", {}, flowSelect(X.small_tasks, F.settings.small_tasks, "Small tasks", v => flowEdit("settings", () => { F.settings.small_tasks = v; }))))));
  const channelsMode = h("table", {}, h("tbody", {}, h("tr", { "data-key": "flow:doc-channels" }, h("td", {}, h("span", { class: "id", title: tip("🔎 Where docs are read and written.", ["configured: the list below (file " + X.channels_name + ")", "auto: the agent finds them itself"]) }, "🔎 Source")),
    h("td", {}, flowSelect(X.doc_channels, F.settings.doc_channels, "Documentation channels", v => flowEdit("settings", () => { F.settings.doc_channels = v; }))))));
  const setWhere = (kind, v) => { const e = F.files[kind]; e.where = v; if (v === "local") e.path = X.defaults[kind]; };
  const fileRows = X.kinds.map(kind => {
    const e = F.files[kind];
    return h("tr", { "data-key": "flow:file/" + kind }, h("td", {}, h("span", { class: "id", title: flowTip("files." + kind) }, iconed(kind, FLOW_KIND_ICONS[kind] || "📄"))),
      h("td", {}, flowSelect(X.where, e.where, `Where ${kind} is written`, v => flowEdit("files", () => setWhere(kind, v))),
        e.where === "none" ? h("span", { class: "tag warn", title: "📄 File not written.\n🧠 Next step reads the chat." }, "in session only") : null),
      e.where === "local" ? h("td", { class: "autopath mono", title: `📁 Automatic path, not editable.\n📍 ${localDir()}/${e.path}` }, `(${S.data.project.key} local folder)`)
      : e.where === "none" ? h("td", { class: "autopath", title: "📄 File not written." }, "not written")
      : h("td", {}, h("input", { type: "text", value: e.path, size: 34, "aria-label": `Path of ${kind}`,
        title: "📁 Relative path.\n🔤 {date} {name} {kind} get filled in.\n↩️ Default: " + X.defaults[kind], onchange: ev => flowEdit("files", () => { e.path = ev.target.value.trim() || X.defaults[kind]; }) })),
      h("td", {}, flowSelect(X.commit, e.commit, `Commit policy of ${kind}`, v => flowEdit("files", () => { e.commit = v; }))));
  });
  const files = h("div", {}, h("div", { class: "kind-title" }, `🗂️ Pipeline files (${X.files_name} in the project data folder)`),
    h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "kind"), h("th", {}, "where ", setAll(X, "Set where all files are written", X.where, setWhere)), h("th", {}, "path"),
      h("th", {}, "commit ", setAll(X, "Set commit policy of all files", X.commit, (k, v) => { F.files[k].commit = v; })))), h("tbody", {}, fileRows)));
  const chRows = F.channels.map((c, i) => h("tr", {},
    h("td", {}, h("input", { type: "text", value: c.name, size: 14, "aria-label": "Channel name", onchange: ev => flowEdit("channels", () => { c.name = ev.target.value.trim(); }) })),
    h("td", {}, flowSelect(X.channel_kinds, c.kind, "Channel kind", v => flowEdit("channels", () => { c.kind = v; }))),
    h("td", {}, h("input", { type: "text", value: c.ref, size: 36, "aria-label": "Channel reference (skill name, folder or command)", onchange: ev => flowEdit("channels", () => { c.ref = ev.target.value.trim(); }) })),
    h("td", {}, flowSelect(X.channel_modes, c.mode, "Channel mode", v => flowEdit("channels", () => { c.mode = v; }))),
    h("td", {}, h("button", { type: "button", onclick: () => flowEdit("channels", () => { F.channels.splice(i, 1); }) }, "Remove"))));
  const channelsTitle = h("div", { class: "kind-title" }, `📚 Documentation channels (${X.channels_name})`,
    CHAIN() && S.tab === "project" && isOwn("flow:channels") ? h("button", { type: "button", class: "rowbtn reset", "aria-label": "Reset documentation channels",
      title: "↺ Drop this project's list.", onclick: () => resetKeys(["flow:channels"]) }, "↺") : null);
  const channels = CHAIN() && S.tab === "preset" ? h("div", {}, h("div", { class: "kind-title" }, "📚 Documentation channels"), channelsMode) : h("div", {}, channelsTitle, channelsMode,
    F.settings.doc_channels === "auto" ? h("div", { class: "note" }, "auto: the agent looks for them itself.") : h("div", {},
      h("table", {}, h("thead", {}, h("tr", {}, ["name", "kind", "reference", "mode", ""].map(t => h("th", {}, t)))), h("tbody", {}, chRows)),
      h("button", { type: "button", onclick: () => flowEdit("channels", () => { F.channels.push({ name: "", kind: "folder", ref: "", mode: "read" }); }) }, "Add channel")));
  return h("div", { class: "flow-panel" }, h("div", { class: "kind-title" }, "⚙️ Flow settings"), settings, files, channels);
}
const flowTip = name => tip("📋 " + (S.data.flow.about?.[name]?.description || ""), S.data.flow.about?.[name]?.covers);
// defaults mode: the flow-setting entries (small tasks, documentation channels, where each pipeline file goes)
function flowDefaultsPanel() {
  const X = S.data.flow, E = X.entries || {};
  if (X.error) return h("div", { class: "banner bad" }, "Flow settings cannot be read: " + X.error);
  const cur = name => E[name].id in S.flowDefault ? S.flowDefault[E[name].id] : E[name].default;
  const put = (name, v) => { S.flowDefault[E[name].id] = v; changed(); };
  const sel = (values, current, label, pick) => { const el = h("select", { class: "level", "aria-label": label, onchange: e => pick(e.target.value) }, values.map(v => h("option", { value: v }, v))); el.value = current; return el; };
  const simple = (name, values) => h("tr", {}, h("td", {}, h("span", { class: "id", title: flowTip(name) }, E[name].title)),
    h("td", {}, sel(values, cur(name), E[name].title, v => put(name, v))));
  const fileRows = X.kinds.map(kind => {
    const name = "files." + kind, e = cur(name), part = (key, v) => put(name, { ...cur(name), [key]: v });
    return h("tr", {}, h("td", {}, h("span", { class: "id", title: flowTip(name) }, iconed(kind, FLOW_KIND_ICONS[kind] || "📄"))),
      h("td", {}, sel(X.where, e.where, `Where ${kind} is written`, v => part("where", v))),
      h("td", {}, h("input", { type: "text", value: e.path, size: 34, "aria-label": `Default path of ${kind}`, onchange: ev => part("path", ev.target.value.trim() || e.path) })),
      h("td", {}, sel(X.commit, e.commit, `Commit policy of ${kind}`, v => part("commit", v))));
  });
  return h("div", { class: "flow-panel" }, h("div", { class: "kind-title" }, "⚙️ Flow settings (defaults)"),
    h("table", {}, h("tbody", {}, simple("small_tasks", X.small_tasks), simple("doc_channels", X.doc_channels))),
    h("div", { class: "kind-title" }, "🗂️ Pipeline files"),
    h("table", {}, h("thead", {}, h("tr", {}, ["kind", "where", "path", "commit", ""].map(t => h("th", {}, t)))), h("tbody", {}, fileRows)));
}
function ruleRow(r) {
  const locked = levelLocked(r), on = isIn(r);
  const dormant = isDormant(r);
  const changedRow = !!r.custom || (r.switch ? on !== (r.default_level !== "off") : levelOf(r) !== r.default_level);
  return h("tr", { class: (locked ? "locked " : "") + (on ? "" : "off") + (dormant ? " dormant" : ""), "data-key": r.kind + ":" + r.scope + "/" + r.id, "data-id": r.id, "data-changed": changedRow ? "1" : null },
    h("td", { class: "name" }, h("div", {}, h("span", { class: "id", title: tip(r.inline ? r.tooltip : "📎 A project file. Not loaded at start. The AI opens it when needed.", r.covers, r.kind === "rule" ? "" : "📍 " + fileName(r)) }, r.kind === "rule" ? ruleName(r) : fileTitle(r)), warnMark([r])),
      h("div", { class: "errmsg" })),
    h("td", { class: "lvl" }, r.inline && !locked ? levelSelect(levelOf(r), `Load level of ${r.id}`, false,
      v => setLevel([r], "ids", r.id, r.switch && v === "always" && r.default_level !== "off" ? r.default_level : v), false, r.switch) : null),
    r.inline ? h("td", { class: "tok cost" }, `~${fmt(r.tokens)} tok`)
      : h("td", { class: "tok", title: "📎 Only listed for the AI.\nNothing to switch." }, "📎 on request"),
    h("td", { class: "badges" }, tags(r)));
}

// A feature node mixes machine-wide and project rows, so its level is written per rule id (each scope in its own layer).
function setLevelIds(rows, level) {
  for (const wide of [true, false]) {
    const part = rows.filter(r => (r.scope === "global") === wide && !r.switch);   // a switch is never moved by its branch
    if (part.length) setLevel(part, "ids", "", level);
  }
}
function featureLevel(rows, label, withCounts) {
  const free = rows.filter(r => !levelLocked(r) && r.inline && !r.switch);
  const levels = [...new Set(free.map(levelOf))];
  if (!free.length) return null;                     // nothing here can change: no control
  const counts = withCounts ? rows.reduce((c, r) => { const l = r.switch && levelOf(r) !== "off" ? "always" : levelOf(r); c[l] = (c[l] || 0) + 1; return c; }, {}) : null;
  return levelSelect(levels[0] || "always", label, false, v => setLevelIds(rows, v), levels.length > 1, false, counts);
}

// A main section lists its sub-features (rules), then one separate sub-section per other kind: skill actions, hooks, options.
function subBlock(key, icon, title, summary, head, ...body) {
  return det(key, false, h("summary", { title: summary || "" },
    h("span", { class: "title" }, `${icon} ${title}`.trim()), h("span", { class: "grow" }), head), ...body);
}
function masterSwitch(r) {
  const tips = { "always": "✓ Always on.\n🚀 Every non-trivial task runs the pipeline.",
                 "on-demand": "↯ On demand.\n❓ A big task: the agent asks first.\n📉 One short note in context.",
                 "off": "🚫 Turned off.\n▶️ Only /sox flow starts it." };
  const box = levelSelect(levelOf(r), "Flow mode", false, v => setLevel([r], "ids", r.id, v));
  ["always", "on-demand", "off"].forEach(v => { const b = box.querySelector("button.seg." + v); if (b) b.title = tips[v]; });
  return box;
}
function ruleSub(child, part, parent) {
  const rules = part.rules.filter(r => !r.master);                  // the master lives in the section header
  const group = child.id === "project.group" && S.data.info?.group;           // the shared rules say whose they are
  const tipText = [child.summary, child.source && "📍 " + child.source].filter(Boolean).join("\n");
  return subBlock(parent + "/" + child.title, child.icon || "", group ? `${child.title}: ${group}` : child.title, tipText,
    rules.length ? h("span", { class: "pair" }, warnMark(rules), pipelineOf(child.id) ? flowCount(rules) : null,
      ruleControl(rules, `Load level of everything in ${child.title}`)) : null,
    rules.length ? h("table", { class: "rows" }, h("tbody", {}, rules.map(ruleRow))) : child.empty ? h("div", { class: "note" }, child.empty) : null,
    child.panel === "flow" && SCOPE !== "global:" ? (DEFAULTS() ? flowDefaultsPanel() : flowPanel()) : null,
    child.panel === "docs" && SCOPE !== "global:" && !DEFAULTS() ? docsPanel() : null);
}
function kindSub(parent, icon, title, summary, rows, rowFn) {
  if (!rows.length) return null;
  const drawn = rows.map(rowFn);
  return subBlock(parent + "/" + title, icon, title, summary, onOffCount(drawn), h("table", { class: "rows" }, h("tbody", {}, drawn)));
}
const onOffChip = (on, all) => h("span", { class: "chip onoff", title: "🔢 Switched on and off here." }, tick(), ` ${on}  `, cross(), ` ${all - on}`);
const onCount = drawn => drawn.filter(tr => tr.dataset.on === "1" || tr.querySelector("td.check input")?.checked).length;
// how many drawn rows are switched on and off (a pack has no checkbox: installed or ready counts as on)
function onOffCount(drawn) {
  return onOffChip(onCount(drawn), drawn.length);
}

// A sub-section smaller than this, or the only one of its section, is not worth a fold: its rows show directly in the section.
const FOLD_FROM = 2;
function sectionBody(parent, ruleChildren, actions, hooks, options, keepFolds, alwaysFold) {
  const folds = [], plain = { rule: [], check: [] };      // plain rows go first; one table per column shape, so they line up
  const loose = (shape, rows) => plain[shape].push(...rows);
  const lone = !keepFolds && ruleChildren.length + [actions, hooks, options].filter(x => x.length).length === 1;
  const flat = size => !alwaysFold && (lone || size < FOLD_FROM);       // `folds` in sections.json: every sub-section keeps its fold
  for (const [child, part] of ruleChildren) {
    if (!child.panel && flat(part.rules.length)) loose("rule", part.rules.map(ruleRow));
    else folds.push(ruleSub(child, part, parent));
  }
  for (const [icon, title, summary, rows, rowFn] of [
    ["\u26A1", "Skill actions", "⚡ Slash actions of the sox skill.\n💰 Enabled ones with a trigger cost tokens.", actions, actionRow],
    ["\u{1FA9D}", "Hooks", "🪝 Switches hooks read live.", hooks, optionRow],
    ["\u{1F9E9}", "Options", "🧩 Profiles. Extensions. Packs.", options, optionRow]]) {
    if (!rows.length) continue;
    if (flat(rows.length)) loose("check", rows.map(rowFn)); else folds.push(kindSub(parent, icon, title, summary, rows, rowFn));
  }
  const tables = Object.values(plain).filter(rows => rows.length).map(rows => h("table", { class: "rows loose" }, h("tbody", {}, rows)));
  return [...tables, ...folds];
}

// A split section keeps one sub-section per child; a child with a single row shows it directly, on top.
function splitBody(parent, parts) {
  const loose = parts.filter(([, p]) => p.opts.length < FOLD_FROM).flatMap(([, p]) => p.opts.map(optionRow));
  const folds = parts.filter(([, p]) => p.opts.length >= FOLD_FROM).map(([c, p]) => kindSub(parent, c.icon || "", c.title, c.summary, p.opts, optionRow));
  return [loose.length ? h("table", { class: "rows loose" }, h("tbody", {}, loose)) : null, ...folds];
}

// every header over rules counts them: with a level control when something can change, else on and off only
function ruleControl(rules, label) {
  if (!rules.length) return null;
  const level = featureLevel(rules, label, true);
  if (level) return level;
  const on = rules.filter(r => levelOf(r) !== "off").length;
  return onOffChip(on, rules.length);
}
// how many Flow steps are on; with Flow off, how many would run
function flowCount(steps) {
  const on = steps.filter(r => levelOf(r) !== "off").length, off = flowIsOff();
  return h("span", { class: "chip", title: off ? "⏸️ Flow is off.\n🔢 Steps that would run when switched on." : "✓ Steps switched on out of all." }, off ? "⏸️" : tick(), ` ${on}/${steps.length}`);
}

// what you use instead of set: skill commands and packs, one plain table right under Tools
function toolRows(parts) {
  const rows = parts.flatMap(([, p]) => [...p.actions.map(actionRow), ...p.opts.map(optionRow)]);
  return rows.length ? [h("table", { class: "rows loose" }, h("tbody", {}, rows))] : [];
}
// a level control when a rule level can change, else on and off over every row of the section
function sectionControl(top, rules, actions, opts) {
  const level = featureLevel(rules, `Load level of everything in ${top.title}`, true);
  if (level) return level;
  const drawn = [...actions.map(actionRow), ...opts.map(optionRow)];
  const on = rules.filter(r => levelOf(r) !== "off").length + onCount(drawn), all = rules.length + drawn.length;
  return all ? onOffChip(on, all) : null;
}
function featureSection(top, partOf) {
  const parts = top.children.map(c => [c, partOf(c.id)]);
  const rules = parts.flatMap(([, p]) => p.rules), actions = parts.flatMap(([, p]) => p.actions), opts = parts.flatMap(([, p]) => p.opts);
  const flowSettings = top.pipeline && SCOPE !== "global:";   // Flow settings belong to the preset and the project
  const forced = top.always && SCOPE !== "global:" && (!CHAIN() || S.tab === "project");   // `always` in sections.json: the section is drawn even when empty
  const ruleChildren = parts.filter(([c, p]) => forced || p.rules.length || (c.panel === "flow" && flowSettings));
  if (!rules.length && !actions.length && !opts.length && !flowSettings && !forced) return null;
  const hooks = opts.filter(r => r.kind === "hook");
  const master = rules.find(r => r.master);
  const used = parts.filter(([c, p]) => c.tools && (p.actions.length || p.opts.length));
  const set = parts.filter(([c]) => !c.tools);
  return det(top.title, false,
    h("summary", { title: (top.summary || "") + (top.hint ? "\n" + top.hint : "") }, h("span", { class: "title" }, `${top.icon} ${top.title}`.trim()), warnMark(rules), h("span", { class: "grow" }),
      master ? flowCount(rules.filter(r => r !== master)) : null,
      top.split ? onOffCount(parts.flatMap(([, p]) => p.opts.map(optionRow))) : null,
      master ? masterSwitch(master) : used.length && actions.length ? onOffCount([...actions.map(actionRow)]) : top.split ? null : sectionControl(top, rules, actions, opts)),
    top.split ? splitBody(top.title, parts)
      : [...sectionBody(top.title, ruleChildren, set.flatMap(([, x]) => x.actions), hooks, set.flatMap(([, x]) => x.opts).filter(r => r.kind !== "hook"), used.length > 0, !!top.folds),
      ...toolRows(used)]);
}

function actionRow(x) {
  return h("tr", { class: S.actions.has(x.id) ? "" : "off", "data-key": "action:" + x.id, "data-id": x.id, "data-changed": S.actions.has(x.id) !== !!x.default ? "1" : null },
    h("td", { class: "check" }, h("input", { type: "checkbox", checked: S.actions.has(x.id), "aria-label": `Enable action ${x.id}`,
      title: x.trigger ? "" : "⚡ No trigger line.\n💰 Costs no tokens.\n▶️ Still runs with /sox.",
      disabled: x.editable === false && !DEFAULTS(), onchange: e => { e.target.checked ? S.actions.add(x.id) : S.actions.delete(x.id); switchTwin(x.twin, e.target.checked); S.actionsDirty = true; changed(); render(); } })),
    h("td", { class: "name" }, h("div", {}, h("span", { class: "id mono", title: tip("⚡ " + x.summary, x.covers, x.source ? "📍 " + x.source : "") }, x.title || "⚡ /sox " + x.id)), h("div", { class: "errmsg" })),
    h("td", { class: DEFAULTS() ? "tok" : "tok cost" }, x.trigger ? `~${fmt(x.tokens)} tok` : "no trigger"));
}
