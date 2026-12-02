"""Primitive checks."""
import unittest

from atlas.catalog import OCEAN
from atlas.validation import (SCHEMA_VERSION, claim_id, coords, field, items, land_biome, marker_kind, number,
                              outline_points, schema, svg_path, text)


class ValidationTest(unittest.TestCase):
    def test_field(self):
        self.assertEqual([field({'a': None}, 'a'), field({'a': 0}, 'a')], [None, 0])
        for bad in ({}, {'b': 1}, None, [], ['a'], 'a', 5):
            with self.assertRaisesRegex(ValueError, 'Missing "a"', msg=repr(bad)):
                field(bad, 'a')

    def test_items(self):
        self.assertEqual([items({}, 'a'), items({'a': [1]}, 'a')], [[], [1]])
        for bad in (None, {}, 'text', 5, True):
            with self.assertRaisesRegex(ValueError, '"a" must be a list', msg=repr(bad)):
                items({'a': bad}, 'a')

    def test_text(self):
        self.assertEqual([text('a', 'Name'), text('  Jötunn ', 'Name'), text('x' * 120, 'Name'), text('abc', 'Name', 3)],
                         ['a', 'Jötunn', 'x' * 120, 'abc'])
        for bad in ('', '   ', '\n', 'x' * 121, None, 5, True, ['a'], {'a': 1}):
            with self.assertRaisesRegex(ValueError, 'Name must be 1 to 120 characters', msg=repr(bad)):
                text(bad, 'Name')
        with self.assertRaisesRegex(ValueError, 'Icon must be 1 to 3 characters'):
            text('abcd', 'Icon', 3)

    def test_number(self):
        self.assertEqual([number(1), number(-2.5), number(1e8), number(-1e8)], [1, -2.5, 1e8, -1e8])
        for bad in (True, '1', None, [1], float('inf'), float('nan'), 1e8 + 1, -1e9, 10 ** 400):
            with self.assertRaises(ValueError, msg=repr(bad)):
                number(bad)

    def test_coords(self):
        self.assertEqual(coords([1, 2.5], 2), [1, 2.5])
        for bad in ([1], [1, 2, 3], (1, 2), None, [1, 'a'], [1, None], [[1], 2], {'0': 1, '1': 2}, '12'):
            with self.assertRaises(ValueError, msg=repr(bad)):
                coords(bad, 2)

    def test_svg_path(self):
        self.assertEqual(svg_path(' m1 2 L3,4 q-1.5e1 0 5 5Z'), ' m1 2 L3,4 q-1.5e1 0 5 5Z')
        for bad in (5, None, ['M0 0'], '', 'L1 2', 'M1 2"/><script>', 'M1 2 X'):
            with self.assertRaises(ValueError, msg=repr(bad)):
                svg_path(bad)

    def test_land_biome(self):
        self.assertEqual(land_biome('swamp'), 'swamp')
        for bad in (OCEAN, 'lava', '', None, 5, ['swamp'], {'swamp': 1}):
            with self.assertRaisesRegex(ValueError, 'Unknown land biome', msg=repr(bad)):
                land_biome(bad)

    def test_schema_is_the_integer_one_exactly(self):
        self.assertEqual(SCHEMA_VERSION, 1)
        self.assertIsNone(schema({'schema_version': 1}))
        for bad in (True, 1.0, '1', 2, 0, None, [1]):
            with self.assertRaisesRegex(ValueError, 'Unsupported schema version', msg=repr(bad)):
                schema({'schema_version': bad})

    def test_outline_points_are_optional_but_at_least_a_triangle(self):
        for good in ({}, {'points': [[0, 0], [1, 0], [1, 1]]}, {'points': [[0, 0]] * 50}):
            self.assertIsNone(outline_points(good))
        for bad in (None, [], [[0, 0], [1, 1]], 'abc', {'0': [0, 0]}, [[0, 0], [1, 1], [2]], [[0, 0], [1, 1], [2, 'x']],
                    [[0, 0], [1, 1], None], [[0, 0], [1, 1], [True, 2]]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                outline_points({'points': bad})

    def test_marker_kind(self):
        for good in ('home', 'custom_12', 'black_metal', 'kind_nobody_knows'):
            self.assertEqual(marker_kind(good), good)
        for bad in (5, None, '', 'Castle', 'two words', 'x' * 41, 'a"b', ['home']):
            with self.assertRaisesRegex(ValueError, 'marker kind', msg=repr(bad)):
                marker_kind(bad)

    def test_claim_id(self):
        seen = set()
        claim_id(seen, 'a', 'marker')
        with self.assertRaisesRegex(ValueError, 'Duplicate marker id: a'):
            claim_id(seen, 'a', 'marker')
        for bad in (1, None, '', '  ', ['a'], 'x' * 121):
            with self.assertRaisesRegex(ValueError, 'Marker id must be', msg=repr(bad)):
                claim_id(seen, bad, 'marker')
        self.assertEqual(seen, {'a'})
