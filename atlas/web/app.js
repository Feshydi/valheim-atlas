'use strict';

// Data from Python: extent is the "whole map" frame [x, y, w, h], home is [x, y] or null,
// live means the server hosts the page, kindGroups is {group: {kind: [name, icon]}} for the
// catalog and customKinds is {kind: [name, icon]} for this world, biomes is {biome: name},
// areas are the datasets themselves, in file order, each with the name of its file,
// worldState is a fingerprint of the world folder and its dataset files.
const { extent, home, live, kindGroups, customKinds, biomes, areas, state: worldState } = window.ATLAS;
// No prototype: a kind may be called "constructor", and must not be found where there is none.
const kinds = Object.assign(Object.create(null), ...Object.values(kindGroups), customKinds);
let personal = window.ATLAS.markers;

const SVG_NS = 'http://www.w3.org/2000/svg';
const VIEW_KEY = 'valheim-atlas-view-v1';
const EXPORT_KEY = 'valheim-personal-export-v1';
const DRAW_KEY = 'valheim-atlas-draw-v1';
const HISTORY_LIMIT = 30;
const VERTEX_RADIUS = 10; // px around a draft point that grab it
const SAMPLE_STEP = 40;   // map units between the points taken along a hand-written outline
const MAX_PEAKS = 40;
const ZOOM_STEP = 1.4;
const PAN_STEP = 85;
const HOME_ZOOM = 2.7;
const DRAG_THRESHOLD = 5; // px of movement before a press becomes a drag

const $ = (selector) => document.querySelector(selector);

function readJson(storage, key) {
  try { return JSON.parse(window[storage].getItem(key)); } catch { return null; }
}

const map = $('#map');
const waterRects = [$('#waterBase'), $('#water')];
const markerLayer = $('#markerLayer');
const dialog = $('#markerDialog');
const kindInput = $('#markerKind');
const nameInput = $('#markerName');
const doneInput = $('#markerDone');
const addButton = $('#add');

const view = { cx: 0, cy: 0, scale: 1, visible: true };
const filters = { hiddenKinds: new Set(), hideDone: false };
// map is null for a personal marker, or {areaId, islandId, marker} for a marker of a dataset.
const editor = { id: null, position: null, map: null, busy: false };
const save = { dirty: false, busy: false, revision: 0 };
// tool: 'island' | 'region' | 'marker' | 'edit' | 'erase' | null. draft: {kind, area, island, region, points} or null.
// undo/redo hold earlier point lists of the draft; hover is the cursor while drawing a new shape.
const draw = { tool: null, draft: null, undo: [], redo: [], hover: null, saving: false };
// Survives the reload that follows every saved change: {open, tool, area, biome, draft, undo, redo, state},
// where undo/redo hold earlier states of the areas; {id, deleted: true} stands for "no such area",
// and state is the worldState those were recorded for.
const session = { undo: [], redo: [], ...readJson('sessionStorage', DRAW_KEY) };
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
  $('#status').textContent = `${zoomPercent}% · ${view.visible ? 'markers: ' + personal.length : 'markers hidden'}`;
  scaleMarkers();
  try { sessionStorage.setItem(VIEW_KEY, JSON.stringify(view)); } catch {}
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

