"""Worlds on disk, and the one way anything in them is read or changed.

A world is a folder: one dataset ("area") per JSON file, plus kinds.json.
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
from . import theming
from .storage import MAX_FILE, encode, locked, read_json, write_bytes, write_json
from .validation import SCHEMA_VERSION, claim_id, field, schema, text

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
    kinds: dict     # {kind: [name, icon]} added to this world
    revision: str
    undo: int       # how many changes of the map can be undone, and redone
    redo: int


def _natural(path):
    """Sort key that puts area_2 before area_10."""
    return [(0, int(part), '') if part else (1, 0, text.casefold())
            for part, text in re.findall(r'([0-9]+)|([^0-9]+)', path.name)]


# How long after a change a file's time of change can still be shared by a second write.
# ponytail: 2 s covers FAT's 2-second clock and NTFS's lazy updates; a network folder with a skewed clock may need more.
SETTLED_NS = 2_000_000_000


class World:
    def __init__(self, folder):
        self.folder = folder
        self._lock = threading.Lock()
        self._undo, self._redo = [], []  # one list per change: [(file name, its bytes before the change or None)]
        self._seen = None  # the revision this world last had in our hands
        self._hashes = {}  # file name -> (size, time of change, hash, when hashed): a file is read again only when changed

    @property
    def name(self):
        return self.folder.name

    # ---------- Reading ----------

    def _files(self):
        return sorted((path for path in self.folder.glob('*.json') if path.is_file()), key=_natural)

    def _revision(self):
        """A hash of the names and contents of the files. Asked for often, so a file is read only
        when its size or time of change differs from the last look; one too large to be a
        document is not read at all.

        A file hashed soon after it changed is read again: the clock of a file system is coarse,
        and a second write of the same size in the same tick would look like no change at all.
        """
        digest, hashes = hashlib.sha256(), {}
        for path in self._files():
            stat = path.stat()
            known = self._hashes.get(path.name, ())
            if known[:2] != (stat.st_size, stat.st_mtime_ns) or known[3] - stat.st_mtime_ns < SETTLED_NS:
                content = path.read_bytes() if stat.st_size <= MAX_FILE else b''
                known = (stat.st_size, stat.st_mtime_ns, hashlib.sha256(content).hexdigest(), time.time_ns())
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

    def _kinds_file(self):
        """The path of the kinds file, however its name is cased on disk."""
        return next((path for path in self._files() if path.name.lower() == KINDS_FILE), self.folder / KINDS_FILE)

    def _kinds_doc(self):
        """The whole document of the kinds file; its 'kinds' holds what the atlas keeps there."""
        path = self._kinds_file()
        if not path.exists():
            return {'schema_version': SCHEMA_VERSION, 'kinds': {}}
        if not path.is_file():
            raise Problem('error.folder')
        doc = read_json(path)
        schema(doc)
        field(doc, 'kinds')
        return doc

    def _load(self):
        """Everything in the folder, validated: ([(path, dataset)], kinds). Errors name the file."""
        datasets, ids = [], set()
        for path in self._files():
            if path.name.lower() == KINDS_FILE:
                continue
            try:
                dataset = validate_dataset(read_json(path))
                claim_id(ids, dataset['id'], 'dataset')
            except ValueError as e:
                raise Problem('error.in_file', file=path.name, reason=e) from None
            datasets.append((path, dataset))
        try:
            kinds = validate_kinds(self._kinds_doc()['kinds'])
        except ValueError as e:
            raise Problem('error.in_file', file=self._kinds_file().name, reason=e) from None
        return datasets, kinds

    def stamp(self):
        """(revision, undo, redo) without reading what the files hold: cheap enough to ask often."""
        with self._lock:
            return self._sync(), len(self._undo), len(self._redo)

    def _snapshot(self):
        revision = self._sync()
        datasets, kinds = self._load()
        return Snapshot([dataset for _, dataset in datasets], kinds,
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

    def _put(self, *files):
        """Write dataset files, each a (path, bytes or None to remove it), as one change; remember what
        was there, for undo."""
        self._undo.append(self._swap(files))
        del self._undo[:-HISTORY_LIMIT]
        self._redo.clear()

    def _swap(self, files):
        """Write (path, data) pairs as one: if one cannot be written, those written already are put
        back as they were, so a change of two files never stays half made. Returns the files as they
        were before, by file name."""
        before = [(path.name, path.read_bytes() if path.exists() else None) for path, _ in files]
        written = []
        try:
            for (path, data), (_, was) in zip(files, before):
                self._set(path, data)
                written.append((path, was))
        except BaseException:
            for path, was in reversed(written):
                self._set(path, was)  # ponytail: if putting back fails too, the files say what happened
            raise
        return before

    def _step(self, source, target, what):
        if not source:
            raise Problem(f'error.nothing_to_{what}')
        target.append(self._swap([(self.folder / name, data) for name, data in source[-1]]))
        source.pop()

    @staticmethod
    def _file_of(datasets, dataset_id):
        for path, dataset in datasets:
            if dataset['id'] == dataset_id:
                return path
        raise Problem('error.no_area', id=repr(dataset_id))

    def _save_area(self, loaded, payload):
        """An area as it should be. With `also`, a second area changes in the same step: a marker
        dragged from an island of one area onto an island of another leaves the first and joins the
        second at once, so it is never in both or in neither, and one undo takes it back."""
        areas = [validate_dataset(field(payload, 'area'))]
        if 'also' in payload:
            areas.append(validate_dataset(payload['also']))
            if areas[1]['id'] == areas[0]['id']:
                raise Problem('error.change')
        self._put(*((self._file_of(loaded[0], area['id']), encode(area)) for area in areas))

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
        self._put((self.folder / f'{area["id"]}.json', encode(area)))
        return {'area': area['id']}

    def _delete_area(self, loaded, payload):
        self._put((self._file_of(loaded[0], payload.get('id')), None))

    def _new_kind(self, loaded, payload):
        datasets, kinds = loaded
        value = validate_kind(payload.get('label'), payload.get('icon'))
        # A number is never given twice: not even one whose kind was removed while markers still use it.
        used = [*kinds, *(m['kind'] for _, d in datasets for island in d['islands'] for m in island.get('markers', []))]
        kind = f'{PREFIX}{1 + max(map(number_of, used), default=0)}'
        # Whatever else the file holds stays.
        self._set(self._kinds_file(), encode({**self._kinds_doc(), 'kinds': validate_kinds({**kinds, kind: value})}))
        return {'kind': kind}

    _CHANGES = {
        'area': _save_area,
        'new_area': _new_area,
        'delete_area': _delete_area,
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
        """Note the world shown last (world=), the language chosen (language=), the theme (theme=)
        or the scale of the interface (scale=)."""
        if 'language' in notes and not known(notes['language']):
            raise Problem('error.language', value=repr(notes['language']))
        if 'theme' in notes and not theming.known(notes['theme']):
            raise Problem('error.theme', value=repr(notes['theme']))
        if 'scale' in notes and not theming.known_scale(notes['scale']):
            raise Problem('error.scale', value=repr(notes['scale']))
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
