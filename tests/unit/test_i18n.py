"""Dictionaries, the language picked for a request, and messages put in words."""
import ast
import json
import re
import unittest
from unittest import mock

from atlas.catalog import BIOMES, KIND_GROUPS, KINDS
from atlas.i18n import DICTIONARIES, LOCALES, SOURCE, Problem, Term, names, pick, say, words
from atlas.world import Conflict, NotFound
from tests.helpers import ROOT

PLACEHOLDER = re.compile(r'\{(\w+)\}')
EN = DICTIONARIES[SOURCE]

# Keys built from parts at run time, each spelled out with every key it can become.
DYNAMIC_PYTHON = {
    "f'error.nothing_to_{what}'": ['error.nothing_to_undo', 'error.nothing_to_redo'],
    "f'error.duplicate_{what}'": ['error.duplicate_dataset', 'error.duplicate_island', 'error.duplicate_marker'],
    "f'term.{what}_id'": ['term.dataset_id', 'term.island_id', 'term.marker_id'],
    "f'kind.{kind}'": [f'kind.{kind}' for kind in KINDS],
    "f'group.{group}'": [f'group.{group}' for group in KIND_GROUPS],
    "f'biome.{key}'": [f'biome.{key}' for key in BIOMES],
}
DYNAMIC_JS = {
    "`dialog.${marker ? 'edit' : 'new'}_${map ? 'map_marker' : 'marker'}`":
        ['dialog.edit_marker', 'dialog.new_marker', 'dialog.edit_map_marker', 'dialog.new_map_marker'],
}


def placeholders(text):
    return set(PLACEHOLDER.findall(text))


def python_uses():
    """{key: [names of the values given with it, or None where they are not given at the same place]}."""
    uses = {}
    for path in [*sorted((ROOT / 'atlas').glob('*.py')), ROOT / 'map.py']:
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Call) and node.args and (
                    getattr(node.func, 'id', None) in ('Problem', 'Term', 'say') or getattr(node.func, 'attr', None) == '__init__'):
                key, given = node.args[0], {k.arg for k in node.keywords}
            elif isinstance(node, ast.Subscript) and isinstance(node.slice, (ast.Constant, ast.JoinedStr)):
                key, given = node.slice, None
            else:
                continue
            if isinstance(key, ast.JoinedStr):
                for found in DYNAMIC_PYTHON.get(ast.unparse(key), [f'unlisted dynamic key {ast.unparse(key)} in {path.name}']):
                    uses.setdefault(found, []).append(given)
            elif isinstance(key, ast.Constant) and isinstance(key.value, str) and re.fullmatch(r'[a-z_]+\.[a-z0-9_.]+', key.value):
                uses.setdefault(key.value, []).append(given)
    return uses


def script_uses():
    """{key: [names of the values given with it]} for every t(...) in app.js."""
    script = (ROOT / 'atlas/web/app.js').read_text(encoding='utf-8')
    uses = {}
    for call in re.finditer(r"(?<![\w.$])(?<!function )t\((`[^`]*`|[^,)]*)(?=(?:, \{([^{}]*)\})?)", script):
        argument, params = call[1], {part.split(':')[0].strip() for part in (call[2] or '').split(',') if part.strip()}
        keys = DYNAMIC_JS.get(argument) if argument.startswith('`') else re.findall(r"'([^']*)'", argument)
        for key in keys or [f'unreadable key {argument}']:
            uses.setdefault(key, []).append(params)
    return uses


def template_uses():
    template = (ROOT / 'atlas/web/template.html').read_text(encoding='utf-8')
    found = re.findall(r'\{\{(.*?)\}\}', template)
    return {key: [set()] for key in found}


