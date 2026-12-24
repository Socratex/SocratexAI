
// ---------- visual switches (machine-wide) ----------
const V = { choice: {}, plan: null, result: null, error: null, busy: false };
function loadVisual() {
  V.choice = {}; V.plan = null; V.error = null;
  for (const r of S.data.visual.rows) if (r.toggle) V.choice[r.id] = r.wanted;
}
const visualRows = () => S.data.visual.rows;
const visualDirty = () => visualRows().some(r => r.toggle && V.choice[r.id] !== r.wanted);
const visualMismatch = () => visualRows().some(r => r.mismatch);
const STATE_LABEL = { on: "on", off: "off", "not-installed": "not installed", info: "info" };

function visualRow(r) {
  const box = h("input", { type: "checkbox", checked: r.toggle ? !!V.choice[r.id] : false, disabled: !r.toggle || r.state === "not-installed",
    "aria-label": `Show ${r.title}`, title: r.toggle ? (r.state === "not-installed" ? "📦 Not installed.\n🚫 A switch never installs." : "") : "🔒 Read only.",
    onchange: e => { V.choice[r.id] = e.target.checked; V.plan = null; V.result = null; V.error = null; renderVisual(); } });
  const deps = (r.depends || []).map(d => h("span", { class: "tag", title: d.why }, "see " + d.id));
  const want = r.toggle ? V.choice[r.id] : null;
  const differs = r.toggle && (r.state === "on" || r.state === "off") && (r.state === "on") !== !!want;
  return h("tr", { class: (r.toggle ? "" : "locked ") + (want === false ? "off" : ""), "data-key": "visual:" + r.id, "data-id": r.id, "data-changed": r.toggle ? differsFromDefault(r, want) : null },
    h("td", { class: "check" }, r.toggle ? box : null),
    h("td", { class: "name" }, h("div", {}, h("span", { class: "id", title: tip("🎛️ " + r.description, r.covers, r.key + (r.value != null ? `  =  ${JSON.stringify(r.value)}` : "")) }, iconed(r.title, "🎛️")), h("span", { class: "tag" }, r.kind), deps),
      r.state === "not-installed" ? h("div", { class: "errmsg" }, "Not installed. Install by hand: " + (r.install.length ? r.install.join("  ;  ") : "no command known")) : null,
      r.note && r.state !== "not-installed" ? h("div", { class: "sub" }, r.note) : null),
    h("td", { class: "tok" }, h("span", { class: "chip " + (r.state === "on" ? "ok" : r.state === "not-installed" ? "warn" : "") }, "now: " + STATE_LABEL[r.state]),
      differs ? h("div", { class: "errmsg" }, r.mismatch ? "changed" : "will change") : null,
      r.mismatch && !differs ? h("div", { class: "errmsg" }, "changed") : null));
}

const FILE_ABOUT = {
  "CODE-STYLE.md": "Code style rules. How code should look.",
  "COMMITS.md": "Commit rules. Message format. When to commit and push.",
  "FLOW-PIPELINE.md": "Steps of the Flow pipeline. From plan to closing a task.",
  "profile.md": "Owner profile. Language. Facts about you and this machine.",
  "AGENTS.md": "Instructions for Codex and other agents.",
  "INDEX.json": "Map of the project. Where documents and tools are.",
  "project.json": "Registration of the project in SocratexAI. Storage place.",
  "PROJECT.md": "Facts about the project. Stack. Commands. Careful zones.",
  "DOMAIN.md": "Business reasons. Domain terms.",
  "DEVIATIONS.md": "Where this project differs from the shared standards.",
};

