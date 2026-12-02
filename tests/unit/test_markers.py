"""What the list of personal markers must look like."""
import copy
import unittest

from atlas.markers import MAX_MARKERS, validate_markers
from tests.helpers import MARKER


class MarkersTest(unittest.TestCase):
    def test_a_valid_list_is_returned_as_it_is(self):
        minimal = {key: value for key, value in MARKER.items() if key != 'done'}
        good = [[], [MARKER], [minimal], [{**MARKER, 'label': '  Jötunn  ', 'note': {'kept': [1, None]}, 'done': True}],
                [{**MARKER, 'id': 'A-b_9' * 16, 'kind': 'kind_nobody_knows', 'position': [-1e8, 1e8]}],
                [{**MARKER, 'id': f'm{n}'} for n in range(MAX_MARKERS)]]
        for markers in good:
            before = copy.deepcopy(markers)
            self.assertIs(validate_markers(markers), markers)
            self.assertEqual(markers, before)

    def test_anything_but_a_list_of_markers_is_a_value_error(self):
        for bad in (None, {}, {'markers': []}, 'text', 5, True, (MARKER,), [{**MARKER, 'id': f'm{n}'} for n in range(MAX_MARKERS + 1)]):
            with self.assertRaisesRegex(ValueError, 'Invalid list of markers', msg=repr(bad)[:80]):
                validate_markers(bad)
        for bad in ('text', None, 5, [], [MARKER]):
            with self.assertRaisesRegex(ValueError, 'Missing "id"', msg=repr(bad)):
                validate_markers([bad])

    def test_every_invalid_marker_is_a_value_error(self):
        cases = {
            'marker id': [{'id': 5}, {'id': None}, {'id': ''}, {'id': 'a b'}, {'id': '../m'}, {'id': 'x' * 81}, {'id': ['m']}],
            'marker kind': [{'kind': 'Not A Kind'}, {'kind': 5}, {'kind': None}, {'kind': ['home']}],
            'Marker label': [{'label': 5}, {'label': None}, {'label': ''}, {'label': '  '}, {'label': 'x' * 121}, {'label': ['a']}],
            'list of 2': [{'position': [1]}, {'position': None}, {'position': '12'}, {'position': {'x': 1}}],
            'number': [{'position': [1, float('nan')]}, {'position': [True, 1]}, {'position': [1e9, 0]}, {'position': [None, 0]}],
            '"done" must be': [{'done': 1}, {'done': None}, {'done': 'yes'}, {'done': []}],
        }
        for message, changes in cases.items():
            for change in changes:
                with self.assertRaisesRegex(ValueError, message, msg=change):
                    validate_markers([{**MARKER, **change}])
        for missing in ('id', 'kind', 'label', 'position'):
            with self.assertRaisesRegex(ValueError, f'Missing "{missing}"'):
                validate_markers([{key: value for key, value in MARKER.items() if key != missing}])
        with self.assertRaisesRegex(ValueError, 'Duplicate marker id: m_1'):
            validate_markers([MARKER, dict(MARKER)])
