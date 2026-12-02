"""Personal markers: what the list kept in markers.json must look like."""
import re

from .validation import claim_id, coords, field, marker_kind, text

MAX_MARKERS = 10000
_ID = re.compile(r'[A-Za-z0-9_-]{1,80}')


def _validate_marker(marker, seen_ids):
    marker_id = field(marker, 'id')
    if not isinstance(marker_id, str) or not _ID.fullmatch(marker_id):
        raise ValueError(f'Invalid marker id: {marker_id!r}')
    claim_id(seen_ids, marker_id, 'marker')
    marker_kind(field(marker, 'kind'))
    text(field(marker, 'label'), 'Marker label')
    coords(field(marker, 'position'), 2)
    if not isinstance(marker.get('done', False), bool):
        raise ValueError('"done" must be true or false')


def validate_markers(markers):
    """Raise ValueError unless this is a list of markers; the list itself is left as it is."""
    if not isinstance(markers, list) or len(markers) > MAX_MARKERS:
        raise ValueError('Invalid list of markers')
    seen_ids = set()
    for marker in markers:
        _validate_marker(marker, seen_ids)
    return markers
