
// ---------- search, "only changed" and calm colours (works on the drawn page) ----------
const FILTER = { text: "", changed: false };
const filtering = () => !!FILTER.text || FILTER.changed;
// ---------- row buttons: open the file, leave a comment, see local notes ----------
const FILE_KINDS = ["rule", "file", "action", "hook", "extension", "profile", "pack", "docs"];
const comments = () => (S.data && S.data.comments ? S.data.comments.items : {});
const commentCount = () => Object.keys(comments()).length;
function rowNotes() {
  const map = new Map();
  for (const r of S.data.items) if (r.notes && r.notes.length) map.set(`${r.kind}:${r.scope}/${r.id}`, r.notes);
  for (const a of S.data.actions.all || []) if (a.notes && a.notes.length) map.set("action:" + a.id, a.notes);
  return map;
}
function rowLabel(row) {
  const path = [];
  for (let d = row.closest("details"); d; d = d.parentElement.closest("details")) {
    const t = d.querySelector(":scope > summary .title");
    if (t) path.unshift(t.textContent.trim());
  }
  const name = row.querySelector(".id") || row.querySelector("td:not(.check)");
  return [...path, name ? name.textContent.trim() : row.dataset.key].join(" \u203a ");
}
// the 📂 button of a row, a table line or a control: the server opens the file or folder behind the key
const OPEN_TIP = "📂 Open.\n📄 The file in its app.\n📁 The folder it is in.";
const openButton = (key, label, cls = "openbtn") => h("button", { type: "button", class: cls, title: OPEN_TIP, "aria-label": "Open " + label,
  onclick: e => openMenu(e.currentTarget, key) }, "📂");
