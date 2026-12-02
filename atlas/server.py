"""Local HTTP server: the atlas page and saving of markers and drawings."""
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .datasets import load_dataset_files, world_state
from .drawing import FILE_KEY, write_drawing
from .kinds import read_kinds, write_kinds
from .markers import read_markers, write_markers
from .page import build_page, error_page

HOST = '127.0.0.1'
MAX_BODY = 8_000_000
WRITERS = {'/api/markers': write_markers, '/api/drawing': write_drawing, '/api/kinds': write_kinds}


class AtlasServer(ThreadingHTTPServer):
    def __init__(self, port, data_dir):
        super().__init__((HOST, port), AtlasHandler)
        self.data_dir = data_dir

    @property
    def origin(self):
        return f'http://{HOST}:{self.server_port}'

    @property
    def origins(self):
        """The addresses this server may be opened at."""
        return {self.origin, f'http://localhost:{self.server_port}'}


class AtlasHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if not self._addressed_here():
            return self.send_error(403)
        if self.path.split('?')[0] != '/':
            return self.send_error(404)
        data_dir = self.server.data_dir
        try:
            # Data is reread on every request, so "Reload" picks up JSON edits.
            datasets = [{**dataset, FILE_KEY: file.name} for file, dataset in load_dataset_files(data_dir)]
            page = build_page(datasets, read_markers(data_dir)['markers'], read_kinds(data_dir),
                              live=True, state=world_state(data_dir))
            self._send(200, 'text/html', page)
        except (ValueError, OSError) as e:
            self._send(500, 'text/html', error_page(e))

    def do_POST(self):
        try:
            doc = self._read_json()  # before the path check too, so the body never stays unread
            writer = WRITERS.get(self.path)
            if not writer:
                return self.send_error(404)
            writer(self.server.data_dir, doc)
            self._send_json(200, {'ok': True, 'state': world_state(self.server.data_dir)})
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            self._send_json(400, {'error': str(e)})
        except OSError as e:
            self._send_json(500, {'error': str(e)})

    def _read_json(self):
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 < length <= MAX_BODY:
            raise ValueError('Invalid request size')
        # Read the body before the other checks: rejecting with an unread body resets the
        # connection, and the client sees a network error instead of the response.
        body = self.rfile.read(length)
        origin = self.headers.get('Origin')
        if not self._addressed_here() or (origin and origin not in self.server.origins):
            raise ValueError('Request origin not allowed')
        if self.headers.get_content_type() != 'application/json':
            raise ValueError('JSON required')
        return json.loads(body.decode('utf-8'))

    def _addressed_here(self):
        """A page that reached this server under another host name is not ours to answer."""
        return f"http://{self.headers.get('Host')}" in self.server.origins

    def _send_json(self, code, payload):
        self._send(code, 'application/json', json.dumps(payload, ensure_ascii=False))

    def _send(self, code, content_type, text):
        body = text.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', f'{content_type}; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(data_dir, port=0, open_browser=True, window=None):
    """window: a function that shows the url in a window and returns once it is closed.

    With it the atlas is an application: it lives exactly as long as that window.
    """
    data_dir.mkdir(parents=True, exist_ok=True)  # a new world starts as an empty folder
    with AtlasServer(port, data_dir) as server:
        url = server.origin + '/'
        print(f'Valheim atlas: {url}\nCtrl+C — stop', flush=True)
        if window:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                return window(url)
            finally:
                server.shutdown()
        if open_browser:
            threading.Timer(.3, lambda: webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
