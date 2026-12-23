
// ---------- layers: the PRESET and PROJECT tabs ----------
// A tab shows one layer of the chain SocratexAI -> preset -> group -> project. The draft holds what Apply will write in that layer:
// `set` values and `reset` keys. The rows are drawn from the same model as before (S.load, S.actions, O, S.flowDraft), which sync()
// fills with the values of the layer on screen; collect() reads the user's edits back from it. GLOBAL keeps its own draft (S.gload).
const copy = v => v === undefined ? undefined : JSON.parse(JSON.stringify(v));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const CHAIN = () => !DEFAULTS();
const layerTab = () => CHAIN() && S.tab !== "global";
const layerName = () => S.tab === "preset" ? "preset" : "project";
const layerOf = it => it[layerName()];                       // null: the preset tab cannot set this item
const inheritedOf = it => layerName() === "preset" ? it.socratex : it.project.inherited;
const draftSize = () => Object.keys(S.draft.set).length + S.draft.reset.size;
const effective = it => it.key in S.draft.set ? S.draft.set[it.key] : S.draft.reset.has(it.key) ? inheritedOf(it) : layerOf(it).value;
const isOwn = key => { const it = S.chain.get(key); return !!it && !!layerOf(it) && (key in S.draft.set || (!S.draft.reset.has(key) && layerOf(it).own)); };
const socratexView = () => S.tab === "preset" && S.view === "socratex";       // the shipped SocratexAI defaults on screen
const readOnly = () => socratexView() && !S.block.socratex_editable;
const canEdit = it => it.editable && (!socratexView() || (S.block.socratex_editable && it.manifest));
const nameOf = id => S.block.presets.find(p => p.id === id)?.name || id;
function setBlock(block) { S.block = block; S.view = block.view; S.chain = new Map(block.items.map(i => [i.key, i])); }
function splitKey(key) { const at = key.indexOf(":"); return [key.slice(0, at), key.slice(at + 1)]; }

function sync() {
  if (!CHAIN()) return;
  const d = S.data;
  S.load = { layers: { ...d.load.layers }, groups: { ...d.load.groups }, ids: { ...d.load.ids } };
  S.actions = new Set(d.actions.enabled);
  loadOptionValues();
  S.flowDraft = copy(d.flow);
  for (const it of S.chain.values()) {
    const [kind, name] = splitKey(it.key), here = layerOf(it) ? (it.editable || socratexView() ? effective(it) : undefined) : it.editable ? it.project.value : undefined;
    if (here === undefined) continue;                        // a locked item keeps what the page loaded
    if (kind === "rule") S.load.ids[name] = here;
    else if (kind === "action") here ? S.actions.add(name) : S.actions.delete(name);
    else if (kind === "ext" || kind === "profile") { const d = O.draft[kind === "ext" ? "extensions" : "profiles"]; if (d) here ? d.enabled.add(name) : d.enabled.delete(name); }
    else if (kind === "hook") { if (name in O.hooks) O.hooks[name] = here; }
    else if (kind === "variant") { if (name in O.variants) O.variants[name] = here; }
    else if (kind === "flow" && S.flowDraft && !S.flowDraft.error) {
      if (name.startsWith("files.")) S.flowDraft.files[name.slice(6)] = copy(here);
      else if (name === "channels") S.flowDraft.channels = copy(here);
      else S.flowDraft.settings[name] = here;
    }
  }
}
function modelValue(key) {
  const [kind, name] = splitKey(key);
  if (kind === "rule") return S.load.ids[name];
  if (kind === "action") return S.actions.has(name);
  if (kind === "ext" || kind === "profile") return O.draft[kind === "ext" ? "extensions" : "profiles"]?.enabled.has(name);
  if (kind === "hook") return O.hooks[name];
  if (kind === "variant") return O.variants[name];
  if (kind !== "flow" || !S.flowDraft || S.flowDraft.error) return undefined;
  return name.startsWith("files.") ? S.flowDraft.files[name.slice(6)] : name === "channels" ? S.flowDraft.channels : S.flowDraft.settings[name];
}
function edit(it, value) {
  S.draft.reset.delete(it.key);
  if (same(value, layerOf(it).value)) delete S.draft.set[it.key]; else S.draft.set[it.key] = copy(value);
}
function collect() {                                          // true when the model holds an edit the draft does not have yet
  let found = false;
  for (const it of S.chain.values()) {
    if (!canEdit(it) || !layerOf(it) || it.key.startsWith("level-") || it.key === "rules-choice") continue;
    const now = modelValue(it.key);
    if (now === undefined || same(now, effective(it))) continue;
    edit(it, now); found = true;
  }
  return found;
}
function resetKeys(keys) {
  for (const key of keys) {
    delete S.draft.set[key];
    if (S.chain.get(key)?.[layerName()]?.own) S.draft.reset.add(key);
  }
  sync(); changed();
}
