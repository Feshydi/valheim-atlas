"""What a dataset document must look like."""
import copy
import unittest

from atlas.catalog import OCEAN
from atlas.datasets import validate_dataset
from tests.helpers import DRAWN_ISLAND, dataset


def island(d):
    return d['islands'][0]


def region(d):
    return island(d)['regions'][0]


def marker(d):
    return island(d)['markers'][0]


class DatasetsTest(unittest.TestCase):
    def test_a_valid_dataset_is_returned_as_it_is(self):
        good = [
            dataset(),
            dataset(islands=[]),
            dataset(islands=[{'id': 'i', 'biome': 'unknown', 'outline': 'M0 0Z'}]),
            dataset(islands=[DRAWN_ISLAND], name=' North ', notes={'kept': [None, True]}),
            dataset(id=' ../odd id ', name='x' * 120, origin=[-1e8, 1e8], bounds=[0.5, -3, 1e-9, 1e8]),
            dataset(islands=[{**island(dataset()), 'name': 'y' * 120, 'markers': [], 'regions': []}]),
            dataset(islands=[{**DRAWN_ISLAND, 'markers': [{**marker(dataset()), 'done': True}, {**marker(dataset()), 'id': 'x', 'done': False}]}]),
        ]
        for doc in good:
            before = copy.deepcopy(doc)
            self.assertIs(validate_dataset(doc), doc)
            self.assertEqual(doc, before)

    def test_ids_are_unique_within_a_dataset(self):
        cases = [
            ('Duplicate island id: i', lambda d: d['islands'].append(copy.deepcopy(island(d)))),
            ('Duplicate marker id: h', lambda d: island(d)['markers'].append(dict(marker(d)))),
            ('Duplicate marker id: h', lambda d: d['islands'].append({**DRAWN_ISLAND, 'markers': [dict(marker(d))]})),
        ]
        for message, mutate in cases:
            doc = dataset()
            mutate(doc)
            with self.assertRaisesRegex(ValueError, message):
                validate_dataset(doc)

    def test_every_invalid_dataset_is_a_value_error(self):
        cases = [
            ('schema version', lambda d: d.update(schema_version=2)),
            ('schema version', lambda d: d.update(schema_version='1')),
            ('schema version', lambda d: d.update(schema_version=None)),
            ('schema version', lambda d: d.update(schema_version=True)),
            ('schema version', lambda d: d.update(schema_version=1.0)),
            ('"schema_version"', lambda d: d.pop('schema_version')),
            ('"id"', lambda d: d.pop('id')),
            ('Dataset id', lambda d: d.update(id='')),
            ('Dataset id', lambda d: d.update(id=5)),
            ('Dataset id', lambda d: d.update(id=None)),
            ('Dataset id', lambda d: d.update(id=['d'])),
            ('Dataset id', lambda d: d.update(id='x' * 121)),
            ('Area name', lambda d: d.update(name='')),
            ('Area name', lambda d: d.update(name='   ')),
            ('Area name', lambda d: d.update(name='x' * 121)),
            ('Area name', lambda d: d.update(name=None)),
            ('Area name', lambda d: d.update(name=5)),
            ('Area name', lambda d: d.update(name=['North'])),
            ('"origin"', lambda d: d.pop('origin')),
            ('list of 2', lambda d: d.update(origin=[1])),
            ('list of 2', lambda d: d.update(origin=None)),
            ('list of 2', lambda d: d.update(origin={'x': 1, 'y': 2})),
            ('number', lambda d: d.update(origin=[1, '2'])),
            ('number', lambda d: d.update(origin=[1, None])),
            ('number', lambda d: d.update(origin=[1, [2]])),
            ('number', lambda d: d.update(origin=[True, 0])),
            ('number', lambda d: d.update(origin=[0, 1e9])),
            ('number', lambda d: d.update(origin=[float('nan'), 0])),
            ('"bounds"', lambda d: d.pop('bounds')),
            ('list of 4', lambda d: d.update(bounds=[0, 0, 1])),
            ('list of 4', lambda d: d.update(bounds=None)),
            ('list of 4', lambda d: d.update(bounds='0011')),
            ('number', lambda d: d.update(bounds=[0, 0, '1', 1])),
            ('bounds', lambda d: d.update(bounds=[0, 0, 0, 5])),
            ('bounds', lambda d: d.update(bounds=[0, 0, 5, -1])),
            ('"islands"', lambda d: d.pop('islands')),
            ('"islands" must be a list', lambda d: d.update(islands=None)),
            ('"islands" must be a list', lambda d: d.update(islands=5)),
            ('"islands" must be a list', lambda d: d.update(islands={'i': {}})),
            ('"islands" must be a list', lambda d: d.update(islands='text')),
            ('"id"', lambda d: d.update(islands=['text'])),
            ('"id"', lambda d: d.update(islands=[None])),
            ('"id"', lambda d: d.update(islands=[[]])),
            ('"id"', lambda d: d.update(islands=[{}])),
            ('Island id', lambda d: island(d).update(id=1)),
            ('Island id', lambda d: island(d).update(id='')),
            ('Island id', lambda d: island(d).update(id=None)),
            ('Island id', lambda d: island(d).update(id=['i'])),
            ('Island name', lambda d: island(d).update(name='')),
            ('Island name', lambda d: island(d).update(name='x' * 121)),
            ('Island name', lambda d: island(d).update(name=None)),
            ('Island name', lambda d: island(d).update(name=5)),
            ('"biome"', lambda d: island(d).pop('biome')),
            ('biome', lambda d: island(d).update(biome=OCEAN)),
            ('biome', lambda d: island(d).update(biome=None)),
            ('biome', lambda d: island(d).update(biome=5)),
            ('biome', lambda d: island(d).update(biome=['meadows'])),
            ('biome', lambda d: region(d).update(biome={'meadows': 1})),
            ('"points"', lambda d: island(d).update(points=None)),
            ('"points"', lambda d: island(d).update(points=[[0, 0], [1, 1]])),
            ('"points"', lambda d: island(d).update(points='0 0 1 1 2 2')),
            ('list of 2', lambda d: island(d).update(points=[[0, 0], [1, 1], [2]])),
            ('number', lambda d: island(d).update(points=[[0, 0], [1, 1], [2, 'x']])),
            ('"points"', lambda d: region(d).update(points={})),
            ('"points"', lambda d: region(d).update(points=[])),
            ('list of 2', lambda d: region(d).update(points=[[0, 0], [1, 1], None])),
            ('"outline"', lambda d: island(d).pop('outline')),
            ('SVG path', lambda d: island(d).update(outline='L0 0')),
            ('SVG path', lambda d: island(d).update(outline='M0 0"><script>')),
            ('SVG path', lambda d: island(d).update(outline=None)),
            ('SVG path', lambda d: island(d).update(outline=['M0 0'])),
            ('"regions" must be a list', lambda d: island(d).update(regions=None)),
            ('"regions" must be a list', lambda d: island(d).update(regions={})),
            ('"regions" must be a list', lambda d: island(d).update(regions='text')),
            ('"biome"', lambda d: island(d).update(regions=['text'])),
            ('"biome"', lambda d: island(d).update(regions=[None])),
            ('"biome"', lambda d: island(d).update(regions=[[]])),
            ('biome', lambda d: region(d).update(biome='lava')),
            ('biome', lambda d: region(d).update(biome=OCEAN)),
            ('"path"', lambda d: region(d).pop('path')),
            ('SVG path', lambda d: region(d).update(path=5)),
            ('SVG path', lambda d: region(d).update(path='')),
            ('"peaks" must be a list', lambda d: region(d).update(peaks=None)),
            ('"peaks" must be a list', lambda d: region(d).update(peaks={})),
            ('list of 4', lambda d: region(d).update(peaks=[[1, 2, 3]])),
            ('list of 4', lambda d: region(d).update(peaks=[None])),
            ('list of 4', lambda d: region(d).update(peaks=['1234'])),
            ('list of 4', lambda d: region(d).update(peaks=[{}])),
            ('number', lambda d: region(d).update(peaks=[[1, 2, 3, 'x']])),
            ('"markers" must be a list', lambda d: island(d).update(markers=None)),
            ('"markers" must be a list', lambda d: island(d).update(markers={})),
            ('"id"', lambda d: island(d).update(markers=['text'])),
            ('"id"', lambda d: island(d).update(markers=[None])),
            ('"id"', lambda d: island(d).update(markers=[[]])),
            ('Marker id', lambda d: marker(d).update(id=1)),
            ('Marker id', lambda d: marker(d).update(id='')),
            ('Marker id', lambda d: marker(d).update(id=['h'])),
            ('"position"', lambda d: marker(d).pop('position')),
            ('list of 2', lambda d: marker(d).update(position=None)),
            ('number', lambda d: marker(d).update(position=[1, 'a'])),
            ('list of 2', lambda d: marker(d).update(label_offset=[1])),
            ('list of 2', lambda d: marker(d).update(label_offset=None)),
            ('"kind"', lambda d: marker(d).pop('kind')),
            ('marker kind', lambda d: marker(d).update(kind='Castle!')),
            ('marker kind', lambda d: marker(d).update(kind=None)),
            ('marker kind', lambda d: marker(d).update(kind=['home'])),
            ('"label"', lambda d: marker(d).pop('label')),
            ('Marker label', lambda d: marker(d).update(label=5)),
            ('Marker label', lambda d: marker(d).update(label='')),
            ('Marker label', lambda d: marker(d).update(label=' ')),
            ('Marker label', lambda d: marker(d).update(label='x' * 121)),
            ('Marker label', lambda d: marker(d).update(label=None)),
            ('"done" must be true or false', lambda d: marker(d).update(done='yes')),
            ('"done" must be true or false', lambda d: marker(d).update(done=1)),
            ('"done" must be true or false', lambda d: marker(d).update(done=None)),
        ]
        for number, (message, mutate) in enumerate(cases):
            doc = dataset()
            mutate(doc)
            with self.assertRaisesRegex(ValueError, message, msg=f'case {number}: {message}'):
                validate_dataset(doc)

    def test_anything_but_an_object_is_a_value_error(self):
        for bad in (None, [], [dataset()], 'text', 5, True):
            with self.assertRaisesRegex(ValueError, 'Missing "schema_version"', msg=repr(bad)):
                validate_dataset(bad)
