// Scenario for test_browser.py. Runs inside the atlas page after app.js: acts as a user
// (mouse, keyboard and touch events) and checks the resulting state. Writes the result
// to the #test-result element, and the step it is at to #test-step all along. The page never
// reloads but at the very end of a run: into a world just created, or after a language is chosen;
// that one navigation carries the result across in sessionStorage.
(async () => {
  const CARRY_KEY = 'atlas-test-carried';
  const carried = JSON.parse(sessionStorage.getItem(CARRY_KEY));
  sessionStorage.removeItem(CARRY_KEY);
  const state = carried ?? { failures: [], errors: [], checks: [], hits: [], step: null };
  const realFetch = window.fetch;
  const progress = document.createElement('pre');
  progress.id = 'test-step';
  document.body.append(progress);

  const check = (name, ok) => {
    state.checks.push(name);
    if (!ok) state.failures.push(name);
  };
  const run = async (...parts) => {
    for (const part of parts) {
      state.step = progress.textContent = part.name;
      await part();
    }
  };
  const near = (a, b, eps = 1e-9) => Math.abs(a - b) <= eps;
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const until = async (done) => {
    for (let i = 0; i < 600 && !done(); i++) await sleep(10);
    if (!done()) throw Error('timed out waiting for ' + done);
  };
  const settled = () => until(() => !sync.waiting && !sync.changing); // every request has been answered

  const fire = (target, event) => target.dispatchEvent(event); // false if the event was cancelled
  const pointer = (type, target, x, y, extra = {}) => fire(target, new PointerEvent(type, {
    pointerId: 1, pointerType: 'mouse', button: 0, clientX: x, clientY: y, bubbles: true, cancelable: true, ...extra,
  }));
  const mouse = (type, target, x = 0, y = 0) =>
    fire(target, new MouseEvent(type, { clientX: x, clientY: y, bubbles: true, cancelable: true }));
  // A marker is always drawn scaled around its point; a drag not saved yet moves it on top of that.
  const dragged = (marker) => (marker.getAttribute('transform') ?? '').split('translate(').length > 3;
  const key = (name, target = window) =>
    fire(target, new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }));
  const wheel = (deltaY, x, y) =>
    fire(map, new WheelEvent('wheel', { deltaY, clientX: x, clientY: y, bubbles: true, cancelable: true }));
  const leaving = () => !fire(window, new Event('beforeunload', { cancelable: true })); // true = the page asks not to leave
  const focusWindow = () => fire(window, new Event('focus'));

  // Requests the page makes from now on, counted; window.fetch = realFetch ends the count.
  const countFetches = () => {
    const made = { get: 0, post: 0 };
    window.fetch = (url, options) => {
      made[options?.method === 'POST' ? 'post' : 'get']++;
      return realFetch(url, options);
    };
    return made;
  };
  // The changes the page sends get `answer` instead of the server's reply; asking for news still works.
  const failPosts = (answer) => {
    window.fetch = (url, options) => (options?.method === 'POST' ? answer() : realFetch(url, options));
  };
  const networkDown = () => failPosts(() => Promise.reject(Error('network down')));
  // Another page showing the same world: it asks for the scene and changes the world against it.
  const elsewhere = async (op, make = () => ({})) => {
    const now = await (await realFetch('/api/scene?world=' + encodeURIComponent(scene.world))).json();
    const response = await realFetch('/api/change', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ world: scene.world, base: now.revision, op, ...make(now) }),
    });
    if (!response.ok) throw Error(`the change made elsewhere failed: ${await response.text()}`);
    return response.json();
  };
  // The other page gets its change in just ahead of the next one this page sends.
  const beforeNextPost = (action) => {
    window.fetch = async (url, options) => {
      if (options?.method !== 'POST') return realFetch(url, options);
      window.fetch = realFetch;
      await action();
      return realFetch(url, options);
    };
  };
  // A file of the world written outside the atlas (test_browser.py adds this door to the server).
  const handEdit = (file, content) =>
    realFetch(`/file/${encodeURIComponent(scene.world)}/${file}`, { method: 'PUT', body: content });

  const form = $('#markerForm');
  const pin = (id) => $(`#markers [data-marker="${id}"]`);
  const filterBox = (kind) => $(`#filterList input[data-kind="${kind}"]`);
  const shown = (el) => el.style.display === '';
  const center = (el) => {
    const rect = el.getBoundingClientRect();
    return [rect.left + rect.width / 2, rect.top + rect.height / 2];
  };
  const submit = (label, kind, done) => {
    nameInput.value = label;
    if (kind) kindInput.value = kind;
    if (done !== undefined) doneInput.checked = done;
    form.requestSubmit();
    return settled();
  };
  const saveMessage = () => $('#saveMessage').textContent;
  const saveFailed = (text) => !$('#saveState').hidden && $('#saveState').classList.contains('error') && saveMessage() === text;
  const ON_ISLAND = 'Markers go on islands: double-click an island, or drop the marker on one.';
  const toldOnIsland = () => !$('#saveState').hidden && !$('#saveState').classList.contains('error') && saveMessage() === ON_ISLAND;

  function checkInitialState() {
    const portal = pin('m_a');
    check('initial status counts every marker on the map', $('#status').textContent === `100% · markers: ${home ? 4 : 3}`);
    check('the title names the world', $('#worldTitle').textContent === 'Midgard · islands: 1' && $('#problem').hidden);
    check('initial view fits map', near(view.scale, fitScale()) && near(view.cx, extent[0] + extent[2] / 2)
      && near(view.cy, extent[1] + extent[3] / 2));
    check('water covers viewport', $('#water').getAttribute('width') === String(viewportSize()[0] / view.scale)
      && $('#waterBase').getAttribute('x') === map.getAttribute('viewBox').split(' ')[0]);
    check('a completed marker is dimmed, crossed out and struck through', portal.classList.contains('done')
      && portal.getAttribute('opacity') === '.55' && portal.querySelector('text').getAttribute('text-decoration') === 'line-through'
      && portal.innerHTML.includes('stroke: var(--danger)') && document.querySelectorAll('#markers .done').length === 1);
    check('marker tooltip', portal.querySelector('title').textContent === 'Portal A');
    check('kind options: the catalog in groups, plus "New kind…"',
      kindInput.options.length === Object.keys(kinds).length + 1 && kindInput.options[0].textContent === '🏠 Base'
      && kindInput.querySelector('optgroup').label === 'Places' && Object.keys(kinds).length > 50
      && kindInput.options[kindInput.options.length - 1].value === '');
    check('markers look clickable only where they can be changed', map.classList.contains('live') === live);
    check('filters list only the kinds on the map', [...document.querySelectorAll('#filterList input:checked')]
      .map((box) => box.dataset.kind).join() === (home ? 'home,' : '') + 'portal,spawn,resource');
    check('an unknown kind is a plain pin', kindOf('zzz').join() === 'zzz,📍' && usedKinds(['zzz', 'spawn', 'zzz']).join() === 'spawn,zzz');
    check('home button availability', $('#home').disabled === !home);
    check('drawing, worlds and settings need the server', $('#draw').hidden === !live && $('#worlds').hidden === !live
      && $('#settings').hidden === !live);
    check('texts typed into the page are as long as the server takes', nameInput.maxLength === limits.text
      && $('#drawName').maxLength === limits.text && $('#kindLabel').maxLength === limits.kindName
      && $('#kindIcon').maxLength === limits.kindIcon && limits.text > 0 && limits.kindName > 0 && limits.kindIcon > 0);
    check('nothing to save yet', !sync.changing && !leaving() && $('#saveState').hidden);
  }

  function checkZoomAndKeys() {
    const at = { clientX: 300, clientY: 200 };
    const anchor = toWorld(at);
    check('wheel is handled', !wheel(-100, 300, 200));
    check('wheel zooms in', near(view.scale / fitScale(), Math.exp(0.2)));
    check('wheel keeps point under cursor', near(toWorld(at)[0], anchor[0], 0.02) && near(toWorld(at)[1], anchor[1], 0.02));
    wheel(-99999, 300, 200);
    check('wheel delta is clamped', near(view.scale / fitScale(), Math.exp(0.6)));
    wheel(99999, 300, 200);
    check('wheel zooms out', near(view.scale / fitScale(), Math.exp(0.2)));

    for (let i = 0; i < 40; i++) zoom(0.5);
    check('minimum scale', near(view.scale, fitScale() / 8));
    for (let i = 0; i < 40; i++) zoom(2);
    check('maximum scale', near(view.scale, Math.max(fitScale() * 60, 4)));

    key('0');
    check('key 0 fits', near(view.scale, fitScale()) && near(view.cx, extent[0] + extent[2] / 2));
    key('+');
    check('key +', near(view.scale / fitScale(), 1.4));
    key('=');
    check('key =', near(view.scale / fitScale(), 1.96));
    key('-');
    check('key -', near(view.scale / fitScale(), 1.4));
    check('status shows zoom', $('#status').textContent.startsWith('140% · '));

    const [cx, cy] = [view.cx, view.cy];
    const step = 85 / view.scale;
    check('arrow key is handled', !key('ArrowUp'));
    check('ArrowUp', near(view.cy, cy - step) && view.cx === cx);
    key('ArrowDown');
    key('ArrowDown');
    check('ArrowDown', near(view.cy, cy + step));
    key('ArrowLeft');
    check('ArrowLeft', near(view.cx, cx - step));
    key('ArrowRight');
    key('ArrowRight');
    check('ArrowRight', near(view.cx, cx + step));
    check('other keys are left alone', key('x') && near(view.cx, cx + step));
    key('0', nameInput);
    key('0', $('#fit'));
    check('keys typed into controls are ignored', near(view.scale / fitScale(), 1.4));

    $('#fit').click();
    check('fit button', near(view.scale, fitScale()));
    $('#plus').click();
    check('plus button', near(view.scale / fitScale(), 1.4));
    $('#minus').click();
    check('minus button', near(view.scale / fitScale(), 1));

    if (home) {
      $('#home').click();
      check('home button centres on base', view.cx === home[0] && view.cy === home[1] && near(view.scale / fitScale(), 2.7));
      zoom(2);
      $('#home').click();
      check('home keeps closer zoom', near(view.scale / fitScale(), 5.4));
    }
    fit();
  }

  function checkPanAndPinch() {
    const [cx, cy] = [view.cx, view.cy];
    pointer('pointerdown', map, 400, 300);
    check('drag cursor on press', map.classList.contains('drag') && pointers.size === 1);
    pointer('pointermove', map, 450, 320);
    check('drag pans', near(view.cx, cx - 50 / view.scale) && near(view.cy, cy - 20 / view.scale));
    pointer('pointerup', map, 450, 320);
    check('drag ends', !map.classList.contains('drag') && pointers.size === 0 && !dialog.open);
    pointer('pointermove', map, 600, 600);
    pointer('pointerup', map, 600, 600);
    check('moves without press are ignored', near(view.cx, cx - 50 / view.scale));
    pointer('pointerdown', map, 400, 300, { button: 2 });
    check('right button does not drag', pointers.size === 0);
    pointer('pointerdown', map, 400, 300, { button: 1 });
    check('middle button drags', pointers.size === 1);
    pointer('lostpointercapture', map, 400, 300);
    check('lost capture ends drag', pointers.size === 0);

    fit();
    const touch = (id) => ({ pointerType: 'touch', pointerId: id });
    pointer('pointerdown', map, 500, 400, touch(11));
    pointer('pointerdown', map, 600, 400, touch(12));
    pointer('pointermove', map, 700, 400, touch(12)); // fingers spread from 100 to 200 px
    check('pinch zooms', near(view.scale / fitScale(), 2));
    pointer('pointerup', map, 700, 400, touch(12));
    check('one finger still holds', map.classList.contains('drag') && pointers.size === 1);
    pointer('pointercancel', map, 500, 400, touch(11));
    check('pinch ends', !map.classList.contains('drag') && pointers.size === 0 && !dialog.open);
    fit();
  }

  function checkFilters() {
    const spawn = $('#markers .marker[data-kind="spawn"]');
    const other = $('#markers .marker:not([data-kind="spawn"])');
    $('#filters').click();
    check('filter panel opens', !$('#filterPanel').hidden && $('#filters').getAttribute('aria-expanded') === 'true'
      && view.panel === 'filters');
    $('#filters').click();
    check('filter panel closes', $('#filterPanel').hidden && $('#filters').getAttribute('aria-expanded') === 'false'
      && view.panel === null);

    filterBox('portal').click();
    check('kind filter hides markers of that kind', !shown(pin('m_a')) && shown(spawn));
    filterBox('portal').click();
    check('kind filter shows them again', shown(pin('m_a')));
    filterBox('spawn').click();
    check('spawn filter hides the stones only', !shown(spawn) && shown(other) && shown(pin('m_a')));
    filterBox('spawn').click();
    check('spawn filter off', shown(spawn));
    $('#hideDone').click();
    check('hide-done hides finished markers only', !shown(pin('m_a')) && shown(spawn));
    $('#hideDone').click();
    check('hide-done off', shown(pin('m_a')));
  }

  function checkVisibility() {
    $('#toggle').click();
    check('toggle hides the markers', !shown($('#markers')) && $('#status').textContent.endsWith('markers hidden')
      && !$('#toggle').checked);
    $('#toggle').click();
    check('toggle shows them again', shown($('#markers')) && $('#toggle').checked && /markers: \d+$/.test($('#status').textContent));
  }

  async function checkOffline() {
    const said = [];
    const observer = new MutationObserver(() => said.push([saveMessage(), $('#saveState').classList.contains('error')]));
    observer.observe($('#saveMessage'), { childList: true });
    window.fetch = () => Promise.reject(Error('down'));
    focusWindow();
    await settled();
    focusWindow();
    await settled();
    window.fetch = realFetch;
    focusWindow();
    await settled();
    observer.disconnect();
    check('a server that does not answer is said so once, and so is its return', JSON.stringify(said) === JSON.stringify([
      ['The atlas is not answering: changes cannot be saved now', true], ['The atlas answers again', false]]));
  }

  // A kind of the player's own, made in the marker editor, on the first island of the area drawn.
  async function checkNewKind() {
    mouse('dblclick', map, ...toScreen([230, 130]));
    kindInput.value = '';
    fire(kindInput, new Event('change'));
    check('"New kind…" asks for a name and an icon', dialog.open && !$('#newKind').hidden && $('#kindLabel').required
      && $('#kindIcon').required);
    nameInput.value = 'Amber vein';
    form.requestSubmit();
    check('a new kind needs both fields', dialog.open && !customKinds.custom_1);
    $('#kindLabel').value = ' Amber ';
    $('#kindIcon').value = '🟡';
    networkDown();
    form.requestSubmit();
    await until(() => $('#dialogError').textContent);
    check('a kind that was not saved is not added, and the dialog says why', dialog.open && !kinds.custom_1
      && $('#dialogError').textContent === 'Not saved: network down' && $('#kindLabel').validationMessage === ''
      && !editor.busy);
    window.fetch = realFetch;
    const before = drawn()[0].markers?.length ?? 0;
    form.requestSubmit();
    form.requestSubmit();
    await until(() => !dialog.open);
    await settled();
    const marker = drawn()[0].markers.at(-1);
    check('Save works again after a failure, and a second Enter while the kind is being saved adds nothing',
      drawn()[0].markers.length === before + 1 && Object.keys(customKinds).join() === 'custom_1' && !editor.busy
      && $('#dialogError').textContent === '');
    check('a kind named like a built-in property is just an unknown kind', kindOf('constructor').join() === 'constructor,📍'
      && kindOf('__proto__')[1] === '📍');
    check('the new kind is saved and used at once', !dialog.open && customKinds.custom_1.join() === 'Amber,🟡'
      && marker.kind === 'custom_1' && marker.label === 'Amber vein' && pin(marker.id).querySelector('title').textContent === 'Amber vein'
      && pin(marker.id).textContent.includes('🟡') && kindInput.querySelector('optgroup[label="Your own"] option').textContent === '🟡 Amber'
      && filterBox('custom_1').checked && $('#mapLegend').textContent.includes('Amber'));
    click([230, 130], pin(marker.id));
    check('the editor shows the kind of the marker', kindInput.value === 'custom_1' && $('#newKind').hidden
      && !$('#kindLabel').required);
    window.confirm = () => true;
    $('#deleteMarker').click();
    await settled();
    check('the kind stays after its last marker is gone', !filterBox('custom_1') && !!kinds.custom_1
      && drawn()[0].markers.length === before);
    const ghost = { areaId: 'area_1', islandId: drawn()[0].id, marker: { id: 'ghost', kind: 'zzz', label: 'Old', position: [0, 0] } };
    openEditor(ghost, [0, 0]);
    check('a marker of an unknown kind keeps it in the editor', kindInput.value === 'zzz');
    nameInput.value = ' ';
    form.requestSubmit();
    $('#cancelMarker').click();
    openEditor(ghost, [0, 0]);
    check('old complaints do not block the next marker', nameInput.validationMessage === ''
      && kindInput.querySelectorAll('option[value="zzz"]').length === 1);
    $('#cancelMarker').click();
  }

  // The exported page only shows the map: `calls` counts the requests it made, and it must have made none.
  async function checkViewOnly(calls) {
    const portal = pin('m_a');
    mouse('dblclick', map, ...toScreen([17, 23]));
    check('a double click on an island adds no marker here, and says nothing', !dialog.open && $('#saveState').hidden);
    const [x, y] = center(portal);
    pointer('pointerdown', portal, x, y);
    pointer('pointerup', map, x, y);
    check('a click on a marker opens nothing', !dialog.open && pointers.size === 0);
    check('nor does a right click', mouse('contextmenu', portal) && !dialog.open);
    const cx = view.cx;
    pointer('pointerdown', portal, x, y);
    pointer('pointermove', map, x + 40, y + 30);
    pointer('pointerup', map, x + 40, y + 30);
    check('dragging a marker pans the map and leaves the marker where it is', near(view.cx, cx - 40 / view.scale)
      && !dragged(portal) && !dialog.open);
    check('the standalone page has no datasets, no editing, and keeps nothing in the browser', areas.length === 0
      && $('#draw').hidden && $('#drawPanel').hidden && localStorage.length === 0 && !leaving()
      && $('#help').textContent === texts['help.view']);
    focusWindow();
    await sleep(POLL_MS + 50);
    check('the standalone page asks no server for anything', calls() === 0);
  }

  // ---------- Drawing (served page only): every change is saved at once, and the page stays ----------

  const DRAWN = '[data-dataset="area_1"] [data-island]';
  const SOUTH = '[data-dataset="area_2"] [data-island]';
  const MAP_MARKER = '[data-dataset="area_1"] .marker';
  const PUT_AWAY = 'What you were editing was changed elsewhere, so the edit was put away.';
  const GONE = 'Not saved: that is no longer on the map as it was';
  const CONFLICT = 'Not saved: The world was changed elsewhere, so this change was not saved';
  const drawn = () => areaById('area_1')?.islands ?? [];
  const south = () => areaById('area_2');
  const areaNames = () => [...$('#drawArea').options].map((option) => option.textContent).join('|');
  const selectArea = (id) => {
    $('#drawArea').value = id;
    fire($('#drawArea'), new Event('change'));
  };
  const pickNewArea = (name) => {
    window.prompt = () => name;
    $('#areaNew').click();
    return settled();
  };
  const [A, B, C, D] = [[200, 100], [300, 100], [300, 200], [200, 200]];
  const LATE = [[420, 220], [470, 220], [445, 260]];
  const toScreen = ([x, y]) =>
    [map.clientWidth / 2 + (x - view.cx) * view.scale, map.clientHeight / 2 + (y - view.cy) * view.scale];
  const press = (world, target = map) => pointer('pointerdown', target, ...toScreen(world));
  const release = (world, extra) => pointer('pointerup', map, ...toScreen(world), extra);
  const click = (world, target) => {
    press(world, target);
    release(world);
  };
  const dragPoint = (from, to) => {
    press(from);
    pointer('pointermove', map, ...toScreen(to));
    release(to);
  };
  const ctrl = (code, shiftKey = false) =>
    fire(window, new KeyboardEvent('keydown', { code, ctrlKey: true, shiftKey, bubbles: true, cancelable: true }));
  const tool = (name) => $(`#drawPanel [data-tool="${name}"]`);
  const pick = (name) => draw.tool === name || tool(name).click();
  const count = () => draw.draft.points.length;
  const at = (p, q, eps = 0.02) => near(p[0], q[0], eps) && near(p[1], q[1], eps);
  // A double click lands on whole pixels: returns the point of the world it lands on.
  const dblclickAt = (world) => {
    const [x, y] = toScreen(world).map(Math.round);
    mouse('dblclick', map, x, y);
    return toWorld({ clientX: x, clientY: y });
  };
  const hint = () => $('#drawHint').textContent;
  const refused = () => $('#drawHint').classList.contains('error');

  function checkDraftHistory() {
    ctrl('KeyZ');
    check('ctrl+z removes the last point', count() === 3);
    ctrl('KeyY');
    check('ctrl+y brings it back', count() === 4 && at(draw.draft.points[3], D));
    ctrl('KeyY');
    check('redo at the end does nothing', count() === 4 && $('#drawRedo').disabled && !$('#drawUndo').disabled);
    ctrl('KeyZ');
    ctrl('KeyZ', true);
    check('ctrl+shift+z redoes too', count() === 4);
    $('#drawUndo').click();
    check('undo button', count() === 3 && !$('#drawRedo').disabled);
    $('#drawRedo').click();
    check('redo button', count() === 4);
  }

  function checkDraftPoints() {
    dragPoint(C, [320, 220]);
    check('dragging moves a point', count() === 4 && at(draw.draft.points[2], [320, 220]));
    ctrl('KeyZ');
    check('a drag is undone in one step', at(draw.draft.points[2], C));
    mouse('contextmenu', map, ...toScreen(B));
    check('right click removes a point', count() === 3 && at(draw.draft.points[1], C));
    mouse('contextmenu', map, ...toScreen([250, 150]));
    check('right click elsewhere keeps the points', count() === 3);
    ctrl('KeyZ');

    const before = JSON.stringify(draw.draft.points);
    const touch = { pointerId: 2, pointerType: 'touch' };
    press(A);
    pointer('pointerdown', map, 600, 600, touch);
    pointer('pointermove', map, 620, 620, touch);
    pointer('pointerup', map, 620, 620, touch);
    release(A);
    check('a second finger cancels the point drag', JSON.stringify(draw.draft.points) === before);
    fit();
  }

  function checkDraftCancel() {
    const saved = scene.undo;
    press(C);
    pointer('pointermove', map, ...toScreen([340, 240]));
    key('Escape');
    pointer('pointermove', map, ...toScreen([350, 250]));
    release([350, 250]);
    check('escape during a point drag clears the draft, and the rest of the drag leaves it empty', draw.tool === 'island'
      && count() === 0 && !draw.undo.length && pointers.size === 0 && !leaving());
    fit();
    click(A);
    mouse('contextmenu', map, ...toScreen(A));
    ctrl('KeyZ');
    check('undo brings back the only point instead of undoing a saved change', count() === 1 && !sync.changing
      && scene.undo === saved);
    key('Escape');
    check('escape clears the draft but keeps the tool', draw.tool === 'island' && count() === 0 && !leaving());
    key('Escape');
    check('second escape drops the tool', draw.tool === null && draw.draft === null && !map.classList.contains('placing'));
    tool('island').click();
    tool('island').click();
    check('a tool button toggles', draw.tool === null && tool('island').getAttribute('aria-pressed') === 'false');
    tool('island').click();
    [A, B, C].forEach((p) => click(p));
    $('#drawCancel').click();
    check('cancel button clears the draft', draw.tool === 'island' && count() === 0);
  }

  async function createArea() {
    fit();
    check('nothing is drawn yet', !$('[data-dataset="area_1"]') && $('#drawPanel').hidden && !$('#draw').hidden);
    $('#filters').click();
    $('#draw').click();
    check('draw panel opens and closes the filters', !$('#drawPanel').hidden && $('#filterPanel').hidden
      && $('#draw').getAttribute('aria-expanded') === 'true' && view.panel === 'draw' && hint().startsWith('Pick a tool'));
    check('with nothing saved yet there is nothing to undo or redo', scene.undo === 0 && scene.redo === 0
      && $('#drawUndo').disabled && $('#drawRedo').disabled);
    ctrl('KeyZ');
    ctrl('KeyY');
    check('and the shortcuts ask the server for nothing', !sync.changing && !sync.waiting && !refused());
    check('every dataset is an area', areas.length === 1 && $('#drawArea').value === 'd' && areaNames() === 'd'
      && !$('#areaRename').disabled && !$('#areaDelete').disabled);
    await pickNewArea(null);
    check('a cancelled new area keeps the selection', $('#drawArea').value === 'd' && areas.length === 1 && scene.undo === 0);
    tool('island').click();
    [A, B, C].forEach((p) => click(p));
    $('#drawName').value = 'Reef';
    $('#drawBiome').value = 'swamp';
    await pickNewArea(' North Isles ');
    check('a new area is saved at once, numbered and selected', areas.length === 2 && areas[1].id === 'area_1'
      && areas[1].name === 'North Isles' && areas[1].islands.length === 0 && $('#drawArea').value === 'area_1'
      && areaNames() === 'd|North Isles' && scene.undo === 1 && scene.redo === 0);
    check('the outline being drawn survives creating an area, with its name and biome', draw.tool === 'island'
      && count() === 3 && at(draw.draft.points[2], C) && $('#drawName').value === 'Reef' && $('#drawBiome').value === 'swamp'
      && $('#draftPoints').getAttribute('d').split('M').length === 4 && leaving());
  }

  async function drawIsland() {
    key('Escape');
    check('island tool starts a draft', draw.tool === 'island' && draw.draft.kind === 'island'
      && tool('island').getAttribute('aria-pressed') === 'true' && map.classList.contains('placing')
      && !$('#drawName').hidden && $('#drawName').value === '' && $('#drawFinish').disabled && !leaving());
    click(A);
    click(B);
    key('Enter');
    check('two points are not a shape', count() === 2 && $('#drawFinish').disabled && leaving() && !sync.changing);
    const twoPoints = $('#draftShape').getAttribute('d');
    pointer('pointermove', map, ...toScreen(C));
    check('the cursor previews the next point', at(draw.hover, C) && $('#draftShape').getAttribute('d') !== twoPoints
      && $('#draftShape').getAttribute('d').includes('Q'));
    click(C);
    click(D);
    pointer('pointerdown', map, ...toScreen([400, 300]), { button: 1 });
    pointer('pointerup', map, ...toScreen([400, 300]), { button: 1 });
    check('a middle click is not a click', count() === 4);
    check('clicks add points', count() === 4 && at(draw.draft.points[3], D) && !$('#drawFinish').disabled
      && $('#draftPoints').getAttribute('d').split('M').length === 5);
    mouse('dblclick', map, ...toScreen(D));
    check('double click places no marker while drawing', !dialog.open);

    checkDraftHistory();
    checkDraftPoints();
    checkDraftCancel();

    [A, B, C, D].forEach((p) => click(p));
    networkDown();
    key('Enter');
    await settled();
    check('a failed save keeps the draft', hint() === 'Not saved: network down' && refused() && draw.error === hint()
      && count() === 4 && drawn().length === 0 && !sync.changing);
    pointer('pointermove', map, ...toScreen([250, 150]));
    check('the error stays while the cursor moves', hint() === 'Not saved: network down');
    window.fetch = realFetch;
    $('#drawBiome').value = 'plains';
    $('#drawName').value = ' Isle ';

    // What the user set up on the page is not touched by a save: the page does not reload.
    filterBox('spawn').click();
    $('#hideDone').click();
    zoom(1.3, 200, 150);
    const before = JSON.stringify([view, map.getAttribute('viewBox')]);
    click(A); // clicking the first point closes the shape
    await settled();
    const [island] = drawn();
    check('the island is saved and drawn', drawn().length === 1 && island.name === 'Isle' && island.biome === 'plains'
      && island.points.length === 4 && island.outline.startsWith('M') && island.id.startsWith('i_')
      && document.querySelectorAll(DRAWN).length === 1 && $(DRAWN + ' title').textContent === 'Isle'
      && $('#worldTitle').textContent === 'Midgard · islands: 2' && scene.undo === 2 && !refused());
    check('panel, tool, area and biome stay; the tool starts a new shape', !$('#drawPanel').hidden && draw.tool === 'island'
      && count() === 0 && $('#drawBiome').value === 'plains' && $('#drawName').value === '' && $('#drawArea').value === 'area_1');
    check('the view stays where it was over a save', JSON.stringify([view, map.getAttribute('viewBox')]) === before
      && !near(view.scale, fitScale(), 0.01));
    check('hidden kinds and "Hide completed" stay over a save', !filterBox('spawn').checked && $('#hideDone').checked
      && !shown($('#markers .marker[data-kind="spawn"]')) && shown($('#markers .marker[data-kind="home"]'))
      && !shown(pin('m_a')) && filters.hiddenKinds.has('spawn'));
    filterBox('spawn').click();
    $('#hideDone').click();
    fit();
  }

  async function drawRegion() {
    const [island] = drawn();
    tool('region').click();
    check('region tool', draw.draft.kind === 'region' && $('#drawName').hidden && hint().includes('inside an island'));
    click([250, 150]);
    check('a region must start on an island', count() === 0 && draw.draft.island === null);
    const land = $(DRAWN + ' > path');
    click([210, 110], land);
    ctrl('KeyZ');
    click([250, 150]);
    check('with its points undone a region must start on an island again', count() === 0 && hint().includes('inside an island'));
    click([210, 110], land);
    click([290, 110], land);
    click([290, 190]);
    click([210, 190]);
    check('region points', count() === 4 && draw.draft.island === island.id);
    $('#drawBiome').value = 'mountains';
    $('#drawFinish').click();
    await settled();

    const [region] = drawn()[0].regions;
    check('the region is saved and drawn', drawn()[0].regions.length === 1 && region.biome === 'mountains'
      && region.path.startsWith('M') && !!$(DRAWN + ' [data-region="0"]') && draw.tool === 'region' && count() === 0);
    const inRegion = ([x, y]) => x > 210 && x < 290 && y > 110 && y < 190;
    check('a mountain region gets snowy peaks inside it', region.peaks.length > 0
      && region.peaks.every(([x, y, w, h]) => inRegion([x, y]) && inRegion([x - w, y + h]) && inRegion([x + w, y + h]))
      && $(DRAWN + ' [data-region="0"]').innerHTML.includes('fill: var(--snow)')
      && !$(DRAWN + ' [data-region="0"]').innerHTML.includes('pat-mountains'));
    const big = placePeaks([[0, 0], [5000, 0], [5000, 5000], [0, 5000]]);
    check('a small shape gets no peak, a large one gets them all over', placePeaks([[0, 0], [9, 0], [9, 9]]).length === 0
      && big.length <= MAX_PEAKS && big.length > MAX_PEAKS / 2 && Math.max(...big.map((peak) => peak[1])) > 4000);
  }

  async function editRegion() {
    tool('edit').click();
    check('edit waits for a shape', draw.tool === 'edit' && draw.draft === null && hint().startsWith('Click an island'));
    click([10, 10]);
    check('edit ignores the sea', draw.draft === null);
    click([250, 140], $(DRAWN + ' [data-region] path'));
    check('edit loads the region', draw.draft.kind === 'region' && draw.draft.island === drawn()[0].id
      && draw.draft.was === shapeOf(drawn()[0].regions[0]) && count() === 4
      && $('#drawBiome').value === 'mountains' && $('#drawName').hidden);
    pointer('pointermove', map, 10, 10);
    check('edit has no cursor preview', draw.hover === null);
    click([250, 108]);
    check('a click inserts a point into the closest side', count() === 5 && at(draw.draft.points[1], [250, 108]));
    click([210, 110]);
    check('clicking the first point does not finish an edit', count() === 5 && draw.draft !== null && !sync.changing);
    $('#drawBiome').value = 'swamp';
    $('#toggle').click();
    key('Enter');
    await settled();
    const [region] = drawn()[0].regions;
    check('the edited region is saved', drawn()[0].regions.length === 1 && region.biome === 'swamp' && region.points.length === 5
      && !('peaks' in region) && $(DRAWN + ' [data-region="0"]').innerHTML.includes('pat-swamp'));
    check('the edit tool stays, ready for the next shape', draw.tool === 'edit' && draw.draft === null);
    check('hidden markers stay hidden over a save', !view.visible && !shown($('#markers'))
      && $('#status').textContent.endsWith('markers hidden') && !$('#toggle').checked);
    $('#toggle').click();
  }

  async function editIsland() {
    click([205, 195], $(DRAWN + ' > path'));
    check('edit loads the island', draw.draft.kind === 'island' && draw.draft.was === shapeOf(drawn()[0]) && count() === 4
      && $('#drawName').value === 'Isle' && !$('#drawName').hidden && $('#drawBiome').value === 'plains');
    dragPoint(C, [330, 230]);
    $('#drawName').value = '';
    key('Enter', $('#drawName'));
    await settled();
    check('Enter in the name field saves the edited island', drawn().length === 1 && !('name' in drawn()[0])
      && at(drawn()[0].points[2], [330, 230]) && drawn()[0].regions.length === 1 && draw.draft === null
      && $(DRAWN + ' title').textContent === drawn()[0].id);
  }

  async function undoAndRedoSaved() {
    check('saved changes can be undone, and there is nothing to redo', scene.undo === 5 && scene.redo === 0
      && !$('#drawUndo').disabled && $('#drawRedo').disabled);
    ctrl('KeyZ');
    await settled();
    check('ctrl+z restores the previous save', drawn()[0].name === 'Isle' && at(drawn()[0].points[2], C)
      && $(DRAWN + ' title').textContent === 'Isle' && scene.undo === 4 && scene.redo === 1 && !$('#drawRedo').disabled);
    $('#drawRedo').click();
    await settled();
    check('redo applies the change again', !('name' in drawn()[0]) && at(drawn()[0].points[2], [330, 230])
      && scene.undo === 5 && scene.redo === 0 && $('#drawRedo').disabled);
  }

  async function erase() {
    tool('erase').click();
    let asked = '';
    window.confirm = (text) => {
      asked = text;
      return false;
    };
    click([250, 140], $(DRAWN + ' [data-region] path'));
    check('erase asks first', asked === 'Delete this region?' && drawn()[0].regions.length === 1 && draw.draft === null
      && !sync.changing);
    asked = '';
    click([10, 10]);
    check('erase ignores the sea', asked === '');
    window.confirm = () => true;
    click([250, 140], $(DRAWN + ' [data-region] path'));
    await settled();
    check('the region is erased, the island stays', drawn().length === 1 && drawn()[0].regions.length === 0
      && !$(DRAWN + ' [data-region]') && draw.tool === 'erase');

    // An island without a name is called by its id.
    window.confirm = (text) => text === `Delete the island "${drawn()[0].id}"? Its regions and markers (0) will be deleted with it.`;
    click([205, 195], $(DRAWN + ' > path'));
    await settled();
    check('the island is erased, its area stays', drawn().length === 0 && !$(DRAWN) && areas.length === 2
      && $('#drawArea').value === 'area_1' && $('#worldTitle').textContent === 'Midgard · islands: 1');
    ctrl('KeyZ');
    await settled();
    check('undo brings the island back', drawn().length === 1 && document.querySelectorAll(DRAWN).length === 1
      && drawn()[0].points.length === 4);
  }

  async function secondArea() {
    await pickNewArea('Юг');
    check('areas stay in the order they were added', areas.map((area) => area.id).join() === 'd,area_1,area_2'
      && areaNames() === 'd|North Isles|Юг' && $('#drawArea').value === 'area_2');
    tool('island').click();
    [[100, 250], [150, 250], [125, 290]].forEach((p) => click(p));
    const made = countFetches();
    key('Enter');
    key('Enter');
    await settled();
    window.fetch = realFetch;
    check('a new island goes to the selected area, once however often Enter is pressed', south().islands.length === 1
      && made.post === 1 && drawn().length === 1 && !!$(SOUTH));

    const saved = scene.undo;
    window.prompt = () => null;
    $('#areaRename').click();
    let offered = '';
    window.prompt = (text, current) => {
      offered = current;
      return 'Юг';
    };
    $('#areaRename').click();
    check('rename offers the current name; cancelling or keeping it saves nothing', offered === 'Юг'
      && !sync.changing && scene.undo === saved && south().name === 'Юг');

    // A shape being edited has its name and biome in the form only: they must stay over the rename too.
    tool('edit').click();
    click([125, 262], $(SOUTH + ' > path'));
    $('#drawName').value = 'Reef';
    $('#drawBiome').value = 'swamp';
    window.prompt = () => ' South ';
    $('#areaRename').click();
    await settled();
    const editing = () => draw.tool === 'edit' && draw.draft?.kind === 'island' && draw.draft.area === 'area_2'
      && count() === 3 && $('#drawName').value === 'Reef' && $('#drawBiome').value === 'swamp';
    check('the area is renamed, its islands stay', south().name === 'South' && south().islands.length === 1
      && areaNames() === 'd|North Isles|South' && $('#drawArea').value === 'area_2' && scene.undo === saved + 1);
    check('the shape being edited keeps its points, name and biome over the rename', editing());

    selectArea('area_1');
    let asked = '';
    window.confirm = (text) => {
      asked = text;
      return false;
    };
    $('#areaDelete').click();
    check('deleting an area asks first, saying what goes with it',
      asked === 'Delete the area "North Isles"? Its islands (1) and markers (0) will be deleted with it.' && areas.length === 3
      && !sync.changing);
    window.confirm = () => true;
    const before = JSON.stringify(areaById('area_1'));
    $('#areaDelete').click();
    await settled();
    check('the area is deleted with its islands; the selection falls back to the first area',
      areas.map((area) => area.id).join() === 'd,area_2' && !$('[data-dataset="area_1"]') && areaNames() === 'd|South'
      && $('#drawArea').value === 'd' && draw.area === 'd');
    check('the shape being edited in another area stays over the deletion', editing());
    ctrl('KeyZ');
    check('while a shape is open, undo belongs to its points, not to saved changes', !sync.changing && areas.length === 2);
    key('Escape');
    check('escape puts the edited shape away and keeps the tool', draw.tool === 'edit' && draw.draft === null);
    ctrl('KeyZ');
    await settled();
    check('undo brings the deleted area back as it was, at its place in the list',
      areas.map((area) => area.id).join() === 'd,area_1,area_2' && areaNames() === 'd|North Isles|South'
      && JSON.stringify(areaById('area_1')) === before && document.querySelectorAll(DRAWN).length === 1
      && south().islands.length === 1);

    // Another page changes the area just ahead of every try this page makes.
    selectArea('area_2');
    let tries = 0;
    window.fetch = async (url, options) => {
      if (options?.method === 'POST') {
        tries++;
        await elsewhere('area', (now) => ({ area: { ...now.areas.find((area) => area.id === 'area_2'), name: tries < ATTEMPTS ? `South ${tries}` : 'South' } }));
      }
      return realFetch(url, options);
    };
    window.prompt = () => 'Mine';
    $('#areaRename').click();
    await settled();
    window.fetch = realFetch;
    focusWindow();
    await until(() => south().name === 'South');
    check(`a change that keeps meeting changes made elsewhere is given up after ${ATTEMPTS} tries`, tries === ATTEMPTS
      && hint() === CONFLICT && refused());
    key('Escape');
  }

  async function handWritten() {
    check('there are saved changes to undo', draw.tool === null && scene.undo > 5 && !$('#drawUndo').disabled);
    await handEdit('01.json', JSON.stringify({ ...areas[0], outside: true }));
    await until(() => areas[0].outside);
    check('a file edited by hand is shown by itself; what was saved before it can no longer be undone',
      areas[0].outside === true && scene.undo === 0 && scene.redo === 0 && $('#drawUndo').disabled && $('#drawRedo').disabled
      && !$('#drawPanel').hidden);

    check('the legend shows the marker icons', $('#legend').textContent.includes('Sacrificial Stones')
      && $('#mapLegend').textContent.includes('Portal'));
    const [island] = areas[0].islands;
    check('a hand-written island has no points yet', areas[0].id === 'd' && !island.points);
    tool('edit').click();
    click([17, 23], $('[data-dataset="d"] [data-island] > path'));
    const inside = (points, x0, y0) => points.every(([x, y]) => x >= x0 && x <= x0 + 10 && y >= y0 && y <= y0 + 10);
    check('its outline is turned into points on the map', draw.draft.kind === 'island' && count() === 8
      && inside(draw.draft.points, 10, 20) && $('#drawName').value === 'Island <1>');
    key('Enter');
    await settled();
    const [saved] = areas[0].islands;
    check('a hand-written island is saved in its own coordinates, with everything on it', saved.points.length === 8
      && inside(saved.points, 0, 0) && saved.name === 'Island <1>' && saved.lore === 'kept too'
      && saved.markers.length === 4 && saved.regions.length === 2 && saved.regions[0].peaks.length === 1
      && document.querySelectorAll('#markers .marker').length === 4 && areas[0].outside === true && scene.undo === 1);
  }

  // ---------- Markers (served page only): each is on an island, with no tool needed ----------

  async function markersOnIslands() {
    const marker = () => drawn()[0].markers[0];
    const dragMapMarker = (from, to) => {
      press(from, $(MAP_MARKER));
      pointer('pointermove', map, ...toScreen(to));
      release(to);
    };
    key('Escape');
    check('markers are changed with no tool in hand, the panel still open', draw.tool === null && view.panel === 'draw');
    $('#toggle').click();
    filterBox('spawn').click();
    const undone = scene.undo;
    mouse('dblclick', map, ...toScreen([10, 400]));
    check('a double click on the sea opens nothing and says a marker goes on an island', !dialog.open && toldOnIsland()
      && !sync.changing && scene.undo === undone);
    const spot = dblclickAt([250, 150]);
    check('a double click on an island opens the marker editor for that island', dialog.open
      && $('#dialogTitle').textContent === 'New marker' && $('#deleteMarker').hidden && $('#newKind').hidden
      && kindInput.value === 'poi' && nameInput.value === '' && !doneInput.checked && at(editor.position, spot) && at(spot, [250, 150], 1)
      && editor.place.areaId === 'area_1' && editor.place.islandId === drawn()[0].id && !editor.place.marker);
    check('editor shows position', $('#dialogPosition').textContent === `Atlas coordinates: ${spot.map((v) => v.toFixed(1)).join(', ')}`);
    mouse('dblclick', map, ...toScreen([270, 180]));
    check('editor does not reopen while open', at(editor.position, spot));
    $('#deleteMarker').click();
    check('nothing to delete for a new marker', dialog.open);
    kindInput.value = 'spawn';
    fire(kindInput, new Event('change'));
    check('placeholder follows kind', nameInput.placeholder === 'Sacrificial Stones');
    nameInput.value = '   ';
    form.requestSubmit();
    check('blank name is rejected', dialog.open && nameInput.validationMessage === 'Enter a label');
    fire(nameInput, new Event('input'));
    check('typing clears the error', nameInput.validationMessage === '');
    await submit(' Stones 2 ');
    check('the marker is saved on its island', drawn()[0].markers.length === 1 && marker().kind === 'spawn'
      && marker().label === 'Stones 2' && at(marker().position, spot) && marker().id.startsWith('k_')
      && !('done' in marker()) && $(MAP_MARKER).dataset.marker === marker().id && $(MAP_MARKER + ' text').textContent === 'Stones 2'
      && scene.undo === undone + 1 && $('#saveState').hidden);
    check('saving a marker shows the markers, its kind included', view.visible && $('#toggle').checked
      && filterBox('spawn').checked && shown($(MAP_MARKER)) && $('#status').textContent.endsWith('markers: 5'));
    const id = marker().id;
    ctrl('KeyZ');
    await settled();
    check('undo takes a new marker away', !drawn()[0].markers?.length && !$(MAP_MARKER) && scene.redo === 1);
    ctrl('KeyY');
    await settled();
    check('and redo brings it back', marker().id === id && !!$(MAP_MARKER));

    const touch = { pointerId: 2, pointerType: 'touch' };
    press(spot, $(MAP_MARKER));
    pointer('pointerdown', map, 600, 600, touch);
    pointer('pointermove', map, 620, 620, touch);
    pointer('pointerup', map, 620, 620, touch);
    release(spot);
    check('a second finger cancels the marker drag', !dragged($(MAP_MARKER)) && !dialog.open && !sync.changing);
    networkDown();
    dragMapMarker(spot, [270, 170]);
    check('a dragged marker follows the pointer', dragged($(MAP_MARKER))
      && !$(MAP_MARKER + ' > rect').getAttribute('transform'));
    await settled();
    check('a failed move puts the marker back and says why where saving is told', saveFailed('Not saved: network down')
      && !dragged($(MAP_MARKER)) && at(marker().position, spot) && !refused());
    window.fetch = realFetch;
    dragMapMarker(spot, [270, 170]);
    await settled();
    check('a dragged marker is saved at its new place', $('#saveState').hidden && drawn()[0].markers.length === 1
      && at(marker().position, [270, 170]) && marker().label === 'Stones 2' && !('label_offset' in marker())
      && !dragged($(MAP_MARKER)));
    const saved = scene.undo;
    dragMapMarker([270, 170], [10, 400]);
    check('a marker dropped on the sea goes back where it was, and the page says why', toldOnIsland()
      && !dragged($(MAP_MARKER)) && !sync.changing && scene.undo === saved && at(marker().position, [270, 170]));

    const leader = () => $(MAP_MARKER + ' > path');
    const onFile = leader().getAttribute('d');
    const dragLabel = () => {
      press([270, 200], $(MAP_MARKER + ' > rect'));
      pointer('pointermove', map, ...toScreen([320, 180]));
      release([320, 180]);
    };
    networkDown();
    dragLabel();
    // The marker is drawn k times its size on file, around its point, so is its label offset; the drag
    // moves the label (50, -20) on the map whatever k is.
    const k = markerScale();
    const [x, y, labelX, labelY] = leader().getAttribute('d').match(/-?[\d.]+/g).map(Number);
    check('a dragged label moves alone and the leader line follows', !dragged($(MAP_MARKER))
      && $(MAP_MARKER + ' > rect').getAttribute('transform') === $(MAP_MARKER + ' > text').getAttribute('transform')
      && at([x, y], [270, 170]) && at([x + (labelX - x) * k, y + (labelY - y) * k], [320, 150 + 30 * k]));
    await settled();
    check('a failed label move puts the label back', saveFailed('Not saved: network down') && leader().getAttribute('d') === onFile
      && !$(MAP_MARKER + ' > rect').getAttribute('transform'));
    window.fetch = realFetch;
    dragLabel();
    await settled();
    check('a dragged label is saved as an offset, the marker stays', at(marker().position, [270, 170])
      && at(marker().label_offset, [50 / k, 30 - 20 / k]));

    // Onto the hand-written island of the area that has an origin: the marker is put in its coordinates.
    const hand = () => areaById('d').islands[0].markers;
    const before = scene.undo;
    dragMapMarker([270, 170], [17, 23]);
    await settled();
    const moved = hand().find((m) => m.id === id);
    check('a marker dropped on an island of another area moves there, in that area\'s coordinates, in one step',
      drawn()[0].markers.length === 0 && hand().length === 5 && at(moved.position, [7, 3]) && at(moved.label_offset, [50 / k, 30 - 20 / k])
      && moved.label === 'Stones 2' && pin(id).closest('[data-dataset]').dataset.dataset === 'd' && scene.undo === before + 1);
    ctrl('KeyZ');
    await settled();
    check('undo brings a moved marker back to its island', marker().id === id && at(marker().position, [270, 170])
      && hand().length === 4 && pin(id).closest('[data-dataset]').dataset.dataset === 'area_1' && scene.undo === before);

    click([270, 170], $(MAP_MARKER + ' text'));
    check('a click on a marker opens it', dialog.open && $('#dialogTitle').textContent === 'Edit marker'
      && editor.id === id && nameInput.value === 'Stones 2' && kindInput.value === 'spawn' && !doneInput.checked
      && !$('#deleteMarker').hidden && at(editor.position, [270, 170]));
    await submit('Altar', 'boss', true);
    check('an edited marker keeps its id and place, and can be completed', drawn()[0].markers.length === 1
      && marker().kind === 'boss' && marker().id === id && marker().label === 'Altar' && marker().done === true
      && at(marker().position, [270, 170]) && at(marker().label_offset, [50 / k, 30 - 20 / k]) && $(MAP_MARKER).dataset.kind === 'boss'
      && $(MAP_MARKER).classList.contains('done') && $(MAP_MARKER + ' text').getAttribute('text-decoration') === 'line-through');
    $('#hideDone').click();
    check('"Hide completed" hides it', !shown($(MAP_MARKER)));
    $('#hideDone').click();
    check('a right click on a marker opens it too', !mouse('contextmenu', $(MAP_MARKER)) && dialog.open && doneInput.checked);
    await submit('Altar', undefined, false);
    check('a marker no longer completed says nothing of it', !('done' in marker()) && !$(MAP_MARKER).classList.contains('done'));

    // A second marker on the island: what goes with the island, or its area, is counted when asked.
    mouse('dblclick', map, ...toScreen([240, 140]));
    await submit('Chest');
    let asked = '';
    window.confirm = (text) => {
      asked = text;
      return false;
    };
    selectArea('area_1');
    $('#areaDelete').click();
    check('deleting an area names how many islands and markers go with it',
      asked === 'Delete the area "North Isles"? Its islands (1) and markers (2) will be deleted with it.');
    pick('erase');
    click([205, 195], $(DRAWN + ' > path'));
    check('deleting an island names how many markers go with it',
      asked === `Delete the island "${drawn()[0].id}"? Its regions and markers (2) will be deleted with it.` && drawn().length === 1);
    window.confirm = () => true;
    click([205, 195], $(DRAWN + ' > path'));
    await settled();
    check('an island deleted takes its markers with it', drawn().length === 0 && !$(MAP_MARKER)
      && $('#status').textContent.endsWith('markers: 4'));
    ctrl('KeyZ');
    await settled();
    check('undo brings the island back with its markers', drawn()[0].markers.map((m) => m.label).join() === 'Altar,Chest'
      && document.querySelectorAll(MAP_MARKER).length === 2);
    key('Escape');

    click([270, 170], $(MAP_MARKER));
    window.confirm = () => false;
    $('#deleteMarker').click();
    check('deleting a marker asks first', dialog.open && drawn()[0].markers.length === 2);
    window.confirm = (text) => text === 'Delete this marker?';
    $('#deleteMarker').click();
    await settled();
    check('the marker is deleted', drawn()[0].markers.length === 1 && !pin(id) && !dialog.open);
    const panelWas = view.panel;
    setPanel(null);
    ctrl('KeyZ');
    await settled();
    check('undo brings a deleted marker back, with the Edit panel closed too', drawn()[0].markers.length === 2 && !!pin(id));
    networkDown();
    ctrl('KeyY');
    await settled();
    window.fetch = realFetch;
    check('an undo or redo that fails with the panel closed says so where it can be seen',
      !$('#saveState').hidden && $('#saveState').classList.contains('error') && drawn()[0].markers.length === 2);
    setPanel(panelWas);
    for (const label of ['Altar', 'Chest']) {
      click([270, 170], document.querySelector(MAP_MARKER));
      check(`the marker "${label}" opens`, nameInput.value === label);
      $('#deleteMarker').click();
      await settled();
    }
    check('and the island has no markers left', drawn()[0].markers.length === 0);
    await checkNewKind();

    // A hand-written marker of an area with an origin, at a place no round trip through the page keeps exactly.
    const stones = () => areaById('d').islands[0].markers.find((m) => m.id === 's');
    const place = JSON.stringify(stones().position);
    click([0, 0], $('[data-dataset="d"] .marker[data-marker="s"]'));
    check('a hand-written marker opens', dialog.open && nameInput.value === 'Stones' && editor.id === 's');
    await submit('Altar stones');
    check('a new label leaves the place of a marker as it was written, and what else it holds',
      stones().label === 'Altar stones' && JSON.stringify(stones().position) === place && stones().seen === 'kept as well'
      && !('done' in stones()) && $('#saveState').hidden);
  }

  // ---------- Other pages and hand edits: the page follows them and never overwrites them ----------

  const areaNow = (now, id) => now.areas.find((area) => area.id === id);
  const OTHER_ISLAND = { id: 'i_other', biome: 'meadows', outline: 'M400 100 L450 100 L450 150Z', points: [[400, 100], [450, 100], [450, 150]] };
  // The area as another page would save it, with `change` made to its first island.
  const firstIslandChanged = (change) => (now) => {
    const area = structuredClone(areaNow(now, 'area_1'));
    change(area.islands[0]);
    return { area };
  };

  async function changesElsewhere() {
    const drafting = () => draw.tool === 'island' && count() === 3 && at(draw.draft.points[2], LATE[2])
      && $('#drawName').value === 'Late' && $('#drawBiome').value === 'swamp' && $('#drawArea').value === 'area_1';
    pick('island');
    LATE.forEach((p) => click(p));
    $('#drawName').value = 'Late';
    $('#drawBiome').value = 'swamp';
    selectArea('area_1');
    const saved = scene.undo;
    await elsewhere('area', (now) => ({ area: { ...areaNow(now, 'area_1'), name: 'Northlands' } }));
    await until(() => areaById('area_1').name === 'Northlands');
    check('a change made on another page arrives by itself', areaNames() === 'd|Northlands|South' && scene.undo === saved + 1);
    check('and leaves the shape being drawn alone', drafting());

    beforeNextPost(() => elsewhere('area', (now) => {
      const area = areaNow(now, 'area_1');
      return { area: { ...area, islands: [...area.islands, OTHER_ISLAND] } };
    }));
    key('Enter');
    await settled();
    const late = drawn()[2];
    check('a new shape saved against a map changed elsewhere goes through, next to the other change', drawn().length === 3
      && drawn()[1].id === 'i_other' && late?.name === 'Late' && late.biome === 'swamp' && late.points.length === 3
      && !refused() && count() === 0 && document.querySelectorAll(DRAWN).length === 3 && !!$('[data-island="i_other"]')
      && $('#worldTitle').textContent === 'Midgard · islands: 5');

    const first = () => drawn()[0];
    const openFirst = () => click([205, 195], $(`[data-island="${first().id}"] > path`));
    pick('edit');
    openFirst();
    check('an island is open for editing', draw.draft?.kind === 'island' && draw.draft.island === first().id && count() === 4);
    await elsewhere('area', firstIslandChanged((island) => { island.name = 'Named elsewhere'; }));
    focusWindow();
    await until(() => !draw.draft);
    check('an island renamed elsewhere while it is edited: the edit is put away, and the page says so', hint() === PUT_AWAY
      && refused() && draw.tool === 'edit' && first().name === 'Named elsewhere' && $('#drawFinish').disabled && !leaving());
    key('Enter');
    $('#drawFinish').click();
    await settled();
    check('and finishing then writes nothing over the other change', first().name === 'Named elsewhere' && !sync.changing
      && hint() === PUT_AWAY);

    openFirst();
    dragPoint(A, [190, 90]);
    beforeNextPost(() => elsewhere('area', firstIslandChanged((island) => { island.lore = 'from elsewhere'; })));
    key('Enter');
    await settled();
    check('an edit saved after something else on the island changed elsewhere goes through and keeps that change',
      draw.draft === null && !refused() && hint() === 'Click an island or a region to edit it.' && first().lore === 'from elsewhere' && first().name === 'Named elsewhere'
      && at(first().points[0], [190, 90]));

    openFirst();
    dragPoint([190, 90], A);
    beforeNextPost(() => elsewhere('area', firstIslandChanged((island) => { island.biome = 'meadows'; })));
    key('Enter');
    await settled();
    check('an edit of an island that was changed elsewhere meanwhile is given up, not saved over it', hint() === GONE
      && refused() && draw.draft === null && first().biome === 'meadows' && at(first().points[0], [190, 90]));

    // Regions have no ids: an edited one is found again by what it is.
    pick('region');
    const land = () => $(`[data-island="${first().id}"] > path`);
    const region = (points) => {
      click(points[0], land());
      points.slice(1).forEach((p) => click(p));
      key('Enter');
      return settled();
    };
    const SECOND = [[260, 160], [290, 160], [275, 185]];
    $('#drawBiome').value = 'swamp';
    await region([[230, 130], [260, 130], [245, 155]]);
    await region(SECOND);
    check('two regions are drawn on the island', first().regions.length === 2 && !refused());
    pick('edit');
    click(SECOND[0], $(`[data-island="${first().id}"] [data-region="1"] path`));
    check('the second region is open for editing', draw.draft?.kind === 'region' && count() === 3
      && draw.draft.was === shapeOf(first().regions[1]));
    await elsewhere('area', firstIslandChanged((island) => island.regions.shift()));
    focusWindow();
    await until(() => first().regions.length === 1);
    check('a region before the edited one deleted elsewhere leaves the edit open', draw.draft?.kind === 'region'
      && count() === 3 && !refused());
    $('#drawBiome').value = 'plains';
    $('#drawFinish').click();
    await settled();
    check('and Finish saves the region that was being edited', !refused() && first().regions.length === 1
      && first().regions[0].biome === 'plains' && at(first().regions[0].points[0], SECOND[0]));
    click(SECOND[0], $(`[data-island="${first().id}"] [data-region="0"] path`));
    await elsewhere('area', firstIslandChanged((island) => { island.regions[0].biome = 'swamp'; }));
    focusWindow();
    await until(() => !draw.draft);
    check('a region changed elsewhere while it is edited is put away, and the page says so', hint() === PUT_AWAY
      && first().regions[0].biome === 'swamp' && draw.tool === 'edit');

    pick('region');
    await region([[230, 130], [260, 130], [245, 155]]);
    pick('erase');
    window.confirm = () => true;
    beforeNextPost(() => elsewhere('area', firstIslandChanged((island) => island.regions.shift())));
    click(SECOND[0], $(`[data-island="${first().id}"] [data-region="1"] path`));
    await settled();
    check('erasing a region after an earlier one was deleted elsewhere erases the one that was clicked',
      first().regions.length === 0 && !refused());

    pick('edit');
    click([125, 262], $(SOUTH + ' > path'));
    check('an island of another area is open for editing', draw.draft?.area === 'area_2' && count() === 3 && leaving());
    await elsewhere('area', (now) => ({ area: { ...areaNow(now, 'area_2'), islands: [] } }));
    focusWindow();
    await until(() => !draw.draft);
    check('a shape whose island was deleted elsewhere is put away', draw.tool === 'edit' && draw.draft === null
      && hint() === PUT_AWAY && south().islands.length === 0 && !$(SOUTH) && $('#draftPoints').getAttribute('d') === ''
      && !leaving());
    await elsewhere('undo');
    focusWindow();
    await until(() => south().islands.length);
    check('an undo made on another page arrives too: every page shares one history', !!$(SOUTH) && scene.redo === 1
      && !$('#drawRedo').disabled);

    key('Escape');
    const lateIsland = () => drawn().find((island) => island.name === 'Late');
    mouse('dblclick', map, ...toScreen([445, 233]));
    beforeNextPost(() => elsewhere('area', (now) => {
      const area = structuredClone(areaNow(now, 'area_1'));
      area.islands.find((island) => island.name === 'Late').seen = 'elsewhere';
      return { area };
    }));
    await submit('Far', undefined, true);
    check('a marker saved against an island changed elsewhere goes through by itself, and keeps that change',
      lateIsland().markers.map((m) => m.label).join() === 'Far' && lateIsland().markers[0].done === true && lateIsland().seen === 'elsewhere'
      && $('#saveState').hidden && $('#status').textContent.endsWith('markers: 5'));
  }

  function closePanel() {
    $('#draw').click();
    check('the draw panel closes', $('#drawPanel').hidden && draw.tool === null && view.panel === null);
    $('#draw').click();
    check('the panel reopens without a tool', !$('#drawPanel').hidden && draw.tool === null);
    $('#filters').click();
    check('filters close the draw panel', $('#drawPanel').hidden && !$('#filterPanel').hidden
      && $('#draw').getAttribute('aria-expanded') === 'false');
  }

  // ---------- Worlds ----------

  const worldNames = () => [...$('#world').options].map((option) => option.value).join('|');
  const worldHint = () => $('#worldHint').textContent;
  const settingsHint = () => $('#settingsHint').textContent;
  const languageCodes = () => [...$('#language').options].map((option) => option.value).join('|');
  const chooseLanguageBySelect = (code) => {
    $('#language').value = code;
    fire($('#language'), new Event('change'));
  };
  const chooseUnknownLanguage = () => {
    $('#language').append(new Option('?', 'xx'));
    chooseLanguageBySelect('xx');
    $('#language').lastChild.remove();
    return settled();
  };

  async function worlds() {
    $('#worlds').click();
    check('world panel opens and closes the others', !$('#worldPanel').hidden && $('#filterPanel').hidden
      && $('#drawPanel').hidden && $('#worlds').getAttribute('aria-expanded') === 'true');
    check('the worlds are listed with this one chosen; the only world cannot be deleted', worldNames() === 'Midgard'
      && $('#world').value === 'Midgard' && $('#worldDelete').disabled);

    const made = countFetches();
    window.prompt = () => null;
    $('#worldNew').click();
    $('#worldRename').click();
    window.prompt = () => '   ';
    $('#worldNew').click();
    let offered = '';
    window.prompt = (text, current) => {
      offered = current;
      return ' Midgard ';
    };
    $('#worldRename').click();
    let asked = '';
    window.confirm = (text) => {
      asked = text;
      return false;
    };
    deleteWorld();
    check('a cancelled or unchanged name and a deletion not confirmed ask the server nothing', made.post === 0
      && !sync.waiting && offered === 'Midgard' && asked.startsWith('Delete the world "Midgard" with all its areas, islands and markers?\nIts folder is moved')
      && worldHint() === '');
    window.fetch = realFetch;

    window.prompt = () => 'a/b';
    $('#worldNew').click();
    await settled();
    check('a world name that cannot be a folder is refused with the reason', worldHint().startsWith('A world name is up to 59')
      && $('#worldHint').classList.contains('error'));
    window.prompt = () => 'midgard';
    $('#worldNew').click();
    await settled();
    check('a world name that is taken is refused, whatever its case', worldHint() === 'There already is a world called midgard');
    window.prompt = () => '.hidden';
    $('#worldRename').click();
    await settled();
    check('a rename to an invalid name is refused', worldHint().startsWith('A world name is up to 59'));
    window.confirm = () => true;
    deleteWorld();
    await settled();
    check('the server keeps the last world too', worldHint() === 'The last world cannot be deleted');
    check('refused changes leave the world as it is', scene.world === 'Midgard' && worldNames() === 'Midgard'
      && location.search === '' && !leaving());
    $('#settings').click();
    check('the settings open in a panel of their own, closing the world panel', !$('#settingsPanel').hidden && $('#worldPanel').hidden
      && $('#settings').getAttribute('aria-expanded') === 'true' && $('#worlds').getAttribute('aria-expanded') === 'false');
    check('every language is offered, named in itself, with the one spoken chosen', languageCodes() === Object.keys(languages).join('|')
      && $('#language').value === 'en' && $('#language').selectedOptions[0].textContent === 'English'
      && document.documentElement.lang === 'en');
    await chooseUnknownLanguage();
    check('a language the atlas has no words for is refused with the reason, and the page stays as it is',
      settingsHint() === "Unknown language: 'xx'" && $('#language').value === 'en' && $('#settingsHint').classList.contains('error'));

    const chooseThemeBySelect = (id) => {
      if (![...$('#theme').options].some((option) => option.value === id)) $('#theme').append(new Option('?', id));
      $('#theme').value = id;
      fire($('#theme'), new Event('change'));
      return settled();
    };
    const sea = () => getComputedStyle(document.body).backgroundColor;
    const lightSea = sea();
    check('every theme is offered, the one shown chosen', [...$('#theme').options].map((o) => o.value).join('|') === Object.keys(themes).join('|')
      && $('#theme').value === 'light' && document.documentElement.dataset.theme === 'light');
    await chooseThemeBySelect('dark');
    check('a theme is shown at once, the map included', document.documentElement.dataset.theme === 'dark' && sea() !== lightSea);
    await chooseThemeBySelect('zz');
    $('#theme').querySelector('[value="zz"]').remove();
    check('a theme there is no file of is refused with the reason, and the one shown stays',
      settingsHint() === "Unknown theme: 'zz'" && $('#theme').value === 'dark' && document.documentElement.dataset.theme === 'dark');
    await chooseThemeBySelect('light');
    check('the light theme comes back', sea() === lightSea);

    // The scale of the interface: panels, text and markers grow together; markers keep their size on
    // screen at any zoom.
    const pinSize = () => $(MAP_MARKER).getBoundingClientRect().width;
    const panelWidth = () => $('#settingsPanel').getBoundingClientRect().width;
    const [smallPin, smallPanel] = [pinSize(), panelWidth()];
    const shownScale = () => $('#scale').textContent;
    check('the scale is shown, 100 % to start with', shownScale() === '100 %' && !$('#scaleDown').disabled && !$('#scaleUp').disabled);
    for (const step of [1, 1, 1]) $('#scaleUp').click();
    check('each press of + is one step up: 110, 125, 150 %', shownScale() === '150 %' && look.scale === 1.5);
    await settled();
    check('a larger scale grows the panels and the markers at once', near(panelWidth(), smallPanel * 1.5, 2)
      && near(pinSize(), smallPin * 1.5, 2) && look.scale === 1.5);
    const zoomed = pinSize();
    zoom(2);
    check('zooming the map leaves markers their size on screen', near(pinSize(), zoomed, 1));
    zoom(1 / 2);
    for (const step of [1, 1, 1, 1, 1]) $('#scaleDown').click();
    await settled();
    check('− goes down to 75 % and no further', shownScale() === '75 %' && $('#scaleDown').disabled && look.scale === 0.75);
    $('#scaleDown').disabled = false;
    $('#scaleDown').focus();
    showScale(0.75);
    check('the keyboard focus goes to + when − can go no further', document.activeElement === $('#scaleUp'));
    networkDown();
    $('#scaleUp').click();
    $('#scaleUp').click();
    await settled();
    window.fetch = realFetch;
    check('quick steps the atlas cannot save all go back to what it has', shownScale() === '75 %' && look.scale === 0.75
      && settingsHint() !== '');
    for (const step of [1, 1]) $('#scaleUp').click();
    await settled();
    check('back at 100 % all is as it was', near(pinSize(), smallPin, 1) && near(panelWidth(), smallPanel, 1));
    $('#settings').click();
    check('the settings close again, and what they said goes with them', $('#settingsPanel').hidden && settingsHint() === ''
      && $('#settings').getAttribute('aria-expanded') === 'false');
    $('#worlds').click();

    state.expectWorld = 'Vanaheim';
    window.prompt = () => ' Vanaheim ';
    $('#worldNew').click();
    await sleep(5000);
    throw Error('creating a world did not open it');
  }

  // The page after the one navigation of the scenario: the world just created.
  function createdWorld() {
    check('a new world opens at once', scene.world === 'Vanaheim' && location.search === '?world=Vanaheim'
      && $('#worldTitle').textContent === 'Vanaheim · islands: 0' && $('#problem').hidden);
    check('both worlds are listed, and now either can be deleted', worldNames() === 'Midgard|Vanaheim'
      && $('#world').value === 'Vanaheim' && !$('#worldDelete').disabled && worldHint() === '');
    check('a new world is empty and shares nothing with the other', areas.length === 0
      && !kinds.custom_1 && $('#home').disabled && $('#status').textContent === '100% · markers: 0' && scene.undo === 0
      && $('#worldPanel').hidden);
    $('#draw').click();
    check('with no area there is nothing to pick, rename or delete', $('#drawArea').disabled && $('#areaRename').disabled
      && $('#areaDelete').disabled && !$('#areaNew').disabled);
    tool('island').click();
    [A, B, C].forEach((p) => click(p));
    key('Enter');
    check('a new island needs an area', count() === 3 && hint().startsWith('Create an area first') && refused() && !sync.changing);
    key('Escape');
    key('Escape');
    check('nothing is left behind', draw.tool === null && !leaving());
  }

  // ---------- A world whose files cannot be read ----------

  async function brokenWorld() {
    const [x, y, w, h] = emptyExtent;
    check('a world that cannot be read says which file is wrong', !$('#problem').hidden && scene.error.startsWith('01.json: ')
      && $('#problemText').textContent === scene.error && $('#worldTitle').textContent === 'Broken · islands: 0');
    check('there is no map; the empty frame is shown', $('#home').disabled
      && $('#land').children.length === 0 && $('#status').textContent === '100% · markers: 0'
      && extent === emptyExtent && near(view.cx, x + w / 2) && near(view.cy, y + h / 2) && near(view.scale, fitScale()));
    mouse('dblclick', map, 300, 300);
    check('a double click puts no marker on it, and gives no advice about islands', !dialog.open && $('#saveState').hidden);
    $('#worlds').click();
    check('another world can still be chosen', !$('#worldPanel').hidden && worldNames() === 'Broken|Other'
      && $('#world').value === 'Broken' && !$('#world').disabled && !$('#worldNew').disabled && !$('#worldDelete').disabled);
    key('+');
    check('the empty sheet still zooms', near(view.scale / fitScale(), 1.4));

    $('#draw').click();
    tool('island').click();
    [A, B, C].forEach((p) => click(p));
    key('Enter');
    await until(() => draw.error);
    check('nothing can be saved into it, and the reason is given', count() === 3
      && hint() === 'Not saved: this world cannot be read until its files are fixed' && !sync.changing);

    const fixed = { schema_version: 1, id: 'fixed', origin: [0, 0], bounds: [0, 0, 100, 100],
      islands: [{ id: 'i', biome: 'meadows', outline: 'M0 0 L100 0 L100 100Z' }] };
    await handEdit('01.json', JSON.stringify(fixed));
    await until(() => !scene.error);
    check('once the file is fixed the map comes back by itself', $('#problem').hidden && $('#problemText').textContent === ''
      && !!$('#land [data-dataset="fixed"] [data-island="i"]')
      && $('#worldTitle').textContent === 'Broken · islands: 1' && areas.length === 1 && areaById('fixed').islands.length === 1);
    check('the first map is shown whole, with the work in progress still there', near(view.scale, fitScale())
      && extent !== emptyExtent && !$('#drawPanel').hidden && draw.tool === 'island' && count() === 3
      && $('#drawArea').value === 'fixed');
    key('Enter');
    await until(() => areaById('fixed').islands.length === 2);
    check('and that work can now be saved', draw.error === null && count() === 0 && scene.undo === 1);

    await pickNewArea('Second');
    zoom(1.3, 200, 150);
    const kept = JSON.stringify(view);
    [A, B].forEach((p) => click(p));
    await handEdit('kinds.json', '[]');
    await until(() => scene.error);
    check('a world that breaks while it is open keeps what was being drawn, the panel and the selected area',
      $('#problemText').textContent.startsWith('kinds.json: ') && !$('#problem').hidden && !$('#drawPanel').hidden
      && view.panel === 'draw' && draw.tool === 'island' && count() === 2
      && $('#land').children.length === 0 && areas.length === 0 && draw.area === 'area_1' && JSON.stringify(view) === kept);
    await handEdit('kinds.json', JSON.stringify({ schema_version: 1, kinds: {} }));
    await until(() => !scene.error);
    check('once it is repaired, the selection, the view and the drawing are as they were', $('#drawArea').value === 'area_1'
      && draw.area === 'area_1' && JSON.stringify(view) === kept && count() === 2 && !$('#drawPanel').hidden);
    key('Escape');
    key('Escape');
  }

  // ---------- Another language ----------

  const fill = (key, params = {}) => texts[key].replace(/\{(\w+)\}/g, (_, name) => params[name]);
  // Every text a person can see or hear: the text of the elements and the attributes that are read out or shown.
  const visibleTexts = () => {
    const found = [];
    const walker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      if (!walker.currentNode.parentElement.closest('script, style, #test-step')) found.push(walker.currentNode.data);
    }
    for (const element of document.querySelectorAll('*')) {
      for (const name of ['title', 'placeholder', 'aria-label', 'label']) {
        if (element.hasAttribute(name)) found.push(element.getAttribute(name));
      }
    }
    return found;
  };
  const unfilled = () => visibleTexts().filter((text) => /\{\{|\{\w+\}|undefined/.test(text));

  async function russianPage() {
    check('the page speaks the language the browser asks for', document.documentElement.lang === 'ru' && language === 'ru'
      && texts['tools.fit'] !== 'Whole map' && document.title === texts['page.title']);
    check('the buttons are labelled in it', $('#fit').title === texts['tools.fit'] && $('#home').getAttribute('aria-label') === texts['tools.home']
      && $('#settings').title === texts['tools.settings'] && $('#draw').textContent === texts['tools.draw']
      && $('#worldNew').textContent === texts['common.new']
      && $('#minus').title === texts['tools.zoom_out']);
    check('the status line and the legend are in it', $('#status').textContent === fill('status.markers', { zoom: 100, count: 4 })
      && $('#mapLegend').textContent.includes(texts['biome.meadows']) && !$('#mapLegend').textContent.includes('Meadows')
      && $('#worldTitle').textContent === fill('world.line', { world: 'Midgard', count: 1 }));
    check('so are the kinds of markers', kindInput.querySelector('optgroup').label === texts['group.places']
      && kindInput.options[0].textContent === `🏠 ${texts['kind.home']}`);
    let asked = '';
    window.confirm = (text) => {
      asked = text;
      return false;
    };
    mouse('contextmenu', pin('m_a'));
    $('#deleteMarker').click();
    check('the editor and its questions are in it', asked === texts['marker.delete_confirm']
      && $('#dialogTitle').textContent === texts['dialog.edit_marker'] && dialog.open);
    $('#cancelMarker').click();

    $('#draw').click();
    check('the hints are in it', $('#drawHint').textContent === texts['hint.none']);
    $('#areaDelete').click();
    check('so is the question of what goes with an area', asked === fill('area.delete_confirm', { area: 'd', islands: 1, markers: 4 }));
    window.prompt = (text) => {
      asked = text;
      return 'Elsewhere';
    };
    // Every change the page sends meets a world changed elsewhere: the server's own refusal, each time.
    failPosts(() => realFetch('/api/change', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ world: scene.world, base: 'stale', op: 'undo' }) }));
    $('#areaNew').click();
    await settled();
    window.fetch = realFetch;
    check('a change the server refuses says why in it', asked === texts['area.prompt']
      && $('#drawHint').textContent === fill('save.not_saved', { reason: texts['error.conflict'] }) && areas.length === 1);
    key('Escape');

    $('#worlds').click();
    window.prompt = () => 'a/b';
    $('#worldNew').click();
    await settled();
    check('so does a world the server will not make', worldHint() === texts['error.world_name']);
    $('#settings').click();
    await chooseUnknownLanguage();
    check('and a language it does not know', settingsHint() === fill('error.language', { value: "'xx'" }) && $('#language').value === 'ru');
    check('no text is left without its words', unfilled().length === 0 && visibleTexts().length > 100);

    state.phase = 'chosen';
    chooseLanguageBySelect('en');
    await sleep(5000);
    throw Error('choosing a language did not make the page again');
  }

  // The page after the language was chosen: the browser still asks for Russian.
  function chosenLanguage() {
    check('the language chosen outweighs the one the browser asks for', document.documentElement.lang === 'en' && language === 'en'
      && $('#language').value === 'en' && $('#fit').title === 'Whole map' && $('#status').textContent === '100% · markers: 4'
      && scene.world === 'Midgard' && unfilled().length === 0);
  }

  // ---------- The run ----------

  const markersAndView = () => run(checkInitialState, checkZoomAndKeys, checkPanAndPinch, checkFilters, checkVisibility);

  async function servedPage() {
    await markersAndView();
    await run(checkOffline, createArea, drawIsland, drawRegion, editRegion, editIsland,
      undoAndRedoSaved, erase, secondArea, handWritten, markersOnIslands, changesElsewhere, closePanel, worlds);
  }

  async function exportedPage() {
    let calls = 0;
    window.fetch = () => {
      calls++;
      return Promise.reject(Error('a standalone page has no server'));
    };
    await markersAndView();
    state.step = progress.textContent = 'checkViewOnly';
    await checkViewOnly(() => calls);
  }

  function finish() {
    state.hits = [...new Set([...state.hits, ...window.__hits])];
    const result = document.createElement('pre');
    result.id = 'test-result';
    result.textContent = JSON.stringify(state);
    document.body.append(result);
  }

  window.addEventListener('error', (e) => state.errors.push(`${state.step}: ${e.message}`));
  window.addEventListener('unhandledrejection', (e) => state.errors.push(`${state.step}: unhandled: ${e.reason}`));
  window.addEventListener('pagehide', () => {
    state.hits = [...new Set([...state.hits, ...window.__hits])];
    sessionStorage.setItem(CARRY_KEY, JSON.stringify(state));
  });
  map.setPointerCapture = () => {}; // synthetic events have no real pointer
  try {
    if (carried?.phase === 'chosen') await run(chosenLanguage);
    else if (carried && carried.expectWorld !== scene.world) throw Error('the page was left for ' + location.href);
    else if (carried) await run(createdWorld);
    else if (language !== 'en') await run(russianPage);
    else if (!live) await exportedPage();
    else if (scene.error) await run(brokenWorld);
    else await servedPage();
  } catch (e) {
    state.errors.push(`${state.step}: ${e.stack ?? e}`);
  }
  finish();
})();