function restoreView() {
  const saved = readJson('sessionStorage', VIEW_KEY);
  if (!saved || ![saved.cx, saved.cy, saved.scale].every(Number.isFinite) || saved.scale <= 0) return fit();
  Object.assign(view, { cx: saved.cx, cy: saved.cy, scale: saved.scale });
  setMarkersVisible(saved.visible !== false);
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
  const frame = { fill: '#edf0dc', 'stroke-width': 1.4, class: 'marker-hit' };
  const body = svgElement('g', { opacity: m.done ? 0.55 : 1 });
  body.append(
    svgElement('circle', { ...frame, r: 13, stroke: '#536447' }),
    svgElement('text', { ...passive, y: 5, 'font-size': 16, 'text-anchor': 'middle' }, icon),
    svgElement('rect', { ...frame, x: -width / 2, y: 17, width, height: 25, rx: 5, stroke: '#718064', 'stroke-width': 1.1 }),
    svgElement('text', {
      ...passive, x: 0, y: 34, 'font-size': 14, 'font-weight': 600, fill: '#344b30',
      'text-anchor': 'middle', 'text-decoration': m.done ? 'line-through' : 'none',
    }, m.label),
  );
  if (m.done) {
    body.append(svgElement('path', { ...passive, d: 'M-10 -10 L10 10 M10 -10 L-10 10', stroke: '#a03939', 'stroke-width': 2.8 }));
  }
  const group = svgElement('g', { class: 'user-marker', 'data-id': m.id, 'data-kind': m.kind });
  group.append(body, svgElement('title', {}, `${m.label} · ${kindLabel}`));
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
  const groups = Object.entries({ ...kindGroups, 'Your own': customKinds }).filter(([, group]) => Object.keys(group).length);
  kindInput.replaceChildren(...groups.map(([title, group]) => {
    const element = document.createElement('optgroup');
    element.label = title;
    element.append(...Object.entries(group).map(([kind, [name, icon]]) => new Option(`${icon} ${name}`, kind)));
    return element;
  }));
  // A new kind is saved to the world folder, so the standalone page cannot add one.
  if (live) kindInput.append(new Option('New kind…', ''));
}

function showNewKind() {
  const adding = !kindInput.value;
  $('#newKind').hidden = !adding;
  $('#kindLabel').required = $('#kindIcon').required = adding;
  $('#kindLabel').setCustomValidity('');
  if (!adding) nameInput.placeholder = kindOf(kindInput.value)[0];
}

// Adds the kind typed into the editor to this world and selects it; false if it could not be saved.
async function createKind() {
  const numbers = Object.keys(customKinds).map((kind) => Number(kind.split('_')[1]));
  const kind = `custom_${Math.max(0, ...numbers) + 1}`;
  const value = [$('#kindLabel').value.trim(), $('#kindIcon').value.trim()];
  try {
    await postJson('/api/kinds', { schema_version: 1, kinds: { ...customKinds, [kind]: value } });
  } catch (e) {
    $('#kindLabel').setCustomValidity('Not saved: ' + e.message);
    $('#kindLabel').reportValidity();
    return false;
  }
  customKinds[kind] = kinds[kind] = value;
  listKinds();
  kindInput.value = kind;
  showNewKind();
  return true;
}

// ---------- Marker editor ----------

function setPlacing(value) {
  placing = value;
  map.classList.toggle('placing', value);
  addButton.setAttribute('aria-pressed', String(value));
  addButton.textContent = value ? 'Pick a spot…' : '+ Marker';
}

// position is in world coordinates; without it the marker's own is used.
function openEditor(marker, position, map = null) {
  if (dialog.open) return;
  setPlacing(false);
  Object.assign(editor, { id: marker?.id ?? null, position: position ?? [...marker.position], map });
  nameInput.setCustomValidity('');
  listKinds();
  if (marker && !kinds[marker.kind]) kindInput.append(new Option(kindOf(marker.kind).reverse().join(' '), marker.kind));
  kindInput.value = marker?.kind ?? 'poi';
  $('#kindLabel').value = $('#kindIcon').value = '';
  showNewKind();
  nameInput.value = marker?.label ?? '';
  doneInput.checked = !!marker?.done;
  $('#markerDoneRow').hidden = !!map;
  $('#dialogTitle').textContent = (marker ? 'Edit ' : 'New ') + (map ? 'map marker' : 'marker');
  $('#dialogPosition').textContent = 'Atlas coordinates: ' + editor.position.map((v) => v.toFixed(1)).join(', ');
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
    nameInput.setCustomValidity('Enter a label');
    nameInput.reportValidity();
    return;
  }
  if (!kindInput.value) {
    if (editor.busy) return; // a second Enter while the new kind is being saved
    editor.busy = true;
    const made = await createKind();
    editor.busy = false;
    if (!made) return;
  }
  if (editor.map) {
    dialog.close();
    return saveMapMarker(editor.map, { kind: kindInput.value, label }, editor.position);
  }
  const marker = {
    id: editor.id ?? newId('m_'), kind: kindInput.value, label,
    position: editor.position, done: doneInput.checked,
  };
  if (editor.id) personal = personal.map((m) => (m.id === editor.id ? marker : m));
  else personal.push(marker);
  filters.hiddenKinds.delete(marker.kind);
  dialog.close();
  drawMarkers();
  setMarkersVisible(true);
  persist();
}