// where the project keeps its files; a change is applied by Apply, which moves them
const storageDirty = () => !!S.storage && S.storage !== S.data.project.storage;
function storageBlock() {
  const p = S.data.project;
  const pick = h("select", { "aria-label": "Where the project files live", onchange: e => { S.storage = e.target.value; renderFooter(); updateSave(); } },
    h("option", { value: "local" }, "local (in SocratexAI, this machine only)"), h("option", { value: "repo" }, "repo (inside the project, goes to git)"));
  pick.value = S.storage || p.storage;
  return subBlock("Project/storage", "📍", "Project files", "Where config and notes of this project live.", null,
    h("table", { class: "rows" }, h("tbody", {}, h("tr", {}, h("td", { class: "name", title: tip("📦 Where the project keeps its files.", ["local: inside SocratexAI, outside git", "repo: inside the project, can reach git"]) }, "📦 Storage"), h("td", {}, pick),
      h("td", { class: "tok" }, "moved on Apply")))));
}
function localBlock() {
  const shown = new Set(S.data.items.filter(i => i.kind === "rule").map(i => i.note_target || i.id));
  const orphans = Object.entries(S.data.overrides || {}).filter(([id]) => !shown.has(id))
    .map(([id, o]) => ({ name: "override: " + id, detail: o.text, key: "" }));
  const rows = [...S.data.local, ...orphans].map(c => h("tr", {}, h("td", { class: "name" }, iconed(c.name, "🔀")), h("td", {}, c.detail),
    h("td", {}, c.key ? h("button", { type: "button", title: "📂 Open the file.", "aria-label": "Open " + c.name, onclick: () => openRowFile(c.key) }, "📂") : null)));
  return subBlock("Project/changes", "🔀", "Other local changes", "Changes that are not a switch or a note.", null,
    rows.length ? h("table", { class: "rows" }, h("tbody", {}, rows)) : h("div", { class: "note" }, "None."));
}
async function moveStorage() {
  try {
    const plan = await api("/api/storage/plan", { to: S.storage });
    const body = h("div", {}, h("pre", { class: "mono", style: "white-space:pre-wrap;max-height:50vh;overflow:auto" }, plan.lines.slice(0, -1).join("\n")),
      h("div", { class: "sub" }, "Files are copied, checked, then removed from the old place." + (S.storage === "repo" ? " In the repo they can reach git." : "")));
    if (!await confirmDialog("Move the project files?", body, "Move")) return false;
    const r = await api("/api/storage/apply", { to: S.storage, plan_id: plan.id });
    S.data.project.storage = S.storage; S.storage = null; S.notice = { kind: "ok", text: r.message };
    renderFooter(); updateSave(); renderBanners();
    return true;
  } catch (e) { S.serverErrors = [e.message, ...(e.details || [])]; renderBanners(); return false; }
}

// `key` (a file or folder the server can open) adds the 📂 button
const infoLine = (name, value, tip, key) => h("tr", {}, h("td", { class: "name", title: tip || "" }, name), h("td", { class: "mono" }, value),
  h("td", { class: "open" }, key ? openButton(key, String(name.textContent ?? name)) : null));
// in the Project section: the files SocratexAI looks for that no rule row already shows (general ones, and any that is missing)
function detectedBlock() {
  const shown = new Set(S.data.items.filter(r => r.kind === "rule" || r.kind === "file").map(r => String(r.source || "").split("/").pop()));
  const rows = S.data.info.files.filter(f => !f.found || !shown.has(f.file.split("/").pop())).map(f => {
    const name = f.file.split("/").pop(), [short, ...items] = (FILE_ABOUT[name] || f.why).split(". ").map(x => x.replace(/\.$/, ""));
    const hover = tip(`📄 ${short}.`, items.length ? items : [short], f.found ? "✓ Found." : "✗ Not found. Skipped.");
    return infoLine((f.found ? "✓ " : "✗ ") + name, h("span", { title: hover }, f.file), hover, f.found ? "detected:" + f.file : "");
  });
  return subBlock("Project/files", "🔎", "Files", "🔎 Files SocratexAI looks for.\n📜 Files that are rules show in the sections above.", null,
    rows.length ? h("table", { class: "rows" }, h("tbody", {}, rows)) : h("div", { class: "note" }, "Everything it looks for is a rule above."));
}

