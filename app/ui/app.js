// EarthNG Map Builder page. Talks to earthng/app_service.py through EarthNG.exe:
// window.ipc.postMessage(JSON) out, window.earthng.receive(message) in (docs/MAPBUILDER_APP.md).
'use strict';

const $ = id => document.getElementById(id);
const el = (tag, { dataset, ...props } = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  if (dataset) Object.assign(node.dataset, dataset);       // dataset itself is read-only
  children.flat().forEach(c => node.append(c));
  return node;
};

// ------------------------------------------------------------------ transport
const pending = new Map();
let nextId = 1;
const listeners = [];

window.earthng = {
  receive(message) {
    if (message && message.id != null && pending.has(message.id)) {
      const { resolve, reject } = pending.get(message.id);
      pending.delete(message.id);
      message.ok ? resolve(message) : reject(new Error(message.error || 'failed'));
      return;
    }
    listeners.forEach(fn => fn(message));
  },
};

function call(cmd, args = {}, to = 'service') {
  const id = nextId++;
  const message = { id, cmd, ...args, ...(to === 'app' ? { to: 'app' } : {}) };
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    if (window.ipc) window.ipc.postMessage(JSON.stringify(message));
    else mockService(message);
  });
}

// Opened as a plain file (design work in a browser): a small fake service.
const mockAddons = [{ id: 'polygon', size: 699962, state: 'missing', chosen: true },
  { id: 'flora', size: 273937290, state: 'missing', chosen: true },
  { id: 'gallery', size: 105372760, state: 'missing', chosen: false }];
let mockAuthor = null;
function mockService(m) {
  const answer = extra => setTimeout(() => window.earthng.receive({ id: m.id, ok: true, ...extra }), 50);
  const slots = { asphalt: ['smooth', 'worn', 'fresh'], markings: ['white', 'yellow', 'none'], verge: ['grass', 'dirt'],
    buildings: ['panel', 'brick', 'plaster', 'mixed'], trees: ['regional', 'mixed'], statics: ['street', 'sparse', 'none'] };
  const look = { block: 'postsoviet', asphalt: 'worn', markings: 'white', verge: 'grass', buildings: 'panel', trees: 'regional', statics: 'street' };
  switch (m.cmd) {
    case 'status': return answer({ home: 'C:\\Users\\you\\AppData\\Local\\EarthNG\\data', mods: 'C:\\Users\\you\\AppData\\Local\\BeamNG\\BeamNG.drive\\current',
      game_folder_ok: true, planet: { installed: false, version: null, expected: '0.7.0' }, busy: false, build: { version: 'dev' },
      addons: mockAddons,
      free_gb: 412.3, folders: ['C:\\Users\\you\\AppData\\Local\\BeamNG\\BeamNG.drive\\current'] });
    case 'options': return answer({ slots: Object.fromEntries(Object.entries(slots).map(([k, v]) => [k, v.map(id => ({ id, label: id }))])),
      slot_labels: Object.fromEntries(Object.keys(slots).map(k => [k, k])),
      blocks: [{ id: 'general', title: 'General', look }, { id: 'postsoviet', title: 'Post-Soviet', look }],
      layers: ['buildings', 'water', 'cover', 'barriers', 'treeRows', 'stops'].map(id => ({ id, label: id, default: true })), recommended: look });
    case 'places': return answer({ places: [{ id: 'ukraine', name: 'Ukraine', parent: 'Europe' }, { id: 'us/florida', name: 'Florida', parent: 'United States' }] });
    case 'geocode': return answer({ results: [{ name: 'Miami, Florida', lat: 25.77, lon: -80.19, bounds: [-80.32, 25.70, -80.12, 25.86], kind: 'city' }] });
    case 'plan_area': {
      const place = { id: 'us/florida', name: 'Florida', parent: 'United States' };
      return answer({ place, sources: [place], km2: 120.4, uncovered_km2: 0, part_count: 1 });
    }
    case 'estimate': return answer({ seconds: [30, 91, 110, 12, 3, 20, 13, 1], stages: ['Planet', 'Add-ons', 'Sources', 'Cut tiles', 'Elevation', 'Region index', 'Export', 'Install'],
      reason: 'rough estimate', cached_tiles: false, cached_pbf: false, pbf_bytes: 54466814, planet: 'missing', addons: ['polygon', 'flora'],
      source: m.selection ? 'overpass' : 'pbf', pbf_seconds: 40, ask_pbf: !m.selection });
    case 'projects': return answer({ projects: [] });
    case 'edit_layers': return answer({ layers: [{ name: 'mine', title: 'mine', count: 0 }],
      packs: [{ file: 'earthng_ukraine.zip', path: 'mods/earthng_ukraine.zip', id: 'ukraine', title: 'Ukraine' }] });
    case 'edit_layer_load': return answer({ layer: { schema: 'earthng-edits-v1', title: m.name, edits: [] }, skipped: 0, why: [] });
    case 'edit_layer_save': {
      const name = (m.title || m.name || 'mine').replace(/[^A-Za-z0-9_-]+/g, '-');
      return answer({ path: `settings/earthng/edits/${name}.json`, name, edits: m.layer.edits.length, layer: { title: m.title || name, ...m.layer } });
    }
    case 'edit_share': return answer({ path: `shared/earthng_edits_${(m.title || m.name).replace(/[^A-Za-z0-9_-]+/g, '-')}.zip` });
    case 'hub_author': return answer({ author: mockAuthor, site: 'https://earthng.com' });
    case 'hub_register': mockAuthor = { alias: m.alias }; return answer({ author: mockAuthor });
    case 'hub_key': return answer({ key: 'k'.repeat(43) });
    case 'edit_publish': return answer({ slug: m.name.toLowerCase(), revision: '1b65e18a05ff', link: `https://earthng.com/edits/${m.name.toLowerCase()}/1b65e18a05ff`, again: false, status: 'checked' });
    case 'import_osc': return answer({ edits: [], stats: { add: 0, tag: 0, hide: 0, skipped: 0, unplaced: 0 } });
    case 'layer_catalog': return answer({ source: 'local', layers: [{ id: 'kyiv-yards', title: 'Kyiv yards', author: 'demo',
      description: 'Courtyards of Obolon redrawn.', size: 18432, sha256: '0'.repeat(64), url: 'https://github.com/x', edits: 42,
      area: [50.49, 30.48, 50.52, 30.52], state: 'missing' }] });
    case 'layer_install': case 'layer_remove': return answer({ path: 'mods/earthng_edits_kyiv-yards.zip' });
    case 'features': {
      const [s, w, n, e] = m.box, cy = (s + n) / 2, cx = (w + e) / 2, d = (n - s) / 8;
      const ring = [[cy - d, cx - d], [cy - d, cx + d], [cy + d, cx + d], [cy + d, cx - d]];
      const box = [cy - d, cx - d, cy + d, cx + d];
      return answer({ region: 'demo', cut: {}, features: { buildings: [{ id: '20:0', kind: 'building', tags: { building: 'yes', 'building:levels': '5' },
        geo: ring, target: { kind: 'buildings', id: '20:0', at: [cy, cx], box } }], roads: [], areas: [], lines: [], points: [] } });
    }
    case 'osm_update': case 'bake_edits': {
      answer({ job: m.cmd });
      setTimeout(() => window.earthng.receive({ event: 'done', job: m.cmd, result: 'complete', path: m.pack }), 600);
      return undefined;
    }
    case 'ready_packs': return answer({ packs: [] });
    case 'published': return answer({ source: 'https://dl.earthng.com/', countries: [
      { id: 'albania', title: 'Albania', size: 303637425, sections: 11, whole: { size: 303637425, state: 'missing' } },
      { id: 'ontario', title: 'Ontario', size: 1_200_000_000, sections: 40, whole: null }] });
    case 'published_regions': return answer({ country: m.country, regions: [
      { id: 'r-e0195-n410', title: 'Albania: Tirana', size: 103440414, state: 'missing' },
      { id: 'r-e0180-n390', title: 'Albania (39.794, 19.199)', size: 478049, state: 'installed' }] });
    case 'published_offer': return answer({ available: true, covered: true, missing: [], installed: false, size: 103440414,
      items: [{ country: 'albania', region: 'r-e0195-n410', title: 'Albania: Tirana', size: 103440414, state: 'missing' }],
      whole: [{ country: 'albania', title: 'Albania', size: 303637425, state: 'missing' }],
      stages: ['Planet', 'Add-ons', 'Download'], seconds: [90, 91, 35] });
    case 'install_published': {
      answer({ job: m.cmd });
      const send = (msg, ms) => setTimeout(() => window.earthng.receive(msg), ms);
      send({ event: 'stage', name: 'Download', seconds: null }, 200);
      [1, 2, 3, 4].forEach(i => send({ event: 'bytes', done: i * 25_000_000, total: 100_000_000 }, 200 + i * 300));
      send({ event: 'stage', name: 'Download', seconds: 1.4 }, 1600);
      send({ event: 'done', job: m.cmd, result: 'complete', path: 'mods\\earthng_albania_r-e0195-n410.zip' }, 1700);
      return undefined;
    }
    case 'install_ready_pack': {
      answer({ job: m.cmd });
      setTimeout(() => window.earthng.receive({ event: 'done', job: m.cmd, result: 'complete', path: `earthng_${m.pack}.zip` }), 800);
      return undefined;
    }
    case 'set_addons': mockAddons.forEach(a => { a.chosen = m.chosen.includes(a.id); }); return answer({ addons: mockAddons });
    case 'app_update': return answer({ available: true, reason: 'newer', version: '0.10.0', current: '0.9.0', size: 52_000_000 });
    case 'download_app': {
      answer({ job: 'download_app' });
      const send = (msg, ms) => setTimeout(() => window.earthng.receive(msg), ms);
      send({ event: 'log', text: 'EarthNG.exe: 24 / 50 MB' }, 300);
      send({ event: 'done', job: 'download_app', result: 'complete', version: '0.10.0' }, 700);
      return undefined;
    }
    case 'apply_update': return answer({ restarting: true });
    case 'build': case 'install_planet': case 'install_addons': {   // a pretend job: stages one by one, then done
      answer({ job: m.cmd });
      const stages = m.cmd === 'build' ? ['Planet', 'Add-ons', 'Sources', 'Cut tiles', 'Elevation', 'Region index', 'Export', 'Install']
        : m.cmd === 'install_addons' ? ['Add-ons'] : ['Planet', 'Add-ons'];
      if (stages.includes('Add-ons')) mockAddons.forEach(a => { if (a.chosen) a.state = 'installed'; });
      const send = (msg, ms) => setTimeout(() => window.earthng.receive(msg), ms);
      if (m.cmd === 'build' && m.selection && !m.allow_pbf) {      // Overpass busy: the page asks for the PBF
        send({ event: 'stage', name: 'Sources', seconds: null }, 300);
        send({ event: 'done', job: 'build', result: 'needs_pbf', reason: 'Overpass did not answer: overpass-api.de: HTTP Error 504: Gateway Timeout',
          place: 'us/florida', name: 'Florida', pbf_bytes: 661385834, pbf_seconds: 200 }, 1200);
        return undefined;
      }
      stages.forEach((name, i) => {
        send({ event: 'stage', name, seconds: null }, 300 + i * 700);
        send({ event: 'log', text: `${name}…` }, 350 + i * 700);
        send({ event: 'stage', name, seconds: 0.6 }, 900 + i * 700);
      });
      send({ event: 'done', job: m.cmd, result: 'complete', path: 'earthng_us-florida.zip' }, 1000 + stages.length * 700);
      return undefined;
    }
    default: return answer({});
  }
}