function deleteEdited() {
  if (!editor.id || !confirm('Delete this marker?')) return;
  dialog.close();
  if (editor.map) return saveMapMarker(editor.map, null);
  personal = personal.filter((m) => m.id !== editor.id);
  drawMarkers();
  paint();
  persist();
}

// ---------- Saving ----------

function report(message, isError = false) {
  const el = $('#saveState');
  el.hidden = false;
  el.classList.toggle('error', isError);
  $('#saveMessage').textContent = message;
  $('#retrySave').hidden = !isError;
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw Error(body?.error ?? 'HTTP ' + response.status);
  }
  return response.json();
}

async function storeMarkers() {
  if (!live) return localStorage.setItem(EXPORT_KEY, JSON.stringify(personal));
  return postJson('/api/markers', { schema_version: 1, markers: personal });
}

function persist() {
  save.dirty = true;
  save.revision++;
  flushSave();
}

// One write at a time; edits made during a write go out in the next pass.
async function flushSave() {
  if (save.busy || !save.dirty) return;
  save.busy = true;
  const revision = save.revision;
  report('Saving…');
  try {
    await storeMarkers();
  } catch (e) {
    report('Not saved: ' + e.message, true);
    return;
  } finally {
    save.busy = false;
  }
  if (revision !== save.revision) return flushSave();
  save.dirty = false;
  report(live ? 'Markers saved to markers.json' : 'Markers saved in the browser (HTML)');
}

async function reloadPage() {
  if (save.dirty) {
    await flushSave();
    if (save.dirty) return;
  }
  location.reload();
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
  if (!tool) return 'Pick a tool. Ctrl+Z / Ctrl+Y undo and redo saved changes.';
  if (tool === 'erase') return 'Click an island or a region to delete it.';
  if (tool === 'marker') return 'Click an island to place a map marker. Click a marker to change it. Drag its icon to move it, or its label to move the label alone.';
  if (tool === 'edit' && !draft) return 'Click an island or a region to edit it.';
  if (tool === 'edit') return 'Drag points, click to add one, right-click a point to remove it. Enter saves.';
  if (tool === 'region' && !draft.points.length) return 'Click inside an island to start a region.';
  return 'Click to add points; click the first point or press Enter to finish. Right-click removes a point.';
}

// keepError leaves an error message in the hint: the cursor moving over the map is no reason to drop it.
function renderDraft(keepError = false) {
  const points = draw.draft?.points ?? [];
  const outline = draw.hover && points.length ? [...points, draw.hover] : points;
  const line = outline.map((p, i) => (i ? 'L' : 'M') + p.join(' ')).join(' ');
  $('#draftShape').setAttribute('d', outline.length > 2 ? smoothPath(outline) : line);
  $('#draftPoints').setAttribute('d', points.map((p) => `M${p.join(' ')}h0`).join(' '));
  $('#drawFinish').disabled = points.length < 3;
  $('#drawCancel').disabled = !draw.tool;
  $('#drawName').hidden = draw.draft?.kind !== 'island';
  $('#drawBiome').hidden = !['island', 'region', 'edit'].includes(draw.tool);
  if (keepError && $('#drawHint').classList.contains('error')) return;
  $('#drawHint').classList.remove('error');
  $('#drawHint').textContent = drawHint();
}

