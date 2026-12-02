"""Personal markers: validation, reading, writing."""
import json

from atlas.markers import MARKER_FILE, MAX_MARKERS, read_markers, validate_markers, write_markers
from tests.helpers import MARKER, TempDirCase, markers_doc


class MarkersTest(TempDirCase):
    def test_validate_normalises(self):
        raw = {**MARKER, 'label': '  Portal  ', 'extra': 'dropped'}
        del raw['done']
        self.assertEqual(validate_markers(markers_doc(raw)), markers_doc(MARKER))

    def test_validate_rejects_bad_documents(self):
        for bad in (None, [], {'markers': []}, {'schema_version': 2, 'markers': []},
                    {'schema_version': 1, 'markers': {}}, markers_doc('text'),
                    markers_doc(*[MARKER] * (MAX_MARKERS + 1))):
            with self.assertRaises(ValueError, msg=repr(bad)[:80]):
                validate_markers(bad)

    def test_validate_rejects_bad_markers(self):
        cases = {
            'marker id:': [{'id': 5}, {'id': ''}, {'id': 'a b'}, {'id': 'x' * 81}],
            'marker kind': [{'kind': 'Not A Kind'}, {'kind': 5}, {'kind': ['home']}],
            'Label': [{'label': 5}, {'label': '  '}, {'label': 'x' * 121}],
            'number': [{'position': [1]}, {'position': None}, {'position': [1, float('nan')]}, {'position': [True, 1]}, {'position': [1e9, 0]}],
            'state': [{'done': 1}, {'done': None}],
        }
        for message, changes in cases.items():
            for change in changes:
                with self.assertRaisesRegex(ValueError, message, msg=change):
                    validate_markers(markers_doc({**MARKER, **change}))
        with self.assertRaisesRegex(ValueError, 'Duplicate marker id'):
            validate_markers(markers_doc(MARKER, MARKER))

    def test_read_missing_file_gives_empty_document(self):
        self.assertEqual(read_markers(self.tmp), markers_doc())

    def test_read_accepts_bom_and_validates(self):
        (self.tmp / MARKER_FILE).write_text(json.dumps(markers_doc(MARKER)), encoding='utf-8-sig')
        self.assertEqual(read_markers(self.tmp), markers_doc(MARKER))
        self.put(MARKER_FILE, markers_doc({**MARKER, 'kind': 'Nope!'}))
        with self.assertRaises(ValueError):
            read_markers(self.tmp)

    def test_write_roundtrip_leaves_no_temp_files(self):
        clean = markers_doc({**MARKER, 'label': 'Jötunn'})
        saved = write_markers(self.tmp, markers_doc({**MARKER, 'label': ' Jötunn '}))
        self.assertEqual(saved, clean)
        self.assertEqual(read_markers(self.tmp), clean)
        self.assertEqual([f.name for f in self.tmp.iterdir()], [MARKER_FILE])
        self.assertIn('Jötunn', (self.tmp / MARKER_FILE).read_text(encoding='utf-8'))  # non-ASCII is not \u-escaped

    def test_write_rejects_invalid_without_touching_disk(self):
        with self.assertRaises(ValueError):
            write_markers(self.tmp, markers_doc({**MARKER, 'label': ''}))
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_damaged_file_is_not_overwritten(self):
        self.put(MARKER_FILE, '{broken')
        with self.assertRaises(ValueError):
            write_markers(self.tmp, markers_doc(MARKER))
        self.assertEqual((self.tmp / MARKER_FILE).read_text(encoding='utf-8'), '{broken')