// ------------------------------------------------------------------ state
const state = {
  status: null, options: null, place: null, selection: null, plan: null, estimate: null,
  look: null, include: null, edits: [], projectId: null, building: false, mode: null,
  updating: false, updatePhase: null, updateHidden: false, updateManual: false,
};

// ------------------------------------------------------------------ map
const map = L.map('map', { zoomControl: true, worldCopyJump: true, boxZoom: false }).setView([49.0, 31.0], 6);
L.tileLayer(window.ipc ? 'tile/{z}/{x}/{y}.png' : 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
}).addTo(map);
map.attributionControl.setPrefix('');
let boxLayer = null;
let boundaryLayer = null;
const editLayer = L.layerGroup().addTo(map);

let cardBeforeEdits = null;
function setMode(mode) {
  const was = state.mode;
  state.mode = state.mode === mode ? null : mode;
  if (state.mode === 'edit' && was !== 'edit') {
    cardBeforeEdits = ['empty', 'area', 'route', 'pbf', 'build', 'done'].find(n => !$(`card-${n}`).hidden) || 'empty';
    showCard('edits');
    if (window.EarthEdit) window.EarthEdit.onEditMode(true);
  } else if (was === 'edit' && state.mode !== 'edit') {
    showCard(cardBeforeEdits || 'empty');
    if (window.EarthEdit) window.EarthEdit.onEditMode(false);
  }
  renderMode();
}

function renderMode() {
  $('tool-box').classList.toggle('on', state.mode === 'box');
  $('tool-edit').classList.toggle('on', state.mode === 'edit');
  $('tool-route').classList.toggle('on', state.mode === 'route');
  document.querySelector('.map-wrap').classList.toggle('drawing', state.mode === 'box' || state.mode === 'route');
  $('hint').textContent = t(({ box: 'hint.drawing', edit: 'hint.edit', route: 'hint.route' })[state.mode] || 'hint.select');
  if (state.mode === 'box') map.dragging.disable(); else map.dragging.enable();
}

let dragStart = null, dragLayer = null;
map.on('mousedown', e => {
  if (state.building || routeDraft) return;
  // (not in the editor: a slip of Shift there would start a new area and drop the project's edits)
  if (state.mode === 'box' || (e.originalEvent.shiftKey && state.mode !== 'edit')) {
    map.dragging.disable();
    dragStart = e.latlng;
    dragLayer = L.rectangle([dragStart, dragStart], { color: getComputedStyle(document.body).getPropertyValue('--box'), weight: 2 }).addTo(map);
  }
});
map.on('mousemove', e => { if (dragStart) dragLayer.setBounds([dragStart, e.latlng]); });
map.on('mouseup', e => {
  if (!dragStart) return;
  const b = L.latLngBounds(dragStart, e.latlng);
  dragStart = null;
  dragLayer.remove(); dragLayer = null;
  if (state.mode !== 'box') map.dragging.enable();
  if (Math.abs(b.getEast() - b.getWest()) < 1e-4 || Math.abs(b.getNorth() - b.getSouth()) < 1e-4) {
    return;
  }
  if (state.mode === 'box') setMode('box');
  let west = b.getWest(), east = b.getEast();
  if (east - west >= 360) { west = -180; east = 180; }
  else { west = L.Util.wrapNum(west, [-180, 180]); east = L.Util.wrapNum(east, [-180, 180], true); }
  clearArea();
  selectArea({ box: [west, b.getSouth(), east, b.getNorth()].map(v => +v.toFixed(6)) });
});
map.on('click', e => {
  if (routeDraft && !state.building) { addRoutePoint(e.latlng.lng, e.latlng.lat); return; }
  if (state.mode !== 'edit' || state.building) return;
  if (window.EarthEdit) window.EarthEdit.click(e);
});

// the edits on the map (edit.js): earthng-edits-v1, the same as the game writes
function drawEdits() {
  if (window.EarthEdit) window.EarthEdit.draw();
  else $('edits-count').textContent = t('edits.count', state.edits.length);
}

