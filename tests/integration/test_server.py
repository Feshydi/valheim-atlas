"""The server over real HTTP."""
import contextlib
import http.client
import io
import json
import re
import shutil
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from unittest import mock
from urllib.parse import quote

from atlas import server as server_module
from atlas.i18n import Problem, say, words
from atlas.server import AtlasServer, serve
from atlas.storage import LOCK_FILE, MAX_FILE
from atlas.world import Conflict, NotFound, World
from tests.helpers import AMBER, BAD_WORLD_NAMES, DRAWN_ISLAND, MARKER, TempDirCase, dataset, kinds_doc, markers_doc, page_config, tree

SCENE_KEYS = {'world', 'worlds', 'etag', 'revision', 'undo', 'redo', 'extent', 'home', 'land', 'pins', 'legend', 'count',
              'areas', 'markers', 'customKinds'}
FRAMING = "frame-ancestors 'none'"
RESERVED = dataset(file='../../escape.json', state='deleted', deleted=True, world='South', base='0' * 16, op='delete_area',
                   area={'id': 'x'}, name='Kept')


class ServerCase(TempDirCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / 'worlds'
        self.put('worlds/North/01.json', dataset())
        self.put('worlds/South/markers.json', markers_doc(MARKER))
        self.server = AtlasServer(0, self.root)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(lambda: self.assertEqual([p.name for p in self.tmp.iterdir()], ['worlds'],
                                                 'something was written outside the folder of the worlds'))

    def request(self, method, path, body=None, **headers):
        """Raw request with exactly the given headers. Returns (status, headers, text)."""
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        try:
            connection.putrequest(method, path, skip_host='Host' in headers)
            if body is not None:
                headers.setdefault('Content-Length', str(len(body)))
            for name, value in headers.items():
                connection.putheader(name.replace('_', '-'), value)
            connection.endheaders(body)
            response = connection.getresponse()
            return response.status, response.headers, response.read().decode('utf-8')
        finally:
            connection.close()

    def get(self, path, **headers):
        code, _, text = self.request('GET', path, **headers)
        return code, json.loads(text) if text.startswith('{') else text

    def post(self, path, payload, **headers):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode('utf-8')
        headers.setdefault('Content_Type', 'application/json')
        code, _, text = self.request('POST', path, body, **headers)
        return code, json.loads(text) if text.startswith('{') else text

    def scene(self, world='North'):
        code, shown = self.get('/api/scene?world=' + quote(world))
        self.assertEqual(code, 200, shown)
        return shown

    def change(self, op, world='North', **payload):
        """A change made by a page that shows the world as it is now."""
        return self.post('/api/change', {'world': world, 'base': self.scene(world)['revision'], 'op': op, **payload})

    def shown_by_page(self, path='/'):
        code, _, text = self.request('GET', path)
        self.assertEqual(code, 200, text[:200])
        return page_config(text)


class PageAndSceneTest(ServerCase):
    def test_origin_is_loopback(self):
        self.assertEqual(self.server.origin, f'http://127.0.0.1:{self.server.server_port}')
        self.assertEqual(self.server.server_address[0], '127.0.0.1')

    def test_answers_only_under_its_own_name(self):
        local = f'localhost:{self.server.server_port}'
        for path in ('/', '/api/scene?world=North'):
            self.assertEqual(self.request('GET', path, Host='evil.example')[0], 403, path)
            self.assertEqual(self.request('GET', path, Host=f'evil.example:{self.server.server_port}')[0], 403, path)
            self.assertEqual(self.request('GET', path, Host=local)[0], 200, path)
        body = {'world': 'North', 'base': self.scene()['revision'], 'op': 'marker', 'marker': MARKER}
        self.assertEqual(self.post('/api/change', body, Origin=f'http://{local}', Host=local)[0], 200)
        self.assertEqual(self.scene()['markers'], [MARKER])

    def test_page_carries_the_scene_of_the_world(self):
        code, headers, text = self.request('GET', '/')
        self.assertEqual((code, headers['Content-Type']), (200, 'text/html; charset=utf-8'))
        self.assertEqual(int(headers['Content-Length']), len(text.encode('utf-8')))
        config = page_config(text)
        self.assertTrue(config['live'])
        self.assertEqual(config['scene'], self.scene())
        self.assertEqual((config['scene']['world'], config['scene']['areas']), ('North', [dataset()]))

    def test_page_shows_the_world_asked_for_else_the_one_shown_last(self):
        def world_at(path):
            return self.shown_by_page(path)['scene']['world']

        self.put('worlds/Мир (2)/01.json', dataset())
        self.assertEqual(world_at('/'), 'North')  # the first one, while none was shown
        self.assertEqual(world_at('/?v=1'), 'North')
        self.assertEqual(world_at('/?world=South'), 'South')
        self.assertEqual(self.shown_by_page('/?world=South')['scene']['markers'], [MARKER])
        for path in ('/', '/?world=Gone', '/?world=', '/?world=..%2F..', '/?world=.deleted', '/?world=con', '/?world=North%2F..%2FSouth'):
            self.assertEqual(world_at(path), 'South', path)
        self.assertEqual(world_at('/?world=north'), 'North')
        self.assertEqual(world_at('/?world=' + quote('Мир (2)')), 'Мир (2)')
        self.assertEqual(world_at('/'), 'Мир (2)')
        with AtlasServer(0, self.root) as restarted:
            self.assertEqual(restarted.worlds.default(), 'Мир (2)')

    def test_scene(self):
        code, headers, text = self.request('GET', '/api/scene?world=North')
        self.assertEqual((code, headers['Content-Type']), (200, 'application/json; charset=utf-8'))
        shown = json.loads(text)
        self.assertEqual(shown.keys(), SCENE_KEYS)
        self.assertEqual((shown['world'], shown['worlds'], shown['areas'], shown['markers'], shown['customKinds'], shown['count']),
                         ('North', ['North', 'South'], [dataset()], [], {}, 1))
        self.assertEqual((shown['undo'], shown['redo'], shown['extent'], shown['home']), (0, 0, [-55, -65, 230, 220], [11, 22]))
        self.assertIn('<g data-island="i">', shown['land'])
        self.assertIn('data-marker="h"', shown['pins'])
        self.assertIn('legend-row', shown['legend'])
        self.assertEqual(self.scene('north')['world'], 'North')
        self.assertEqual((self.scene('South')['markers'], self.scene('South')['count']), ([MARKER], 0))

    def test_scene_is_not_sent_again_until_there_is_something_new_to_show(self):
        def answer(etag):
            code, headers, text = self.request('GET', '/api/scene?world=North', If_None_Match=etag)
            return code, text

        news = {
            'a dataset edited by hand': lambda: self.put('worlds/North/01.json', dataset(notes='by hand')),
            'markers edited by hand': lambda: self.put('worlds/North/markers.json', markers_doc(MARKER)),
            'a file broken by hand': lambda: self.put('worlds/North/01.json', '{broken'),
            'a file mended by hand': lambda: self.put('worlds/North/01.json', dataset()),
            'an area saved': lambda: self.assertEqual(self.change('area', area=dataset(name='Saved'))[0], 200),
            'a step undone': lambda: self.assertEqual(self.change('undo')[0], 200),  # the files are as before; the buttons are not
            'a world added': lambda: self.assertEqual(self.post('/api/worlds', {'op': 'create', 'name': 'East'})[0], 200),
            'a world renamed': lambda: self.assertEqual(self.post('/api/worlds', {'op': 'rename', 'name': 'East', 'to': 'West'})[0], 200),
            'a world deleted': lambda: self.assertEqual(self.post('/api/worlds', {'op': 'delete', 'name': 'South'})[0], 200),
        }
        seen = [self.scene()['etag']]
        for what, happen in news.items():
            self.assertEqual(answer(seen[-1]), (304, ''), what)
            self.assertEqual(answer(seen[-1]), (304, ''), what)
            happen()
            code, text = answer(seen[-1])
            self.assertEqual(code, 200, what)
            seen.append(json.loads(text)['etag'])
        self.assertEqual(len(set(seen)), len(seen))
        self.assertEqual(answer('"' + seen[-1] + '"')[0], 200)
        self.assertNotEqual(self.scene('West')['etag'], seen[-1])

    def test_scene_of_a_world_that_cannot_be_read_says_why(self):
        self.put('worlds/North/02 (b).json', dataset(id='second', bounds=[0, 0, 0, 0]))
        shown = self.scene()
        self.assertEqual(shown.keys(), {'world', 'worlds', 'etag', 'error'})
        self.assertRegex(shown['error'], r'^02 \(b\)\.json: bounds')
        on_page = self.shown_by_page('/?world=North')['scene']
        self.assertEqual(on_page, shown)
        self.assertEqual(self.scene('South')['markers'], [MARKER])  # the other worlds are as they were
        for op, payload in (('area', {'area': dataset()}), ('marker', {'marker': MARKER}), ('new_area', {'name': 'New'})):
            code, reply = self.post('/api/change', {'world': 'North', 'base': None, 'op': op, **payload})
            self.assertEqual(code, 409, op)
        self.put('worlds/North/markers.json', '{broken')
        (self.root / 'North' / '02 (b).json').unlink()
        self.assertRegex(self.scene()['error'], r'^markers\.json: ')
        (self.root / 'North' / 'markers.json').unlink()
        self.assertEqual(self.scene().keys(), SCENE_KEYS)

    def test_unknown_worlds_and_paths(self):
        code, _, text = self.request('GET', '/api/scene?world=Gone')
        self.assertEqual((code, json.loads(text)), (404, {'error': 'No such world: Gone'}))
        for query in ('', '?world=', '?name=North'):
            self.assertIn(self.get('/api/scene' + query)[0], (400, 404), query)
        for path in ('/markers.json', '/api/change', '/api/worlds', '/api', '/North/01.json', '/..%2Fworlds', '/index.html'):
            self.assertEqual(self.request('GET', path)[0], 404, path)
        for path in ('/', '/api/scene', '/api/markers', '/api/change?world=North', '/api/change/'):
            self.assertEqual(self.post(path, {'world': 'North', 'base': None, 'op': 'undo'})[0], 404, path)

    def test_every_answer_of_the_atlas_forbids_framing_and_caching(self):
        etag, base = self.scene()['etag'], self.scene()['revision']
        change = json.dumps({'world': 'North', 'base': base, 'op': 'marker', 'marker': MARKER}).encode()
        json_type = {'Content_Type': 'application/json'}
        answers = [
            (200, self.request('GET', '/')),
            (200, self.request('GET', '/api/scene?world=North')),
            (304, self.request('GET', '/api/scene?world=North', If_None_Match=etag)),
            (404, self.request('GET', '/api/scene?world=Gone')),
            (200, self.request('POST', '/api/change', change, **json_type)),
            (409, self.request('POST', '/api/change', change, **json_type)),
            (404, self.request('POST', '/api/change', change.replace(b'North', b'Gone'), **json_type)),
            (400, self.request('POST', '/api/change', b'{broken', **json_type)),
            (400, self.request('POST', '/api/worlds', b'{}', **json_type)),
            (200, self.request('POST', '/api/worlds', b'{"op": "create", "name": "East"}', **json_type)),
            (200, self.request('POST', '/api/settings', b'{"language": "en"}', **json_type)),
            (400, self.request('POST', '/api/settings', b'{"language": "xx"}', **json_type)),
            (403, self.request('GET', '/api/scene?world=North', Sec_Fetch_Site='cross-site')),
            (404, self.request('GET', '/nowhere')),
            (501, self.request('PUT', '/api/change', change, **json_type)),
            (501, self.request('DELETE', '/')),
            (414, self.request('GET', '/' + 'x' * 70000)),
        ]
        with mock.patch.object(self.server, 'handle_error'), mock.patch('atlas.server.scene', side_effect=RuntimeError('boom')):
            answers.append((500, self.request('GET', '/api/scene?world=North')))
        for number, (expected, (code, headers, text)) in enumerate(answers):
            self.assertEqual(code, expected, (number, text[:200]))
            self.assertEqual((headers['Cache-Control'], headers['Content-Security-Policy']), ('no-store', FRAMING), number)
            self.assertEqual(int(headers['Content-Length']), len(text.encode('utf-8')), number)
            if code in (400, 403, 404, 409, 500):
                self.assertEqual(headers['Content-Type'], 'application/json; charset=utf-8', number)
                self.assertTrue(json.loads(text)['error'], number)


class ChangeTest(ServerCase):
    def test_every_change_answers_with_what_it_made_and_the_scene_after_it(self):
        steps = [
            ('new_area', {'name': ' Юг '}, {'area': 'area_1'}),
            ('area', {'area': dataset(islands=[DRAWN_ISLAND], notes='kept')}, {}),
            ('marker', {'marker': {**MARKER, 'note': 'kept'}}, {}),
            ('marker', {'marker': {**MARKER, 'id': 'm_2'}}, {}),
            ('delete_marker', {'id': 'm_2'}, {}),
            ('new_kind', {'label': ' Amber ', 'icon': '🟡'}, {'kind': 'custom_1'}),
            ('delete_area', {'id': 'area_1'}, {}),
            ('undo', {}, {}),
            ('undo', {}, {}),
            ('redo', {}, {}),
        ]
        history = []
        for op, payload, made in steps:
            before = self.scene()
            code, reply = self.change(op, **payload)
            self.assertEqual((code, reply.keys() - {'scene'}), (200, made.keys()), (op, reply))
            self.assertEqual({key: reply[key] for key in made}, made, op)
            self.assertEqual(reply['scene'], self.scene(), op)
            self.assertEqual(self.request('GET', '/api/scene?world=North', If_None_Match=reply['scene']['etag'])[0], 304, op)
            self.assertNotEqual(reply['scene']['revision'], before['revision'], op)
            history.append((reply['scene']['undo'], reply['scene']['redo']))
        self.assertEqual(history, [(1, 0), (2, 0), (2, 0), (2, 0), (2, 0), (2, 0), (3, 0), (2, 1), (1, 2), (2, 1)])
        shown = self.scene()
        self.assertEqual(shown['areas'], [dataset(islands=[DRAWN_ISLAND], notes='kept'),
                                          {'schema_version': 1, 'id': 'area_1', 'name': 'Юг', 'origin': [0, 0], 'bounds': [0, 0, 1, 1], 'islands': []}])
        self.assertEqual((shown['markers'], shown['customKinds']), ([{**MARKER, 'note': 'kept'}], AMBER))
        self.assertEqual(sorted(tree(self.root / 'North')), ['01.json', 'area_1.json', 'kinds.json', 'markers.json'])
        self.assertEqual(self.shown_by_page('/?world=North')['scene'], shown)
        self.assertEqual(self.scene('South')['areas'], [])

    def test_a_change_made_against_an_older_world_is_a_conflict(self):
        self.put('worlds/North/kinds.json', kinds_doc())
        self.assertEqual(self.change('area', area=dataset(name='v1'))[0], 200)
        self.assertEqual(self.change('area', area=dataset(name='v2'))[0], 200)
        self.assertEqual(self.change('undo')[0], 200)
        seen = self.scene()
        self.assertEqual((seen['undo'], seen['redo']), (1, 1))
        changes = {'area': {'area': dataset(name='Mine')}, 'new_area': {'name': 'New'}, 'delete_area': {'id': 'd'},
                   'marker': {'marker': MARKER}, 'delete_marker': {'id': 'm_1'}, 'new_kind': {'label': 'Guck', 'icon': '🟢'},
                   'undo': {}, 'redo': {}}
        elsewhere = {
            'a dataset edited by hand': lambda: self.put('worlds/North/01.json', dataset(notes='by hand')),
            'a marker saved by another page': lambda: self.assertEqual(self.change('marker', marker={**MARKER, 'label': 'Theirs'})[0], 200),
            'an area saved by another page': lambda: self.assertEqual(self.change('area', area=dataset(name='Theirs'))[0], 200),
        }
        for what, happen in elsewhere.items():
            base = self.scene()['revision']
            happen()
            after = tree(self.root)
            for op, payload in changes.items():
                for stale in ({'base': base}, {'base': seen['revision']}, {'base': None}, {}, {'base': self.scene()['etag']}):
                    code, reply = self.post('/api/change', {'world': 'North', 'op': op, **payload, **stale})
                    self.assertEqual((code, reply.keys()), (409, {'error'}), (what, op, stale))
            self.assertEqual(tree(self.root), after, what)
        self.assertEqual(self.change('marker', marker=MARKER)[0], 200)  # a page that looked again may save

    def test_racing_pages_cannot_both_save(self):
        racers = 12
        base = self.scene()['revision']
        start = threading.Barrier(racers)

        def race(n):
            start.wait(10)
            return self.post('/api/change', {'world': ('North', 'north', 'NORTH')[n % 3], 'base': base, 'op': 'area',
                                             'area': dataset(name=f'writer {n}')})

        with ThreadPoolExecutor(racers) as pool:
            answers = list(pool.map(race, range(racers)))
        self.assertEqual(sorted(code for code, _ in answers), [200] + [409] * (racers - 1))
        [winner] = [n for n, (code, _) in enumerate(answers) if code == 200]
        self.assertEqual(self.scene()['areas'], [dataset(name=f'writer {winner}')])
        self.assertEqual(sorted(tree(self.root)), ['North/01.json', 'South/markers.json'])

    def test_a_document_keeps_every_field_it_was_sent_with(self):
        code, reply = self.change('area', area=RESERVED)
        self.assertEqual((code, reply['scene']['areas']), (200, [RESERVED]))
        self.assertEqual((self.root / 'North' / '01.json').read_text(encoding='utf-8'), json.dumps(RESERVED, ensure_ascii=False, indent=2) + '\n')
        marker = {**MARKER, 'file': 'kinds.json', 'deleted': True, 'world': 'South', 'base': 'x', 'op': 'undo'}
        self.assertEqual(self.change('marker', marker=marker)[1]['scene']['markers'], [marker])
        self.assertEqual(sorted(tree(self.root)), ['North/01.json', 'North/markers.json', 'South/markers.json'])
        self.assertEqual(self.scene('South')['markers'], [MARKER])

    def test_invalid_changes_are_refused_and_change_nothing(self):
        base = self.scene()['revision']
        before = tree(self.root)
        code, reply = self.post('/api/change', {'world': 'Gone', 'base': base, 'op': 'marker', 'marker': MARKER})
        self.assertEqual((code, reply), (404, {'error': 'No such world: Gone'}))
        bad = [[], None, 5, 'North', [{'world': 'North'}], {}, {'base': base, 'op': 'undo'},
               *({'world': 'North', 'base': base, 'op': op} for op in ('drop', '', None, 5, ['area'], 'create', 'rename', 'delete', 'markers')),
               *({'world': 'North', 'base': base, 'op': 'area', **payload} for payload in (
                   {}, {'area': None}, {'area': []}, {'area': dataset(id='nobody')}, {'area': dataset(id='../South/markers')},
                   {'area': dataset(name='')}, {'area': dataset(islands='text')}, {'area': dataset(islands=[{'id': 'i'}])},
                   {'area': dataset(islands=[{**DRAWN_ISLAND, 'biome': 'lava'}])}, {'area': dataset(islands=[{**DRAWN_ISLAND, 'regions': ['text']}])},
                   {'area': dataset(origin=[0, 1e999])}, {'id': 'd', 'deleted': True}, {'file': '01.json', 'area': {'id': 'd', 'deleted': True}})),
               *({'world': 'North', 'base': base, 'op': 'new_area', **payload} for payload in ({}, {'name': ''}, {'name': 'x' * 121}, {'name': 5})),
               *({'world': 'North', 'base': base, 'op': 'delete_area', **payload} for payload in ({}, {'id': '01.json'}, {'id': '../South'}, {'id': ['d']})),
               *({'world': 'North', 'base': base, 'op': 'marker', **payload} for payload in ({}, {'markers': [MARKER]}, {'marker': [MARKER]}, {'marker': {**MARKER, 'kind': 'Not A Kind'}})),
               *({'world': 'North', 'base': base, 'op': 'new_kind', **payload} for payload in ({}, {'label': 'Amber'}, {'label': 'Amber', 'icon': 'x' * 9})),
               {'world': 'North', 'base': base, 'op': 'undo'}, {'world': 'North', 'base': base, 'op': 'redo'}]
        for body in bad:
            code, reply = self.post('/api/change', body)
            self.assertEqual((code, reply.keys()), (400, {'error'}), body)
            self.assertTrue(reply['error'], body)
        self.assertEqual((tree(self.root), self.scene()['revision']), (before, base))

    def test_a_refusal_names_the_file_at_fault(self):
        self.put('worlds/North/zz.json', dataset(bounds=[0, 0, 0, 0]))
        base = self.server.worlds.get('North').stamp()[0]
        before = tree(self.root)
        for op, payload in (('marker', {'marker': MARKER}), ('delete_marker', {'id': 'm_1'}), ('new_area', {'name': 'New'}),
                            ('area', {'area': dataset()}), ('undo', {})):
            code, reply = self.post('/api/change', {'world': 'North', 'base': base, 'op': op, **payload})
            self.assertEqual(code, 400, op)
            self.assertRegex(reply['error'], r'^zz\.json: bounds', op)
        self.assertEqual(tree(self.root), before)

    def test_post_rejects_requests_that_are_not_the_page_s_own(self):
        good = json.dumps({'world': 'North', 'base': self.scene()['revision'], 'op': 'marker', 'marker': MARKER}).encode()
        create = json.dumps({'op': 'create', 'name': 'East'}).encode()
        language = json.dumps({'language': 'ru'}).encode()
        before = tree(self.root)
        cases = [
            ('origin', {'Origin': 'http://evil.example'}),
            ('origin', {'Origin': 'http://127.0.0.1:1'}),
            ('origin', {'Origin': 'null'}),
            ('origin', {'Origin': f'https://127.0.0.1:{self.server.server_port}'}),
            ('origin', {'Host': 'evil.example'}),
            ('origin', {'Host': f'evil.example:{self.server.server_port}'}),
            ('origin', {'Sec_Fetch_Site': 'cross-site'}),
            ('origin', {'Sec_Fetch_Site': 'same-site'}),
            ('origin', {'Sec_Fetch_Site': 'Same-Origin'}),
            ('JSON required', {'Content_Type': 'text/plain'}),
            ('JSON required', {'Content_Type': 'application/x-www-form-urlencoded'}),
            ('JSON required', {'Content_Type': 'multipart/form-data'}),
        ]
        for path, body in (('/api/change', good), ('/api/worlds', create), ('/api/settings', language)):
            for message, headers in cases:
                code, _, text = self.request('POST', path, body, **{'Content_Type': 'application/json', **headers})
                self.assertEqual(code, 400, (path, headers))
                self.assertIn(message, json.loads(text)['error'], (path, headers))
            code, _, text = self.request('POST', path, body)
            self.assertEqual((code, json.loads(text)['error']), (400, 'JSON required'), path)
        sizes = [(b'', {}), (None, {}), (None, {'Content_Length': '8000001'}), (None, {'Content_Length': 'abc'}),
                 (None, {'Content_Length': '-5'}), (None, {'Content_Length': '1.5'})]
        for body, headers in sizes:
            code, _, text = self.request('POST', '/api/change', body, Content_Type='application/json', **headers)
            self.assertEqual((code, json.loads(text)['error']), (400, 'Invalid request size'), headers)
        for message, body in (('Expecting', b'{broken'), ('utf-8', b'\xff\xfe'), ('Expecting', b' '), ('not JSON compliant', b'{"world": NaN}'),
                              ('not JSON compliant', b'[1e999]'), ('surrogates', b'{"world": "\\ud800"}'), ('Nested too deep', b'[' * 100000)):
            code, _, text = self.request('POST', '/api/change', body, Content_Type='application/json')
            self.assertEqual(code, 400, body)
            self.assertIn(message, json.loads(text)['error'])
        self.assertEqual((tree(self.root), sorted(p.name for p in self.root.iterdir())), (before, ['North', 'South']))

    def test_disk_errors_are_reported_and_leave_the_world_as_it_was(self):
        before = tree(self.root)
        with mock.patch('atlas.world.write_bytes', side_effect=OSError('disk full')):
            for op, payload in (('area', {'area': dataset(name='Lost')}), ('new_area', {'name': 'Lost'})):
                self.assertEqual(self.change(op, **payload), (500, {'error': 'disk full'}), op)
        with mock.patch('atlas.storage.os.replace', side_effect=OSError('busy')):
            self.assertEqual(self.change('marker', marker=MARKER), (500, {'error': 'busy'}))
        self.assertEqual(tree(self.root), before)
        scene = self.scene()
        self.assertEqual((scene['undo'], scene['redo'], scene['areas']), (0, 0, [dataset()]))
        self.assertEqual(self.change('marker', marker=MARKER)[0], 200)


class Round2Test(ServerCase):
    def test_the_reply_shows_the_world_as_its_change_left_it(self):
        original, interleaved = World.change, []

        def change_then_another(world, base, op, payload):
            answer = original(world, base, op, payload)
            interleaved.append(original(world, world.stamp()[0], 'new_area', {'name': 'Interleaved'}))
            return answer

        with mock.patch.object(World, 'change', change_then_another):
            code, reply = self.change('area', area=dataset(name='Mine'))
        self.assertEqual((code, len(interleaved)), (200, 1))
        shown, now = reply['scene'], self.scene()
        self.assertEqual((shown['areas'], shown['undo'], shown['redo']), ([dataset(name='Mine')], 1, 0))
        self.assertEqual(([a['name'] for a in now['areas']], now['undo']), (['Mine', 'Interleaved'], 2))
        self.assertNotEqual(shown['revision'], now['revision'])
        self.assertEqual(self.request('GET', '/api/scene?world=North', If_None_Match=shown['etag'])[0], 200)
        self.assertEqual(self.request('GET', '/api/scene?world=North', If_None_Match=now['etag'])[0], 304)

    def test_unexpected_faults_still_get_an_answer(self):
        base = self.scene()['revision']
        with mock.patch.object(self.server, 'handle_error'), mock.patch('atlas.server.scene', side_effect=RuntimeError('boom')):
            answers = [self.request('GET', '/api/scene?world=North'), self.request('GET', '/'),
                       self.request('POST', '/api/change', json.dumps({'world': 'North', 'base': base, 'op': 'new_area', 'name': 'New'}).encode(),
                                    Content_Type='application/json')]
        for number, (code, headers, text) in enumerate(answers):
            self.assertEqual((code, json.loads(text)), (500, {'error': 'Internal error: RuntimeError: boom'}), number)
            self.assertEqual((headers['Content-Type'], headers['Cache-Control']), ('application/json; charset=utf-8', 'no-store'), number)

    def test_requests_from_other_sites_are_refused_and_leave_no_trace(self):
        shutil.rmtree(self.root)
        for site in ('cross-site', 'same-site', 'Same-Origin', ''):
            for path in ('/', '/?world=North', '/api/scene?world=North'):
                code, headers, text = self.request('GET', path, Sec_Fetch_Site=site)
                self.assertEqual((code, json.loads(text)), (403, {'error': 'This address is not the atlas'}), (site, path))
            self.assertFalse(self.root.exists(), site)
        for site in ('none', 'same-origin'):
            self.assertEqual(self.request('GET', '/', Sec_Fetch_Site=site)[0], 200, site)
        self.assertEqual(self.post('/api/worlds', {'op': 'create', 'name': 'Other'}, Sec_Fetch_Site='same-origin')[0], 200)
        before = tree(self.root)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['My world', 'Other'])
        for site in ('cross-site', 'same-site'):
            self.assertEqual(self.request('GET', '/?world=Other', Sec_Fetch_Site=site)[0], 403, site)
            for path, body in (('/api/worlds', {'op': 'create', 'name': 'East'}), ('/api/worlds', {'op': 'delete', 'name': 'Other'}),
                               ('/api/change', {'world': 'Other', 'base': self.scene('Other')['revision'], 'op': 'new_area', 'name': 'New'}),
                               ('/api/settings', {'language': 'ru'})):
                code, reply = self.post(path, body, Sec_Fetch_Site=site)
                self.assertEqual((code, reply), (400, {'error': 'Request origin not allowed'}), (site, path))
        self.assertEqual(tree(self.root), before)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['My world', 'Other'])

    def test_the_world_is_remembered_only_once_its_page_was_built(self):
        with mock.patch.object(self.server, 'handle_error'), mock.patch('atlas.server.build_page', side_effect=RuntimeError('boom')):
            self.assertEqual(self.request('GET', '/?world=South')[0], 500)
        self.assertFalse((self.root / '.settings.json').exists())
        self.assertEqual(self.shown_by_page('/')['scene']['world'], 'North')
        self.assertEqual(self.shown_by_page('/?world=South')['scene']['world'], 'South')
        self.assertEqual(self.shown_by_page('/')['scene']['world'], 'South')

    def test_a_world_whose_files_cannot_be_read_still_gets_its_page(self):
        denied = PermissionError(13, 'Permission denied', str(self.root / 'North' / '01.json'))
        with mock.patch.object(World, 'read', side_effect=denied):
            code, headers, text = self.request('GET', '/api/scene?world=North')
            on_page = self.shown_by_page('/?world=North')['scene']
        shown = json.loads(text)
        self.assertEqual((code, shown.keys(), shown['error']), (200, {'world', 'worlds', 'etag', 'error'}, 'Permission denied: 01.json'))
        self.assertEqual(on_page, shown)
        self.assertNotIn(str(self.tmp.name), text)

    def test_a_world_that_cannot_even_be_looked_at_still_gets_its_page(self):
        denied = PermissionError(13, 'Permission denied', str(self.root / 'North'))
        with mock.patch.object(World, '_files', side_effect=denied):
            code, _, text = self.request('GET', '/api/scene?world=North')
            again = self.request('GET', '/api/scene?world=North', If_None_Match=json.loads(text)['etag'])[0]
            on_page = self.shown_by_page('/?world=North')['scene']
        shown = json.loads(text)
        self.assertEqual((code, shown['error'], again), (200, 'Permission denied: North', 304))
        self.assertEqual(on_page, shown)
        self.assertNotIn(str(self.tmp.name), text)

    def test_a_lock_that_cannot_be_taken_is_a_server_error_that_names_no_path(self):
        (self.root / 'North' / LOCK_FILE).mkdir()
        before = tree(self.root)
        for op, payload in (('area', {'area': dataset(name='Lost')}), ('marker', {'marker': MARKER}), ('new_area', {'name': 'Lost'})):
            code, _, text = self.request('POST', '/api/change', json.dumps({'world': 'North', 'base': self.scene()['revision'], 'op': op, **payload}).encode(),
                                         Content_Type='application/json')
            self.assertEqual(code, 500, op)
            self.assertRegex(json.loads(text)['error'], r'^[^/\\]+: \.lock$', op)
            self.assertNotIn(self.tmp.name, text, op)
        self.assertEqual((tree(self.root), self.scene()['areas']), (before, [dataset()]))

    def test_a_file_too_large_to_be_a_document_shows_as_the_reason(self):
        self.put('worlds/North/big.json', b' ' * MAX_FILE + b'{}')
        base = self.server.worlds.get('North').stamp()[0]
        self.assertEqual(self.scene()['error'], f'big.json: Larger than {MAX_FILE} bytes')
        code, reply = self.post('/api/change', {'world': 'North', 'base': base, 'op': 'new_area', 'name': 'New'})
        self.assertEqual((code, reply), (400, {'error': f'big.json: Larger than {MAX_FILE} bytes'}))
        (self.root / 'North' / 'big.json').unlink()
        self.assertEqual(self.scene()['areas'], [dataset()])

    def test_names_with_digits_of_other_scripts_work_end_to_end(self):
        self.assertEqual(self.post('/api/worlds', {'op': 'create', 'name': 'Run 1²'}), (200, {'world': 'Run 1²'}))
        self.put('worlds/Run 1²/1²3.json', dataset(id='superscript'))
        self.put('worlds/Run 1²/2.json', dataset(id='plain'))
        self.assertEqual(sorted(a['id'] for a in self.scene('Run 1²')['areas']), ['plain', 'superscript'])
        code, reply = self.change('new_area', world='Run 1²', name='New')
        self.assertEqual((code, reply['area'], len(reply['scene']['areas'])), (200, 'area_1', 3))
        self.assertEqual(self.shown_by_page('/?world=' + quote('Run 1²'))['scene']['world'], 'Run 1²')
        self.assertEqual(self.post('/api/worlds', {'op': 'rename', 'name': 'run 1²', 'to': 'Run 2³'}), (200, {'world': 'Run 2³'}))
        self.assertEqual(self.scene('Run 2³')['worlds'], ['North', 'Run 2³', 'South'])


