// The edits on the 2D map (docs/PACK_EDITS.md, EarthNG.exe): the game's layers of edits
// (earthng-edits-v1, the same as the World Editor and "Edit this place" write), drawn on the map,
// drawn anew by hand (clear here, ground cover, a building, a road), the installed pack's features
// picked to change their tags or hide them, a JOSM .osc taken in, the map's changes since the pack
// (OSM update), a layer saved into the game, shared as a zip or baked into a pack.
// app.js gives map, state, call, $, el, t, saveProject. ED.edits holds the edits being changed: a
// layer of the game, or a copy of the open project's (state.edits, which a build bakes into its
// pack). The two never share one list: opening a project or clearing the area leaves a layer alone.
'use strict';

const PROJECT = '(project)';          // the entry of the layer list that stands for the project's edits
const LOCAL = ['mine', 'osm-update']; // the names every player has a layer under (edit_layers.py LOCAL)
const ED = {
  tool: 'pick',        // pick | clear | cover | building | road
  draft: [],           // the points drawn so far, [lat, lon]
  draftLayer: null,
  picked: null,        // {kind, f} a pack feature, or {edit: index}
  features: null,      // the pack's features of the last box
  featureLayer: L.layerGroup(),
  vertexLayer: L.layerGroup(),
  layers: [], packs: [],
  layerName: 'mine',   // the layer open, or PROJECT
  edits: [],
  baseline: [],        // the ids of the edits read from the layer's file: a save sends them, so the
                       // service keeps what the game wrote into the file since (edit_layers.merge)
  dirty: false,        // changed since the layer was read or saved
};
const clone = v => JSON.parse(JSON.stringify(v));
const isProject = () => ED.layerName === PROJECT;
const MAX_BOX = 0.025;                // degrees: the pack's features are read for at most ~2.5 km
const COVERS = ['meadow', 'grass', 'forest', 'park', 'paved', 'farmland', 'orchard', 'water', 'wetland', 'scrub', 'beach', 'bare_rock'];
const ROAD_CLASSES = ['residential', 'tertiary', 'secondary', 'primary', 'service', 'track', 'unclassified'];

function uuid() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
    const r = Math.random() * 16 | 0;
    return (c === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
  });
}
const r7 = v => +(+v).toFixed(7);
const color = name => getComputedStyle(document.body).getPropertyValue(name).trim() || '#2b6fe0';

// ---------------------------------------------------------------- what an edit looks like on the map
function geometryOf(e) {
  if (e.ring) return { ring: e.ring };
  if (e.area) return { ring: e.area };
  if (e.line) return { line: e.line };
  if (e.pos) return { pos: e.pos };
  if (e.target) return { pos: e.target.at };
  if (e.origin) return { pos: e.origin };
  return null;
}

function describe(e) {
  const k = e.kind || (e.target && e.target.kind) || '';
  if (e.op === 'zone' && e.clear) return t('ed.d.clear', e.clear.join(', '));
  if (e.op === 'zone') return t('ed.d.zone', e.name || e.preset || '');
  if (e.op === 'ground') return t('ed.d.ground', e.mode === 'cover' ? e.kind : e.mode);
  if (e.op === 'add') return t('ed.d.add', k, Object.entries(e.tags || {}).slice(0, 2).map(([a, b]) => `${a}=${b}`).join(' '));
  if (e.op === 'tag') return t('ed.d.tag', k, Object.entries(e.set || {}).map(([a, b]) => `${a}=${b}`).concat((e.unset || []).map(a => `-${a}`)).join(' '));
  if (e.op === 'hide') return t('ed.d.hide', k);
  if (e.op === 'shape') return t('ed.d.shape', k);
  return e.op;
}

function styleOf(e, on) {
  const c = e.op === 'zone' && e.clear ? '#d0392b' : e.op === 'hide' ? '#777' : e.op === 'ground' ? '#3a9b3a' : color('--edit');
  return { color: c, weight: on ? 4 : 2, dashArray: e.op === 'zone' ? '6 4' : null, fillOpacity: on ? .25 : .12 };
}

