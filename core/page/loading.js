
// ---------- loading: what is known now, then what the files say, then the slow parts ----------
function showName() {
  const name = DEFAULTS() ? "SocratexAI defaults" : S.project || S.data?.project.key || LAUNCH;
  document.getElementById("project").replaceChildren(S.busy ? busyLabel(name) : name);
}
function spin(by) { S.busy += by; showName(); }          // the spinner runs until nothing more is coming
// a redraw keeps open sections (OPEN), the draft (S, O, V) and the scroll position
function paint() {
  const typing = document.activeElement;
  if (typing?.matches("#main input[type=text]")) typing.blur();             // blur hands the typed text to the draft first
  const x = scrollX, y = scrollY;
  render(); scrollTo(x, y);
}
function applyDetails(data) {
  const found = S.details.get(data.project.key);
  if (!found) return;
  if (data.info.files) data.info.size_gb = found.size_gb;
  for (const r of data.options.rows) if (r.kind === "extension" && found.tools[r.id]) r.tool = found.tools[r.id];
}
async function readDetails() {
  const seq = S.seq;
  spin(1);
  try {
    const found = await api("/api/details");
    if (seq !== S.seq || same(S.details.get(found.project), found)) return;
    S.details.set(found.project, found);
    applyDetails(S.data); remember(S.data); paint();
  } catch (e) { if (seq === S.seq) { S.serverErrors = [e.message]; renderBanners(); } }
  finally { spin(-1); }
}
// draws the project S.project names; an answer for a project picked before it is dropped
async function showProject() {
  const seq = ++S.seq, cached = recall(S.project || LAUNCH);
  clearTimeout(previewTimer); previewSeq++; S.previewing = false; S.cmp = null;
  O.tools = {}; O.result = null; V.result = null; S.storage = null;
  if (cached) { S.stale = true; load(cached); paint(); }
  setLoading(!cached);                                    // nothing remembered: the old project stays on screen, unusable
  spin(1);
  try {
    const data = await api("/api/state");
    if (seq !== S.seq) return;
    S.stale = false; load(data); paint(); setLoading(false);
    readDetails();
  } catch (e) {
    if (seq !== S.seq) return;
    setLoading(false);
    throw e;
  } finally { spin(-1); }
}
// remembered data can be browsed, not changed: its values and file hashes are not verified yet
function lockStale() {
  document.getElementById("reload").disabled = S.stale;
  document.getElementById("set").disabled = S.stale || readOnly();
  if (!S.stale) return;
  for (const el of document.querySelectorAll("#main :is(input, select, textarea, button), #tabinfo button, #tabinfo select:not(.projects)"))
    if (!el.closest("h2.scope")) el.disabled = true;
}
