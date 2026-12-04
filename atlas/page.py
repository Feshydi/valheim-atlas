"""The page: a shell of template, styles and script, and the scene the script puts into it."""
import json
import re
from pathlib import Path
from urllib.parse import quote

from .catalog import BIOMES, KIND_GROUPS, KINDS, LAND_BIOMES
from .datasets import DEFAULT_LABEL_OFFSET
from .i18n import SOURCE, names, words
from .kinds import MAX_ICON, MAX_LABEL
from .svg import esc, patterns, render
from . import theming
from .validation import MAX_TEXT

WEB = Path(__file__).parent / 'web'
MARGIN_X, MARGIN_Y = 65, 85  # padding around the map in the "Whole map" view


def _script_json(obj):
    """JSON that is safe to embed inside <script>."""
    return (json.dumps(obj, ensure_ascii=True)
            .replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026'))


def _asset(name):
    return (WEB / name).read_text(encoding='utf-8')


def _extent(bounds):
    x, y, w, h = bounds
    return [x - MARGIN_X, y - MARGIN_Y, w + 2 * MARGIN_X, h + 2 * MARGIN_Y]


def named_kinds(language):
    """{kind: (name, icon)} of the catalog, named in the language."""
    said = words(language)
    return {kind: (said[f'kind.{kind}'], icon) for kind, icon in KINDS.items()}


def scene(snapshot, language=SOURCE):
    """Everything a page shows of a world: the drawing, ready to insert, and the data behind it."""
    drawn = render(snapshot.datasets, {**named_kinds(language), **snapshot.kinds}, words(language))
    return {
        'revision': snapshot.revision, 'undo': snapshot.undo, 'redo': snapshot.redo,
        'extent': _extent(drawn.bounds), 'home': drawn.home,
        'land': drawn.land, 'pins': drawn.markers, 'legend': drawn.legend, 'count': drawn.island_count,
        'areas': snapshot.datasets, 'customKinds': snapshot.kinds,
    }


def build_page(shown, live=False, language=SOURCE, theme=theming.DEFAULT, scale=1):
    """live=True: a server hosts the page and saves what is changed on it; language is the one it
    speaks, theme the colours it starts in (every theme is in the page, to switch to at once),
    scale that of its interface.

    Otherwise the page stands alone and only shows the map: the datasets themselves, which only
    editing needs, are left out.
    """
    said = words(language)
    named = named_kinds(language)
    parts = {
        'LANG': language,
        'THEME': theme,
        'SCALE': str(scale),
        'THEMES': theming.css(),
        'ICON': quote(_asset('icon.svg')),
        'STYLE': _asset('style.css'),
        'SCRIPT': _asset('app.js'),
        'PATTERNS': patterns(),
        'CONFIG': _script_json({
            'live': live, 'language': language, 'languages': names(), 'texts': said,
            'theme': theme, 'themes': theming.names(language), 'scale': scale, 'scales': theming.SCALES,
            'kindGroups': {said[f'group.{group}']: {kind: named[kind] for kind in kinds} for group, kinds in KIND_GROUPS.items()},
            'biomes': {key: said[f'biome.{key}'] for key in BIOMES if key in LAND_BIOMES},
            # Rules kept here and followed there: the frame of a world with no map, where the label
            # of a marker goes by default, and how long the texts typed into the page may be.
            'emptyExtent': _extent(render([], {}, said).bounds), 'labelOffset': DEFAULT_LABEL_OFFSET,
            'limits': {'text': MAX_TEXT, 'kindName': MAX_LABEL, 'kindIcon': MAX_ICON},
            'scene': shown if live else {**shown, 'areas': []},
        }),
    }
    # Single pass: inserted content is never rescanned. {{key}} is a text of the dictionary.
    return re.sub(r'__([A-Z]+)__|\{\{([a-z0-9_.]+)\}\}',
                  lambda m: parts[m[1]] if m[1] else esc(said[m[2]]), _asset('template.html'))
