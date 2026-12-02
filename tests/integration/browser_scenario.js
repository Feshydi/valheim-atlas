// Scenario for test_browser.py. Runs inside the atlas page after app.js: acts as a user
// (mouse, keyboard and touch events) and checks the resulting state. Writes the result
// to the #test-result element. The page reloads at the end, so the intermediate result
// survives the reload in sessionStorage. On the served page the drawing steps follow, each
// ending with the reload that a saved drawing causes.
(async () => {
  const PHASE_KEY = 'atlas-test-phase';
  const STARTED_KEY = 'atlas-test-started';
  const state = JSON.parse(sessionStorage.getItem(PHASE_KEY))
    ?? { failures: [], errors: [], checks: 0, hits: [] };

  const check = (name, ok) => {
    state.checks++;
    if (!ok) state.failures.push(name);
  };
  const near = (a, b, eps = 1e-9) => Math.abs(a - b) <= eps;
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const idle = async () => { // wait for the marker write to finish
    for (let i = 0; i < 500; i++) {
      await sleep(10);
      if (!save.busy) return;
    }
    throw Error('saving did not finish');
  };

  const fire = (target, event) => target.dispatchEvent(event); // false if the event was cancelled
  const pointer = (type, target, x, y, extra = {}) => fire(target, new PointerEvent(type, {
    pointerId: 1, pointerType: 'mouse', button: 0, clientX: x, clientY: y, bubbles: true, cancelable: true, ...extra,
  }));
  const mouse = (type, target, x = 0, y = 0) =>
    fire(target, new MouseEvent(type, { clientX: x, clientY: y, bubbles: true, cancelable: true }));
  const key = (name, target = window) =>
    fire(target, new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }));
  const wheel = (deltaY, x, y) =>
    fire(map, new WheelEvent('wheel', { deltaY, clientX: x, clientY: y, bubbles: true, cancelable: true }));
  const leaving = () => !fire(window, new Event('beforeunload', { cancelable: true })); // true = the page asks not to leave

  const form = $('#markerForm');
  const userMarker = (id) => markerLayer.querySelector(`[data-id="${id}"]`);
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
    return idle();
  };
  const saveMessage = () => $('#saveMessage').textContent;
  const savedOk = () => !save.dirty && !$('#saveState').classList.contains('error') && $('#retrySave').hidden
    && saveMessage() === (live ? 'Markers saved to markers.json' : 'Markers saved in the browser (HTML)');
  const savedFailed = (text) => save.dirty && $('#saveState').classList.contains('error')
    && !$('#retrySave').hidden && saveMessage().startsWith('Not saved: ') && saveMessage().includes(text);

  function checkInitialState() {
    const first = userMarker('m_a');
    check('initial status', $('#status').textContent === '100% · markers: 1');
    check('initial view fits map', near(view.scale, fitScale()) && near(view.cx, extent[0] + extent[2] / 2)
      && near(view.cy, extent[1] + extent[3] / 2));
    check('water covers viewport', $('#water').getAttribute('width') === String(viewportSize()[0] / view.scale)
      && $('#waterBase').getAttribute('x') === map.getAttribute('viewBox').split(' ')[0]);
    check('saved marker drawn', markerLayer.children.length === 1
      && first.getAttribute('transform') === `translate(150 100) scale(${1 / clamp(view.scale, 0.5, 3)})`);
    check('done marker is dimmed and crossed', first.querySelector('g').getAttribute('opacity') === '0.55'
      && first.querySelectorAll('path').length === 1);
    check('marker tooltip', first.querySelector('title').textContent === 'Portal A · Portal');
    check('kind options: the catalog in groups, plus "New kind…" where it can be saved',
      kindInput.options.length === Object.keys(kinds).length + (live ? 1 : 0) && kindInput.options[0].textContent === '🏠 Base'
      && kindInput.querySelector('optgroup').label === 'Places' && Object.keys(kinds).length > 50
      && (kindInput.options[kindInput.options.length - 1].value === '') === live);
    check('filters list only the kinds on the map', [...document.querySelectorAll('#filterList input:checked')]
      .map((box) => box.dataset.kind).join() === (home ? 'home,' : '') + 'portal,spawn,resource');
    check('an unknown kind is a plain pin', kindOf('zzz').join() === 'zzz,📍' && usedKinds(['zzz', 'spawn', 'zzz']).join() === 'spawn,zzz');
    check('home button availability', $('#home').disabled === !home);
    check('drawing needs the server', $('#draw').hidden === !live);
    check('save note', live ? $('#saveState').hidden : saveMessage().includes('Standalone HTML'));
    check('nothing to save yet', !save.dirty && !leaving());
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
    check('markers grow no further when zoomed out', userMarker('m_a').getAttribute('transform').endsWith('scale(2)'));
    for (let i = 0; i < 40; i++) zoom(2);
    check('maximum scale', near(view.scale, Math.max(fitScale() * 60, 4)));
    check('markers shrink no further when zoomed in', userMarker('m_a').getAttribute('transform').endsWith(`scale(${1 / 3})`));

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
    check('filter panel opens', !$('#filterPanel').hidden && $('#filters').getAttribute('aria-expanded') === 'true');
    $('#filters').click();
    check('filter panel closes', $('#filterPanel').hidden && $('#filters').getAttribute('aria-expanded') === 'false');

    filterBox('portal').click();
    check('kind filter hides own markers', !shown(userMarker('m_a')) && shown(spawn));
    filterBox('portal').click();
    check('kind filter shows them again', shown(userMarker('m_a')));
    filterBox('spawn').click();
    check('spawn filter hides dataset stones only', !shown(spawn) && shown(other) && shown(userMarker('m_a')));
    filterBox('spawn').click();
    check('spawn filter off', shown(spawn));
    $('#hideDone').click();
    check('hide-done hides finished markers only', !shown(userMarker('m_a')) && shown(spawn));
    $('#hideDone').click();
    check('hide-done off', shown(userMarker('m_a')));
  }

  async function checkCreateEditDelete() {
    mouse('dblclick', $('#markers .marker'));
    check('double click on a dataset marker adds nothing', !dialog.open);

    mouse('dblclick', map, 300, 200);
    const position = toWorld({ clientX: 300, clientY: 200 });
    check('double click opens empty editor', dialog.open && $('#dialogTitle').textContent === 'New marker'
      && $('#deleteMarker').hidden && kindInput.value === 'poi' && nameInput.value === '' && !doneInput.checked);
    check('editor shows position',
      $('#dialogPosition').textContent === 'Atlas coordinates: ' + position.map((v) => v.toFixed(1)).join(', '));
    mouse('dblclick', map, 10, 10);
    check('editor does not reopen while open', editor.position[0] === position[0]);
    $('#deleteMarker').click();
    check('nothing to delete for a new marker', dialog.open && personal.length === 1);

    kindInput.value = 'home';
    fire(kindInput, new Event('change'));
    check('placeholder follows kind', nameInput.placeholder === 'Base');
    nameInput.value = '   ';
    form.requestSubmit();
    check('blank name is rejected', dialog.open && personal.length === 1 && nameInput.validationMessage === 'Enter a label');
    nameInput.value = ' Base ';
    fire(nameInput, new Event('input'));
    check('typing clears the error', nameInput.validationMessage === '');
    await submit(' Base ');
    const base = personal[1];
    check('marker created', !dialog.open && personal.length === 2 && markerLayer.children.length === 2
      && /^m_[A-Za-z0-9_-]{1,78}$/.test(base.id) && base.label === 'Base' && base.kind === 'home'
      && base.done === false && base.position[0] === position[0] && base.position[1] === position[1]);
    check('creation saved', savedOk() && !leaving());
    check('status counts markers', $('#status').textContent.endsWith('markers: 2'));
    if (!live) check('stored in browser', JSON.parse(localStorage.getItem(EXPORT_KEY)).length === 2);

    // "+ Marker" mode: a click on the map places a marker, a drag does not.
    filters.hiddenKinds.add('poi');
    addButton.click();
    check('placing mode on', placing && map.classList.contains('placing')
      && addButton.textContent === 'Pick a spot…' && addButton.getAttribute('aria-pressed') === 'true');
    key('Escape');
    check('Escape leaves placing mode', !placing && !map.classList.contains('placing')
      && addButton.textContent === '+ Marker' && addButton.getAttribute('aria-pressed') === 'false');
    addButton.click();
    pointer('pointerdown', map, 500, 300);
    pointer('pointermove', map, 540, 300);
    pointer('pointerup', map, 540, 300);
    check('dragging while placing only pans', !dialog.open && placing);
    pointer('pointerdown', map, 500, 300);
    pointer('pointermove', map, 502, 301);
    pointer('pointerup', map, 502, 301);
    check('click while placing opens editor', dialog.open && !placing && editor.id === null
      && editor.position[0] === toWorld({ clientX: 502, clientY: 301 })[0]);
    await submit('Point');
    const point = personal[2];
    check('new marker of a hidden kind is shown', point.kind === 'poi' && filterBox('poi').checked && shown(userMarker(point.id)));

    check('context menu on own marker is replaced', !mouse('contextmenu', userMarker(base.id)));
    check('editor opens filled', dialog.open && $('#dialogTitle').textContent === 'Edit marker'
      && !$('#deleteMarker').hidden && nameInput.value === 'Base' && kindInput.value === 'home' && editor.id === base.id);
    await submit('Base 2', 'outpost', true);
    const edited = personal[1];
    check('marker edited in place', personal.length === 3 && edited.id === base.id && edited.label === 'Base 2'
      && edited.kind === 'outpost' && edited.done === true && edited.position[0] === base.position[0]);
    check('edited marker redrawn', userMarker(base.id).dataset.kind === 'outpost'
      && userMarker(base.id).querySelectorAll('path').length === 1
      && userMarker(base.id).querySelectorAll('text')[1].getAttribute('text-decoration') === 'line-through'
      && userMarker(base.id).querySelectorAll('text')[1].textContent === 'Base 2');
    check('edit saved', savedOk());
    check('context menu elsewhere is untouched', mouse('contextmenu', map) && !dialog.open);

    mouse('contextmenu', userMarker(point.id));
    $('#cancelMarker').click();
    check('cancel closes editor', !dialog.open && personal.length === 3);
    mouse('contextmenu', userMarker(point.id));
    window.confirm = () => false;
    $('#deleteMarker').click();
    check('delete needs confirmation', dialog.open && personal.length === 3);
    window.confirm = () => true;
    $('#deleteMarker').click();
    await idle();
    check('marker deleted', !dialog.open && personal.length === 2 && !userMarker(point.id)
      && markerLayer.children.length === 2 && $('#status').textContent.endsWith('markers: 2'));
    check('deletion saved', savedOk());
  }

  async function checkMarkerPointer() {
    let [x, y] = center(userMarker('m_a'));
    pointer('pointerdown', userMarker('m_a'), x, y);
    pointer('pointerup', map, x, y);
    check('click on own marker opens editor', dialog.open && editor.id === 'm_a' && doneInput.checked);
    $('#cancelMarker').click();

    pointer('pointerdown', userMarker('m_a'), x, y);
    pointer('pointercancel', map, x, y);
    check('cancelled press opens nothing', !dialog.open && pointers.size === 0);

    const from = [...markerById('m_a').position];
    const cx = view.cx;
    pointer('pointerdown', userMarker('m_a'), x, y);
    pointer('pointermove', map, x + 3, y);
    check('tiny move is not a drag', markerById('m_a').position[0] === from[0]);
    pointer('pointermove', map, x + 40, y + 30);
    const to = markerById('m_a').position;
    check('marker follows pointer', near(to[0], from[0] + 40 / view.scale, 0.03) && near(to[1], from[1] + 30 / view.scale, 0.03));
    check('map stays while marker moves', view.cx === cx);
    check('marker redrawn at new place', userMarker('m_a').getAttribute('transform').startsWith(`translate(${to[0]} ${to[1]})`));
    pointer('pointerup', map, x + 40, y + 30);
    check('drop marks unsaved', save.dirty && leaving());
    await idle();
    check('move saved without editor', !dialog.open && savedOk());

    // A second finger turns a marker drag into a pinch: the marker stays put.
    [x, y] = center(userMarker('m_a'));
    const held = [...markerById('m_a').position];
    const touch = (id) => ({ pointerType: 'touch', pointerId: id });
    pointer('pointerdown', userMarker('m_a'), x, y, touch(21));
    pointer('pointerdown', map, x + 100, y, touch(22));
    pointer('pointermove', map, x + 60, y + 60, touch(21));
    pointer('pointerup', map, x + 60, y + 60, touch(21));
    pointer('pointerup', map, x + 100, y, touch(22));
    check('second finger cancels marker drag', markerById('m_a').position[0] === held[0]
      && markerById('m_a').position[1] === held[1] && !dialog.open && !save.dirty && pointers.size === 0);
    fit();
  }

  async function checkVisibility() {
    $('#toggle').click();
    check('toggle hides both marker layers', !shown($('#markers')) && !shown(markerLayer)
      && $('#status').textContent.endsWith('markers hidden') && $('#toggle').getAttribute('aria-pressed') === 'true');
    addButton.click();
    check('placing shows markers again', view.visible && placing && shown(markerLayer));
    key('Escape');
    $('#toggle').click();
    mouse('dblclick', map, 700, 500);
    await submit('Hidden', 'danger');
    check('saving a marker shows markers', view.visible && shown($('#markers')) && personal.length === 3
      && $('#toggle').getAttribute('aria-pressed') === 'false');
  }

  async function checkSaveFailures() {
    if (live) {
      const realFetch = window.fetch;
      let posts = 0;
      window.fetch = (...args) => {
        posts++;
        return realFetch(...args);
      };
      persist();
      persist(); // an edit made during a write goes out as a second request
      check('second change waits for the first write', save.busy && save.dirty);
      await idle();
      check('both changes written one after another', posts === 2 && savedOk());

      personal.push({ id: 'bad', kind: 'poi', label: 'x'.repeat(200), position: [0, 0], done: false });
      persist();
      await idle();
      check('server rejection is shown', savedFailed('Label must be'));
      personal.pop();
      window.fetch = async () => new Response('nope', { status: 503 });
      $('#retrySave').click();
      await idle();
      check('non-JSON error shows HTTP status', savedFailed('HTTP 503'));
      window.fetch = () => Promise.reject(Error('network down'));
      await reloadWhileBroken('network down');
      window.fetch = realFetch;
    } else {
      const realSetItem = Storage.prototype.setItem;
      Storage.prototype.setItem = function (name, value) {
        if (name === EXPORT_KEY) throw Error('storage full');
        return realSetItem.call(this, name, value);
      };
      persist();
      await idle();
      check('storage failure is shown', savedFailed('storage full'));
      await reloadWhileBroken('storage full');
      Storage.prototype.setItem = realSetItem;
    }
    $('#retrySave').click();
    await idle();
    check('retry saves', savedOk() && !leaving());
  }

  async function reloadWhileBroken(text) {
    check('unsaved changes block leaving', leaving());
    $('#reload').click(); // tries to save first; on failure the page stays
    await idle();
    await sleep(50);
    check('reload refuses to lose changes', savedFailed(text));
  }

  async function checkNewKind() {
    const until = async (done) => {
      for (let i = 0; i < 500 && !done(); i++) await sleep(10);
    };
    mouse('dblclick', map, 300, 300);
    kindInput.value = '';
    fire(kindInput, new Event('change'));
    check('"New kind…" asks for a name and an icon', !$('#newKind').hidden && $('#kindLabel').required && $('#kindIcon').required);
    nameInput.value = 'Amber vein';
    form.requestSubmit();
    check('a new kind needs both fields', dialog.open && !customKinds.custom_1);
    $('#kindLabel').value = ' Amber ';
    $('#kindIcon').value = '🟡';
    const realFetch = window.fetch;
    window.fetch = () => Promise.reject(Error('network down'));
    form.requestSubmit();
    await until(() => $('#kindLabel').validationMessage);
    check('a kind that was not saved is not added', dialog.open && !kinds.custom_1
      && $('#kindLabel').validationMessage === 'Not saved: network down');
    window.fetch = realFetch;
    fire($('#kindLabel'), new Event('input'));
    const before = personal.length;
    form.requestSubmit();
    form.requestSubmit();
    await until(() => !dialog.open);
    await idle();
    const marker = personal[personal.length - 1];
    check('a second Enter while the kind is being saved adds nothing', personal.length === before + 1
      && Object.keys(customKinds).join() === 'custom_1' && !editor.busy);
    check('a kind named like a built-in property is just an unknown kind', kindOf('constructor').join() === 'constructor,📍'
      && kindOf('__proto__')[1] === '📍');
    check('the new kind is saved and used at once', !dialog.open && customKinds.custom_1.join() === 'Amber,🟡'
      && marker.kind === 'custom_1' && marker.label === 'Amber vein'
      && userMarker(marker.id).querySelector('title').textContent === 'Amber vein · Amber'
      && kindInput.querySelector('optgroup[label="Your own"] option').textContent === '🟡 Amber'
      && filterBox('custom_1').checked && $('#markerLegend').textContent.includes('Amber'));
    openEditor(marker);
    check('the editor shows the kind of the marker', kindInput.value === 'custom_1' && $('#newKind').hidden
      && !$('#kindLabel').required);
    window.confirm = () => true;
    $('#deleteMarker').click();
    await idle();
    check('the kind stays after its last marker is gone', !filterBox('custom_1') && !!kinds.custom_1);
    const ghost = { id: 'ghost', kind: 'zzz', label: 'Old', position: [0, 0] };
    openEditor(ghost);
    check('a marker of an unknown kind keeps it in the editor', kindInput.value === 'zzz');
    nameInput.setCustomValidity('Enter a label');
    $('#kindLabel').setCustomValidity('Not saved');
    $('#cancelMarker').click();
    openEditor(ghost);
    check('old complaints do not block the next marker', nameInput.validationMessage === ''
      && $('#kindLabel').validationMessage === '' && kindInput.querySelectorAll('option[value="zzz"]').length === 1);
    $('#cancelMarker').click();
  }

  function checkViewRestoreGuards() {
    sessionStorage.setItem('atlas-test-broken', '{');
    check('unreadable storage gives null', readJson('sessionStorage', 'atlas-test-broken') === null
      && readJson('noSuchStorage', 'x') === null && readJson('sessionStorage', 'atlas-test-missing') === null);
    for (const bad of [{ cx: 'a', cy: 0, scale: 1 }, { cx: 0, cy: 0, scale: -1 }, { cx: 0, cy: 0 }]) {
      zoom(3);
      sessionStorage.setItem(VIEW_KEY, JSON.stringify(bad));
      restoreView();
      check('bad saved view falls back to fit: ' + JSON.stringify(bad), near(view.scale, fitScale()));
    }
  }

  async function beforeReload() {
    map.setPointerCapture = () => {}; // synthetic events have no real pointer
    checkInitialState();
    checkZoomAndKeys();
    checkPanAndPinch();
    checkFilters();
    await checkCreateEditDelete();
    await checkMarkerPointer();
    await checkVisibility();
    await checkSaveFailures();
    if (live) await checkNewKind();
    checkViewRestoreGuards();

    zoom(2, 100, 100);
    $('#toggle').click();
    state.expect = {
      cx: view.cx, cy: view.cy, scale: view.scale,
      labels: personal.map((m) => m.label), position: markerById('m_a').position,
    };
    state.hits = [...window.__hits];
    sessionStorage.setItem(PHASE_KEY, JSON.stringify(state));
    $('#reload').click();
    await sleep(5000);
    throw Error('the "Reload" button did not reload the page');
  }

  function afterReload() {
    const { expect } = state;
    check('view survives reload', near(view.cx, expect.cx) && near(view.cy, expect.cy) && near(view.scale, expect.scale));
    check('hidden markers stay hidden after reload', !view.visible && !shown(markerLayer) && !shown($('#markers'))
      && $('#status').textContent.endsWith('markers hidden') && $('#toggle').getAttribute('aria-pressed') === 'true');
    check('markers survive reload', JSON.stringify(personal.map((m) => m.label)) === JSON.stringify(expect.labels)
      && markerLayer.children.length === expect.labels.length);
    check('moved marker keeps its place', JSON.stringify(markerById('m_a').position) === JSON.stringify(expect.position));
    check('clean after reload', !save.dirty);
    if (live) check('kinds of the world survive the reload', kinds.custom_1.join() === 'Amber,🟡');
  }

  // ---------- Drawing (served page only): every saved change reloads the page ----------

  const DRAWN = '[data-dataset="area_1"] [data-island]';
  const drawn = areas.find((area) => area.id === 'area_1')?.islands ?? [];
  const second = areas.find((area) => area.id === 'area_2');
  const areaNames = () => [...$('#drawArea').options].map((option) => option.textContent).join('|');
  const pickNewArea = (name) => {
    window.prompt = () => name;
    $('#areaNew').click();
  };
  const [A, B, C, D] = [[200, 100], [300, 100], [300, 200], [200, 200]];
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
  const count = () => draw.draft.points.length;
  const at = (p, q) => near(p[0], q[0], 0.02) && near(p[1], q[1], 0.02);
  const hint = () => $('#drawHint').textContent;
  const chooseBiome = (biome) => {
    $('#drawBiome').value = biome;
    fire($('#drawBiome'), new Event('change'));
  };

  function checkDraftHistory() {
    ctrl('KeyZ');
    check('ctrl+z removes the last point', count() === 3);
    ctrl('KeyY');
    check('ctrl+y brings it back', count() === 4 && at(draw.draft.points[3], D));
    ctrl('KeyY');
    check('redo at the end does nothing', count() === 4);
    ctrl('KeyZ');
    ctrl('KeyZ', true);
    check('ctrl+shift+z redoes too', count() === 4);
    $('#drawUndo').click();
    check('undo button', count() === 3);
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
    key('Escape');
    click(A);
    mouse('contextmenu', map, ...toScreen(A));
    ctrl('KeyZ');
    check('undo brings back the only point instead of undoing a saved change', count() === 1 && !draw.saving);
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

  function createArea() {
    fit();
    check('nothing is drawn yet', drawn.length === 0 && $('#drawPanel').hidden && !$('#draw').hidden);
    $('#filters').click();
    $('#draw').click();
    check('draw panel opens and closes the filters', !$('#drawPanel').hidden && $('#filterPanel').hidden
      && $('#draw').getAttribute('aria-expanded') === 'true' && hint().startsWith('Pick a tool'));
    ctrl('KeyZ');
    ctrl('KeyY');
    check('no history: undo and redo do nothing', session.undo.length === 0 && session.redo.length === 0);
    check('every dataset is an area', areas.length === 1 && $('#drawArea').value === 'd' && areaNames() === 'd'
      && !$('#areaRename').disabled && !$('#areaDelete').disabled);
    pickNewArea(null);
    check('a cancelled new area keeps the selection', $('#drawArea').value === 'd' && areas.length === 1);
    tool('island').click();
    [A, B, C].forEach((p) => click(p));
    return () => pickNewArea(' North Isles ');
  }

  async function drawIsland() {
    check('a new area is saved at once, numbered and selected', areas.length === 2 && areas[1].id === 'area_1'
      && areas[1].name === 'North Isles' && areas[1].islands.length === 0 && $('#drawArea').value === 'area_1'
      && areaNames() === 'd|North Isles' && session.undo.length === 1);
    check('the outline being drawn survives creating an area', draw.tool === 'island' && count() === 3
      && at(draw.draft.points[2], C) && session.draft === null && leaving());
    key('Escape');
    check('island tool starts a draft', draw.tool === 'island' && draw.draft.kind === 'island'
      && tool('island').getAttribute('aria-pressed') === 'true' && map.classList.contains('placing')
      && !$('#drawName').hidden && $('#drawFinish').disabled && !leaving());
    click(A);
    click(B);
    key('Enter');
    check('two points are not a shape', count() === 2 && $('#drawFinish').disabled && leaving());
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
    const realFetch = window.fetch;
    window.fetch = () => Promise.reject(Error('network down'));
    key('Enter');
    await sleep(50);
    check('a failed save keeps the draft', hint() === 'Not saved: network down' && $('#drawHint').classList.contains('error')
      && count() === 4 && drawn.length === 0 && !draw.saving);
    pointer('pointermove', map, ...toScreen([250, 150]));
    check('the error stays while the cursor moves', hint() === 'Not saved: network down');
    window.fetch = realFetch;
    chooseBiome('plains');
    $('#drawName').value = ' Isle ';
    return () => click(A); // clicking the first point closes the shape
  }

  function drawRegion() {
    const island = drawn[0];
    check('the island is saved and drawn', drawn.length === 1 && island.name === 'Isle' && island.biome === 'plains'
      && island.points.length === 4 && island.outline.startsWith('M') && island.id.startsWith('i_')
      && document.querySelectorAll(DRAWN).length === 1 && $(DRAWN + ' title').textContent === 'Isle');
    check('panel, tool, area and biome survive the reload', !$('#drawPanel').hidden && draw.tool === 'island'
      && $('#drawBiome').value === 'plains' && $('#drawName').value === '' && $('#drawArea').value === 'area_1'
      && areas.length === 2 && areas[1].name === 'North Isles');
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
    return () => $('#drawFinish').click();
  }

  function editRegion() {
    const [region] = drawn[0].regions;
    check('the region is saved and drawn', drawn[0].regions.length === 1 && region.biome === 'mountains'
      && region.path.startsWith('M') && !!$(DRAWN + ' [data-region="0"]'));
    const inRegion = ([x, y]) => x > 210 && x < 290 && y > 110 && y < 190;
    check('a mountain region gets snowy peaks inside it', region.peaks.length > 0
      && region.peaks.every(([x, y, w, h]) => inRegion([x, y]) && inRegion([x - w, y + h]) && inRegion([x + w, y + h]))
      && $(DRAWN + ' [data-region="0"]').innerHTML.includes('fill="#fff"')
      && !$(DRAWN + ' [data-region="0"]').innerHTML.includes('pat-mountains'));
    const big = placePeaks([[0, 0], [5000, 0], [5000, 5000], [0, 5000]]);
    check('a small shape gets no peak, a large one gets them all over', placePeaks([[0, 0], [9, 0], [9, 9]]).length === 0
      && big.length <= MAX_PEAKS && big.length > MAX_PEAKS / 2 && Math.max(...big.map((peak) => peak[1])) > 4000);
    tool('edit').click();
    check('edit waits for a shape', draw.tool === 'edit' && draw.draft === null && hint().startsWith('Click an island'));
    click([10, 10]);
    check('edit ignores the sea', draw.draft === null);
    click([250, 140], $(DRAWN + ' [data-region] path'));
    check('edit loads the region', draw.draft.kind === 'region' && draw.draft.region === '0' && count() === 4
      && $('#drawBiome').value === 'mountains' && $('#drawName').hidden);
    pointer('pointermove', map, 10, 10);
    check('edit has no cursor preview', draw.hover === null);
    click([250, 108]);
    check('a click inserts a point into the closest side', count() === 5 && at(draw.draft.points[1], [250, 108]));
    click([210, 110]);
    check('clicking the first point does not finish an edit', count() === 5 && draw.draft !== null);
    $('#drawBiome').value = 'swamp';
    return () => key('Enter');
  }

  function editIsland() {
    const [region] = drawn[0].regions;
    check('the edited region is saved', drawn[0].regions.length === 1 && region.biome === 'swamp' && region.points.length === 5
      && !('peaks' in region));
    check('edit tool survives the reload', draw.tool === 'edit' && draw.draft === null);
    click([205, 195], $(DRAWN + ' > path'));
    check('edit loads the island', draw.draft.kind === 'island' && draw.draft.region === undefined && count() === 4
      && $('#drawName').value === 'Isle' && !$('#drawName').hidden && $('#drawBiome').value === 'plains');
    dragPoint(C, [330, 230]);
    $('#drawName').value = '';
    return () => key('Enter');
  }

  function undoSaved() {
    check('the edited island is saved', drawn.length === 1 && !('name' in drawn[0]) && at(drawn[0].points[2], [330, 230])
      && drawn[0].regions.length === 1 && $(DRAWN + ' title').textContent === drawn[0].id);
    check('saved changes are remembered', session.undo.length === 5 && session.redo.length === 0);
    return () => ctrl('KeyZ');
  }

  function redoSaved() {
    check('ctrl+z restores the previous save', drawn[0].name === 'Isle' && at(drawn[0].points[2], C)
      && session.undo.length === 4 && session.redo.length === 1);
    return () => $('#drawRedo').click();
  }

  function eraseRegion() {
    check('redo applies the change again', !('name' in drawn[0]) && session.undo.length === 5 && session.redo.length === 0);
    tool('erase').click();
    let asked = '';
    window.confirm = (text) => {
      asked = text;
      return false;
    };
    const region = $(DRAWN + ' [data-region] path');
    click([250, 140], region);
    check('erase asks first', asked === 'Delete this region?' && drawn[0].regions.length === 1 && draw.draft === null);
    asked = '';
    click([10, 10]);
    check('erase ignores the sea', asked === '');
    window.confirm = () => true;
    return () => click([250, 140], region);
  }

  function eraseIsland() {
    check('the region is erased, the island stays', drawn.length === 1 && drawn[0].regions.length === 0
      && !$(DRAWN + ' [data-region]') && draw.tool === 'erase');
    window.confirm = (text) => text === 'Delete this island with everything on it?';
    return () => click([205, 195], $(DRAWN + ' > path'));
  }

  function restoreIsland() {
    check('the island is erased, its area stays', drawn.length === 0 && !$(DRAWN) && areas.length === 2
      && $('#drawArea').value === 'area_1');
    return () => ctrl('KeyZ');
  }

  function createSecondArea() {
    check('undo brings the island back', drawn.length === 1 && document.querySelectorAll(DRAWN).length === 1);
    return () => pickNewArea('Юг');
  }

  function drawInSecondArea() {
    check('areas stay in the order they were added', areas.map((area) => area.id).join() === 'd,area_1,area_2'
      && areaNames() === 'd|North Isles|Юг' && $('#drawArea').value === 'area_2');
    tool('island').click();
    [[100, 250], [150, 250], [125, 290]].forEach((p) => click(p));
    return () => key('Enter');
  }

  function renameSecondArea() {
    check('a new island goes to the selected area', second.islands.length === 1 && drawn.length === 1
      && !!$('[data-dataset="area_2"] [data-island]'));
    window.prompt = () => null;
    $('#areaRename').click();
    let offered = '';
    window.prompt = (text, current) => {
      offered = current;
      return 'Юг';
    };
    $('#areaRename').click();
    check('rename offers the current name; cancelling or keeping it saves nothing', offered === 'Юг'
      && session.redo.length === 0 && second.name === 'Юг');
    window.prompt = () => ' South ';
    // A shape being edited has its name and biome in the form only: they must survive the rename too.
    tool('edit').click();
    click([125, 262], $('[data-dataset="area_2"] [data-island] > path'));
    $('#drawName').value = 'Reef';
    chooseBiome('swamp');
    return () => $('#areaRename').click();
  }

  function deleteSecondArea() {
    check('the area is renamed, its file and islands stay', second.name === 'South' && second.islands.length === 1
      && areaNames() === 'd|North Isles|South' && $('#drawArea').value === 'area_2');
    check('the shape being edited keeps its points, name and biome over the rename', draw.draft?.kind === 'island'
      && count() === 3 && $('#drawName').value === 'Reef' && $('#drawBiome').value === 'swamp'
      && !('name' in draw.draft) && session.draft === null);
    key('Escape');
    key('Escape');
    let asked = '';
    window.confirm = (text) => {
      asked = text;
      return false;
    };
    $('#areaDelete').click();
    check('deleting an area asks first', asked === 'Delete the area "South" with everything in it?' && areas.length === 3);
    window.confirm = () => true;
    return () => $('#areaDelete').click();
  }

  function restoreSecondArea() {
    check('the area is deleted with its islands', areas.length === 2 && !second && !$('[data-dataset="area_2"]')
      && areaNames() === 'd|North Isles' && $('#drawArea').value === 'd');
    return () => ctrl('KeyZ');
  }

  function editHandWritten() {
    check('undo brings the deleted area back', areas.length === 3 && second.name === 'South' && second.islands.length === 1
      && !!$('[data-dataset="area_2"] [data-island]') && drawn.length === 1);
    listAreas('gone');
    check('an unknown selection falls back to the first area', $('#drawArea').value === 'd' && !$('#areaRename').disabled);
    setTool('island');
    [A, B, C].forEach((p) => click(p));
    $('#drawArea').value = '';
    key('Enter');
    check('a new island needs an area', count() === 3 && hint().startsWith('Create an area first')
      && $('#drawHint').classList.contains('error'));
    listAreas('area_2');
    key('Escape');
    check('the legend shows the marker icons', $('#legend').textContent.includes('Sacrificial Stones')
      && $('#markerLegend').textContent.includes('Portal'));
    const [island] = areas[0].islands;
    check('a hand-written island has no points yet', areas[0].id === 'd' && !island.points);
    tool('edit').click();
    click([17, 23], $('[data-dataset="d"] [data-island] > path'));
    const inside = (points, x0, y0) => points.every(([x, y]) => x >= x0 && x <= x0 + 10 && y >= y0 && y <= y0 + 10);
    check('its outline is turned into points on the map', draw.draft.kind === 'island' && count() === 8
      && inside(draw.draft.points, 10, 20) && $('#drawName').value === 'Island <1>');
    return () => key('Enter');
  }

  const MAP_MARKER = '[data-dataset="area_1"] .marker';
  const dragMapMarker = (from, to) => {
    press(from, $(MAP_MARKER));
    pointer('pointermove', map, ...toScreen(to));
    release(to);
  };

  function placeMapMarker() {
    const [island] = areas[0].islands;
    check('a hand-written island is saved in its own coordinates, with everything on it', island.points.length === 8
      && island.points.every(([x, y]) => x >= 0 && x <= 10 && y >= 0 && y <= 10) && island.name === 'Island <1>'
      && island.markers.length === 3 && island.regions.length === 2 && island.regions[0].peaks.length === 1
      && document.querySelectorAll('#markers .marker').length === 3);
    $('#toggle').click();
    tool('marker').click();
    check('marker tool shows the markers', draw.tool === 'marker' && draw.draft === null && view.visible
      && hint().startsWith('Click an island to place a map marker'));
    click([10, 400]);
    check('a map marker needs an island', !dialog.open);
    click([250, 150], $(DRAWN + ' > path'));
    check('a click on an island opens the map marker editor', dialog.open && $('#dialogTitle').textContent === 'New map marker'
      && $('#markerDoneRow').hidden && $('#deleteMarker').hidden && $('#newKind').hidden
      && at(editor.position, [250, 150]));
    kindInput.value = 'spawn';
    fire(kindInput, new Event('change'));
    check('placeholder knows the dataset kinds', nameInput.placeholder === 'Sacrificial Stones');
    nameInput.value = 'Stones 2';
    return () => form.requestSubmit();
  }

  async function moveMapMarker() {
    const [marker] = drawn[0].markers;
    check('the map marker is saved in the dataset', drawn[0].markers.length === 1 && marker.kind === 'spawn'
      && marker.label === 'Stones 2' && at(marker.position, [250, 150]) && marker.id.startsWith('k_') && !('done' in marker)
      && $(MAP_MARKER).dataset.marker === marker.id && $(MAP_MARKER + ' text').textContent === 'Stones 2');
    check('marker tool survives the reload', draw.tool === 'marker' && !dialog.open);
    const touch = { pointerId: 2, pointerType: 'touch' };
    press([250, 150], $(MAP_MARKER));
    pointer('pointerdown', map, 600, 600, touch);
    pointer('pointermove', map, 620, 620, touch);
    pointer('pointerup', map, 620, 620, touch);
    release([250, 150]);
    check('a second finger cancels the marker drag', !$(MAP_MARKER).getAttribute('transform') && !dialog.open);
    const realFetch = window.fetch;
    window.fetch = () => Promise.reject(Error('network down'));
    dragMapMarker([250, 150], [270, 170]);
    check('a dragged map marker follows the pointer', $(MAP_MARKER).getAttribute('transform').startsWith('translate(')
      && !$(MAP_MARKER + ' > rect').getAttribute('transform'));
    await sleep(50);
    check('a failed move puts the marker back', hint() === 'Not saved: network down' && !$(MAP_MARKER).getAttribute('transform'));
    window.fetch = realFetch;
    return () => dragMapMarker([250, 150], [270, 170]);
  }

  async function moveMapLabel() {
    const [marker] = drawn[0].markers;
    check('a dragged map marker is saved at its new place', drawn[0].markers.length === 1 && at(marker.position, [270, 170])
      && marker.label === 'Stones 2' && !('label_offset' in marker));
    const leader = $(MAP_MARKER + ' > path');
    const onFile = leader.getAttribute('d');
    const dragLabel = () => {
      press([270, 200], $(MAP_MARKER + ' > rect'));
      pointer('pointermove', map, ...toScreen([320, 180]));
      release([320, 180]);
    };
    const realFetch = window.fetch;
    window.fetch = () => Promise.reject(Error('network down'));
    dragLabel();
    const [x, y, labelX, labelY] = leader.getAttribute('d').match(/-?[\d.]+/g).map(Number);
    check('a dragged label moves alone and the leader line follows', !$(MAP_MARKER).getAttribute('transform')
      && $(MAP_MARKER + ' > rect').getAttribute('transform') === $(MAP_MARKER + ' > text').getAttribute('transform')
      && at([x, y], [270, 170]) && at([labelX, labelY], [320, 180]));
    await sleep(50);
    check('a failed label move puts the label back', hint() === 'Not saved: network down' && leader.getAttribute('d') === onFile
      && !$(MAP_MARKER + ' > rect').getAttribute('transform'));
    window.fetch = realFetch;
    return dragLabel;
  }

  function editMapMarker() {
    const [marker] = drawn[0].markers;
    check('a dragged label is saved as an offset, the marker stays', at(marker.position, [270, 170])
      && at(marker.label_offset, [50, 10]) && $(MAP_MARKER + ' > path').getAttribute('d').endsWith('L320 180'));
    click([270, 170], $(MAP_MARKER + ' text'));
    check('a click on a map marker opens it', dialog.open && $('#dialogTitle').textContent === 'Edit map marker'
      && editor.id === marker.id && nameInput.value === 'Stones 2' && kindInput.value === 'spawn'
      && !$('#deleteMarker').hidden && $('#markerDoneRow').hidden);
    kindInput.value = 'boss';
    nameInput.value = 'Altar';
    return () => form.requestSubmit();
  }

  function deleteMapMarker() {
    const [marker] = drawn[0].markers;
    check('an edited map marker keeps its id and place', drawn[0].markers.length === 1 && marker.kind === 'boss'
      && marker.label === 'Altar' && at(marker.position, [270, 170]) && at(marker.label_offset, [50, 10])
      && $(MAP_MARKER).dataset.kind === 'boss');
    click([270, 170], $(MAP_MARKER));
    window.confirm = () => false;
    $('#deleteMarker').click();
    check('deleting a map marker asks first', dialog.open && drawn[0].markers.length === 1);
    window.confirm = () => true;
    return () => $('#deleteMarker').click();
  }

  async function forgetStaleHistory() {
    check('the map marker is deleted', drawn[0].markers.length === 0 && !$(MAP_MARKER));
    check('history belongs to the world as it is on file', session.undo.length > 5 && session.state === worldState
      && areas.every((area) => area.file.endsWith('.json')));
    // The files change outside the page, as from another tab.
    const { file, ...hand } = areas[0];
    await postJson('/api/drawing', { ...hand, outside: true });
    ctrl('KeyZ');
    await sleep(200);
    check('a page older than the files cannot save, not even an undo', hint().includes('press Reload') && !draw.saving
      && session.undo.length > 5);
    return () => $('#reload').click();
  }

  function closePanel() {
    check('history made before the files changed is dropped', areas[0].outside === true && session.undo.length === 0 && session.redo.length === 0
      && session.state === worldState);
    ctrl('KeyZ');
    check('and undo then does nothing', !draw.saving && drawn.length === 1);
    $('#toggle').click();
    addButton.click();
    check('placing a marker closes the draw panel', $('#drawPanel').hidden && draw.tool === null && placing);
    click([10, 400]);
    check('the personal marker editor is back', dialog.open && $('#dialogTitle').textContent === 'New marker'
      && !$('#markerDoneRow').hidden && editor.map === null);
    $('#cancelMarker').click();
    $('#draw').click();
    check('the panel reopens without a tool', !$('#drawPanel').hidden && draw.tool === null && !placing);
    $('#filters').click();
    check('filters close the draw panel', $('#drawPanel').hidden && !$('#filterPanel').hidden
      && $('#draw').getAttribute('aria-expanded') === 'false');
  }

  const drawingSteps = [createArea, drawIsland, drawRegion, editRegion, editIsland, undoSaved, redoSaved,
    eraseRegion, eraseIsland, restoreIsland, createSecondArea, drawInSecondArea, renameSecondArea,
    deleteSecondArea, restoreSecondArea, editHandWritten, placeMapMarker, moveMapMarker, moveMapLabel, editMapMarker, deleteMapMarker,
    forgetStaleHistory, closePanel];

  async function runDrawing() {
    map.setPointerCapture = () => {};
    while (state.step < drawingSteps.length) {
      const reload = await drawingSteps[state.step++]();
      state.hits = [...new Set([...state.hits, ...window.__hits])];
      sessionStorage.setItem(PHASE_KEY, JSON.stringify(state));
      if (reload) {
        reload();
        await sleep(5000);
        throw Error(`drawing step ${state.step} did not reload the page`);
      }
    }
  }

  function finish() {
    state.hits = [...new Set([...state.hits, ...window.__hits])];
    state.labels = personal.map((m) => m.label);
    const result = document.createElement('pre');
    result.id = 'test-result';
    result.textContent = JSON.stringify(state);
    document.body.append(result);
  }

  window.addEventListener('error', (e) => state.errors.push(e.message));
  window.addEventListener('unhandledrejection', (e) => state.errors.push('unhandled: ' + e.reason));
  try {
    if (state.step !== undefined) {
      await runDrawing();
    } else if (state.expect) {
      afterReload();
      if (live) {
        state.step = 0;
        await runDrawing();
      }
    } else if (sessionStorage.getItem(STARTED_KEY)) {
      throw Error('the page reloaded too early');
    } else {
      sessionStorage.setItem(STARTED_KEY, '1');
      await beforeReload();
    }
  } catch (e) {
    state.errors.push(String(e.stack ?? e));
  }
  finish();
})();
