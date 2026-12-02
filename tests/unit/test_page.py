"""Building the HTML page."""
import re
import unittest
from urllib.parse import unquote

from atlas.catalog import BIOMES, KIND_GROUPS, OCEAN
from atlas.page import build_page, error_page
from tests.helpers import DRAWN_ISLAND, MARKER, dataset, drawing, page_config


class PageTest(unittest.TestCase):
    def test_config_and_static_parts(self):
        page = build_page([dataset()], [MARKER])
        self.assertEqual(page_config(page), {
            'extent': [-55, -65, 230, 220], 'home': [11, 22], 'markers': [MARKER], 'live': False,
            'kindGroups': {title: {kind: list(value) for kind, value in group.items()}
                           for title, group in KIND_GROUPS.items()},
            'customKinds': {},
            'biomes': {key: biome.name for key, biome in BIOMES.items() if key != OCEAN},
            'areas': [],  # a page made to be shared carries no dataset notes
            'state': None,
        })
        self.assertIn('viewBox="-55 -65 230 220"', page)
        self.assertIn('Field atlas · islands: 1', page)
        self.assertIn('<pattern id="pat-ocean"', page)
        self.assertIn('class="legend-row"', page)
        self.assertIn('#map {', page)
        self.assertIn('function paint()', page)
        self.assertTrue(page.startswith('<!doctype html>'))

    def test_icon_is_inlined_without_breaking_the_tag(self):
        href = re.search(r'<link rel="icon" href="data:image/svg\+xml,([^"]+)">', build_page([dataset()], []))[1]
        self.assertTrue(unquote(href).startswith('<svg ') and not re.search(r'[<>\s]', href))

    def test_every_dataset_is_an_area_for_the_editor(self):
        config = page_config(build_page([dataset(), drawing(DRAWN_ISLAND)], [], live=True))
        self.assertEqual(config['areas'], [dataset(), drawing(DRAWN_ISLAND)])

    def test_kinds_of_the_world_reach_the_editor_and_the_map(self):
        data = dataset()
        data['islands'][0]['markers'][0]['kind'] = 'custom_1'
        page = build_page([data], [], {'custom_1': ['Amber', '🟡']})
        self.assertEqual(page_config(page)['customKinds'], {'custom_1': ['Amber', '🟡']})
        self.assertIn('text-anchor="middle">🟡</text>', page)
        self.assertIn('<span>Amber</span>', page)

    def test_empty_world(self):
        page = build_page([], [])
        self.assertEqual(page_config(page)['extent'], [-65, -85, 1130, 870])
        self.assertIn('islands: 0', page)

    def test_live_flag_and_state(self):
        config = page_config(build_page([dataset()], [], live=True, state='abc'))
        self.assertEqual((config['live'], config['state']), (True, 'abc'))

    def test_marker_text_cannot_break_out_of_script(self):
        evil = {**MARKER, 'label': '</script><script>alert(1)</script>&'}
        page = build_page([dataset()], [evil])
        self.assertEqual(page.count('</script>'), 2)
        self.assertEqual(page_config(page)['markers'], [evil])

    def test_inserted_content_is_not_substituted_again(self):
        data = dataset()
        data['islands'][0]['markers'][0]['label'] = '__LAND__'
        page = build_page([data], [{**MARKER, 'label': '__SCRIPT__'}])
        self.assertIn('>__LAND__</text>', page)
        self.assertEqual(page_config(page)['markers'][0]['label'], '__SCRIPT__')

    def test_error_page_escapes(self):
        self.assertIn('<pre>&lt;b&gt; &amp;</pre>', error_page(ValueError('<b> &')))
