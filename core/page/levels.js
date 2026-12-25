
// ---------- load levels ----------
// Same precedence as the compiler: ids, groups, layers, then the built-in default. Required and machine-wide rules are fixed.
const levelOf = r => levelWith(r, new Set());          // one argument: it is also used as an array callback
function levelWith(r, seen) {
  if (r.required) return (r.scope === "global" ? S.gload : S.load).ids[r.id] ?? "always";   // only its own id moves a core rule
  const L = r.scope === "global" ? S.gload : S.load;
  // the master, and a machine-wide rule's project switch, are moved by their own id only
  const own = r.master || r.per_project ? (L.ids[r.id] ?? r.default_level)
    : L.ids[r.id] ?? (r.kind === "rule" ? L.groups[r.group] : undefined) ?? L.layers[r.layer] ?? r.default_level;
  // like the compiler: a rule whose required rule is off is off too. The Flow master is the exception here: the page keeps
  // showing each step's own configured level (Flow off only switches the pipeline off; the compiler already skips the steps).
  if (own !== "off" && r.requires?.length && !seen.has(r)) {
    seen.add(r);
    const off = r.requires.some(d => { const m = S.data.items.find(i => i.kind === "rule" && i.id === d); return m && !m.master && m !== r && levelWith(m, seen) === "off"; });
    seen.delete(r);
    if (off) return "off";
  }
  return own;
}
const DEFAULTS = () => !!S.data && S.data.mode === "defaults";       // `sox configure --defaults`: edits the SocratexAI defaults, not a project
const levelLocked = r => !r.inline || (r.editable === false && !DEFAULTS());   // a row that is not editable has no control
// core rules may be switched off, with a warning that says what is lost (the rule's record: `why_on`)
const why = r => r.why_on || "Core rule. Meant to stay on.";
const isWeakened = r => r.required && r.inline && levelOf(r) !== "always";
const warnMark = rows => {
  const bad = rows.filter(isWeakened);
  return bad.length ? h("span", { class: "warnmark", role: "img", "aria-label": "A core rule is switched off",
    title: bad.map(r => "⚠️ " + why(r)).join("\n") + "\n💡 Turn it back on." }, "⚠️") : null;
};
// the red box: what is off, why it matters, one button that turns it back on
// only rules the open tab can write: an edit of another layer would be lost without a word
const writable = r => !CHAIN() || (!readOnly() && (S.tab === "global" ? r.scope === "global" : r.scope !== "global" && (S.tab === "project" || !!S.chain.get("rule:" + r.id)?.presettable)));
function coreBox(done) {
  const bad = S.data.items.filter(r => isWeakened(r) && writable(r));
  if (!bad.length) return null;
  const box = h("div", { class: "banner bad corewarn", role: "alert" }, h("b", {}, "⚠️ Recommended: turn these back on"),
    h("ul", {}, bad.map(r => h("li", {}, `${ruleName(r)} - ${why(r)}`))),
    h("button", { type: "button", onclick: () => { setLevelIds(bad, "always"); render(); done && done(box); } }, "Turn back on"));
  return box;
}
function defaultsEntries() {
  const out = {};
  const ent = id => (out[id] ??= {});
  for (const r of S.data.items) {
    if (r.required || !r.inline) continue;
    const L = r.scope === "global" ? S.gload : S.load;
    if (L.ids[r.id] !== undefined && L.ids[r.id] !== r.default_level) ent(r.id).default = L.ids[r.id];
  }
  for (const x of S.data.actions.all) if (S.actions.has(x.id) !== x.default) ent(x.id).default = S.actions.has(x.id);
  for (const r of S.data.options.rows) if (r.entry && r.entry in S.optDefault && S.optDefault[r.entry] !== r.enabled) ent(r.entry).default = S.optDefault[r.entry];
  for (const e of Object.values(S.data.flow.entries || {})) if (e.id in S.flowDefault && JSON.stringify(S.flowDefault[e.id]) !== JSON.stringify(e.default)) ent(e.id).default = S.flowDefault[e.id];
  return out;
}
function setLevel(rows, scopeKey, name, level) {
  const members = rows.filter(r => !levelLocked(r));
  const wide = rows[0] && rows[0].scope === "global", L = wide ? S.gload : S.load;
  if (scopeKey === "ids") members.forEach(r => { L.ids[r.id] = level; });
  else {
    L[scopeKey][name] = level;
    for (const r of members) delete L.ids[r.id];                       // a broader choice replaces the single ones under it
    if (scopeKey === "layers") for (const r of members) if (r.group) delete L.groups[r.group];
  }
  for (const k of ["layers", "groups", "ids"]) for (const [key, v] of Object.entries(L[k])) if (v === undefined) delete L[k][key];
  if (wide) S.gloadDirty = true; else S.loadDirty = true;
  changed();
}
// the clicked button lights up at once; the page is redrawn after the browser has painted it
function press(button, pick) {
  for (const b of button.parentElement.children) b.classList.remove("on", "some");
  button.classList.add("on");
  requestAnimationFrame(() => setTimeout(pick));
}
function levelSelect(current, label, disabled, onPick, mixed, isSwitch, counts) {
  if (isSwitch && current !== "off") current = "always";           // a switch is on at any non-off level (its default may be on demand)
  const shown = isSwitch ? ["always", "off"] : ["always", "on-demand", "off"], name = v => v === "always" ? tick() : v === "off" ? cross() : h("span", { class: "zap" }, LEVEL_ICON[v]);
  const tip = v => isSwitch ? SWITCH_TIP[v] : `${LEVEL_ICON[v]} ${LEVEL_LABEL[v]}\n${LEVEL_TIP[v].replace(/^\S+ /, "")}`;
  const total = counts ? Object.values(counts).reduce((a, b) => a + b, 0) : 0;
  // with counters: strong colour only when ALL members are at that level, light colour when some are
  const state = v => counts ? (total && counts[v] === total ? " on" : counts[v] > 0 ? " some" : "") : (v === current && !mixed ? " on" : "");
  const buttons = shown.map(v => h("button", {
    type: "button", class: "seg " + v + state(v), disabled: !!disabled,
    "aria-pressed": String(state(v) === " on"), "aria-label": isSwitch ? (v === "always" ? "on" : "off") : LEVEL_LABEL[v], title: typeof disabled === "string" ? disabled : tip(v) + (counts ? `\n🔢 ${counts[v] || 0} of ${total} here` : ""),
    onclick: e => { e.stopPropagation(); if (v !== current || mixed) press(e.currentTarget, () => onPick(v)); } }, name(v), counts ? String(counts[v] || 0) : null));
  return h("span", { class: "level-toggle" + (mixed ? " mixed" : "") + (counts ? " counts" : ""), role: "group", "aria-label": label,
    title: mixed ? "🔀 Members have different levels." : "", onclick: e => e.stopPropagation() }, buttons);
}
function problems() {
  const out = [];
  const active = S.data.items.filter(i => i.kind === "rule" && isIn(i));
  const ids = new Set(active.map(r => r.id));
  for (const r of active) {
    for (const c of r.conflicts) if (ids.has(c)) out.push({ id: r.id, text: `${r.id} conflicts with ${c}, and both are included.` });
    for (const d of r.requires) if (d !== masterRule()?.id && !ids.has(d)) out.push({ id: r.id, text: `${r.id} requires ${d}, which is not included.` });
  }
  for (const r of mine()) if (r.required && !isIn(r)) out.push({ id: r.id, text: `Required rule ${r.id} cannot be left out.` });
  return out;
}

