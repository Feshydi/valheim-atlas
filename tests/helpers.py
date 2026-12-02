"""Shared test fixtures."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from atlas.storage import LOCK_FILE
from atlas.world import World

ROOT = Path(__file__).resolve().parent.parent
MARKER = {'id': 'm_1', 'kind': 'portal', 'label': 'Portal', 'position': [1, 2.5], 'done': False}
AMBER = {'custom_1': ['Amber', '🟡']}

# Names no world may have: each would leave the folder of the worlds, hide in it, or upset Windows.
BAD_WORLD_NAMES = ['', ' ', '.', '..', '../escape', '..\\escape', 'sub/escape', 'sub\\escape', '/escape', 'C:escape',
                   'C:\\escape', '.hidden', '.deleted', 'escape.', 'escape ', ' escape', '-escape', 'x' * 60,
                   'con', 'NUL', 'Aux.txt', 'com1', 'LPT9.a.b', 'COM¹', 'lpt²', 'Com³.log', 'con .txt', 'nul ', 'a\nb', 'a\x00b', 'a*b', 'a?b', 'a|b', 'a<b', 'a"b',
                   'a:b', None, 5, True, ['escape'], {'escape': 1}]


def markers_doc(*markers):
    return {'schema_version': 1, 'markers': list(markers)}


def kinds_doc(kinds=AMBER):
    return {'schema_version': 1, 'kinds': kinds}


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


DRAWN_ISLAND = {'id': 'i_1', 'biome': 'plains', 'outline': 'M0 0 Q5 0 10 10Z', 'points': [[0, 0], [10, 0], [10, 10]],
                'regions': [{'biome': 'swamp', 'path': 'M1 1 Q2 1 2 2Z', 'points': [[1, 1], [2, 1], [2, 2]]}]}


def tree(folder):
    """Every file under the folder: {relative path: bytes}."""
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob('*')
            if path.is_file() and path.name != LOCK_FILE}


class TempDirCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def put(self, name, content):
        file = self.tmp / name
        file.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            return file.write_bytes(content)
        file.write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False), encoding='utf-8')


class WorldCase(TempDirCase):
    """One world, `self.tmp`, alone in a folder nothing else may be written to."""

    def setUp(self):
        super().setUp()
        self.tmp = self.tmp / 'world'
        self.tmp.mkdir()
        self.world = World(self.tmp)
        self.addCleanup(lambda: self.assertEqual([p.name for p in self.tmp.parent.iterdir()], ['world'],
                                                 'something was written outside the world'))

    def change(self, op, **payload):
        """A change made against the world as it is now; returns what it produced. The world it
        answers with has to be the world it left."""
        result, snapshot = self.world.change(self.world.stamp()[0], op, payload)
        self.assertEqual(snapshot, self.world.read(), op)
        return result

    def files(self):
        return tree(self.tmp)


def page_config(page):
    """The config Python handed to the page script."""
    return json.loads(re.search(r'window\.ATLAS = (.*?);</script>', page)[1])