class DictionariesTest(unittest.TestCase):
    def test_there_is_english_and_more(self):
        self.assertEqual(SOURCE, 'en')
        self.assertIn('ru', DICTIONARIES)

    def test_every_dictionary_has_exactly_the_keys_and_placeholders_of_english(self):
        for language, dictionary in DICTIONARIES.items():
            self.assertEqual(sorted(EN.keys() - dictionary.keys()), [], f'{language}: missing')
            self.assertEqual(sorted(dictionary.keys() - EN.keys()), [], f'{language}: extra')
            for key, text in dictionary.items():
                self.assertIsInstance(text, str, f'{language}: {key}')
                self.assertTrue(text.strip(), f'{language}: {key} is empty')
                self.assertEqual(placeholders(text), placeholders(EN[key]), f'{language}: {key}')

    def test_no_key_is_written_twice_in_a_file(self):
        def unique(pairs):
            keys = [key for key, _ in pairs]
            self.assertEqual(sorted({k for k in keys if keys.count(k) > 1}), [], file.name)
            return dict(pairs)

        for file in LOCALES.glob('*.json'):
            json.loads(file.read_text(encoding='utf-8'), object_pairs_hook=unique)

    def test_every_language_is_named_in_itself_and_apart(self):
        self.assertEqual(list(names()), list(DICTIONARIES))
        self.assertEqual(names()['en'], 'English')
        self.assertEqual(len(set(names().values())), len(DICTIONARIES))

    def test_every_key_the_code_uses_is_in_english_with_the_values_it_needs(self):
        uses = {}
        for found in (python_uses(), script_uses(), template_uses()):
            for key, given in found.items():
                uses.setdefault(key, []).extend(given)
        self.assertEqual(sorted(uses.keys() - EN.keys()), [])
        for key, given in uses.items():
            for params in given:
                if params is not None and key in EN:
                    self.assertLessEqual(placeholders(EN[key]), params, key)

    def test_every_english_key_is_used(self):
        used = python_uses().keys() | script_uses().keys() | template_uses().keys()
        self.assertEqual(sorted(EN.keys() - used), [])

    def test_the_catalog_is_named(self):
        for key in [*(f'biome.{b}' for b in BIOMES), *(f'group.{g}' for g in KIND_GROUPS), *(f'kind.{k}' for k in KINDS)]:
            self.assertIn(key, EN)


class PickTest(unittest.TestCase):
    def test_the_language_spoken(self):
        cases = [
            ('ru', None, 'ru'), ('ru', 'en', 'ru'), ('en', 'ru', 'en'),  # the choice saved wins
            ('xx', 'ru', 'ru'), ('', 'ru', 'ru'), (5, 'ru', 'ru'), (None, None, 'en'), (None, '', 'en'),
            (None, 'ru', 'ru'), (None, 'RU', 'ru'), (None, 'ru-RU', 'ru'), (None, 'en-GB', 'en'),
            (None, 'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7', 'ru'),
            (None, 'en, ru', 'en'), (None, 'ru, en', 'ru'),
            (None, 'en;q=0.5,ru;q=0.9', 'ru'), (None, 'en;q=0.5, ru', 'ru'), (None, 'de,fr;q=0.9,ru;q=0.1', 'ru'),
            (None, 'de, fr', 'en'), (None, '*', 'en'), (None, '*, ru;q=0.5', 'ru'),
            (None, ';;,,=;q=', 'en'), (None, 'ru;q=abc', 'en'), (None, 'ru;q=abc, en;q=0.1', 'en'), (None, '-, ru', 'ru'),
            # Weights as the standard allows them: spaces, any case, other parameters; q=0 means "not this one".
            (None, 'en;q=0.1, ru; q=0.9', 'ru'), (None, 'ru;Q=0.9,en;q=0.5', 'ru'), (None, 'ru;level=1;q=0.5, en;q=0.4', 'ru'),
            (None, 'ru;q=0', 'en'), (None, 'ru;q=0, en;q=0.1', 'en'), (None, 'en;q=nan, ru', 'ru'), (None, 'en;q=2, ru;q=0.5', 'ru'),
            # A saved choice that is not text at all is no choice.
            ([], 'ru', 'ru'), ({'ru': 1}, None, 'en'), (['ru'], None, 'en'), (None, 5, 'en'),
        ]
        for saved, accept, expected in cases:
            self.assertEqual(pick(saved, accept), expected, msg=(saved, accept))


