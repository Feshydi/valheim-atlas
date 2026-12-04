"""Geography datasets ("areas"): what a dataset document must look like."""
from .i18n import Problem, Term
from .validation import (claim_id, coords, field, items, land_biome, marker_kind, outline_points, schema,
                         svg_path, text)

DEFAULT_LABEL_OFFSET = [0, 30]


def _validate_marker(marker, seen_ids):
    claim_id(seen_ids, field(marker, 'id'), 'marker')
    coords(field(marker, 'position'), 2)
    coords(marker.get('label_offset', DEFAULT_LABEL_OFFSET), 2)
    marker_kind(field(marker, 'kind'))
    text(field(marker, 'label'), Term('term.marker_label'))
    if not isinstance(marker.get('done', False), bool):
        raise Problem('error.done')


def _validate_island(island, island_ids, marker_ids):
    claim_id(island_ids, field(island, 'id'), 'island')
    if 'name' in island:
        text(island['name'], Term('term.island_name'))
    land_biome(field(island, 'biome'))
    svg_path(field(island, 'outline'))
    outline_points(island)
    for region in items(island, 'regions'):
        land_biome(field(region, 'biome'))
        svg_path(field(region, 'path'))
        outline_points(region)
        for peak in items(region, 'peaks'):
            coords(peak, 4)
    for marker in items(island, 'markers'):
        _validate_marker(marker, marker_ids)


def validate_dataset(dataset):
    """Raise ValueError unless the document is a dataset; the document itself is left as it is."""
    schema(dataset)
    text(field(dataset, 'id'), Term('term.dataset_id'))
    if 'name' in dataset:
        text(dataset['name'], Term('term.area_name'))
    coords(field(dataset, 'origin'), 2)
    _, _, width, height = coords(field(dataset, 'bounds'), 4)
    if width <= 0 or height <= 0:
        raise Problem('error.bounds')
    field(dataset, 'islands')
    island_ids, marker_ids = set(), set()  # unique within a dataset
    for island in items(dataset, 'islands'):
        _validate_island(island, island_ids, marker_ids)
    return dataset