async function openRowFile(key, mode = "file") {
  try { await api("/api/open", { key, mode }); } catch (e) { S.serverErrors = [e.message]; renderBanners(); }
}
// every folder icon asks first: the file or its directory
function openMenu(anchor, key) {
  document.querySelector(".openmenu")?.remove();
  const close = () => { menu.remove(); document.removeEventListener("click", close, true); };
  const pick = mode => () => { close(); openRowFile(key, mode); };
  const menu = h("div", { class: "openmenu", role: "menu" },
    h("button", { type: "button", role: "menuitem", onclick: pick("file") }, "📄 File"),
    h("button", { type: "button", role: "menuitem", onclick: pick("folder") }, "📁 Directory"));
  const box = anchor.getBoundingClientRect();
  menu.style.top = box.bottom + window.scrollY + 2 + "px"; menu.style.left = Math.max(4, box.right + window.scrollX - 110) + "px";
  document.body.append(menu);
  setTimeout(() => document.addEventListener("click", close, true), 0);
}
// rule id behind a rule row key, and its override note
const noteTarget = key => {
  const r = key.startsWith("rule:") && S.data.items.find(i => `rule:${i.scope}/${i.id}` === key);
  return r ? r.note_target || r.id : "";
};
const overrideOf = key => (S.data.overrides || {})[noteTarget(key)] || null;
// one dialog for both kinds of note: a request to do later, or (rules only) a rule of this project that works at once
function commentDialog(key, label) {
  const old = comments()[key], over = overrideOf(key), target = noteTarget(key);
  const row = target && S.data.items.find(i => `rule:${i.scope}/${i.id}` === key);
  const canReplace = !!row && row.scope !== "global" && !row.per_project && !row.required;
  const area = h("textarea", { rows: 6, maxLength: 4000, "aria-label": "Note" });
  const replace = h("input", { type: "checkbox", checked: !!over && over.mode === "replace", disabled: !canReplace });
  const replaceLine = h("label", { title: canReplace ? "🔁 The shared text is dropped here." : "🌐 A global or required rule can only be added to." },
    replace, " Replace the rule instead of adding to it");
  const error = h("div", { class: "errmsg", role: "alert" }), hint = h("div", { class: "sub" });
  const kind = h("select", { "aria-label": "Kind of note", onchange: () => show() },
    h("option", { value: "request" }, "Request for the AI (do it later)"), h("option", { value: "rule" }, "Rule for this project (works at once)"));
  kind.value = over && !old ? "rule" : "request";
  const saveBtn = h("button", { type: "button", class: "primary", onclick: () => save(area.value) }, "Save");
  const delBtn = h("button", { type: "button", onclick: () => save("") }, "Delete");
  const show = () => {
    const rule = kind.value === "rule", now = rule ? over : old, locked = rule && !!over && !over.editable;
    area.value = now ? now.text : "";
    area.placeholder = rule ? "What this project does differently." : "What should the AI do with this entry?";
    area.readOnly = locked; saveBtn.disabled = locked; delBtn.hidden = !now || locked; replaceLine.hidden = !rule;
    hint.textContent = !rule ? "Listed on Apply." : locked ? "Written by hand in " + over.file + ". Open the file to edit." : "Kept in OVERRIDES.md. Cancel does not undo it.";
  };
  const save = async text => {
    try {
      if (kind.value === "rule") S.data.overrides = await api("/api/override", { target, mode: replace.checked && canReplace ? "replace" : "append", text });
      else S.data.comments = await api("/api/comment", { key, label, text });
      dlg.close(); decorate(); renderFooter(); updateSave();
    } catch (e) { error.textContent = e.message; }
  };
  const dlg = h("dialog", { class: "wide" }, h("h2", {}, "📝 " + label), h("div", { class: "dbody" }, target ? kind : null, area, replaceLine, hint, error),
    h("div", { class: "actions-row" }, delBtn, h("button", { type: "button", onclick: () => dlg.close() }, "Cancel"), saveBtn));
  dlg.addEventListener("close", () => dlg.remove());
  show();
  document.body.append(dlg); dlg.showModal(); area.focus();
}
// the list Apply shows first; false when the owner backs out
function reviewComments(moreToApply) {
  return new Promise(resolve => {
    let go = false;
    const note = h("div", { class: "sub", role: "status" });
    const list = h("ol", {}, Object.entries(comments()).map(([key, c]) =>
      h("li", {}, h("b", {}, c.label || key), h("div", { class: "sub mono" }, c.file || "configurator switch"), h("div", { class: "comment-text" }, c.text))));
    const copy = async () => {
      try { await navigator.clipboard.writeText(S.data.comments.prompt); note.textContent = "✓ Prompt copied."; }
      catch (e) { note.textContent = "Copy failed. Select the text below."; note.after(h("textarea", { rows: 8, readOnly: true, value: S.data.comments.prompt })); }
    };
    const task = async () => {
      try {
        const r = await api("/api/task", {});
        S.data.comments = r.comments; S.notice = { kind: "ok", text: "Task saved: " + r.file };
        go = true; dlg.close(); decorate(); renderFooter(); updateSave(); renderBanners();
      } catch (e) { note.textContent = e.message; }
    };
    const dlg = h("dialog", { class: "wide" }, h("h2", {}, "📝 Comments to apply"), h("div", { class: "dbody" }, list, note), h("div", { class: "actions-row" },
      h("button", { type: "button", onclick: () => dlg.close() }, "Cancel"),
      h("button", { type: "button", onclick: copy }, "Copy as prompt"),
      h("button", { type: "button", class: "primary", onclick: task }, "Save as task"),
      moreToApply ? h("button", { type: "button", onclick: () => { go = true; dlg.close(); } }, "Keep and continue") : null));
    dlg.addEventListener("close", () => { resolve(go); dlg.remove(); });
    document.body.append(dlg); dlg.showModal();
  });
}
// every row reads name first, switch second, like the rule rows
function placeSwitches(main) {
  for (const cell of main.querySelectorAll("tr[data-id] > td.check:first-child")) {
    const name = cell.nextElementSibling;
    if (name && name.matches("td.name")) { cell.classList.add("lvl"); name.after(cell); }
  }
}
// a click on the half that is already chosen changes nothing
document.addEventListener("click", e => {
  const box = e.target;
  if (e.detail && box.matches?.("td.check input[type=checkbox]") && (e.offsetX < box.offsetWidth / 2) !== box.checked) e.preventDefault();   // checked is already flipped here
}, true);
function rowButtons(main) {
  placeSwitches(main);
  for (const el of main.querySelectorAll(".notes-cell, .notes-count")) el.remove();
  const notes = rowNotes(), mine = comments();
  for (const table of main.querySelectorAll("table")) {
    if (!table.querySelector("tr[data-key]")) continue;
    for (const row of table.querySelectorAll("tr")) {
      if (row.parentElement.tagName === "THEAD") { row.append(h("th", { class: "notes-cell" })); continue; }
      const key = row.dataset.key;
      const over = key ? overrideOf(key) : null;
      row.classList.toggle("commented", !!(key && (mine[key] || over)));
      const anchor = row.querySelector(":scope > td.notes-anchor") || row.querySelector(":scope > td.lvl") || row.querySelector(":scope > td.name");   // null: a flow table, buttons go last
      const place = cell => anchor ? anchor.after(cell) : row.append(cell);
      if (!key) { place(h("td", { class: "notes-cell" })); continue; }
      const info = notes.get(key), kind = key.split(":")[0], differ = cmpNotesDiffer(key);
      place(h("td", { class: "notes-cell" },
        info ? h("span", { class: "info-mark", tabIndex: 0, title: "ℹ️ " + info.join("\n") }, "ℹ️") : null,
        DEFAULTS() ? null : h("button", { type: "button", class: "rowbtn comment" + (mine[key] ? " has" : over ? " has rule" : "") + (differ ? " has differs" : ""), "aria-label": "Comment on " + key,
          title: [mine[key] ? "📝 " + mine[key].text : "", over ? (over.mode === "replace" ? "🔁 Replaced here: " : "➕ Added here: ") + over.text : ""]
            .filter(Boolean).join("\n") || "📝 Add a note.\n🤖 A request or a rule of this project.", onclick: () => differ ? notesBeside(key, rowLabel(row)) : commentDialog(key, rowLabel(row)) }, "📝"),
        FILE_KINDS.includes(kind) ? openButton(key, "file of " + key, "rowbtn") : h("span", { class: "rowbtn blank" })));
    }
  }
  for (const d of main.querySelectorAll("details")) {
    const n = d.querySelectorAll("tr.commented").length, summary = d.querySelector(":scope > summary");
    if (n && summary) summary.append(h("span", { class: "chip notes-count", title: "📝 Comments inside." }, "📝 " + n));
  }
}