RU = 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7'


class LanguageTest(ServerCase):
    def page(self, path='/', **headers):
        code, _, text = self.request('GET', path, **headers)
        self.assertEqual(code, 200, text[:200])
        return text, page_config(text)

    def settings(self, language, **headers):
        return self.post('/api/settings', {'language': language}, **headers)

    def test_the_page_speaks_the_language_the_browser_asks_for(self):
        ru = words('ru')
        for accept, language in ((RU, 'ru'), ('ru', 'ru'), ('de, ru;q=0.5', 'ru'), ('de, fr', 'en'), ('en-GB, ru', 'en'), ('', 'en'), (None, 'en')):
            text, config = self.page(**({} if accept is None else {'Accept_Language': accept}))
            said = words(language)
            self.assertIn(f'<html lang="{language}" data-theme="light">', text, accept)
            self.assertIn(f'<button id="fit">{said["tools.fit"]}</button>', text, accept)
            self.assertIn(f'<span>{said["biome.meadows"]}</span>', config['scene']['legend'], accept)
            self.assertEqual((config['language'], config['texts']), (language, said), accept)
        self.assertNotEqual(ru['tools.fit'], words('en')['tools.fit'])
        scene = self.get('/api/scene?world=North', Accept_Language=RU)[1]
        self.assertIn(f'<span>{ru["biome.meadows"]}</span>', scene['legend'])
        self.assertFalse((self.root / '.settings.json').exists())  # what the browser asks for is not noted

    def test_the_first_world_is_named_in_the_language_of_the_first_page(self):
        for accept, name in ((RU, words('ru')['world.first']), ('en', 'My world')):
            shutil.rmtree(self.root)
            self.assertEqual(self.page(Accept_Language=accept)[1]['scene']['world'], name, accept)
            self.assertEqual([p.name for p in self.root.iterdir()], [name], accept)
        self.assertNotEqual(words('ru')['world.first'], 'My world')

    def test_errors_are_said_in_the_language_asked_for(self):
        def said(problem):
            self.assertNotEqual(say(problem, 'ru'), str(problem))
            return {'error': say(problem, 'ru')}

        base = self.scene()['revision']
        self.assertEqual(self.change('new_area', name='New')[0], 200)
        stale = {'world': 'North', 'base': base, 'op': 'new_area', 'name': 'Late'}
        self.assertEqual(self.post('/api/change', stale, Accept_Language=RU), (409, said(Conflict())))
        self.assertEqual(self.post('/api/change', {**stale, 'world': 'Gone'}, Accept_Language=RU), (404, said(NotFound('Gone'))))
        self.assertEqual(self.post('/api/worlds', {'op': 'create', 'name': '../x'}, Accept_Language=RU), (400, said(Problem('error.world_name'))))
        self.assertEqual(self.post('/api/worlds', {'op': 'create', 'name': 'north'}, Accept_Language=RU),
                         (400, said(Problem('error.world_exists', name='north'))))
        self.assertEqual(self.post('/api/change', {'world': 'North'}, Accept_Language=RU, Content_Type='text/plain'), (400, said(Problem('error.json'))))
        self.assertEqual(self.get('/nowhere', Accept_Language=RU), (404, said(Problem('error.no_page'))))
        self.assertEqual(self.get('/', Accept_Language=RU, Sec_Fetch_Site='cross-site'), (403, said(Problem('error.not_here'))))
        self.assertEqual(self.post('/api/change', stale), (409, {'error': str(Conflict())}))
        with mock.patch.object(self.server, 'handle_error'), mock.patch('atlas.server.scene', side_effect=RuntimeError('boom')):
            self.assertEqual(self.get('/api/scene?world=North', Accept_Language=RU),
                             (500, said(Problem('error.internal', reason='RuntimeError: boom'))))
        self.put('worlds/North/02.json', dataset(id='second', bounds=[0, 0, 0, 0]))
        expected = say(Problem('error.in_file', file='02.json', reason=Problem('error.bounds')), 'ru')
        self.assertEqual(self.get('/api/scene?world=North', Accept_Language=RU)[1]['error'], expected)
        self.assertEqual(self.page(Accept_Language=RU)[1]['scene']['error'], expected)

    def test_the_language_chosen_is_kept_and_outweighs_the_browser(self):
        self.assertEqual(self.page('/?world=South')[1]['scene']['world'], 'South')
        self.assertEqual(self.settings('ru', Accept_Language='en'), (200, {}))
        self.assertEqual(json.loads((self.root / '.settings.json').read_text(encoding='utf-8')), {'world': 'South', 'language': 'ru'})
        for headers in ({}, {'Accept_Language': 'en'}, {'Accept_Language': RU}):
            text, config = self.page(**headers)
            self.assertEqual((config['language'], config['scene']['world']), ('ru', 'South'), headers)
            self.assertIn('<html lang="ru" data-theme="light">', text)
        self.assertEqual(self.settings('xx'), (400, {'error': say(Problem('error.language', value="'xx'"), 'ru')}))
        self.assertEqual(self.settings('en', Accept_Language=RU), (200, {}))
        self.assertEqual(self.page(Accept_Language=RU)[1]['language'], 'en')
        with AtlasServer(0, self.root) as restarted:
            self.assertEqual(restarted.worlds.settings(), {'world': 'South', 'language': 'en'})

    def test_the_theme_chosen_is_kept_for_every_page_and_an_unknown_one_is_refused(self):
        self.assertEqual(self.post('/api/settings', {'theme': 'dark'}), (200, {}))
        text, config = self.page()
        self.assertIn('data-theme="dark"', text)
        self.assertIn(':root[data-theme="parchment"]', text)  # every theme is in the page, to switch to at once
        self.assertEqual((config['theme'], list(config['themes'])), ('dark', ['light', 'dark', 'parchment']))
        before = tree(self.root)
        for bad in ('nope', None, 5):
            code, reply = self.post('/api/settings', {'theme': bad})
            self.assertEqual((code, reply.keys()), (400, {'error'}), bad)
        self.assertEqual(tree(self.root), before)
        self.assertEqual(self.post('/api/settings', {'theme': 'light', 'language': 'ru'}), (200, {}))
        self.assertEqual(self.page()[1]['theme'], 'light')

    def test_a_language_there_is_no_dictionary_of_is_refused_and_changes_nothing(self):
        self.assertEqual(self.settings('ru')[0], 200)
        before = tree(self.root)
        for body in ({'language': 'xx'}, {'language': 'RU'}, {'language': 'ru-RU'}, {'language': ''}, {'language': None},
                     {'language': 5}, {'language': []}, {'language': ['ru']}, {'language': {'ru': 1}}, {}, [], None, 'ru'):
            code, reply = self.post('/api/settings', body)
            self.assertEqual((code, reply.keys()), (400, {'error'}), body)
        self.assertEqual(tree(self.root), before)
        self.assertEqual(self.page(Accept_Language='en')[1]['language'], 'ru')

    def test_a_language_note_that_is_not_text_is_as_if_there_were_none(self):
        for damaged in ({'language': ['ru']}, {'language': {'ru': 1}}, {'language': 5}):
            self.put('worlds/.settings.json', damaged)
            self.assertEqual(self.page(Accept_Language=RU)[1]['language'], 'ru', damaged)
            self.assertEqual(self.request('GET', '/api/scene?world=North', Accept_Language='en')[0], 200, damaged)
            self.assertEqual(self.settings('en'), (200, {}), damaged)  # and the page can still put it right

    def test_a_scene_seen_in_one_language_is_news_in_another(self):
        def answer(etag, **headers):
            return self.request('GET', '/api/scene?world=North', If_None_Match=etag, **headers)[0]

        english, russian = self.scene()['etag'], self.get('/api/scene?world=North', Accept_Language=RU)[1]['etag']
        self.assertNotEqual(english, russian)
        self.assertEqual((answer(english), answer(english, Accept_Language=RU)), (304, 200))
        self.assertEqual((answer(russian, Accept_Language=RU), answer(russian)), (304, 200))
        self.assertEqual(self.settings('ru')[0], 200)
        self.assertEqual((answer(english), answer(russian)), (200, 304))
        self.put('worlds/North/01.json', '{broken')
        broken = {language: self.get('/api/scene?world=North', Accept_Language=language)[1]['etag'] for language in ('en', RU)}
        self.assertEqual(broken['en'], broken[RU])  # the language chosen outweighs the header here too
        self.assertEqual(answer(broken[RU], Accept_Language='en'), 304)


