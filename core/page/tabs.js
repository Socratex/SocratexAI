
// ---------- tabs ----------
const TAB_NAME = { global: "GLOBAL", preset: "PRESET", project: "PROJECT" };
const usersOf = id => S.block.presets.find(p => p.id === id)?.users || [];
const usersTip = id => [usersOf(id).length ? "👥 Used by:\n" + usersOf(id).map(k => "• " + k).join("\n") : "👥 No project uses it.",
  id === S.block.starred ? "★ Also new projects and folders without a project." : ""].filter(Boolean).join("\n");
function dropDraft() {
  S.draft = { set: {}, reset: new Set() }; S.dirty = false; S.serverErrors = [];
  S.gload = copy({ layers: S.data.global_load.layers, groups: S.data.global_load.groups, ids: S.data.global_load.ids }); S.gloadDirty = false;
  sync(); S.base = snapshot(); S.good = keepDraft();
}
// unsaved changes of one tab or preset are never dropped without a yes
async function leave() {
  if (!S.dirty) return true;
  if (!await confirmDialog("Discard unsaved changes?", `The ${TAB_NAME[S.tab]} tab has changes that are not saved.`, "Discard")) return false;
  dropDraft(); render();
  return true;
}
function redrawLayer() {
  S.cmp = null;                                              // what is compared belongs to the tab and preset on screen
  sync(); S.base = snapshot(); S.good = keepDraft(); render();
  queuePreview();
}
async function openTab(tab) {
  if (tab === S.tab || !await leave()) return;
  S.tab = tab; S.notice = null;
  redrawLayer();
}
// every call that changes what the page shows goes through here: errors land in the banner
async function presetCall(work) {
  S.writing++;
  try { await work(); } catch (e) { S.serverErrors = [e.message, ...(e.details || [])]; renderBanners(); renderTabs(); }
  finally { S.writing--; }
}
async function viewPreset(name) {
  if (!await leave()) return renderTabs();                     // puts the selector back
  await presetCall(async () => { setBlock(await api("/api/preset/view", { preset: name })); S.notice = null; redrawLayer(); });
}
function askName(title, value = "", okLabel = "Create") {
  return new Promise(resolve => {
    const input = h("input", { type: "text", maxLength: 60, "aria-label": "Preset name", value });
    const dlg = h("dialog", {}, h("form", { method: "dialog", onsubmit: e => { e.preventDefault(); dlg.close("yes"); } }, h("h2", {}, title), h("p", {}, input),
      h("div", { class: "actions-row" }, h("button", { type: "button", onclick: () => dlg.close("no") }, "Cancel"), h("button", { type: "submit", class: "primary" }, okLabel))));
    dlg.addEventListener("close", () => { resolve(dlg.returnValue === "yes" ? input.value.trim() : ""); dlg.remove(); });
    document.body.append(dlg); dlg.showModal(); input.focus(); input.select();
  });
}
// a call that answers with the block of another preset (or the same one): show it
async function showBlock(block, text) {
  setBlock(block); S.notice = text ? { kind: "ok", text } : null; redrawLayer();
}
async function newPreset() {
  if (!await leave()) return;
  const name = await askName(`New preset, a copy of "${nameOf(S.view)}"`);
  if (!name) return;
  await presetCall(async () => showBlock(await api("/api/preset/new", { name, source: S.view }), `Preset "${name}" created.`));
}
async function presetFromProject(project) {
  if (!await leave()) return;
  const name = await askName(`New preset from project "${project}"`);
  if (!name) return;
  await presetCall(async () => showBlock(await api("/api/preset/from-project", { name, project }), `Preset "${name}" created from ${project}.`));
}
async function renamePreset() {
  if (!await leave()) return;
  const old = nameOf(S.view), name = await askName(`Rename preset "${old}"`, old, "Rename");
  if (!name || name === old) return;
  await presetCall(async () => showBlock(await api("/api/preset/rename", { preset: S.view, name, hash: S.block.hashes.preset }), `Preset renamed to "${name}".`));
}
const resultLines = r => [...r.results.map(x => `${x.ok ? "✓" : "✗"} ${x.project}: ${x.ok ? (x.changed ? "updated" : "unchanged") : x.error}`), ...r.downloads];
async function starPreset() {
  const id = S.view, name = nameOf(id), affected = S.block.star_affects;
  if (!await leave() || !await confirmDialog(`Use "${name}" as the default preset?`, h("div", {},
    h("p", {}, "★ For new projects, projects without a preset of their own and folders without a project."),
    h("b", {}, affected.length ? `Recompiles ${affected.length} project(s):` : "No project is recompiled."), listing(affected)), "Set as default")) return;
  await presetCall(async () => {
    const r = await api("/api/preset/star", { preset: id, hash: S.block.hashes.star });
    setBlock(r.block);
    const failed = r.results.filter(x => !x.ok);
    S.notice = { kind: failed.length ? "bad" : "ok", text: failed.length ? `"${name}" is the default now. Some projects did not compile and keep their old text.`
      : `"${name}" is the default preset now.`, lines: resultLines(r) };
    redrawLayer();
  });
}
async function deletePreset() {
  const id = S.view, name = nameOf(id);
  if (!await leave() || !await confirmDialog(`Delete preset "${name}"?`, "Its file in local/presets is removed.", "Delete")) return;
  await presetCall(async () => showBlock(await api("/api/preset/delete", { preset: id }), `Preset "${name}" deleted.`));
}
async function assignPreset(id) {
  if (!await leave()) return renderTabs();
  await presetCall(async () => {
    await api("/api/preset/assign", { preset: id, hash: S.block.hashes.project_json });
    S.view = id; await refresh();
    S.notice = { kind: "ok", text: `This project now uses the preset "${nameOf(id)}".` }; render();
  });
}
// without a remembered view the page holds the old project until the new one has arrived, so nothing on it can be used meanwhile
function setLoading(on) {
  for (const el of [document.getElementById("main"), document.getElementById("tabs"), document.getElementById("tabinfo"), document.querySelector("footer")]) el.inert = on;
}
// one configurator edits many projects: the whole page follows the selected one
async function switchProject(key) {
  if (S.writing) return renderTabs();                      // an answer for the shown project is still coming
  const pending = S.dirty || storageDirty() || visualDirty();
  if (pending && !await confirmDialog("Discard unsaved changes?", `Changes on this page are not saved. Switching to "${key}" drops them.`, "Discard")) return renderTabs();
  const before = S.project || S.data.project.key;
  S.project = key;
  try { await showProject(); }
  catch (e) {
    const lines = [e.message, ...(e.details || [])];
    if (S.data.project.key === key) S.notice = { kind: "bad", text: "Cannot read the files. This is remembered data; changes stay disabled.", lines };
    else { S.project = before; S.serverErrors = lines; }
    renderHeader(); renderBanners(); renderTabs(); decorate();
  }
}
// what a fresh install loads is the shipped default; Apply still writes this machine only
async function saveDefaultGlobal() {
  if (!await confirmDialog("Save as the default global config?", h("div", {},
    h("p", {}, "📦 The rule levels on the GLOBAL tab, Visual switches, unsaved changes included, become what a new SocratexAI install gets."),
    h("p", {}, "📝 Writes defaults/settings.json. Commit and push them to share."),
    h("p", {}, "💻 Installed packs have no shipped default. This machine's settings are not written.")), "Save default")) return;
  await presetCall(async () => {
    const r = await api("/api/global/default", { global_load: S.gload, visual: V.choice, hash: S.data.manifest.hash });
    const draft = S.gload, gloadDirty = S.gloadDirty, dirty = S.dirty;
    await refresh();
    S.gload = draft; S.gloadDirty = gloadDirty; S.dirty = dirty;                // what Apply would write is still pending
    const failed = r.results.filter(x => !x.ok);
    S.notice = { kind: failed.length ? "bad" : "ok", text: r.changed.length ? "Default global config saved." : "The shipped defaults already match.",
      lines: [...r.repo_files.map(f => "📝 Changed in the repo, commit and push it: " + f), ...r.left_out.map(l => "⏭️ Not shipped: " + l), ...resultLines(r)] };
    render(); queuePreview();
  });
}
function presetSelect(current, label, pick) {
  const el = h("select", { "aria-label": label, title: usersTip(current || S.block.assigned), onchange: e => pick(e.target.value) },
    S.block.presets.map(p => h("option", { value: p.id }, p.name + (p.id === S.block.starred ? " ★" : ""))));
  if (!current) el.prepend(h("option", { value: "", disabled: true }, "(missing)"));
  el.value = current; return el;
}
function projectSelect() {
  const key = S.data.project.key;
  const listed = S.block.projects.some(p => p.key === key) ? S.block.projects : [{ key, available: true }, ...S.block.projects];
  const el = h("select", { class: "projects", "aria-label": "Project shown", title: "📁 The whole page shows this project.", onchange: e => switchProject(e.target.value) },
    listed.map(p => h("option", { value: p.key, disabled: !p.available }, p.key + (p.available ? "" : " (folder missing)"))));
  el.value = key; return el;
}
function renderTabs() {
  const tabs = document.getElementById("tabs"), info = document.getElementById("tabinfo");
  tabs.hidden = info.hidden = !CHAIN();
  document.getElementById("show").title = !CHAIN() || S.tab === "global" ? "🟣 Only rows that differ from the SocratexAI default."
    : S.tab === "preset" ? "🟣 Only what this preset changes." : "🟣 Only what this project changes.";
  for (const [id, global] of [["alloff-global", true], ["default-global", true], ["alloff-project", false], ["default-project", false]])
    document.getElementById(id).hidden = CHAIN() && (S.tab === "global") !== global;
  if (!CHAIN()) return;
  const button = (text, disabled, title, onclick) => h("button", { type: "button", disabled, title, onclick }, text);
  const tab = (id, label, title) => h("button", { type: "button", role: "tab", "aria-selected": String(S.tab === id), title, onclick: () => openTab(id) }, label);
  tabs.replaceChildren(tab("global", "🌐 GLOBAL", "🌐 Applies to this whole machine."), tab("preset", "👤 PRESET", usersTip(S.view)),
    tab("project", "📁 PROJECT", "📁 Settings of " + S.data.project.key + " only."));
  if (S.tab === "preset") {
    const fixed = S.view === "socratex", star = S.view === S.block.starred, users = usersOf(S.view).length;
    info.replaceChildren(h("span", { title: usersTip(S.view) }, "Preset: ", presetSelect(S.view, "Preset shown", viewPreset)),
      button("+ new", false, "➕ A copy of the preset on screen.", newPreset),
      button("Compare", false, "⇄ Show how this preset differs from another one.", compareDialog),
      button("📂", false, OPEN_TIP, e => openMenu(e.currentTarget, "preset:" + S.view)),
      button("Rename", fixed, fixed ? "🔒 SocratexAI keeps its name." : "✏️ Only the name changes.", renamePreset),
      button(star ? "★ default" : "☆ set as default", star, star ? "★ New projects and folders without a project use it." : "☆ Use it for new projects and folders without a project.", starPreset),
      button("Delete", fixed || star || users > 0, fixed ? "🔒 SocratexAI cannot be deleted." : star ? "🔒 The default preset.\n☆ Star another one first."
        : users ? "🔒 In use.\n" + usersTip(S.view) : "🗑️ Delete this preset.", deletePreset),
      fixed ? h("span", { class: "chip" }, S.block.socratex_editable ? "saving writes the repo defaults" : "view only here") : "");
  } else if (S.tab === "project") info.replaceChildren(projectSelect(), h("span", { title: usersTip(S.block.assigned) }, "overrides preset "),
    presetSelect(S.data.preset_error ? "" : S.block.assigned, "Preset of this project", assignPreset),
    button("Compare", false, "⇄ Show how this project differs from another one, notes included.", compareDialog));
  else info.replaceChildren(h("span", {}, "Machine-wide: applies to every project on this computer."),
    S.data.home ? button("Save default global", false, "📦 What a new SocratexAI install loads.\n📝 Changes the repo, not this machine.", saveDefaultGlobal) : "");
  for (const id of ["set"]) document.getElementById(id).disabled = readOnly();
  cmpBar();
}

