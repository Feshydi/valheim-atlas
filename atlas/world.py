"""Worlds on disk, and the one way anything in them is read or changed.

A world is a folder: one dataset ("area") per JSON file, plus markers.json and kinds.json.
Every reader gets a snapshot with the revision of the folder it was taken from, and every
change names the revision it was made against. A change against anything but the current
revision is refused, whoever made the difference: another page, or a file edited by hand.
"""
import hashlib
import os
import re
import threading
import time
from typing import NamedTuple

from .datasets import validate_dataset
from .i18n import Problem, known
from .kinds import PREFIX, number_of, validate_kind, validate_kinds
from .markers import validate_markers
from . import theming
from .storage import MAX_FILE, encode, locked, read_json, write_bytes, write_json
from .validation import SCHEMA_VERSION, claim_id, field, schema, text

MARKER_FILE = 'markers.json'
KINDS_FILE = 'kinds.json'
# Next to the worlds, under names no world can have: a world name never starts with a dot.
SETTINGS_FILE = '.settings.json'
TRASH = '.deleted'
HISTORY_LIMIT = 30
_AREA = re.compile(r'area_([0-9]+)', re.I)
_NAME = re.compile(r"\w[\w .()'-]{0,58}")  # one folder name: no separators, no drive, no leading dot
# Names Windows keeps for itself, whatever follows the first dot.
_DEVICES = {'con', 'prn', 'aux', 'nul', *(port + digit for port in ('com', 'lpt') for digit in '0123456789¹²³')}


class Conflict(Problem):
    """The world is no longer the one the change was made against."""

    def __init__(self):
        super().__init__('error.conflict')


class NotFound(Problem):
    """There is no such world."""

    def __init__(self, name):
        super().__init__('error.no_world', name=name)


class Snapshot(NamedTuple):
    datasets: list  # in file order
    markers: list   # personal markers
    kinds: dict     # {kind: [name, icon]} added to this world
    revision: str
    undo: int       # how many changes of the map can be undone, and redone
    redo: int


def _natural(path):
    """Sort key that puts area_2 before area_10."""
    return [(0, int(part), '') if part else (1, 0, text.casefold())
            for part, text in re.findall(r'([0-9]+)|([^0-9]+)', path.name)]