// ------------------------------------------------------------------ selection
const BIG_KM2 = 2500;
let selectionVersion = 0, estimateVersion = 0;

function boxBounds([west, south, east, north]) {
  return [[south, west], [north, east < west ? east + 360 : east]];
}

async function selectArea(selection, name) {
  const version = ++selectionVersion;
  state.selection = selection;
  state.plan = null;
  state.areaName = name || null;
  const style = { color: getComputedStyle(document.body).getPropertyValue('--box').trim(), weight: 2, interactive: false };
  boxLayer?.remove(); boxLayer = null;
  boundaryLayer?.remove(); boundaryLayer = null;
  if (selection.box) boxLayer = L.rectangle(boxBounds(selection.box), style).addTo(map);
  paintRoute(selection.route);
  $('edit-route').hidden = !selection.route;
  showCard('area');
  $('area-title').textContent = areaName();
  $('area-km2').textContent = '…';
  $('area-source').textContent = '…';
  $('area-time').textContent = '…';
  state.place = null; state.estimate = null; state.km2 = null;
  hideOffer();
  renderNotes();
  updateBuildButton();
  try {
    const cover = await call('plan_area', { selection });
    if (version !== selectionVersion) return;
    state.plan = cover;
    if (selection.route && cover.geojson) {
      const geometry = cover.geojson;
      const parts = geometry.type === 'MultiPolygon' ? geometry.coordinates.map(coordinates => ({ type: 'Polygon', coordinates })) : [geometry];
      boxLayer = L.layerGroup().addTo(map);
      for (const part of parts) {
        const layer = L.geoJSON(part, { style, interactive: false });
        const shift = 360 * Math.round((map.getCenter().lng - layer.getBounds().getCenter().lng) / 360);
        if (!shift) layer.addTo(boxLayer);
        else L.geoJSON(part, { style, interactive: false, coordsToLatLng: ([lon, lat]) => [lat, lon + shift] }).addTo(boxLayer);
      }
      paintRoute(selection.route);
      if (cover.bounds && cover.bounds[2] - cover.bounds[0] < 180) {
        map.fitBounds(boxBounds(cover.bounds), { padding: [40, 40] });
      }
    }
    state.km2 = cover.km2;
    $('area-km2').textContent = `${cover.km2.toLocaleString()} km²`;
    if (!cover.place) {
      $('area-source').textContent = t('area.noSource');
    } else {
      await choosePlace(cover.place, false);
    }
  } catch (err) {
    if (version !== selectionVersion) return;
    $('area-source').textContent = err.message;
  }
  renderNotes();
  updateBuildButton();
}

async function choosePlace(place, fit) {
  const version = selectionVersion;
  state.place = place;
  $('area-source').textContent = sourceNames();
  if (!state.selection) $('area-title').textContent = state.areaName || place.name;
  if (!$('project-title').value) $('project-title').value = areaName();
  if (!state.selection) {
    call('boundary', { place: place.id }).then(r => {
      if (version !== selectionVersion) return;
      if (boundaryLayer) boundaryLayer.remove();
      if (r.geojson) {
        boundaryLayer = L.geoJSON(r.geojson, { style: { color: '#888', weight: 1, fill: false, dashArray: '4 4' }, interactive: false }).addTo(map);
        if (fit) map.fitBounds(boundaryLayer.getBounds());
      }
    }).catch(() => {});
  }
  refreshOffer();
  await loadOptions(place.id, version);
  if (version !== selectionVersion) return;
  await refreshEstimate();
}

function areaName() {
  return state.areaName || (state.selection?.route ? t('route.title', state.selection.width_km)
    : !state.selection && state.place ? state.place.name : t('area.title'));
}

function sourceNames() {
  return state.plan?.sources?.map(p => p.name).join(', ') || state.place?.name || '';
}

async function refreshEstimate() {
  if (!state.place) return;
  const version = selectionVersion, request = ++estimateVersion;
  try {
    const est = await call('estimate', { place: state.place.id, selection: state.selection, include: state.include });
    if (version !== selectionVersion || request !== estimateVersion) return;
    state.estimate = est;
    const notes = [];
    if (est.cached_tiles) notes.push(t('area.cached'));
    else if (est.source === 'overpass') notes.push(t('area.overpass'));
    else if (est.cached_pbf) notes.push(t('area.pbfCached'));
    else if (est.pbf_bytes) notes.push(t('area.download', Math.round(est.pbf_bytes / 2 ** 20)));
    if (est.seconds) {
      const total = est.seconds.reduce((a, b) => a + b, 0);
      $('area-time').textContent = `${duration(total * 0.5)}–${duration(total * 2.5)}`;
    } else {
      $('area-time').textContent = est.reason;
    }
    $('area-source').textContent = sourceNames() + (notes.length ? ` · ${notes.join(', ')}` : '');
  } catch (err) {
    if (version !== selectionVersion || request !== estimateVersion) return;
    $('area-time').textContent = err.message;
  }
  renderNotes();
}

// What the user should know before pressing Create: the mod comes too, the area is large, no game.
function renderNotes() {
  const notes = [];
  const s = state.status;
  if (s && !s.game_folder_ok) notes.push(['bad', t('area.noGame')]);
  const planet = (state.estimate && state.estimate.planet) || planetNeeded();
  if (planet === 'old') notes.push(['info', t('area.planetOld', s ? s.planet.version : '')]);
  else if (planet) notes.push(['info', t('area.planet')]);
  const addons = pendingAddons();
  if (addons.length) notes.push(['info', t('area.addons', addons.map(a => t(`addon.${a.id}`)).join(', '),
    addonSize(addons.reduce((sum, a) => sum + a.size, 0)))]);
  if (state.km2 > BIG_KM2) notes.push(['warn', t('area.big')]);
  if (state.plan?.part_count > 1) notes.push(['info', t('area.parts', state.plan.part_count.toLocaleString())]);
  if (state.plan?.uncovered_km2 >= 0.1) notes.push(['warn', t('area.uncovered',
    state.plan.uncovered_km2.toLocaleString(undefined, { maximumFractionDigits: 1 }))]);
  $('area-notes').replaceChildren(...notes.map(([kind, text]) => el('p', { className: `note ${kind}`, textContent: text })));
}

function planetNeeded() {
  const s = state.status;
  if (!s) return null;
  const planet = s.planet;
  if (!planet.installed) return 'missing';
  if (planet.error) return 'unreadable';
  if (planet.expected && planet.version !== planet.expected) return 'old';
  return null;
}

// The proving ground, flora and gallery packs (earthng/addons.py): chosen ones that are not in mods yet.
function pendingAddons() {
  const s = state.status;
  return s && s.addons ? s.addons.filter(a => a.chosen && a.state !== 'installed') : [];
}

function addonSize(bytes) {
  const mb = bytes / 2 ** 20;
  return t('addon.size', mb.toLocaleString(undefined, { maximumFractionDigits: mb < 10 ? 1 : 0 }));
}

function addonStage() {
  return pendingAddons().length ? ['Add-ons'] : [];
}

function duration(s) {
  s = Math.max(0, s);
  if (s < 60) return `${Math.max(1, Math.round(s))} s`;
  if (s < 3600) return `${Math.ceil(s / 60)} min`;
  return `${(s / 3600).toFixed(1)} h`;
}

function clearArea() {
  ++selectionVersion;
  if (routeDraft) cancelRoute();
  state.selection = null; state.plan = null; state.place = null; state.areaName = null; state.estimate = null; state.km2 = null;
  state.projectId = null;
  state.edits = []; drawEdits();
  hideOffer();
  paintRoute(null);
  $('edit-route').hidden = true;
  $('project-title').value = '';
  if (boxLayer) { boxLayer.remove(); boxLayer = null; }
  if (boundaryLayer) { boundaryLayer.remove(); boundaryLayer = null; }
  showCard('empty');
  renderRecent();
}

