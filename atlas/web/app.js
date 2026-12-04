'use strict';

// Fixed data from Python: live means a server hosts the page and saves what is changed on it,
// kindGroups is {group: {kind: [name, icon]}} for the catalog, biomes is {biome: name}, emptyExtent
// is the frame of a world with no map, labelOffset is where the label of a map marker goes unless
// the marker says otherwise, limits are the longest texts the server takes: {text, kindName, kindIcon}.
// texts is the dictionary of the language the page speaks, language its code, languages {code: name};
// theme is the id of the theme shown, themes {id: name}.
const { live, kindGroups, biomes, emptyExtent, labelOffset, limits, texts, language, languages, theme, themes } = window.ATLAS;

// The scene is everything the server tells about the world, and the only source of it:
//   world, worlds   the name of this world and of every world there is
//   revision        what a change must be made against; etag changes when there is news to fetch
//   undo, redo      how many changes of the map can be undone and redone
//   extent, home    the "whole map" frame [x, y, w, h], and [x, y] of the home marker or null
//   land, pins, legend, count   the drawing, ready to insert, and the number of islands
//   areas           the datasets themselves, in file order
//   markers         personal markers; customKinds is {kind: [name, icon]} added to this world
//   error           instead of everything from extent on, when the files of the world cannot be read
// applyScene() puts a scene on the page and into the variables below.
let scene = null;
let extent = null;
let home = null;
let areas = [];
let personal = [];
let customKinds = {};
let kinds = {};

const SVG_NS = 'http://www.w3.org/2000/svg';
const EXPORT_KEY = 'valheim-atlas-changes-v3:';
const POLL_MS = 2000;
const ATTEMPTS = 3; // times a change is made again after the world turned out to have changed
const VERTEX_RADIUS = 10; // px around a draft point that grab it
const SAMPLE_STEP = 40;   // map units between the points taken along a hand-written outline
const MAX_PEAKS = 40;
const ZOOM_STEP = 1.4;
const PAN_STEP = 85;
const HOME_ZOOM = 2.7;
const DRAG_THRESHOLD = 5; // px of movement before a press becomes a drag

const $ = (selector) => document.querySelector(selector);

// A text of the dictionary, with {name} filled in from params.
function t(key, params = {}) {
  return texts[key].replace(/\{(\w+)\}/g, (_, name) => params[name]);
}

const map = $('#map');
const waterRects = [$('#waterBase'), $('#water')];
const markerLayer = $('#markerLayer');
const dialog = $('#markerDialog');
const kindInput = $('#markerKind');
const nameInput = $('#markerName');
const doneInput = $('#markerDone');
const addButton = $('#add');

// panel is the side panel that is open: 'filters', 'draw', 'worlds' or null; fitted says the whole
// map has been brought into view once, after which the view is the user's.
const view = { cx: 0, cy: 0, scale: 1, visible: true, panel: null, fitted: false };
const filters = { hiddenKinds: new Set(), hideDone: false };
// map is null for a personal marker, or {areaId, islandId, marker} for a marker of a dataset.
// kind is the kind of the marker being edited; busy says a new kind is being saved for it.
const editor = { id: null, kind: null, position: null, map: null, busy: false };
// Requests go to the server one at a time: queue is the tail of that line, waiting counts what is in
// it, changing counts the changes among them. pending holds the changes of personal markers the
// server has not confirmed, oldest first: {op: 'marker', marker} or {op: 'delete_marker', id}; the
// markers on the page are those of the scene with these applied (a standalone page keeps them for
// good). failed says a change of a marker did not get through, or could not be kept by the browser; offline says the server did not answer when last asked for news.
const sync = { queue: Promise.resolve(), waiting: 0, changing: 0, pending: [], failed: false, offline: false };
// tool: 'island' | 'region' | 'marker' | 'edit' | 'erase' | null. area is the id of the area new islands
// go to. draft: {kind, area, island, was, points, saving} or null; was tells an edit of an existing
// shape from a new one: it is that shape as it was when loaded (see shapeOf).
// undo/redo hold earlier point lists of the draft; hover is the cursor while drawing a new shape.
// error is what the hint under the tools says instead of the usual advice.
const draw = { tool: null, area: null, draft: null, undo: [], redo: [], hover: null, error: null };
const pointers = new Map(); // pointerId -> [x, y] in map pixels
// The press of the first pointer: {id, button, start, moved, hit, vertex}, plus what it grabbed:
// a personal marker {marker, offset}, or a dataset marker {mapMarker, labelOnly, shift}.
let gesture = null;
let lastTouch = null;
let placing = false;

// ---------- Helpers ----------

const clamp = (value, lo, hi) => Math.max(lo, Math.min(hi, value));
const round2 = (value) => Math.round(value * 100) / 100;
const markerById = (id) => personal.find((m) => m.id === id);
// A kind the atlas does not know is still a marker: a plain pin named after the kind.
const kindOf = (kind) => kinds[kind] ?? [kind, '📍'];

function svgElement(tag, attrs = {}, text = null) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attrs)) el.setAttribute(name, value);
  if (text !== null) el.textContent = text;
  return el;
}

// ---------- View: zoom and position ----------

function viewportSize() {
  return [Math.max(1, map.clientWidth), Math.max(1, map.clientHeight)];
}

function fitScale() {
  const [w, h] = viewportSize();
  return Math.min(w / extent[2], h / extent[3]);
}

function clampScale(scale) {
  const fit = fitScale();
  return clamp(scale, fit / 8, Math.max(fit * 60, 4));
}

function toLocal(e) {
  const rect = map.getBoundingClientRect();
  return [e.clientX - rect.left, e.clientY - rect.top];
}

function toWorld(e) {
  const [x, y] = toLocal(e);
  const [w, h] = viewportSize();
  return [round2(view.cx + (x - w / 2) / view.scale), round2(view.cy + (y - h / 2) / view.scale)];
}

function paint() {
  const [w, h] = viewportSize();
  view.scale = clampScale(view.scale);
  const box = [view.cx - w / 2 / view.scale, view.cy - h / 2 / view.scale, w / view.scale, h / view.scale];
  map.setAttribute('viewBox', box.join(' '));
  for (const rect of waterRects) {
    ['x', 'y', 'width', 'height'].forEach((attr, i) => rect.setAttribute(attr, box[i]));
  }
  const zoomPercent = Math.round(view.scale / fitScale() * 100);
  $('#status').textContent = t(view.visible ? 'status.markers' : 'status.hidden', { zoom: zoomPercent, count: personal.length });
  scaleMarkers();
}

function fit() {
  view.cx = extent[0] + extent[2] / 2;
  view.cy = extent[1] + extent[3] / 2;
  view.scale = fitScale();
  paint();
}

