"""Loading and validating geography datasets."""
import copy
import json

from atlas.catalog import OCEAN
from atlas.datasets import load_dataset_files, load_datasets, world_state
from atlas.kinds import KINDS_FILE
from atlas.markers import MARKER_FILE
from tests.helpers import MARKER, ROOT, TempDirCase, dataset, markers_doc


class DatasetsTest(TempDirCase):
    def test_loads_sorted_and_skips_marker_file(self):
        self.put('02_b.json', dataset(id='b'))
        self.put('01_a.json', dataset(id='a'))  # same island and marker ids in another dataset are fine
        self.put(MARKER_FILE, markers_doc(MARKER))
        self.put('notes.txt', 'not JSON')
        self.put(KINDS_FILE, {'schema_version': 1, 'kinds': {}})
        self.assertEqual([d['id'] for d in load_datasets(self.tmp)], ['a', 'b'])

    def test_reads_bom(self):
        (self.tmp / 'a.json').write_text(json.dumps(dataset()), encoding='utf-8-sig')
        self.assertEqual(len(load_datasets(self.tmp)), 1)

    def test_minimal_island_without_optional_fields(self):
        self.put('a.json', dataset(islands=[{'id': 'i', 'biome': 'unknown', 'outline': 'M0 0Z'}]))
        self.assertEqual(len(load_datasets(self.tmp)), 1)

    def test_numbered_files_load_in_the_order_they_were_added(self):
        for number in (10, 2, 1):
            self.put(f'area_{number}.json', dataset(id=f'area_{number}'))
        self.put('01_first.json', dataset(id='first'))
        self.assertEqual([d['id'] for d in load_datasets(self.tmp)], ['first', 'area_1', 'area_2', 'area_10'])

    def test_world_state_follows_the_folder_and_its_dataset_files(self):
        self.put('a.json', dataset())
        before = world_state(self.tmp)
        self.assertRegex(before, r'^[0-9a-f]{16}$')
        self.put(MARKER_FILE, markers_doc())
        self.put(KINDS_FILE, {'schema_version': 1, 'kinds': {}})
        self.put('notes.txt', 'x')
        self.assertEqual(world_state(self.tmp), before)  # only datasets count
        self.put('a.json', dataset(name='changed'))
        changed = world_state(self.tmp)
        self.assertNotEqual(changed, before)
        (self.tmp / 'a.json').rename(self.tmp / 'b.json')
        self.assertNotEqual(world_state(self.tmp), changed)
        other = self.tmp / 'other'
        other.mkdir()
        (other / 'a.json').write_text((self.tmp / 'b.json').read_text(encoding='utf-8'), encoding='utf-8')
        (self.tmp / 'b.json').rename(self.tmp / 'a.json')
        self.assertNotEqual(world_state(other), world_state(self.tmp))  # the same files in another world

    def test_load_dataset_files_names_the_files(self):
        self.put('02.json', dataset(id='b'))
        self.put('01.json', dataset(id='a'))
        self.assertEqual([(file.name, data['id']) for file, data in load_dataset_files(self.tmp)], [('01.json', 'a'), ('02.json', 'b')])

    def test_empty_folder_is_an_empty_world(self):
        self.put(MARKER_FILE, markers_doc())
        self.assertEqual(load_datasets(self.tmp), [])

    def test_duplicate_dataset_id_names_second_file(self):
        self.put('01.json', dataset())
        self.put('02.json', dataset())
        with self.assertRaisesRegex(ValueError, '02.json: Duplicate dataset id'):
            load_datasets(self.tmp)

    def test_shipped_data_is_valid(self):
        self.assertTrue(load_datasets(ROOT / 'data'))

    def test_rejects_invalid_datasets(self):
        def island(d):
            return d['islands'][0]

        cases = [
            ('schema version', lambda d: d.update(schema_version=2)),
            ('Invalid dataset id', lambda d: d.update(id='')),
            ('Invalid dataset id', lambda d: d.update(id=5)),
            ('Invalid island id', lambda d: island(d).update(id=1)),
            ('Invalid marker id', lambda d: island(d)['markers'][0].update(id=1)),
            ('list of 2', lambda d: d.update(origin=[1])),
            ('list of 4', lambda d: d.update(bounds=[0, 0, 1])),
            ('bounds', lambda d: d.update(bounds=[0, 0, 0, 5])),
            ('bounds', lambda d: d.update(bounds=[0, 0, 5, -1])),
            ("'islands'", lambda d: d.pop('islands')),
            ("'schema_version'", lambda d: d.pop('schema_version')),
            ('Duplicate island id', lambda d: d['islands'].append(copy.deepcopy(island(d)))),
            ('biome', lambda d: island(d).update(biome=OCEAN)),
            ('SVG path', lambda d: island(d).update(outline='L0 0')),
            ('SVG path', lambda d: island(d).update(outline='M0 0"><script>')),
            ('biome', lambda d: island(d)['regions'][0].update(biome='lava')),
            ('SVG path', lambda d: island(d)['regions'][0].update(path=5)),
            ('list of 4', lambda d: island(d)['regions'][0].update(peaks=[[1, 2, 3]])),
            ('Duplicate marker id', lambda d: island(d)['markers'].append(dict(island(d)['markers'][0]))),
            ('marker kind', lambda d: island(d)['markers'][0].update(kind='Castle!')),
            ('label', lambda d: island(d)['markers'][0].update(label=5)),
            ('number', lambda d: island(d)['markers'][0].update(position=[1, 'a'])),
            ('list of 2', lambda d: island(d)['markers'][0].update(label_offset=[1])),
            ("'position'", lambda d: island(d)['markers'][0].pop('position')),
            ('', lambda d: d.update(islands=5)),            # TypeError
            ('', lambda d: d.update(islands=['text'])),   # TypeError
        ]
        for message, mutate in cases:
            data = dataset()
            mutate(data)
            self.put('bad.json', data)
            with self.assertRaisesRegex(ValueError, f'^bad.json: .*{message}', msg=message):
                load_datasets(self.tmp)

    def test_rejects_broken_json_and_non_objects(self):
        for content in ('{broken', '[]', '"text"'):
            self.put('bad.json', content)
            with self.assertRaisesRegex(ValueError, '^bad.json: ', msg=content):
                load_datasets(self.tmp)