// ------------------------------------------------------------------ options (look and layers)
async function loadOptions(placeId, version) {
  const opts = await call('options', { place: placeId });
  if (version !== selectionVersion) return;
  state.options = opts;
  if (!state.look || state.lookFor !== placeId) { state.look = { ...opts.recommended }; state.lookFor = placeId; }
  if (!state.include) state.include = Object.fromEntries(opts.layers.map(l => [l.id, l.default]));
  renderOptions();
}

function renderOptions() {
  const opts = state.options;
  if (!opts) return;
  const block = $('look-block');
  block.replaceChildren(...opts.blocks.map(b => el('option', { value: b.id, textContent: b.title, selected: b.id === state.look.block })));
  block.onchange = () => {
    const chosen = opts.blocks.find(b => b.id === block.value);
    state.look = { block: chosen.id, ...chosen.look };
    renderOptions();
  };
  $('look-slots').replaceChildren(...Object.entries(opts.slots).map(([slot, choices]) => {
    const select = el('select', {}, choices.map(c => el('option', { value: c.id, textContent: lookLabel(c.id, c.label), selected: c.id === state.look[slot] })));
    select.onchange = () => { state.look[slot] = select.value; };
    return el('label', { className: 'field' }, el('span', { textContent: lookLabel(slot, opts.slot_labels[slot]) }), select);
  }));
  $('layers').replaceChildren(...opts.layers.map(layer => {
    const box = el('input', { type: 'checkbox', checked: state.include[layer.id] });
    box.onchange = () => { state.include[layer.id] = box.checked; refreshEstimate(); };
    return el('label', {}, box, lookLabel(`layer.${layer.id}`, layer.label));
  }));
}

// ------------------------------------------------------------------ build
function updateBuildButton() {
  const s = state.status;
  $('build').disabled = state.building || !state.place || !(s && s.game_folder_ok);
  if (state.offer) renderOffer();
}

let buildStarted = 0;
let elapsedTimer = null;
let job = null;            // {kind: 'build' | 'install_planet', name, stages, weights}

function startProgress(kind, stages, weights) {
  // a drawn box has no name of its own: the region's name would mislead ("a point in Ukraine")
  job = { kind, name: state.areaName || (state.selection ? areaName() : state.place && state.place.name), stages, weights: weights || stages.map(() => 1), done: new Set(), active: null,
    addons: stages.includes('Add-ons') ? pendingAddons().map(a => a.id) : [] };
  showCard('build');
  $('build-title').textContent = t({ build: 'build.title', install_ready_pack: 'ready.installing', install_published: 'ready.installing',
    install_addons: 'build.addonsTitle' }[kind] || 'build.planetTitle')
    + ((kind === 'build' || kind === 'install_published') && job.name ? ` — ${job.name}` : '');
  $('stages').replaceChildren(...stages.map(name => el('li', { dataset: { stage: name } },
    el('span', { className: 'dot' }), el('span', { textContent: t(`stage.${name}`) }), el('span', { className: 't' }))));
  $('build-part').hidden = true;
  $('log').textContent = '';
  $('log-box').open = false;
  $('build-error').replaceChildren();
  $('build-elapsed').textContent = '';
  $('stop').hidden = false;
  ['build-retry', 'build-back'].forEach(id => { $(id).hidden = true; });
  drawProgress();
}

function drawProgress() {
  if (!job) return;
  const total = job.weights.reduce((a, b) => a + b, 0) || 1;
  let done = 0;
  job.stages.forEach((name, i) => {
    if (job.done.has(name)) done += job.weights[i];
    else if (job.active === name) done += job.weights[i] * (job.fraction != null ? job.fraction : 1 / 3);
  });
  $('progress-bar').style.width = `${Math.min(100, 100 * ((job.part || 1) - 1 + done / total) / (job.totalParts || 1)).toFixed(1)}%`;
}

// allowPbf: the user agreed to download the country's PBF. Without it a drawn area comes from
// Overpass, and the service answers 'needs_pbf' when no Overpass server gives it.
async function build(allowPbf = false) {
  if (!state.place) return;
  const est = state.estimate;
  if (!allowPbf && est && est.ask_pbf) {    // a large country file, known before trying: ask first
    showPbfOffer({ lead: state.selection ? 'pbf.bigLead' : 'pbf.wholeLead', name: state.plan ? state.plan.sources.map(p => p.name).join(', ') : state.place.name,
      pbf_bytes: est.pbf_bytes, pbf_seconds: est.pbf_seconds });
    return;
  }
  await saveProject(true);
  const stages = (est && est.stages) || ['Sources', 'Cut tiles', 'Elevation', 'Region index', 'Export', 'Install'];
  startProgress('build', stages, est && est.seconds ? est.seconds.map(v => Math.max(1, v)) : null);
  job.allowPbf = allowPbf;
  jobStarted();
  try {
    await call('build', { place: state.place.id, selection: state.selection, look: state.look, include: state.include, allow_pbf: allowPbf,
      project: state.edits.length ? state.projectId : null });
  } catch (err) {
    finishBuild('failed', err.message);
  }
}

function jobStarted() {
  setBuilding(true);
  buildStarted = Date.now();
  clearInterval(elapsedTimer);
  elapsedTimer = setInterval(() => { $('build-elapsed').textContent = duration((Date.now() - buildStarted) / 1000); }, 1000);
}

function setBuilding(on) {
  state.building = on;
  renderAddons();
  $('st-task').textContent = on ? t('busy') : '';
  for (const id of ['tool-box', 'tool-route', 'tool-edit']) $(id).disabled = on;
  updateBuildButton();
}

function appendLog(text) {
  const log = $('log');
  const atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 4;
  log.textContent += text + '\n';
  if (log.textContent.length > 200000) log.textContent = log.textContent.slice(-150000);
  if (atEnd) log.scrollTop = log.scrollHeight;
}

function onStage(name, seconds) {
  const row = document.querySelector(`#stages li[data-stage="${CSS.escape(name)}"]`);
  if (!row) return;            // a background stage the list does not show (Map detail)
  if (seconds == null) {
    row.classList.add('active');
    if (job) { job.active = name; job.fraction = null; }
  } else {
    row.classList.remove('active');
    row.classList.add('done');
    row.querySelector('.t').textContent = duration(seconds);
    if (job) { job.done.add(name); if (job.active === name) job.active = null; }
  }
  drawProgress();
}

function finishBuild(result, error, path, warnings) {
  setBuilding(false);
  clearInterval(elapsedTimer);
  document.querySelectorAll('#stages li.active').forEach(li => li.classList.remove('active'));
  const kind = job ? job.kind : 'build';
  if (result === 'complete') {
    appendLog(t('build.complete'));
    if (job) { job.stages.forEach(n => job.done.add(n)); drawProgress(); }
    showDone(kind, path, warnings);
    refreshStatus().catch(() => {});
    if (state.place) refreshOffer();
    return;
  }
  $('stop').hidden = true;
  $('build-back').hidden = false;
  $('build-retry').hidden = false;
  const text = result === 'stopped' ? t('build.stopped') : `${t('build.failed')}: ${error || ''}`;
  appendLog(text);
  $('build-error').replaceChildren(el('p', { className: `note ${result === 'stopped' ? 'info' : 'bad'}`, textContent: text }));
  if (result !== 'stopped') $('log-box').open = true;
}

// The country's PBF, with its size and time, before it is downloaded (the user's choice).
function showPbfOffer(offer) {
  showCard('pbf');
  $('pbf-lead').textContent = t(offer.lead);
  $('pbf-reason').textContent = offer.reason || '';
  $('pbf-reason').hidden = !offer.reason;
  $('pbf-file').textContent = offer.name || (state.place && state.place.name) || '—';
  $('pbf-size').textContent = offer.pbf_bytes ? t('pbf.mb', Math.round(offer.pbf_bytes / 2 ** 20).toLocaleString()) : t('pbf.unknown');
  const s = offer.pbf_seconds;
  $('pbf-time').textContent = s ? `${duration(s * 0.5)}–${duration(s * 2.5)}` : '—';
}