// the item keys a drawn row stands for; the first is the row's own
function rowKeys(tr) {
  const [kind, rest] = splitKey(tr.dataset.key || ":");
  if (kind === "rule" || kind === "file") {
    const r = S.data.items.find(i => i.id === tr.dataset.id && `${i.kind}:${i.scope}/${i.id}` === tr.dataset.key);
    return !r || r.scope === "global" ? [] : ["rule:" + r.id, "level-group:" + r.group, "level-layer:" + r.layer];
  }
  if (kind === "extension") return ["ext:" + rest];
  if (kind === "profile") return ["profile:" + rest, "variant:" + rest];
  if (kind === "hook" || kind === "action") return [kind + ":" + rest];
  if (kind === "flow") return rest === "small-tasks" ? ["flow:small_tasks"] : rest === "doc-channels" ? ["flow:doc_channels"]
    : ["flow:files." + rest.slice("file/".length)];
  return [];
}
function sourceName(it) {
  if (layerName() === "preset") return "SocratexAI default";
  return { socratex: "SocratexAI default", preset: "preset " + nameOf(S.block.assigned), group: "the group", repo: "the project's repository config" }[it.project.from];
}
// purple bar and reset for what this layer sets, grey for what it inherits, a count on every section
function layerMarks(main) {
  for (const el of main.querySelectorAll(".ovr-count")) el.remove();
  if (!layerTab()) return;
  for (const tr of main.querySelectorAll("tr[data-key]")) {
    const keys = rowKeys(tr).filter(k => S.chain.has(k));
    const first = keys.length && S.chain.get(keys[0]);
    if (!first || !layerOf(first)) continue;
    // a value this layer sets but that equals the inherited one changes nothing: no purple bar, not "changed" (↺ still removes the key)
    const own = keys.filter(isOwn), inherited = !own.some(k => !same(effective(S.chain.get(k)), inheritedOf(S.chain.get(k)))), editable = canEdit(first);
    tr.classList.toggle("ovr", !inherited);
    tr.classList.toggle("inh", inherited && !socratexView());      // nothing is below the SocratexAI preset
    if (inherited) tr.removeAttribute("data-changed"); else tr.setAttribute("data-changed", "1");
    const name = tr.querySelector(".id") || tr.querySelector("td.name") || tr.querySelector("td");
    name.dataset.tip ??= name.title;
    name.title = [name.dataset.tip || "ℹ️ " + name.textContent, !inherited ? "🟣 Set in this layer."
      : socratexView() ? "📦 The SocratexAI default." : "↩️ Inherited from: " + sourceName(first) + "."].join("\n\n");
    if (!editable) for (const c of tr.querySelectorAll("input, select, .seg")) { c.disabled = true; c.title = readOnly() ? "🔒 View only.\n➕ Copy it: + new." : "🔒 Not editable."; }
    const cell = tr.querySelector(".notes-cell");
    if (cell) cell.prepend(own.length && editable ? h("button", { type: "button", class: "rowbtn reset", "aria-label": "Reset " + keys[0],
      title: "↺ Back to the inherited value." + (own.some(k => k.startsWith("level-")) ? "\n⚠️ Set for a whole group: resets it too." : ""),
      onclick: () => resetKeys(own) }, "↺") : h("span", { class: "rowbtn blank" }));
  }
  for (const d of main.querySelectorAll("details")) {
    const n = d.querySelectorAll("tr.ovr").length, summary = d.querySelector(":scope > summary");
    if (n && summary) summary.append(h("span", { class: "chip ovr-count", title: "🟣 Set in this layer." }, "✎ " + n));
  }
  if (readOnly()) for (const c of main.querySelectorAll(".level-toggle button, .seg, main input, main select")) c.disabled = true;
}

