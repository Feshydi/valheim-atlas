"""Local HTTP server: the atlas page, the scene of a world, and the changes made to worlds."""
import hashlib
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from .i18n import Problem, pick, say
from .page import build_page, scene
from . import theming
from .storage import MAX_FILE, parse
from .validation import field
from .world import Conflict, NotFound, Worlds

HOST = '127.0.0.1'
MAX_BODY = MAX_FILE
OWN_REQUESTS = (None, 'none', 'same-origin')  # Sec-Fetch-Site of what the atlas page, or its user, asks for


class AtlasServer(ThreadingHTTPServer):
    def __init__(self, port, root):
        super().__init__((HOST, port), AtlasHandler)
        self.worlds = Worlds(root)

    @property
    def origin(self):
        return f'http://{HOST}:{self.server_port}'

    @property
    def origins(self):
        """The addresses this server may be opened at."""
        return {self.origin, f'http://localhost:{self.server_port}'}

    def etag(self, world, language, stamp=None):
        """Changes whenever a page showing the world in the language would have something new to show.

        stamp is (revision, undo, redo) of the world as shown; without it, as it is now. A world
        whose files cannot even be looked at is told apart by what is wrong with it.
        """
        if not stamp:
            try:
                stamp = world.stamp()
            except (ValueError, OSError) as e:
                stamp = [say(e)]
        told_apart = json.dumps([world.name, language, self.worlds.names(), *stamp])
        return hashlib.sha256(told_apart.encode('utf-8')).hexdigest()[:16]

    def shown(self, world, snapshot, language):
        """What a page shows of the world as the snapshot has it."""
        return {'world': world.name, 'worlds': self.worlds.names(),
                'etag': self.etag(world, language, snapshot[2:]), **scene(snapshot, language)}

    def scene(self, world, language):
        """What a page shows of the world; if its files cannot be read, the reason instead of the map."""
        try:
            return self.shown(world, world.read(), language)
        except (ValueError, OSError) as e:
            return {'world': world.name, 'worlds': self.worlds.names(), 'etag': self.etag(world, language),
                    'error': say(e, language)}


class AtlasHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._answer(self._get)

    def do_POST(self):
        self._answer(self._post)

    def _answer(self, handle):
        """Every request gets an answer, in the language the atlas speaks, and what went wrong decides which."""
        self.language = 'en'
        try:
            self.language = pick(self.server.worlds.settings().get('language'), self.headers.get('Accept-Language'))
            handle()
        except Conflict as e:
            self._fail(409, e)
        except NotFound as e:
            self._fail(404, e)
        except ValueError as e:
            self._fail(400, e)
        except OSError as e:
            self._fail(500, e)
        except Exception as e:  # a fault of the atlas itself: the page is told so, not left waiting
            self._fail(500, Problem('error.internal', reason=f'{type(e).__name__}: {e}'))
            raise

    def _fail(self, code, error):
        self._send_json(code, {'error': say(error, self.language)})

    def _get(self):
        if not self._addressed_here():
            return self._fail(403, Problem('error.not_here'))
        url = urlsplit(self.path)
        asked = parse_qs(url.query).get('world', [None])[0]
        worlds = self.server.worlds
        if url.path == '/':
            try:
                world = worlds.get(asked) if asked else None
            except ValueError:
                world = None  # a link to a world that is gone opens the one shown last
            # With no world yet, there is one to start with, named in the language the atlas speaks.
            world = world or worlds.get(worlds.default() or worlds.create(say('world.first', self.language)))
            settings = worlds.settings()
            page = build_page(self.server.scene(world, self.language), live=True, language=self.language,
                              theme=theming.pick(settings.get('theme')), scale=theming.pick_scale(settings.get('scale')))
            worlds.remember(world=world.name)
            return self._send(200, 'text/html', page)
        if url.path == '/api/scene':
            world = worlds.get(asked)
            if self.headers.get('If-None-Match') == self.server.etag(world, self.language):
                return self._send(304, 'application/json', '')
            return self._send_json(200, self.server.scene(world, self.language))
        self._fail(404, Problem('error.no_page'))

    def _post(self):
        doc = self._read_json()  # before the path check too, so the body never stays unread
        action = {'/api/change': self._change, '/api/worlds': self._worlds, '/api/settings': self._settings}.get(self.path)
        if not action:
            return self._fail(404, Problem('error.no_page'))
        self._send_json(200, action(doc))

    def _change(self, doc):
        """One change of a world; the reply carries what it produced and the scene it left."""
        world = self.server.worlds.get(field(doc, 'world'))
        result, snapshot = world.change(doc.get('base'), doc.get('op'), doc)
        return {**result, 'scene': self.server.shown(world, snapshot, self.language)}

    def _worlds(self, doc):
        """Create, rename or delete a world; the reply names the world to show next."""
        worlds, op, name = self.server.worlds, field(doc, 'op'), field(doc, 'name')
        if op == 'create':
            return {'world': worlds.create(name)}
        if op == 'rename':
            return {'world': worlds.rename(name, field(doc, 'to'))}
        if op == 'delete':
            worlds.delete(name)
            return {'world': worlds.default()}  # one is always left
        raise Problem('error.unknown_change', op=repr(op))

    def _settings(self, doc):
        """Choose the language the atlas speaks, its theme or the scale of its interface, from now on and on every page."""
        chosen = {key: field(doc, key) for key in ('language', 'theme', 'scale') if isinstance(doc, dict) and key in doc}
        self.server.worlds.remember(**(chosen or {'language': field(doc, 'language')}))  # nothing chosen is refused
        return {}

    def _read_json(self):
        length = self.headers.get('Content-Length', '')
        if not length.isdigit() or not 0 < int(length) <= MAX_BODY:
            raise Problem('error.size')
        # Read the body before the other checks: rejecting with an unread body resets the
        # connection, and the client sees a network error instead of the response.
        body = self.rfile.read(int(length))
        origin = self.headers.get('Origin')
        if not self._addressed_here() or (origin and origin not in self.server.origins):
            raise Problem('error.origin')
        if self.headers.get_content_type() != 'application/json':
            raise Problem('error.json')
        return parse(body.decode('utf-8'))

    def _addressed_here(self):
        """Whether the request is the atlas's own: made to this server under its own name, and not
        by another site's page, which could otherwise reach it with a link or an image."""
        return (f"http://{self.headers.get('Host')}" in self.server.origins
                and self.headers.get('Sec-Fetch-Site') in OWN_REQUESTS)

    def _send_json(self, code, payload):
        self._send(code, 'application/json', json.dumps(payload, ensure_ascii=False, allow_nan=False))

    def _send(self, code, content_type, text):
        body = text.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', f'{content_type}; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        """On every answer, whoever wrote it: nothing is cached, and nobody else's page may put
        the atlas in a frame and steer clicks into it."""
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
        super().end_headers()

    def log_message(self, *args):
        pass


def serve(root, port=0, open_browser=True, window=None, world=None):
    """Serve the worlds kept in the folder `root`, showing `world` first (or the one shown last).

    window: a function that shows the url in a window and returns once it is closed.
    With it the atlas is an application: it lives exactly as long as that window.
    """
    with AtlasServer(port, root) as server:
        url = server.origin + '/' + (f'?world={quote(world)}' if world else '')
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
