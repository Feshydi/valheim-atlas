"""Marker kinds a player adds to a world: what the table kept in kinds.json must look like."""
import re

from .i18n import Problem, Term
from .validation import text

MAX_KINDS = 200
MAX_LABEL = 40
MAX_ICON = 8  # an emoji can be several characters long
PREFIX = 'custom_'  # never collides with a kind of the catalog
_ID = re.compile(PREFIX + r'([0-9]{1,30})')


def number_of(kind):
    """The N of custom_N, or 0 for any other kind."""
    found = _ID.fullmatch(kind)
    return int(found[1]) if found else 0


def validate_kind(label, icon):
    return [text(label, Term('term.kind_name'), MAX_LABEL), text(icon, Term('term.kind_icon'), MAX_ICON)]


def validate_kinds(kinds):
    """Return {kind: [name, icon]} or raise ValueError."""
    if not isinstance(kinds, dict) or len(kinds) > MAX_KINDS:
        raise Problem('error.kinds')
    for kind, value in kinds.items():
        if not number_of(kind) or not isinstance(value, list) or len(value) != 2:
            raise Problem('error.kind', value=kind)
    return {kind: validate_kind(*value) for kind, value in kinds.items()}