function zoom(factor, px, py) {
  const [w, h] = viewportSize();
  px ??= w / 2;
  py ??= h / 2;
  const next = clampScale(view.scale * factor);
  const shift = 1 / view.scale - 1 / next; // the point under the cursor stays put
  view.cx += (px - w / 2) * shift;
  view.cy += (py - h / 2) * shift;
  view.scale = next;
  paint();
}

function pan(dx, dy) {
  view.cx -= dx / view.scale;
  view.cy -= dy / view.scale;
  paint();
}

function goHome() {
  [view.cx, view.cy] = home;
  view.scale = Math.max(view.scale, fitScale() * HOME_ZOOM);
  paint();
}

// ---------- Personal markers: rendering and filters ----------

function setMarkersVisible(visible) {
  view.visible = visible;
  for (const layer of [$('#markers'), markerLayer]) layer.style.display = visible ? '' : 'none';
  $('#toggle').setAttribute('aria-pressed', String(!visible));
  paint();
}

function buildMarker(m) {
  const [kindLabel, icon] = kindOf(m.kind);
  const width = clamp(Array.from(m.label).length * 9 + 22, 54, 850);
  const passive = { 'pointer-events': 'none' };
  const frame = { 'stroke-width': 1.4, class: 'marker-hit' };
  const body = svgElement('g', { opacity: m.done ? 0.55 : 1 });
  body.append(
    svgElement('circle', { ...frame, r: 13, style: 'fill: var(--paper); stroke: var(--marker-line)' }),
    svgElement('text', { ...passive, y: 5, 'font-size': 16, 'text-anchor': 'middle' }, icon),
    svgElement('rect', { ...frame, x: -width / 2, y: 17, width, height: 25, rx: 5, style: 'fill: var(--paper); stroke: var(--line)', 'stroke-width': 1.1 }),
    svgElement('text', {
      ...passive, x: 0, y: 34, 'font-size': 14, 'font-weight': 600, style: 'fill: var(--ink)',
      'text-anchor': 'middle', 'text-decoration': m.done ? 'line-through' : 'none',
    }, m.label),
  );
  if (m.done) {
    body.append(svgElement('path', { ...passive, d: 'M-10 -10 L10 10 M10 -10 L-10 10', style: 'stroke: var(--danger)', 'stroke-width': 2.8 }));
  }
  const group = svgElement('g', { class: 'user-marker', 'data-id': m.id, 'data-kind': m.kind });
  group.append(body, svgElement('title', {}, t('marker.title', { label: m.label, kind: kindLabel })));
  return group;
}

function legendRow([label, icon]) {
  const row = document.createElement('div');
  row.className = 'legend-row';
  row.innerHTML = '<span class="legend-emoji"></span><span></span>';
  row.firstChild.textContent = icon;
  row.lastChild.textContent = label;
  return row;
}

function drawMarkers() {
  markerLayer.replaceChildren(...personal.map(buildMarker));
  $('#markerLegend').replaceChildren(...usedKinds(personal.map((m) => m.kind)).map((kind) => legendRow(kindOf(kind))));
  const onMap = [...document.querySelectorAll('#markers .marker')].map((el) => el.dataset.kind);
  $('#filterList').replaceChildren(...usedKinds([...onMap, ...personal.map((m) => m.kind)]).map(filterRow));
  scaleMarkers();
  applyFilters();
}

// Markers keep a readable on-screen size at any map zoom.
function scaleMarkers() {
  const factor = 1 / clamp(view.scale, 0.5, 3);
  for (const group of markerLayer.children) {
    const m = markerById(group.dataset.id);
    if (m) group.setAttribute('transform', `translate(${m.position[0]} ${m.position[1]}) scale(${factor})`);
  }
}

function applyFilters() {
  for (const group of document.querySelectorAll('#markers .marker, #markerLayer .user-marker')) {
    const done = group.dataset.id && markerById(group.dataset.id)?.done;
    const hidden = filters.hiddenKinds.has(group.dataset.kind) || (filters.hideDone && done);
    group.style.display = hidden ? 'none' : '';
  }
}

// The given kinds without repeats: the known ones in catalog order, then the rest.
function usedKinds(list) {
  const used = new Set(list);
  return [...Object.keys(kinds).filter((kind) => used.has(kind)), ...[...used].filter((kind) => !kinds[kind])];
}

// The filter panel lists only the kinds that are on the map.
function filterRow(kind) {
  const [name, icon] = kindOf(kind);
  const label = document.createElement('label');
  const box = document.createElement('input');
  box.type = 'checkbox';
  box.dataset.kind = kind;
  box.checked = !filters.hiddenKinds.has(kind);
  box.onchange = () => {
    if (box.checked) filters.hiddenKinds.delete(kind);
    else filters.hiddenKinds.add(kind);
    applyFilters();
  };
  label.append(box, `${icon} ${name}`);
  return label;
}

function listKinds() {
  const groups = Object.entries({ ...kindGroups, [t('kinds.own')]: customKinds }).filter(([, group]) => Object.keys(group).length);
  const chosen = kindInput.value;
  kindInput.replaceChildren(...groups.map(([title, group]) => {
    const element = document.createElement('optgroup');
    element.label = title;
    element.append(...Object.entries(group).map(([kind, [name, icon]]) => new Option(`${icon} ${name}`, kind)));
    return element;
  }));
  // A new kind is saved to the world folder, so the standalone page cannot add one.
  if (live) kindInput.append(new Option(t('kinds.new'), ''));
  // The marker being edited may be of a kind the atlas does not know: it keeps that kind.
  if (editor.kind && !kinds[editor.kind]) kindInput.append(new Option(kindOf(editor.kind).reverse().join(' '), editor.kind));
  kindInput.value = chosen; // the list may be redrawn under an open editor
}

function showNewKind() {
  const adding = !kindInput.value;
  $('#newKind').hidden = !adding;
  $('#kindLabel').required = $('#kindIcon').required = adding;
  if (!adding) nameInput.placeholder = kindOf(kindInput.value)[0];
}

// Adds the kind typed into the editor to this world and selects it; false if it could not be saved.
async function createKind() {
  try {
    const [label, icon] = [$('#kindLabel').value, $('#kindIcon').value];
    kindInput.value = (await change('new_kind', () => ({ label, icon }))).kind;
  } catch (e) {
    $('#dialogError').textContent = t('save.not_saved', { reason: e.message });
    return false;
  }
  showNewKind();
  return true;
}

// ---------- Marker editor ----------

function setPlacing(value) {
  placing = value;
  map.classList.toggle('placing', value);
  addButton.setAttribute('aria-pressed', String(value));
  addButton.textContent = t(value ? 'tools.pick' : 'tools.add');
}