class SayTest(unittest.TestCase):
    def ru(self, key, /, **params):
        return PLACEHOLDER.sub(lambda m: str(params[m[1]]), words('ru')[key])

    def test_a_problem_is_english_as_a_string_and_said_in_any_language(self):
        problem = NotFound('Мир')
        self.assertIsInstance(problem, ValueError)
        self.assertEqual((str(problem), say(problem), say(problem, 'en')), ('No such world: Мир',) * 3)
        self.assertEqual(say(problem, 'ru'), self.ru('error.no_world', name='Мир'))
        self.assertNotEqual(say(problem, 'ru'), str(problem))
        self.assertEqual(say(Conflict(), 'ru'), words('ru')['error.conflict'])
        self.assertEqual(say(Problem('error.too_large', limit=8), 'xx'), 'Larger than 8 bytes')

    def test_terms_and_errors_inside_a_message_are_said_in_its_language(self):
        named = Problem('error.text', what=Term('term.marker_label'), limit=120)
        self.assertEqual(str(named), 'Marker label must be 1 to 120 characters')
        self.assertEqual(say(named, 'ru'), self.ru('error.text', what=words('ru')['term.marker_label'], limit=120))
        self.assertEqual(str(Problem('error.text', what='Name', limit=3)), 'Name must be 1 to 3 characters')
        nested = Problem('error.in_file', file='01.json', reason=Problem('error.missing', key='id'))
        self.assertEqual(str(nested), '01.json: Missing "id"')
        self.assertEqual(say(nested, 'ru'), self.ru('error.in_file', file='01.json', reason=self.ru('error.missing', key='id')))
        deeper = Problem('error.internal', reason=Problem('error.in_file', file='a', reason=named))
        self.assertEqual(say(deeper, 'ru'), self.ru('error.internal', reason=self.ru('error.in_file', file='a', reason=say(named, 'ru'))))
        self.assertEqual(str(Problem('error.in_file', file='x', reason=KeyError('k'))), "x: 'k'")

    def test_a_file_error_names_the_file_and_never_its_folder(self):
        cases = [
            (FileNotFoundError(2, 'No such file or directory', r'C:\Users\secret\worlds\North\01.json'), 'No such file or directory: 01.json'),
            (PermissionError(13, 'Access is denied', '/home/secret/worlds/markers.json'), 'Access is denied: markers.json'),
            (PermissionError(13, 'Access is denied'), 'Access is denied'),
            (OSError('disk gone'), 'disk gone'),
        ]
        for error, expected in cases:
            for language in DICTIONARIES:
                self.assertEqual(say(error, language), expected, msg=(error, language))
            self.assertEqual(str(Problem('error.in_file', file='f', reason=error)), f'f: {expected}')

    def test_a_key_with_values(self):
        self.assertEqual(say('status.markers', 'en', zoom=50, count=3), '50% · markers: 3')
        self.assertEqual(say('language.name', 'ru'), names()['ru'])
        self.assertEqual(say(ValueError('plain'), 'ru'), 'plain')

    def test_a_text_a_language_lacks_is_said_in_english(self):
        partial = {key: text for key, text in DICTIONARIES['ru'].items() if key not in ('error.conflict', 'term.island_id')}
        with mock.patch.dict(DICTIONARIES, ru=partial):
            self.assertEqual(say(Conflict(), 'ru'), EN['error.conflict'])
            self.assertEqual(say(Problem('error.text', what=Term('term.island_id'), limit=1), 'ru'),
                             self.ru('error.text', what='Island id', limit=1))
            self.assertEqual(words('ru')['term.island_id'], 'Island id')
        self.assertNotEqual(say(Conflict(), 'ru'), EN['error.conflict'])
