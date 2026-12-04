"""Worlds on disk: reading them, and the one way they are changed."""
import copy
import json
import os
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from atlas.storage import LOCK_FILE, MAX_FILE, write_bytes
from atlas.world import HISTORY_LIMIT, Conflict, NotFound, Snapshot, World, Worlds, world_name
from tests.helpers import AMBER, BAD_WORLD_NAMES, DRAWN_ISLAND, MARKER, ROOT, TempDirCase, WorldCase, dataset, kinds_doc, markers_doc, tree

# A valid dataset nobody would write this way: undo has to bring back these very bytes.
HAND_WRITTEN = (b'\xef\xbb\xbf{\r\n\t"islands": [],\t"bounds":[0,0,1.0,1e0]  ,\r\n'
                b' "origin":[ 0, 0 ], "id": "odd", "note": "\\u00e9", "schema_version": 1}')
ODD_FILES = {'-odd+name.json': HAND_WRITTEN,
             'Северные острова (v2).json': json.dumps(dataset(id='north', name='Север')).encode('ascii')}
MINIMAL = {'schema_version': 1, 'id': 'minimal', 'origin': [0, 0], 'bounds': [0, 0, 1, 1],
           'islands': [{'id': 'i', 'biome': 'unknown', 'outline': 'M0 0Z'}]}
RESERVED = dataset(file='../../escape.json', state='deleted', deleted=True, world='Other', base='0' * 16, op='delete_area',
                   area={'id': 'x'}, markers=[], kinds={}, revision='r', undo=1, name='Kept')


def changes():
    """One valid change of every kind for a world that holds dataset() and MARKER and has a step to undo and one to redo."""
    return {'area': {'area': dataset(name='Mine')}, 'new_area': {'name': 'New'}, 'delete_area': {'id': 'd'},
            'marker': {'marker': MARKER}, 'delete_marker': {'id': 'm_1'}, 'new_kind': {'label': 'Amber', 'icon': '🟡'}, 'undo': {}, 'redo': {}}


# What can happen to a world between the moment a page read it and the moment the page saves.
ELSEWHERE = {
    'a marker saved by another page': lambda t: t.change('marker', marker={**MARKER, 'label': 'Theirs'}),
    'a kind added by another page': lambda t: t.change('new_kind', label='Guck', icon='🟢'),
    'an area saved by another page': lambda t: t.change('area', area=dataset(name='Theirs')),
    'an area added by another page': lambda t: t.change('new_area', name='Theirs'),
    'a step undone by another page': lambda t: t.change('undo'),
    'a dataset edited by hand': lambda t: t.put('01.json', dataset(notes='by hand')),
    'a dataset added by hand': lambda t: t.put('02.json', dataset(id='second')),
    'a dataset renamed by hand': lambda t: (t.tmp / '01.json').rename(t.tmp / '1.json'),
    'markers edited by hand': lambda t: t.put('markers.json', markers_doc({**MARKER, 'label': 'By hand'})),
    'kinds edited by hand': lambda t: t.put('kinds.json', kinds_doc()),
}