// position is in world coordinates; without it the marker's own is used.
function openEditor(marker, position, map = null) {
  if (dialog.open || scene.error) return;
  setPlacing(false);
  Object.assign(editor, { id: marker?.id ?? null, kind: marker?.kind ?? null, position: position ?? [...marker.position], map });
  nameInput.setCustomValidity('');
  $('#dialogError').textContent = '';
  listKinds();
  kindInput.value = marker?.kind ?? 'poi';
  $('#kindLabel').value = $('#kindIcon').value = '';
  showNewKind();
  nameInput.value = marker?.label ?? '';
  doneInput.checked = !!marker?.done;
  $('#markerDoneRow').hidden = !!map;
  $('#dialogTitle').textContent = t(`dialog.${marker ? 'edit' : 'new'}_${map ? 'map_marker' : 'marker'}`);
  const [x, y] = editor.position.map((v) => v.toFixed(1));
  $('#dialogPosition').textContent = t('dialog.position', { x, y });
  $('#deleteMarker').hidden = !marker;
  dialog.showModal();
  nameInput.focus();
}

function newId(prefix) {
  return prefix + (crypto.randomUUID?.() ?? (Date.now().toString(36) + Math.random().toString(36).slice(2)));
}

async function submitEditor(e) {
  e.preventDefault();
  const label = nameInput.value.trim();
  if (!label) {
    nameInput.setCustomValidity(t('dialog.enter_label'));
    nameInput.reportValidity();
    return;
  }
  if (editor.busy) return; // a second Enter while the new kind is being saved
  $('#dialogError').textContent = '';
  if (!kindInput.value) {
    editor.busy = true;
    const made = await createKind();
    editor.busy = false;
    if (!made) return;
  }
  dialog.close();
  if (editor.map) {
    // An existing marker stays where it is: the place is given only for a new one.
    return saveMapMarker(editor.map, { kind: kindInput.value, label }, editor.id ? undefined : editor.position);
  }
  // Whatever else the marker holds, written by hand, stays with it.
  const marker = {
    ...markerById(editor.id), id: editor.id ?? newId('m_'), kind: kindInput.value, label,
    position: editor.position, done: doneInput.checked,
  };
  filters.hiddenKinds.delete(marker.kind);
  setMarkersVisible(true);
  changeMarker({ op: 'marker', marker });
}

function deleteEdited() {
  if (!editor.id || !confirm(t('marker.delete_confirm'))) return;
  dialog.close();
  if (editor.map) return saveMapMarker(editor.map, null);
  changeMarker({ op: 'delete_marker', id: editor.id });
}

// ---------- The world: what the server tells, and the one way to change it ----------

function report(message, isError = false, retry = false) {
  const el = $('#saveState');
  el.hidden = false;
  el.classList.toggle('error', isError);
  $('#saveMessage').textContent = message;
  $('#retrySave').hidden = !retry;
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const body = await response.json().catch(() => null); // an answer that is not ours has no JSON
  if (!response.ok) throw Object.assign(Error(body?.error ?? t('error.http', { status: response.status })), { status: response.status });
  return body;
}

// Runs a job after everything queued before it, whether those went well or not.
function queued(job) {
  sync.waiting++;
  const result = sync.queue.then(job).finally(() => sync.waiting--);
  sync.queue = result.catch(() => {});
  return result;
}

// One change of the world. Its content is made when its turn comes, from the scene the page holds
// by then, and it is sent against the revision of that scene; the scene it leaves is put on the
// page before the next request starts. If the world turns out to have been changed elsewhere, the
// page catches up and the change is made anew from what is there now: a builder that no longer
// finds what it was about gives up (see found), so nothing is ever written over unseen.
function change(op, make = () => ({})) {
  sync.changing++;
  return queued(async () => {
    for (let attempt = 1; ; attempt++) {
      if (scene.error) throw Error(t('error.unreadable'));
      try {
        const reply = await postJson('/api/change', { world: scene.world, base: scene.revision, op, ...make() });
        applyScene(reply.scene);
        return reply;
      } catch (e) {
        if (e.status === 404 || e.status === 409) await refresh();
        if (e.status !== 409 || attempt === ATTEMPTS) throw e;
      }
    }
  }).finally(() => sync.changing--);
}

// What a builder of a change looked for and did not find as it was: the world has changed since.
function found(value) {
  if (!value) throw Error(t('error.gone'));
  return value;
}

// The personal markers as this page has them: those of the scene, with every change the server
// has not confirmed yet applied on top.
function withPending(markers) {
  let list = structuredClone(markers);
  for (const { op, marker, id } of sync.pending) {
    if (op === 'delete_marker') list = list.filter((m) => m.id !== id);
    else if (list.some((m) => m.id === marker.id)) list = list.map((m) => (m.id === marker.id ? marker : m));
    else list.push(marker);
  }
  return list;
}

function showMarkers() {
  personal = withPending(scene.markers ?? []);
  drawMarkers();
  paint();
}

// A standalone page keeps its changes in the browser, under the name of the world; they are
// applied to the markers of the file each time it is opened. Only the last change of a marker matters.
function storePending() {
  const last = new Map(sync.pending.map((entry) => [entry.id ?? entry.marker.id, entry]));
  sync.pending = [...last.values()];
  try {
    localStorage.setItem(EXPORT_KEY + scene.world, JSON.stringify(sync.pending));
    sync.failed = false;
    report(t('save.browser'));
  } catch (e) {
    sync.failed = true;
    report(t('save.not_saved', { reason: e.message }), true);
  }
}

// Sends one pending change of a personal marker; it stays pending until the server has taken it.
async function sendMarker(entry) {
  report(t('save.saving'));
  try {
    await change(entry.op, () => (entry.op === 'marker' ? { marker: entry.marker } : { id: entry.id }));
  } catch (e) {
    // Refused as invalid, or about a world that is gone: sending it again cannot help.
    const final = e.status === 400 || e.status === 404;
    if (!final) {
      sync.failed = true;
      return report(t('save.not_saved', { reason: e.message }), true, true);
    }
    sync.pending = sync.pending.filter((other) => other !== entry);
    showMarkers();
    return report(t('save.not_saved', { reason: e.message }), true);
  }
  sync.pending = sync.pending.filter((other) => other !== entry);
  if (!sync.pending.length) {
    sync.failed = false;
    report(t('save.saved'));
  }
}

// Changes a personal marker: on the page at once, on the server as soon as its turn comes.
function changeMarker(entry) {
  if (!sync.pending.includes(entry)) sync.pending.push(entry);
  showMarkers();
  return live ? sendMarker(entry) : storePending();
}

function retryMarkers() {
  sync.failed = false;
  for (const entry of [...sync.pending]) sendMarker(entry);
}

// What a shape is as far as editing goes. An edit, or an erasure, is of the shape as it was when
// picked; regions have no ids, so this is also how one is found again in its island.
function shapeOf(shape) {
  return JSON.stringify([shape.biome, shape.name ?? null, shape.outline ?? shape.path, shape.points ?? null]);
}

