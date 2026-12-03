"""Primitive checks shared by everything a world stores. Every failure is a Problem, so a ValueError."""
import re

from .catalog import LAND_BIOMES
from .i18n import Problem, Term

MAX_COORD = 1e8  # far beyond any world; also keeps the page arithmetic finite
MAX_TEXT = 120
SCHEMA_VERSION = 1
_KIND = re.compile(r'[a-z0-9_]{1,40}')
_SVG_PATH = re.compile(r'[MmLlHhVvCcSsQqTtAaZz0-9eE+.,\s-]+')


def field(obj, key):
    """The value a document must have under the key."""
    if not isinstance(obj, dict) or key not in obj:
        raise Problem('error.missing', key=key)
    return obj[key]


def items(obj, key):
    """The list under an optional key."""
    value = obj.get(key, [])
    if not isinstance(value, list):
        raise Problem('error.not_list', key=key)
    return value


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not -MAX_COORD <= value <= MAX_COORD:
        raise Problem('error.number', value=repr(value))
    return value


def coords(value, size):
    if not isinstance(value, list) or len(value) != size:
        raise Problem('error.numbers', size=size, value=repr(value))
    for item in value:
        number(item)
    return value


def text(value, what, limit=MAX_TEXT):
    """A line of text that is not empty and not too long; returned without the spaces around it.

    what names it in a message: a Term, or any text.
    """
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise Problem('error.text', what=what, limit=limit)
    return value.strip()


def svg_path(value):
    if (not isinstance(value, str) or not _SVG_PATH.fullmatch(value)
            or not value.strip().startswith(('M', 'm'))):
        raise Problem('error.svg_path', value=repr(value))
    return value


def schema(doc):
    """The document says which version of the format it is written in, and it is ours."""
    found = field(doc, 'schema_version')
    if type(found) is not int or found != SCHEMA_VERSION:
        raise Problem('error.schema')


def outline_points(shape):
    """The points the editor drew a shape through, if it has them: at least a triangle."""
    if 'points' not in shape:
        return
    points = shape['points']
    if not isinstance(points, list) or len(points) < 3:
        raise Problem('error.points')
    for point in points:
        coords(point, 2)


def land_biome(value):
    if not isinstance(value, str) or value not in LAND_BIOMES:
        raise Problem('error.biome', value=repr(value))
    return value


def marker_kind(value):
    """Any well-formed kind passes: one the atlas does not know is drawn as a plain pin."""
    if not isinstance(value, str) or not _KIND.fullmatch(value):
        raise Problem('error.kind', value=repr(value))
    return value


def claim_id(seen, key, what):
    """Remember the id of a 'dataset', 'island' or 'marker'; anything but a new line of text is an error."""
    text(key, Term(f'term.{what}_id'))
    if key in seen:
        raise Problem(f'error.duplicate_{what}', id=key)
    seen.add(key)
