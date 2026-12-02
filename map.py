#!/usr/bin/env python3
"""Local, offline Valheim No Map atlas. Python 3.9+, standard library only."""
import argparse
import os
import sys
from pathlib import Path

from atlas.datasets import load_datasets
from atlas.kinds import read_kinds
from atlas.markers import read_markers
from atlas.page import WEB, build_page
from atlas.server import serve

FROZEN = getattr(sys, 'frozen', False)  # running as the built ValheimAtlas.exe
TITLE = "Valheim — Traveller's Atlas"


def app_dir(variable):
    """The atlas's folder under a per-user Windows folder: APPDATA follows the user, so it holds
    the world; LOCALAPPDATA stays on the machine, so it holds what the window caches.
    Elsewhere both are ~/.local/share."""
    return Path(os.environ.get(variable) or Path.home() / '.local' / 'share') / 'ValheimAtlas'


def show_window(url):
    """The page in a window of the atlas itself, drawn by the system web view, not by a browser."""
    try:
        import webview  # the one thing outside the standard library, and only the window needs it
    except ImportError:
        sys.exit('--app needs pywebview: python -m pip install pywebview')
    webview.create_window(TITLE, url, width=1280, height=860, min_size=(520, 400))
    webview.start(storage_path=str(app_dir('LOCALAPPDATA') / 'window'), icon=str(WEB / 'icon.ico'))


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=app_dir('APPDATA') / 'data')
    parser.add_argument('--app', action='store_true', default=FROZEN,
                        help='A window of its own; closing it stops the atlas')
    parser.add_argument('--port', type=int, default=0, help='0: pick a free port')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--export', type=Path, help='Write a standalone HTML file and exit')
    parser.add_argument('--check', action='store_true', help='Validate and count datasets')
    return parser.parse_args()


def main():
    args = parse_args()
    if args.app:  # the window shows data errors itself, so nothing is checked first
        return serve(args.data, args.port, window=show_window)
    if (args.check or args.export) and not args.data.is_dir():
        sys.exit(f'Data error: no such folder: {args.data}')
    try:
        datasets = load_datasets(args.data)
        markers = read_markers(args.data)['markers']
        kinds = read_kinds(args.data)
    except (ValueError, OSError) as e:
        sys.exit(f'Data error: {e}')
    if args.check:
        print(f'OK: {len(datasets)} dataset(s), {sum(len(d["islands"]) for d in datasets)} island(s).')
    elif args.export:
        args.export.write_text(build_page(datasets, markers, kinds), encoding='utf-8')
        print(args.export.resolve())
    else:
        serve(args.data, args.port, open_browser=not args.no_browser)


if __name__ == '__main__':
    main()
