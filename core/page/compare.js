// ---------- compare: the PRESET and PROJECT tabs against another preset or project ----------
// S.cmp = {kind, target, name, values, comments, overrides} while compare mode is on, else null. The mode only reads: a row that differs
// gets the other value and a button that takes it into the draft like any edit, so Apply writes it. "changed" then means "differs from
// the other one". Notes (the 📝 of a row) exist per project only: a project compare marks rows whose notes differ and opens both side by side.
const cmpKind = () => S.tab === "preset" ? "preset" : "project";
const cmpKeyOf = keys => keys.find(k => !k.startsWith("level-") && k !== "rules-choice" && S.chain.has(k)) || "";
const cmpShow = v => v === true ? "on" : v === false ? "off" : v === "" || v === undefined || v === null ? "—"
  : typeof v === "string" ? v : JSON.stringify(v).slice(0, 40);
// the value on screen for an item key; undefined when the other side does not know the key
function cmpDiffers(key) {
  const it = S.chain.get(key);
  return !!it && layerOf(it) && key in S.cmp.values && !same(effective(it), S.cmp.values[key]);
}
function cmpNotes(key) {                          // {mine, theirs}: each [request text, rule note], for one row
  const target = noteTarget(key), mine = comments()[key]?.text || "", over = overrideOf(key), theirOver = S.cmp.overrides[target];
  return { mine: [mine, over ? over.text : "", over?.mode || ""], theirs: [S.cmp.comments[key] || "", theirOver ? theirOver.text : "", theirOver?.mode || ""] };
}
const cmpNotesDiffer = key => {
  if (!S.cmp || S.cmp.kind !== "project" || !key) return false;
  const n = cmpNotes(key);
  return !same(n.mine, n.theirs);
};
function cmpSide(title, [request, rule, mode], other) {
  const part = (label, text, theirs) => h("div", { class: "cmp-note" + (text !== theirs ? " differs" : "") }, h("div", { class: "sub" }, label),
    text ? h("pre", {}, text) : h("div", { class: "sub" }, "— none —"));
  return h("div", { class: "cmp-col" }, h("h3", {}, title),
    part("📝 Request for the AI", request, other[0]),
    part(mode === "replace" ? "🔁 Rule of the project (replaces)" : "➕ Rule of the project", rule, other[1]));
}
// the two notes of a row in two columns; no merge, no diff marks beyond a coloured edge
function notesBeside(key, label) {
  const n = cmpNotes(key);
  const dlg = h("dialog", { class: "wide cmp-dialog" }, h("h2", {}, "📝 " + label), h("div", { class: "dbody cmp-cols" },
    cmpSide(S.data.project.key + " (this project)", n.mine, n.theirs), cmpSide(S.cmp.name, n.theirs, n.mine)),
    h("div", { class: "actions-row" }, h("button", { type: "button", onclick: () => dlg.close() }, "Close"),
      h("button", { type: "button", class: "primary", onclick: () => { dlg.close(); commentDialog(key, label); } }, "Edit my note")));
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg); dlg.showModal();
}
// ----- start and stop -----
async function startCompare(target) {
  await presetCall(async () => {
    S.cmp = await api("/api/compare", { kind: cmpKind(), target });
    render();
  });
}
function stopCompare() { S.cmp = null; render(); }
async function compareDialog() {
  const preset = cmpKind() === "preset";
  const choices = preset ? S.block.presets.filter(p => p.id !== S.view).map(p => ({ id: p.id, name: p.name, off: false }))
    : S.block.projects.filter(p => p.key !== S.data.project.key).map(p => ({ id: p.key, name: p.key, off: !p.available }));
  const pick = await new Promise(resolve => {
    const list = choices.length ? choices.map(c => h("button", { type: "button", class: "cmp-choice", disabled: c.off, onclick: () => dlg.close(c.id) },
      c.name + (c.off ? " (folder missing)" : ""))) : [h("p", { class: "note" }, preset ? "There is no other preset." : "There is no other project.")];
    const dlg = h("dialog", {}, h("h2", {}, `Compare with ${preset ? "a preset" : "a project"}`), h("div", { class: "cmp-list" }, list),
      h("div", { class: "actions-row" }, h("button", { type: "button", onclick: () => dlg.close("") }, "Cancel")));
    dlg.addEventListener("close", () => { resolve(dlg.returnValue || ""); dlg.remove(); });
    document.body.append(dlg); dlg.showModal();
  });
  if (pick) await startCompare(pick);
}
// ----- taking values -----
function cmpTake(keys) {
  for (const key of keys) {
    const it = S.chain.get(key);
    if (it && canEdit(it) && layerOf(it) && cmpDiffers(key)) edit(it, copy(S.cmp.values[key]));
  }
  sync(); changed();
}
const cmpTakeable = () => [...S.chain.keys()].filter(k => !k.startsWith("level-") && k !== "rules-choice" && cmpDiffers(k) && canEdit(S.chain.get(k)));
async function cmpTakeAll() {
  const keys = cmpTakeable();
  if (!keys.length || !await confirmDialog(`Take ${keys.length} value${keys.length === 1 ? "" : "s"} from "${S.cmp.name}"?`,
    "They become unsaved changes of this " + layerName() + ". Apply writes them; Cancel drops them.", "Take all")) return;
  cmpTake(keys);
}
// ----- the page -----
function cmpBar() {
  const bar = document.getElementById("cmpbar");
  bar.hidden = !S.cmp;
  document.getElementById("only-changed-text").textContent = "changed";
  if (!S.cmp) return bar.replaceChildren();
  const n = cmpTakeable().length;
  bar.replaceChildren(h("span", {}, "⇄ Comparing to "), h("b", {}, S.cmp.name), h("span", { class: "grow" }),
    h("button", { type: "button", disabled: !n || readOnly(), title: "⇦ Every value that differs becomes an unsaved change here.", onclick: cmpTakeAll }, "Take all differences" + (n ? ` (${n})` : "")),
    h("button", { type: "button", onclick: stopCompare, title: "✕ Back to the normal view." }, "✕ Exit"));
  document.getElementById("only-changed-text").textContent = "compared";
}
// the marks on drawn rows; runs after layerMarks, which this overrides for the "changed" filter
function compareMarks(main) {
  for (const el of main.querySelectorAll(".cmp-count, .cmp-val")) el.remove();
  for (const tr of main.querySelectorAll("tr.cmp-diff")) tr.classList.remove("cmp-diff");
  if (!S.cmp) return;
  for (const tr of main.querySelectorAll("tr[data-key]")) {
    const keys = rowKeys(tr).filter(k => S.chain.has(k)), key = cmpKeyOf(keys), notes = cmpNotesDiffer(tr.dataset.key);
    const diff = !!key && cmpDiffers(key);
    tr.classList.toggle("cmp-diff", diff || notes);
    if (diff || notes) tr.setAttribute("data-changed", "1"); else tr.removeAttribute("data-changed");
    if (!diff) continue;
    const it = S.chain.get(key);
    const take = canEdit(it) && !readOnly();
    const val = h("span", { class: "cmp-val", title: `⇄ In "${S.cmp.name}": ${cmpShow(S.cmp.values[key])}\nHere: ${cmpShow(effective(it))}` }, cmpShow(S.cmp.values[key]),
      h("button", { type: "button", class: "cmp-take", disabled: !take, "aria-label": "Take the value of " + key,
        title: take ? "⇦ Take this value here (an unsaved change)." : "🔒 Not editable here.", onclick: () => cmpTake([key]) }, "⇦"));
    (tr.querySelector("td.name") || tr.querySelector("td")).append(val);
  }
  for (const d of main.querySelectorAll("details")) {
    const n = d.querySelectorAll("tr.cmp-diff").length, summary = d.querySelector(":scope > summary");
    if (n && summary) summary.append(h("span", { class: "chip cmp-count", title: "⇄ Differs from " + S.cmp.name + "." }, "⇄ " + n));
  }
}