function decorate() {
  if (!S.data) return;
  const main = document.getElementById("main"), q = FILTER.text, on = filtering();
  rowButtons(main);
  sectionTips(main);
  layerMarks(main);
  compareMarks(main);
  for (const t of main.querySelectorAll(".level-toggle")) {
    if (t.closest(".docs-panel")) continue;                        // a document has no default: its level always shows in colour
    const row = t.closest("tr"), box = t.closest("summary") ? t.closest("details") : null;
    if (row || box) t.classList.toggle("quiet", box ? !box.querySelector("tr[data-changed]") : !row.hasAttribute("data-changed"));
  }
  main.classList.toggle("filtering", on);
  main.classList.toggle("changed-only", FILTER.changed);
  const matches = el => !!el && el.textContent.toLowerCase().includes(q);
  let shown = 0;
  for (const row of main.querySelectorAll("tbody tr")) {
    if (row.closest(".banner")) continue;
    let hit = !on;
    if (on) {
      const tips = [...row.querySelectorAll("td:not(.notes-cell) [title]")].map(e => e.title).join(" ");
      let inTitle = false;                      // a matching section title keeps all its rows
      for (let d = row.closest("details"); d && !inTitle; d = d.parentElement.closest("details")) inTitle = !!q && matches(d.querySelector(":scope > summary .title"));
      hit = (!q || inTitle || `${row.dataset.id || ""} ${row.textContent} ${tips}`.toLowerCase().includes(q)) && (!FILTER.changed || row.hasAttribute("data-changed"));
    }
    row.classList.toggle("filtered", !hit);
    if (hit) shown++;
  }
  for (const d of main.querySelectorAll("details")) {
    const has = !!d.querySelector("tbody tr:not(.filtered)");
    d.classList.toggle("filtered", on && !has);
    if (on && has) d.open = true;
  }
  for (const head of main.querySelectorAll("h2.scope")) {
    let any = false;
    for (let d = head.nextElementSibling; d && !d.matches("h2.scope"); d = d.nextElementSibling) any = any || !d.classList.contains("filtered");
    head.classList.toggle("filtered", !any);
    const folded = !on && head.querySelector("button").getAttribute("aria-expanded") === "false";
    for (let d = head.nextElementSibling; d && !d.matches("h2.scope"); d = d.nextElementSibling) d.classList.toggle("folded", folded);
  }
  document.getElementById("no-match").hidden = !on || shown > 0;
  lockStale();
}
function setFilter(text, onlyChanged) {
  const was = filtering();
  FILTER.text = text.trim().toLowerCase(); FILTER.changed = onlyChanged;
  if (!S.data) return;
  if (was && !filtering()) render(); else decorate();          // a redraw brings back what was open before
}
function initFilters() {
  const search = document.getElementById("search"), only = document.getElementById("only-changed");
  const apply = () => setFilter(search.value, only.checked);
  search.oninput = apply; only.onchange = apply; document.getElementById("show-all").onchange = apply;
  search.addEventListener("keydown", e => { if (e.key === "Escape") { search.value = ""; apply(); } });
  const size = () => {
    const root = document.documentElement.style, first = document.querySelector("main > details > summary");
    root.setProperty("--head-h", document.querySelector("header").offsetHeight + "px");
    if (first) root.setProperty("--sec-h", first.offsetHeight + "px");
    let rest = 0;                                                             // width the widest section row needs beside its title
    for (const row of document.querySelectorAll("main > details > summary")) {
      const title = row.querySelector(":scope > .title"), box = row.getBoundingClientRect();
      if (!title || !box.width) continue;
      const end = Math.max(...[...row.children].map(c => c.getBoundingClientRect().right));
      rest = Math.max(rest, end + scrollX - title.getBoundingClientRect().width + box.left + scrollX);
    }
    if (rest) root.setProperty("--rest", Math.ceil(rest) + 8 + "px");
    root.setProperty("--view-w", document.documentElement.clientWidth + "px");  // the header stays one screen wide when the page is wider
  };
  const watch = new ResizeObserver(size);
  watch.observe(document.querySelector("header")); watch.observe(document.documentElement);
  size();
}
