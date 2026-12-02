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
from pathlib import Path
from unittest import mock

from atlas import server as server_module
from atlas.kinds import KINDS_FILE, read_kinds
from atlas.markers import MARKER_FILE, read_markers
from atlas.page import WEB, build_page
from atlas.server import AtlasServer
from tests.helpers import TempDirCase, dataset, markers_doc

BROWSER = next(filter(None, map(shutil.which, (
    'chrome', 'google-chrome', 'chromium', 'chromium-browser', 'msedge',
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
))), None)
SCENARIO = Path(__file__).with_name('browser_scenario.js')
JS_FUNCTION = re.compile(r'^((?:async )?function (\w+)\(.*\) \{)$', re.M)
SAVED_MARKER = {'id': 'm_a', 'kind': 'portal', 'label': 'Portal A', 'position': [150, 100], 'done': True}
FINAL_LABELS = ['Portal A', 'Base 2', 'Hidden']  # what is left after the scenario


def browser_dataset(with_home):
    data = dataset(bounds=[0, 0, 400, 300], notes='kept')
    markers = data['islands'][0]['markers']
    markers.append({'id': 's', 'kind': 'spawn', 'label': 'Stones', 'position': [50, 50]})
    if not with_home:
        markers.pop(0)
    return data


def with_scenario(page):
    """The page with every app.js function recording its call, plus the test scenario."""
    page = JS_FUNCTION.sub(r'\1 window.__hits.add("\2");', page)
    page = page.replace('<script>window.ATLAS', '<script>window.__hits = new Set(); window.ATLAS', 1)
    return f'{page}<script>\n{SCENARIO.read_text(encoding="utf-8")}\n</script>'


@unittest.skipUnless(BROWSER, 'needs Chrome, Chromium or Edge')
class BrowserTest(TempDirCase):
    """All of app.js in a real browser: the scenario acts as a user."""

    def run_scenario(self, url):
        profile = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, profile, ignore_errors=True)
        done = subprocess.run(
            [BROWSER, '--headless=new', '--disable-gpu', '--no-first-run', '--window-size=1200,800',
             '--virtual-time-budget=60000', f'--user-data-dir={profile}', '--dump-dom', url],
            capture_output=True, timeout=180)
        found = re.search(r'<pre id="test-result">(.*?)</pre>', done.stdout.decode('utf-8', 'replace'), re.S)
        self.assertTrue(found, 'the scenario did not finish: ' + done.stderr.decode('utf-8', 'replace')[-2000:])
        result = json.loads(html.unescape(found[1]))
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['failures'], [])
        self.assertGreater(result['checks'], 100)
        self.assertEqual(result['labels'], FINAL_LABELS)
        return result

    def assert_every_function_ran(self, result):
        declared = {name for _, name in JS_FUNCTION.findall((WEB / 'app.js').read_text(encoding='utf-8'))}
        self.assertGreater(len(declared), 30)
        self.assertEqual(declared - set(result['hits']), set(), 'app.js functions the scenario never called')

    def test_exported_page_keeps_markers_in_browser(self):
        page = self.tmp / 'atlas.html'
        page.write_text(with_scenario(build_page([browser_dataset(with_home=False)], [SAVED_MARKER])), encoding='utf-8')
        self.run_scenario(page.as_uri())

    def test_served_page_saves_markers_to_file(self):
        self.put('01.json', browser_dataset(with_home=True))
        self.put(MARKER_FILE, markers_doc(SAVED_MARKER))

        def page_with_scenario(*args, **kwargs):
            return with_scenario(build_page(*args, **kwargs))

        with mock.patch.object(server_module, 'build_page', side_effect=page_with_scenario),                 AtlasServer(0, self.tmp) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                result = self.run_scenario(server.origin + '/')
            finally:
                server.shutdown()
        self.assertEqual(read_kinds(self.tmp), {'custom_1': ['Amber', '🟡']})
        saved = read_markers(self.tmp)['markers']
        self.assertEqual([m['label'] for m in saved], FINAL_LABELS)
        self.assertNotEqual(saved[0]['position'], SAVED_MARKER['position'])  # the marker was dragged
        self.assertEqual(saved[1], {**saved[1], 'kind': 'outpost', 'done': True})
        north, second = (json.loads((self.tmp / name).read_text(encoding='utf-8')) for name in ('area_1.json', 'area_2.json'))
        self.assertEqual((north['id'], north['name']), ('area_1', 'North Isles'))
        self.assertEqual((second['id'], second['name'], len(second['islands'])), ('area_2', 'South', 1))
        hand = json.loads((self.tmp / '01.json').read_text(encoding='utf-8'))
        [edited] = hand['islands']
        self.assertEqual((hand['id'], hand['notes'], hand['origin']), ('d', 'kept', [10, 20]))
        self.assertNotIn('file', hand)  # the file name the page is told never lands in the dataset
        self.assertEqual((len(edited['points']), len(edited['markers']), edited['regions'][0]['peaks']), (8, 3, [[1, 2, 3, 4]]))
        [island] = north['islands']
        self.assertEqual((island['biome'], island['regions'], len(island['points'])), ('plains', [], 4))
        self.assertNotIn('name', island)
        self.assertEqual(island['markers'], [])
        self.assertEqual(sorted(f.name for f in self.tmp.glob('*.json')), ['01.json', 'area_1.json', 'area_2.json', KINDS_FILE, MARKER_FILE])
        # Only the served page takes every branch, including "Home" and saving via fetch.
        self.assert_every_function_ran(result)