class World:
    def __init__(self, folder):
        self.folder = folder
        self._lock = threading.Lock()
        self._undo, self._redo = [], []  # (file name, its bytes before the change or None)
        self._seen = None  # the revision this world last had in our hands
        self._hashes = {}  # file name -> (size, time of change, hash): a file is read again only when changed

    @property
    def name(self):
        return self.folder.name

    # ---------- Reading ----------

    def _files(self):
        return sorted((path for path in self.folder.glob('*.json') if path.is_file()), key=_natural)

    def _revision(self):
        """A hash of the names and contents of the files. Asked for often, so a file is read only
        when its size or time of change differs from the last look; one too large to be a
        document is not read at all."""
        digest, hashes = hashlib.sha256(), {}
        for path in self._files():
            stat = path.stat()
            known = self._hashes.get(path.name, ())
            if known[:2] != (stat.st_size, stat.st_mtime_ns):
                content = path.read_bytes() if stat.st_size <= MAX_FILE else b''
                known = (stat.st_size, stat.st_mtime_ns, hashlib.sha256(content).hexdigest())
            hashes[path.name] = known
            digest.update(f'{path.name}\0{known[0]}\0{known[2]}\0'.encode('utf-8'))
        self._hashes = hashes
        return digest.hexdigest()[:16]

    def _sync(self):
        """The current revision. Files that changed behind our back void the history made before."""
        now = self._revision()
        if now != self._seen:
            self._undo.clear()
            self._redo.clear()
            self._seen = now
        return now

    def _fixed(self, name):
        """The path of one of the two fixed files, however its name is cased on disk."""
        return next((path for path in self._files() if path.name.lower() == name), self.folder / name)

    def _fixed_doc(self, name, key, empty):
        """The whole document of one of the two fixed files; its `key` holds what the atlas keeps there."""
        path = self._fixed(name)
        if not path.exists():
            return {'schema_version': SCHEMA_VERSION, key: empty}
        if not path.is_file():
            raise Problem('error.folder')
        doc = read_json(path)
        schema(doc)
        field(doc, key)
        return doc

    def _load(self):
        """Everything in the folder, validated: ([(path, dataset)], markers, kinds). Errors name the file."""
        datasets, ids = [], set()
        for path in self._files():
            if path.name.lower() in (MARKER_FILE, KINDS_FILE):
                continue
            try:
                dataset = validate_dataset(read_json(path))
                claim_id(ids, dataset['id'], 'dataset')
            except ValueError as e:
                raise Problem('error.in_file', file=path.name, reason=e) from None
            datasets.append((path, dataset))
        fixed = []
        for name, key, empty, validate in ((MARKER_FILE, 'markers', [], validate_markers),
                                           (KINDS_FILE, 'kinds', {}, validate_kinds)):
            try:
                fixed.append(validate(self._fixed_doc(name, key, empty)[key]))
            except ValueError as e:
                raise Problem('error.in_file', file=self._fixed(name).name, reason=e) from None
        return (datasets, *fixed)

    def _store(self, name, key, value):
        """Put what the atlas keeps in one of the two fixed files; whatever else the file holds stays."""
        self._set(self._fixed(name), encode({**self._fixed_doc(name, key, value), key: value}))

    def stamp(self):
        """(revision, undo, redo) without reading what the files hold: cheap enough to ask often."""
        with self._lock:
            return self._sync(), len(self._undo), len(self._redo)

    def _snapshot(self):
        revision = self._sync()
        datasets, markers, kinds = self._load()
        return Snapshot([dataset for _, dataset in datasets], markers, kinds,
                        revision, len(self._undo), len(self._redo))

    def read(self):
        with self._lock:
            return self._snapshot()

    # ---------- Changing ----------

    def change(self, base, op, payload):
        """Apply one change made against the revision `base`.

        Returns what the change produced and the world as that change left it. Nothing else
        touches the world meanwhile: not another thread, not another process.
        """
        if not isinstance(payload, dict):
            raise Problem('error.change')
        with self._lock, locked(self.folder):
            if base != self._sync():
                raise Conflict()
            handler = self._CHANGES.get(op) if isinstance(op, str) else None
            if not handler:
                raise Problem('error.unknown_change', op=repr(op))
            try:
                result = handler(self, self._load(), payload) or {}
            finally:
                self._seen = self._revision()
            return result, self._snapshot()

    def _set(self, path, data):
        self._hashes.pop(path.name, None)  # what we write ourselves is always looked at again
        if data is None:
            path.unlink()
        else:
            write_bytes(path, data)

    def _put(self, path, data):
        """Write a dataset file (None removes it) and remember what was there, for undo."""
        before = path.read_bytes() if path.exists() else None
        self._set(path, data)
        self._undo.append((path.name, before))
        del self._undo[:-HISTORY_LIMIT]
        self._redo.clear()

    def _step(self, source, target, what):
        if not source:
            raise Problem(f'error.nothing_to_{what}')
        name, data = source[-1]
        path = self.folder / name
        current = path.read_bytes() if path.exists() else None
        self._set(path, data)
        source.pop()
        target.append((name, current))

    @staticmethod
    def _file_of(datasets, dataset_id):
        for path, dataset in datasets:
            if dataset['id'] == dataset_id:
                return path
        raise Problem('error.no_area', id=repr(dataset_id))

    def _save_area(self, loaded, payload):
        area = validate_dataset(field(payload, 'area'))
        self._put(self._file_of(loaded[0], area['id']), encode(area))

    def _new_area(self, loaded, payload):
        name = text(payload.get('name'), 'Area name')
        ids = {dataset['id'] for _, dataset in loaded[0]}
        taken = [*ids, *(path.stem for path in self._files())]
        number = 1 + max((int(found[1]) for found in map(_AREA.fullmatch, taken) if found), default=0)
        # After the highest number in use, so files keep the order areas were added in; and never
        # onto a file or an id that exists, however it is spelled.
        while f'area_{number}' in ids or (self.folder / f'area_{number}.json').exists():
            number += 1
        area = {'schema_version': SCHEMA_VERSION, 'id': f'area_{number}', 'name': name,
                'origin': [0, 0], 'bounds': [0, 0, 1, 1], 'islands': []}
        self._put(self.folder / f'{area["id"]}.json', encode(area))
        return {'area': area['id']}

    def _delete_area(self, loaded, payload):
        self._put(self._file_of(loaded[0], payload.get('id')), None)

    def _save_marker(self, loaded, payload):
        """Put one personal marker: in the place of the one with its id, or after the others."""
        marker, markers = field(payload, 'marker'), loaded[1]
        ids = [m['id'] for m in markers]
        at = ids.index(marker.get('id')) if isinstance(marker, dict) and marker.get('id') in ids else len(markers)
        self._store(MARKER_FILE, 'markers', validate_markers([*markers[:at], marker, *markers[at + 1:]]))

    def _delete_marker(self, loaded, payload):
        """Asking twice is fine: a marker that is not there is as deleted as it gets, and nothing is written."""
        marker_id = text(field(payload, 'id'), 'Marker id')
        kept = [m for m in loaded[1] if m['id'] != marker_id]
        if len(kept) < len(loaded[1]):
            self._store(MARKER_FILE, 'markers', kept)

    def _new_kind(self, loaded, payload):
        datasets, markers, kinds = loaded
        value = validate_kind(payload.get('label'), payload.get('icon'))
        # A number is never given twice: not even one whose kind was removed while markers still use it.
        used = [*kinds, *(m['kind'] for m in markers),
                *(m['kind'] for _, d in datasets for island in d['islands'] for m in island.get('markers', []))]
        kind = f'{PREFIX}{1 + max(map(number_of, used), default=0)}'
        self._store(KINDS_FILE, 'kinds', validate_kinds({**kinds, kind: value}))
        return {'kind': kind}

    _CHANGES = {
        'area': _save_area,
        'new_area': _new_area,
        'delete_area': _delete_area,
        'marker': _save_marker,
        'delete_marker': _delete_marker,
        'new_kind': _new_kind,
        'undo': lambda self, loaded, payload: self._step(self._undo, self._redo, 'undo'),
        'redo': lambda self, loaded, payload: self._step(self._redo, self._undo, 'redo'),
    }


