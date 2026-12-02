"""Saving what the browser editor does to an area."""
import json

from atlas.datasets import load_datasets, world_state
from atlas.drawing import FILE_KEY, STATE_KEY, write_drawing
from tests.helpers import AREA_FILE, DRAWN_ISLAND, TempDirCase, dataset, drawing


class DrawingTest(TempDirCase):
    def names(self):
        return sorted(f.name for f in self.tmp.iterdir())

    def test_each_new_area_is_a_file_named_after_its_id(self):
        write_drawing(self.tmp, drawing())
        write_drawing(self.tmp, drawing(DRAWN_ISLAND, id='area_2', name='Юг'))
        self.assertEqual(self.names(), [AREA_FILE, 'area_2.json'])
        self.assertEqual(load_datasets(self.tmp), [drawing(), drawing(DRAWN_ISLAND, id='area_2', name='Юг')])

    def test_existing_dataset_is_rewritten_in_its_own_file(self):
        self.put('01_hand.json', dataset())
        changed = dataset(name='Renamed', notes='kept', islands=[DRAWN_ISLAND])
        write_drawing(self.tmp, changed)
        self.assertEqual(self.names(), ['01_hand.json'])
        self.assertEqual(load_datasets(self.tmp), [changed])

    def test_a_page_loaded_before_the_files_changed_cannot_save(self):
        self.put('01_hand.json', dataset())
        seen = world_state(self.tmp)
        write_drawing(self.tmp, dataset(notes='newer', **{STATE_KEY: seen}))
        self.assertNotIn(STATE_KEY, load_datasets(self.tmp)[0])  # the state is not part of the dataset
        for stale in (dataset(name='old page', **{STATE_KEY: seen}), {'id': 'd', 'deleted': True, STATE_KEY: seen},
                      drawing(DRAWN_ISLAND, **{STATE_KEY: seen})):
            with self.assertRaisesRegex(ValueError, 'press Reload', msg=stale):
                write_drawing(self.tmp, stale)
        self.assertEqual(self.names(), ['01_hand.json'])
        self.assertEqual(load_datasets(self.tmp), [dataset(notes='newer')])
        write_drawing(self.tmp, dataset(name='fresh page', **{STATE_KEY: world_state(self.tmp)}))
        self.assertEqual(load_datasets(self.tmp), [dataset(name='fresh page')])

    def test_a_name_written_by_hand_is_kept_whatever_it_is(self):
        for number, name in enumerate(('x' * 200, '', None, 5)):
            file = f'hand_{number}.json'
            self.put(file, dataset(id=file, name=name))
            write_drawing(self.tmp, dataset(id=file, name=name, islands=[DRAWN_ISLAND]))
            self.assertEqual(json.loads((self.tmp / file).read_text(encoding='utf-8'))['islands'], [DRAWN_ISLAND])
            with self.assertRaisesRegex(ValueError, 'Area name'):
                write_drawing(self.tmp, dataset(id=file, name='y' * 81))

    def test_deleting_removes_the_file_of_that_area_only(self):
        self.put('01_hand.json', dataset())
        write_drawing(self.tmp, drawing(DRAWN_ISLAND))
        write_drawing(self.tmp, {'id': 'd', 'deleted': True})
        self.assertEqual(self.names(), [AREA_FILE])
        write_drawing(self.tmp, {'id': 'd', 'deleted': True})
        write_drawing(self.tmp, {'id': 'area_1', 'deleted': True})
        self.assertEqual(self.names(), [])

    def test_rejects_anything_but_a_valid_area(self):
        self.put(AREA_FILE, drawing(DRAWN_ISLAND))
        island = DRAWN_ISLAND
        bad = [[], None, {}, drawing(island, id=5), drawing(island, id=''), drawing(island, bounds=[0, 0, 0, 1]),
               drawing(island, bounds=None), drawing(islands=None), drawing({**island, 'biome': 'lava'}),
               drawing({**island, 'outline': '<script>'}), drawing(island, island), drawing(island, name=''),
               drawing(island, name='x' * 81), drawing(island, name=5), drawing({**island, 'biome': 'lava'}, id='area_2')]
        for doc in bad:
            with self.assertRaises((ValueError, TypeError), msg=doc):
                write_drawing(self.tmp, doc)
        self.assertEqual(self.names(), [AREA_FILE])
        self.assertEqual(load_datasets(self.tmp), [drawing(DRAWN_ISLAND)])

    def test_a_new_file_is_always_a_numbered_area(self):
        self.put('area_7.json', dataset())  # the file of another dataset, not to be taken over
        self.put('markers.json', {'schema_version': 1, 'markers': []})
        for dataset_id in ('area_7', '../escape', 'North Isles', 'markers', 'kinds', 'x' * 200):
            write_drawing(self.tmp, drawing(DRAWN_ISLAND, id=dataset_id))
        self.assertEqual(self.names(), [f'area_{n}.json' for n in (10, 11, 12, 13, 7, 8, 9)] + ['markers.json'])
        self.assertEqual(json.loads((self.tmp / 'area_7.json').read_text(encoding='utf-8')), dataset())
        self.assertEqual(json.loads((self.tmp / 'area_9.json').read_text(encoding='utf-8'))['id'], '../escape')
        self.assertEqual(list(self.tmp.parent.glob('escape*')), [])

    def test_a_deleted_area_comes_back_to_the_file_it_had(self):
        self.put('01 Северные острова (v2).json', dataset(id='North-Isles'))
        self.put('02_other.json', dataset(id='other'))
        write_drawing(self.tmp, {'id': 'North-Isles', 'deleted': True, FILE_KEY: '01 Северные острова (v2).json'})
        self.assertEqual(self.names(), ['02_other.json'])
        write_drawing(self.tmp, dataset(id='North-Isles', **{FILE_KEY: '01 Северные острова (v2).json'}))
        self.assertEqual(self.names(), ['01 Северные острова (v2).json', '02_other.json'])
        self.assertEqual(load_datasets(self.tmp), [dataset(id='North-Isles'), dataset(id='other')])  # in its old place
        text = (self.tmp / '01 Северные острова (v2).json').read_text(encoding='utf-8')
        self.assertNotIn(FILE_KEY, json.loads(text))  # the hint is not part of the dataset

    def test_the_file_named_by_a_request_is_only_a_checked_hint(self):
        self.put('taken.json', dataset())
        self.put('markers.json', {'schema_version': 1, 'markers': []})
        hints = ['Markers.json', 'KINDS.json', '../escape.json', '..\\escape.json', 'sub/escape.json', 'C:escape.json', '.hidden.json', 'taken.json',
                 'markers.json', 'kinds.json', 'notes.txt', '', 5, None, 'x' * 200 + '.json']
        for number, hint in enumerate(hints, 1):
            write_drawing(self.tmp, drawing(DRAWN_ISLAND, id=f'new{number}', **{FILE_KEY: hint}))
        expected = sorted([f'area_{n}.json' for n in range(1, len(hints) + 1)] + ['taken.json', 'markers.json'])
        self.assertEqual(self.names(), expected)
        self.assertEqual(json.loads((self.tmp / 'taken.json').read_text(encoding='utf-8')), dataset())
        self.assertEqual([f.name for f in self.tmp.parent.glob('*escape*')], [])
        # A dataset that has a file stays in it, whatever the request names.
        write_drawing(self.tmp, dataset(name='moved?', **{FILE_KEY: 'elsewhere.json'}))
        self.assertEqual(self.names(), expected)

    def test_a_deleted_area_without_its_file_name_still_comes_back(self):
        self.put('01_hand.json', dataset(id='North-Isles'))
        write_drawing(self.tmp, {'id': 'North-Isles', 'deleted': True})
        write_drawing(self.tmp, dataset(id='North-Isles'))
        self.assertEqual(self.names(), ['area_1.json'])
        self.assertEqual(load_datasets(self.tmp), [dataset(id='North-Isles')])
        write_drawing(self.tmp, {'id': 'North-Isles', 'deleted': True})
        write_drawing(self.tmp, drawing(DRAWN_ISLAND, id='area_5'))
        self.assertEqual(self.names(), ['area_5.json'])  # an area the editor made returns to its own file

    def test_damaged_dataset_file_stops_the_save(self):
        self.put('broken.json', '{broken')
        with self.assertRaisesRegex(ValueError, 'broken.json'):
            write_drawing(self.tmp, drawing(DRAWN_ISLAND))
        self.assertEqual(self.names(), ['broken.json'])
