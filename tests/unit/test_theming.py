"""Themes: every one complete, named, and chosen only if it exists."""
import re
import unittest

from atlas import theming
from atlas.catalog import BIOMES
from atlas.i18n import DICTIONARIES, SOURCE


class ThemeTest(unittest.TestCase):
    def test_every_theme_has_exactly_the_colours_of_the_light_one(self):
        source = theming.THEMES[theming.DEFAULT]['colors']
        self.assertLessEqual({*BIOMES, *(f'{b}-ink' for b in BIOMES)}, source.keys())  # the map is themed too
        for key, theme in theming.THEMES.items():
            self.assertEqual(theme.keys(), {'name', 'scheme', 'colors'}, key)
            self.assertEqual(theme['colors'].keys(), source.keys(), key)
            for name, colour in theme['colors'].items():
                self.assertRegex(colour, r'^#[0-9a-f]{6}$', f'{key}: {name}')
            self.assertIn(theme['scheme'], ('light', 'dark'), key)
            self.assertIsInstance(theme['name'][SOURCE], str, key)

    def test_the_light_theme_is_first_and_the_others_are_named_in_every_language_or_in_english(self):
        self.assertEqual(list(theming.THEMES)[:1], ['light'])
        self.assertEqual(theming.names('ru')['parchment'], 'Старый пергамент')
        for language in DICTIONARIES:
            self.assertEqual(theming.names(language).keys(), theming.THEMES.keys())
        self.assertEqual(theming.names('xx')['dark'], 'Dark')

    def test_css_sets_every_colour_of_every_theme(self):
        css = theming.css()
        for key, theme in theming.THEMES.items():
            block = re.search(rf':root\[data-theme="{key}"\] {{(.*?)}}', css)[1]
            self.assertIn(f'color-scheme: {theme["scheme"]};', block)
            for name, colour in theme['colors'].items():
                self.assertIn(f'--{name}: {colour};', block)

    def test_only_a_theme_there_is_a_file_of_is_known(self):
        self.assertEqual([theming.pick(t) for t in ('dark', 'nope', None, ['dark'], 5)], ['dark'] + ['light'] * 4)
