"""Primitive checks shared by datasets and personal markers."""
import re

from .catalog import LAND_BIOMES

MAX_COORD = 1e8  # far beyond any world; also keeps the page arithmetic finite
_KIND = re.compile(r'[a-z0-9_]{1,40}')
_SVG_PATH = re.compile(r'[MmLlHhVvCcSsQqTtAaZz0-9eE+.,\s-]+')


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


def svg_path(value):
    if (not isinstance(value, str) or not _SVG_PATH.fullmatch(value)
            or not value.strip().startswith(('M', 'm'))):
        raise ValueError(f'Invalid SVG path: {value!r}')
    return value


def land_biome(value):
    if value not in LAND_BIOMES:
        raise ValueError(f'Unknown land biome: {value}')
    return value


def marker_kind(value):
    """Any well-formed kind passes: one the atlas does not know is drawn as a plain pin."""
    if not isinstance(value, str) or not _KIND.fullmatch(value):
        raise ValueError(f'Invalid marker kind: {value!r}')
    return value


def claim_id(seen, key, what):
    """Remember the id; anything but a new non-empty string is an error."""
    if not isinstance(key, str) or not key:
        raise ValueError(f'Invalid {what} id: {key!r}')
    if key in seen:
        raise ValueError(f'Duplicate {what} id')
    seen.add(key)