function regionAt(island, was) {
  return (island.regions ?? []).findIndex((region) => shapeOf(region) === was);
}

// Whether the shape being drawn or edited still has what it belongs to, and is of what it was.
function draftHolds() {
  const { kind, area: areaId, island: islandId, was } = draw.draft;
  if (!areaId) return true;
  const island = islandById(areaById(areaId)?.islands ?? [], islandId);
  if (!island) return !islandId && !!areaById(areaId);
  return !was || (kind === 'island' ? shapeOf(island) === was : regionAt(island, was) >= 0);
}

// Puts a scene on the page. What the user is doing stays: the view, the open panel, the tool,
// the filters, markers not saved yet, and the shape being drawn as long as what it belongs to is there.
function applyScene(next) {
  scene = next;
  extent = next.extent ?? emptyExtent;
  home = next.home ?? null;
  areas = next.areas ?? [];
  // A press in progress goes on, but a map marker being dragged is let go: its drawing is replaced.
  if (gesture) Object.assign(gesture, { mapMarker: null, shift: null });
  $('#land').innerHTML = next.land ?? '';
  $('#markers').innerHTML = next.pins ?? '';
  $('#mapLegend').innerHTML = next.legend ?? '';
  $('#worldTitle').textContent = t('world.line', { world: next.world, count: next.count ?? 0 });
  $('#problem').hidden = !next.error;
  $('#problemText').textContent = next.error ?? '';
  $('#home').disabled = !home;
  addButton.disabled = !!next.error;
  if (next.error) setPlacing(false);
  setKinds(next.customKinds ?? {});
  listAreas();
  listWorlds();
  // While the world cannot be read nothing is known about it, so a shape in progress is kept; and a
  // shape on its way to the server is the one change it must not be measured against.
  if (draw.draft && !draw.draft.saving && !next.error && !draftHolds()) {
    setTool(draw.tool);
    drawError(t('draw.put_away'));
  }
  personal = withPending(next.markers ?? []);
  drawMarkers();
  if (view.fitted) paint();
  else fit();
  view.fitted ||= !next.error;
  renderDraft(true);
}

function setKinds(custom) {
  customKinds = custom;
  // No prototype: a kind may be called "constructor", and must not be found where there is none.
  kinds = Object.assign(Object.create(null), ...Object.values(kindGroups), custom);
  listKinds();
}

// Fetches the scene if there is news in it.
async function refresh() {
  const response = await fetch('/api/scene?world=' + encodeURIComponent(scene.world), {
    headers: { 'If-None-Match': scene.etag },
  });
  if (response.status === 404) location.href = '/'; // the world was renamed or deleted elsewhere
  else if (response.ok) applyScene(await response.json());
  else if (response.status !== 304) throw Error('HTTP ' + response.status);
}

// The page follows what other pages and hand edits do to the world: it asks for news every
// POLL_MS and when its window gets the focus, but never under the user's hands. A server that
// does not answer is said so, once, and so is its return.
function poll() {
  if (document.hidden || gesture || dialog.open || sync.waiting) return;
  queued(refresh).then(() => false, () => true).then((offline) => {
    if (offline === sync.offline) return;
    sync.offline = offline;
    report(t(offline ? 'save.offline' : 'save.online'), offline);
  });
}

// ---------- Worlds ----------

function listWorlds() {
  const names = scene.worlds ?? [];
  $('#world').replaceChildren(...names.map((name) => new Option(name)));
  $('#world').value = scene.world;
  $('#worldDelete').disabled = names.length < 2;
}

// The language is the atlas's, not the page's: it is noted next to the worlds, and the page is
// made again in it, since much of what it shows is drawn by the server.
async function chooseLanguage(code) {
  try {
    await queued(() => postJson('/api/settings', { language: code }));
    location.reload();
  } catch (e) {
    $('#language').value = language;
    $('#worldHint').classList.add('error');
    $('#worldHint').textContent = e.message;
  }
}

// Every theme is in the page already, so the colours change at once; then the choice is noted.
async function chooseTheme(id) {
  const shown = document.documentElement.dataset.theme;
  document.documentElement.dataset.theme = id;
  try {
    await queued(() => postJson('/api/settings', { theme: id }));
  } catch (e) {
    document.documentElement.dataset.theme = $('#theme').value = shown;
    $('#worldHint').classList.add('error');
    $('#worldHint').textContent = e.message;
  }
}

function openWorld(name) {
  location.href = '/?world=' + encodeURIComponent(name);
}

// Creates, renames or deletes a world, then opens the world the server names.
async function changeWorlds(op, name, to) {
  try {
    openWorld((await queued(() => postJson('/api/worlds', { op, name, to }))).world);
  } catch (e) {
    $('#worldHint').classList.add('error');
    $('#worldHint').textContent = e.message;
  }
}

function newWorld() {
  const name = prompt(t('world.new_prompt'))?.trim();
  if (name) changeWorlds('create', name);
}

function renameWorld() {
  const name = prompt(t('world.name_prompt'), scene.world)?.trim();
  if (name && name !== scene.world) changeWorlds('rename', scene.world, name);
}

function deleteWorld() {
  const sure = t('world.delete_confirm', { world: scene.world });
  if (confirm(sure)) changeWorlds('delete', scene.world);
}

// ---------- Drawing: islands and biome regions ----------

const areaById = (id) => areas.find((area) => area.id === id);
const islandById = (islands, id) => islands.find((island) => island.id === id);

// A closed curve through the midpoints of the polygon sides: smooth, and never outside the points.
function smoothPath(points) {
  const mid = (a, b) => `${round2((a[0] + b[0]) / 2)} ${round2((a[1] + b[1]) / 2)}`;
  const curves = points.map((p, i) => `Q${p[0]} ${p[1]} ${mid(p, points[(i + 1) % points.length])}`);
  return `M${mid(points[points.length - 1], points[0])} ${curves.join(' ')}Z`;
}

function drawHint() {
  const { tool, draft } = draw;
  if (!tool) return t('hint.none');
  if (tool === 'erase') return t('hint.erase');
  if (tool === 'marker') return t('hint.marker');
  if (tool === 'edit' && !draft) return t('hint.edit_pick');
  if (tool === 'edit') return t('hint.edit');
  if (tool === 'region' && !draft.points.length) return t('hint.region_start');
  return t('hint.points');
}

