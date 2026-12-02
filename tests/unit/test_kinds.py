"""Marker kinds a player adds to a world."""
import json

from atlas.kinds import KINDS_FILE, MAX_KINDS, read_kinds, validate_kinds, write_kinds
from tests.helpers import TempDirCase


def kinds_doc(**kinds):
    return {'schema_version': 1, 'kinds': kinds}


class KindsTest(TempDirCase):
    def test_roundtrip_trims_and_keeps_emoji(self):
        self.assertEqual(read_kinds(self.tmp), {})
        write_kinds(self.tmp, kinds_doc(custom_1=[' Amber ', ' 🟡 '], custom_2=['Guck', '🟢']))
        self.assertEqual(read_kinds(self.tmp), {'custom_1': ['Amber', '🟡'], 'custom_2': ['Guck', '🟢']})
        self.assertIn('🟡', (self.tmp / KINDS_FILE).read_text(encoding='utf-8'))
        self.assertEqual([f.name for f in self.tmp.iterdir()], [KINDS_FILE])

    def test_rejects_invalid_kinds(self):
        good = ['Amber', '🟡']
        bad = [None, [], {'schema_version': 2, 'kinds': {}}, {'schema_version': 1, 'kinds': []},
               kinds_doc(home=good), kinds_doc(custom_x=good), kinds_doc(custom_12345=good), kinds_doc(custom_1='Amber'),
               kinds_doc(custom_1=['Amber']), kinds_doc(custom_1=['', '🟡']), kinds_doc(custom_1=['  ', '🟡']),
               kinds_doc(custom_1=['x' * 41, '🟡']), kinds_doc(custom_1=['Amber', '']), kinds_doc(custom_1=['Amber', 'x' * 9]),
               kinds_doc(custom_1=[5, '🟡']), kinds_doc(**{f'custom_{n}': good for n in range(MAX_KINDS + 1)})]
        for doc in bad:
            with self.assertRaises(ValueError, msg=doc):
                validate_kinds(doc)
            with self.assertRaises(ValueError, msg=doc):
                write_kinds(self.tmp, doc)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_damaged_file_is_an_error(self):
        self.put(KINDS_FILE, json.dumps(kinds_doc(home=['Base', '🏠'])))
        with self.assertRaises(ValueError):
            read_kinds(self.tmp)
