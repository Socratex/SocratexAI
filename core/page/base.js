"use strict";

const S = { data: null, actions: new Set(), actionsDirty: false, preview: null, previewing: false,
            notice: null, serverErrors: [], dirty: false, load: { layers: {}, groups: {}, ids: {} }, loadDirty: false,
            gload: { layers: {}, groups: {}, ids: {} }, gloadDirty: false,
            tab: "project", project: "", view: "socratex", block: null, chain: new Map(), draft: { set: {}, reset: new Set() }, saving: false,
            cmp: null, stale: false, busy: 0, writing: 0, seq: 0, cache: new Map(), details: new Map() };
const LEVEL_TIP = { "always": "✓ In the agent's context every session.\n💰 Costs tokens each time.", "on-demand": "↯ Only listed in the index.\n📖 Agent reads the full text when needed.", "off": "✗ Not loaded." };
const SWITCH_TIP = { "always": "✓ Switched on.", "off": "🚫 Switched off." };
const LEVEL_LABEL = { "always": "always", "on-demand": "on demand", "off": "off" };
const tick = () => h("span", { class: "tick" }, "✓");   // the same small green check as the checkboxes
const cross = () => h("span", { class: "cross" }, "✗");   // thin pair of the check
const LEVEL_ICON = { "always": "✔️", "on-demand": "↯", "off": "✗" };   // short face of a level; the name is in the tooltip
let previewTimer = 0;
const OPEN = new Map();           // details key -> open; survives re-rendering
const PALETTE = ["#2457d6", "#17803d", "#8a4fd6", "#c2650a", "#0e8a8a", "#c2306b", "#a38100"];
const SEC_COLOR = new Map();
function secColor(key) {
  if (!SEC_COLOR.has(key)) SEC_COLOR.set(key, PALETTE[SEC_COLOR.size % PALETTE.length]);
  return SEC_COLOR.get(key);
}
let SCOPE = "";                   // set while the GLOBAL copies are built: they fold on their own, apart from the PROJECT ones
function det(key, openByDefault, ...kids) {
  const id = SCOPE + key, open = OPEN.has(id) ? OPEN.get(id) : openByDefault;
  const top = !key.includes("/");
  if (top) secColor(key);
  return h("details", { class: top ? "sec" : null, style: top ? `--sec:${SEC_COLOR.get(key)}` : null, open, ontoggle: e => { if (e.target.isConnected && !filtering()) OPEN.set(id, e.target.open); } }, ...kids);
}

// tooltips: a full stop or a closing parenthesis breaks the line, and so does a semicolon (which goes away)
const tipLines = v => v.replace(/;[ \t]*(?=\S)/g, "\n").replace(/([.)])[ \t]+(?=\S)/g, "$1\n");

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === "class") el.className = v;
    else if (k === "title" && typeof v === "string") el.title = tipLines(/^[\p{Extended_Pictographic}\u2717\u2B50-\u2BFF]/u.test(v) || !v ? v : "ℹ️ " + v);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k in el && k !== "list") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(kid));
  return el;
}
const fmt = n => Math.round(n).toLocaleString("en");
const tok = chars => Math.round(chars / S.data.chars_per_token);

