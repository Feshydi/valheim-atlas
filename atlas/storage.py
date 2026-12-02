"""Files of a world: parsing, atomic writing, and a lock that holds between processes."""
import contextlib
import json
import os
import tempfile
from pathlib import Path

LOCK_FILE = '.lock'
MAX_FILE = 8_000_000  # bytes: no document of a world is larger, on disk or on its way there


def encode(doc):
    """A document as the bytes of its file. Raises ValueError for what a file cannot hold."""
    return (json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode('utf-8')


def parse(text):
    """JSON text as a document that can be stored again: every failure is a ValueError.

    Refused along with broken JSON: NaN and infinities (also as 1e999), text that is not
    valid Unicode, and nesting too deep to handle.
    """
    try:
        doc = json.loads(text)
        encode(doc)
    except RecursionError:
        raise ValueError('Nested too deep') from None
    return doc


def read_json(file):
    if file.stat().st_size > MAX_FILE:
        raise ValueError(f'Larger than {MAX_FILE} bytes')
    return parse(file.read_bytes().decode('utf-8-sig'))


def told(error):
    """An OSError in words fit for the page: what went wrong and with which file, not where it lives."""
    return f'{error.strerror or error}' + (f': {Path(error.filename).name}' if error.filename else '')


def write_bytes(file, data):
    """Write through a temporary file so a crash never leaves a half-written document."""
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=file.parent, prefix=f'.{file.stem}-', suffix='.tmp', delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, file)
    finally:
        if tmp and tmp.exists():
            tmp.unlink()


def write_json(file, doc):
    write_bytes(file, encode(doc))


@contextlib.contextmanager
def locked(folder):
    """Hold the folder for one change: no other process that asks the same way gets in meanwhile.

    The lock is the operating system's, on a file in the folder, so it is let go even if the
    process dies. Waiting for it gives up with OSError after about ten seconds.
    """
    with open(folder / LOCK_FILE, 'a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
