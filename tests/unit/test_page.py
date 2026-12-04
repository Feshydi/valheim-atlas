"""The scene of a world and the HTML page around it."""
import copy
import re
import unittest
from unittest import mock
from urllib.parse import unquote

from atlas.catalog import BIOMES, KIND_GROUPS, OCEAN
from atlas.datasets import DEFAULT_LABEL_OFFSET
from atlas.kinds import MAX_ICON, MAX_LABEL
from atlas.i18n import DICTIONARIES, names, words
from atlas.page import _extent, build_page, named_kinds, scene
from atlas.svg import render
from atlas.validation import MAX_TEXT
from atlas.world import Snapshot
from tests.helpers import AMBER, DRAWN_ISLAND, dataset, page_config


def snapshot(datasets=(), kinds=None, revision='abc', undo=0, redo=0):
    return Snapshot(list(datasets), kinds or {}, revision, undo, redo)


def labelled(label, **changes):
    """dataset() with the label of its first marker changed."""
    data = dataset(**changes)
    data['islands'][0]['markers'][0]['label'] = label
    return data


class SceneTest(unittest.TestCase):
    def test_scene_carries_the_drawing_and_the_data_behind_it(self):
        shown = scene(snapshot([dataset()], revision='abc', undo=2, redo=1))
        drawn = {key: shown.pop(key) for key in ('land', 'pins', 'legend')}
        self.assertEqual(shown, {
            'revision': 'abc', 'undo': 2, 'redo': 1, 'extent': [-55, -65, 230, 220], 'home': [11, 22], 'count': 1,
            'areas': [dataset()], 'customKinds': {},
        })
        self.assertIn('<g data-dataset="d" transform="translate(10 20)"><g data-island="i">', drawn['land'])
        self.assertIn('<g class="marker" data-kind="home" data-marker="h">', drawn['pins'])
        self.assertEqual(re.findall(r'<span>(.*?)</span>', drawn['legend'])[:2], ['Meadows', 'Mountains'])

    def test_empty_world(self):
        shown = scene(snapshot())
        self.assertEqual((shown['extent'], shown['home'], shown['count'], shown['land'], shown['pins'], shown['areas']),
                         ([-65, -85, 1130, 870], None, 0, '', '', []))
        self.assertEqual(shown['legend'].count('legend-row'), 1)

    def test_kinds_of_the_world_reach_the_editor_and_the_map(self):
        data = dataset()
        data['islands'][0]['markers'][0]['kind'] = 'custom_1'
        shown = scene(snapshot([data], kinds=AMBER))
        self.assertEqual(shown['customKinds'], AMBER)
        self.assertIn('text-anchor="middle">🟡</text>', shown['pins'])
        self.assertIn('<span>Amber</span>', shown['legend'])

    def test_text_of_the_world_is_escaped_in_the_drawing(self):
        data = dataset(id='"><script>x</script>')
        data['islands'][0].update(id='<i>', name='</g><script>')
        data['islands'][0]['markers'][0].update(id='"m"', label='<img src=x onerror=alert(1)>')
        shown = scene(snapshot([data], kinds={'custom_1': ['<b>', '<']}))
        for part in ('land', 'pins', 'legend'):
            self.assertNotRegex(shown[part], r'<script|<img|<i>|<b>|""', part)