class ReadTest(WorldCase):
    def test_empty_folder_is_an_empty_world(self):
        self.put('notes.txt', 'not a dataset')
        snapshot = self.world.read()
        self.assertEqual(snapshot, Snapshot([], [], {}, snapshot.revision, 0, 0))
        self.assertRegex(snapshot.revision, r'^[0-9a-f]{16}$')

    def test_every_json_file_but_the_two_fixed_ones_is_a_dataset_in_natural_order(self):
        for number in (10, 2, 1):
            self.put(f'area_{number}.json', dataset(id=f'area_{number}'))  # the same island and marker ids are fine
        self.put('01_first.json', dataset(id='first'))
        (self.tmp / 'bom.json').write_text(json.dumps(dataset(id='bom')), encoding='utf-8-sig')
        self.put('markers.json', markers_doc(MARKER))
        self.put('kinds.json', kinds_doc({'custom_1': [' Amber ', '🟡']}))
        snapshot = self.world.read()
        self.assertEqual([d['id'] for d in snapshot.datasets], ['first', 'area_1', 'area_2', 'area_10', 'bom'])
        self.assertEqual(snapshot.datasets[0], dataset(id='first'))
        self.assertEqual((snapshot.markers, snapshot.kinds, snapshot.undo, snapshot.redo), ([MARKER], AMBER, 0, 0))

    def test_the_fixed_files_are_never_datasets_whatever_their_case(self):
        self.put('Markers.json', markers_doc(MARKER))
        self.put('KINDS.JSON', kinds_doc())
        self.assertEqual(self.world.read().datasets, [])
        self.change('marker', marker={**MARKER, 'label': 'Saved'})
        snapshot = self.world.read()
        self.assertEqual((snapshot.datasets, snapshot.markers), ([], [{**MARKER, 'label': 'Saved'}]))
        self.assertEqual(sorted(self.files()), ['KINDS.JSON', 'Markers.json'])

    def test_revision_follows_the_names_and_bytes_of_every_json_file(self):
        self.put('a.json', dataset())
        seen = [self.world.stamp()[0]]
        edits = [
            lambda: self.put('notes.txt', 'x'),  # the only one that changes nothing
            lambda: self.put('a.json', dataset(notes='changed')),
            lambda: self.put('a.json', json.dumps(dataset(notes='changed')) + ' '),
            lambda: (self.tmp / 'a.json').rename(self.tmp / 'b.json'),
            lambda: self.put('markers.json', markers_doc()),
            lambda: self.put('markers.json', markers_doc(MARKER)),
            lambda: self.put('kinds.json', kinds_doc()),
            lambda: self.put('broken.json', '{broken'),
            lambda: self.put('broken.json', dataset(id='mended')),
            lambda: self.change('delete_marker', id='m_1'),
            lambda: self.change('new_kind', label='Guck', icon='🟢'),
            lambda: self.change('area', area=dataset(name='changed')),
        ]
        for edit in edits:
            edit()
            seen.append(self.world.stamp()[0])
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(len(set(seen)), len(edits))
        self.assertEqual(self.world.read().revision, seen[-1])
        self.assertEqual(World(self.tmp).stamp(), (seen[-1], 0, 0))  # the revision is of the files, not of who looks
        (self.tmp / 'broken.json').unlink()
        self.put('broken.json', dataset(id='mended'))
        self.assertEqual(self.world.stamp()[0], seen[-1])  # and not of when they were written

    def test_a_hand_edit_that_keeps_the_size_is_noticed(self):
        self.put('a.json', dataset(notes='0000'))
        seen = [self.world.stamp()[0]]
        for number in range(1, 30):
            self.put('a.json', dataset(notes=f'{number:04}'))
            seen.append(self.world.stamp()[0])
        self.assertEqual(len(set(seen)), len(seen))

    def test_asking_for_the_revision_reads_only_files_that_changed(self):
        for name in ('a.json', 'b.json', 'markers.json'):
            self.put(name, dataset(id=name))
        with mock.patch.object(Path, 'read_bytes', autospec=True, side_effect=Path.read_bytes) as read_bytes:
            first = self.world.stamp()
            self.assertEqual(read_bytes.call_count, 3)
            read_bytes.reset_mock()
            self.assertEqual(self.world.stamp(), first)
            read_bytes.assert_not_called()
            self.put('b.json', dataset(id='b', notes='longer now'))
            self.assertNotEqual(self.world.stamp(), first)
            self.assertEqual([call.args[0].name for call in read_bytes.call_args_list], ['b.json'])

    def test_our_own_writes_always_change_the_revision(self):
        def unnoticeable(path, data):
            """Writes so that size and time of change stay as they were."""
            before = path.stat()
            write_bytes(path, data)
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))

        self.put('01.json', dataset())
        self.change('area', area=dataset(name='v1'))  # from here on every write is of the same size
        seen = [self.world.stamp()[0]]
        with mock.patch('atlas.world.write_bytes', side_effect=unnoticeable):
            for op, payload in (('area', {'area': dataset(name='v2')}), ('undo', {}), ('redo', {})):
                self.change(op, **payload)
                seen.append(self.world.stamp()[0])
                self.assertEqual(World(self.tmp).stamp()[0], seen[-1], op)
        self.assertEqual(len(set(seen)), 2)
        self.assertNotEqual(seen[0], seen[1])

    def test_a_file_too_large_to_be_a_document_is_never_read(self):
        self.put('01.json', dataset())
        for name in ('big.json', 'markers.json'):
            self.put(name, b' ' * MAX_FILE + b'{}')
            before = self.files()
            with mock.patch.object(Path, 'read_bytes', autospec=True, side_effect=Path.read_bytes) as read_bytes:
                revision = self.world.stamp()[0]
                self.assertNotIn(name, [call.args[0].name for call in read_bytes.call_args_list])
            with self.assertRaises(ValueError) as caught:
                self.world.read()
            self.assertEqual(str(caught.exception), f'{name}: Larger than {MAX_FILE} bytes')
            with self.assertRaisesRegex(ValueError, f'^{name}: Larger than'):
                self.change('new_area', name='New')
            self.put(name, b' ' * MAX_FILE + b'{} ')
            self.assertNotEqual(self.world.stamp()[0], revision, name)
            self.assertEqual(self.files().keys(), before.keys())
            (self.tmp / name).unlink()
        self.assertEqual(self.world.read().datasets, [dataset()])

    def test_a_folder_named_like_a_document_is_not_one(self):
        self.put('01.json', dataset())
        for name in ('folder.json', 'area_1.json'):
            (self.tmp / name).mkdir()
        self.assertEqual(self.world.read().datasets, [dataset()])
        self.assertEqual(self.change('new_area', name='New'), {'area': 'area_2'})
        self.assertEqual(self.change('new_kind', label='Amber', icon='🟡'), {'kind': 'custom_1'})

    def test_names_with_digits_of_other_scripts_sort_without_trouble(self):
        names = ['1²3.json', '1٣.json', '2.json', '١.json', '10.json', '²².json']
        for name in names:
            self.put(name, dataset(id=name))
        found = [d['id'] for d in self.world.read().datasets]
        self.assertEqual(sorted(found), sorted(names))
        self.assertLess(found.index('2.json'), found.index('10.json'))
        self.assertEqual(self.change('new_area', name='New'), {'area': 'area_1'})

    def test_errors_name_the_file_and_such_a_world_is_not_changed(self):
        island = {**DRAWN_ISLAND, 'biome': 'lava'}
        cases = [
            ('bad.json', '{broken', 'Expecting'),
            ('bad.json', b'\xff\xfe', 'utf-8'),
            ('bad.json', '', 'Expecting'),
            ('bad.json', '[]', 'Missing "schema_version"'),
            ('bad.json', 'null', 'Missing "schema_version"'),
            ('bad.json', dataset(id='b', schema_version=2), 'Unsupported schema version'),
            ('bad.json', dataset(id='b', bounds=[0, 0, 0, 0]), 'bounds'),
            ('bad.json', dataset(id='b', name=''), 'Area name must be 1 to 120 characters'),
            ('bad.json', dataset(id='b', islands=[island]), 'Unknown land biome'),
            ('bad.json', dataset(id='b', islands=None), '"islands" must be a list'),
            ('Ёж (2) bad.json', dataset(id='b', origin=[1e9, 0]), 'Invalid number'),
            ('zz.json', dataset(), 'Duplicate dataset id: d'),
            ('markers.json', '{broken', 'Expecting'),
            ('markers.json', '[]', '(Missing|Unsupported)'),
            ('markers.json', {'schema_version': 2, 'markers': []}, '(Missing|Unsupported)'),
            ('markers.json', {'schema_version': 1}, '(Missing|Unsupported)'),
            ('markers.json', {'schema_version': 1, 'markers': {}}, 'Invalid list of markers'),
            ('markers.json', markers_doc({**MARKER, 'kind': 'Nope!'}), 'Invalid marker kind'),
            ('markers.json', markers_doc(MARKER, MARKER), 'Duplicate marker id'),
            ('kinds.json', '{broken', 'Expecting'),
            ('kinds.json', '[]', '(Missing|Unsupported)'),
            ('kinds.json', {'schema_version': 1, 'kinds': []}, 'Invalid table of marker kinds'),
            ('kinds.json', kinds_doc({'home': ['Base', '🏠']}), 'Invalid marker kind: home'),
            ('kinds.json', kinds_doc({'custom_1': ['', '🟡']}), 'Kind name must be'),
        ]
        self.put('01.json', dataset())
        for name, content, message in cases:
            self.put(name, content)
            before = self.files()
            with self.assertRaises(ValueError, msg=(name, content)) as caught:
                self.world.read()
            self.assertRegex(str(caught.exception), f'^{re.escape(name)}: .*{message}', (name, content))
            for op, payload in changes().items():
                with self.assertRaises(ValueError, msg=(name, content, op)) as caught:
                    self.change(op, **payload)
                self.assertNotIsInstance(caught.exception, Conflict)
                self.assertTrue(str(caught.exception).startswith(f'{name}: '), (name, content, op))
                self.assertEqual(str(caught.exception).count(f'{name}:'), 1, (name, content, op))
            self.assertEqual(self.files(), before, (name, content))
            self.assertRegex(self.world.stamp()[0], r'^[0-9a-f]{16}$')  # still cheap to ask, whatever the files hold
            (self.tmp / name).unlink()
        self.assertEqual(self.world.read().datasets, [dataset()])