// the projects of the preset on screen, at the end of the PRESET tab
function presetInfoSection() {
  const rows = S.block.info.map(x => h("tr", {}, h("td", { class: "name" }, x.project),
    h("td", {}, x.overrides === null ? "cannot read its files" : `overrides ${x.overrides} setting${x.overrides === 1 ? "" : "s"}`, x.available ? "" : " (folder missing)"),
    h("td", {}, h("button", { type: "button", disabled: !x.available, title: "➕ A new preset: what this project gets, its own overrides included.",
      "aria-label": "New preset from " + x.project, onclick: () => presetFromProject(x.project) }, "new preset from it"))));
  return det("Preset info", false, h("summary", { title: "ℹ️ Projects that use this preset." }, h("span", { class: "title" }, "ℹ️ Preset info"), h("span", { class: "grow" }),
      h("span", { class: "chip" }, `${S.block.info.length} project${S.block.info.length === 1 ? "" : "s"}`)),
    rows.length ? h("table", { class: "rows" }, h("tbody", {}, rows)) : h("div", { class: "note" }, "No project uses it."));
}

function render() {
  const main = document.getElementById("main");
  const tab = CHAIN() ? S.tab : "";
  // the preset tab lists only what a preset can set
  const offered = key => tab !== "preset" || !!S.chain.get(key)?.presettable;
  const partOf = id => ({ rules: S.data.items.filter(i => i.feature === id && (i.inline || i.kind === "rule")),   // files read on request are listed in Project info
                          actions: S.data.actions.error ? [] : S.data.actions.all.filter(x => x.feature === id),
                          opts: S.data.options.rows.filter(r => r.feature === id && !r.hidden).sort(byVerdict) });
  // A section may show under GLOBAL and under the layer tabs, an element under one side: GLOBAL only what has to apply to the
  // whole machine (machine-wide rules, installed packs, locked hooks); the rest is what a preset or a project config stores
  const half = machine => id => {
    const p = partOf(id);
    return { rules: p.rules.filter(r => (r.scope === "global") === machine && (machine || offered("rule:" + r.id))),
             actions: p.actions.filter(x => (x.editable === false) === machine && (machine || offered("action:" + x.id))),
             opts: p.opts.filter(r => (r.kind === "pack" || r.control === "locked") === machine
               && (machine || offered((r.kind === "extension" ? "ext:" : r.kind + ":") + r.id))) };
  };
  const sections = machine => {
    SCOPE = machine ? "global:" : "";
    const out = S.data.features.map(t => [t.id, featureSection(t, half(machine))]).filter(([, s]) => s);
    SCOPE = "";
    return out;
  };
  const global = () => [...sections(true).map(([, s]) => s), ...(DEFAULTS() ? [] : [visualSection()])];
  const chain = () => {
    const local = sections(false);
    const last = local.find(([id]) => id === "project");               // the project's own things close the list
    const out = [...local.filter(x => x !== last), ...(last ? [last] : [])].map(([, s]) => s);
    if (tab === "project") {
      if (last) last[1].append(detectedBlock(), ...infoBlocks(), storageBlock(), localBlock());
    } else if (tab === "preset") out.push(presetInfoSection());
    return out;
  };
  const group = (title, secs) => secs.length ? [scopeHead(title, secs), ...secs] : [];
  const secs = DEFAULTS() ? [...group("🌐 GLOBAL", global()), ...group("📁 PROJECT", chain())] : tab === "global" ? global() : chain();
  const top = DEFAULTS() ? [h("div", { class: "banner defaults", role: "alert" }, "Editing SocratexAI defaults, not a project")] : [];   // replaceChildren turns a null into the text "null"
  renderTabs();
  main.replaceChildren(...top, ...secs);
  renderHeader(); renderBanners();
  updateSave();
  decorate();
}

// a divider folds the sections under it (up to the next one); they stay siblings, so the sticky headers keep working
function scopeHead(title, secs) {
  const key = "scope:" + bare(title).split(" ")[0];
  const button = h("button", { type: "button", "aria-expanded": String(OPEN.get(key) !== false), onclick: () => {
    if (filtering()) return;                                     // a search shows every match
    OPEN.set(key, OPEN.get(key) === false);
    button.setAttribute("aria-expanded", String(OPEN.get(key)));
    decorate();
  } }, title);
  return h("h2", { class: "scope" }, button);
}
