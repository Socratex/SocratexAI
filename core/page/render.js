
// ---------- rendering ----------
function renderHeader() {
  const p = S.data.project;
  showName();
  const kv = DEFAULTS() ? [["file", S.data.manifest.path], ["repo", p.repo]] :
             [["repo", p.repo], ["config", p.config_path], ["storage", p.storage], ["CLAUDE.local.md link", p.link],
              ["registered", p.registered ? "yes" : "no (sox project init)"]];
  document.getElementById("meta").replaceChildren(h("table", { class: "kv" }, h("tbody", {}, kv.map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", {}, String(v)))))));
  renderFooter(); updateSave();
}
// switches: every on/off item on the page (rules by load level, actions, options, visual switches). always on / on demand: sub-features by their highest level.
const isDormant = r => (r.requires || []).includes(masterRule()?.id) && flowIsOff();       // configured, but its feature is switched off
const levelNow = r => isDormant(r) ? "off" : levelOf(r) !== "off" && r.loads === "on-demand" ? "on-demand" : levelOf(r);   // what really loads
function featureStats() {
  let total = 0, on = 0, always = 0, demand = 0;
  const count = isOn => { total++; if (isOn) on++; };
  S.data.items.filter(r => r.inline && !levelLocked(r)).forEach(r => count(levelNow(r) !== "off"));
  if (!S.data.actions.error) S.data.actions.all.forEach(x => count(S.actions.has(x.id)));
  if (!S.data.options.error) S.data.options.rows.filter(r => ["toggle", "switch"].includes(r.control)).forEach(r => count(optionOn(r)));
  if (!S.data.visual.error) S.data.visual.rows.filter(r => r.toggle && r.state !== "not-installed").forEach(r => count(!!V.choice[r.id]));
  for (const top of S.data.features) for (const c of top.children) {
    const levels = S.data.items.filter(i => i.feature === c.id && i.inline).map(levelNow);
    if (!levels.length || levels.every(l => l === "off")) continue;
    levels.includes("always") ? always++ : demand++;
  }
  return { total, on, always, demand };
}
function renderFooter() {
  const f = featureStats(), pv = S.preview, ok = pv && pv.ok;
  const stat = (label, value, tip, cls = "", onclick) => h(onclick ? "button" : "span",
    { type: onclick ? "button" : null, class: "chip" + cls, title: tip, onclick, "aria-expanded": onclick ? String(!!S.costOpen) : null }, label + ":", h("b", {}, value));
  const norm = S.data.norm, over = (ok && pv.over) || [];
  const box = document.getElementById("stats");
  box.className = S.previewing ? "stale" : "";
  box.replaceChildren(
    stat("features", `${f.on}/${f.total}`, "🔢 Switches on out of all you can change.\n🔒 Locked rows not counted."),
    stat("always on", String(f.always), "📌 Features with a rule in every session."),
    stat("on demand", String(f.demand), "📎 Features whose rules are read when needed."),
    stat("always loaded", (ok ? `~${fmt(pv.total_tokens)} tok` : "?") + (norm ? ` / norm ~${fmt(norm.total_tokens)}` : "") + (over.length ? " \u26A0 over" : "") + (S.costOpen ? " \u25BE" : " \u25B4"),
      ["📌 Tokens in every session.\n🌐 Global plus project.",
        norm ? `📏 Norm: global ${fmt(norm.global_chars)} chars, project ${fmt(norm.project_chars)} chars.` : "",
        "👆 Click: what costs the most.",
        ...over.map(line => "⚠️ " + line)].filter(Boolean).join("\n"), over.length ? " bad" : "",
      () => { S.costOpen = !S.costOpen; renderFooter(); }));
  renderCosts();
}
// load the files again, keeping the preset on screen and the unwritten visual switches
async function refresh() {
  const seq = S.seq, view = S.view, visual = { ...V.choice };
  spin(1);
  try {
    const data = await api("/api/state");
    if (seq !== S.seq) return;
    S.stale = false; load(data);
    if (CHAIN() && view !== S.view && S.block.presets.some(p => p.id === view)) { setBlock(await api("/api/preset/view", { preset: view })); sync(); S.base = snapshot(); S.good = keepDraft(); }
    for (const id of Object.keys(V.choice)) if (id in visual) V.choice[id] = visual[id];
    readDetails();
  } finally { spin(-1); }
}
// Cancel: back to what is on disk
async function discard() {
  clearTimeout(previewTimer); previewSeq++; S.previewing = false;
  S.storage = null; V.choice = {};
  try { await refresh(); } catch (e) { S.serverErrors = [e.message]; renderBanners(); return; }
  render(); queuePreview();
}
// Footer buttons. Both only change the draft; nothing is written until Save.
function allOff(wide) { setLevelIds(S.data.items.filter(r => r.inline && (r.scope === "global") === wide), "off"); }
function toDefaults(wide) {
  if (!wide && layerTab()) return resetKeys([...S.chain.keys()].filter(k => /^(rule|level-group|level-layer):/.test(k) && isOwn(k)));
  const L = wide ? S.gload : S.load;
  if (!["layers", "groups", "ids"].some(k => Object.keys(L[k]).length)) return;
  const empty = { layers: {}, groups: {}, ids: {} };
  if (wide) { S.gload = empty; S.gloadDirty = true; } else { S.load = empty; S.loadDirty = true; }
  changed();
}
function saveBlocker() {
  if (S.stale) return "⏳ Showing remembered data.\n🔎 Changes wait until the files are read.";
  if ((commentCount() || storageDirty()) && !S.dirty) return "";     // nothing else to save, so nothing is lost
  if (S.saving) return "Saving...";
  if (!S.dirty) return "✓ Nothing to save.\n📋 No changes since the last load or save.";
  if (CHAIN() && S.tab === "preset") return "";                      // the preview is of this project; the server checks a preset
  if (S.previewing) return "Checking the compiler...";
  const probs = problems();
  if (probs.length) return "Fix first: " + probs.map(x => x.text).join(" ");
  if (!S.preview || !S.preview.ok) return "The compiler rejects this choice: " + ((S.preview && S.preview.errors) || []).join(" ");
  return "";
}
function updateSave() {
  const btn = document.getElementById("save"), why = saveBlocker();
  btn.disabled = !!why; btn.title = tipLines(why);
  btn.parentElement.title = tipLines(why);
}
function confirmDialog(title, text, okLabel) {
  return new Promise(resolve => {
    const dlg = h("dialog", { class: typeof text === "string" ? "" : "wide" }, h("h2", {}, title),
      typeof text === "string" ? h("p", {}, text) : h("div", { class: "dbody" }, text), h("div", { class: "actions-row" },
      h("button", { type: "button", onclick: () => dlg.close("no") }, "Cancel"),
      h("button", { type: "button", class: "primary", onclick: () => dlg.close("yes") }, okLabel)));
    dlg.addEventListener("close", () => { resolve(dlg.returnValue === "yes"); dlg.remove(); });
    document.body.append(dlg); dlg.showModal();
  });
}

const CLOSED = new Set();         // texts of the notifications closed by hand
// the page keeps room for the bottom bar, whatever it holds
new ResizeObserver(([e]) => { document.getElementById("main").style.marginBottom = e.target.offsetHeight + 12 + "px"; }).observe(document.querySelector("footer"));
function renderBanners() {
  const box = document.getElementById("banners");
  if (!box) return;
  const items = [];
  const list = (kind, title, lines) => items.push(h("div", { class: "banner " + kind, role: kind === "bad" ? "alert" : "status" }, h("b", {}, title),
    lines.length ? h("ul", {}, lines.map(l => h("li", {}, l))) : null));
  if (S.stale && !S.notice) list("warn", "Showing remembered data while the files are read. You can browse; changes are disabled.", []);
  if (S.data.broken?.length) list("bad", "A record file is broken: nothing is saved until it is fixed.", S.data.broken);
  if (S.data.preset_error) list("bad", S.data.preset_error, []);
  const core = coreBox();
  if (core) items.push(core);
  const panel = S.data.options.error || O.error;
  if (panel) items.push(h("div", { class: "banner bad", role: "alert", style: "white-space:pre-wrap" }, panel));
  if (O.result && !S.notice) items.push(h("div", { class: "banner ok", role: "status", "data-from": "options" }, h("b", {}, O.result.message), h("ul", {}, O.result.lines.map(l => h("li", {}, l)))));
  if (S.serverErrors.length) list("bad", "Not saved", S.serverErrors);
  const probs = problems();
  if (probs.length) list("bad", "Fix these before saving", probs.map(p => p.text));
  if (S.preview && !S.preview.ok) list("bad", "The compiler rejects this choice", S.preview.errors);
  if (S.preview?.over?.length) list("warn", "Always-loaded context is over the norm", S.preview.over);
  if (S.notice) { list(S.notice.kind, S.notice.text, S.notice.lines || []); items.at(-1).dataset.from = "notice"; }
  // a closed one stays closed while it says the same thing
  for (const key of CLOSED) if (!items.some(el => el.textContent === key)) CLOSED.delete(key);
  const open = items.filter(el => !CLOSED.has(el.textContent));
  for (const el of open) {
    const key = el.textContent;
    el.append(h("button", { type: "button", class: "close", title: "✗ Close.", "aria-label": "Close the notification", onclick: () => {
      if (S.notice && el.dataset.from === "notice") S.notice = null;
      else if (el.dataset.from === "options") O.result = null;
      else CLOSED.add(key);
      renderBanners();
    } }, "✕"));
  }
  box.replaceChildren(...open);
    document.querySelectorAll("tr[data-id]").forEach(tr => {
    const msgs = [...probs.filter(p => p.id === tr.dataset.id).map(p => p.text), ...(S.serverRowErrors?.[tr.dataset.id] || [])];
    tr.classList.toggle("err", msgs.length > 0);
    const cell = tr.querySelector(".errmsg"); if (cell) cell.textContent = msgs.join(" ");
  });
}

// Default / Custom: does this rule work by the SocratexAI defaults, or did this project change it (and where)?
function originBadge(r) {
  if (!r.custom) return null;                          // the normal case carries no label
  const c = r.custom;
  const what = c.mode === "replace" ? `🔁 Replaces ${c.target}.` : c.mode === "append" ? `➕ Adds to ${c.target}.` : "➕ Has an added rule.";
  return h("span", { class: "tag custom", title: `🛠️ Custom.\n📋 Changed in this project.\n${what}\n📍 ${c.where}` }, "Custom");
}
function tags(r) {
  const out = [];
  if (r.kind === "rule" && r.scope === "project" && (r.custom || pipelineOf(r.feature))) out.push(originBadge(r));
  if (r.writes_file && levelOf(r) === "off" && masterRule() && !flowIsOff())
    out.push(h("span", { class: "tag warn", title: "📄 This step writes a file.\n💬 While off, nothing is saved.\n🧠 Next step reads the chat." }, "in session only"));
  // needs / conflicts: only when something is actually wrong. The Flow master is obvious: every step is off while it is.
  const ruleOn = id => { const m = S.data.items.find(i => i.kind === "rule" && i.id === id); return !!m && levelOf(m) !== "off"; };
  const missing = (r.requires || []).filter(x => x !== masterRule()?.id && !ruleOn(x));
  if (missing.length && isIn(r)) out.push(h("span", { class: "tag warn", title: "🔗 Needs these rules.\n🚫 They are off." }, "needs " + missing.join(", ")));
  const clash = (r.conflicts || []).filter(ruleOn);
  if (clash.length && isIn(r)) out.push(h("span", { class: "tag warn", title: "⛔ Cannot run together with these.\n⚠️ They are on." }, "conflicts " + clash.join(", ")));
  return out;
}

// Every row name starts with one emoji; a row whose data has none (owner-private source) gets the icon of its kind.
const EMOJI_PREFIX = /^(?:\p{Extended_Pictographic}\uFE0F?(?:\u200D\p{Extended_Pictographic}\uFE0F?)*)\s*/u;
const bare = name => String(name).replace(EMOJI_PREFIX, "");
const iconed = (name, icon) => EMOJI_PREFIX.test(name) ? String(name) : `${icon} ${name}`;
const KIND_ICONS = { hook: "🪝", extension: "🧩", profile: "🎭", pack: "📦" };
const FLOW_KIND_ICONS = { intention: "🎯", summary: "🏁", "task-intention": "📌", spec: "📝", plan: "🗺️" };
const optionName = r => iconed(r.title, KIND_ICONS[r.kind] || "🧩");
// A hover: the short explanation, a blank line, the full list of what is inside, then the trailing facts.
const tip = (short, items, extra) => [short, (items || []).map(x => "• " + x).join("\n"), extra].filter(Boolean).join("\n\n");
// A section lists its direct children: the folds and rows drawn right under it.
function sectionTips(main) {
  const items = new Map(S.data.items.map(r => [r.kind + ":" + r.scope + "/" + r.id, r]));
  const loaded = d => [...new Set([...d.querySelectorAll("tr[data-key]")].map(tr => items.get(tr.dataset.key)))]
    .reduce((sum, r) => sum + (r && r.inline && levelNow(r) === "always" ? r.tokens : 0), 0);
  for (const d of main.querySelectorAll("details")) {
    const head = d.querySelector(":scope > summary");
    if (!head) continue;
    const own = el => el.parentElement.closest("details") === d;
    const names = [...d.querySelectorAll("summary .title, tr .id, td.name")].filter(el => !el.querySelector(".id"))
      .filter(el => el.closest("summary") ? own(el.closest("details")) : el.closest("details") === d)
      .map(el => el.textContent.trim()).filter(Boolean);
    head.dataset.tip ??= head.title || "ℹ️ " + head.querySelector(".title")?.textContent.trim();
    head.title = tipLines(tip(`${head.dataset.tip}\n📌 Always loaded: ~${fmt(loaded(d))} tok`, [...new Set(names)]));
  }
}

// A rule without a heading gets its first sentence as title: then the readable name is the last part of its id.
function ruleName(r) {
  const icon = (r.title.match(EMOJI_PREFIX) || ["📜"])[0].trim();
  const t = bare(r.title).replace(/\s*\(.*$/, "").replace(/`/g, "").replace(/^\d+[a-z]?\.\s+/, "").trim();   // no step numbers: only the name
  if (t && t.split(/\s+/).length <= 5 && t.length <= 47 && !/[.,:]$/.test(t)) return `${icon} ${t}`;
  const last = r.id.split(".").pop().replace(/[-_]/g, " ");
  return `${icon} ${last[0].toUpperCase() + last.slice(1)}`;
}
const fileName = r => r.source.split(/[\\/]/).pop();
// A whole-file row shows a short name (`file_title` from the server); the file name stays in its tooltip.
const capital = name => name && name[0].toUpperCase() + name.slice(1);
const fileTitle = r => r.file_title || iconed(capital(r.title || fileName(r)), "📄");
const masterRule = () => S.data.items.find(i => i.master);            // the switch of the whole pipeline
const flowIsOff = () => { const m = masterRule(); return !!m && levelOf(m) === "off"; };
const pipelineOf = feature => !!S.data.features.find(t => feature?.startsWith(t.id + "."))?.pipeline;
