// ---------- Project > Docs: the documentation list (docs.json) ----------
// Every change is saved at once through /api/docs/*; the page sends entries and row keys, the server checks every path.
const DOCS = { scan: null, adding: false };         // scan: the pending result of a scan (entries), not saved yet

const docsEntries = () => S.data.docs.rows.map(r => ({ path: r.path, title: r.title, description: r.description, level: r.level, source: r.source }));
async function docsCall(path, body) {
  try {
    const r = await api(path, { hash: S.data.docs.hash, ...body });
    if (r.docs) S.data.docs = r.docs;
    if (r.skipped?.length) S.notice = { kind: "warn", text: "Skipped, the path is gone: " + r.skipped.join(", "), lines: [] };
    S.serverErrors = [];
    render();
    return r;
  } catch (e) {
    S.serverErrors = [e.message, ...(e.details || [])]; renderBanners();
    return null;
  }
}
const docsSave = entries => docsCall("/api/docs/save", { entries });
const docsEdit = (index, patch) => docsSave(docsEntries().map((e, n) => n === index ? { ...e, ...patch } : e));
async function docsScan() {
  try {
    const r = await api("/api/docs/scan", {});
    DOCS.scan = r.proposal.map(e => ({ ...e, pick: true }));
    S.serverErrors = r.proposal.length ? [] : ["The scan found nothing new."];
    render(); renderBanners();
  } catch (e) { S.serverErrors = [e.message]; renderBanners(); }
}
async function docsAddScan() {
  const picked = DOCS.scan.filter(e => e.pick).map(({ pick, ...e }) => e);
  if (await docsSave([...docsEntries(), ...picked])) DOCS.scan = null, render();
}