const payload = () => ({ mode: "all", groups: [], ids: [] });   // what is in is decided by load levels only
// only the parts the user touched are sent, so an untouched file is never created or rewritten
const flowBody = () => {
  const d = S.flowDraft;
  if (CHAIN()) return d && !d.error ? { small_tasks: d.settings.small_tasks, doc_channels: d.settings.doc_channels, files: d.files } : null;
  if (!S.flowDirty) return null;
  const out = {};
  if (S.flowParts.has("settings")) { out.small_tasks = d.settings.small_tasks; out.doc_channels = d.settings.doc_channels; }
  if (S.flowParts.has("files")) out.files = d.files;
  if (S.flowParts.has("channels")) out.channels = d.channels;
  return out;
};
// the choice on screen, for the preview and "Set default"
const body = () => CHAIN() ? { flow: flowBody(), rules: payload(), load: S.load, global_load: S.gload, actions: [...S.actions].sort() }
  : { flow: flowBody(), rules: payload(), load: S.loadDirty ? S.load : null, global_load: S.gloadDirty ? S.gload : null, actions: S.actionsDirty ? [...S.actions].sort() : null };

function changed() {
  if (layerTab()) { collect(); sync(); S.dirty = draftSize() > 0; }
  else S.dirty = true;
  S.serverErrors = []; S.notice = null;
  queuePreview();
  render();
}
// the draft as last accepted by the compiler: where a refused click goes back to
const DRAFT_KEYS = ["load", "gload", "actions", "draft", "flowDraft", "flowParts", "optDefault", "flowDefault",
                    "loadDirty", "gloadDirty", "actionsDirty", "flowDirty", "dirty"];
const keepDraft = () => structuredClone(Object.fromEntries([...DRAFT_KEYS, "preview"].map(k => [k, S[k]])));
function queuePreview() {
  if (S.stale) return;
  previewSeq++;                                              // an answer on its way is about an older draft
  clearTimeout(previewTimer);
  S.previewing = true;
  previewTimer = setTimeout(refreshPreview, 60);
}
let previewSeq = 0;                  // an answer for a draft that was changed or cancelled since is dropped
async function refreshPreview() {
  const seq = previewSeq;
  let preview;
  try { preview = await api("/api/preview", body()); }
  catch (e) { preview = { ok: false, errors: [e.message, ...(e.details || [])] }; }
  if (seq !== previewSeq) return;
  S.previewing = false;
  if (!preview.ok && S.good?.preview?.ok) {
    Object.assign(S, structuredClone(S.good));
    S.notice = { kind: "bad", text: "Change undone: the compiler rejects it.", lines: preview.errors };
    return render();
  }
  S.preview = preview;
  if (preview.ok) S.good = keepDraft();
  renderHeader(); renderBanners();
  updateSave();
}