// keepError leaves an error message in the hint: the cursor moving over the map is no reason to drop it.
function renderDraft(keepError = false) {
  if (!keepError) draw.error = null;
  const points = draw.draft?.points ?? [];
  const outline = draw.hover && points.length ? [...points, draw.hover] : points;
  const line = outline.map((p, i) => (i ? 'L' : 'M') + p.join(' ')).join(' ');
  $('#draftShape').setAttribute('d', outline.length > 2 ? smoothPath(outline) : line);
  $('#draftPoints').setAttribute('d', points.map((p) => `M${p.join(' ')}h0`).join(' '));
  $('#drawFinish').disabled = points.length < 3;
  $('#drawCancel').disabled = !draw.tool;
  $('#drawName').hidden = draw.draft?.kind !== 'island';
  $('#drawBiome').hidden = !['island', 'region', 'edit'].includes(draw.tool);
  const stepping = draftSteps();
  $('#drawUndo').disabled = !(stepping ? draw.undo.length : scene.undo);
  $('#drawRedo').disabled = !(stepping ? draw.redo.length : scene.redo);
  $('#drawHint').classList.toggle('error', !!draw.error);
  $('#drawHint').textContent = draw.error ?? drawHint();
}

function setTool(tool) {
  const fresh = tool === 'island' || tool === 'region';
  Object.assign(draw, {
    tool, undo: [], redo: [], hover: null,
    draft: fresh ? { kind: tool, area: null, island: null, was: null, points: [] } : null,
  });
  for (const button of document.querySelectorAll('#drawPanel [data-tool]')) {
    button.setAttribute('aria-pressed', String(button.dataset.tool === tool));
  }
  map.classList.toggle('placing', !!tool);
  if (gesture) gesture.vertex = -1; // a point being dragged belonged to the shape that is put away
  if (fresh) $('#drawName').value = '';
  if (tool === 'marker') setMarkersVisible(true);
  renderDraft();
}

// One side panel at a time: 'filters', 'draw', 'worlds', or null for none. The tools belong to the
// draw panel, so whenever the panel changes the tool is put away.
function setPanel(open) {
  view.panel = open;
  for (const [button, panel] of Object.entries({ filters: '#filterPanel', draw: '#drawPanel', worlds: '#worldPanel' })) {
    $(panel).hidden = button !== open;
    $('#' + button).setAttribute('aria-expanded', String(button === open));
  }
  $('#worldHint').textContent = '';
  if (open) setPlacing(false);
  setTool(null);
}

function togglePanel(name) {
  setPanel(view.panel === name ? null : name);
}

function setPoints(points) {
  draw.undo.push(draw.draft.points);
  draw.redo = [];
  draw.draft.points = points;
  renderDraft();
}

function vertexAt(e) {
  const at = toWorld(e);
  const near = (p) => Math.hypot(p[0] - at[0], p[1] - at[1]) * view.scale < VERTEX_RADIUS;
  return draw.draft ? draw.draft.points.findIndex(near) : -1;
}

// Where a new point goes in a closed outline: after the start of the side closest to it.
function insertIndex(points, at) {
  const distance = (a, b) => {
    const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
    const t = clamp(((at[0] - a[0]) * dx + (at[1] - a[1]) * dy) / (dx * dx + dy * dy || 1), 0, 1);
    return Math.hypot(at[0] - a[0] - t * dx, at[1] - a[1] - t * dy);
  };
  const distances = points.map((p, i) => distance(p, points[(i + 1) % points.length]));
  return distances.indexOf(Math.min(...distances)) + 1;
}

// The island or region under an element of the map, with the path that draws its outline.
function shapeAt(hit) {
  const island = hit.closest('#land [data-island]');
  if (!island) return null;
  const region = hit.closest('[data-region]');
  return {
    areaId: island.closest('[data-dataset]').dataset.dataset, islandId: island.dataset.island,
    region: region?.dataset.region, path: (region ?? island).querySelector(':scope > path'),
  };
}

// Points for an outline written by hand: it has none, so they are taken along its path.
function samplePath(path) {
  const length = path.getTotalLength();
  const count = clamp(Math.round(length / SAMPLE_STEP), 8, 60);
  return Array.from({ length: count }, (_, i) => {
    const { x, y } = path.getPointAtLength(length * i / count);
    return [round2(x), round2(y)];
  });
}

// Datasets keep coordinates relative to their origin; the draft lives in world coordinates.
function shiftPoints(points, [dx, dy], sign) {
  return points.map(([x, y]) => [round2(x + sign * dx), round2(y + sign * dy)]);
}

function editShape({ areaId, islandId, region, path }) {
  const area = areaById(areaId);
  const island = islandById(area.islands, islandId);
  const shape = region === undefined ? island : island.regions[region];
  draw.draft = {
    kind: region === undefined ? 'island' : 'region', area: areaId, island: islandId, was: shapeOf(shape),
    points: shiftPoints(shape.points ?? samplePath(path), area.origin, 1),
  };
  $('#drawBiome').value = shape.biome;
  $('#drawName').value = island.name ?? '';
  renderDraft();
}

function eraseShape({ areaId, islandId, region }) {
  if (!confirm(t(region === undefined ? 'island.delete_confirm' : 'region.delete_confirm'))) return;
  const picked = islandById(areaById(areaId).islands, islandId);
  const was = shapeOf(region === undefined ? picked : picked.regions[region]);
  commitArea(() => {
    const area = structuredClone(found(areaById(areaId)));
    const island = found(islandById(area.islands, islandId));
    if (region === undefined) area.islands = area.islands.filter((other) => other !== found(shapeOf(island) === was && island));
    else island.regions.splice(found(regionAt(island, was) + 1) - 1, 1);
    return area;
  });
}

// The dataset marker drawn by an element of the map, with the island that holds it.
function mapMarkerAt(element) {
  const area = areaById(element.closest('[data-dataset]').dataset.dataset);
  const holds = (island) => island.markers?.find((m) => m.id === element.dataset.marker);
  const island = area.islands.find(holds);
  return { areaId: area.id, islandId: island.id, marker: holds(island) };
}

// changes is null to delete the marker; position, in world coordinates, is given when it changes.
function saveMapMarker({ areaId, islandId, marker: old }, changes, position) {
  return commitArea(() => {
    const area = structuredClone(found(areaById(areaId)));
    const island = found(islandById(area.islands, islandId));
    const markers = island.markers ?? [];
    const id = old?.id ?? newId('k_');
    const next = changes && { ...(old ? found(markers.find((m) => m.id === id)) : { id }), ...changes };
    if (next && position) [next.position] = shiftPoints([position], area.origin, -1);
    island.markers = old ? markers.flatMap((m) => (m.id !== old.id ? [m] : next ? [next] : [])) : [...markers, next];
    return area;
  });
}

function markerClick(e, hit) {
  const drawn = hit.closest('#markers .marker');
  if (drawn) {
    const found = mapMarkerAt(drawn);
    return openEditor(found.marker, shiftPoints([found.marker.position], areaById(found.areaId).origin, 1)[0], found);
  }
  const shape = shapeAt(hit);
  if (shape) openEditor(null, toWorld(e), { areaId: shape.areaId, islandId: shape.islandId });
}

