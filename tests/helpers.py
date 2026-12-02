"""Shared test fixtures."""
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKER = {'id': 'm_1', 'kind': 'portal', 'label': 'Portal', 'position': [1, 2.5], 'done': False}


def markers_doc(*markers):
    return {'schema_version': 1, 'markers': list(markers)}


def dataset(**changes):
    base = {
        'schema_version': 1, 'id': 'd', 'origin': [10, 20], 'bounds': [0, 0, 100, 50],
        'islands': [{
            'id': 'i', 'name': 'Island <1>', 'biome': 'meadows', 'outline': 'M0 0 L10 0 L10 10Z',
            'regions': [
                {'biome': 'mountains', 'path': 'M0 0 H5 V5Z', 'peaks': [[1, 2, 3, 4]]},
                {'biome': 'swamp', 'path': 'M5 5 H9 V9Z'},
            ],
            'markers': [
                {'id': 'h', 'kind': 'home', 'label': 'Hut', 'position': [1, 2]},
                {'id': 'r', 'kind': 'resource', 'label': '<b>&"', 'position': [5, 6], 'label_offset': [10, -20]},
            ],
        }],
    }
    return {**base, **changes}


AREA_FILE = 'area_1.json'


def drawing(*islands, **changes):
    """An area as the browser editor sends it and as it is stored in AREA_FILE."""
    return {'schema_version': 1, 'id': 'area_1', 'name': 'North', 'origin': [0, 0],
            'bounds': [0, 0, 10, 10], 'islands': list(islands), **changes}


DRAWN_ISLAND = {'id': 'i_1', 'biome': 'plains', 'outline': 'M0 0 Q5 0 10 10Z', 'points': [[0, 0], [10, 0], [10, 10]],
                'regions': [{'biome': 'swamp', 'path': 'M1 1 Q2 1 2 2Z', 'points': [[1, 1], [2, 1], [2, 2]]}]}


class TempDirCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def put(self, name, content):
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        (self.tmp / name).write_text(text, encoding='utf-8')


def page_config(page):
    """The config Python handed to the page script."""
    return json.loads(re.search(r'window\.ATLAS = (.*?);</script>', page)[1])
