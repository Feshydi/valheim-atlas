"""Saving what the browser editor does to an area: a dataset in a file of its own."""
import re

from .datasets import dataset_files, is_dataset_file, validate_dataset, world_state
from .storage import write_json

MAX_NAME = 80
_AREA = re.compile(r'area_([0-9]{1,6})')
FILE_KEY = 'file'  # the page is told the file of each dataset under this key and sends it back
STATE_KEY = 'state'  # the fingerprint of the world the page was loaded with
_FILE_NAME = re.compile(r'\w[\w .()-]{0,99}')  # a bare name: no separators, no drive, no leading dot


def _file_of(folder, dataset_id):
    """The file that holds the dataset and what it holds, or (None, {})."""
    return next(((file, saved) for file, saved in dataset_files(folder)
                 if isinstance(saved, dict) and saved.get('id') == dataset_id), (None, {}))


def _new_file(folder, dataset_id, wanted):
    """The file a dataset without one goes to.

    A dataset that was deleted and is being brought back names the file it had, and gets it
    if that is a plain dataset file name and still free. Otherwise it is area_N.json: the
    number of the id itself while that file is free, else the next one. Nothing but such a
    checked name or a number reaches the path, so no request can write outside the folder.
    """
    if (isinstance(wanted, str) and _FILE_NAME.fullmatch(wanted) and is_dataset_file(wanted)
            and not (folder / wanted).exists()):
        return folder / wanted
    own = folder / f'{dataset_id}.json'
    if _AREA.fullmatch(dataset_id) and not own.exists():
        return own
    numbers = [int(_AREA.fullmatch(file.stem)[1]) for file in folder.glob('area_*.json') if _AREA.fullmatch(file.stem)]
    return folder / f'area_{max(numbers, default=0) + 1}.json'


def write_drawing(folder, doc):
    """Store the dataset in the file that holds its id, or in a new one; {'deleted': True} removes it.

    A page that names the state of the world it was loaded with is refused once the files
    have changed since: what it sends is a whole dataset, and would overwrite the newer one.
    """
    if not isinstance(doc, dict) or not isinstance(doc.get('id'), str):
        raise ValueError('Invalid drawing')
    if doc.get(STATE_KEY) not in (None, world_state(folder)):
        raise ValueError('The map files have changed since this page was loaded: press Reload')
    wanted = doc.get(FILE_KEY)
    doc = {key: value for key, value in doc.items() if key not in (FILE_KEY, STATE_KEY)}
    file, saved = _file_of(folder, doc['id'])
    if doc.get('deleted') is True:
        if file:
            file.unlink()
        return
    name = doc.get('name', doc['id'])
    # A name written by hand is a free note and stays as it is; the rule is for names given here.
    renamed = file is None or doc.get('name') != saved.get('name')
    if renamed and (not isinstance(name, str) or not 0 < len(name) <= MAX_NAME):
        raise ValueError(f'Area name must be 1 to {MAX_NAME} characters')
    validate_dataset(doc, set())
    write_json(file or _new_file(folder, doc['id'], wanted), doc)