function insidePolygon([x, y], points) {
  let inside = false;
  points.forEach(([ax, ay], i) => {
    const [bx, by] = points[(i + 1) % points.length];
    if ((ay > y) !== (by > y) && x < ax + (y - ay) * (bx - ax) / (by - ay)) inside = !inside;
  });
  return inside;
}

// Snowy peaks for a mountain region, as [x, y, half-width, height] with (x, y) the summit:
// a staggered grid of them, kept where a whole peak with some room around it fits inside.
function placePeaks(points) {
  const [xs, ys] = [0, 1].map((axis) => points.map((p) => p[axis]));
  const [x0, y0, x1, y1] = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  const w = clamp(Math.min(x1 - x0, y1 - y0) * 0.22, 8, 30);
  const h = w * 1.6;
  const peaks = [];
  for (let row = 0, y = y0; y + h < y1; row++, y += h) {
    for (let x = x0 + w + (row % 2) * w * 1.35; x + w < x1; x += w * 2.7) {
      const room = [[x, y - h * 0.2], [x - w * 1.2, y + h * 1.1], [x + w * 1.2, y + h * 1.1]];
      if (room.every((corner) => insidePolygon(corner, points))) peaks.push([x, y, w, h].map(round2));
    }
  }
  const step = Math.ceil(peaks.length / MAX_PEAKS);
  return peaks.filter((_, i) => i % step === 0);
}

// hit is the element under the press: the pointer is captured, so the release event has lost it.
function drawClick(e, hit) {
  if (draw.tool === 'marker') return markerClick(e, hit);
  const shape = shapeAt(hit);
  if (draw.tool === 'erase') return shape && eraseShape(shape);
  if (!draw.draft) return shape && editShape(shape);
  const { draft } = draw;
  if (draw.tool === 'region' && !draft.points.length) {
    if (!shape) return;
    Object.assign(draft, { area: shape.areaId, island: shape.islandId });
  }
  const at = toWorld(e);
  const points = [...draft.points];
  points.splice(draw.tool === 'edit' ? insertIndex(points, at) : points.length, 0, at);
  setPoints(points);
}

function removeVertex(e) {
  const index = vertexAt(e);
  if (index >= 0) setPoints(draw.draft.points.filter((_, i) => i !== index));
}

function listAreas() {
  const select = $('#drawArea');
  // While the world cannot be read its areas are not known, and the choice made before stands.
  if (!scene.error && !areaById(draw.area)) draw.area = areas[0]?.id ?? null;
  select.replaceChildren(...areas.map((area) => new Option(area.name ?? area.id, area.id)));
  select.value = draw.area ?? '';
  select.disabled = $('#areaRename').disabled = $('#areaDelete').disabled = !select.value;
}

async function newArea() {
  const name = prompt(t('area.prompt'))?.trim();
  if (!name) return;
  const reply = await commit('new_area', () => ({ name }));
  if (!reply) return;
  draw.area = reply.area;
  listAreas();
}

function renameArea() {
  const id = draw.area;
  const current = areaById(id).name ?? id;
  const name = prompt(t('area.prompt'), current)?.trim();
  if (name && name !== current) commitArea(() => ({ ...found(areaById(id)), name }));
}

function deleteArea() {
  const id = draw.area;
  if (confirm(t('area.delete_confirm', { area: areaById(id).name ?? id }))) commit('delete_area', () => ({ id }));
}

async function finishDraft() {
  const { draft } = draw;
  if (!(draft?.points.length > 2) || draft.saving) return;
  const areaId = draft.area ?? draw.area;
  if (scene.error) return drawError(t('save.not_saved', { reason: t('error.unreadable') }));
  if (!areaId) return drawError(t('draw.no_area'));
  const [biome, name] = [$('#drawBiome').value, $('#drawName').value.trim()];
  draft.saving = true; // a second Enter while this one is on its way would save the shape twice
  const saved = await commitArea(() => {
    const area = structuredClone(found(areaById(areaId)));
    const old = islandById(area.islands, draft.island);
    const points = shiftPoints(draft.points, area.origin, -1);
    const shape = { biome, points, [draft.kind === 'island' ? 'outline' : 'path']: smoothPath(points) };
    if (draft.kind === 'region') {
      const regions = (found(old).regions ??= []);
      const at = draft.was ? found(regionAt(old, draft.was) + 1) - 1 : regions.length;
      const peaks = biome === 'mountains' ? placePeaks(points) : [];
      regions[at] = { ...regions[at], ...shape, peaks };
      if (!peaks.length) delete regions[at].peaks;
    } else {
      if (draft.was) found(old && shapeOf(old) === draft.was);
      const island = { id: newId('i_'), regions: [], ...old, ...shape, name };
      if (!name) delete island.name;
      area.islands[old ? area.islands.indexOf(old) : area.islands.length] = island;
    }
    return area;
  });
  draft.saving = false;
  if (draw.draft !== draft) return;
  // The shape is on the map now, so the tool starts over. One that was not saved stays as drawn,
  // unless what it was an edit of has changed meanwhile: then it is put away, and the hint says why.
  if (saved) return setTool(draw.tool);
  if (!scene.error && !draftHolds()) {
    const reason = draw.error;
    setTool(draw.tool);
    drawError(reason);
  }
}

// The frame of an area: around its points, its markers and their labels. An outline written by
// hand has no points, so with one of those the frame on file is kept as well and can only grow.
function areaBounds({ islands, bounds }) {
  const corners = islands.flatMap((island) => [
    ...(island.points ?? []),
    ...(island.markers ?? []).flatMap(({ position: [x, y], label_offset: [dx, dy] = labelOffset }) => [[x, y], [x + dx, y + dy]]),
  ]);
  if (bounds && !(islands.length && islands.every((island) => island.points))) {
    corners.push([bounds[0], bounds[1]], [bounds[0] + bounds[2], bounds[1] + bounds[3]]);
  }
  if (!corners.length) return [0, 0, 1, 1];
  const [xs, ys] = [0, 1].map((axis) => corners.map((p) => p[axis]));
  const [x, y] = [Math.min(...xs), Math.min(...ys)];
  return [x, y, Math.max(Math.max(...xs) - x, 1), Math.max(Math.max(...ys) - y, 1)];
}

function drawError(message) {
  draw.error = message;
  renderDraft(true);
}

// Saves one change of the map. Returns the reply, or null if the change was not saved; the reason
// is then in the hint under the tools.
async function commit(op, make) {
  draw.error = null;
  try {
    return await change(op, make);
  } catch (e) {
    drawError(t('save.not_saved', { reason: e.message }));
    return null;
  }
}

// build returns the area as it should be; its frame is worked out here.
function commitArea(build) {
  return commit('area', () => {
    const area = build();
    return { area: { ...area, bounds: areaBounds(area) } };
  });
}