function drawEditsOnMap() {
  editLayer.clearLayers();
  ED.vertexLayer.clearLayers();
  ED.edits.forEach((e, i) => {
    const g = geometryOf(e);
    if (!g) return;
    const on = ED.picked && ED.picked.edit === i;
    const style = styleOf(e, on);
    const shape = g.ring ? L.polygon(g.ring, style) : g.line ? L.polyline(g.line, style)
      : L.circleMarker(g.pos, { radius: e.op === 'hide' ? 5 : 6, ...style });
    shape.bindTooltip(describe(e), { sticky: true });
    shape.on('click', ev => { if (state.mode === 'edit' && ED.tool === 'pick') { L.DomEvent.stop(ev); pickEdit(i); } });
    shape.addTo(editLayer);
    if (on && (g.ring || g.line) && (e.op === 'add' || e.op === 'zone' || e.op === 'ground' || e.op === 'shape')) drawVertices(i, g);
  });
  ED.vertexLayer.addTo(map);
  if ($('edits-count')) $('edits-count').textContent = t('edits.count', (state.edits || []).length);
  if ($('ed-count')) $('ed-count').textContent = t('ed.count', ED.edits.length, isProject() ? t('ed.project') : ED.layerName);
  renderList();
}

// app.js changed the project's edits (a project opened, the area cleared): shown when they are what is open
function projectChanged() {
  if (isProject()) { ED.edits = clone(state.edits || []); ED.picked = null; renderInspector(); }
  drawEditsOnMap();
}

// the points of a picked own edit, to drag
function drawVertices(i, g) {
  const pts = g.ring || g.line;
  pts.forEach((p, k) => {
    L.marker(p, { draggable: true, icon: L.divIcon({ className: 'ed-vertex', iconSize: [12, 12] }) })
      .on('dragend', ev => {
        const ll = ev.target.getLatLng().wrap();
        const e = ED.edits[i];
        const key = e.ring ? 'ring' : e.area ? 'area' : 'line';
        e[key] = e[key].map((q, j) => (j === k ? [r7(ll.lat), r7(ll.lng)] : q));
        changed();
      })
      .on('contextmenu', () => {
        const e = ED.edits[i];
        const key = e.ring ? 'ring' : e.area ? 'area' : 'line';
        if (e[key].length > (key === 'line' ? 2 : 3)) { e[key].splice(k, 1); changed(); }
      })
      .addTo(ED.vertexLayer);
  });
}

function changed() {
  // the project's edits are the project's at once (its Save and a build write them); a layer's wait for Save
  if (isProject()) state.edits = clone(ED.edits); else ED.dirty = true;
  drawEditsOnMap();
  renderInspector();
}

// ---------------------------------------------------------------- drawing new ones
function setTool(tool) {
  ED.tool = tool;
  ED.draft = [];
  ED.picked = null;
  document.querySelectorAll('#ed-tools button').forEach(b => b.classList.toggle('on', b.dataset.tool === tool));
  $('ed-cover-kind').hidden = tool !== 'cover';
  $('ed-road-class').hidden = tool !== 'road';
  $('ed-draft').hidden = tool === 'pick';
  $('hint').textContent = t(tool === 'pick' ? 'hint.edit' : 'ed.hint.draw');
  redrawDraft();
  renderInspector();
}

function redrawDraft() {
  ED.draftLayer?.remove();
  ED.draftLayer = null;
  if (ED.draft.length) {
    const s = { color: '#e0a02b', weight: 3, dashArray: '4 4' };
    ED.draftLayer = (ED.tool === 'road' ? L.polyline(ED.draft, s) : L.polygon(ED.draft, s)).addTo(map);
  }
  $('ed-draft-count').textContent = t('ed.points', ED.draft.length);
}

function finishDraft() {
  const ring = ED.draft.map(p => [r7(p[0]), r7(p[1])]);
  const need = ED.tool === 'road' ? 2 : 3;
  if (ring.length < need) return;
  let e;
  if (ED.tool === 'clear') {
    const kinds = [...document.querySelectorAll('#ed-clear input:checked')].map(i => i.value);
    if (!kinds.length) return alert(t('ed.clearNone'));
    e = { id: uuid(), op: 'zone', name: 'Clear', area: ring, clear: kinds };
  } else if (ED.tool === 'cover') {
    e = { id: uuid(), op: 'ground', mode: 'cover', kind: $('ed-cover-kind').value, area: ring };
  } else if (ED.tool === 'building') {
    const levels = Math.max(1, Math.min(60, parseInt($('ed-levels').value, 10) || 3));
    e = { id: uuid(), op: 'add', kind: 'buildings', tags: { building: 'yes', 'building:levels': String(levels) }, ring };
  } else if (ED.tool === 'road') {
    // a dirt track is no road to the game but a path line (osmrules.lua): written as one, or the
    // game would refuse the whole layer
    const cls = $('ed-road-class').value;
    e = { id: uuid(), op: 'add', kind: cls === 'track' ? 'lines' : 'roads', tags: { highway: cls }, line: ring };
  }
  if (!e) return;
  ED.edits.push(e);
  ED.draft = [];
  redrawDraft();
  changed();
}