class PageTest(unittest.TestCase):
    SHOWN = {'world': 'North', 'worlds': ['North'], 'etag': 'e', **scene(snapshot([dataset(), dataset(id='e', islands=[DRAWN_ISLAND])]))}

    def test_config_and_static_parts(self):
        page = build_page(self.SHOWN)
        self.assertEqual(page_config(page), {
            'live': False, 'language': 'en', 'languages': names(), 'texts': words('en'),
            'theme': 'light', 'themes': {'light': 'Light', 'dark': 'Dark', 'parchment': 'Old parchment'},
            'scale': 1, 'scales': [0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75],
            'kindGroups': {words('en')[f'group.{group}']: {kind: list(named_kinds('en')[kind]) for kind in kinds}
                           for group, kinds in KIND_GROUPS.items()},
            'biomes': {key: words('en')[f'biome.{key}'] for key in BIOMES if key != OCEAN},
            'emptyExtent': _extent(render([], {}, words('en')).bounds), 'labelOffset': DEFAULT_LABEL_OFFSET,
            'limits': {'text': MAX_TEXT, 'kindName': MAX_LABEL, 'kindIcon': MAX_ICON},
            'scene': {**self.SHOWN, 'areas': []},  # a page made to be shared carries no dataset notes
        })
        self.assertTrue(page.startswith('<!doctype html>'))
        self.assertIn('<pattern id="pat-ocean"', page)
        self.assertIn('#map {', page)
        self.assertIn('function paint()', page)
        self.assertNotRegex(page, r'__[A-Z]+__')  # every placeholder of the template was filled
        self.assertIn('<html lang="en" data-theme="light" style="--ui: 1">', page)
        self.assertIn("<title>Valheim — Traveller&#x27;s Atlas</title>", page)

    def test_the_page_speaks_the_language_it_is_made_in(self):
        ru = words('ru')
        page = build_page(scene(snapshot([dataset()]), 'ru'), language='ru')
        config = page_config(page)
        self.assertEqual((config['language'], config['languages'], config['texts']), ('ru', names(), ru))
        self.assertEqual(list(config['kindGroups']), [ru[f'group.{group}'] for group in KIND_GROUPS])
        self.assertEqual(config['kindGroups'][ru['group.places']]['home'], [ru['kind.home'], '🏠'])
        self.assertEqual(config['biomes']['meadows'], ru['biome.meadows'])
        self.assertIn('<html lang="ru" data-theme="light" style="--ui: 1">', page)
        self.assertIn(f'<button id="draw" aria-expanded="false">{ru["tools.draw"]}</button>', page)
        self.assertIn(f'id="fit" title="{ru["tools.fit"]}" aria-label="{ru["tools.fit"]}"', page)  # an icon, named for whoever cannot see it
        self.assertIn(f'<span>{ru["biome.meadows"]}</span>', config['scene']['legend'])
        self.assertNotEqual(ru['tools.draw'], words('en')['tools.draw'])

    def test_every_text_of_the_template_is_filled_in_and_escaped(self):
        for language in DICTIONARIES:
            self.assertNotIn('{{', build_page(self.SHOWN, language=language), language)
        evil = {**DICTIONARIES['ru'], 'tools.draw': '<b>"x"</b> {{tools.home}} __SCRIPT__'}
        with mock.patch.dict(DICTIONARIES, ru=evil):
            page = build_page(self.SHOWN, language='ru')
        self.assertIn('<button id="draw" aria-expanded="false">&lt;b&gt;&quot;x&quot;&lt;/b&gt; {{tools.home}} __SCRIPT__</button>', page)
        self.assertEqual(page.count('function paint()'), 1)

    def test_live_page_carries_the_areas_for_the_editor(self):
        shown = copy.deepcopy(self.SHOWN)
        self.assertEqual(page_config(build_page(shown, live=True)), {**page_config(build_page(shown)), 'live': True, 'scene': shown})
        self.assertEqual(shown, self.SHOWN)  # leaving the areas out of a shared page does not take them from the caller

    def test_a_world_that_cannot_be_shown_still_gets_a_page(self):
        shown = {'world': 'North', 'worlds': ['North'], 'etag': 'e', 'error': '01.json: <b>broken</b>'}
        for live in (False, True):
            page = build_page(shown, live=live)
            self.assertEqual(page_config(page)['scene'], {**shown, **({} if live else {'areas': []})})
            self.assertNotIn('<b>broken', page)

    def test_icon_is_inlined_without_breaking_the_tag(self):
        href = re.search(r'<link rel="icon" href="data:image/svg\+xml,([^"]+)">', build_page(self.SHOWN))[1]
        self.assertTrue(unquote(href).startswith('<svg ') and not re.search(r'[<>\s]', href))

    def test_no_text_of_the_world_can_break_out_of_the_script(self):
        evil = '</script><script>alert(1)</script><!-- & \u2028 \'"'
        shown = scene(snapshot([labelled(evil, name=evil, notes=evil)], {'custom_1': [evil[:40], '<']}))
        shown.update(world=evil, worlds=[evil], error=evil)
        plain = build_page(scene(snapshot()), live=True)
        page = build_page(shown, live=True)
        for token in ('</script', '<script', '<!--', '\u2028'):
            self.assertEqual(page.count(token), plain.count(token), token)
        self.assertEqual(page_config(page)['scene'], shown)

    def test_inserted_content_is_not_substituted_again(self):
        shown = scene(snapshot([labelled('__CONFIG__ __STYLE__ __NOPE__', name='__SCRIPT__')]))
        page = build_page(shown, live=True)
        self.assertEqual(page_config(page)['scene'], shown)
        self.assertEqual(page.count('function paint()'), 1)
