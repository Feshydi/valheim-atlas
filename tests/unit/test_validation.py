"""Primitive checks."""
import unittest

from atlas.catalog import OCEAN
from atlas.validation import claim_id, coords, land_biome, marker_kind, number, svg_path


class ValidationTest(unittest.TestCase):
    def test_number(self):
        self.assertEqual([number(1), number(-2.5)], [1, -2.5])
        for bad in (True, '1', None, float('inf'), float('nan'), 1e9, -1e9, 10 ** 400):
            with self.assertRaises(ValueError, msg=repr(bad)):
                number(bad)

    def test_coords(self):
        self.assertEqual(coords([1, 2.5], 2), [1, 2.5])
        for bad in ([1], [1, 2, 3], (1, 2), None, [1, 'a']):
            with self.assertRaises(ValueError, msg=repr(bad)):
                coords(bad, 2)

    def test_svg_path(self):
        self.assertEqual(svg_path(' m1 2 L3,4 q-1.5e1 0 5 5Z'), ' m1 2 L3,4 q-1.5e1 0 5 5Z')
        for bad in (5, '', 'L1 2', 'M1 2"/><script>', 'M1 2 X'):
            with self.assertRaises(ValueError, msg=repr(bad)):
                svg_path(bad)

    def test_land_biome(self):
        self.assertEqual(land_biome('swamp'), 'swamp')
        for bad in (OCEAN, 'lava', None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                land_biome(bad)

    def test_marker_kind(self):
        for good in ('home', 'custom_12', 'black_metal'):
            self.assertEqual(marker_kind(good), good)
        for bad in (5, None, '', 'Castle', 'two words', 'x' * 41, 'a"b', ['home']):
            with self.assertRaisesRegex(ValueError, 'marker kind', msg=repr(bad)):
                marker_kind(bad)

    def test_claim_id(self):
        seen = set()
        claim_id(seen, 'a', 'marker')
        with self.assertRaisesRegex(ValueError, 'Duplicate marker id'):
            claim_id(seen, 'a', 'marker')
        for bad in (1, None, '', ['a']):
            with self.assertRaisesRegex(ValueError, 'Invalid marker id', msg=repr(bad)):
                claim_id(seen, bad, 'marker')
