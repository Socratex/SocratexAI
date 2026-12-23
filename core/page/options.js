
// ---------- options: profiles, extensions, packs ----------
const O = { draft: null, error: null, result: null, packBusy: "", tools: {} };
function loadOptions() { loadOptionValues(); O.error = null; }
// an action and an extension of the same name are one thing to the person (`twin`): the action's row switches both
function switchTwin(id, on) {
  const list = id && O.draft.extensions;
  if (list) on ? list.enabled.add(id) : list.enabled.delete(id);
}
function loadOptionValues() {
  const o = S.data.options;
  o.rows = o.rows.filter(r => r.kind !== "hook" || r.wired);      // a hook nothing runs gets no switch
  o.rows = o.rows.filter(r => r.hidden !== "action");               // one switch: the action's
  O.draft = {};
  for (const key of ["extensions", "profiles"]) if (o.lists[key]) O.draft[key] = { mode: o.lists[key].mode, enabled: new Set(o.lists[key].enabled) };
  O.hooks = {}; O.variants = {};
  for (const r of o.rows) { if (r.kind === "hook" && r.control === "switch") O.hooks[r.id] = r.enabled; if (r.kind === "profile" && r.variants.length) O.variants[r.id] = r.variant; }
}
function optionsRequest() {
  const out = {};
  for (const [k, d] of Object.entries(O.draft)) out[k] = { mode: d.mode, enabled: [...d.enabled] };
  if (Object.keys(O.hooks).length) out.hooks = { ...O.hooks };
  if (Object.keys(O.variants).length) out.profile_variants = { ...O.variants };
  return out;
}
const rowKey = r => r.kind === "profile" ? "profiles" : "extensions";
const optionOn = r => r.control === "toggle" ? O.draft[rowKey(r)].enabled.has(r.id) : r.control === "switch" ? (O.hooks[r.id] ?? true) : r.control === "locked" ? true : r.enabled === true;
function setOption(r, on) {
  const put = (row, want) => {
    const key = rowKey(row), d = O.draft[key], saved = S.data.options.lists[key];
    want ? d.enabled.add(row.id) : d.enabled.delete(row.id);
    // back to the saved set: keep the saved shape. A change on top of the inherited list is an append.
    d.mode = [...d.enabled].sort().join() === [...saved.enabled].sort().join() ? saved.mode : d.mode === "default" ? "append" : d.mode;
  };
  put(r, on);
  if (on) rivals(r).filter(optionOn).forEach(x => put(x, false));
  O.result = null; renderOptions();
}
// the owner's verdict on a tool, as the tool index (docs/IMPROVEMENTS.json) records it
const VERDICTS = {
  adopted: ["tag ok", "approved", "✅ Approved."],
  considering: ["tag info", "considering", "🤔 Considering."],
  rejected: ["tag bad", "rejected", "✗ Rejected."],
};
// approved first, then considering, rejected, no verdict; by name inside each
const VERDICT_ORDER = Object.keys(VERDICTS);
const verdictRank = r => (VERDICT_ORDER.indexOf(r.verdict) + 1) || VERDICT_ORDER.length + 1;
const byVerdict = (a, b) => verdictRank(a) - verdictRank(b) || bare(a.title).localeCompare(bare(b.title), "en", { sensitivity: "base" });
function verdictTags(r) {
  const v = VERDICTS[r.verdict];
  return v ? [h("span", { class: v[0], title: [v[2], "", ...(r.reason || [])].join("\n") }, v[1])] : [];
}
function optionTags(r) {
  const tips = [];
  const out = [];
  out.push(...verdictTags(r));
  const other = rivals(r);
  if (other.length) out.push(h("span", { class: "tag", title: "🔀 Only one of these can be on.\n🚫 Turning this on turns off: " + other.map(x => `${x.title} (${x.kind})`).join(", ") }, "one of"));
  if (r.kind === "hook") {
    out.push(h("span", { class: "tag", title: "⚡ Claude Code event this hook reacts to." }, r.event));
  }
  return out.concat(tips);
}
function hookRow(r) {
  const locked = r.control === "locked", on = optionOn(r);
  const box = h("input", { type: "checkbox", checked: on, disabled: locked, "aria-label": `${on ? "On" : "Off"}: hook ${r.id}`,
    title: locked ? r.locked : "🪝 Hook reads this switch live.\n📄 No settings file changes.",
    onchange: e => { O.hooks[r.id] = e.target.checked; O.result = null; renderOptions(); } });
  return h("tr", { class: (locked ? "locked " : "") + (on ? "" : "off"), "data-key": "hook:" + r.id, "data-id": r.id, "data-changed": r.origin === "project" ? "1" : null },
    h("td", { class: "check" }, box),
    h("td", { class: "name" }, h("div", {}, h("span", { class: "id mono", title: tip("🪝 " + r.summary, r.covers) }, optionName(r))),
      r.owner_info && r.owner_info.length ? h("div", { class: "sub" }, h("b", {}, "owner info"), r.owner_info.map(l => h("div", {}, l))) : null),
    h("td", { class: "tok" }, locked ? "no switch" : on ? "on" : "off"),
    h("td", { class: "badges" }, optionTags(r), locked ? h("span", { class: "tag req", title: r.locked }, "owner only") : null));
}
function variantPicker(r) {
  const about = v => (r.variant_about || {})[v] || (v ? "No description." : "No variant: the tools use the folder they run in.");
  const pick = h("select", { "aria-label": `Variant of ${r.id}`, title: "🧩 " + about(O.variants[r.id]),
    onchange: e => { O.variants[r.id] = e.target.value; O.result = null; renderOptions(); } },
    ["", ...r.variants].map(v => h("option", { value: v, title: about(v), selected: v === O.variants[r.id] }, v || "(none)")));
  return h("div", { class: "sub" }, "Variant: ", pick);
}
// defaults mode: one row per extension, profile or hook with the default a project gets and the `editable` flag of its entry
// version of an outside tool and its update check; only for a tool that is switched on
const spinner = () => h("span", { class: "spin", "aria-hidden": "true" });
const busyLabel = text => h("span", { class: "busy", role: "status" }, spinner(), " " + text);
function toolLine(r, on) {
  const tool = r.tool;
  if (!on || !tool || !tool.sort) return null;
  const s = O.tools[r.id] || {};
  const missing = tool.version === "not downloaded" || tool.version === "not installed";
  const text = tool.version === "not downloaded" && !DEFAULTS() && !r.enabled ? "downloads on Apply" : tool.version;
  const tip = tool.sort === "ref" ? "📅 Date of the downloaded version." : tool.sort === "npm" ? "📌 Pinned version." : "🔌 Installed plugin version.";
  const icon = (glyph, kind, label, title, onclick) => h(onclick ? "button" : "span",
    { type: onclick ? "button" : null, class: "toolicon " + kind, title, "aria-label": label, role: onclick ? null : "img", onclick }, glyph);
  let action = null;
  if (s.busy) action = busyLabel(s.busy);
  else if (s.state === "current") action = icon("\u2713", "ok", "Up to date", "✅ Up to date.", null);
  else if (s.can_update && s.state === "missing") action = icon("\u2B07", "", "Download", "📦 Download.\n👀 Asks first.", () => toolUpdate(r));
  else if (s.can_update) action = icon("!", "warn", "Update available", "⚠️ Update available.\n👀 Shows the changes first.", () => toolUpdate(r));
  else if (s.state === "update") action = icon("!", "warn", "Update available", "⚠️ Newer: " + s.latest + ".\n" + s.lines.join("\n"), null);
  else if (!(missing && (tool.sort === "plugin" || text === "downloads on Apply")))
    action = icon("\u21BB", "", "Check for update", "🔎 Check for update.\n🔒 Changes nothing.", () => toolCheck(r));
  return h("div", { class: "toolline" }, h("span", { title: tip }, text), action, s.error ? h("span", { class: "toolerr" }, s.error) : null);
}
// switched-on tools an Apply is about to download: their rows show a loader meanwhile
function markDownloads(isOn) {
  const rows = (S.data.options?.rows || []).filter(r => r.tool?.version === "not downloaded" && isOn(r));
  for (const r of rows) O.tools[r.id] = { busy: "downloading\u2026" };
  return rows;
}
async function toolCheck(r) {
  O.tools[r.id] = { busy: "checking…" }; renderOptions();
  try { O.tools[r.id] = await api("/api/tool/check", { name: r.id }); } catch (e) { O.tools[r.id] = { error: e.message }; }
  renderOptions();
}
async function toolUpdate(r) {
  const plan = O.tools[r.id];
  const body = h("pre", { class: "mono", style: "white-space:pre-wrap" }, plan.lines.join("\n"));
  if (!await confirmDialog(`${plan.state === "missing" ? "Download" : "Update"} ${r.id}?`, h("div", {}, body), "Confirm")) return;
  const seq = S.seq;
  O.tools[r.id] = { busy: "updating…" }; renderOptions();
  try {
    const res = await api("/api/tool/update", { name: r.id, plan_id: plan.id });
    if (seq !== S.seq) return;
    // only the version changes: unsaved ticks on the page stay as they are
    const fresh = res.state.rows.find(x => x.id === r.id && x.kind === r.kind);
    if (fresh) r.tool = fresh.tool;
    delete O.tools[r.id];
    O.result = { message: `${r.id}: done.`, lines: res.lines };
  } catch (e) { O.tools[r.id] = { error: e.message }; }
  renderOptions();
}
function defaultOptionRow(r) {
  const on = r.entry in S.optDefault ? S.optDefault[r.entry] : r.enabled, hard = r.hard_locked;
  const box = h("input", { type: "checkbox", checked: on, disabled: hard, "aria-label": `Default for ${r.kind} ${r.id}`,
    title: hard ? r.locked : "📋 The value a project gets when it chose nothing.",
    onchange: e => { S.optDefault[r.entry] = e.target.checked; changed(); } });
  return h("tr", { class: (hard ? "locked " : "") + (on ? "" : "off"), "data-key": r.kind + ":" + r.id, "data-id": r.entry },
    h("td", { class: "check" }, box),
    h("td", { class: "name" }, h("div", {}, h("span", { class: "id" + (r.kind === "hook" ? " mono" : ""), title: tip("🧩 " + r.summary, r.covers, r.source ? "📍 " + r.source : "") }, optionName(r))), toolLine(r, on)),
    h("td", { class: "badges" }, verdictTags(r), hard ? h("span", { class: "tag req", title: r.locked }, "owner only") : null));
}
function optionRow(r) {
  if (DEFAULTS()) return defaultOptionRow(r);
  if (r.control === "install") return packRow(r);
  if (r.kind === "hook") return hookRow(r);
  const d = O.draft[rowKey(r)], on = d.enabled.has(r.id);
  const box = h("input", { type: "checkbox", checked: on, "aria-label": `${on ? "Enabled" : "Disabled"}: ${r.id}`,
    title: r.ext_kind === "note" ? "📝 Note only.\n✅ Records your choice.\n📦 Nothing to install." : "",
    onchange: e => setOption(r, e.target.checked) });
  return h("tr", { class: on ? "" : "off", "data-key": r.kind + ":" + r.id, "data-id": r.id, "data-changed": differsFromDefault(r, on) },
    h("td", { class: "check" }, box),
    h("td", { class: "name" }, h("div", {}, h("span", { class: "id", title: tip("🧩 " + r.summary, r.covers, r.source ? "📍 " + r.source : "") }, optionName(r))), r.variants && r.variants.length ? variantPicker(r) : null, toolLine(r, on)),
    h("td", { class: "tok", title: r.context && r.context !== "unknown" ? `💰 Cost: ${r.context}.\n📋 ${r.context_note || "No note."}\n📏 Estimate, not a measurement.` : "" },
      r.context && r.context !== "unknown" ? `cost: ${r.context}` : ""),
    h("td", { class: "badges" }, optionTags(r)));
}
const PACK_STATES = { ready: "ready, nothing to install", installed: "installed", "not-installed": "not installed", unsupported: "not for this system" };
function packRow(r) {
  const state = (PACK_STATES[r.state] || "") + (r.old_links ? ", old links present" : "");
  const btn = (action, label, ok, why) => h("button", { type: "button", disabled: !ok || !!O.packBusy, title: ok ? "" : why,
    onclick: () => packAction(r, action) }, label);
  const install = () => btn("install", "Install…", r.can_install && r.state === "not-installed",
    r.can_install ? `Nothing to install: ${state}.` : "This pack has no install script.");
  const remove = () => btn("remove", "Remove…", r.can_remove && (r.state === "installed" || r.old_links),
    r.can_remove ? `Nothing to remove: ${state}.` : "This pack has no remove script.");
  const buttons = r.state === "ready" ? (r.old_links ? [remove()] : []) : [install(), remove()];
  const installs = r.state !== "ready" && r.installs.length ? "Installs: " + r.installs.join("; ") : "";
  return h("tr", { "data-key": "pack:" + r.id, "data-id": r.id, "data-on": r.enabled ? "1" : null, "data-changed": differsFromDefault(r, r.enabled) },
    h("td", { class: "check" }),
    h("td", { class: "name" }, h("div", {}, h("span", { class: "id", title: tip("📦 " + r.summary, r.covers, [r.source ? "📍 " + r.source : "", installs].filter(Boolean).join("\n")) }, optionName(r)))),
    h("td", { class: "tok" }, buttons),
    h("td", { class: "badges" }, optionTags(r), h("span", { class: "tag" }, state)));
}
async function packAction(r, action) {
  const seq = S.seq;
  O.packBusy = r.id; O.error = null; renderOptions();
  try {
    const plan = await api("/api/pack/plan", { name: r.id, action });
    const body = h("div", {}, h("pre", { class: "mono", style: "white-space:pre-wrap;max-height:50vh;overflow:auto" }, plan.lines.join("\n") || "(no output)"),
      r.changes_config ? h("div", { class: "sub" }, "A backup of the agent config is made first.") : null);
    O.packBusy = "";
    if (plan.ok && await confirmDialog(`${action} ${r.id}?`, body, `Confirm ${action}`)) {
      O.packBusy = r.id; renderOptions();
      const res = await api("/api/pack/apply", { name: r.id, action, plan_id: plan.id });
      if (seq !== S.seq) { O.packBusy = ""; return; }
      S.data.options = res.state; loadOptions(); sync(); O.result = { message: res.message, lines: res.lines };
    } else if (!plan.ok) O.error = `The plan for ${action} ${r.id} failed:\n` + plan.lines.join("\n");
  } catch (e) { O.error = [e.message, ...(e.details || [])].join(" "); }
  O.packBusy = ""; renderOptions();
}
// rows that provide one and the same function (same name stem): only one of them can be on
const rivals = r => r.control === "toggle" && r.group ? S.data.options.rows.filter(x => x !== r && x.control === "toggle" && x.group === r.group) : [];
// an option tick is an edit of the layer on screen; other redraws (tool checks, packs) change no value
function renderOptions() {
  if (layerTab() && collect()) changed(); else render();
}

const differsFromDefault = (r, on) => typeof r.default === "boolean" && !!on !== r.default ? "1" : null;
