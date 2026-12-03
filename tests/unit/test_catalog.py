"""Biome and marker kind catalogs."""
import unittest

from atlas.catalog import BIOMES, KIND_GROUPS, KINDS, LAND_BIOMES, OCEAN
from atlas.i18n import DICTIONARIES, words
from atlas.page import named_kinds
from atlas.validation import marker_kind


class CatalogTest(unittest.TestCase):
    def test_kinds_and_biomes_are_consistent(self):
        self.assertEqual(LAND_BIOMES, BIOMES.keys() - {OCEAN})
        self.assertEqual(list(BIOMES)[-1], OCEAN)  # the ocean is the last legend row
        for biome in BIOMES.values():
            self.assertRegex(biome.fill + biome.ink, r'^(#[0-9a-f]{6}){2}$')

    def test_every_kind_is_listed_once_with_an_icon(self):
        self.assertEqual(list(KIND_GROUPS), ['places', 'dungeons', 'ores', 'wood', 'plants', 'creatures'])
        self.assertEqual(sum(len(group) for group in KIND_GROUPS.values()), len(KINDS))
        self.assertGreater(len(KINDS), 50)
        for kind, icon in KINDS.items():
            self.assertEqual(marker_kind(kind), kind)
            self.assertFalse(kind.startswith('custom_'), kind)  # that prefix belongs to the kinds a player adds
            self.assertTrue(icon, kind)

    def test_every_kind_has_its_own_name_in_every_language(self):
        for language in DICTIONARIES:
            named = named_kinds(language)
            self.assertEqual(named, {kind: (words(language)[f'kind.{kind}'], icon) for kind, icon in KINDS.items()})
            names = [name for name, _ in named.values()]
            self.assertEqual(len(names), len(set(names)), language)