function mapClick(e) {
  if (ED.tool === 'pick') return false;
  const ll = e.latlng.wrap();           // (a copy of the world east or west of the first: the same place)
  ED.draft.push([ll.lat, ll.lng]);
  redrawDraft();
  return true;
}

// ---------------------------------------------------------------- the pack's features
function viewBox() {
  const b = map.getBounds();
  return [b.getSouth(), b.getWest(), b.getNorth(), b.getEast()];
}

// the installed pack whose coverage holds the middle of the view (the choice stays the player's)
function packHere() {
  const c = map.getCenter().wrap();
  const p = ED.packs.find(p => (p.coverage || []).some(b => b[0] <= c.lng && c.lng <= b[2] && b[1] <= c.lat && c.lat <= b[3]));
  if (p && !ED.packChosen) $('ed-pack').value = p.file;
}

async function loadFeatures() {
  packHere();
  const pack = $('ed-pack').value;
  if (!pack) return alert(t('ed.noPack'));
  const box = viewBox();
  if (box[2] - box[0] > MAX_BOX || box[3] - box[1] > MAX_BOX * 1.6) return alert(t('ed.zoomIn'));
  $('ed-status').textContent = t('ed.reading');
  try {
    const got = await call('features', { pack, box: box.map(v => +v.toFixed(6)) });
    ED.features = got.features;
    ED.shown = { pack, box: box.map(v => +v.toFixed(6)) };
    drawFeatures();
    const n = Object.values(got.features).reduce((a, l) => a + l.length, 0);
    $('ed-status').textContent = t('ed.read', n);
  } catch (err) {
    $('ed-status').textContent = err.message;
  }
}

function drawFeatures() {
  ED.featureLayer.clearLayers();
  const F = ED.features || {};
  const thin = { color: '#555', weight: 1, fillOpacity: .05 };
  for (const kind of ['areas', 'buildings', 'roads', 'lines']) {
    for (const f of F[kind] || []) {
      const shape = (kind === 'buildings' || kind === 'areas') ? L.polygon(f.geo, thin)
        : L.polyline(f.geo, { ...thin, weight: kind === 'roads' ? Math.max(2, (f.width || 6) / 3) : 1, opacity: .6 });
      shape.on('click', ev => { if (state.mode === 'edit' && ED.tool === 'pick') { L.DomEvent.stop(ev); pickFeature(kind, f); } });
      shape.addTo(ED.featureLayer);
    }
  }
  ED.featureLayer.addTo(map);
}

function pickFeature(kind, f) {
  ED.picked = { kind, f };
  renderInspector();
}

function pickEdit(i) {
  ED.picked = { edit: i };
  drawEditsOnMap();
  renderInspector();
}

// the edits already made of a pack feature (its target's id, or a road's nodes)
function sameTarget(a, b) {
  if (!a || !b || a.kind !== b.kind) return false;
  if (a.id && b.id) return a.id === b.id;
  return !!(a.nodes && b.nodes && a.nodes.join() === b.nodes.join());
}

function parseTags(text) {
  const out = {};
  for (const line of text.split('\n')) {
    const k = line.indexOf('=');
    const key = k > 0 ? line.slice(0, k).trim() : '';
    if (key) out[key] = line.slice(k + 1).trim();
  }
  return out;
}

const tagEditsOf = f => ED.edits.filter(e => e.op === 'tag' && sameTarget(e.target, f.target));

// the tags of a pack feature as the layer's tag edits of it leave them: what the inspector shows,
// so that a second change is made on top of the first
function tagsNow(f) {
  const tags = { ...(f.tags || {}) };
  for (const e of tagEditsOf(f)) {
    for (const k of e.unset || []) delete tags[k];
    Object.assign(tags, e.set || {});
  }
  return tags;
}