class WorldsApiTest(ServerCase):
    def worlds(self, op, name, **more):
        return self.post('/api/worlds', {'op': op, 'name': name, **more})

    def test_create_rename_and_delete_name_the_world_to_show_next(self):
        north = tree(self.root / 'North')
        self.assertEqual(self.worlds('create', 'Мир (2)'), (200, {'world': 'Мир (2)'}))
        self.assertEqual(self.scene('Мир (2)')['worlds'], ['North', 'South', 'Мир (2)'])
        self.assertEqual(self.scene('Мир (2)')['areas'], [])
        self.assertEqual(self.worlds('rename', 'north', to='Far North'), (200, {'world': 'Far North'}))
        self.assertEqual((self.scene('Far North')['areas'], tree(self.root / 'Far North')), ([dataset()], north))
        self.assertEqual(self.get('/api/scene?world=North')[0], 404)
        self.assertEqual(self.shown_by_page('/?world=South')['scene']['world'], 'South')
        self.assertEqual(self.worlds('delete', 'Far North'), (200, {'world': 'South'}))  # the one shown last
        self.assertEqual(self.worlds('delete', 'south'), (200, {'world': 'Мир (2)'}))
        self.assertEqual(self.scene('Мир (2)')['worlds'], ['Мир (2)'])
        trashed = sorted(tree(self.root / '.deleted').items())
        self.assertEqual([re.sub(r' \d{4}-\d\d-\d\d \d{6}/', '/', name) for name, _ in trashed], ['Far North/01.json', 'South/markers.json'])
        self.assertEqual(trashed[0][1], north['01.json'])
        self.assertEqual(self.shown_by_page('/')['scene']['world'], 'Мир (2)')

    def test_requests_that_cannot_be_done_are_refused_and_change_nothing(self):
        before = tree(self.root)
        cases = [
            (400, {'op': 'create', 'name': 'North'}), (400, {'op': 'create', 'name': 'north'}),
            (400, {'op': 'rename', 'name': 'North', 'to': 'South'}), (400, {'op': 'rename', 'name': 'North', 'to': 'SOUTH'}),
            (400, {'op': 'rename', 'name': 'North'}), (404, {'op': 'rename', 'name': 'Gone', 'to': 'East'}),
            (404, {'op': 'delete', 'name': 'Gone'}),
            (400, {'op': 'create'}), (400, {'name': 'East'}), (400, {}), (400, []), (400, None), (400, 'create'),
            *((400, {'op': op, 'name': 'North', 'to': 'East'}) for op in ('drop', '', None, 5, ['create'], 'CREATE', 'undo', 'area')),
        ]
        for expected, body in cases:
            code, reply = self.post('/api/worlds', body)
            self.assertEqual((code, reply.keys()), (expected, {'error'}), body)
        self.assertEqual((tree(self.root), sorted(p.name for p in self.root.iterdir())), (before, ['North', 'South']))
        self.assertEqual(self.worlds('delete', 'South')[0], 200)
        code, reply = self.worlds('delete', 'North')
        self.assertEqual((code, reply), (400, {'error': 'The last world cannot be deleted'}))
        self.assertEqual(self.scene()['areas'], [dataset()])

    def test_no_name_in_a_request_reaches_outside_a_world(self):
        self.put('worlds/.deleted/Old 2020-01-01 000000/01.json', dataset(id='old'))
        self.put('worlds/.hidden/01.json', dataset(id='hidden'))
        base = self.scene()['revision']
        before = tree(self.tmp)
        folders = sorted(p.name for p in self.root.iterdir())
        for bad in BAD_WORLD_NAMES:
            requests = [
                ('/api/worlds', {'op': 'create', 'name': bad}),
                ('/api/worlds', {'op': 'rename', 'name': 'North', 'to': bad}),
                ('/api/worlds', {'op': 'rename', 'name': bad, 'to': 'East'}),
                ('/api/worlds', {'op': 'delete', 'name': bad}),
                ('/api/change', {'world': bad, 'base': base, 'op': 'new_area', 'name': 'New'}),
                ('/api/change', {'world': bad, 'base': base, 'op': 'marker', 'marker': MARKER}),
                ('/api/change', {'world': bad, 'base': base, 'op': 'delete_area', 'id': 'd'}),
            ]
            for path, body in requests:
                code, reply = self.post(path, body)
                self.assertEqual((code, reply.keys()), (400, {'error'}), body)
            if isinstance(bad, str) and bad:
                code, reply = self.get('/api/scene?world=' + quote(bad, safe=''))
                self.assertEqual((code, reply.keys()), (400, {'error'}), bad)
        # Fields that would be paths if the atlas took file names from a page.
        for op, payload in (('new_area', {'name': '../../escape', 'file': '../../escape.json', 'id': '../escape'}),
                            ('new_area', {'name': 'Markers.json', 'file': 'Markers.json'}),
                            ('new_kind', {'label': '../escape', 'icon': '..', 'kind': '../escape', 'file': 'KINDS.json'})):
            self.assertEqual(self.change(op, **payload)[0], 200, payload)
        for op, payload in (('area', {'area': dataset(id='../South/markers')}), ('area', {'area': dataset(id='Markers')}),
                            ('area', {'area': dataset(id='area_9', file='01.json')}), ('delete_area', {'id': 'markers'}),
                            ('delete_area', {'id': 'Markers.json'}), ('delete_area', {'id': '../South/markers.json'}),
                            ('delete_area', {'id': '..'}), ('delete_area', {'id': 'area_1.json'})):
            self.assertEqual(self.change(op, **payload)[0], 400, payload)
        self.assertEqual(tree(self.tmp), {**before, **{f'worlds/North/{name}': data for name, data in tree(self.root / 'North').items()}})
        self.assertEqual(sorted(tree(self.root / 'North')), ['01.json', 'area_1.json', 'area_2.json', 'kinds.json'])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), folders)
        self.assertEqual(self.scene()['worlds'], ['North', 'South'])