function needsPbf(message) {
  setBuilding(false);
  clearInterval(elapsedTimer);
  appendLog(`${t('build.needsPbf')} ${message.reason || ''}`);
  refreshStatus().catch(() => {});           // the planet may have been installed before Overpass was asked
  const big = /^the area is/.test(message.reason || '');
  showPbfOffer({ lead: big ? 'pbf.bigLead' : 'pbf.busyLead', reason: big ? '' : message.reason,
    name: message.name, pbf_bytes: message.pbf_bytes, pbf_seconds: message.pbf_seconds });
}

function showDone(kind, path, warnings) {
  showCard('done');
  const planet = kind === 'install_planet', addons = kind === 'install_addons';
  $('done-title').textContent = t(planet ? 'done.planetTitle' : addons ? 'done.addonsTitle' : 'done.title');
  $('done-body').textContent = planet ? t('done.planetBody') : addons ? t('done.addonsBody') : t('done.body', job && job.name);
  $('done-path').textContent = path || '';
  $('launch-game').hidden = planet;
  $('done-another').textContent = t(planet || addons ? 'build.back' : kind === 'install_ready_pack' || (job && job.fromReady) ? 'ready.again' : 'done.another');
  const failed = warnings || [];
  const notes = failed.map(text => ['warn', t('done.addonsFailed', text)]);
  if (job && job.addons.includes('polygon') && !failed.some(text => text.startsWith('earthng_polygon')))
    notes.unshift(['info', t('done.polygonWhere')]);
  $('done-notes').replaceChildren(...notes.map(([cls, text]) => el('p', { className: `note ${cls}`, textContent: text })));
}

async function listReadyPacks() {
  listPublished();
  try {
    const { packs } = await call('ready_packs');
    $('ready-packs').replaceChildren(...(packs.length ? packs.map(pack => {
      const button = el('button', { textContent: t(pack.state === 'installed' ? 'ready.installed' : 'ready.install'), disabled: pack.state === 'installed' || state.building });
      button.onclick = () => installReadyPack(pack);
      return el('li', {}, el('span', { textContent: pack.title }), button);
    }) : [el('li', { textContent: t('ready.none') })]));
  } catch (err) { $('ready-packs').replaceChildren(el('li', { textContent: err.message })); }
}

async function installReadyPack(pack) {
  if (state.building) return;
  showSection('map');
  startProgress('install_ready_pack', ['Planet', ...addonStage(), 'Install']);
  job.pack = pack;
  job.name = pack.title;
  job.back = state.place ? 'area' : 'empty';
  jobStarted();
  try {
    await call('install_ready_pack', { pack: pack.id });
  } catch (err) { finishBuild('failed', err.message); }
}

// ------------------------------------------------------------------ maps published on earthng.com (earthng/published.py)
// A selection that packs on the server already cover gets "Download ready map" beside Build: the
// regions it meets, or the place's whole pack. No catalogue (offline): Build alone.
let offerVersion = 0;

function hideOffer() {
  ++offerVersion;
  state.offer = null;
  $('ready-offer').hidden = true;
}

async function refreshOffer() {
  const version = selectionVersion, request = ++offerVersion;
  if (!state.place) { hideOffer(); return; }
  try {
    const offer = await call('published_offer', state.selection ? { selection: state.selection } : { place: state.place.id });
    if (version !== selectionVersion || request !== offerVersion) return;
    state.offer = offer;
  } catch (err) {
    if (version !== selectionVersion || request !== offerVersion) return;
    state.offer = null;
  }
  renderOffer();
}

function renderOffer() {
  const offer = state.offer, box = $('ready-offer');
  box.hidden = !(offer && offer.available);
  if (box.hidden) return;
  const regions = offer.items.filter(item => item.region).length;
  const wholes = offer.items.filter(item => !item.region).map(item => item.title);
  const what = regions ? t('offer.regions', offer.items.length) : t('offer.whole', wholes.join(', '));
  const text = $('ready-offer-text');
  text.textContent = offer.installed ? t('offer.installed')
    : t('offer.lead', what, addonSize(offer.size)) + (offer.covered ? '' : ` ${t('offer.partial', offer.missing.join(', '))}`);
  text.className = `note ${offer.covered || offer.installed ? 'info' : 'warn'}`;
  const s = state.status;
  $('ready-download').textContent = t(offer.installed ? 'offer.done' : 'offer.download');
  $('ready-download').disabled = offer.installed || state.building || !(s && s.game_folder_ok);
  const whole = regions && offer.whole.length === 1 && offer.whole[0].state !== 'installed' ? offer.whole[0] : null;
  $('ready-whole').hidden = !whole;
  $('ready-whole').disabled = state.building;
  if (whole) $('ready-whole').textContent = t('offer.wholeAlt', whole.title, addonSize(whole.size));
}

function downloadOffer() {
  const offer = state.offer;
  if (!offer || !offer.available) return;
  const items = offer.items.filter(item => item.state !== 'installed').map(({ country, region }) => ({ country, region }));
  if (items.length) installPublished(items, areaName(), { stages: offer.stages, seconds: offer.seconds });
}

function downloadOfferWhole() {
  const whole = state.offer && state.offer.whole[0];
  if (whole) installPublished([{ country: whole.country, region: null }], whole.title);
}

// items: [{country, region or null}]; how: {stages, seconds} from an offer, {fromReady} from the list.
async function installPublished(items, name, how = {}) {
  if (state.building) return;
  showSection('map');
  const stages = how.stages || [...(planetNeeded() ? ['Planet'] : []), ...addonStage(), 'Download'];
  startProgress('install_published', stages, how.seconds ? how.seconds.map(v => Math.max(1, v)) : null);
  Object.assign(job, { items, name, stages, seconds: how.seconds, fromReady: !!how.fromReady,
    back: state.place ? 'area' : 'empty' });
  $('build-title').textContent = `${t('ready.installing')} — ${name}`;
  jobStarted();
  try {
    await call('install_published', { items });
  } catch (err) { finishBuild('failed', err.message); }
}

function onBytes(done, total) {
  if (!job || !total) return;
  job.fraction = Math.min(1, done / total);
  const row = document.querySelector('#stages li[data-stage="Download"]');
  if (row) row.querySelector('.t').textContent = `${addonSize(done)} / ${addonSize(total)}`;
  drawProgress();
}

function publishedLabel(st) {
  return t(st === 'installed' ? 'ready.installed' : st === 'other' ? 'ready.replace' : 'ready.download');
}

async function listPublished() {
  const list = $('published-packs');
  list.replaceChildren(el('li', { className: 'muted', textContent: t('search.looking') }));
  try {
    const { countries } = await call('published');
    $('published-note').textContent = t('ready.publishedNote', countries.length);
    list.replaceChildren(...countries.map(publishedRow));
  } catch (err) {
    $('published-note').textContent = t('ready.offline');
    list.replaceChildren(el('li', { className: 'muted small', textContent: err.message }));
  }
}