class ChangeTest(WorldCase):
    def fresh(self):
        """The world holding dataset() and MARKER, with one step to undo and one to redo; returns its revision."""
        for file in self.tmp.iterdir():
            file.unlink()
        self.world = World(self.tmp)
        self.put('01.json', dataset())
        self.put('markers.json', markers_doc(MARKER))
        self.change('area', area=dataset(name='v1'))
        self.change('area', area=dataset(name='v2'))
        self.change('undo')
        revision, *history = self.world.stamp()
        self.assertEqual(history, [1, 1])
        return revision

    def test_an_area_is_rewritten_in_its_own_file(self):
        self.put('01 hand.json', dataset())
        self.put('02.json', dataset(id='other'))
        changed = dataset(name='Renamed', notes='kept', islands=[DRAWN_ISLAND])
        self.assertEqual(self.change('area', area=changed), {})
        self.assertEqual(sorted(self.files()), ['01 hand.json', '02.json'])
        self.assertEqual(self.world.read().datasets, [changed, dataset(id='other')])

    def test_a_new_area_gets_the_next_number_as_id_and_file(self):
        self.assertEqual(self.change('new_area', name=' Юг '), {'area': 'area_1'})
        self.assertEqual(self.world.read().datasets, [{'schema_version': 1, 'id': 'area_1', 'name': 'Юг', 'origin': [0, 0],
                                                       'bounds': [0, 0, 1, 1], 'islands': []}])
        self.put('hand.json', dataset(id='area_9'))  # the number of an id is taken
        self.put('area_30x.json', dataset(id='area_x40'))  # neither is a number of an area
        self.assertEqual(self.change('new_area', name='After an id'), {'area': 'area_10'})
        self.put('area_20.json', dataset(id='in a numbered file'))  # and so is the number of a file
        names = ['../escape', '..\\escape', 'markers', 'kinds.json', 'C:escape', 'con', '</script>', 'x' * 120]
        made = [f'area_{n}' for n in range(21, 29)]
        self.assertEqual([self.change('new_area', name=name)['area'] for name in names], made)
        self.assertEqual(sorted(self.files()), sorted([f'{area}.json' for area in ('area_1', 'area_10', 'area_20', *made)] + ['hand.json', 'area_30x.json']))
        self.assertEqual([d['name'] for d in self.world.read().datasets if d['id'] in made], names)
        self.assertEqual(json.loads((self.tmp / 'area_20.json').read_text(encoding='utf-8')), dataset(id='in a numbered file'))

    def test_a_new_area_never_lands_on_a_file_or_id_however_it_is_spelled(self):
        steps = [('AREA_1.json', 'upper', 'area_2'), ('area_0003.json', 'padded', 'area_4'), ('x.json', 'Area_7', 'area_8'),
                 ('area_999999999.json', 'far', 'area_1000000000')]
        for name, area_id, expected in steps:
            self.put(name, dataset(id=area_id))
            self.assertEqual(self.change('new_area', name='New'), {'area': expected}, name)
            self.assertEqual(json.loads((self.tmp / name).read_text(encoding='utf-8')), dataset(id=area_id), name)
        self.assertEqual(len(self.world.read().datasets), 2 * len(steps))

    def test_a_change_holds_an_empty_lock_file_and_fails_without_one(self):
        self.put('01.json', dataset())
        self.change('area', area=dataset(name='v1'))
        self.assertEqual((self.tmp / LOCK_FILE).read_bytes(), b'')
        self.assertEqual(self.world.read().datasets, [dataset(name='v1')])
        (self.tmp / LOCK_FILE).unlink()
        (self.tmp / LOCK_FILE).mkdir()
        before = (self.files(), self.world.stamp())
        for op, payload in (('area', {'area': dataset(name='v2')}), ('undo', {}), ('marker', {'marker': MARKER})):
            with self.assertRaises(OSError, msg=op):
                self.world.change(before[1][0], op, payload)
        self.assertEqual((self.files(), self.world.stamp()), before)

    def test_deleting_removes_the_file_of_that_area_only(self):
        self.put('odd.json', dataset(id='../escape'))  # an id is never a path
        self.put('01.json', dataset())
        self.put('markers.json', markers_doc(MARKER))
        self.assertEqual(self.change('delete_area', id='../escape'), {})
        self.assertEqual(sorted(self.files()), ['01.json', 'markers.json'])
        self.assertEqual(self.change('delete_area', id='d'), {})
        self.assertEqual(sorted(self.files()), ['markers.json'])

    def test_a_marker_is_saved_in_its_own_place_or_after_the_others(self):
        first = {**MARKER, 'label': ' Jötunn ', 'note': {'kept': [None]}, 'file': 'x', 'deleted': True}
        second, third = {**MARKER, 'id': 'm_2', 'done': True}, {**MARKER, 'id': 'm_3'}
        sent = copy.deepcopy(first)
        self.assertEqual(self.change('marker', marker=sent), {})
        self.assertEqual(sent, first)
        self.assertEqual(sorted(self.files()), ['markers.json'])
        self.assertIn('Jötunn', (self.tmp / 'markers.json').read_text(encoding='utf-8'))  # non-ASCII is not \u-escaped
        self.change('marker', marker=second)
        self.change('marker', marker=third)
        moved = {**MARKER, 'id': 'm_2', 'position': [7, 8], 'label': 'Moved', 'extra': [1]}
        self.change('marker', marker=moved)
        self.assertEqual(self.world.read().markers, [first, moved, third])
        self.assertEqual(json.loads((self.tmp / 'markers.json').read_text(encoding='utf-8')), markers_doc(first, moved, third))

    def test_deleting_a_marker_removes_that_one_and_asking_again_is_fine(self):
        self.put('markers.json', markers_doc(MARKER, {**MARKER, 'id': 'm_2'}, {**MARKER, 'id': 'm_3'}))
        for _ in range(2):
            self.assertEqual(self.change('delete_marker', id='m_2'), {})
            self.assertEqual([m['id'] for m in self.world.read().markers], ['m_1', 'm_3'])
        revision = self.world.stamp()[0]
        for gone in ('nobody', 'M_1'):
            self.change('delete_marker', id=gone)
        self.assertEqual(self.world.stamp()[0], revision)  # nothing was there, so nothing is written
        for bad in (None, ['m_1'], '', 5):
            with self.assertRaises(ValueError, msg=bad):
                self.change('delete_marker', id=bad)
        with self.assertRaises(ValueError):
            self.change('delete_marker')
        self.assertEqual([m['id'] for m in self.world.read().markers], ['m_1', 'm_3'])
        self.change('delete_marker', id='m_1')
        self.change('delete_marker', id='m_3')
        self.assertEqual(self.world.read().markers, [])

    def test_a_folder_where_a_fixed_file_should_be_is_a_problem_of_the_world(self):
        for name in ('markers.json', 'kinds.json'):
            (self.tmp / name).mkdir()
            with self.assertRaisesRegex(ValueError, f'^{name}: A folder, where the file should be$'):
                self.world.read()
            (self.tmp / name).rmdir()

    def test_saving_keeps_whatever_else_the_fixed_files_hold(self):
        self.put('markers.json', {**markers_doc(MARKER), 'note': 'mine', 'nested': {'a': [1, None]}})
        self.put('kinds.json', {'by_hand': True, **kinds_doc()})
        self.change('marker', marker={**MARKER, 'label': 'Saved'})
        self.change('new_kind', label='Guck', icon='🟢')
        self.change('delete_marker', id='m_1')
        self.assertEqual(json.loads((self.tmp / 'markers.json').read_text(encoding='utf-8')),
                         {**markers_doc(), 'note': 'mine', 'nested': {'a': [1, None]}})
        self.assertEqual(json.loads((self.tmp / 'kinds.json').read_text(encoding='utf-8')),
                         {'by_hand': True, **kinds_doc({**AMBER, 'custom_2': ['Guck', '🟢']})})

    def test_a_new_kind_never_gets_a_number_still_in_use(self):
        self.assertEqual(self.change('new_kind', label=' Amber ', icon=' 🟡 '), {'kind': 'custom_1'})
        self.assertEqual(self.world.read().kinds, AMBER)
        self.put('kinds.json', kinds_doc({'custom_2': ['Guck', '🟢']}))  # custom_1 was removed by hand
        self.assertEqual(self.change('new_kind', label='Tar', icon='🛢️'), {'kind': 'custom_3'})
        self.put('markers.json', markers_doc({**MARKER, 'kind': 'custom_7'}))
        self.assertEqual(self.change('new_kind', label='Sap', icon='💧'), {'kind': 'custom_8'})
        area = dataset()
        area['islands'][0]['markers'][0]['kind'] = 'custom_0011'
        self.put('01.json', area)
        self.assertEqual(self.change('new_kind', label='Flint', icon='🔺'), {'kind': 'custom_12'})
        self.assertEqual(self.world.read().kinds, {'custom_2': ['Guck', '🟢'], 'custom_3': ['Tar', '🛢️'],
                                                   'custom_8': ['Sap', '💧'], 'custom_12': ['Flint', '🔺']})

    def test_invalid_changes_are_refused_and_change_nothing(self):
        island = DRAWN_ISLAND
        cases = [(op, {}) for op in ('drop', 'AREA', 'area ', '', '_save_area', 'read', '__init__', None, 5, True, ['area'], {'area': 1},
                                     'markers', 'kinds')]
        cases += [(op, payload) for op in ('area', 'new_area', 'marker', 'undo') for payload in (None, [], ['name'], 'New', 5)]
        cases += [('area', payload) for payload in (
            {}, {'area': None}, {'area': []}, {'area': 'd'}, {'area': {}}, {'area': {'id': 'd'}},
            {'area': dataset(id='nobody')}, {'area': dataset(id='../01')}, {'area': dataset(id='01.json')},
            {'area': dataset(id='')}, {'area': dataset(id=5)}, {'area': dataset(name='')}, {'area': dataset(name='x' * 121)},
            {'area': dataset(name=5)}, {'area': dataset(bounds=[0, 0, 0, 1])}, {'area': dataset(bounds=None)},
            {'area': dataset(islands=None)}, {'area': dataset(islands=[island, island])},
            {'area': dataset(islands=[{**island, 'biome': 'lava'}])}, {'area': dataset(islands=[{**island, 'outline': '<script>'}])},
            {'area': dataset(islands=[{**island, 'name': ''}])}, {'area': dataset(islands=[{**island, 'regions': ['text']}])},
            {'area': dataset(schema_version=2)}, {'id': 'd', 'deleted': True}, {'area': {'id': 'd', 'deleted': True}})]
        cases += [('new_area', payload) for payload in ({}, {'name': ''}, {'name': '  '}, {'name': 'x' * 121}, {'name': None}, {'name': 5}, {'name': ['North']})]
        cases += [('delete_area', payload) for payload in ({}, {'id': None}, {'id': 'nobody'}, {'id': '01'}, {'id': '01.json'}, {'id': '../world'},
                                                           {'id': 'D'}, {'id': ['d']}, {'id': {'id': 'd'}}, {'area': dataset()})]
        cases += [('marker', payload) for payload in ({}, {'marker': None}, {'marker': []}, {'marker': [MARKER]}, {'marker': 'm_1'},
                                                      {'markers': [MARKER]}, {'marker': {**MARKER, 'label': ''}}, {'marker': {**MARKER, 'id': '../m'}},
                                                      {'marker': {**MARKER, 'kind': 'Nope!'}}, {'marker': {**MARKER, 'done': 'yes'}},
                                                      {'marker': {key: value for key, value in MARKER.items() if key != 'id'}})]
        cases += [('new_kind', payload) for payload in ({}, {'label': 'Amber'}, {'icon': '🟡'}, {'label': '', 'icon': '🟡'}, {'label': 'x' * 41, 'icon': '🟡'},
                                                        {'label': 'Amber', 'icon': 'x' * 9}, {'label': 5, 'icon': '🟡'}, {'label': ['Amber'], 'icon': None})]
        base = self.fresh()
        self.put('markers.json', markers_doc(MARKER))
        self.put('kinds.json', kinds_doc())
        self.assertEqual(self.world.stamp()[1:], (0, 0))  # the files were put there by hand
        self.change('area', area=dataset(name='v3'))
        self.change('area', area=dataset(name='v4'))
        self.change('undo')
        before = (self.files(), self.world.stamp())
        for op, payload in cases:
            with self.assertRaises(ValueError, msg=(op, payload)) as caught:
                self.world.change(before[1][0], op, payload)
            self.assertNotIsInstance(caught.exception, Conflict, (op, payload))
            self.assertEqual((self.files(), self.world.stamp()), before, (op, payload))
        self.assertNotEqual(base, before[1][0])

    def test_a_change_made_against_an_older_world_is_refused_whatever_it_is(self):
        for what, elsewhere in ELSEWHERE.items():
            base = self.fresh()
            elsewhere(self)
            after = (self.files(), self.world.stamp())
            self.assertNotEqual(after[1][0], base, what)
            for op, payload in changes().items():
                with self.assertRaises(Conflict, msg=(what, op)):
                    self.world.change(base, op, payload)
                self.assertEqual((self.files(), self.world.stamp()), after, (what, op))

    def test_a_change_against_no_revision_of_the_world_is_refused(self):
        base = self.fresh()
        before = (self.files(), self.world.stamp())
        for stale in (None, '', 'g' * 16, base + ' ', base[:15], [base], {'base': base}, 5, True):
            for op, payload in changes().items():
                with self.assertRaises(Conflict, msg=(stale, op)):
                    self.world.change(stale, op, payload)
        self.assertEqual((self.files(), self.world.stamp()), before)

    def test_each_change_made_against_the_current_world_is_saved_and_can_be_read(self):
        expected = {'area': {}, 'new_area': {'area': 'area_1'}, 'delete_area': {}, 'marker': {}, 'delete_marker': {},
                    'new_kind': {'kind': 'custom_1'}, 'undo': {}, 'redo': {}}
        for op, payload in changes().items():
            base = self.fresh()
            before = self.files()
            result, snapshot = self.world.change(base, op, payload)
            self.assertEqual(result, expected[op], op)
            self.assertNotEqual(self.files(), before, op)
            self.assertEqual(snapshot, self.world.read(), op)
            self.assertNotEqual(snapshot.revision, base, op)
            with self.assertRaises(Conflict, msg=op):
                self.world.change(base, op, payload)  # the same page has to see the result before it changes more

    def test_whatever_a_world_holds_is_saved_back_unchanged(self):
        readable = {
            'full.json': dataset(),
            'minimal.json': MINIMAL,
            'bom.json': '\ufeff' + json.dumps(dataset(id='bom')),
            **ODD_FILES,
            'numbers.json': '{"schema_version": 1, "id": "numbers", "origin": [-1E8, 1e+8], "bounds": [-0.0, 0.1, 1e-7, 100000000],'
                            ' "islands": [], "big": 123456789012345678901234567890, "tiny": 5e-324, "float": 1.0}',
            'extras.json': dataset(
                id=' ../odd id ', name=' padded ', notes=None, nested={'a': [1, {'b': None}], 'ключ': '🟡 \u2028 \x7f'},
                islands=[{**DRAWN_ISLAND, 'name': ' Остров ', 'extra': True,
                          'regions': [{'biome': 'swamp', 'path': 'M0 0Z', 'peaks': [], 'extra': {}}],
                          'markers': [{'id': ' m ', 'kind': 'kind_nobody_knows', 'label': ' padded ', 'position': [0, -0.5],
                                       'done': 'not checked here', 'extra': []}]}]),
            'reserved.json': dataset(**{**RESERVED, 'id': 'reserved'}),
            'markers.json': markers_doc({**MARKER, 'label': ' padded ', 'extra': {'kept': [None]}}, {**MARKER, 'id': 'm_2', 'kind': 'kind_nobody_knows'}),
            'kinds.json': kinds_doc(),
        }
        for name, content in readable.items():
            self.put(name, content)
        before = self.world.read()
        self.assertEqual(len(before.datasets), len(readable) - 2)
        for area in before.datasets:
            self.assertEqual(self.change('area', area=copy.deepcopy(area)), {}, area['id'])
        for marker in before.markers:
            self.change('marker', marker=copy.deepcopy(marker))
        after = self.world.read()
        self.assertEqual(json.dumps(after[:3]), json.dumps(before[:3]))  # as text: key order and 1 against 1.0 count too
        self.assertEqual(sorted(self.files()), sorted(readable))

    def test_whatever_a_change_writes_can_be_read(self):
        self.put('01.json', dataset())
        odd = '</script> "\\ \u2028 Ёж 🟡 \x7f' + 'x' * 90
        steps = [
            ('new_area', {'name': odd}),
            ('area', {'area': {**MINIMAL, 'id': 'area_1', 'name': odd, odd: [odd, {odd: None}], 'float': 1e-7}}),
            ('area', {'area': dataset(islands=[{**DRAWN_ISLAND, 'name': odd, 'markers': [{'id': odd, 'kind': 'x' * 40, 'label': odd, 'position': [-1e8, 1e8]}]}])}),
            ('marker', {'marker': {**MARKER, 'label': odd, odd: odd}}),
            ('new_kind', {'label': odd[:40], 'icon': '👨‍👩‍👧'}),
            ('delete_area', {'id': 'd'}),
            ('undo', {}), ('undo', {}), ('redo', {}), ('new_area', {'name': 'x'}),
        ]
        for op, payload in steps:
            self.change(op, **payload)
            for name, data in self.files().items():
                json.loads(data.decode('utf-8'))
                self.assertTrue(name.endswith('.json'), name)  # and no temporary file is left behind
            self.assertEqual(World(self.tmp).read()[:3], self.world.read()[:3], op)
        snapshot = self.world.read()
        self.assertEqual([d['id'] for d in snapshot.datasets], ['d', 'area_1', 'area_2'])
        self.assertEqual((snapshot.datasets[1][odd], snapshot.markers[0][odd], snapshot.kinds), ([odd, {odd: None}], odd, {'custom_1': [odd[:40], '👨‍👩‍👧']}))

    def test_no_field_of_a_document_means_anything_to_the_atlas(self):
        self.put('01.json', dataset())
        sent = copy.deepcopy(RESERVED)
        # The whole request reaches the change, so fields of other changes may lie next to the area as well.
        request = {'world': 'Other', 'base': 'x', 'op': 'delete_area', 'area': sent, 'id': 'd', 'deleted': True, 'name': 'New',
                   'markers': [MARKER], 'label': 'Amber', 'icon': '🟡', 'file': 'markers.json'}
        self.assertEqual(self.world.change(self.world.stamp()[0], 'area', request)[0], {})
        self.assertEqual(sent, RESERVED)
        self.assertEqual(sorted(self.files()), ['01.json'])
        stored = (self.tmp / '01.json').read_text(encoding='utf-8')
        self.assertEqual(stored, json.dumps(RESERVED, ensure_ascii=False, indent=2) + '\n')
        self.assertEqual(self.world.read().datasets, [RESERVED])


