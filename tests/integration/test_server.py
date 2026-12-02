"""The server over real HTTP."""
import contextlib
import http.client
import io
import json
import re
import threading
import urllib.request
from unittest import mock

from atlas import server as server_module
from atlas.datasets import load_datasets
from atlas.markers import MARKER_FILE, read_markers
from atlas.server import AtlasServer, serve
from tests.helpers import AREA_FILE, DRAWN_ISLAND, MARKER, TempDirCase, dataset, drawing, markers_doc, page_config


class ServerTest(TempDirCase):
    def setUp(self):
        super().setUp()
        self.put('01.json', dataset())
        self.server = AtlasServer(0, self.tmp)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def request(self, method, path, body=None, **headers):
        """Raw request with exactly the given headers. Returns (status, headers, text)."""
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        self.addCleanup(connection.close)
        connection.putrequest(method, path, skip_host='Host' in headers)
        if body is not None:
            headers.setdefault('Content-Length', str(len(body)))
        for name, value in headers.items():
            connection.putheader(name.replace('_', '-'), value)
        connection.endheaders(body)
        response = connection.getresponse()
        return response.status, response.headers, response.read().decode('utf-8')

    def post(self, payload, path='/api/markers', **headers):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode('utf-8')
        headers.setdefault('Content_Type', 'application/json')
        code, _, text = self.request('POST', path, body, **headers)
        reply = json.loads(text) if text.startswith('{') else text
        if code == 200:
            self.state = reply.pop('state')  # the fingerprint of the world after the save
        return code, reply

    def test_origin_is_loopback(self):
        self.assertEqual(self.server.origin, f'http://127.0.0.1:{self.server.server_port}')
        self.assertEqual(self.server.server_address[0], '127.0.0.1')

    def test_answers_only_under_its_own_name(self):
        self.assertEqual(self.request('GET', '/', Host='evil.example')[0], 403)
        self.assertEqual(self.request('GET', '/', Host=f'localhost:{self.server.server_port}')[0], 200)
        origin = f'http://localhost:{self.server.server_port}'
        self.assertEqual(self.post(markers_doc(MARKER), Origin=origin, Host=origin[7:]), (200, {'ok': True}))

    def test_get_page(self):
        self.put(MARKER_FILE, markers_doc(MARKER))
        for path in ('/', '/?v=1'):
            code, headers, text = self.request('GET', path)
            self.assertEqual(code, 200)
            self.assertEqual(headers['Content-Type'], 'text/html; charset=utf-8')
            self.assertEqual(headers['Cache-Control'], 'no-store')
            self.assertEqual(int(headers['Content-Length']), len(text.encode('utf-8')))
            config = page_config(text)
            self.assertTrue(config['live'])
            self.assertEqual(config['markers'], [MARKER])

    def test_get_rereads_data_on_every_request(self):
        self.assertIn('islands: 1', self.request('GET', '/')[2])
        self.put('02.json', dataset(id='second'))
        self.assertIn('islands: 2', self.request('GET', '/')[2])

    def test_get_unknown_path(self):
        self.assertEqual(self.request('GET', '/markers.json')[0], 404)
        self.assertEqual(self.request('GET', '/api/markers')[0], 404)

    def test_get_with_broken_data_shows_error_page(self):
        self.put('02.json', dataset(id='<b>', bounds=[0, 0, 0, 0]))
        code, _, text = self.request('GET', '/')
        self.assertEqual(code, 500)
        self.assertIn('Data error', text)
        self.assertIn('02.json: bounds', text)
        self.put('02.json', dataset(id='ok'))
        self.put(MARKER_FILE, '{broken')
        self.assertEqual(self.request('GET', '/')[0], 500)

    def test_post_saves_markers(self):
        self.assertEqual(self.post(markers_doc(MARKER)), (200, {'ok': True}))
        self.assertEqual(read_markers(self.tmp), markers_doc(MARKER))
        self.assertEqual(self.post(markers_doc(), Origin=self.server.origin), (200, {'ok': True}))
        self.assertEqual(read_markers(self.tmp), markers_doc())

    def test_post_saves_drawing(self):
        self.assertEqual(self.post(drawing(DRAWN_ISLAND), path='/api/drawing'), (200, {'ok': True}))
        self.assertEqual(load_datasets(self.tmp), [dataset(), drawing(DRAWN_ISLAND)])
        self.assertEqual(page_config(self.request('GET', '/')[2])['areas'][1]['islands'], [DRAWN_ISLAND])
        self.assertEqual(self.post({**dataset(), 'islands': [DRAWN_ISLAND]}, path='/api/drawing'), (200, {'ok': True}))
        self.assertEqual(load_datasets(self.tmp), [dataset(islands=[DRAWN_ISLAND]), drawing(DRAWN_ISLAND)])
        self.assertEqual(self.post({'id': 'area_1', 'deleted': True}, path='/api/drawing'), (200, {'ok': True}))
        self.assertFalse((self.tmp / AREA_FILE).exists())

    def test_page_and_saves_agree_on_the_state_of_the_world(self):
        def page_state():
            return page_config(self.request('GET', '/')[2])['state']

        before = page_state()
        self.post(markers_doc(MARKER))
        self.assertEqual((self.state, page_state()), (before, before))  # personal markers are not the map
        self.post(drawing(DRAWN_ISLAND), path='/api/drawing')
        self.assertNotEqual(self.state, before)
        self.assertEqual(page_state(), self.state)
        self.put('01.json', dataset(notes='edited by hand'))
        self.assertNotEqual(page_state(), self.state)

    def test_stale_page_is_told_to_reload(self):
        seen = page_config(self.request('GET', '/')[2])['state']
        self.put('01.json', dataset(notes='edited by hand'))
        code, reply = self.post({**dataset(name='old page'), 'state': seen}, path='/api/drawing')
        self.assertEqual(code, 400)
        self.assertIn('press Reload', reply['error'])
        self.assertEqual(load_datasets(self.tmp), [dataset(notes='edited by hand')])

    def test_deleted_area_returns_to_its_own_file(self):
        self.put('00_first.json', dataset(id='first'))
        first = page_config(self.request('GET', '/')[2])['areas'][0]
        self.assertEqual((first['id'], first['file']), ('first', '00_first.json'))
        self.post({'id': 'first', 'deleted': True}, path='/api/drawing')
        self.assertFalse((self.tmp / '00_first.json').exists())
        self.assertEqual(self.post(first, path='/api/drawing'), (200, {'ok': True}))
        self.assertEqual(load_datasets(self.tmp), [dataset(id='first'), dataset()])
        self.assertEqual(sorted(f.name for f in self.tmp.iterdir()), ['00_first.json', '01.json'])

    def test_post_rejects_bad_drawings(self):
        bad = [[], {}, drawing(DRAWN_ISLAND, id=''), drawing(DRAWN_ISLAND, name=''), drawing('text'), drawing({'id': 'i'}), drawing({**DRAWN_ISLAND, 'regions': ['text']}),
               drawing({**DRAWN_ISLAND, 'biome': 'lava'})]
        for doc in bad:
            self.assertEqual(self.post(doc, path='/api/drawing')[0], 400, doc)
        self.assertFalse((self.tmp / AREA_FILE).exists())

    def test_post_saves_kinds(self):
        kinds = {'custom_1': ['Amber', '🟡']}
        self.assertEqual(self.post({'schema_version': 1, 'kinds': kinds}, path='/api/kinds'), (200, {'ok': True}))
        self.assertEqual(page_config(self.request('GET', '/')[2])['customKinds'], kinds)
        self.assertEqual(self.post({'schema_version': 1, 'kinds': {'home': ['Base', '🏠']}}, path='/api/kinds')[0], 400)
        self.assertEqual(page_config(self.request('GET', '/')[2])['customKinds'], kinds)

    def test_post_unknown_path(self):
        self.assertEqual(self.post(markers_doc(), path='/')[0], 404)

    def test_post_rejects_bad_requests(self):
        good = json.dumps(markers_doc(MARKER)).encode()
        cases = [
            ('origin', good, {'Origin': 'http://evil.example'}),
            ('origin', good, {'Origin': 'http://127.0.0.1:1'}),
            ('origin', good, {'Host': 'evil.example'}),
            ('JSON required', good, {'Content_Type': 'text/plain'}),
            ('request size', b'', {}),
            ('request size', None, {'Content_Length': '9000000'}),
            ('invalid literal', None, {'Content_Length': 'abc'}),
            ('Expecting', b'{broken', {}),
            ('utf-8', b'\xff\xfe', {}),
            ('format', b'[]', {}),
            ('marker kind', json.dumps(markers_doc({**MARKER, 'kind': 'Not A Kind'})).encode(), {}),
        ]
        for message, body, headers in cases:
            headers.setdefault('Content_Type', 'application/json')
            code, _, text = self.request('POST', '/api/markers', body, **headers)
            self.assertEqual(code, 400, message)
            self.assertIn(message, json.loads(text)['error'])
        self.assertFalse((self.tmp / MARKER_FILE).exists())

    def test_post_refuses_to_overwrite_damaged_file(self):
        self.put(MARKER_FILE, '{broken')
        self.assertEqual(self.post(markers_doc(MARKER))[0], 400)
        self.assertEqual((self.tmp / MARKER_FILE).read_text(encoding='utf-8'), '{broken')

    def test_post_reports_disk_errors(self):
        with mock.patch.dict(server_module.WRITERS, {'/api/markers': mock.Mock(side_effect=OSError('disk full'))}):
            self.assertEqual(self.post(markers_doc(MARKER)), (500, {'error': 'disk full'}))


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
            url = re.search(r'http://127\.0\.0\.1:\d+/', output.getvalue())[0]
            return timer, open_browser, url

    def test_opens_browser_after_start(self):
        timer, open_browser, url = self.run_serve()
        timer.return_value.start.assert_called_once()
        open_browser.assert_called_once_with(url)

    def test_creates_the_world_folder(self):
        world = self.tmp / 'new' / 'world'
        with contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(AtlasServer, 'serve_forever', side_effect=KeyboardInterrupt):
            serve(world, open_browser=False)
        self.assertTrue(world.is_dir())

    def test_own_window_decides_how_long_the_server_lives(self):
        seen = []

        def window(url):
            with urllib.request.urlopen(url, timeout=5) as response:
                seen.append((url, response.status))

        with mock.patch.object(server_module.webbrowser, 'open') as open_browser, contextlib.redirect_stdout(io.StringIO()):
            serve(self.tmp / 'world', window=window)  # returns once the window is closed
            with self.assertRaises(RuntimeError):
                serve(self.tmp / 'world', window=mock.Mock(side_effect=RuntimeError('no window')))
        (url, status), = seen
        self.assertEqual(status, 200)
        open_browser.assert_not_called()
        with self.assertRaises(OSError):
            urllib.request.urlopen(url, timeout=5)  # the server is gone

    def test_no_browser_and_fixed_port(self):
        with AtlasServer(0, self.tmp) as probe:
            port = probe.server_port
        timer, _, url = self.run_serve(port=port, open_browser=False)
        timer.assert_not_called()
        self.assertEqual(url, f'http://127.0.0.1:{port}/')
