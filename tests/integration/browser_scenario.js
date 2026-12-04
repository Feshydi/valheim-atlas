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
  // The next change of this op the page sends, after `skip` of them, waits until the returned function is called.
  const holdPost = (op, skip = 0) => {
    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    window.fetch = async (url, options) => {
      if (options?.method === 'POST' && JSON.parse(options.body).op === op && skip-- === 0) {
        window.fetch = realFetch;
        await gate;
      }
      return realFetch(url, options);
    };
    return release;
  };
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
  const userMarker = (id) => markerLayer.querySelector(`[data-id="${id}"]`);
  const filterBox = (kind) => $(`#filterList input[data-kind="${kind}"]`);
  const shown = (el) => el.style.display === '';
  const labels = () => personal.map((m) => m.label).join('|');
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
  const editMarker = (id, label) => {
    mouse('contextmenu', userMarker(id));
    nameInput.value = label;
    form.requestSubmit();
  };
  const saveMessage = () => $('#saveMessage').textContent;
  const savedOk = () => !sync.failed && !$('#saveState').classList.contains('error') && $('#retrySave').hidden
    && (!live || !sync.pending.length) && !leaving()
    && saveMessage() === (live ? 'Markers saved' : 'Markers saved in the browser (HTML)');
  const savedFailed = (text) => sync.failed && $('#saveState').classList.contains('error')
    && !$('#retrySave').hidden && saveMessage().startsWith('Not saved: ') && saveMessage().includes(text);

  function checkInitialState() {
    const first = userMarker('m_a');
    check('initial status', $('#status').textContent === '100% · markers: 1');
    check('the title names the world', $('#worldTitle').textContent === 'Midgard · islands: 1' && $('#problem').hidden);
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
    check('drawing and worlds need the server', $('#draw').hidden === !live && $('#worlds').hidden === !live);
    check('texts typed into the page are as long as the server takes', nameInput.maxLength === limits.text
      && $('#drawName').maxLength === limits.text && $('#kindLabel').maxLength === limits.kindName
      && $('#kindIcon').maxLength === limits.kindIcon && limits.text > 0 && limits.kindName > 0 && limits.kindIcon > 0);
    check('nothing to save yet', !sync.failed && !leaving() && (!live || ($('#saveState').hidden && !sync.pending.length)));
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
    check('filter panel opens', !$('#filterPanel').hidden && $('#filters').getAttribute('aria-expanded') === 'true'
      && view.panel === 'filters');
    $('#filters').click();
    check('filter panel closes', $('#filterPanel').hidden && $('#filters').getAttribute('aria-expanded') === 'false'
      && view.panel === null);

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
    check('creation saved', savedOk());
    check('status counts markers', $('#status').textContent.endsWith('markers: 2'));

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
    await settled();
    check('marker deleted', !dialog.open && personal.length === 2 && !userMarker(point.id)
      && markerLayer.children.length === 2 && $('#status').textContent.endsWith('markers: 2'));
    check('deletion saved', savedOk());
  }

  async function checkMarkerPointer() {
    let [x, y] = center(userMarker('m_a'));
    pointer('pointerdown', userMarker('m_a'), x, y);
    pointer('pointerup', map, x, y);
    check('click on own marker opens editor', dialog.open && editor.id === 'm_a' && doneInput.checked);
    await submit('Portal A');
    check('what a hand-written marker holds beyond the editor survives an edit', markerById('m_a').note === 'kept'
      && savedOk() && (!live || scene.markers[0].note === 'kept'));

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
    if (live) {
      // The answer to some other change arrives while the marker is in the hand.
      applyScene(structuredClone(scene));
      check('a scene arriving under a drag leaves the marker in the hand', markerById('m_a') === gesture.marker
        && at(markerById('m_a').position, to) && personal.length === scene.markers.length);
    }
    const made = live && countFetches();
    pointer('pointerup', map, x + 40, y + 30);
    if (live) {
      check('a dropped marker is being saved, and the page asks not to leave meanwhile', sync.pending.length === 1
        && sync.changing === 1 && leaving());
    }
    await settled();
    check('move saved without editor', !dialog.open && savedOk() && (!live || made.post === 1));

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
      && markerById('m_a').position[1] === held[1] && !dialog.open && pointers.size === 0
      && (!live || (!sync.pending.length && made.post === 1)));
    if (live) window.fetch = realFetch;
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
    const [, base, hidden] = personal;
    const letGo = holdPost('marker', 1);
    editMarker(base.id, 'Base 2');
    editMarker(hidden.id, 'Hidden');
    check('a second change waits for the first', sync.pending.length === 2 && sync.waiting >= 2 && saveMessage() === 'Saving…');
    await until(() => sync.pending.length === 1);
    check('markers are not called saved while a change of them is still on its way', saveMessage() === 'Saving…'
      && sync.pending[0].marker.id === hidden.id && leaving());
    letGo();
    await settled();
    check('both changes are saved one after another, neither refused', savedOk());

    failPosts(async () => new Response(JSON.stringify({ error: 'Marker label must be 1 to 120 characters' }), { status: 400 }));
    editMarker(base.id, 'Base X');
    await settled();
    check('a change the atlas refuses as invalid is dropped, said so, and not offered again',
      saveMessage() === 'Not saved: Marker label must be 1 to 120 characters' && $('#saveState').classList.contains('error')
      && $('#retrySave').hidden && !sync.failed && !sync.pending.length && labels() === 'Portal A|Base 2|Hidden' && !leaving());
    failPosts(async () => new Response('nope', { status: 503 }));
    editMarker(hidden.id, 'Hidden 2');
    await settled();
    check('a change that did not get through is shown with a retry, with the HTTP status, and stays as changed',
      savedFailed('HTTP 503') && labels() === 'Portal A|Base 2|Hidden 2' && sync.pending.length === 1 && leaving());
    let calls = 0;
    failPosts(() => {
      calls++;
      return Promise.reject(Error('network down'));
    });
    $('#retrySave').click();
    await settled();
    check('a save that did not arrive is shown with a retry', savedFailed('network down') && calls === 1 && leaving());

    await elsewhere('marker', () => ({ marker: { id: 'm_else', kind: 'poi', label: 'Elsewhere', position: [400, 300], done: false } }));
    focusWindow();
    await until(() => userMarker('m_else'));
    check('markers added elsewhere arrive while a change that failed waits; that change stays on the page',
      labels() === 'Portal A|Base 2|Hidden 2|Elsewhere' && savedFailed('network down') && sync.pending.length === 1 && calls === 1);

    const made = countFetches();
    $('#retrySave').click();
    await settled();
    check('retry saves', savedOk() && made.post === 1 && labels() === 'Portal A|Base 2|Hidden 2|Elsewhere'
      && scene.markers.map((m) => m.label).join('|') === labels());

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

  async function checkNewKind() {
    mouse('dblclick', map, 300, 300);
    kindInput.value = '';
    fire(kindInput, new Event('change'));
    check('"New kind…" asks for a name and an icon', !$('#newKind').hidden && $('#kindLabel').required && $('#kindIcon').required);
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
    const before = personal.length;
    form.requestSubmit();
    form.requestSubmit();
    await until(() => !dialog.open);
    await settled();
    const marker = personal[personal.length - 1];
    check('Save works again after a failure, and a second Enter while the kind is being saved adds nothing',
      personal.length === before + 1 && Object.keys(customKinds).join() === 'custom_1' && !editor.busy
      && $('#dialogError').textContent === '');
    check('a kind named like a built-in property is just an unknown kind', kindOf('constructor').join() === 'constructor,📍'
      && kindOf('__proto__')[1] === '📍');
    check('the new kind is saved and used at once', !dialog.open && customKinds.custom_1.join() === 'Amber,🟡'
      && marker.kind === 'custom_1' && marker.label === 'Amber vein' && savedOk()
      && userMarker(marker.id).querySelector('title').textContent === 'Amber vein · Amber'
      && kindInput.querySelector('optgroup[label="Your own"] option').textContent === '🟡 Amber'
      && filterBox('custom_1').checked && $('#markerLegend').textContent.includes('Amber'));
    openEditor(marker);
    check('the editor shows the kind of the marker', kindInput.value === 'custom_1' && $('#newKind').hidden
      && !$('#kindLabel').required);
    window.confirm = () => true;
    $('#deleteMarker').click();
    await settled();
    check('the kind stays after its last marker is gone', !filterBox('custom_1') && !!kinds.custom_1 && personal.length === before);
    const ghost = { id: 'ghost', kind: 'zzz', label: 'Old', position: [0, 0] };
    openEditor(ghost);
    check('a marker of an unknown kind keeps it in the editor', kindInput.value === 'zzz');
    nameInput.value = ' ';
    form.requestSubmit();
    $('#cancelMarker').click();
    openEditor(ghost);
    check('old complaints do not block the next marker', nameInput.validationMessage === ''
      && kindInput.querySelectorAll('option[value="zzz"]').length === 1);
    $('#cancelMarker').click();
  }

  // The exported page: `calls` counts the requests it made, and it must have made none.
  async function checkStandalone(calls) {
    const stored = JSON.parse(localStorage.getItem(EXPORT_KEY + scene.world));
    const told = stored.map((entry) => (entry.op === 'marker' ? entry.marker.label : '-' + entry.id)).join('|');
    check('the browser keeps the last change of each marker, under the name of the world',
      /^Portal A\|-m_gone\|-m_file\|Base 2\|-m_[\w-]+\|Hidden$/.test(told) && labels() === 'Portal A|Base 2|Hidden'
      && stored[3].marker.kind === 'outpost' && stored[3].marker.done === true && stored[0].marker.note === 'kept');
    const realSet = Storage.prototype.setItem;
    Storage.prototype.setItem = () => { throw Error('storage full'); };
    editMarker('m_a', 'Portal A');
    check('a browser that will not keep the changes is not passed over in silence', saveMessage() === 'Not saved: storage full'
      && $('#saveState').classList.contains('error') && $('#retrySave').hidden);
    Storage.prototype.setItem = realSet;
    editMarker('m_a', 'Portal A');
    check('and the next save says it went through', savedOk());
    check('the standalone page has no datasets to edit', areas.length === 0 && $('#drawPanel').hidden && $('#worldPanel').hidden);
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
  const at = (p, q) => near(p[0], q[0], 0.02) && near(p[1], q[1], 0.02);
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

    // A marker changed while the new area is on its way to the server.
    const letGo = holdPost('marker');
    window.prompt = () => ' North Isles ';
    $('#areaNew').click();
    changeMarker({ op: 'marker', marker: { ...markerById('m_a'), position: [160, 110] } });
    await until(() => areas.length === 2 && draw.area === 'area_1');
    check('a marker changed while a map change is on its way outlives the reply to it, and is not yet called saved',
      at(markerById('m_a').position, [160, 110]) && sync.pending.length === 1 && saveMessage() === 'Saving…'
      && !at(scene.markers[0].position, [160, 110]));
    letGo();
    await settled();
    check('then the marker is saved', !sync.pending.length && saveMessage() === 'Markers saved'
      && at(scene.markers[0].position, [160, 110]) && at(markerById('m_a').position, [160, 110]));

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
      && !shown(userMarker('m_a')) && filters.hiddenKinds.has('spawn'));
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
    check('hidden markers stay hidden over a save', !view.visible && !shown($('#markers')) && !shown(markerLayer)
      && $('#status').textContent.endsWith('markers hidden') && $('#toggle').getAttribute('aria-pressed') === 'true');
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

    window.confirm = (text) => text === 'Delete this island with everything on it?';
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
    check('deleting an area asks first', asked === 'Delete the area "North Isles" with everything in it?' && areas.length === 3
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
      && $('#markerLegend').textContent.includes('Portal'));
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
      && saved.markers.length === 3 && saved.regions.length === 2 && saved.regions[0].peaks.length === 1
      && document.querySelectorAll('#markers .marker').length === 3 && areas[0].outside === true && scene.undo === 1);
  }

  async function mapMarkers() {
    const marker = () => drawn()[0].markers[0];
    const dragMapMarker = (from, to) => {
      press(from, $(MAP_MARKER));
      pointer('pointermove', map, ...toScreen(to));
      release(to);
    };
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
    await submit('Stones 2');
    check('the map marker is saved in the dataset', drawn()[0].markers.length === 1 && marker().kind === 'spawn'
      && marker().label === 'Stones 2' && at(marker().position, [250, 150]) && marker().id.startsWith('k_')
      && !('done' in marker()) && $(MAP_MARKER).dataset.marker === marker().id
      && $(MAP_MARKER + ' text').textContent === 'Stones 2' && labels() === 'Portal A|Base 2|Hidden 2|Elsewhere');
    check('the marker tool stays after the save', draw.tool === 'marker' && !dialog.open);

    const touch = { pointerId: 2, pointerType: 'touch' };
    press([250, 150], $(MAP_MARKER));
    pointer('pointerdown', map, 600, 600, touch);
    pointer('pointermove', map, 620, 620, touch);
    pointer('pointerup', map, 620, 620, touch);
    release([250, 150]);
    check('a second finger cancels the marker drag', !$(MAP_MARKER).getAttribute('transform') && !dialog.open && !sync.changing);
    networkDown();
    dragMapMarker([250, 150], [270, 170]);
    check('a dragged map marker follows the pointer', $(MAP_MARKER).getAttribute('transform').startsWith('translate(')
      && !$(MAP_MARKER + ' > rect').getAttribute('transform'));
    await settled();
    check('a failed move puts the marker back', hint() === 'Not saved: network down' && !$(MAP_MARKER).getAttribute('transform')
      && at(marker().position, [250, 150]));
    window.fetch = realFetch;
    dragMapMarker([250, 150], [270, 170]);
    await settled();
    check('a dragged map marker is saved at its new place', !refused() && draw.error === null && drawn()[0].markers.length === 1 && at(marker().position, [270, 170])
      && marker().label === 'Stones 2' && !('label_offset' in marker()) && !$(MAP_MARKER).getAttribute('transform'));

    const leader = () => $(MAP_MARKER + ' > path');
    const onFile = leader().getAttribute('d');
    const dragLabel = () => {
      press([270, 200], $(MAP_MARKER + ' > rect'));
      pointer('pointermove', map, ...toScreen([320, 180]));
      release([320, 180]);
    };
    networkDown();
    dragLabel();
    const [x, y, labelX, labelY] = leader().getAttribute('d').match(/-?[\d.]+/g).map(Number);
    check('a dragged label moves alone and the leader line follows', !$(MAP_MARKER).getAttribute('transform')
      && $(MAP_MARKER + ' > rect').getAttribute('transform') === $(MAP_MARKER + ' > text').getAttribute('transform')
      && at([x, y], [270, 170]) && at([labelX, labelY], [320, 180]));
    await settled();
    check('a failed label move puts the label back', hint() === 'Not saved: network down' && leader().getAttribute('d') === onFile
      && !$(MAP_MARKER + ' > rect').getAttribute('transform'));
    window.fetch = realFetch;
    dragLabel();
    await settled();
    check('a dragged label is saved as an offset, the marker stays', at(marker().position, [270, 170])
      && at(marker().label_offset, [50, 10]) && leader().getAttribute('d').endsWith('L320 180'));

    click([270, 170], $(MAP_MARKER + ' text'));
    check('a click on a map marker opens it', dialog.open && $('#dialogTitle').textContent === 'Edit map marker'
      && editor.id === marker().id && nameInput.value === 'Stones 2' && kindInput.value === 'spawn'
      && !$('#deleteMarker').hidden && $('#markerDoneRow').hidden);
    const id = marker().id;
    await submit('Altar', 'boss');
    check('an edited map marker keeps its id and place', drawn()[0].markers.length === 1 && marker().kind === 'boss'
      && marker().id === id && marker().label === 'Altar' && at(marker().position, [270, 170])
      && at(marker().label_offset, [50, 10]) && $(MAP_MARKER).dataset.kind === 'boss');
    click([270, 170], $(MAP_MARKER));
    window.confirm = () => false;
    $('#deleteMarker').click();
    check('deleting a map marker asks first', dialog.open && drawn()[0].markers.length === 1);
    window.confirm = () => true;
    $('#deleteMarker').click();
    await settled();
    check('the map marker is deleted', drawn()[0].markers.length === 0 && !$(MAP_MARKER) && !dialog.open);

    // A hand-written marker of an area with an origin, at a place no round trip through the page keeps exactly.
    const stones = () => areaById('d').islands[0].markers.find((m) => m.id === 's');
    const place = JSON.stringify(stones().position);
    click([0, 0], $('[data-dataset="d"] .marker[data-marker="s"]'));
    check('a hand-written map marker opens', dialog.open && nameInput.value === 'Stones' && editor.id === 's');
    await submit('Altar stones');
    check('a new label leaves the place of a map marker as it was written, and what else it holds',
      stones().label === 'Altar stones' && JSON.stringify(stones().position) === place && stones().seen === 'kept as well'
      && !refused());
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

    const hidden = personal[2];
    mouse('contextmenu', userMarker(hidden.id));
    beforeNextPost(() => elsewhere('marker', () => ({
      marker: { id: 'm_far', kind: 'poi', label: 'Far', position: [420, 320], done: false },
    })));
    await submit('Hidden 2', undefined, true);
    check('a marker saved against a world changed elsewhere goes through by itself, and the other markers stay',
      savedOk() && labels() === 'Portal A|Base 2|Hidden 2|Elsewhere|Far' && markerById(hidden.id).done === true
      && scene.markers.map((m) => m.label).join('|') === labels() && markerLayer.children.length === 5
      && $('#status').textContent.endsWith('markers: 5'));
  }

  function closePanel() {
    $('#toggle').click();
    addButton.click();
    check('placing a marker closes the draw panel', $('#drawPanel').hidden && draw.tool === null && placing && view.visible
      && view.panel === null);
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

  // ---------- Worlds ----------

  const worldNames = () => [...$('#world').options].map((option) => option.value).join('|');
  const worldHint = () => $('#worldHint').textContent;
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
      && !sync.waiting && offered === 'Midgard' && asked.startsWith('Delete the world "Midgard"?') && worldHint() === '');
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
    check('every language is offered, named in itself, with the one spoken chosen', languageCodes() === Object.keys(languages).join('|')
      && $('#language').value === 'en' && $('#language').selectedOptions[0].textContent === 'English'
      && document.documentElement.lang === 'en');
    await chooseUnknownLanguage();
    check('a language the atlas has no words for is refused with the reason, and the page stays as it is',
      worldHint() === "Unknown language: 'xx'" && $('#language').value === 'en' && $('#worldHint').classList.contains('error'));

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
      worldHint() === "Unknown theme: 'zz'" && $('#theme').value === 'dark' && document.documentElement.dataset.theme === 'dark');
    await chooseThemeBySelect('light');
    check('the light theme comes back', sea() === lightSea);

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
    check('a new world is empty and shares nothing with the other', areas.length === 0 && personal.length === 0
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
    check('there is no map and no marker can be put on it; the empty frame is shown', addButton.disabled && $('#home').disabled
      && $('#land').children.length === 0 && $('#status').textContent === '100% · markers: 0'
      && extent === emptyExtent && near(view.cx, x + w / 2) && near(view.cy, y + h / 2) && near(view.scale, fitScale()));
    addButton.click();
    mouse('dblclick', map, 300, 300);
    check('neither by the button nor by a double click', !placing && !dialog.open);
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
      && !addButton.disabled && !!$('#land [data-dataset="fixed"] [data-island="i"]')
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
    await handEdit('markers.json', '[]');
    await until(() => scene.error);
    check('a world that breaks while it is open keeps what was being drawn, the panel and the selected area',
      $('#problemText').textContent.startsWith('markers.json: ') && !$('#problem').hidden && !$('#drawPanel').hidden
      && view.panel === 'draw' && draw.tool === 'island' && count() === 2 && addButton.disabled
      && $('#land').children.length === 0 && areas.length === 0 && draw.area === 'area_1' && JSON.stringify(view) === kept);
    await handEdit('markers.json', JSON.stringify({ schema_version: 1, markers: [] }));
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
    check('the buttons are labelled in it', $('#fit').textContent === texts['tools.fit'] && $('#home').textContent === texts['tools.home']
      && $('#worldNew').textContent === texts['common.new'] && $('#add').textContent === texts['tools.add']
      && $('#minus').title === texts['tools.zoom_out']);
    check('the status line and the legend are in it', $('#status').textContent === fill('status.markers', { zoom: 100, count: 1 })
      && $('#mapLegend').textContent.includes(texts['biome.meadows']) && !$('#mapLegend').textContent.includes('Meadows')
      && $('#worldTitle').textContent === fill('world.line', { world: 'Midgard', count: 1 }));
    check('so are the kinds of markers', kindInput.querySelector('optgroup').label === texts['group.places']
      && kindInput.options[0].textContent === `🏠 ${texts['kind.home']}`);
    let asked = '';
    window.confirm = (text) => {
      asked = text;
      return false;
    };
    mouse('contextmenu', userMarker('m_a'));
    $('#deleteMarker').click();
    check('the editor and its questions are in it', asked === texts['marker.delete_confirm']
      && $('#dialogTitle').textContent === texts['dialog.edit_marker'] && dialog.open);
    $('#cancelMarker').click();

    $('#draw').click();
    check('the hints are in it', $('#drawHint').textContent === texts['hint.none']);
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
    await chooseUnknownLanguage();
    check('and a language it does not know', worldHint() === fill('error.language', { value: "'xx'" }) && $('#language').value === 'ru');
    check('no text is left without its words', unfilled().length === 0 && visibleTexts().length > 100);

    state.phase = 'chosen';
    chooseLanguageBySelect('en');
    await sleep(5000);
    throw Error('choosing a language did not make the page again');
  }

  // The page after the language was chosen: the browser still asks for Russian.
  function chosenLanguage() {
    check('the language chosen outweighs the one the browser asks for', document.documentElement.lang === 'en' && language === 'en'
      && $('#language').value === 'en' && $('#fit').textContent === 'Whole map' && $('#status').textContent === '100% · markers: 1'
      && scene.world === 'Midgard' && unfilled().length === 0);
  }

  // ---------- The run ----------

  const markersAndView = () => run(checkInitialState, checkZoomAndKeys, checkPanAndPinch, checkFilters,
    checkCreateEditDelete, checkMarkerPointer, checkVisibility);

  async function servedPage() {
    await markersAndView();
    await run(checkSaveFailures, checkNewKind, createArea, drawIsland, drawRegion, editRegion, editIsland,
      undoAndRedoSaved, erase, secondArea, handWritten, mapMarkers, changesElsewhere, closePanel, worlds);
  }

  async function exportedPage() {
    let calls = 0;
    window.fetch = () => {
      calls++;
      return Promise.reject(Error('a standalone page has no server'));
    };
    check('changes kept in the browser apply on top of the markers of the file; what is not a change is ignored',
      personal.map((m) => m.id).join() === 'm_a,m_file' && markerById('m_a').label === 'Portal A'
      && markerLayer.children.length === 2 && sync.pending.length === 2);
    check('the page says where markers are saved', saveMessage().includes('Standalone HTML'));
    mouse('contextmenu', userMarker('m_file'));
    window.confirm = () => true;
    $('#deleteMarker').click();
    check('a marker of the file is deleted in the browser', !userMarker('m_file') && personal.length === 1 && savedOk());
    await markersAndView();
    state.step = progress.textContent = 'checkStandalone';
    await checkStandalone(() => calls);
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
