"""Atomic JSON writing."""
import json
from unittest import mock

from atlas.storage import write_json
from tests.helpers import TempDirCase


class StorageTest(TempDirCase):
    def test_writes_readable_json_and_leaves_no_temp_files(self):
        file = self.tmp / 'a.json'
        write_json(file, {'name': 'Jötunn'})
        text = file.read_text(encoding='utf-8')
        self.assertEqual(json.loads(text), {'name': 'Jötunn'})
        self.assertIn('Jötunn', text)  # non-ASCII is not \\u-escaped
        self.assertTrue(text.endswith('}\n'))
        self.assertEqual([f.name for f in self.tmp.iterdir()], ['a.json'])

    def test_failed_replace_keeps_old_file_and_removes_temp(self):
        file = self.tmp / 'a.json'
        write_json(file, {'old': True})
        with mock.patch('atlas.storage.os.replace', side_effect=OSError('busy')):
            with self.assertRaises(OSError):
                write_json(file, {'new': True})
        self.assertEqual(json.loads(file.read_text(encoding='utf-8')), {'old': True})
        self.assertEqual([f.name for f in self.tmp.iterdir()], ['a.json'])
