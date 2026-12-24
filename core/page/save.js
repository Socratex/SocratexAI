
// ---------- save ----------
async function saveDefaults() {
  const btn = document.getElementById("save"); btn.disabled = true; btn.textContent = "Saving...";
  try {
    const r = await api("/api/defaults/apply", { entries: defaultsEntries(), hash: S.data.manifest.hash });
    await refresh();
    S.notice = { kind: "ok", text: `${r.message} Changed: ${r.changed.length ? r.changed.join(", ") : "nothing"}.${r.backup ? " Backup: " + r.backup : ""}` };
  } catch (e) { S.serverErrors = [e.message, ...(e.details || [])]; }
  btn.textContent = "Apply"; render();
}
const asText = v => v === true ? "on" : v === false ? "off" : typeof v === "string" ? v || "(none)" : JSON.stringify(v);
function draftLines() {
  const from = it => layerName() === "preset" ? it.socratex : it.project.inherited;
  return [...Object.entries(S.draft.set).map(([k, v]) => `${k}: ${asText(effectiveBefore(k))} \u2192 ${asText(v)}`),
          ...[...S.draft.reset].map(k => `${k}: reset to inherited (${asText(from(S.chain.get(k)))})`)];
}
const effectiveBefore = key => layerOf(S.chain.get(key)).value;
const listing = lines => h("ul", { class: "changes" }, lines.map(l => h("li", {}, l)));
// the starred preset also decides what every project part notes as switched off; the SocratexAI defaults reach every project
function affectedProjects() {
  const wide = [...Object.keys(S.draft.set), ...S.draft.reset].some(k => S.chain.get(k)?.per_project);
  return S.view === "socratex" || (S.view === S.block.starred && wide) ? S.block.projects.map(p => p.key) : usersOf(S.view);
}
// writes the layer of the open tab and nothing else; false when the owner backs out
async function writeLayer() {
  const set = S.draft.set, reset = [...S.draft.reset], seen = S.block.hashes;
  if (S.tab === "global") {
    if (!await confirmDialog("Save and compile?", h("div", {}, coreBox(box => box.replaceChildren("✓ Turned back on.")), changeSummary()), "Save and compile")) return null;
    const r = await api("/api/global/save", { global_load: S.gload, hash: seen.machine });
    return { kind: "ok", text: "Saved and compiled. The change applies from the next session.", lines: r.backup ? ["Backup of the agent config: " + r.backup] : [] };
  }
  if (S.tab === "preset") {
    const affected = affectedProjects(), shipped = S.view === "socratex";
    if (!await confirmDialog(shipped ? "Save the SocratexAI defaults?" : `Save preset "${nameOf(S.view)}"?`, h("div", {}, listing(draftLines()),
      shipped ? h("p", {}, "📌 Writes defaults/settings.json (backup first). Commit it to share.") : "",
      h("b", {}, affected.length ? `Recompiles ${affected.length} project(s):` : "No project uses it; nothing is recompiled."), listing(affected)),
      shipped ? "Save defaults" : "Save preset")) return null;
    const r = await api("/api/preset/save", { preset: S.view, set, reset, hash: seen.preset });
    const failed = r.results.filter(x => !x.ok);
    const done = shipped ? "SocratexAI defaults saved." : "Preset saved.";
    return { kind: failed.length ? "bad" : "ok", text: failed.length ? done + " Some projects did not compile and keep their old text." : done,
      lines: resultLines(r) };
  }
  if (!await confirmDialog("Save and compile?", h("div", {}, coreBox(box => box.replaceChildren("✓ Turned back on.")), listing(draftLines()), changeSummary()), "Save and compile")) return null;
  const r = await api("/api/project/save", { set, reset, hashes: { project: seen.project, flow_files: seen.flow_files, channels: seen.channels } });
  return { kind: "ok", text: "Saved and compiled. The change applies from the next session.",
    lines: [...r.saved.map(f => "Written: " + f), `Compiled: ${fmt(r.compiled.chars)} chars (${r.compiled.changed ? "updated" : "unchanged"})`,
            r.link ? r.link.message : "No CLAUDE.local.md link in this project, so none was touched.", ...r.downloads] };
}
async function save() {
  const downloads = S.tab === "project" ? markDownloads(r => r.control === "toggle" && optionOn(r)) : [];
  S.saving = true; S.serverErrors = []; S.serverRowErrors = {};
  const btn = document.getElementById("save"); btn.disabled = true;
  try {
    const notice = await writeLayer();
    if (notice) {
      btn.replaceChildren(busyLabel("Loading\u2026"));
      S.saving = false; await refresh(); S.notice = notice; render();
    }
  } catch (e) {
    S.serverErrors = [e.message, ...(e.details || []).filter(d => !e.message.includes(d)), ...(e.status === 409 ? ["Press Cancel to load the current files."] : [])];
    for (const line of e.details || []) for (const i of S.data.items) if (i.kind === "rule" && line.includes(`'${i.id}'`)) (S.serverRowErrors[i.id] ??= []).push(line);
  }
  for (const r of downloads) delete O.tools[r.id];
  S.saving = false; btn.textContent = "Apply"; updateSave(); renderBanners();
}