// Whether undo and redo step through the points of the shape being drawn rather than saved changes.
function draftSteps() {
  return !!draw.draft && !!(draw.draft.points.length || draw.undo.length || draw.redo.length);
}

// While a shape is being drawn, history steps through its points; otherwise through saved changes
// of the map, which the server keeps: the same history for every page that shows the world.
function stepHistory(redo) {
  if (!draftSteps()) return (redo ? scene.redo : scene.undo) ? commit(redo ? 'redo' : 'undo') : null;
  const [from, to] = redo ? [draw.redo, draw.undo] : [draw.undo, draw.redo];
  if (!from.length) return;
  to.push(draw.draft.points);
  draw.draft.points = from.pop();
  renderDraft();
}

function cancelDraft() {
  setTool(draw.draft?.points.length ? draw.tool : null);
}

// ---------- Pointer: map and marker dragging, pinch ----------

function touchSnapshot() {
  const [a, b] = [...pointers.values()];
  if (!a) return null;
  if (!b) return { x: a[0], y: a[1], d: 0 };
  return { x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2, d: Math.hypot(a[0] - b[0], a[1] - b[1]) };
}

function onPointerDown(e) {
  if (e.pointerType === 'mouse' && e.button !== 0 && e.button !== 1) return;
  e.preventDefault();
  // Cancelling the press also keeps the focus where it was, and a focused field swallows the shortcuts.
  document.activeElement?.blur();
  const point = toLocal(e);
  const target = draw.tool ? null : e.target.closest('.user-marker');
  if (pointers.size) {
    // Second finger: this is now a pinch, not a press or a drag of a marker or a draft point.
    if (gesture?.mapMarker) shiftMapMarker(gesture.mapMarker);
    if (gesture?.entry) changeMarker(gesture.entry);
    if (gesture) Object.assign(gesture, { moved: true, marker: null, mapMarker: null, vertex: -1 });
  } else {
    gesture = {
      id: e.pointerId, button: e.button, start: point, moved: false, hit: e.target,
      vertex: e.button === 0 ? vertexAt(e) : -1,
    };
    if (draw.tool === 'marker' && e.button === 0) {
      gesture.mapMarker = e.target.closest('#markers .marker');
      gesture.labelOnly = e.target.matches('.marker > rect, .marker > text');
    }
    if (target && e.button === 0) {
      const marker = markerById(target.dataset.id);
      const at = toWorld(e);
      Object.assign(gesture, { marker, offset: [marker.position[0] - at[0], marker.position[1] - at[1]] });
    }
  }
  map.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, point);
  lastTouch = touchSnapshot();
  map.classList.add('drag');
}

function onPointerMove(e) {
  if (!pointers.has(e.pointerId)) {
    if (draw.draft && draw.tool !== 'edit') {
      draw.hover = toWorld(e);
      renderDraft(true);
    }
    return;
  }
  const point = toLocal(e);
  pointers.set(e.pointerId, point);
  if (gesture && Math.hypot(point[0] - gesture.start[0], point[1] - gesture.start[1]) > DRAG_THRESHOLD) {
    gesture.moved = true;
  }
  if (gesture?.marker && gesture.id === e.pointerId) {
    if (gesture.moved) {
      if (!gesture.entry) {
        // The marker is taken in hand: from here on it is a change of its own, not yet saved.
        gesture.entry = { op: 'marker', marker: { ...gesture.marker } };
        gesture.marker = gesture.entry.marker;
        sync.pending.push(gesture.entry);
        personal = withPending(scene.markers);
      }
      gesture.marker.position = toWorld(e).map((v, i) => round2(v + gesture.offset[i]));
      drawMarkers();
    }
    return;
  }
  if (gesture?.mapMarker && gesture.id === e.pointerId) {
    if (gesture.moved) {
      gesture.shift = [0, 1].map((axis) => round2((point[axis] - gesture.start[axis]) / view.scale));
      shiftMapMarker(gesture.mapMarker, gesture.shift, gesture.labelOnly);
    }
    return;
  }
  if (gesture?.vertex >= 0 && gesture.id === e.pointerId) {
    if (gesture.moved) {
      if (!gesture.dragging) setPoints([...draw.draft.points]);
      gesture.dragging = true;
      draw.draft.points[gesture.vertex] = toWorld(e);
      renderDraft();
    }
    return;
  }
  const next = touchSnapshot();
  if (lastTouch && next) {
    pan(next.x - lastTouch.x, next.y - lastTouch.y);
    if (next.d > 0 && lastTouch.d > 0) zoom(next.d / lastTouch.d, next.x, next.y);
  }
  lastTouch = next;
}

function onPointerEnd(e) {
  if (!pointers.has(e.pointerId)) return;
  pointers.delete(e.pointerId);
  if (gesture?.id === e.pointerId) {
    const { marker, entry, mapMarker, labelOnly, shift, moved, hit, vertex, button } = gesture;
    const clicked = !moved && e.type === 'pointerup' && button === 0;
    gesture = null;
    if (mapMarker && shift) moveMapMarker(mapMarker, shift, labelOnly);
    else if (entry) changeMarker(entry);
    else if (marker && clicked) openEditor(marker);
    else if (clicked && vertex === 0 && draw.tool !== 'edit') finishDraft();
    else if (clicked && draw.tool && vertex < 0) drawClick(e, hit);
    else if (clicked && placing) openEditor(null, toWorld(e));
  }
  lastTouch = touchSnapshot();
  if (!lastTouch) map.classList.remove('drag');
}

// The parts of a drawn dataset marker, and where its leader line runs: from the icon to the label.
function mapMarkerParts(element) {
  const [leader, , box, text] = [...element.children].slice(1);
  leader.dataset.d ??= leader.getAttribute('d');
  const [x, y, labelX, labelY] = leader.dataset.d.match(/-?[\d.]+/g).map(Number);
  return { leader, label: [box, text], x, y, labelX, labelY };
}

// Shows a drag before it is saved: the whole marker moves, or only its label with the leader
// line following. Without a shift the drawing goes back to what is on file.
function shiftMapMarker(element, [dx, dy] = [0, 0], labelOnly = false) {
  const { leader, label, x, y, labelX, labelY } = mapMarkerParts(element);
  const move = dx || dy ? `translate(${dx} ${dy})` : '';
  element.setAttribute('transform', labelOnly ? '' : move);
  for (const part of label) part.setAttribute('transform', labelOnly ? move : '');
  leader.setAttribute('d', labelOnly ? `M${x} ${y} L${labelX + dx} ${labelY + dy}` : leader.dataset.d);
}