const docsText = (value, label, size, onchange) => h("input", { type: "text", value, size, "aria-label": label, onchange: e => onchange(e.target.value.trim()) });
const docsLevel = (value, label, pick) => {
  const el = h("select", { class: "level", "aria-label": label, onchange: e => pick(e.target.value) }, ["on-demand", "off"].map(v => h("option", { value: v }, v)));
  el.value = value; return el;
};
const DOCS_STATUS = { missing: "⚠️ missing", empty: "0 files", unchecked: "" };
function docsRow(r, index) {
  return h("tr", { "data-key": r.key, class: r.level === "off" ? "off" : "" },
    h("td", { class: "name" }, h("div", {}, docsText(r.title, "Title of " + r.path, 28, v => docsEdit(index, { title: v }))),
      h("div", { class: "mono sub" }, r.path, r.glob ? ` (${r.count} files)` : "", r.status in DOCS_STATUS && DOCS_STATUS[r.status] ? h("span", { class: "tag warn" }, DOCS_STATUS[r.status]) : null,
        h("span", { class: "tag" }, r.source))),
    h("td", { class: "lvl" }, docsLevel(r.level, "Level of " + r.path, v => docsEdit(index, { level: v }))),
    h("td", { class: "docs-text" }, docsText(r.description, "Description of " + r.path, 46, v => docsEdit(index, { description: v }))),
    h("td", {}, h("button", { type: "button", "aria-label": "Remove " + r.path, title: "🗑️ Remove it from the list (the file stays).",
      onclick: () => docsSave(docsEntries().filter((_, n) => n !== index)) }, "Remove")));
}
function docsPicks(list, columns, buttons) {
  return h("div", {}, h("table", { class: "rows" }, h("tbody", {}, list.map(e => h("tr", {},
    h("td", {}, h("input", { type: "checkbox", checked: e.pick, "aria-label": "Take " + e.path, onchange: ev => { e.pick = ev.target.checked; } })),
    columns(e).map(c => h("td", {}, c))))), h("div", { class: "docs-buttons" }, buttons)));
}
function docsScanBlock() {
  if (!DOCS.scan?.length) return null;
  return h("div", { class: "docs-pending" }, h("div", { class: "kind-title" }, `🔎 Scan result: ${DOCS.scan.length} new (nothing is saved until you add them)`),
    docsPicks(DOCS.scan, e => [e.title, h("span", { class: "mono" }, e.path)], [
      h("button", { type: "button", onclick: docsAddScan }, "Add selected"),
      h("button", { type: "button", onclick: () => { DOCS.scan = null; render(); } }, "Dismiss")]));
}
function docsProposalBlock() {
  const list = (S.data.docs.proposal || []).filter(e => e.status === "new");
  const D = S.data.docs;
  if (D.proposal_error) return h("div", { class: "banner bad" }, D.proposal_error);
  if (!list.length) return null;
  const rows = list.map(e => ({ ...e, pick: DOCS.ai?.[e.path] ?? true }));
  const picked = () => rows.filter(e => e.pick).map(e => e.path);
  return h("div", { class: "docs-pending" }, h("div", { class: "kind-title" }, `🤖 Proposed by the agent (${D.proposal_file}): ${list.length} waiting for your yes`),
    docsPicks(rows, e => [e.title, h("span", { class: "mono" }, e.path), e.description, e.reason ? "💡 " + e.reason : "", e.exists ? "" : "⚠️ path is gone"], [
      h("button", { type: "button", onclick: () => docsCall("/api/docs/proposal", { action: "approve", paths: picked() }) }, "Approve selected"),
      h("button", { type: "button", onclick: () => docsCall("/api/docs/proposal", { action: "dismiss", paths: picked() }) }, "Dismiss selected")]));
}
function docsAddForm() {
  if (!DOCS.adding) return null;
  const path = h("input", { type: "text", size: 30, placeholder: "docs/guide.md or docs/**/*.md", "aria-label": "Path of the document" });
  const title = h("input", { type: "text", size: 24, placeholder: "title", "aria-label": "Title" });
  const description = h("input", { type: "text", size: 40, placeholder: "what it is for", "aria-label": "Description" });
  return h("div", { class: "docs-pending" }, path, title, description, h("button", { type: "button", onclick: async () => {
    if (await docsSave([...docsEntries(), { path: path.value.trim(), title: title.value.trim() || path.value.trim(), description: description.value.trim(), level: "on-demand", source: "manual" }])) DOCS.adding = false, render();
  } }, "Add"), h("button", { type: "button", onclick: () => { DOCS.adding = false; render(); } }, "Cancel"));
}
function docsPanel() {
  const D = S.data.docs;
  if (!D) return null;
  const toolbar = h("div", { class: "docs-buttons" },
    h("button", { type: "button", onclick: docsScan, title: "🔎 Look for README, CLAUDE.md and the Markdown files of docs/, doc/, wiki/.\n✋ Nothing is saved before you add." }, "Scan"),
    h("button", { type: "button", onclick: () => { DOCS.adding = true; render(); } }, "Add"),
    h("span", { class: "sub", title: "🤖 Ask the agent in a session of this project: it writes " + D.proposal_file + " and this page lists the entries for your approval." },
      "Detect with AI: run ", h("code", {}, "/sox docs-detect"), " in a session of this project, then reload."));
  return h("div", { class: "flow-panel docs-panel" }, h("div", { class: "kind-title" }, `🗂️ Documentation list (${D.file})`),
    D.error ? h("div", { class: "banner bad" }, h("b", {}, "The list cannot be read: "), D.error, " Nothing is overwritten; fix the file by hand.") : null,
    D.exists ? null : h("div", { class: "note" }, "No documentation list yet."),
    D.error ? null : toolbar, docsScanBlock(), docsProposalBlock(), D.error ? null : docsAddForm(),
    D.rows.length ? h("table", { class: "rows" }, h("tbody", {}, D.rows.map((r, n) => D.error ? h("tr", {}, h("td", {}, r.title), h("td", { class: "mono" }, r.path), h("td", {}, r.level)) : docsRow(r, n)))) : null);
}