async function start() {
  dropOldCaches();
  bind();
  initFilters();
  try { await showProject(); }
  catch (e) {
    const gone = e.status === 0 || /fetch/i.test(e.message) ? " The server has stopped (page closed, config saved or idle). Run `/sox configure` again." : "";
    if (S.data) { S.notice = { kind: "bad", text: "Cannot read the files. This is remembered data; changes stay disabled.", lines: [e.message + gone] }; renderBanners(); }
    else document.getElementById("main").replaceChildren(h("div", { class: "banner bad" }, "Cannot load the configuration: " + e.message, gone,
      h("ul", {}, (e.details || []).map(l => h("li", {}, l)))));
  }
}

function bind() {
  const apply = async () => {
    if (DEFAULTS()) { if (await confirmDialog("Apply the defaults?", `Writes only the default of the changed entries to ${S.data.manifest.path} (backup first, no recompile). Changed: ${Object.keys(defaultsEntries()).join(", ") || "nothing"}.`, "Apply")) await save(); return; }
    if (commentCount() && !await reviewComments(S.dirty || storageDirty())) return;
    if (storageDirty() && !await moveStorage()) return;              // before the save, so the config lands in the new place
    if (S.dirty) await save();
  };
  document.getElementById("save").onclick = async () => {
    S.writing++;
    try { await apply(); } finally { S.writing--; }
  };
  const menu = document.getElementById("set-list"), setBtn = document.getElementById("set");
  const openMenu = open => { menu.hidden = !open; setBtn.setAttribute("aria-expanded", String(open)); };
  setBtn.onclick = e => { e.stopPropagation(); openMenu(menu.hidden); };
  document.addEventListener("click", () => openMenu(false));
  document.addEventListener("keydown", e => { if (e.key === "Escape") openMenu(false); });
  const item = (id, fn) => { document.getElementById(id).onclick = () => { openMenu(false); fn(); }; };
  item("alloff-global", () => allOff(true)); item("alloff-project", () => allOff(false));
  item("default-global", () => toDefaults(true)); item("default-project", () => toDefaults(false));
  document.getElementById("reload").onclick = async () => {
    if (await confirmDialog("Discard changes?", "Goes back to the saved settings. Nothing is written.", "Discard")) discard();
  };
  document.getElementById("collapse").onclick = e => {
    const body = document.getElementById("head-body"), open = body.hidden;
    body.hidden = !open; e.currentTarget.innerHTML = open ? "&#9650;" : "&#9660;";
    e.currentTarget.setAttribute("aria-expanded", String(open)); e.currentTarget.title = open ? "Collapse the header" : "Expand the header";
  };
  S.pinger = setInterval(() => api("/api/ping", {}).catch(() => {}), 5000);
  window.addEventListener("pagehide", () => navigator.sendBeacon("/api/bye", new Blob(["{}"], { type: "application/json" })));
  window.addEventListener("beforeunload", e => { if (S.data && (S.dirty || visualDirty())) { e.preventDefault(); e.returnValue = ""; } });
}
start();
