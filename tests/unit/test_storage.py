"""Atomic writing, and parsing that refuses what could not be stored again."""
import json
from pathlib import Path
from unittest import mock

from atlas.storage import MAX_FILE, encode, parse, read_json, write_bytes, write_json
from tests.helpers import TempDirCase


class StorageTest(TempDirCase):
    def names(self):
        return [f.name for f in self.tmp.iterdir()]

    def test_writes_readable_json_and_leaves_no_temp_files(self):
        file = self.tmp / 'a.json'
        write_json(file, {'name': 'Jötunn'})
        text = file.read_text(encoding='utf-8')
        self.assertEqual(json.loads(text), {'name': 'Jötunn'})
        self.assertIn('Jötunn', text)  # non-ASCII is not \\u-escaped
        self.assertTrue(text.endswith('}\n'))
        self.assertEqual(file.read_bytes(), encode({'name': 'Jötunn'}))
        self.assertEqual(self.names(), ['a.json'])

    def test_bytes_are_written_exactly_under_any_name(self):
        for name in ('-odd+name.json', 'Северные острова (v2).json', '.dot.json'):
            data = b'\xef\xbb\xbf{\r\n\t"a" : 1 }  '
            write_bytes(self.tmp / name, b'old')
            write_bytes(self.tmp / name, data)
            self.assertEqual((self.tmp / name).read_bytes(), data, name)
            (self.tmp / name).unlink()
        self.assertEqual(self.names(), [])

    def test_failed_replace_keeps_old_file_and_removes_temp(self):
        file = self.tmp / 'a.json'
        write_json(file, {'old': True})
        with mock.patch('atlas.storage.os.replace', side_effect=OSError('busy')):
            with self.assertRaises(OSError):
                write_json(file, {'new': True})
        self.assertEqual(json.loads(file.read_text(encoding='utf-8')), {'old': True})
        self.assertEqual(self.names(), ['a.json'])

    def test_a_document_that_cannot_be_encoded_touches_nothing(self):
        file = self.tmp / 'a.json'
        write_json(file, {'old': True})
        with self.assertRaises((ValueError, TypeError)):
            write_json(file, {'new': {1, 2}})
        self.assertEqual(json.loads(file.read_text(encoding='utf-8')), {'old': True})
        self.assertEqual(self.names(), ['a.json'])

    def test_reading_accepts_a_bom_and_leaves_naming_the_file_to_the_caller(self):
        (self.tmp / 'a.json').write_text('{"a": "Jötunn"}', encoding='utf-8-sig')
        self.assertEqual(read_json(self.tmp / 'a.json'), {'a': 'Jötunn'})
        for content in (b'{broken', b'', b'\xff\xfe', b'{"a": 1} trailing', b'{"a": NaN}', b'["\\udc00"]'):
            (self.tmp / 'Ёж (2).json').write_bytes(content)
            with self.assertRaises(ValueError, msg=content) as caught:
                read_json(self.tmp / 'Ёж (2).json')
            self.assertNotIn('Ёж', str(caught.exception), content)

    def test_a_file_larger_than_a_document_is_not_read(self):
        file = self.tmp / 'big.json'
        file.write_bytes(b' ' * MAX_FILE + b'{}')
        with mock.patch.object(Path, 'read_bytes') as read_bytes, \
                self.assertRaisesRegex(ValueError, f'^Larger than {MAX_FILE} bytes$'):
            read_json(file)
        read_bytes.assert_not_called()
        file.write_bytes(b' ' * (MAX_FILE - 2) + b'{}')
        self.assertEqual(read_json(file), {})

    def test_parse_refuses_whatever_could_not_be_stored_again(self):
        self.assertEqual(parse('{"a": [1, 1.5, "Jötunn", null, true]}'), {'a': [1, 1.5, 'Jötunn', None, True]})
        self.assertEqual(parse('[' * 500 + ']' * 500), json.loads('[' * 500 + ']' * 500))
        for bad in ('NaN', '[Infinity]', '{"a": -Infinity}', '1e999', '[-1e999]', '"\\ud800"', '{"\\udfff": 1}',
                    '[' * 100000 + ']' * 100000, '{broken', '', '{"a": 1} trailing'):
            with self.assertRaises(ValueError, msg=bad[:40]):
                parse(bad)

    def test_encode_refuses_what_is_not_json(self):
        for bad in ({'a': float('nan')}, [float('inf')], {'a': '\ud800'}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                encode(bad)
