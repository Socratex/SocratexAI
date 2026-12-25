
// ---------- what is always loaded, biggest first ----------
function renderCosts() {
  const box = document.getElementById("costs");
  const at = box.querySelector(".scroll")?.scrollTop || 0;
  box.hidden = !S.costOpen;
  if (!S.costOpen) return box.replaceChildren();
  const pv = S.preview?.ok ? S.preview : null, norm = S.data.norm;
  const part = (label, key) => {
    const size = pv?.[key + "_tokens"], limit = norm && tok(norm[key + "_chars"]), over = limit && size > limit;
    return h("span", { class: "chip" + (over ? " bad" : "") }, `${label}: ~${size === undefined ? "?" : fmt(size)}`
      + (limit ? ` / ${fmt(limit)}` : "") + " tok" + (over ? ` \u26A0 ${fmt(size - limit)} over` : ""));
  };
  const rows = S.data.items.filter(r => r.inline && levelNow(r) === "always").sort((a, b) => b.tokens - a.tokens).map(r => h("tr", {},
    h("td", { title: r.scope === "global" ? "🌐 Set on the GLOBAL tab, for every project." : "📁 Set per project." }, r.scope === "global" ? "🌐" : "📁"),
    h("td", { class: "name" }, h("button", { type: "button", class: "link", title: "🔎 Show the row on the page.", onclick: () => showRow(r) },
      r.kind === "rule" ? ruleName(r) : fileTitle(r))),
    h("td", { class: "tok" }, `~${fmt(r.tokens)} tok`),
    h("td", { class: "lvl" }, !levelLocked(r) && writable(r) ? levelSelect(levelOf(r), `Load level of ${r.id}`, false,
      v => setLevel([r], "ids", r.id, r.switch && v === "always" && r.default_level !== "off" ? r.default_level : v), false, r.switch)
      : h("span", { title: r.scope === "global" && !levelLocked(r) ? "🌐 Change it on the GLOBAL tab." : "🔒 Cannot be changed here." }, "🔒"))));
  box.replaceChildren(h("div", { class: "parts" }, part("🌐 global", "global"), part("📁 project", "project"),
    h("span", { class: "note" }, "💡 To shrink: switch a big row to ↯ (read only when needed).")),
    h("div", { class: "scroll" }, h("table", {}, h("tbody", {}, rows))));
  box.querySelector(".scroll").scrollTop = at;
}
function showRow(r) {
  const row = document.querySelector(`#main tr[data-key="${r.kind}:${r.scope}/${r.id}"]`);
  if (!row) { S.notice = { kind: "bad", text: `This tab does not list it. Open the ${r.scope === "global" ? "GLOBAL" : "PROJECT"} tab.` }; return renderBanners(); }
  for (let d = row.closest("details"); d; d = d.parentElement.closest("details")) d.open = true;
  row.scrollIntoView({ block: "center" });
  row.classList.add("flash"); setTimeout(() => row.classList.remove("flash"), 1500);
}

// ---------- change summary (saved state vs now) ----------
function snapshot() {
  const rows = new Map(S.data.items.map(r => [r.scope + "/" + r.id, { title: (r.kind === "rule" ? ruleName(r) : fileTitle(r)) + (r.scope === "global" ? " (global)" : ""), in: isIn(r), level: levelOf(r) }]));
  return { rows, actions: new Set(S.actions), preview: S.preview };
}
function changeSummary() {
  const was = S.base, now = snapshot(), lines = [];
  for (const [id, n] of now.rows) {
    const o = was.rows.get(id); if (!o) continue;
    if (o.in !== n.in) lines.push(`${n.title}: ${n.in ? "now included" : "now left out"}`);
    else if (n.in && o.level !== n.level) lines.push(`${n.title}: ${LEVEL_LABEL[o.level]} \u2192 ${LEVEL_LABEL[n.level]}`);
  }
  if (S.gloadDirty && lines.some(l => l.includes("(global)"))) lines.push("Global rules apply to every project.");
  if (S.flowDirty) lines.push("Flow settings (small tasks, files, documentation channels) are written to the project config and its Flow files.");
  for (const id of now.actions) if (!was.actions.has(id)) lines.push(`Action ${id}: enabled`);
  for (const id of was.actions) if (!now.actions.has(id)) lines.push(`Action ${id}: disabled`);
  const o = was.preview, n = S.preview, row = (label, a, b, unit = "") => {
    const d = b - a, cls = d > 0 ? "pos" : d < 0 ? "neg" : "";
    return h("tr", {}, h("td", {}, label), h("td", {}, fmt(a) + unit), h("td", {}, fmt(b) + unit), h("td", { class: cls }, (d > 0 ? "+" : "") + fmt(d) + unit));
  };
  const table = o && o.ok && n && n.ok ? h("table", { class: "diff" }, h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", {}, "saved"), h("th", {}, "new"), h("th", {}, "change"))),
    h("tbody", {}, row("always: global (tokens)", o.global_tokens, n.global_tokens), row("always: project (tokens)", o.project_tokens, n.project_tokens),
      row("always: total (tokens)", o.total_tokens, n.total_tokens), row("on demand (tokens)", o.on_demand_tokens, n.on_demand_tokens),
      row("project part (chars)", o.project_chars, n.project_chars))) : null;
  if (layerTab()) return table;                              // a layer lists its draft keys instead
  return h("div", {}, table, lines.length ? h("ul", { class: "changes" }, lines.map(l => h("li", {}, l))) : h("p", {}, "No rule, level or action differs from the saved state."));
}