// the text of the inspector as one tag edit of the feature: everything that differs from the pack
function applyTags(kind, f, text) {
  const now = parseTags(text);
  const had = f.tags || {};
  const set = {}, unset = [];
  for (const [k, v] of Object.entries(now)) if (had[k] !== v && v !== '') set[k] = v;
  for (const k of Object.keys(had)) if (!(k in now) || now[k] === '') unset.push(k);
  const [old, ...more] = tagEditsOf(f);
  const differs = Object.keys(set).length || unset.length;
  if (!differs && !old) return;
  const e = { ...(old || {}), id: old ? old.id : uuid(), op: 'tag', target: f.target };
  delete e.set; delete e.unset;
  if (Object.keys(set).length) e.set = set;
  if (unset.length) e.unset = unset;
  // (back to the pack's own tags: the edit goes, unless it also changes the feature's kind)
  const keep = differs || e.kind;
  ED.edits = ED.edits.flatMap(x => (x === old ? (keep ? [e] : []) : more.includes(x) ? [] : [x]));
  if (!old) ED.edits.push(e);
  changed();
}

function hideFeature(f) {
  if (!ED.edits.some(e => e.op === 'hide' && sameTarget(e.target, f.target))) {
    ED.edits.push({ id: uuid(), op: 'hide', target: f.target });
  }
  ED.picked = null;
  changed();
}

function renderInspector() {
  const box = $('ed-inspector');
  if (!box) return;
  const p = ED.picked;
  if (!p) { box.replaceChildren(el('p', { className: 'muted small', textContent: t('ed.pickHint') })); return; }
  if (p.edit != null) {
    const e = ED.edits[p.edit];
    if (!e) { ED.picked = null; box.replaceChildren(); return; }
    box.replaceChildren(
      el('p', { textContent: describe(e) }),
      el('p', { className: 'muted small', textContent: t('ed.dragHint') }),
      Object.assign(el('button', { className: 'danger', textContent: t('ed.remove') }),
        { onclick: () => { ED.edits.splice(p.edit, 1); ED.picked = null; changed(); } }));
    return;
  }
  const { kind, f } = p;
  const area = el('textarea', { rows: 8, className: 'ed-tags', value: Object.entries(tagsNow(f)).map(([k, v]) => `${k}=${v}`).join('\n') });
  box.replaceChildren(
    el('p', {}, el('strong', { textContent: `${t('ed.kind.' + kind)} ${f.id}` })),
    area,
    el('div', { className: 'actions' },
      Object.assign(el('button', { className: 'primary', textContent: t('ed.apply') }), { onclick: () => applyTags(kind, f, area.value) }),
      Object.assign(el('button', { textContent: t('ed.hide') }), { onclick: () => hideFeature(f) })));
}

function renderList() {
  const list = $('ed-list');
  if (!list) return;
  list.replaceChildren(...ED.edits.map((e, i) => el('li', {},
    Object.assign(el('span', { className: 'link', textContent: describe(e) }), { onclick: () => {
      const g = geometryOf(e);
      if (g) map.fitBounds(L.latLngBounds(g.ring || g.line || [g.pos]).pad(0.5), { maxZoom: 18 });
      pickEdit(i);
    } }),
    Object.assign(el('button', { className: 'link', textContent: '✕', title: t('ed.remove') }),
      { onclick: () => { ED.edits.splice(i, 1); ED.picked = null; changed(); } }))));
}

// ---------------------------------------------------------------- layers of the game
async function refreshLayers() {
  try {
    const got = await call('edit_layers');
    ED.layers = got.layers || [];
    ED.packs = got.packs || [];
  } catch (err) {
    ED.layers = []; ED.packs = [];
  }
  const pack = $('ed-pack').value;
  $('ed-layer').replaceChildren(...ED.layers.map(l => el('option', { value: l.name, textContent: `${l.title} (${l.count})` })),
    el('option', { value: PROJECT, textContent: t('ed.project') }));
  if (!isProject() && !ED.layers.some(l => l.name === ED.layerName)) $('ed-layer').append(el('option', { value: ED.layerName, textContent: ED.layerName }));
  $('ed-layer').value = ED.layerName;
  $('ed-pack').replaceChildren(...ED.packs.map(p => el('option', { value: p.file, textContent: p.title })));
  if (ED.packChosen && ED.packs.some(p => p.file === pack)) $('ed-pack').value = pack;
  packHere();
}

