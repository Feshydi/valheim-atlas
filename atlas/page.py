"""Building the self-contained HTML page: template + styles + script + rendered scene."""
import json
import re
from pathlib import Path
from urllib.parse import quote

from .catalog import BIOMES, KIND_GROUPS, KINDS, LAND_BIOMES
from .svg import esc, patterns, render

WEB = Path(__file__).parent / 'web'
MARGIN_X, MARGIN_Y = 65, 85  # padding around the map in the "Whole map" view


def _script_json(obj):
    """JSON that is safe to embed inside <script>."""
    return (json.dumps(obj, ensure_ascii=True)
            .replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026'))


def _asset(name):
    return (WEB / name).read_text(encoding='utf-8')


def build_page(datasets, markers, custom_kinds=None, live=False, state=None):
    """live=True: the server hosts the page and markers are saved to a file; otherwise in the browser.

    state is the fingerprint of the world the page shows, for the editor's undo history.
    """
    custom_kinds = custom_kinds or {}
    scene = render(datasets, {**KINDS, **custom_kinds})
    x, y, w, h = scene.bounds
    extent = [x - MARGIN_X, y - MARGIN_Y, w + 2 * MARGIN_X, h + 2 * MARGIN_Y]
    parts = {
        'ICON': quote(_asset('icon.svg')),
        'STYLE': _asset('style.css'),
        'SCRIPT': _asset('app.js'),
        'CONFIG': _script_json({'extent': extent, 'home': scene.home, 'markers': markers,
                                'live': live, 'kindGroups': KIND_GROUPS, 'customKinds': custom_kinds,
                                'biomes': {key: biome.name for key, biome in BIOMES.items() if key in LAND_BIOMES},
                                # Only the editor needs whole datasets; a page made to be shared leaves them out.
                                'areas': datasets if live else [], 'state': state}),
        'INITIAL': ' '.join(map(str, extent)),
        'PATTERNS': patterns(),
        'LAND': scene.land,
        'MARKERS': scene.markers,
        'LEGEND': scene.legend,
        'COUNT': str(scene.island_count),
    }
    # Single pass: inserted content is never rescanned.
    return re.sub(r'__([A-Z]+)__', lambda m: parts[m[1]], _asset('template.html'))


def error_page(error):
    return ('<!doctype html><meta charset=utf-8><h2>Data error</h2>'
            f'<pre>{esc(error)}</pre><p>Fix the JSON and reload the page.</p>')
