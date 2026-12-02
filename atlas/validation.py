"""Primitive checks shared by everything a world stores. Every failure is a ValueError."""
import re

from .catalog import LAND_BIOMES

MAX_COORD = 1e8  # far beyond any world; also keeps the page arithmetic finite
MAX_TEXT = 120
SCHEMA_VERSION = 1
_KIND = re.compile(r'[a-z0-9_]{1,40}')
_SVG_PATH = re.compile(r'[MmLlHhVvCcSsQqTtAaZz0-9eE+.,\s-]+')


def field(obj, key):
    """The value a document must have under the key."""
    if not isinstance(obj, dict) or key not in obj:
        raise ValueError(f'Missing "{key}"')
    return obj[key]


def items(obj, key):
    """The list under an optional key."""
    value = obj.get(key, [])
    if not isinstance(value, list):
        raise ValueError(f'"{key}" must be a list')
    return value


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not -MAX_COORD <= value <= MAX_COORD:
        raise ValueError(f'Invalid number: {value!r}')
    return value


def coords(value, size):
    if not isinstance(value, list) or len(value) != size:
        raise ValueError(f'Expected a list of {size} numbers: {value!r}')
    for item in value:
        number(item)
    return value


def text(value, what, limit=MAX_TEXT):
    """A line of text that is not empty and not too long; returned without the spaces around it."""
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise ValueError(f'{what} must be 1 to {limit} characters')
    return value.strip()


def svg_path(value):
    if (not isinstance(value, str) or not _SVG_PATH.fullmatch(value)
            or not value.strip().startswith(('M', 'm'))):
        raise ValueError(f'Invalid SVG path: {value!r}')
    return value


def schema(doc):
    """The document says which version of the format it is written in, and it is ours."""
    found = field(doc, 'schema_version')
    if type(found) is not int or found != SCHEMA_VERSION:
        raise ValueError('Unsupported schema version')


def outline_points(shape):
    """The points the editor drew a shape through, if it has them: at least a triangle."""
    if 'points' not in shape:
        return
    points = shape['points']
    if not isinstance(points, list) or len(points) < 3:
        raise ValueError('"points" must be a list of at least 3 points')
    for point in points:
        coords(point, 2)


def land_biome(value):
    if not isinstance(value, str) or value not in LAND_BIOMES:
        raise ValueError(f'Unknown land biome: {value!r}')
    return value


def marker_kind(value):
    """Any well-formed kind passes: one the atlas does not know is drawn as a plain pin."""
    if not isinstance(value, str) or not _KIND.fullmatch(value):
        raise ValueError(f'Invalid marker kind: {value!r}')
    return value


def claim_id(seen, key, what):
    """Remember the id; anything but a new line of text is an error."""
    text(key, f'{what.capitalize()} id')
    if key in seen:
        raise ValueError(f'Duplicate {what} id: {key}')
    seen.add(key)