// Open the layer chosen in the list. Nothing of the page changes until it is read: a layer that
// does not read leaves the open one open.
async function openLayer(fit = true) {
  const name = $('ed-layer').value || 'mine';
  if (ED.dirty && !confirm(t('ed.unsaved', ED.layerName))) { $('ed-layer').value = ED.layerName; return; }
  let edits, note = '';
  if (name === PROJECT) edits = clone(state.edits || []);
  else {
    const got = await call('edit_layer_load', { name });
    edits = got.layer.edits || [];
    // (the game leaves out an edit it does not take, and so does the page: the rest of the layer is open)
    if (got.skipped) note = t('ed.skipped', got.skipped, (got.why || []).join('; '));
  }
  ED.layerName = name;
  ED.edits = edits;
  ED.baseline = name === PROJECT ? [] : edits.map(e => e.id);
  ED.picked = null;
  ED.dirty = false;
  if (note) $('ed-status').textContent = note;
  drawEditsOnMap();
  renderInspector();
  const pts = edits.map(geometryOf).filter(Boolean).flatMap(g => g.ring || g.line || [g.pos]);
  if (fit && pts.length) map.fitBounds(L.latLngBounds(pts).pad(0.2), { maxZoom: 17 });
}

// Save the open edits: a layer into the game (merged there with what the game wrote meanwhile),
// the project's with the project. A name typed beside Save, in any script, saves them as that
// layer. Returns whether they are saved: Share, Publish and Bake go on only then.
async function saveLayer() {
  const typed = $('ed-new').value.trim();
  if (isProject() && !typed) {
    await saveProject(true);
    $('ed-status').textContent = t('ed.savedProject', ED.edits.length);
    return true;
  }
  try {
    const got = await call('edit_layer_save', { name: isProject() ? null : ED.layerName, title: typed || null,
      baseline: ED.baseline, layer: { schema: 'earthng-edits-v1', edits: ED.edits } });
    ED.layerName = got.name;
    ED.edits = got.layer.edits;
    ED.baseline = ED.edits.map(e => e.id);
    ED.picked = null;
    ED.dirty = false;
    $('ed-new').value = '';
    $('ed-status').textContent = t('ed.saved', got.edits, got.layer.title || got.name)
      + (got.dropped ? ' ' + t('ed.dropped', got.dropped, got.name) : '');
    drawEditsOnMap();
    renderInspector();
    await refreshLayers();
    return true;
  } catch (err) {
    $('ed-status').textContent = err.message;
    alert(err.message);
    return false;
  }
}

// Share, Publish and Bake take a layer saved in the game, never the project's edits
async function savedLayer() {
  if (isProject() && !$('ed-new').value.trim()) { alert(t('ed.needLayer')); return false; }
  return saveLayer();
}

// "mine" and "osm-update" are names every player has: shared under one, a layer would hide behind
// the receiver's own. Such a layer leaves this PC under a title asked for here (the service refuses without).
function ownTitle() {
  if (!LOCAL.includes(ED.layerName.toLowerCase())) return null;
  return (prompt(t('ed.askTitle', ED.layerName)) || '').trim() || null;
}

async function shareLayer() {
  if (!(await savedLayer())) return;
  try {
    const got = await call('edit_share', { name: ED.layerName, title: ownTitle() });
    $('ed-status').textContent = got.path;
  } catch (err) {
    alert(err.message);
  }
}

// ---------------------------------------------------------------- publish on earthng.com (hub_client.py)
async function publishBox() {
  try {
    const got = await call('hub_author');
    ED.author = got.author;
  } catch (err) { ED.author = null; }
  $('ed-pub-alias-row').hidden = Boolean(ED.author);
  $('ed-pub-key').hidden = !ED.author;
  if (!$('ed-pub-title').value && !isProject() && !LOCAL.includes(ED.layerName.toLowerCase())) $('ed-pub-title').value = ED.layerName;
  $('ed-pub-status').textContent = ED.author ? t('ed.pubAs', ED.author.alias) : '';
}

