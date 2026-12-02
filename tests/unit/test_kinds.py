"""What the table of marker kinds added to a world must look like."""
import unittest

from atlas.kinds import MAX_KINDS, number_of, validate_kind, validate_kinds


class KindsTest(unittest.TestCase):
    def test_a_kind_is_a_trimmed_name_and_icon(self):
        self.assertEqual(validate_kind(' Amber ', ' 🟡 '), ['Amber', '🟡'])
        self.assertEqual(validate_kind('x' * 40, '👨‍👩‍👧'), ['x' * 40, '👨‍👩‍👧'])
        for label, icon in (('', '🟡'), ('  ', '🟡'), ('x' * 41, '🟡'), (None, '🟡'), (5, '🟡'), (['Amber'], '🟡'),
                            ('Amber', ''), ('Amber', ' '), ('Amber', 'x' * 9), ('Amber', None), ('Amber', 5), ('Amber', ['🟡'])):
            with self.assertRaisesRegex(ValueError, 'Kind (name|icon) must be', msg=(label, icon)):
                validate_kind(label, icon)

    def test_number_of(self):
        self.assertEqual([number_of(kind) for kind in ('custom_1', 'custom_0042', 'custom_9999', 'custom_0', 'custom_12345',
                                                       'custom_', 'custom_x', 'home', 'xcustom_1', 'custom_1 ',
                                                       'custom_' + '9' * 30, 'custom_' + '1' * 31)],
                         [1, 42, 9999, 0, 12345, 0, 0, 0, 0, 0, 10 ** 30 - 1, 0])

    def test_a_valid_table_is_returned_trimmed(self):
        self.assertEqual(validate_kinds({}), {})
        self.assertEqual(validate_kinds({'custom_2': [' Guck ', '🟢'], 'custom_1': ['Amber', '🟡']}),
                         {'custom_2': ['Guck', '🟢'], 'custom_1': ['Amber', '🟡']})
        self.assertEqual(validate_kinds({'custom_' + '9' * 30: ['Amber', '🟡']}), {'custom_' + '9' * 30: ['Amber', '🟡']})
        self.assertEqual(len(validate_kinds({f'custom_{n}': ['Amber', '🟡'] for n in range(1, MAX_KINDS + 1)})), MAX_KINDS)

    def test_every_invalid_table_is_a_value_error(self):
        good = ['Amber', '🟡']
        bad = [None, [], [['custom_1', good]], 'text', 5, {'home': good}, {'custom_x': good}, {'custom_0': good},
               {'custom_' + '1' * 31: good}, {'Custom_1': good}, {'custom_1': 'Amber'}, {'custom_1': None}, {'custom_1': {}},
               {'custom_1': ['Amber']}, {'custom_1': [*good, 'more']}, {'custom_1': ['', '🟡']}, {'custom_1': ['  ', '🟡']},
               {'custom_1': ['x' * 41, '🟡']}, {'custom_1': ['Amber', '']}, {'custom_1': ['Amber', 'x' * 9]},
               {'custom_1': [5, '🟡']}, {'custom_1': ['Amber', None]}, {'custom_1': [['Amber'], '🟡']},
               {f'custom_{n}': good for n in range(1, MAX_KINDS + 2)}]
        for kinds in bad:
            with self.assertRaises(ValueError, msg=repr(kinds)[:80]):
                validate_kinds(kinds)