class ServeTest(TempDirCase):
    def run_serve(self, **kwargs):
        output = io.StringIO()
        with mock.patch.object(AtlasServer, 'serve_forever', side_effect=KeyboardInterrupt), \
                mock.patch.object(server_module.threading, 'Timer') as timer, \
                mock.patch.object(server_module.webbrowser, 'open') as open_browser, \
                contextlib.redirect_stdout(output):
            serve(self.tmp, **kwargs)  # Ctrl+C exits cleanly
            if timer.called:
                timer.call_args[0][1]()  # what the timer would run
            url = re.search(r'http://127\.0\.0\.1:\d+/\S*', output.getvalue())[0]
            return timer, open_browser, url

    def test_opens_browser_after_start(self):
        timer, open_browser, url = self.run_serve()
        timer.return_value.start.assert_called_once()
        open_browser.assert_called_once_with(url)
        self.assertRegex(url, r'^http://127\.0\.0\.1:\d+/$')

    def test_opens_the_world_it_was_asked_for(self):
        _, open_browser, url = self.run_serve(world='Мир & (2)')
        self.assertRegex(url, r'^http://127\.0\.0\.1:\d+/\?world=%D0%9C%D0%B8%D1%80%20%26%20%282%29$')
        open_browser.assert_called_once_with(url)

    def test_no_browser_and_fixed_port(self):
        with AtlasServer(0, self.tmp) as probe:
            port = probe.server_port
        timer, open_browser, url = self.run_serve(port=port, open_browser=False)
        timer.assert_not_called()
        open_browser.assert_not_called()
        self.assertEqual(url, f'http://127.0.0.1:{port}/')

    def test_own_window_decides_how_long_the_server_lives(self):
        root, seen = self.tmp / 'new' / 'worlds', []
        self.put('new/worlds/South/markers.json', markers_doc(MARKER))
        self.put('new/worlds/North/01.json', dataset())

        def window(url):
            with urllib.request.urlopen(url, timeout=5) as response:
                seen.append((url, response.status, page_config(response.read().decode('utf-8'))['scene']['world']))
            return 'closed'

        with mock.patch.object(server_module.webbrowser, 'open') as open_browser, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(serve(root, window=window, world='South'), 'closed')  # returns once the window is closed
            with self.assertRaises(RuntimeError):
                serve(root, window=mock.Mock(side_effect=RuntimeError('no window')))
        (url, status, world), = seen
        self.assertEqual((status, world), (200, 'South'))
        open_browser.assert_not_called()
        with self.assertRaises(OSError):
            urllib.request.urlopen(url, timeout=5)  # the server is gone

    def test_the_first_page_of_an_empty_folder_shows_a_new_world(self):
        root, seen = self.tmp / 'new' / 'worlds', []

        def window(url):
            with urllib.request.urlopen(url, timeout=5) as response:
                seen.append(page_config(response.read().decode('utf-8'))['scene'])

        with contextlib.redirect_stdout(io.StringIO()):
            serve(root, window=window)
        self.assertEqual([(shown['world'], shown['worlds'], shown['areas']) for shown in seen], [('My world', ['My world'], [])])
        self.assertEqual([p.name for p in root.iterdir()], ['My world'])