class HistoryTest(WorldCase):
    def test_undo_and_redo_restore_bytes_and_file_names_exactly(self):
        for name, data in ODD_FILES.items():
            self.put(name, data)
        steps = [
            ('area', {'area': {**json.loads(HAND_WRITTEN.decode('utf-8-sig')), 'name': 'Renamed'}}),
            ('delete_area', {'id': 'odd'}),
            ('new_area', {'name': 'Новая'}),
            ('area', {'area': dataset(id='north', islands=[DRAWN_ISLAND])}),
            ('delete_area', {'id': 'north'}),
            ('delete_area', {'id': 'area_1'}),
        ]
        states = [self.files()]
        for op, payload in steps:
            self.change(op, **payload)
            self.assertNotEqual(self.files(), states[-1], op)
            states.append(self.files())
        self.assertEqual(states[0], ODD_FILES)
        self.assertEqual(states[-1], {})
        for done in reversed(range(len(steps))):
            self.assertEqual(self.change('undo'), {})
            self.assertEqual((self.files(), self.world.stamp()[1:]), (states[done], (done, len(steps) - done)))
        for done in range(1, len(steps) + 1):
            self.assertEqual(self.change('redo'), {})
            self.assertEqual((self.files(), self.world.stamp()[1:]), (states[done], (done, len(steps) - done)))
        for _ in steps:
            self.change('undo')
        self.assertEqual(self.files(), ODD_FILES)

    def test_there_is_nothing_to_undo_in_a_world_nobody_changed(self):
        self.put('01.json', dataset())
        for op in ('undo', 'redo'):
            with self.assertRaisesRegex(ValueError, f'Nothing to {op}') as caught:
                self.change(op)
            self.assertNotIsInstance(caught.exception, Conflict)
        self.change('area', area=dataset(name='v1'))
        with self.assertRaisesRegex(ValueError, 'Nothing to redo'):
            self.change('redo')
        self.change('undo')
        with self.assertRaisesRegex(ValueError, 'Nothing to undo'):
            self.change('undo')
        self.assertEqual(self.world.read()[:1] + self.world.stamp()[1:], ([dataset()], 0, 1))

    def test_history_covers_the_map_and_not_markers_or_kinds(self):
        self.put('01.json', dataset())
        self.put('markers.json', markers_doc())
        original = self.files()['01.json']
        self.change('area', area=dataset(name='v1'))
        self.change('area', area=dataset(name='v2'))
        self.change('undo')
        self.change('marker', marker=MARKER)
        self.change('marker', marker={**MARKER, 'id': 'm_2'})
        self.change('delete_marker', id='m_2')
        self.change('new_kind', label='Amber', icon='🟡')
        self.assertEqual(self.world.stamp()[1:], (1, 1))
        kept = {name: data for name, data in self.files().items() if name != '01.json'}
        self.change('redo')
        self.assertEqual(self.world.read().datasets, [dataset(name='v2')])
        self.change('undo')
        self.change('undo')
        self.assertEqual(self.files(), {**kept, '01.json': original})
        self.assertEqual((self.world.read().markers, self.world.read().kinds), ([MARKER], AMBER))

    def test_a_new_change_drops_what_was_undone(self):
        self.put('01.json', dataset())
        for name in ('v1', 'v2', 'v3'):
            self.change('area', area=dataset(name=name))
        self.change('undo')
        self.change('undo')
        self.change('new_area', name='New')
        self.assertEqual(self.world.stamp()[1:], (2, 0))
        with self.assertRaisesRegex(ValueError, 'Nothing to redo'):
            self.change('redo')
        self.change('undo')
        self.change('undo')
        self.assertEqual(self.world.read().datasets, [dataset()])

    def test_history_is_voided_by_changes_made_outside(self):
        outside = {name: edit for name, edit in ELSEWHERE.items() if 'by hand' in name}
        outside['a dataset removed by hand'] = lambda t: (t.tmp / '01.json').unlink()
        self.assertEqual(len(outside), 6)
        for what, edit in outside.items():
            for file in self.tmp.iterdir():
                file.unlink()
            self.put('01.json', dataset())
            self.change('area', area=dataset(name='v1'))
            self.change('area', area=dataset(name='v2'))
            self.change('undo')
            self.assertEqual(self.world.stamp()[1:], (1, 1), what)
            edit(self)
            by_hand = self.files()
            self.assertEqual((self.world.stamp()[1:], self.world.read()[4:]), ((0, 0), (0, 0)), what)
            for op in ('undo', 'redo'):
                with self.assertRaisesRegex(ValueError, f'Nothing to {op}', msg=what):
                    self.change(op)
            self.assertEqual(self.files(), by_hand, what)

    def test_history_is_limited(self):
        self.put('01.json', dataset())
        extra = 3
        for number in range(1, HISTORY_LIMIT + extra + 1):
            self.change('area', area=dataset(name=f'v{number}'))
        self.assertEqual(self.world.stamp()[1:], (HISTORY_LIMIT, 0))
        for _ in range(HISTORY_LIMIT):
            self.change('undo')
        self.assertEqual(self.world.read().datasets, [dataset(name=f'v{extra}')])
        self.assertEqual(self.world.stamp()[1:], (0, HISTORY_LIMIT))
        with self.assertRaisesRegex(ValueError, 'Nothing to undo'):
            self.change('undo')