// read-only: what SocratexAI loads in this project and where it keeps things; two sub-blocks of the Project section
function infoBlocks() {
  const i = S.data.info, p = S.data.project;
  const count = (scope, level) => S.data.items.filter(r => r.kind === "rule" && r.scope === scope && levelOf(r) === level).length;
  const table = (key, icon, title, rows) => subBlock("Project/" + key, icon, title, "", null, h("table", { class: "rows" }, h("tbody", {}, rows)));
  const line = infoLine;
  return [
    table("loaded", "📌", "Loaded", [["global", "🌐 All projects"], ["project", "📁 This project"]].map(([scope, name]) =>
      line(name, `${count(scope, "always")} rules at start, ${count(scope, "on-demand")} on request, ${count(scope, "off")} off`))),
    table("places", "📍", "Places", [
      ...i.places.map(x => line(iconed(x.name, "📍"), x.path, "", "place:" + x.name)),
      line("📏 Project size", i.size_gb == null ? "counting\u2026" : i.size_gb.toFixed(2) + " GB", tip("📦 Size of the project folder.", ["everything in the folder", "smallest shown: 0.01 GB"])),
      line("🔗 CLAUDE.local.md link", p.link, tip("📎 Link that loads the project rules.", ["without it the session start hook loads the compiled text"])),
      line("🌿 Git repository", i.git ? "yes" : "no"),
      i.group ? line("🏢 Group", i.group) : null,
      ...(S.data.visual.error ? [] : S.data.visual.rows.filter(r => !r.toggle).map(r => line(iconed(r.title, "🎛️"), r.value != null ? String(r.value) : "not set", tip("🎛️ " + r.description, r.covers))))])];
}

function visualBody() {
  const v = S.data.visual;
  if (v.error) return h("div", { class: "banner bad" }, "Visual: " + v.error);
  const out = [h("table", {}, h("tbody", {}, v.rows.filter(r => r.toggle).map(visualRow)))];
  if (V.error) out.push(h("div", { class: "banner bad", role: "alert" }, V.error));
  if (V.result) out.push(h("div", { class: "banner ok", role: "status" }, h("b", {}, V.result.message),
    h("ul", {}, V.result.lines.map(l => h("li", {}, l))), V.result.backup ? h("div", { class: "sub" }, "Backup: " + V.result.backup) : null));
  if (V.plan) {
    const p = V.plan;
    out.push(h("div", { class: "banner warn", role: "status" }, h("b", {}, "Changes to write (nothing is written until you confirm):"),
      h("ul", {}, p.lines.map(l => h("li", {}, l))),
      Object.keys(p.config_changes).length ? h("div", { class: "sub" }, "Config (local override layer): visual " + JSON.stringify(p.config_changes)) : null,
      h("div", { class: "sub" }, "A backup of the agent config is made first. " + p.restart),
      h("div", { style: "margin-top:8px;display:flex;gap:8px" },
        h("button", { class: "primary", type: "button", disabled: V.busy, onclick: confirmVisual }, "Confirm and write"),
        h("button", { type: "button", onclick: () => { V.plan = null; renderVisual(); } }, "Cancel"))));
  } else {
    out.push(h("div", { style: "padding:6px 14px 12px" }, h("button", { type: "button", class: "primary", disabled: V.busy || !(visualDirty() || visualMismatch()),
      title: V.busy ? "⏳ Working..." : (visualDirty() || visualMismatch()) ? "" : "✓ Nothing changed.\n📋 Nothing to review.",
      onclick: reviewVisual }, "Review changes")));
  }
  return out;
}

function visualSection() {
  const v = S.data.visual;
  const on = v.rows.filter(r => r.toggle && r.state === "on").length, all = v.rows.filter(r => r.toggle).length;
  return det("Visual", false, h("summary", {}, h("span", { class: "title" }, "👁️ Visual"), h("span", { class: "grow" }),
    h("span", { class: "chip onoff", title: "🔢 Switched on and off now." }, tick(), ` ${on}  `, cross(), ` ${all - on}`), visualMismatch() ? h("span", { class: "chip warn" }, "changed") : null),
    h("div", { id: "visual-body" }, visualBody()));
}
function renderVisual() { const box = document.getElementById("visual-body"); if (box) box.replaceChildren(...[visualBody()].flat()); renderFooter(); updateSave(); decorate(); }

async function reviewVisual() {
  V.busy = true; V.error = null; V.result = null;
  try { V.plan = await api("/api/visual/plan", { visual: V.choice }); } catch (e) { V.plan = null; V.error = [e.message, ...(e.details || [])].join(" "); }
  V.busy = false; renderVisual();
}
async function confirmVisual() {
  V.busy = true; renderVisual();
  try {
    V.result = await api("/api/visual/apply", { visual: V.choice, plan_id: V.plan.id });
    S.data.visual = V.result.state; loadVisual(); V.plan = null;
  } catch (e) { V.error = [e.message, ...(e.details || [])].join(" "); }
  V.busy = false; render();
}
