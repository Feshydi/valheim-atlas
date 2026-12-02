"""Personal markers: validation, reading and writing of markers.json."""
import json
import re
import threading

from .storage import write_json
from .validation import claim_id, coords, marker_kind

MARKER_FILE = 'markers.json'
SCHEMA_VERSION = 1
MAX_MARKERS = 10000
MAX_LABEL = 120
_ID = re.compile(r'[A-Za-z0-9_-]{1,80}')
_SAVE_LOCK = threading.Lock()


def _validate_marker(raw, seen_ids):
    if not isinstance(raw, dict):
        raise ValueError('Invalid marker')
    marker_id, kind, label, done = raw.get('id'), raw.get('kind'), raw.get('label'), raw.get('done', False)
    if not isinstance(marker_id, str) or not _ID.fullmatch(marker_id):
        raise ValueError('Invalid marker id: ' + repr(marker_id))
    claim_id(seen_ids, marker_id, 'marker')
    marker_kind(kind)
    if not isinstance(label, str) or not label.strip() or len(label) > MAX_LABEL:
        raise ValueError(f'Label must be 1 to {MAX_LABEL} characters')
    position = coords(raw.get('position'), 2)
    if not isinstance(done, bool):
        raise ValueError('Invalid marker state')
    return {'id': marker_id, 'kind': kind, 'label': label.strip(), 'position': position, 'done': done}


def validate_markers(doc):
    """Return the sanitized markers document or raise ValueError."""
    if (not isinstance(doc, dict) or doc.get('schema_version') != SCHEMA_VERSION
            or not isinstance(doc.get('markers'), list)):
        raise ValueError(f'Invalid {MARKER_FILE} format')
    if len(doc['markers']) > MAX_MARKERS:
        raise ValueError('Too many markers')
    seen_ids = set()
    return {'schema_version': SCHEMA_VERSION,
            'markers': [_validate_marker(m, seen_ids) for m in doc['markers']]}


def read_markers(folder):
    file = folder / MARKER_FILE
    if not file.exists():
        return {'schema_version': SCHEMA_VERSION, 'markers': []}
    return validate_markers(json.loads(file.read_text(encoding='utf-8-sig')))


def write_markers(folder, doc):
    doc = validate_markers(doc)
    with _SAVE_LOCK:
        # Never silently overwrite a damaged file: read_markers raises and the file survives.
        read_markers(folder)
        write_json(folder / MARKER_FILE, doc)
    return doc
