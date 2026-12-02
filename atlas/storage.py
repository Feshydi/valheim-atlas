"""Atomic JSON file writing."""
import json
import os
import tempfile
from pathlib import Path


def write_json(file, doc):
    """Write through a temporary file so a crash never leaves a half-written document."""
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=file.parent,
                                         prefix=f'.{file.stem}-', suffix='.tmp', delete=False) as f:
            tmp = Path(f.name)
            json.dump(doc, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, file)
    finally:
        if tmp and tmp.exists():
            tmp.unlink()