function remember(changes) {
  Object.assign(session, changes);
  try { sessionStorage.setItem(DRAW_KEY, JSON.stringify(session)); } catch {}
}

function setTool(tool) {
  const fresh = tool === 'island' || tool === 'region';
  Object.assign(draw, {
    tool, undo: [], redo: [], hover: null,
    draft: fresh ? { kind: tool, area: null, island: null, region: null, points: [] } : null,
  });
  for (const button of document.querySelectorAll('#drawPanel [data-tool]')) {
    button.setAttribute('aria-pressed', String(button.dataset.tool === tool));
  }
  map.classList.toggle('placing', !!tool);
  if (fresh) $('#drawName').value = '';
  if (tool === 'marker') setMarkersVisible(true);
  remember({ tool });
  renderDraft();
}

function setDrawPanel(open, tool = null) {
  $('#drawPanel').hidden = !open;
  $('#draw').setAttribute('aria-expanded', String(open));
  if (open) {
    $('#filterPanel').hidden = true;
    $('#filters').setAttribute('aria-expanded', 'false');
    setPlacing(false);
  }
  setTool(open ? tool : null);
  remember({ open });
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
    kind: region === undefined ? 'island' : 'region', area: areaId, island: islandId, region,
    points: shiftPoints(shape.points ?? samplePath(path), area.origin, 1),
  };
  $('#drawBiome').value = shape.biome;
  $('#drawName').value = island.name ?? '';
  renderDraft();
}