function publishedRow(country) {
  const regions = el('ul', { className: 'list sub', hidden: true });
  const more = el('button', { className: 'link', textContent: t('ready.regions', country.sections) });
  more.onclick = async () => {
    regions.hidden = !regions.hidden;
    if (regions.hidden) return;
    regions.replaceChildren(el('li', { className: 'muted', textContent: t('search.looking') }));
    try {
      const answer = await call('published_regions', { country: country.id });
      regions.replaceChildren(...answer.regions.map(region => {
        const button = el('button', { textContent: publishedLabel(region.state), disabled: region.state === 'installed' || state.building });
        button.onclick = () => installPublished([{ country: country.id, region: region.id }], region.title, { fromReady: true });
        return el('li', {}, el('span', { textContent: `${region.title} · ${addonSize(region.size)}` }), button);
      }));
    } catch (err) { regions.replaceChildren(el('li', { className: 'muted small', textContent: err.message })); }
  };
  const buttons = el('span', {}, more);
  if (country.whole) {
    const whole = el('button', { textContent: publishedLabel(country.whole.state), disabled: country.whole.state === 'installed' || state.building });
    whole.onclick = () => installPublished([{ country: country.id, region: null }], country.title, { fromReady: true });
    buttons.append(' ', whole);
  }
  return el('li', { className: 'published' },
    el('div', { className: 'row' }, el('span', { textContent: `${country.title} · ${addonSize(country.size || 0)}` }), buttons), regions);
}

// ------------------------------------------------------------------ projects
function projectId(title) {
  const base = (title || 'map').toLowerCase().normalize('NFKD').replace(/[^\p{L}\p{N}]+/gu, '-')
    .replace(/[^a-z0-9-]/g, '').replace(/^-+|-+$/g, '').slice(0, 40);
  return base || `map-${Date.now().toString(36)}`;
}

async function saveProject(quiet) {
  if (!state.place && !state.selection) return;
  const title = $('project-title').value.trim() || (state.place && state.place.name) || 'Map';
  state.projectId = state.projectId || projectId(title);
  const project = { schema: 'earthng-project-v1', id: state.projectId, title,
    selection: { place: state.place && state.place.id, ...state.selection },
    options: { look: state.look, include: state.include }, edits: state.edits };
  try {
    await call('project_save', { project });
    if (!quiet) $('save-project').textContent = '✓';
    setTimeout(() => { $('save-project').textContent = t('area.save'); }, 1200);
  } catch (err) {
    alert(err.message);
  }
}

async function listProjects() {
  const { projects } = await call('projects');
  $('projects').replaceChildren(...(projects.length ? projects.map(p => el('li', {},
    el('span', { textContent: p.title }),
    Object.assign(el('button', { textContent: t('projects.open') }), { onclick: () => openProject(p.id) }))) : [el('li', { className: 'muted', textContent: t('projects.none') })]));
}

async function openProject(name) {
  // a project opened during a build swapped the build card (log, Stop) for the area card (issue #50)
  if (state.building) return;
  const { project } = await call('project_load', { name });
  showSection('map');
  state.projectId = project.id;
  state.edits = project.edits || [];
  state.look = project.options && project.options.look || null;
  state.include = project.options && project.options.include || null;
  state.lookFor = project.selection.place;
  drawEdits();
  if (project.selection.route || project.selection.box) {
    const selection = project.selection.route
      ? { route: project.selection.route, width_km: project.selection.width_km }
      : { box: project.selection.box };
    if (selection.box) map.fitBounds(boxBounds(selection.box), { padding: [40, 40] });
    else map.fitBounds(L.latLngBounds(routeLatLngs(selection.route)), { padding: [40, 40] });
    await selectArea(selection, project.title);
  } else if (project.selection.place) {
    await choosePlace({ id: project.selection.place, name: project.title }, true);
  }
  $('project-title').value = project.title || project.id;
  state.projectId = project.id;
}

// ------------------------------------------------------------------ status, settings
function setupRow(ok, text, action, onAction) {
  const row = [el('span', { className: `mark ${ok === true ? 'ok' : ok === false ? 'bad' : 'info'}`, textContent: ok === true ? '✓' : ok === false ? '!' : '↓' }),
    el('span', { className: 'grow', textContent: text })];
  if (action) row.push(Object.assign(el('button', { className: 'link', textContent: action }), { onclick: onAction }));
  return row;
}

async function refreshStatus() {
  const s = await call('status');
  state.status = s;
  const planet = s.planet;
  const need = planetNeeded();
  $('st-game').innerHTML = '';
  $('st-game').append(el('span', { className: s.game_folder_ok ? 'ok' : 'bad', textContent: s.game_folder_ok ? `● ${t('game.ok')}` : `● ${t('game.missing')}` }));
  const oldPlanet = need === 'old' ? t('setup.planetOld', planet.version, planet.expected) : null;
  $('st-planet').textContent = oldPlanet || (need ? t('setup.planetMissing') : t('planet.ok', planet.version || '?'));
  $('st-planet').className = need ? 'pending' : 'ok';
  $('st-disk').textContent = s.free_gb != null ? t('disk.free', s.free_gb) : '';

  $('setup-game').replaceChildren(...setupRow(s.game_folder_ok, t(s.game_folder_ok ? 'setup.gameOk' : 'setup.gameMissing'),
    t(s.game_folder_ok ? 'setup.change' : 'setup.gameFix'), () => showSection('settings')));
  $('setup-game').title = s.mods;
  $('setup-planet').replaceChildren(...setupRow(need ? null : true,
    oldPlanet || (need ? t('setup.planetMissing') : t('setup.planetOk', planet.version || '?')),
    need && s.game_folder_ok && !state.building ? t('setup.planetNow') : null, installPlanet));
  renderAddons();
  $('setup').classList.toggle('attention', !s.game_folder_ok);

  $('game-folders').replaceChildren(...[...new Set([s.mods, ...s.folders])].map(f => el('option', { value: f, textContent: f, selected: f === s.mods })));
  $('game-folder-state').textContent = s.game_folder_ok ? '✓' : t('game.missingBody');
  $('planet-state').textContent = planet.installed ? `${t('planet.ok', planet.version || '?')} — ${planet.path}` : t('planet.missing');
  $('planet-install').textContent = t(planet.installed ? 'planet.update' : 'planet.install');
  $('home-path').textContent = s.home;
  $('about').textContent = `EarthNG ${s.build.version || 'dev'}${s.build.sourceCommit ? ' · ' + s.build.sourceCommit.slice(0, 7) : ''}`;
  if (s.busy && !state.building) setBuilding(true);
  renderNotes();
  updateBuildButton();
}

// One row per pack under the mod's: installed, or a checkbox for whether it comes with the planet
// (the choice is kept by the service). "install now" once the planet is in.
function renderAddons() {
  const s = state.status;
  const pending = pendingAddons();
  const last = pending[pending.length - 1];
  $('setup-addons').replaceChildren(...((s && s.addons) || []).map(addon => {
    const name = t(`addon.${addon.id}`);
    const row = el('div', { className: 'setup-row', title: t(`addon.${addon.id}Hint`) });
    if (addon.state === 'installed') {
      row.append(...setupRow(true, t('addon.installed', name)));
      return row;
    }
    const box = el('input', { type: 'checkbox', checked: addon.chosen, disabled: state.building });
    box.onchange = () => setAddon(addon.id, box.checked);
    row.append(el('label', { className: 'grow' }, box, el('span', { textContent: `${name} · ${addonSize(addon.size)}`
      + (addon.state === 'other' ? ` — ${t('addon.other')}` : '') })));
    if (addon === last && !planetNeeded() && s.game_folder_ok && !state.building)
      row.append(Object.assign(el('button', { className: 'link', textContent: t('addons.now') }), { onclick: installAddons }));
    return row;
  }));
}

async function setAddon(id, on) {
  const chosen = state.status.addons.filter(a => (a.id === id ? on : a.chosen)).map(a => a.id);
  try {
    state.status.addons = (await call('set_addons', { chosen })).addons;
  } catch (err) { /* the old choice stays on screen */ }
  renderAddons();
  renderNotes();
  refreshEstimate();          // the stages and the time change with the packs
}

