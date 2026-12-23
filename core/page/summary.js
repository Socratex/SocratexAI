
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
