"""Themes: the colours of the atlas, of the page and of the map alike; and the scale of the interface.

A theme is atlas/themes/<id>.json: {"name": {language: name}, "scheme": "light" or "dark",
"colors": {variable: colour}}. Each colour becomes the CSS variable --<variable>; scheme tells the
browser how to draw its own controls. The light theme is the source: every theme has exactly its
colours and a name in English at least. A new theme is a new file; nothing else has to change.
"""
import json
from pathlib import Path

from .i18n import SOURCE

THEMES_DIR = Path(__file__).parent / 'themes'
DEFAULT = 'light'
# The default first, then the others by name: the order of the list to choose from.
THEMES = {path.stem: json.loads(path.read_text(encoding='utf-8'))
          for path in sorted(THEMES_DIR.glob('*.json'), key=lambda path: (path.stem != DEFAULT, path.stem))}


def known(theme):
    """Whether this is the id of a theme there is a file of."""
    return isinstance(theme, str) and theme in THEMES


def pick(saved):
    return saved if known(saved) else DEFAULT


# The scales the interface can be shown at: text, panels, buttons and markers alike.
# Fine steps around 100 %, where the small corrections are, as in a browser; coarser further out.
SCALES = (0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75)


def known_scale(scale):
    return isinstance(scale, (int, float)) and not isinstance(scale, bool) and scale in SCALES


def pick_scale(saved):
    return saved if known_scale(saved) else 1


def names(language):
    """{id: name of the theme in the language, else in English}, for choosing one."""
    return {key: theme['name'].get(language, theme['name'][SOURCE]) for key, theme in THEMES.items()}


def css():
    """Every theme as a block of CSS variables; the page shows the one its data-theme names."""
    return '\n'.join(
        f':root[data-theme="{key}"] {{ color-scheme: {theme["scheme"]}; '
        + ' '.join(f'--{name}: {colour};' for name, colour in theme['colors'].items()) + ' }'
        for key, theme in THEMES.items())