async function api(path, body) {
  const headers = S.project ? { "X-Project": encodeURIComponent(S.project) } : {};   // none: the project the page was opened in
  const res = await fetch(path, body === undefined ? { headers } :
    { method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => ({ error: "unreadable answer" }));
  if (!res.ok) { const err = new Error(data.error || res.statusText); err.details = data.details || []; err.status = res.status; throw err; }
  return data;
}

// ---------- model ----------
const mine = () => S.data.items.filter(r => r.scope === "project" && r.kind === "rule");
const byId = id => mine().find(r => r.id === id);
const isIn = r => r.kind !== "rule" || levelOf(r) !== "off";   // a rule is in unless its load level is off

function load(data) {
  applyDetails(data);
  S.data = data;
  if (!S.stale) remember(data);
  S.actions = new Set(data.actions.enabled);
  S.load = { layers: { ...data.load.layers }, groups: { ...data.load.groups }, ids: { ...data.load.ids } };
  S.loadDirty = false;
  S.gload = { layers: { ...data.global_load.layers }, groups: { ...data.global_load.groups }, ids: { ...data.global_load.ids } };
  S.gloadDirty = false;
  loadVisual(); loadOptions();
  S.flowDraft = copy(data.flow); S.flowDirty = false; S.flowParts = new Set();
  S.optDefault = {}; S.flowDefault = {}; S.actionsDirty = false; S.dirty = false; S.preview = data.preview; S.notice = null; S.serverErrors = []; S.serverRowErrors = {};
  S.draft = { set: {}, reset: new Set() };
  if (CHAIN()) { setBlock(data.presets); sync(); }
  S.base = snapshot(); S.good = keepDraft();
}

// ---------- remembered state ----------
// The last state of every project, in memory and (without anything private) in localStorage. It only serves to draw at once:
// nothing can be changed until the files were read again.
const META = document.querySelector('meta[name="sox-cache"]');
const CACHE_ALL = "sox-setup:", CACHE_VERSION = CACHE_ALL + META.content.split(":")[0] + ":", CACHE = CACHE_ALL + META.content + ":";
const LAUNCH = META.dataset.project;
function storable(data) {
  const d = JSON.parse(JSON.stringify(data));
  d.comments = { items: {}, prompt: "" }; d.overrides = {}; d.local = []; d.manifest.hash = "";
  for (const r of d.items) if (r.scope === "project") { r.summary = ""; r.tooltip = ""; delete r.notes; }
  for (const a of d.actions.all || []) a.notes = [];
  for (const r of d.options.rows) delete r.owner_info;
  for (const r of d.visual.rows) if ("value" in r) r.value = null;
  if (d.flow.channels) d.flow.channels = [];
  if (d.presets) {
    d.presets.hashes = {};
    for (const it of d.presets.items) if (it.key === "flow:channels") {
      it.socratex = [];
      if (it.preset) it.preset.value = [];
      it.project.value = it.project.inherited = [];
    }
  }
  return d;
}
function remember(data) {
  S.cache.set(data.project.key, data);
  try { localStorage.setItem(CACHE + data.project.key, JSON.stringify(storable(data))); } catch (e) { /* no storage or full: memory only */ }
}
function recall(key) {
  if (S.cache.has(key)) return S.cache.get(key);
  try { return JSON.parse(localStorage.getItem(CACHE + key)); } catch (e) { return null; }
}
function dropOldCaches() {
  try {
    for (const key of Object.keys(localStorage)) if (key.startsWith(CACHE_ALL) && !key.startsWith(CACHE_VERSION)) localStorage.removeItem(key);
  } catch (e) { /* no storage */ }
}

// ✓ and ✗ (also ✅ and ❌) are coloured wherever they are written in the page text (green and red); ✔ ✔️ read as ✓, ✘ ❌ as ✗. A native tooltip cannot
// be coloured, so there they stay plain. The observer repaints whatever the page adds later (dialogs, notices, redrawn sections).
const MARK_TEST = /[✓✔✅✗✘❌]/, MARK_SPLIT = /([✓✔✅✗✘❌]\uFE0F?)/;
const MARK_SKIP = ".tick, .cross, .mk, option, textarea, script, style, title";
function paintMarks(root) {
  if (root.nodeType !== 1 && root.nodeType !== 3) return;
  const base = root.nodeType === 3 ? root.parentElement : root;
  if (!base || base.closest(MARK_SKIP)) return;
  const nodes = [];
  if (root.nodeType === 3) { if (MARK_TEST.test(root.data)) nodes.push(root); }
  else if (root.nodeType === 1) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) if (MARK_TEST.test(n.data) && !n.parentElement.closest(MARK_SKIP)) nodes.push(n);
  }
  for (const node of nodes) {
    const parts = node.data.split(MARK_SPLIT), frag = document.createDocumentFragment();
    for (const part of parts) {
      if (!part) continue;
      if (MARK_SPLIT.test(part) && part.length <= 2) frag.append(h("span", { class: "mk " + (/[✓✔✅]/.test(part) ? "ok" : "bad") }, /[✓✔✅]/.test(part) ? "✓" : "✗"));
      else frag.append(part);
    }
    node.replaceWith(frag);
  }
}
new MutationObserver(list => { for (const m of list) { for (const n of m.addedNodes) paintMarks(n); if (m.type === "characterData") paintMarks(m.target); } })
  .observe(document.body, { childList: true, subtree: true, characterData: true });
paintMarks(document.body);