function moveMapMarker(element, [dx, dy], labelOnly) {
  const found = mapMarkerAt(element);
  const { x, y, labelX, labelY } = mapMarkerParts(element);
  const [worldX, worldY] = shiftPoints([found.marker.position], areaById(found.areaId).origin, 1)[0];
  const saving = labelOnly
    ? saveMapMarker(found, { label_offset: [round2(labelX - x + dx), round2(labelY - y + dy)] })
    : saveMapMarker(found, {}, [worldX + dx, worldY + dy]);
  // A save that failed leaves the marker where it is on file.
  saving.then((saved) => saved || shiftMapMarker(element));
}

function onKeyDown(e) {
  if (dialog.open || ['BUTTON', 'INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) return;
  // By key position, so the shortcuts work in any keyboard layout.
  if (view.panel === 'draw' && (e.ctrlKey || e.metaKey) && ['KeyZ', 'KeyY'].includes(e.code)) {
    e.preventDefault();
    return stepHistory(e.code === 'KeyY' || e.shiftKey);
  }
  if (draw.tool && e.key === 'Enter') return finishDraft();
  if (draw.tool && e.key === 'Escape') return cancelDraft();
  if (e.key === 'Escape') return setPlacing(false);
  const actions = {
    '+': () => zoom(ZOOM_STEP),
    '=': () => zoom(ZOOM_STEP),
    '-': () => zoom(1 / ZOOM_STEP),
    '0': fit,
    ArrowUp: () => pan(0, PAN_STEP),
    ArrowDown: () => pan(0, -PAN_STEP),
    ArrowLeft: () => pan(PAN_STEP, 0),
    ArrowRight: () => pan(-PAN_STEP, 0),
  };
  if (actions[e.key]) {
    e.preventDefault();
    actions[e.key]();
  }
}

// ---------- Event wiring ----------

map.addEventListener('wheel', (e) => {
  e.preventDefault();
  zoom(Math.exp(-clamp(e.deltaY, -200, 200) * 0.002), ...toLocal(e));
}, { passive: false });
map.addEventListener('dblclick', (e) => {
  if (!draw.tool && !e.target.closest('.user-marker, .marker')) openEditor(null, toWorld(e));
});
map.addEventListener('contextmenu', (e) => {
  if (draw.draft) {
    e.preventDefault();
    return removeVertex(e);
  }
  const target = e.target.closest('.user-marker');
  if (!target) return;
  e.preventDefault();
  openEditor(markerById(target.dataset.id));
});
map.addEventListener('pointerdown', onPointerDown);
map.addEventListener('pointermove', onPointerMove);
for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) map.addEventListener(type, onPointerEnd);
window.addEventListener('keydown', onKeyDown);
window.addEventListener('beforeunload', (e) => {
  // A standalone page keeps every change in the browser at once; it has nothing on its way unless that failed.
  if (sync.changing || (live ? sync.pending.length : sync.failed) || draw.draft?.points.length) {
    e.preventDefault();
    e.returnValue = '';
  }
});

$('#plus').onclick = () => zoom(ZOOM_STEP);
$('#minus').onclick = () => zoom(1 / ZOOM_STEP);
$('#fit').onclick = fit;
$('#home').onclick = goHome;
$('#toggle').onclick = () => setMarkersVisible(!view.visible);
$('#retrySave').onclick = retryMarkers;
for (const name of ['filters', 'draw', 'worlds']) $('#' + name).onclick = () => togglePanel(name);
$('#hideDone').onchange = (e) => {
  filters.hideDone = e.target.checked;
  applyFilters();
};
addButton.onclick = () => {
  if (view.panel === 'draw') setPanel(null);
  if (!view.visible) setMarkersVisible(true);
  setPlacing(!placing);
};
kindInput.onchange = showNewKind;
$('#kindLabel').oninput = () => $('#kindLabel').setCustomValidity('');
nameInput.oninput = () => nameInput.setCustomValidity('');
$('#markerForm').onsubmit = submitEditor;
$('#cancelMarker').onclick = () => dialog.close();
$('#deleteMarker').onclick = deleteEdited;

$('#draw').hidden = $('#worlds').hidden = !live;
$('#world').onchange = (e) => openWorld(e.target.value);
$('#language').onchange = (e) => chooseLanguage(e.target.value);
$('#theme').onchange = (e) => chooseTheme(e.target.value);
$('#worldNew').onclick = newWorld;
$('#worldRename').onclick = renameWorld;
$('#worldDelete').onclick = deleteWorld;
$('#drawArea').onchange = (e) => { draw.area = e.target.value; };
// Enter in the name of an island finishes it, as it does anywhere else on the page.
$('#drawName').onkeydown = (e) => { if (e.key === 'Enter') finishDraft(); };
$('#areaNew').onclick = newArea;
$('#areaRename').onclick = renameArea;
$('#areaDelete').onclick = deleteArea;
$('#drawUndo').onclick = () => stepHistory(false);
$('#drawRedo').onclick = () => stepHistory(true);
$('#drawCancel').onclick = cancelDraft;
$('#drawFinish').onclick = finishDraft;
for (const button of document.querySelectorAll('#drawPanel [data-tool]')) {
  button.onclick = () => setTool(draw.tool === button.dataset.tool ? null : button.dataset.tool);
}
// Focus left on a panel button would swallow the drawing shortcuts.
$('#drawPanel').addEventListener('click', (e) => e.target.closest('button')?.blur());

// ---------- Startup ----------

// What a standalone page finds in the browser and takes for a change of a marker.
function isChange(entry) {
  const m = entry?.marker;
  return entry?.op === 'delete_marker' ? typeof entry.id === 'string'
    : entry?.op === 'marker' && [m?.id, m?.kind, m?.label].every((value) => typeof value === 'string')
      && Array.isArray(m.position) && m.position.length === 2 && m.position.every(Number.isFinite);
}

// On a narrow screen an open legend would cover the map.
if (window.innerWidth <= 650) $('#legend').open = false;
for (const [biome, name] of Object.entries(biomes)) $('#drawBiome').append(new Option(name, biome));
for (const [code, name] of Object.entries(languages)) $('#language').append(new Option(name, code));
$('#language').value = language;
for (const [id, name] of Object.entries(themes)) $('#theme').append(new Option(name, id));
$('#theme').value = theme;
$('#drawName').maxLength = nameInput.maxLength = limits.text;
$('#kindLabel').maxLength = limits.kindName;
$('#kindIcon').maxLength = limits.kindIcon;
if (!live) {
  // Standalone HTML: the changes of markers made in this browser, to be applied to those of the file.
  let stored = null;
  try { stored = JSON.parse(localStorage.getItem(EXPORT_KEY + window.ATLAS.scene.world)); } catch { /* nothing usable is stored */ }
  if (Array.isArray(stored)) sync.pending = stored.filter(isChange);
}
applyScene(window.ATLAS.scene);
if (live) {
  setInterval(poll, POLL_MS);
  window.addEventListener('focus', poll);
} else {
  report(t('save.standalone'));
}
new ResizeObserver(paint).observe(map);