async function installAddons() {
  if (state.building) return;
  showSection('map');
  const back = state.place ? 'area' : 'empty';
  startProgress('install_addons', [...(planetNeeded() ? ['Planet'] : []), 'Add-ons']);
  job.back = back;
  jobStarted();
  try {
    await call('install_addons');
  } catch (err) {
    finishBuild('failed', err.message);
  }
}

async function installPlanet() {
  showSection('map');
  const back = state.place ? 'area' : 'empty';
  startProgress('install_planet', ['Planet', ...addonStage()]);
  job.back = back;
  onStage('Planet', null);
  jobStarted();
  try {
    await call('install_planet');
  } catch (err) {
    finishBuild('failed', err.message);
  }
}

async function setGameFolder(path) {
  try {
    await call('set_game_folder', { path });
    await refreshStatus();
  } catch (err) {
    $('game-folder-state').textContent = err.message;
  }
}

// ------------------------------------------------------------------ search
// Typing filters Geofabrik regions locally; Enter asks OpenStreetMap's Nominatim for towns and
// addresses, once per Enter (its usage policy forbids search-as-you-type).
let searchTimer = null;
function regionItem(p, list) {
  const li = el('li', {}, el('div', { textContent: p.name }), el('div', { className: 'parent', textContent: p.parent || '' }));
  li.onclick = () => { list.hidden = true; $('search').value = p.name; clearArea(); showCard('area'); $('area-km2').textContent = '—'; choosePlace(p, true).then(updateBuildButton); };
  return li;
}
// A found town becomes the selection when it is a sensible map size; an address or a point gets
// a 2 x 2 km box around it; a whole country or state is only shown, to be boxed by hand.
function geoBox(r) {
  let [w, s, e, n] = r.bounds;
  const kmX = (e - w) * 111.32 * Math.cos((s + n) / 2 * Math.PI / 180), kmY = (n - s) * 110.57;
  if (kmX < 2 && kmY < 2) {
    const dy = 1 / 110.57, dx = 1 / (111.32 * Math.cos(r.lat * Math.PI / 180));
    [w, s, e, n] = [r.lon - dx, r.lat - dy, r.lon + dx, r.lat + dy];
  }
  return { box: [w, s, e, n].map(v => +v.toFixed(6)), km2: kmX * kmY };
}
function geoItem(r, list) {
  const [head, ...rest] = r.name.split(', ');
  const li = el('li', {}, el('div', { textContent: head }), el('div', { className: 'parent', textContent: rest.join(', ') }));
  li.onclick = () => {
    list.hidden = true;
    $('search').value = head;
    const { box, km2 } = geoBox(r);
    map.fitBounds([[box[1], box[0]], [box[3], box[2]]], { padding: [40, 40] });
    if (routeDraft) { addRoutePoint(r.lon, r.lat); return; }
    clearArea();
    selectArea({ box }, head);
  };
  return li;
}
$('search').addEventListener('input', () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    const query = $('search').value.trim();
    const list = $('search-results');
    if (!query) { list.hidden = true; return; }
    try {
      const { places } = await call('places', { query, limit: 30 });
      list.replaceChildren(...places.map(p => regionItem(p, list)), el('li', { className: 'muted hint-row', textContent: t('search.enter') }));
      list.hidden = false;
    } catch (err) {
      list.replaceChildren(el('li', { className: 'muted', textContent: err.message }));
      list.hidden = false;
    }
  }, 250);
});
$('search').addEventListener('keydown', async e => {
  if (e.key !== 'Enter') return;
  clearTimeout(searchTimer);
  const query = $('search').value.trim();
  const list = $('search-results');
  if (!query) return;
  list.replaceChildren(el('li', { className: 'muted', textContent: t('search.looking') }));
  list.hidden = false;
  try {
    const [{ results }, { places }] = await Promise.all([call('geocode', { query, lang: LANG }), call('places', { query, limit: 10 })]);
    const rows = [];
    if (results.length) rows.push(el('li', { className: 'group', textContent: t('search.found') }), ...results.map(r => geoItem(r, list)));
    if (places.length) rows.push(el('li', { className: 'group', textContent: t('search.regions') }), ...places.map(p => regionItem(p, list)));
    if (!rows.length) rows.push(el('li', { className: 'muted', textContent: t('search.none') }));
    list.replaceChildren(...rows);
  } catch (err) {
    list.replaceChildren(el('li', { className: 'muted', textContent: err.message }));
  }
});
document.addEventListener('click', e => { if (!e.target.closest('.search')) $('search-results').hidden = true; });

// ------------------------------------------------------------------ layout
function showCard(name) {
  ['empty', 'area', 'route', 'pbf', 'build', 'done', 'edits'].forEach(n => { $(`card-${n}`).hidden = n !== name; });
}

function showSection(name) {
  document.querySelectorAll('.rail-btn[data-section]').forEach(b => b.classList.toggle('active', b.dataset.section === name));
  document.querySelectorAll('[data-panel]').forEach(p => { p.hidden = p.dataset.panel !== name; });
  if (name === 'projects') listProjects();
  if (name === 'ready') listReadyPacks();
  if (name === 'settings') refreshStatus();
}

async function renderRecent() {
  try {
    const { projects } = await call('projects');
    const recent = projects.slice(-4).reverse();
    $('recent').replaceChildren(...(recent.length ? [el('h3', { textContent: t('empty.recent') }),
      el('div', { className: 'chips' }, recent.map(p => Object.assign(el('button', { className: 'chip', textContent: p.title }), { onclick: () => openProject(p.id) })))] : []));
  } catch (err) { /* no projects yet */ }
}

function backFromJob() {
  const back = job && job.back;
  showCard(back || (state.place ? 'area' : 'empty'));
}

// ------------------------------------------------------------------ app update
let updateInfo = null;

function updateErrorText(info) {
  if (!info || !info.error) return '';
  if (info.error === 'swap-failed' || info.error === 'start-failed') return t('update.swapFailed');
  return `${t('update.failed')}: ${info.error}`;
}

function offerNodes(info, inset) {
  const mb = Math.max(1, Math.round((info.size || 0) / 2 ** 20));
  const go = el('button', { className: 'primary', textContent: t('update.go'), disabled: state.building && !state.updating });
  go.onclick = startAppUpdate;
  const later = el('button', { className: 'link', textContent: t('update.later') });
  later.onclick = () => { state.updateHidden = true; $('banner').replaceChildren(); };
  const kids = [
    el('h4', { textContent: t('update.title', info.version || '') }),
    el('p', { textContent: info.reason === 'rebuilt' ? t('update.rebuilt', mb) : t('update.body', mb) }),
  ];
  if (info.error) kids.push(el('p', { textContent: updateErrorText(info) }));
  kids.push(el('div', { className: 'actions' }, go, later));
  return el('div', { className: inset ? 'banner warn in-card' : 'banner warn' }, kids);
}

function progressNodes(inset) {
  const cancel = el('button', { className: 'link', textContent: t('update.cancel') });
  cancel.onclick = () => call('stop').catch(() => {});
  return el('div', { className: inset ? 'banner warn in-card' : 'banner warn' }, [
    el('h4', { textContent: t('update.downloading') }),
    el('p', { className: 'update-progress', textContent: '' }),
    el('div', { className: 'actions' }, cancel),
  ]);
}

function restartNodes(inset) {
  return el('div', { className: inset ? 'banner warn in-card' : 'banner warn' },
    el('h4', { textContent: t('update.restarting') }));
}

function settingsUpdateNode() {
  if (state.updatePhase === 'restart') return restartNodes(true);
  if (state.updating) return progressNodes(true);
  const info = updateInfo;
  if (!info) return null;
  if (info.reason === 'checkout') return el('p', { className: 'muted small', textContent: t('update.checkout') });
  if (info.reason === 'linux') return el('p', { className: 'muted small', textContent: t('update.linux', info.package) });
  if (info.available) return offerNodes(info, true);
  if (info.error) return el('p', { className: 'note bad', textContent: updateErrorText(info) });
  if (state.updateManual && info.reason === 'offline') return el('p', { className: 'note bad', textContent: t('update.offline') });
  if (state.updateManual && info.reason === 'current') return el('p', { className: 'muted small', textContent: t('update.current', info.current || '') });
  return null;
}

