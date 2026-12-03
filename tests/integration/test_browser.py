"""The atlas page in a real browser: all of app.js driven by user actions.

Needs Chrome, Chromium or Edge; without one the tests are skipped.
"""
import html
import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

from atlas import server as server_module
from atlas.page import WEB, build_page, scene
from atlas.server import AtlasServer
from atlas.storage import LOCK_FILE, write_bytes
from atlas.world import KINDS_FILE, MARKER_FILE, Worlds
from tests.helpers import TempDirCase, dataset, tree

BROWSER = next(filter(None, map(shutil.which, (
    'chrome', 'google-chrome', 'chromium', 'chromium-browser', 'msedge',
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
))), None)
SCENARIO = Path(__file__).with_name('browser_scenario.js')
JS_FUNCTION = re.compile(r'^((?:async )?function (\w+)\(.*\) \{)$', re.M)
STANDALONE_ONLY = {'isChange', 'storePending'}  # app.js functions that only the exported page calls
# How many checks each run makes: a check added or removed must be counted here on purpose.
SERVED_CHECKS, BROKEN_CHECKS, EXPORTED_CHECKS, RUSSIAN_CHECKS = 257, 11, 102, 11
WORLD = 'Midgard'
SAVED_MARKER = {'id': 'm_a', 'kind': 'portal', 'label': 'Portal A', 'position': [150, 100], 'done': True, 'note': 'kept'}
# The markers file of an exported page, and the changes of markers its browser kept: of those only
# the last two are changes, an edit of m_a and a deletion of m_gone; m_file is left as it is.
FILE_MARKERS = [{'id': 'm_a', 'kind': 'poi', 'label': 'Old label', 'position': [0, 0]},
                {'id': 'm_gone', 'kind': 'poi', 'label': 'Gone', 'position': [5, 5]},
                {'id': 'm_file', 'kind': 'poi', 'label': 'From file', 'position': [0, 0], 'done': False}]
STORED = [None, 'text', SAVED_MARKER, {'op': 'markers', 'markers': []}, {'op': 'delete_marker', 'id': 5},
          {'op': 'marker', 'marker': {**SAVED_MARKER, 'id': 1}}, {'op': 'marker', 'marker': {**SAVED_MARKER, 'position': [1]}},
          {'op': 'marker', 'marker': SAVED_MARKER}, {'op': 'delete_marker', 'id': 'm_gone'}]
VALID = {'schema_version': 1, 'id': 'other', 'origin': [0, 0], 'bounds': [0, 0, 100, 100],
         'islands': [{'id': 'i', 'biome': 'meadows', 'outline': 'M0 0 L100 0 L100 100Z'}]}


def markers_doc(*markers):
    return {'schema_version': 1, 'markers': list(markers)}


def browser_dataset(with_home):
    data = dataset(bounds=[0, 0, 400, 300], notes='kept')
    island = data['islands'][0]
    island['lore'] = 'kept too'
    # A place that a round trip through the page, origin added and taken away, would not keep exactly.
    island['markers'].append({'id': 's', 'kind': 'spawn', 'label': 'Stones', 'position': [50.125, 50.005], 'seen': 'kept as well'})
    if not with_home:
        island['markers'].pop(0)
    return data


def with_scenario(page, before=''):
    """The page with every app.js function recording its call, plus the test scenario.

    before: script that runs ahead of app.js.
    """
    page = JS_FUNCTION.sub(r'\1 window.__hits.add("\2");', page)
    page = page.replace('<script>window.ATLAS', f'<script>{before}window.__hits = new Set(); window.ATLAS', 1)
    return f'{page}<script>\n{SCENARIO.read_text(encoding="utf-8")}\n</script>'


def hand_edit(handler):
    """PUT /file/<world>/<name>: the scenario writes a file of a world, as an editor outside the atlas would."""
    world, name = map(unquote, handler.path.split('/')[2:])
    write_bytes(handler.server.worlds.root / world / name, handler.rfile.read(int(handler.headers['Content-Length'])))
    handler._send(200, 'text/plain', '')