async function publishLayer() {
  const status = $('ed-pub-status');
  if (!ED.edits.length) return alert(t('ed.pubEmpty'));
  if (!$('ed-pub-rights').checked) return alert(t('ed.pubNeedRights'));
  const go = $('ed-pub-go');
  go.disabled = true;
  try {
    if (!(await savedLayer())) return;
    if (!ED.author) {
      const alias = $('ed-pub-alias').value.trim();
      if (alias.length < 2) throw new Error(t('ed.pubNeedAlias'));
      status.textContent = t('ed.pubRegistering');
      ED.author = (await call('hub_register', { alias })).author;
      $('ed-pub-alias-row').hidden = true;
      $('ed-pub-key').hidden = false;
    }
    status.textContent = t('ed.pubSending');
    const got = await call('edit_publish', {
      name: ED.layerName, title: $('ed-pub-title').value, nature: $('ed-pub-nature').value,
      catalog: $('ed-pub-catalog').checked, rights: true, pack: $('ed-pack').value || null,
    });
    status.replaceChildren(document.createTextNode(t(got.again ? 'ed.pubAgain' : 'ed.pubDone') + ' '),
      el('a', { href: '#', textContent: got.link, onclick: e => { e.preventDefault(); call('open_url', { url: got.link }, 'app').catch(() => {}); } }));
    navigator.clipboard?.writeText(got.link).catch(() => {});
  } catch (err) {
    status.textContent = err.message;
  } finally {
    go.disabled = false;
  }
}

async function copyAuthorKey() {
  try {
    const { key } = await call('hub_key');
    await navigator.clipboard.writeText(key);
    $('ed-pub-status').textContent = t('ed.pubKeyCopied');
  } catch (err) { alert(err.message); }
}

async function osmUpdate() {
  const pack = $('ed-pack').value;
  if (!pack) return alert(t('ed.noPack'));
  const box = viewBox();
  if (box[2] - box[0] > MAX_BOX || box[3] - box[1] > MAX_BOX * 1.6) return alert(t('ed.zoomIn'));
  // the update ends with its layer opened: what is open now is saved first, not thrown away
  if (ED.dirty && !(await saveLayer())) return;
  $('ed-status').textContent = t('ed.osmAsking');
  ED.waiting = 'osm_update';
  try { await call('osm_update', { pack, box: box.map(v => +v.toFixed(6)), name: 'osm-update' }); } catch (err) { ED.waiting = null; alert(err.message); }
}

async function bake() {
  const pack = $('ed-pack').value;
  if (!pack) return alert(t('ed.noPack'));
  if (!confirm(t('ed.bakeAsk', ED.layerName, pack))) return;
  if (!(await savedLayer())) return;
  ED.waiting = 'bake_edits';
  try { await call('bake_edits', { name: ED.layerName, pack }); } catch (err) { ED.waiting = null; alert(err.message); }
}

async function importOsc(file) {
  if (!file) return;
  try {
    // (the pack's buildings shown on the map: JOSM writes a way it only retagged or deleted without
    // its nodes, and the service finds its place among them)
    const got = await call('import_osc', { text: await file.text(), ...(ED.shown || {}) });
    ED.edits.push(...got.edits);
    $('ed-status').textContent = t('ed.oscDone', got.stats.add, got.stats.tag, got.stats.hide, got.stats.skipped)
      + (got.stats.unplaced ? ' ' + t('ed.oscUnplaced', got.stats.unplaced) : '');
    changed();
  } catch (err) {
    alert(err.message);
  }
}

// ---------------------------------------------------------------- the catalogue of shared layers
async function loadCatalog() {
  $('ed-catalog-note').textContent = t('ed.catalogLoading');
  try {
    const got = await call('layer_catalog', {});
    $('ed-catalog-note').textContent = got.layers.length ? t(got.source === 'live' ? 'ed.catalogLive' : 'ed.catalogLocal')
      : t('ed.catalogEmpty');
    $('ed-catalog').replaceChildren(...got.layers.map(catalogRow));
  } catch (err) {
    $('ed-catalog-note').textContent = err.message;
  }
}