function bannerUpdateNode() {
  if (state.updatePhase === 'restart') return restartNodes(false);
  if (state.updating) return progressNodes(false);
  if (state.updateHidden) return null;
  const info = updateInfo;
  if (!info) return null;
  if (info.available) return offerNodes(info, false);
  if (info.error) return el('div', { className: 'banner bad' }, el('p', { textContent: updateErrorText(info) }));
  if (state.updateManual && info.reason === 'offline') return el('div', { className: 'banner bad' }, el('p', { textContent: t('update.offline') }));
  return null;
}

function renderUpdate() {
  const settings = settingsUpdateNode();
  const banner = bannerUpdateNode();
  $('settings-update').replaceChildren(...(settings ? [settings] : []));
  $('check-update').hidden = !!(updateInfo && (updateInfo.reason === 'checkout' || updateInfo.reason === 'linux'));
  if ($('banner').querySelector('.banner.bad') && !banner) return;   // a dead service stays on screen
  $('banner').replaceChildren(...(banner ? [banner] : []));
}

async function checkAppUpdate(manual) {
  state.updateManual = !!manual;
  try {
    updateInfo = await call('app_update');
    if (updateInfo.available) state.updateHidden = false;
    renderUpdate();
  } catch (err) {
    if (manual) {
      updateInfo = { available: false, reason: 'offline', detail: err.message };
      renderUpdate();
    }
  }
}

async function startAppUpdate() {
  if (state.building) return;
  state.updating = true;
  state.updatePhase = 'download';
  state.updateHidden = false;
  setBuilding(true);
  renderUpdate();
  try {
    await call('download_app');
  } catch (err) {
    state.updating = false;
    state.updatePhase = null;
    setBuilding(false);
    updateInfo = Object.assign({}, updateInfo, { error: err.message });
    renderUpdate();
  }
}

function onAppDownloaded(message) {
  if (message.result !== 'complete') {
    state.updating = false;
    state.updatePhase = null;
    setBuilding(false);
    const error = message.result === 'stopped' ? t('build.stopped') : (message.error || t('update.failed'));
    updateInfo = Object.assign({}, updateInfo, { error });
    renderUpdate();
    return;
  }
  state.updatePhase = 'restart';
  renderUpdate();
  call('apply_update', {}, 'app').catch(err => {
    state.updating = false;
    state.updatePhase = null;
    setBuilding(false);
    updateInfo = Object.assign({}, updateInfo, { error: err.message });
    renderUpdate();
  });
}

// ------------------------------------------------------------------ events from the service
listeners.push(message => {
  if (message.event === 'log') {
    appendLog(message.text);
    if (state.updating) document.querySelectorAll('.update-progress').forEach(node => { node.textContent = message.text; });
  } else if (message.event === 'done' && message.job === 'download_app') onAppDownloaded(message);
  else if (message.event === 'part') {
    $('build-part').hidden = false;
    $('build-part').textContent = t('build.part', message.index, message.total, message.name);
    if (job) { job.part = message.index; job.totalParts = message.total; job.done.clear(); job.active = null; }
    document.querySelectorAll('#stages li').forEach(row => { row.classList.remove('done', 'active'); row.querySelector('.t').textContent = ''; });
    drawProgress();
  }
  else if (message.event === 'stage') onStage(message.name, message.seconds);
  else if (message.event === 'bytes') onBytes(message.done, message.total);
  else if (message.event === 'done' && window.EarthEdit && window.EarthEdit.jobDone(message)) return;
  else if (message.event === 'done' && message.result === 'needs_pbf') needsPbf(message);
  else if (message.event === 'done') finishBuild(message.result, message.error, message.path, message.warnings);
  else if (message.event === 'ready') refreshStatus().catch(() => {});
  else if (message.event === 'service_exit') {
    state.updating = false;
    state.updatePhase = null;
    setBuilding(false);
    $('banner').replaceChildren(el('div', { className: 'banner bad' }, el('p', { textContent: t(window.EARTHNG_WEB ? 'service.downWeb' : 'service.down') })));
  }
});

// ------------------------------------------------------------------ wiring
document.querySelectorAll('.rail-btn[data-section]').forEach(b => { b.onclick = () => showSection(b.dataset.section); });
$('tool-box').onclick = () => { if (routeDraft) cancelRoute(); setMode('box'); };
$('tool-route').onclick = startRoute;
$('edit-route').onclick = startRoute;
$('route-import').onclick = () => $('route-file').click();
$('route-file').onchange = e => { importRoute(e.target.files[0]); e.target.value = ''; };
$('route-undo').onclick = () => { if (routeDraft) { routeDraft.points.pop(); refreshRouteDraft(); } };
$('route-use').onclick = useRoute;
$('route-cancel').onclick = cancelRoute;
$('tool-edit').onclick = () => setMode('edit');
$('empty-draw').onclick = () => { if (state.mode !== 'box') setMode('box'); };
$('area-clear').onclick = clearArea;
$('build').onclick = () => build(false);
$('pbf-go').onclick = () => build(true);
$('pbf-back').onclick = () => showCard(state.place ? 'area' : 'empty');
$('save-project').onclick = () => saveProject(false);
$('stop').onclick = () => call('stop').catch(() => {});
$('build-back').onclick = backFromJob;
$('build-retry').onclick = () => (job && job.kind === 'install_planet' ? installPlanet() : job && job.kind === 'install_addons' ? installAddons()
  : job && job.kind === 'install_ready_pack' ? installReadyPack(job.pack)
  : job && job.kind === 'install_published' ? installPublished(job.items, job.name, job)
  : build(!!(job && job.allowPbf)));
$('open-mods').onclick = () => call('open_folder', { which: 'mods' }).catch(() => {});
$('launch-game').onclick = () => call('open_url', { url: 'steam://rungameid/284160' }, 'app').catch(() => {});
$('ready-download').onclick = downloadOffer;
$('ready-whole').onclick = downloadOfferWhole;
$('done-another').onclick = () => { if (job && (job.kind === 'install_ready_pack' || job.fromReady)) showSection('ready'); else if (job && (job.kind === 'install_planet' || job.kind === 'install_addons')) backFromJob(); else clearArea(); };
$('open-home').onclick = () => call('open_folder', { which: 'home' }).catch(() => {});
$('planet-install').onclick = installPlanet;
$('check-update').onclick = () => checkAppUpdate(true);
$('game-folders').onchange = e => setGameFolder(e.target.value);
$('game-folder-set').onclick = () => setGameFolder($('game-folder').value.trim());
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (routeDraft) { cancelRoute(); return; }
  if (dragStart) { dragStart = null; dragLayer?.remove(); dragLayer = null; }
  if (state.mode) setMode(state.mode);
});
$('lang').onclick = () => {
  LANG = LANG === 'uk' ? 'en' : 'uk';
  try { localStorage.setItem('lang', LANG); } catch (e) { /* storage off */ }
  $('lang').textContent = LANG === 'uk' ? 'УК' : 'EN';
  applyI18n(); renderOptions(); drawEdits(); setMode(state.mode); setMode(state.mode);
  refreshStatus().catch(() => {}); renderRecent(); renderUpdate();
  if (!document.querySelector('[data-panel="ready"]').hidden) listReadyPacks();
  if (state.selection || state.place) $('area-title').textContent = areaName();
  if (state.offer) renderOffer();
};
$('lang').textContent = LANG === 'uk' ? 'УК' : 'EN';
applyI18n();
drawEdits();
showCard('empty');
refreshStatus().catch(() => {});
checkAppUpdate(false);
renderRecent();
