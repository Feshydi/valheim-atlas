"""Languages: the dictionaries of every text the atlas shows, and the one way to put a message in words.

A dictionary is atlas/locales/<code>.json: {key: text}, where {name} stands for a value filled in.
English is the source: every key is there, and a key another dictionary lacks is said in English.
A new language is a new file; nothing else has to change.
"""
import json
import re
from pathlib import Path

LOCALES = Path(__file__).parent / 'locales'
SOURCE = 'en'
DICTIONARIES = {path.stem: json.loads(path.read_text(encoding='utf-8')) for path in sorted(LOCALES.glob('*.json'))}
_PLACEHOLDER = re.compile(r'\{(\w+)\}')


def words(language):
    """Every text in the language, with English for what it does not have yet."""
    return {**DICTIONARIES[SOURCE], **DICTIONARIES.get(language, {})}


def names():
    """{code: name of the language in itself}, for choosing one."""
    return {code: words(code)['language.name'] for code in DICTIONARIES}


def pick(saved=None, accept=None):
    """The language to speak: the one chosen before, else the first the system asks for that
    there is a dictionary of (from an Accept-Language header), else English."""
    if known(saved):
        return saved
    asked = []
    for part in (accept if isinstance(accept, str) else '').split(','):
        tag, *params = [piece.strip() for piece in part.split(';')]
        weight = next((value for name, _, value in (p.partition('=') for p in params) if name.strip().lower() == 'q'), '1')
        try:
            weight = float(weight)
        except ValueError:
            continue
        if 0 < weight <= 1:  # q=0 is "not this one"; anything outside 0..1, NaN included, is not a weight
            asked.append((-weight, len(asked), tag.split('-')[0].lower()))
    return next((code for *_, code in sorted(asked) if code in DICTIONARIES), SOURCE)


def known(language):
    """Whether this is the code of a language there is a dictionary of."""
    return isinstance(language, str) and language in DICTIONARIES


class Term(str):
    """A word kept by its key, such as the name of a field, said in the language of the message it is in."""


class Problem(ValueError):
    """Something the atlas tells the person using it: a key of the dictionaries and the values to fill in.

    As a string it is the English text, so logs and the command line read as before.
    """

    def __init__(self, key, /, **params):
        super().__init__(key)
        self.key, self.params = key, params

    def __str__(self):
        return say(self)


def _fill(text, params, language):
    def value(name):
        found = params[name]
        if isinstance(found, Term):
            return words(language)[found]
        if isinstance(found, BaseException):
            return say(found, language)
        return str(found)

    return _PLACEHOLDER.sub(lambda m: value(m[1]), text)


def say(message, language=SOURCE, /, **params):
    """A message in words: a key with its values, a Problem, an OSError, or any other error as Python put it."""
    if isinstance(message, Problem):
        return _fill(words(language)[message.key], message.params, language)
    if isinstance(message, OSError):
        reason = message.strerror or str(message)
        return reason + (f': {Path(message.filename).name}' if message.filename else '')
    if isinstance(message, BaseException):
        return str(message)
    return _fill(words(language)[message], params, language)