def declared_functions():
    declared = {name for _, name in JS_FUNCTION.findall((WEB / 'app.js').read_text(encoding='utf-8'))}
    assert len(declared) > 80, declared
    return declared


@unittest.skipUnless(BROWSER, 'needs Chrome, Chromium or Edge')
class BrowserTest(TempDirCase):
    """All of app.js in a real browser: the scenario acts as a user."""

    def world(self, name, files):
        (self.tmp / name).mkdir()
        for file, content in files.items():
            self.put(f'{name}/{file}', content)

    def run_scenario(self, url, checks, language='en-US'):
        """language: what the browser asks for, whatever the language of the machine."""
        profile = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, profile, ignore_errors=True)
        command = [BROWSER, '--headless=new', '--disable-gpu', '--no-first-run', '--window-size=1200,800',
                   '--virtual-time-budget=40000', f'--user-data-dir={profile}', f'--accept-lang={language}', '--dump-dom', url]
        try:
            done = subprocess.run(command, capture_output=True, timeout=60)
            out, err = done.stdout, done.stderr
        except subprocess.TimeoutExpired as e:
            out, err = e.stdout or b'', b'the browser was stopped after 60 s'
        out = out.decode('utf-8', 'replace')
        found = re.search(r'<pre id="test-result">(.*?)</pre>', out, re.S)
        if not found:
            step = re.search(r'<pre id="test-step">(.*?)</pre>', out, re.S)
            self.fail(f'the scenario did not finish; last step reached: {html.unescape(step[1]) if step else None}\n'
                      + err.decode('utf-8', 'replace')[-2000:])
        result = json.loads(html.unescape(found[1]))
        self.assertEqual(result['errors'], [], 'JavaScript errors')
        self.assertEqual(result['failures'], [], 'checks that failed')
        names = result['checks']
        self.assertEqual([name for name, n in Counter(names).items() if n > 1], [], 'checks with the same name')
        self.assertEqual(len(names), checks, 'checks run: change the count in test_browser.py on purpose')
        return result

    def serve_scenario(self, path, checks, language='en-US'):
        def page_with_scenario(*args, **kwargs):
            return with_scenario(build_page(*args, **kwargs))

        with mock.patch.object(server_module, 'build_page', side_effect=page_with_scenario), \
                mock.patch.object(server_module.AtlasHandler, 'do_PUT', hand_edit, create=True), \
                AtlasServer(0, self.tmp) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                return self.run_scenario(server.origin + path, checks, language)
            finally:
                server.shutdown()

    def test_exported_page_keeps_markers_in_browser(self):
        self.world(WORLD, {'01.json': browser_dataset(with_home=False), MARKER_FILE: markers_doc(*FILE_MARKERS)})
        world = Worlds(self.tmp).get(WORLD)
        stored = f'localStorage.setItem("valheim-atlas-changes-v3:{WORLD}", {json.dumps(json.dumps(STORED))});'
        page = self.tmp / 'atlas.html'
        page.write_text(with_scenario(build_page({'world': world.name, **scene(world.read())}), stored), encoding='utf-8')
        result = self.run_scenario(page.as_uri(), EXPORTED_CHECKS)
        self.assertEqual(STANDALONE_ONLY - set(result['hits']), set(), 'app.js functions the scenario never called')
        self.assertEqual(world.read().markers, FILE_MARKERS)  # the page has no way to the files

    def test_served_page_saves_every_change_to_the_world(self):
        self.world(WORLD, {'01.json': browser_dataset(with_home=True), MARKER_FILE: markers_doc(SAVED_MARKER)})
        result = self.serve_scenario('/', SERVED_CHECKS)
        # Only the served page takes every branch, including "Home" and saving via fetch.
        self.assertEqual(declared_functions() - STANDALONE_ONLY - set(result['hits']), set(),
                         'app.js functions the scenario never called')

        worlds = Worlds(self.tmp)
        self.assertEqual(worlds.names(), [WORLD, 'Vanaheim'])
        self.assertEqual(worlds.default(), 'Vanaheim')  # the world shown last
        self.assertEqual(list((self.tmp / 'Vanaheim').iterdir()), [])
        saved = worlds.get(WORLD).read()
        self.assertEqual(sorted(f.name for f in (self.tmp / WORLD).iterdir()),
                         [LOCK_FILE, '01.json', 'area_1.json', 'area_2.json', KINDS_FILE, MARKER_FILE])
        self.assertEqual(saved.kinds, {'custom_1': ['Amber', '🟡']})
        self.assertEqual([m['label'] for m in saved.markers], ['Portal A', 'Base 2', 'Hidden 2', 'Elsewhere', 'Far'])
        self.assertEqual(saved.markers[0], {**SAVED_MARKER, 'position': [160, 110]})  # moved while the map was saved
        self.assertEqual(saved.markers[1], {**saved.markers[1], 'kind': 'outpost', 'done': True})
        self.assertIs(saved.markers[2]['done'], True)  # saved over a marker added elsewhere

        hand, north, south = saved.datasets
        # What was written by hand and the editor knows nothing about stays as it was.
        self.assertEqual(set(hand), {'schema_version', 'id', 'origin', 'bounds', 'islands', 'notes', 'outside'})
        self.assertEqual((hand['id'], hand['notes'], hand['outside'], hand['origin']), ('d', 'kept', True, [10, 20]))
        [edited] = hand['islands']
        self.assertEqual((edited['lore'], edited['name'], len(edited['points'])), ('kept too', 'Island <1>', 8))
        self.assertEqual(edited['regions'], browser_dataset(True)['islands'][0]['regions'])
        hand_markers = browser_dataset(True)['islands'][0]['markers']
        hand_markers[-1]['label'] = 'Altar stones'
        self.assertEqual(edited['markers'], hand_markers)

        self.assertEqual(set(north), {'schema_version', 'id', 'name', 'origin', 'bounds', 'islands'})
        self.assertEqual((north['id'], north['name'], north['origin']), ('area_1', 'Northlands', [0, 0]))
        first, other, late = north['islands']
        self.assertEqual((first['biome'], first['name'], first['lore'], first['regions'], len(first['points']), first['markers']),
                         ('meadows', 'Named elsewhere', 'from elsewhere', [], 4, []))  # changed elsewhere, never reverted
        self.assertEqual(other['id'], 'i_other')  # drawn by another page while this one was drawing
        self.assertEqual((late['name'], late['biome'], len(late['points'])), ('Late', 'swamp', 3))
        x, y, width, height = north['bounds']
        for island in north['islands']:
            for px, py in island['points']:
                self.assertTrue(x <= px <= x + width and y <= py <= y + height, 'the frame holds every point')

        self.assertEqual((south['id'], south['name'], len(south['islands'])), ('area_2', 'South', 1))

    def test_served_page_shows_what_is_wrong_with_a_world_and_recovers(self):
        self.world('Broken', {'01.json': '{"schema_version": 1'})
        self.world('Other', {'01.json': VALID})
        self.serve_scenario('/?world=Broken', BROKEN_CHECKS)
        self.assertEqual(Worlds(self.tmp).names(), ['Broken', 'Other'])

    def test_served_page_speaks_the_language_asked_for_until_one_is_chosen(self):
        self.world(WORLD, {'01.json': browser_dataset(with_home=True), MARKER_FILE: markers_doc(SAVED_MARKER)})
        before = tree(self.tmp / WORLD)
        result = self.serve_scenario('/', RUSSIAN_CHECKS, 'ru-RU,ru')
        self.assertIn('chooseLanguage', result['hits'])
        self.assertEqual(Worlds(self.tmp).settings(), {'language': 'en'})
        self.assertEqual((Worlds(self.tmp).names(), tree(self.tmp / WORLD)), ([WORLD], before))
