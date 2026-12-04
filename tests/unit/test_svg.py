"""SVG rendering."""
import re
import unittest

from atlas.catalog import BIOMES, LAND_BIOMES
from atlas.i18n import words
from atlas.page import named_kinds
from atlas.svg import patterns, render
from tests.helpers import dataset


def draw(datasets, added=None, language='en'):
    return render(datasets, {**named_kinds(language), **(added or {})}, words(language))


class SvgTest(unittest.TestCase):
    def test_patterns_exist_for_every_biome(self):
        svg = patterns()
        for key in BIOMES:
            self.assertIn(f'<pattern id="pat-{key}"', svg)
            self.assertIn(f'var(--{key}-ink)', svg)
        self.assertEqual((svg.count('<pattern'), svg.count('</pattern>')), (len(BIOMES), len(BIOMES)))

    def test_scene_geometry(self):
        scene = draw([dataset()])
        self.assertEqual(scene.bounds, [10, 20, 100, 50])
        self.assertEqual(scene.home, [11, 22])
        self.assertEqual(scene.island_count, 1)
        self.assertEqual(scene.land.count('<g data-dataset="d" transform="translate(10 20)">'), 1)
        self.assertEqual(scene.markers.count('<g data-dataset="d" transform="translate(10 20)">'), 1)

    def test_empty_areas_do_not_stretch_the_map(self):
        empty = dataset(id='far', origin=[9000, 9000], islands=[])
        self.assertEqual(draw([dataset(), empty]).bounds, [10, 20, 100, 50])
        self.assertEqual(draw([empty]).bounds, [0, 0, 1000, 700])

    def test_empty_world_has_a_sheet_and_the_ocean(self):
        scene = draw([])
        self.assertEqual((scene.land, scene.markers, scene.home, scene.island_count), ('', '', None, 0))
        self.assertEqual(scene.bounds, [0, 0, 1000, 700])
        self.assertEqual(scene.legend.count('legend-row'), 1)

    def test_bounds_cover_all_datasets_and_first_home_wins(self):
        far = dataset(id='far', origin=[-500, 300], bounds=[10, 10, 50, 500])
        far['islands'][0]['markers'][0]['position'] = [7, 7]
        scene = draw([far, dataset()])
        self.assertEqual(scene.bounds, [-490, 20, 600, 790])
        self.assertEqual(scene.home, [-493, 307])
        self.assertEqual(scene.island_count, 2)
        self.assertIn('id="clip-0-0"', scene.land)
        self.assertIn('id="clip-1-0"', scene.land)

    def test_no_home(self):
        data = dataset(islands=[{'id': 'i', 'biome': 'plains', 'outline': 'M0 0Z'}])
        scene = draw([data])
        self.assertIsNone(scene.home)
        self.assertEqual(scene.markers, '<g data-dataset="d" transform="translate(10 20)"></g>')
        self.assertIn('<title>i</title>', scene.land)  # without a name the id is shown

    def test_island_layers(self):
        land = draw([dataset()]).land
        self.assertIn('<g data-island="i"><title>Island &lt;1&gt;</title>', land)
        self.assertEqual([land.count(f'<g data-region="{i}">') for i in range(3)], [1, 1, 0])
        self.assertIn(f'<path d="M0 0 L10 0 L10 10Z" style="fill: var(--meadows)"/>', land)
        self.assertIn('fill="url(#pat-meadows)"', land)
        self.assertIn('<g clip-path="url(#clip-0-0)">', land)
        self.assertIn('style="stroke: var(--swamp-ink)" stroke-width="1.7"', land)
        self.assertIn('fill="url(#pat-swamp)"', land)

    def test_drawn_peaks_replace_mountain_texture(self):
        land = draw([dataset()]).land
        self.assertNotIn('url(#pat-mountains)', land)
        self.assertIn(f'<path d="M-2 6 L1 2 L4 6Z" style="fill: var(--mountains-ink)"/>', land)
        data = dataset()
        del data['islands'][0]['regions'][0]['peaks']
        self.assertIn('url(#pat-mountains)', draw([data]).land)

    def test_markers(self):
        markers = draw([dataset()]).markers
        # A marker with its own icon and the default label offset [0, 30].
        self.assertIn('<g class="marker" data-kind="home" data-marker="h"><title>Hut</title><path d="M1 2 L1 32"', markers)
        self.assertIn('fill="#c77950"', markers)
        # A marker without a drawing of its own: the emoji of its kind, label escaped, custom offset.
        self.assertIn('data-kind="resource" data-marker="r"><title>&lt;b&gt;&amp;&quot;</title><path d="M5 6 L15 -14"', markers)
        self.assertIn('<circle r="13"', markers)
        self.assertIn('text-anchor="middle">⛏️</text>', markers)
        self.assertNotIn('<circle r="8"', markers)
        self.assertIn('>&lt;b&gt;&amp;&quot;</text>', markers)
        self.assertNotIn('<b>', markers)
        self.assertIn('width="66"', markers)  # minimum label box width
        self.assertNotIn('done', markers)

    def test_a_completed_marker_is_dimmed_crossed_and_struck_through(self):
        data = dataset()
        data['islands'][0]['markers'][1]['done'] = True
        data['islands'][0]['markers'][0]['done'] = False
        markers = draw([data]).markers
        self.assertIn('<g class="marker" data-kind="home" data-marker="h"><title>', markers)
        self.assertIn('<g class="marker done" data-kind="resource" data-marker="r" opacity=".55"><title>', markers)
        self.assertEqual(markers.count('<path d="M-10 -10 L10 10 M10 -10 L-10 10" style="stroke: var(--danger)" stroke-width="2.8"/></g>'), 1)
        self.assertEqual(markers.count('text-decoration="line-through">&lt;b&gt;&amp;&quot;</text>'), 1)
        self.assertEqual(markers.count('line-through'), 1)

    def test_unknown_and_added_kinds(self):
        data = dataset()
        data['islands'][0]['markers'] = [{'id': k, 'kind': k, 'label': k, 'position': [0, 0]} for k in ('zzz', 'custom_1')]
        scene = draw([data], {'custom_1': ['<Amber>', '<']})
        self.assertIn('<circle r="8"', scene.markers)  # a plain pin for a kind nobody knows
        self.assertIn('text-anchor="middle">&lt;</text>', scene.markers)
        self.assertEqual(re.findall(r'<span>(.*?)</span>', scene.legend)[-2:], ['&lt;Amber&gt;', 'Other location'])

    def test_legend_lists_marker_icons_on_the_map(self):
        data = dataset()
        kinds = ['dock', 'spawn', 'home', 'copper', 'danger']
        data['islands'][0]['markers'] = [{'id': k, 'kind': k, 'label': k, 'position': [0, 0]} for k in kinds]
        legend = draw([data]).legend
        self.assertEqual(re.findall(r'<span>(.*?)</span>', legend)[-5:], ['Base', 'Sacrificial Stones', 'Dock', 'Danger', 'Copper'])
        self.assertEqual(legend.count('<svg class="icon"'), 5)
        data['islands'][0]['markers'] = []
        self.assertNotIn('class="icon"', draw([data]).legend)

    def test_legend_lists_only_used_biomes_in_catalog_order(self):
        def names(scene):
            return re.findall(r'<span>(.*?)</span>', scene.legend.split('<svg class="icon"')[0])

        self.assertEqual(names(draw([dataset()])), ['Meadows', 'Mountains', 'Swamp', 'Ocean'])
        everything = dataset()
        everything['islands'][0]['regions'] = [{'biome': b, 'path': 'M0 0Z'} for b in LAND_BIOMES]
        scene = draw([everything])
        self.assertEqual(names(scene), [words('en')[f'biome.{key}'] for key in BIOMES])
        for key in BIOMES:
            self.assertIn(f'style="fill: var(--{key})"/><rect width="58" height="46" fill="url(#pat-{key})"/>', scene.legend)

    def test_legend_speaks_the_language_it_is_given(self):
        data = dataset()
        data['islands'][0]['markers'][0]['kind'] = 'zzz'
        ru, en = words('ru'), words('en')
        for key in ('biome.meadows', 'biome.ocean', 'kind.resource', 'legend.other'):
            self.assertNotEqual(ru[key], en[key], key)
        legend = re.findall(r'<span>(.*?)</span>', draw([data], language='ru').legend)
        self.assertEqual([legend[0], legend[3]], [ru['biome.meadows'], ru['biome.ocean']])
        self.assertEqual(legend[-2:], [ru['kind.resource'], ru['legend.other']])