def is_world_name(value):
    """Whether this can be the name of a world, and so of its folder, on any system."""
    return (isinstance(value, str) and bool(_NAME.fullmatch(value)) and value[-1] not in ' .'
            and value.split('.')[0].rstrip().casefold() not in _DEVICES)


def world_name(value):
    if not is_world_name(value):
        raise Problem('error.world_name')
    return value


class Worlds:
    """The folder that holds the worlds, one subfolder each."""

    def __init__(self, root):
        self.root = root
        self._lock = threading.Lock()
        self._open = {}  # name -> World: one object per world, so one lock and one history

    def names(self):
        if not self.root.is_dir():
            return []
        found = [path for path in self.root.iterdir() if path.is_dir() and is_world_name(path.name)]
        return [path.name for path in sorted(found, key=_natural)]

    def _find(self, name):
        """The name as it is on disk: file systems differ on whether case matters, worlds do not."""
        wanted = world_name(name).casefold()
        return next((existing for existing in self.names() if existing.casefold() == wanted), None)

    def get(self, name):
        with self._lock:
            found = self._find(name)
            if not found:
                raise NotFound(name)
            return self._open.setdefault(found, World(self.root / found))

    def create(self, name):
        with self._lock:
            if self._find(name):
                raise Problem('error.world_exists', name=name)
            (self.root / name).mkdir(parents=True)
            return name

    def _take(self, name):
        """The world to rename or delete, out of the registry: (the name on disk, its World)."""
        found = self._find(name)
        if not found:
            raise NotFound(name)
        return found, self._open.pop(found, None) or World(self.root / found)

    def rename(self, name, new):
        """The world keeps its history: only the folder it lives in is called something else."""
        with self._lock:
            other = self._find(new)
            if other and other != self._find(name):
                raise Problem('error.world_exists', name=new)
            found, world = self._take(name)
            try:
                with world._lock:  # nothing is being written to it while it moves
                    os.rename(world.folder, self.root / new)
                    world.folder = self.root / new
            except OSError:
                new = found  # it stays where it was, and stays the same world
                raise
            finally:
                self._open[new] = world
            return new

    def delete(self, name):
        """Move the world out of sight, into the trash folder next to the worlds: nothing is destroyed."""
        with self._lock:
            found, world = self._take(name)
            if len(self.names()) < 2:
                self._open[found] = world
                raise Problem('error.last_world')
            trash = self.root / TRASH
            trash.mkdir(exist_ok=True)
            stamp = f'{found} {time.strftime("%Y-%m-%d %H%M%S")}'
            taken = {path.name.casefold() for path in trash.iterdir()}
            target = next(name for name in (stamp, *(f'{stamp} ({n})' for n in range(2, 10 ** 6)))
                          if name.casefold() not in taken)
            try:
                with world._lock:
                    os.rename(world.folder, trash / target)
            except OSError:
                self._open[found] = world
                raise

    def settings(self):
        """What the atlas notes for itself next to the worlds: {'world': shown last, 'language': chosen}.

        A note that cannot be read is not worth failing over: it is as if there were none.
        """
        file = self.root / SETTINGS_FILE
        try:
            found = read_json(file) if file.is_file() else {}
        except ValueError:
            found = {}
        return found if isinstance(found, dict) else {}

    def remember(self, **notes):
        """Note the world shown last (world=), the language chosen (language=) or the theme (theme=)."""
        if 'language' in notes and not known(notes['language']):
            raise Problem('error.language', value=repr(notes['language']))
        if 'theme' in notes and not theming.known(notes['theme']):
            raise Problem('error.theme', value=repr(notes['theme']))
        settings = self.settings()
        # The world that would be shown anyway needs no note: a new folder of worlds stays as it was.
        if any({**settings, 'world': self.default()}.get(key) != value for key, value in notes.items()):
            write_json(self.root / SETTINGS_FILE, {**settings, **notes})

    def default(self):
        """The world to show when none is asked for: the last one shown, else the first, else None."""
        names = self.names()
        if not names:
            return None
        last = self.settings().get('world')
        return last if last in names else names[0]
