"""Geography datasets: loading and validating JSON files from the data folder."""
import hashlib
import json
import re

from .kinds import KINDS_FILE
from .markers import MARKER_FILE
from .validation import claim_id, coords, land_biome, marker_kind, svg_path

SCHEMA_VERSION = 1
DEFAULT_LABEL_OFFSET = [0, 30]


def _validate_marker(marker, seen_ids):
    claim_id(seen_ids, marker['id'], 'marker')
    coords(marker['position'], 2)
    coords(marker.get('label_offset', DEFAULT_LABEL_OFFSET), 2)
    marker_kind(marker['kind'])
    if not isinstance(marker['label'], str):
        raise ValueError('label must be a string')


def _validate_island(island, island_ids, marker_ids):
    claim_id(island_ids, island['id'], 'island')
    land_biome(island['biome'])
    svg_path(island['outline'])
    for region in island.get('regions', []):
        land_biome(region['biome'])
        svg_path(region['path'])
        for peak in region.get('peaks', []):
            coords(peak, 4)
    for marker in island.get('markers', []):
        _validate_marker(marker, marker_ids)


def validate_dataset(dataset, dataset_ids):
    if dataset['schema_version'] != SCHEMA_VERSION:
        raise ValueError('Unsupported schema version')
    claim_id(dataset_ids, dataset['id'], 'dataset')
    coords(dataset['origin'], 2)
    _, _, width, height = coords(dataset['bounds'], 4)
    if width <= 0 or height <= 0:
        raise ValueError('bounds: width and height must be positive')
    island_ids, marker_ids = set(), set()  # unique within a dataset
    for island in dataset['islands']:
        _validate_island(island, island_ids, marker_ids)


def _natural(file):
    """Sort key that puts area_2 before area_10."""
    return [int(part) if part.isdigit() else part for part in re.split(r'(\d+)', file.name)]


def is_dataset_file(name):
    # Windows opens Markers.json as markers.json, so the reserved names are compared without case.
    return name.endswith('.json') and name.lower() not in (MARKER_FILE, KINDS_FILE)


def _paths(folder):
    return sorted((file for file in folder.glob('*.json') if is_dataset_file(file.name)), key=_natural)


def dataset_files(folder):
    """Every dataset file with its parsed, not yet validated content, in file name order."""
    for file in _paths(folder):
        try:
            yield file, json.loads(file.read_text(encoding='utf-8-sig'))
        except ValueError as e:
            raise ValueError(f'{file.name}: {e}') from e


def load_dataset_files(folder):
    """Read and validate every dataset in the folder, as (file, dataset); errors name the offending file."""
    loaded, dataset_ids = [], set()
    for file, dataset in dataset_files(folder):
        try:
            validate_dataset(dataset, dataset_ids)
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            raise ValueError(f'{file.name}: {e}') from e
        loaded.append((file, dataset))
    return loaded


def load_datasets(folder):
    return [dataset for _, dataset in load_dataset_files(folder)]


def world_state(folder):
    """A fingerprint of the folder and of every dataset file in it.

    The editor's undo history is only good for the state it was made in: another world, or a
    file changed behind its back, has a different fingerprint.
    """
    digest = hashlib.sha256(str(folder.resolve()).encode('utf-8'))
    for file in _paths(folder):
        digest.update(file.name.encode('utf-8'))
        digest.update(file.read_bytes())
    return digest.hexdigest()[:16]
