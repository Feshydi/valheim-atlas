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
from atlas.world import KINDS_FILE, Worlds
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
# How many checks each run makes: a check added or removed must be counted here on purpose.
SERVED_CHECKS, BROKEN_CHECKS, EXPORTED_CHECKS, RUSSIAN_CHECKS = 242, 11, 62, 12
WORLD = 'Midgard'
VALID = {'schema_version': 1, 'id': 'other', 'origin': [0, 0], 'bounds': [0, 0, 100, 100],
         'islands': [{'id': 'i', 'biome': 'meadows', 'outline': 'M0 0 L100 0 L100 100Z'}]}


def browser_dataset(with_home):
    data = dataset(bounds=[0, 0, 400, 300], notes='kept')
    island = data['islands'][0]
    island['lore'] = 'kept too'
    # A place that a round trip through the page, origin added and taken away, would not keep exactly.
    island['markers'].append({'id': 's', 'kind': 'spawn', 'label': 'Stones', 'position': [50.125, 50.005], 'seen': 'kept as well'})
    # Completed, at world [150, 100]; what the editor knows nothing about is kept.
    island['markers'].append({'id': 'm_a', 'kind': 'portal', 'label': 'Portal A', 'position': [140, 80], 'done': True, 'note': 'kept'})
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

    def test_exported_page_only_shows_the_map(self):
        self.world(WORLD, {'01.json': browser_dataset(with_home=False)})
        world = Worlds(self.tmp).get(WORLD)
        before = tree(self.tmp / WORLD)
        page = self.tmp / 'atlas.html'
        page.write_text(with_scenario(build_page({'world': world.name, **scene(world.read())})), encoding='utf-8')
        self.run_scenario(page.as_uri(), EXPORTED_CHECKS)
        self.assertEqual(tree(self.tmp / WORLD), before)  # the page has no way to the files

    def test_served_page_saves_every_change_to_the_world(self):
        self.world(WORLD, {'01.json': browser_dataset(with_home=True)})
        result = self.serve_scenario('/', SERVED_CHECKS)
        # Only the served page takes every branch, including "Home" and saving via fetch.
        self.assertEqual(declared_functions() - set(result['hits']), set(), 'app.js functions the scenario never called')

        worlds = Worlds(self.tmp)
        self.assertEqual(worlds.names(), [WORLD, 'Vanaheim'])
        self.assertEqual(worlds.default(), 'Vanaheim')  # the world shown last
        self.assertEqual(list((self.tmp / 'Vanaheim').iterdir()), [])
        saved = worlds.get(WORLD).read()
        self.assertEqual(sorted(f.name for f in (self.tmp / WORLD).iterdir()),
                         [LOCK_FILE, '01.json', 'area_1.json', 'area_2.json', KINDS_FILE])
        self.assertEqual(saved.kinds, {'custom_1': ['Amber', '🟡']})

        hand, north, south = saved.datasets
        # What was written by hand and the editor knows nothing about stays as it was.
        self.assertEqual(set(hand), {'schema_version', 'id', 'origin', 'bounds', 'islands', 'notes', 'outside'})
        self.assertEqual((hand['id'], hand['notes'], hand['outside'], hand['origin']), ('d', 'kept', True, [10, 20]))
        [edited] = hand['islands']
        self.assertEqual((edited['lore'], edited['name'], len(edited['points'])), ('kept too', 'Island <1>', 8))
        self.assertEqual(edited['regions'], browser_dataset(True)['islands'][0]['regions'])
        hand_markers = browser_dataset(True)['islands'][0]['markers']
        hand_markers[-2]['label'] = 'Altar stones'  # s; m_a after it stays as written
        self.assertEqual(edited['markers'], hand_markers)

        self.assertEqual(set(north), {'schema_version', 'id', 'name', 'origin', 'bounds', 'islands'})
        self.assertEqual((north['id'], north['name'], north['origin']), ('area_1', 'Northlands', [0, 0]))
        first, other, late = north['islands']
        self.assertEqual((first['biome'], first['name'], first['lore'], first['regions'], len(first['points']), first['markers']),
                         ('meadows', 'Named elsewhere', 'from elsewhere', [], 4, []))  # changed elsewhere, never reverted
        self.assertEqual(other['id'], 'i_other')  # drawn by another page while this one was drawing
        self.assertEqual((late['name'], late['biome'], len(late['points']), late['seen']), ('Late', 'swamp', 3, 'elsewhere'))
        [far] = late['markers']  # saved over a change made elsewhere
        self.assertEqual((far['label'], far['kind'], far['done']), ('Far', 'poi', True))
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
        self.world(WORLD, {'01.json': browser_dataset(with_home=True)})
        before = tree(self.tmp / WORLD)
        result = self.serve_scenario('/', RUSSIAN_CHECKS, 'ru-RU,ru')
        self.assertIn('chooseLanguage', result['hits'])
        self.assertEqual(Worlds(self.tmp).settings(), {'language': 'en'})
        self.assertEqual((Worlds(self.tmp).names(), tree(self.tmp / WORLD)), ([WORLD], before))