function eraseShape({ areaId, islandId, region }) {
  if (!confirm(region === undefined ? 'Delete this island with everything on it?' : 'Delete this region?')) return;
  const area = structuredClone(areaById(areaId));
  if (region === undefined) area.islands = area.islands.filter((island) => island.id !== islandId);
  else islandById(area.islands, islandId).regions.splice(region, 1);
  commitArea(area);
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
  const area = structuredClone(areaById(areaId));
  const island = islandById(area.islands, islandId);
  const next = changes && { id: newId('k_'), ...old, ...changes };
  if (next && position) [next.position] = shiftPoints([position], area.origin, -1);
  const markers = island.markers ?? [];
  island.markers = old ? markers.flatMap((m) => (m.id !== old.id ? [m] : next ? [next] : [])) : [...markers, next];
  return commitArea(area);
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

function listAreas(selected) {
  const select = $('#drawArea');
  select.replaceChildren(...areas.map((area) => new Option(area.name ?? area.id, area.id)));
  select.value = areaById(selected) ? selected : areas[0]?.id ?? '';
  select.disabled = $('#areaRename').disabled = $('#areaDelete').disabled = !select.value;
}

function askAreaName(current = '') {
  return prompt('Area name', current)?.trim().slice(0, 80);
}

// Files are numbered in the order the areas are added, which is also the order of the list.
function newArea() {
  const name = askAreaName();
  if (!name) return;
  const numbers = areas.map((area) => Number(/^area_(\d+)$/.exec(area.id)?.[1] ?? 0));
  const id = `area_${Math.max(0, ...numbers) + 1}`;
  remember({ area: id });
  return commitArea({ schema_version: 1, id, name, origin: [0, 0], bounds: [0, 0, 1, 1], islands: [] }, true);
}

function renameArea() {
  const area = areaById($('#drawArea').value);
  const name = askAreaName(area.name ?? area.id);
  if (name && name !== area.name) commitArea({ ...area, name }, true);
}

function deleteArea() {
  const area = areaById($('#drawArea').value);
  if (confirm(`Delete the area "${area.name ?? area.id}" with everything in it?`)) commitArea({ id: area.id, deleted: true }, true);
}

function finishDraft() {
  const { kind, island: islandId, region } = draw.draft ?? {};
  if (!(draw.draft?.points.length > 2)) return;
  const areaId = draw.draft.area ?? $('#drawArea').value;
  if (!areaId) return drawError('Create an area first: press "New" above.');
  const area = structuredClone(areaById(areaId));
  const old = islandById(area.islands, islandId);
  const points = shiftPoints(draw.draft.points, area.origin, -1);
  const shape = { biome: $('#drawBiome').value, points, [kind === 'island' ? 'outline' : 'path']: smoothPath(points) };
  if (kind === 'region') {
    old.regions ??= [];
    const peaks = shape.biome === 'mountains' ? placePeaks(points) : [];
    const next = { ...old.regions[region], ...shape, peaks };
    if (!peaks.length) delete next.peaks;
    old.regions[region ?? old.regions.length] = next;
  } else {
    const island = { id: newId('i_'), regions: [], ...old, ...shape, name: $('#drawName').value.trim() };
    if (!island.name) delete island.name;
    area.islands[old ? area.islands.indexOf(old) : area.islands.length] = island;
  }
  commitArea(area);
}

// Exact once every island has points; an outline written by hand has none, so then the
// bounds on file can only grow.
function areaBounds({ islands, bounds }) {
  const corners = islands.flatMap((island) => island.points ?? []);
  if (bounds && !(islands.length && islands.every((island) => island.points))) {
    corners.push([bounds[0], bounds[1]], [bounds[0] + bounds[2], bounds[1] + bounds[3]]);
  }
  if (!corners.length) return [0, 0, 1, 1];
  const [xs, ys] = [0, 1].map((axis) => corners.map((p) => p[axis]));
  const [x, y] = [Math.min(...xs), Math.min(...ys)];
  return [x, y, Math.max(Math.max(...xs) - x, 1), Math.max(Math.max(...ys) - y, 1)];
}

function drawError(message) {
  $('#drawHint').classList.add('error');
  $('#drawHint').textContent = message;
}

// What is on file for an area right now, in the form the history keeps.
function savedArea(id) {
  return areaById(id) ?? { id, deleted: true };
}

// keepDraft carries the outline being drawn over the reload: the save was about something else.
async function saveDrawing(area, undo, redo, keepDraft = false) {
  if (draw.saving) return;
  draw.saving = true;
  let saved;
  try {
    // The server refuses the save if the files are no longer the ones this page was loaded with.
    saved = await postJson('/api/drawing', { ...area, ...(area.deleted ? {} : { bounds: areaBounds(area) }), state: worldState });
  } catch (e) {
    draw.saving = false;
    return drawError('Not saved: ' + e.message);
  }
  // The name and biome of the shape in the draft live only in the form fields, so they go along.
  const draft = keepDraft && draw.draft && { ...draw.draft, name: $('#drawName').value, biome: $('#drawBiome').value };
  remember({ undo, redo, draft: draft || null, state: saved.state });
  draw.draft = null;
  // The areas in this page are stale now, so it reloads even if personal markers cannot be saved.
  if (save.dirty) await flushSave();
  location.reload();
}

function commitArea(area, keepDraft = false) {
  return saveDrawing(area, [...session.undo, savedArea(area.id)].slice(-HISTORY_LIMIT), [], keepDraft);
}

// Puts back an outline that was being drawn when an area was created, renamed or deleted.
function restoreDraft() {
  const { draft } = session;
  remember({ draft: null });
  if (!draft || !draw.tool) return;
  const area = areaById(draft.area);
  if (draft.area && !(area && (!draft.island || islandById(area.islands, draft.island)))) return;
  const { name, biome, ...rest } = draft;
  draw.draft = rest;
  $('#drawName').value = name;
  $('#drawBiome').value = biome;
  renderDraft();
}

// While a shape is being drawn, history steps through its points; otherwise through saved changes.
function stepHistory(redo) {
  const { draft } = draw;
  if (draft && (draft.points.length || draw.undo.length || draw.redo.length)) {
    const [from, to] = redo ? [draw.redo, draw.undo] : [draw.undo, draw.redo];
    if (!from.length) return;
    to.push(draft.points);
    draft.points = from.pop();
    return renderDraft();
  }
  const [from, to] = redo ? [session.redo, session.undo] : [session.undo, session.redo];
  if (!from.length) return;
  const target = from[from.length - 1];
  const [here, there] = [from.slice(0, -1), [...to, savedArea(target.id)]];
  return saveDrawing(target, redo ? there : here, redo ? here : there);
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
    if (gesture?.marker && gesture.moved) persist();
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
    const { marker, mapMarker, labelOnly, shift, moved, hit, vertex, button } = gesture;
    const clicked = !moved && e.type === 'pointerup' && button === 0;
    gesture = null;
    if (mapMarker && shift) moveMapMarker(mapMarker, shift, labelOnly);
    else if (marker && moved) persist();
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
  saving.then(() => shiftMapMarker(element));
}

function onKeyDown(e) {
  if (dialog.open || ['BUTTON', 'INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) return;
  // By key position, so the shortcuts work in any keyboard layout.
  if (!$('#drawPanel').hidden && (e.ctrlKey || e.metaKey) && ['KeyZ', 'KeyY'].includes(e.code)) {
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
  if (save.dirty || draw.draft?.points.length) {
    e.preventDefault();
    e.returnValue = '';
  }
});

$('#plus').onclick = () => zoom(ZOOM_STEP);
$('#minus').onclick = () => zoom(1 / ZOOM_STEP);
$('#fit').onclick = fit;
$('#home').onclick = goHome;
$('#home').disabled = !home;
$('#toggle').onclick = () => setMarkersVisible(!view.visible);
$('#reload').onclick = reloadPage;
$('#retrySave').onclick = flushSave;
$('#filters').onclick = () => {
  const panel = $('#filterPanel');
  setDrawPanel(false);
  panel.hidden = !panel.hidden;
  $('#filters').setAttribute('aria-expanded', String(!panel.hidden));
};
$('#hideDone').onchange = (e) => {
  filters.hideDone = e.target.checked;
  applyFilters();
};
addButton.onclick = () => {
  setDrawPanel(false);
  if (!view.visible) setMarkersVisible(true);
  setPlacing(!placing);
};
kindInput.onchange = showNewKind;
$('#kindLabel').oninput = () => $('#kindLabel').setCustomValidity('');
nameInput.oninput = () => nameInput.setCustomValidity('');
$('#markerForm').onsubmit = submitEditor;
$('#cancelMarker').onclick = () => dialog.close();
$('#deleteMarker').onclick = deleteEdited;

$('#draw').hidden = !live;
$('#draw').onclick = () => setDrawPanel($('#drawPanel').hidden);
$('#drawBiome').onchange = (e) => remember({ biome: e.target.value });
$('#drawArea').onchange = (e) => remember({ area: e.target.value });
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

if (!live) {
  // Standalone HTML: markers live in the browser, not in a file.
  const stored = readJson('localStorage', EXPORT_KEY);
  if (Array.isArray(stored)) personal = stored;
  report('Standalone HTML: markers are saved in the browser only.');
}
listKinds();
// On a narrow screen an open legend would cover the map.
if (window.innerWidth <= 650) $('#legend').open = false;
for (const [biome, name] of Object.entries(biomes)) $('#drawBiome').append(new Option(name, biome));
if (session.biome) $('#drawBiome').value = session.biome;
// History recorded for another world, or for files that have changed since, would overwrite them.
if (session.state !== worldState) remember({ undo: [], redo: [], state: worldState });
listAreas(session.area);
restoreView();
if (live && session.open) setDrawPanel(true, session.tool);
restoreDraft();
drawMarkers();
new ResizeObserver(paint).observe(map);
