"""Marker kinds a player adds to a world: kinds.json next to the datasets."""
import json
import re

from .storage import write_json

KINDS_FILE = 'kinds.json'
SCHEMA_VERSION = 1
MAX_KINDS = 200
MAX_LABEL = 40
MAX_ICON = 8  # an emoji can be several characters long
_ID = re.compile(r'custom_[0-9]{1,4}')  # never collides with a kind of the catalog


def _text(value, limit):
    return isinstance(value, str) and 0 < len(value.strip()) <= limit


def validate_kinds(doc):
    """Return {kind: [name, icon]} or raise ValueError."""
    kinds = doc.get('kinds') if isinstance(doc, dict) and doc.get('schema_version') == SCHEMA_VERSION else None
    if not isinstance(kinds, dict) or len(kinds) > MAX_KINDS:
        raise ValueError(f'Invalid {KINDS_FILE} format')
    for kind, value in kinds.items():
        if (not _ID.fullmatch(kind) or not isinstance(value, list) or len(value) != 2
                or not _text(value[0], MAX_LABEL) or not _text(value[1], MAX_ICON)):
            raise ValueError(f'Invalid marker kind: {kind}')
    return {kind: [label.strip(), icon.strip()] for kind, (label, icon) in kinds.items()}


def read_kinds(folder):
    file = folder / KINDS_FILE
    if not file.exists():
        return {}
    return validate_kinds(json.loads(file.read_text(encoding='utf-8-sig')))


def write_kinds(folder, doc):
    write_json(folder / KINDS_FILE, {'schema_version': SCHEMA_VERSION, 'kinds': validate_kinds(doc)})