function catalogRow(row) {
  const li = el('li', {});
  const head = el('div', { className: 'row between' });
  head.append(el('strong', { textContent: row.title }), el('span', { className: 'small muted',
    textContent: [row.author, row.edits ? t('ed.catalogEdits', row.edits) : '', `${(row.size / 1024).toFixed(0)} KB`].filter(Boolean).join(' · ') }));
  li.append(head);
  if (row.description) li.append(el('p', { className: 'small', textContent: row.description }));
  const actions = el('div', { className: 'actions' });
  const installed = row.state === 'installed';
  const go = el('button', { textContent: t(installed ? 'ed.catalogRemove' : row.state === 'other' ? 'ed.catalogUpdate' : 'ed.catalogInstall') });
  go.onclick = async () => {
    go.disabled = true;
    try {
      await call(installed ? 'layer_remove' : 'layer_install', { ident: row.id });
      $('ed-status').textContent = t(installed ? 'ed.catalogRemoved' : 'ed.catalogInstalled', row.title);
      loadCatalog();
    } catch (err) {
      go.disabled = false;
      alert(err.message);
    }
  };
  actions.append(go);
  if (row.area) {
    const show = el('button', { className: 'link', textContent: t('ed.catalogShow') });
    show.onclick = () => map.fitBounds([[row.area[0], row.area[1]], [row.area[2], row.area[3]]]);
    actions.append(show);
  }
  li.append(actions);
  return li;
}

// a job of ours ended (app.js passes the done event here first)
function jobDone(message) {
  if (!ED.waiting || message.job !== ED.waiting) return false;
  ED.waiting = null;
  if (message.result !== 'complete') { $('ed-status').textContent = message.error || message.result; return true; }
  if (message.job === 'osm_update') {
    refreshLayers().then(() => { $('ed-layer').value = 'osm-update'; return openLayer(); })
      .catch(err => { $('ed-status').textContent = err.message; });
    $('ed-status').textContent = t('ed.osmDone');
  } else {
    $('ed-status').textContent = t('ed.baked', message.path || '');
  }
  return true;
}

function onEditMode(on) {
  if (!on) { ED.draft = []; redrawDraft(); return; }
  setTool(ED.tool);
  // the first time, what there is to edit is read: the project's edits when it has some, else the
  // game's layer "mine" from its file (a Save of a page that read nothing would have little to merge with)
  refreshLayers().then(() => {
    if (ED.opened) return null;
    ED.opened = true;
    $('ed-layer').value = (state.edits || []).length ? PROJECT : ED.layerName;
    return openLayer(false);
  }).catch(err => { $('ed-status').textContent = err.message; });
}

// ---------------------------------------------------------------- wiring
document.querySelectorAll('#ed-tools button').forEach(b => { b.onclick = () => setTool(b.dataset.tool); });
$('ed-cover-kind').replaceChildren(...COVERS.map(k => el('option', { value: k, textContent: k })));
$('ed-road-class').replaceChildren(...ROAD_CLASSES.map(k => el('option', { value: k, textContent: k })));
$('ed-finish').onclick = finishDraft;
$('ed-close').onclick = () => { if (state.mode === 'edit') setMode('edit'); };
$('ed-undo').onclick = () => { ED.draft.pop(); redrawDraft(); };
$('ed-cancel').onclick = () => { ED.draft = []; redrawDraft(); };
$('ed-open').onclick = () => openLayer().catch(err => alert(err.message));
$('ed-save').onclick = saveLayer;
$('ed-share').onclick = shareLayer;
$('ed-features').onclick = loadFeatures;
$('ed-pack').onchange = () => { ED.packChosen = true; };
$('ed-osm').onclick = osmUpdate;
$('ed-bake').onclick = bake;
$('ed-osc').onclick = () => $('ed-osc-file').click();
$('ed-catalog-box').addEventListener('toggle', e => { if (e.target.open) loadCatalog(); });
$('ed-publish-box').addEventListener('toggle', e => { if (e.target.open) publishBox(); });
$('ed-pub-go').onclick = publishLayer;
$('ed-pub-key').onclick = copyAuthorKey;
$('ed-osc-file').onchange = e => { importOsc(e.target.files[0]); e.target.value = ''; };
document.addEventListener('keydown', e => {
  if (state.mode !== 'edit' || e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
  if (e.key === 'Enter') finishDraft();
  if (e.key === 'Backspace' && ED.draft.length) { ED.draft.pop(); redrawDraft(); }
});
// colour of one edited thing to drag: styles in app.css (.ed-vertex)

window.EarthEdit = { draw: projectChanged, click: mapClick, jobDone, onEditMode, describe, uuid, setTool };
drawEditsOnMap();