class WorldNameTest(TempDirCase):
    def test_a_world_name_is_one_plain_folder_name(self):
        for good in ('My world', 'Мир 2', "Bob's (v2.1) world-3", '9', 'x' * 59, 'console', 'com10', 'nul-2', 'a.b'):
            self.assertEqual(world_name(good), good)
        for bad in BAD_WORLD_NAMES:
            with self.assertRaisesRegex(ValueError, 'A world name is', msg=repr(bad)):
                world_name(bad)


class WorldsTest(TempDirCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / 'worlds'
        self.worlds = Worlds(self.root)
        self.addCleanup(lambda: self.assertIn([p.name for p in self.tmp.iterdir()], ([], ['worlds']),
                                              'something was written outside the folder of the worlds'))

    def listing(self):
        return sorted(p.name for p in self.root.iterdir())

    def test_with_no_world_yet_there_is_no_default(self):
        self.assertEqual(self.worlds.names(), [])
        self.assertFalse(self.root.exists())
        self.assertIsNone(self.worlds.default())  # asking makes nothing
        self.assertFalse(self.root.exists())
        self.assertEqual(self.worlds.create('My world'), 'My world')
        self.assertEqual((self.worlds.names(), self.listing()), (['My world'], ['My world']))
        self.assertEqual(self.worlds.get('My world').read()[:3], ([], [], {}))
        self.assertEqual(self.worlds.default(), 'My world')

    def test_worlds_are_the_plain_folders_in_natural_order(self):
        for name in ('World 10', 'World 2', 'alpha', 'Мир', 'Run 1²', '.deleted', '.git', 'not a world!', 'a,b', 'x' * 60, 'tilde~'):
            (self.root / name).mkdir(parents=True)
        self.put('worlds/.settings.json', {'world': 'alpha'})
        self.put('worlds/notes.txt', 'x')
        self.assertEqual(self.worlds.names(), ['alpha', 'Run 1²', 'World 2', 'World 10', 'Мир'])

    def test_a_world_is_found_whatever_the_case_and_is_one_object(self):
        self.put('worlds/North/01.json', dataset())
        world = self.worlds.get('North')
        self.assertEqual((world.name, world.folder, world.read().datasets), ('North', self.root / 'North', [dataset()]))
        self.assertIs(self.worlds.get('north'), world)
        self.assertIs(self.worlds.get('NORTH'), world)
        with self.assertRaisesRegex(NotFound, 'No such world: South'):
            self.worlds.get('South')
        for bad in BAD_WORLD_NAMES:
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.worlds.get(bad)

    def test_history_is_shared_by_everyone_using_the_world(self):
        self.put('worlds/North/01.json', dataset())
        original = tree(self.root)
        mine, theirs = self.worlds.get('North'), self.worlds.get('north')
        mine.change(mine.stamp()[0], 'area', {'area': dataset(name='Mine')})
        self.assertEqual(theirs.stamp()[1:], (1, 0))
        theirs.change(theirs.stamp()[0], 'undo', {})
        self.assertEqual((tree(self.root), mine.stamp()[1:]), (original, (0, 1)))

    def test_racing_changes_against_one_revision_let_exactly_one_through(self):
        racers = 16
        lineups = {
            'Same area': lambda n: [('area', {'area': dataset(name=f'writer {n}')})],
            'Mixed': lambda n: [('area', {'area': dataset(name=f'writer {n}')}), ('new_area', {'name': f'writer {n}'}),
                                ('marker', {'marker': {**MARKER, 'label': f'writer {n}'}}), ('delete_marker', {'id': 'm_1'}),
                                ('new_kind', {'label': f'writer {n}', 'icon': '🟡'}), ('delete_area', {'id': 'd'})],
        }
        for name, make in lineups.items():
            self.put(f'worlds/{name}/01.json', dataset())
            self.put(f'worlds/{name}/markers.json', markers_doc(MARKER))
            base = self.worlds.get(name).stamp()[0]
            start = threading.Barrier(racers)

            def race(n):
                op, payload = make(n)[n % len(make(n))]
                start.wait(10)
                try:
                    self.worlds.get((name, name.lower(), name.upper())[n % 3]).change(base, op, payload)
                    return 'saved'
                except Conflict:
                    return 'refused'
                except Exception as e:
                    return repr(e)

            with ThreadPoolExecutor(racers) as pool:
                outcomes = list(pool.map(race, range(racers)))
            self.assertEqual(sorted(outcomes), ['refused'] * (racers - 1) + ['saved'], name)
            for file, data in tree(self.root / name).items():
                json.loads(data.decode('utf-8'))
                self.assertTrue(file.endswith('.json'), file)
            snapshot = self.worlds.get(name).read()
            self.assertNotEqual(snapshot.revision, base)
            if name == 'Same area':
                self.assertEqual(snapshot.datasets, [dataset(name=f'writer {outcomes.index("saved")}')])

    def test_create(self):
        self.assertEqual(self.worlds.create('North'), 'North')
        self.assertEqual(self.worlds.create('Мир (2)'), 'Мир (2)')
        self.assertEqual(self.worlds.names(), ['North', 'Мир (2)'])
        for taken in ('North', 'north', 'NORTH', 'МИР (2)'):
            with self.assertRaisesRegex(ValueError, 'There already is a world called', msg=taken):
                self.worlds.create(taken)
        for bad in BAD_WORLD_NAMES:
            with self.assertRaisesRegex(ValueError, 'A world name is', msg=repr(bad)):
                self.worlds.create(bad)
        self.assertEqual(self.listing(), ['North', 'Мир (2)'])

    def test_rename_moves_the_folder_with_all_it_holds(self):
        self.put('worlds/North/01.json', dataset())
        self.put('worlds/North/markers.json', markers_doc(MARKER))
        self.put('worlds/South/-odd+name.json', HAND_WRITTEN)
        north = tree(self.root / 'North')
        self.worlds.get('North')  # a world in use is renamed just as well
        self.assertEqual(self.worlds.rename('north', 'Far North'), 'Far North')
        self.assertEqual((self.worlds.names(), tree(self.root / 'Far North')), (['Far North', 'South'], north))
        self.assertEqual(self.worlds.get('Far North').read().markers, [MARKER])
        with self.assertRaises(NotFound):
            self.worlds.get('North')
        self.assertEqual(self.worlds.rename('Far North', 'far north'), 'far north')  # the case alone may change
        self.assertEqual(self.worlds.names(), ['far north', 'South'])
        before = tree(self.root)
        for taken in ('South', 'south'):
            with self.assertRaisesRegex(ValueError, 'There already is a world called', msg=taken):
                self.worlds.rename('far north', taken)
        with self.assertRaises(NotFound):
            self.worlds.rename('Gone', 'East')
        for bad in BAD_WORLD_NAMES:
            with self.assertRaisesRegex(ValueError, 'A world name is', msg=repr(bad)):
                self.worlds.rename('South', bad)
            with self.assertRaisesRegex(ValueError, 'A world name is', msg=repr(bad)):
                self.worlds.rename(bad, 'East')
        self.assertEqual((tree(self.root), self.listing()), (before, ['South', 'far north']))

    def test_delete_moves_the_world_to_the_trash_and_destroys_nothing(self):
        self.put('worlds/North/01.json', dataset())
        self.put('worlds/South/-odd+name.json', HAND_WRITTEN)
        self.put('worlds/South/markers.json', markers_doc(MARKER))
        south = tree(self.root / 'South')
        self.worlds.get('South')
        with self.assertRaises(NotFound):
            self.worlds.delete('Gone')
        for bad in BAD_WORLD_NAMES:
            with self.assertRaisesRegex(ValueError, 'A world name is', msg=repr(bad)):
                self.worlds.delete(bad)
        self.assertIsNone(self.worlds.delete('south'))
        self.assertEqual((self.worlds.names(), self.listing()), (['North'], ['.deleted', 'North']))
        [trashed] = (self.root / '.deleted').iterdir()
        self.assertRegex(trashed.name, r'^South \d{4}-\d\d-\d\d \d{6}$')
        self.assertEqual(tree(trashed), south)
        with self.assertRaises(NotFound):
            self.worlds.get('South')
        before = tree(self.root)
        with self.assertRaisesRegex(ValueError, 'The last world cannot be deleted'):
            self.worlds.delete('North')
        self.assertEqual(tree(self.root), before)
        self.assertEqual(self.worlds.create('South'), 'South')  # the name is free again, and the world is a new one
        self.assertEqual(self.worlds.get('South').read()[:3], ([], [], {}))

    def test_rename_keeps_the_world_and_its_history(self):
        self.put('worlds/North/01.json', dataset())
        world = self.worlds.get('North')
        world.change(world.stamp()[0], 'area', {'area': dataset(name='v1')})
        self.assertEqual(self.worlds.rename('North', 'Run 1²'), 'Run 1²')
        self.assertIs(self.worlds.get('run 1²'), world)
        self.assertEqual((world.name, world.folder, world.stamp()[1:]), ('Run 1²', self.root / 'Run 1²', (1, 0)))
        world.change(world.stamp()[0], 'undo', {})
        self.assertEqual((world.read().datasets, world.stamp()[1:]), ([dataset()], (0, 1)))
        self.assertEqual(self.listing(), ['Run 1²'])

    def test_a_world_that_could_not_be_moved_stays_with_its_history(self):
        self.put('worlds/North/01.json', dataset())
        self.worlds.create('South')
        world = self.worlds.get('North')
        world.change(world.stamp()[0], 'area', {'area': dataset(name='v1')})
        before = tree(self.root)
        with mock.patch('atlas.world.os.rename', side_effect=PermissionError(13, 'Access is denied')):
            for attempt in (lambda: self.worlds.rename('north', 'East'), lambda: self.worlds.delete('North')):
                with self.assertRaises(PermissionError):
                    attempt()
                self.assertIs(self.worlds.get('North'), world)
                self.assertEqual((world.folder, world.stamp()[1:]), (self.root / 'North', (1, 0)))
        self.assertEqual((self.worlds.names(), tree(self.root)), (['North', 'South'], before))
        world.change(world.stamp()[0], 'undo', {})
        self.assertEqual(world.read().datasets, [dataset()])

    def test_worlds_deleted_within_one_second_get_their_own_place_in_the_trash(self):
        self.worlds.create('Keep')
        with mock.patch('atlas.world.time.strftime', return_value='2026-01-01 000000'):
            for name in ('Gone', 'gone', 'GONE'):
                self.worlds.create(name)
                self.put(f'worlds/{name}/01.json', dataset(name=name))
                self.worlds.delete(name)
        trashed = {path.name: json.loads((path / '01.json').read_text(encoding='utf-8'))['name'] for path in (self.root / '.deleted').iterdir()}
        self.assertEqual(trashed, {'Gone 2026-01-01 000000': 'Gone', 'gone 2026-01-01 000000 (2)': 'gone',
                                   'GONE 2026-01-01 000000 (3)': 'GONE'})

    def test_deleting_an_unknown_world_is_not_found_even_beside_the_last_one(self):
        self.worlds.create('North')
        for name in ('Gone', 'Nort', 'North 2'):
            with self.assertRaisesRegex(NotFound, f'No such world: {name}'):
                self.worlds.delete(name)
        self.assertEqual(self.listing(), ['North'])

    def test_notes_and_trash_never_take_a_world_name(self):
        for name in ('settings.json', 'deleted', 'Run 1²', 'lock'):
            self.worlds.create(name)
        self.worlds.remember(world='settings.json')
        self.assertEqual(Worlds(self.root).default(), 'settings.json')
        self.worlds.delete('deleted')
        self.assertEqual(self.worlds.names(), ['lock', 'Run 1²', 'settings.json'])
        self.assertEqual(self.listing(), ['.deleted', '.settings.json', 'Run 1²', 'lock', 'settings.json'])
        self.assertEqual(json.loads((self.root / '.settings.json').read_text(encoding='utf-8')), {'world': 'settings.json'})

    def test_the_world_shown_last_is_the_default(self):
        for name in ('North', 'South', 'West'):
            self.worlds.create(name)
        self.assertEqual(self.worlds.default(), 'North')
        self.worlds.remember(world='South')
        self.assertEqual((self.worlds.default(), Worlds(self.root).default()), ('South', 'South'))
        self.worlds.remember(world='West')
        self.worlds.remember(world='West')
        self.assertEqual(Worlds(self.root).default(), 'West')
        self.assertEqual(self.worlds.names(), ['North', 'South', 'West'])  # the note is not a world
        self.worlds.delete('West')
        self.assertEqual(self.worlds.default(), 'North')
        for damaged in ('{broken', '', '[]', 'null', '"South"', '{"world": 5}', '{"world": ["South"]}', '{"world": "Gone"}',
                        '{"world": "../South"}', b'\xff\xfe'):
            self.put('worlds/.settings.json', damaged)
            self.assertEqual(self.worlds.default(), 'North', damaged)
        self.worlds.remember(world='South')
        self.assertEqual(Worlds(self.root).default(), 'South')

    def test_the_language_chosen_is_noted_beside_the_world_shown_last(self):
        for name in ('North', 'South'):
            self.worlds.create(name)
        self.worlds.remember(world='North')  # the world shown anyway: a fresh folder of worlds stays untouched
        self.assertEqual((self.worlds.settings(), self.listing()), ({}, ['North', 'South']))
        self.worlds.remember(language='ru')
        self.worlds.remember(world='South')
        self.assertEqual(Worlds(self.root).settings(), {'language': 'ru', 'world': 'South'})
        for bad in ('xx', 'RU', 'ru-RU', '', None, 5, [], ['ru'], {'ru': 1}):
            with self.assertRaisesRegex(ValueError, 'Unknown language', msg=repr(bad)):
                self.worlds.remember(language=bad)
        self.worlds.remember(language='en')
        self.assertEqual(Worlds(self.root).settings(), {'language': 'en', 'world': 'South'})
        self.worlds.remember(theme='parchment')
        self.assertEqual(Worlds(self.root).settings(), {'language': 'en', 'world': 'South', 'theme': 'parchment'})
        for bad in ('nope', 'Dark', '', None, 5, ['dark']):
            with self.assertRaisesRegex(ValueError, 'Unknown theme', msg=repr(bad)):
                self.worlds.remember(theme=bad)
        for damaged in ('{broken', '[]', 'null', b'\xff\xfe'):
            self.put('worlds/.settings.json', damaged)
            self.assertEqual(self.worlds.settings(), {}, damaged)
        self.worlds.remember(language='ru')
        self.assertEqual(Worlds(self.root).settings(), {'language': 'ru'})


# One process trying to save an area: it says it is ready, waits for the word, then says how it went.
RACER = r"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import atlas.world as world
write = world.write_bytes
world.write_bytes = lambda path, data: (time.sleep(.2), write(path, data))[1]  # holds the world long enough to be raced
racer = world.World(Path(sys.argv[2]))
print('ready', flush=True)
sys.stdin.readline()
try:
    racer.change(sys.argv[3], 'area', {'area': json.loads(sys.argv[4])})
    print('saved')
except world.Conflict:
    print('refused')
"""


class ProcessesTest(WorldCase):
    def test_racing_processes_let_exactly_one_change_through(self):
        racers = 3
        self.put('01.json', dataset())
        base = self.world.stamp()[0]
        processes = []
        for n in range(racers):
            process = subprocess.Popen([sys.executable, '-I', '-c', RACER, str(ROOT), str(self.tmp), base, json.dumps(dataset(name=f'process {n}'))],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            self.addCleanup(lambda p=process: p.poll() is None and p.kill())
            processes.append(process)
        for process in processes:
            self.assertEqual(process.stdout.readline().strip(), 'ready')
        for process in processes:
            process.stdin.write('go\n')
            process.stdin.flush()
        outcomes = [process.communicate(timeout=60)[0].strip() for process in processes]
        self.assertEqual(sorted(outcomes), ['refused'] * (racers - 1) + ['saved'], outcomes)
        self.assertEqual(self.world.read().datasets, [dataset(name=f'process {outcomes.index("saved")}')])
        self.assertEqual(sorted(self.files()), ['01.json'])
        self.assertEqual((self.tmp / LOCK_FILE).read_bytes(), b'')
