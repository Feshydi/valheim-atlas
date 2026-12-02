"""Biome and marker kind catalogs."""
import unittest

from atlas.catalog import BIOMES, KIND_GROUPS, KINDS, LAND_BIOMES, OCEAN
from atlas.validation import marker_kind


class CatalogTest(unittest.TestCase):
    def test_kinds_and_biomes_are_consistent(self):
        self.assertEqual(LAND_BIOMES, BIOMES.keys() - {OCEAN})
        self.assertEqual(list(BIOMES)[-1], OCEAN)  # the ocean is the last legend row
        for biome in BIOMES.values():
            self.assertRegex(biome.fill + biome.ink, r'^(#[0-9a-f]{6}){2}$')

    def test_every_kind_is_listed_once_with_a_name_and_an_icon(self):
        self.assertEqual(sum(len(group) for group in KIND_GROUPS.values()), len(KINDS))
        self.assertGreater(len(KINDS), 50)
        for kind, (name, icon) in KINDS.items():
            self.assertEqual(marker_kind(kind), kind)
            self.assertFalse(kind.startswith('custom_'), kind)  # that prefix belongs to the kinds a player adds
            self.assertTrue(name and icon, kind)
        names = [name for name, _ in KINDS.values()]
        self.assertEqual(len(names), len(set(names)))
