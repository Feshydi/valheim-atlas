#!/usr/bin/env python3
"""Local, offline Valheim No Map atlas. Python 3.9+, standard library only."""
import argparse
import os
import sys
from pathlib import Path

from atlas.i18n import DICTIONARIES, pick
from atlas.page import WEB, build_page, scene
from atlas.server import serve
from atlas import theming
from atlas.world import Worlds

FROZEN = getattr(sys, 'frozen', False)  # running as the built ValheimAtlas.exe
TITLE = "Valheim — Traveller's Atlas"


def app_dir(variable):
    """The atlas's folder under a per-user Windows folder: APPDATA follows the user, so it holds
    the worlds; LOCALAPPDATA stays on the machine, so it holds what the window caches.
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
    parser.add_argument('--data', type=Path, default=app_dir('APPDATA') / 'worlds',
                        help='The folder that holds the worlds, one subfolder each')
    parser.add_argument('--world', help='The world to open, check or export; by default the one opened last')
    parser.add_argument('--port', type=int, default=0, help='0: pick a free port')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--app', action='store_true', default=FROZEN,
                        help='A window of its own; closing it stops the atlas')
    job = parser.add_mutually_exclusive_group()
    job.add_argument('--export', type=Path, help='Write a standalone HTML file of one world and exit')
    parser.add_argument('--language', choices=sorted(DICTIONARIES),
                        help='The language of the exported page; by default the one chosen in the atlas, else English')
    job.add_argument('--check', action='store_true', help='Validate every world, or the one named, and exit')
    return parser.parse_args()


def main():
    args = parse_args()
    if hasattr(sys.stdout, 'reconfigure'):  # a console that cannot show a letter of a name still gets the line
        sys.stdout.reconfigure(errors='replace')
    worlds = Worlds(args.data)
    try:
        if args.world and args.data.is_dir():
            worlds.get(args.world)  # a mistyped name is said so, not quietly replaced by another world
        if not (args.check or args.export):
            return serve(args.data, args.port, open_browser=not args.no_browser,
                         window=show_window if args.app else None, world=args.world)
        if not args.data.is_dir():
            raise ValueError(f'no such folder: {args.data}')
        if not worlds.names():
            raise ValueError(f'no worlds in {args.data}')
        strays = sorted(path.name for path in args.data.iterdir() if path.is_dir() and path.name not in worlds.names()
                        and not path.name.startswith('.'))
        if strays:
            raise ValueError(f'not a world name, so not a world: {", ".join(strays)}')
        if args.export:
            world = worlds.get(args.world or worlds.default())
            language = args.language or pick(worlds.settings().get('language'))
            shown = {'world': world.name, **scene(world.read(), language)}
            settings = worlds.settings()
            page = build_page(shown, language=language, theme=theming.pick(settings.get('theme')),
                              scale=theming.pick_scale(settings.get('scale')))
            args.export.write_text(page, encoding='utf-8')
            return print(args.export.resolve())
        for name in [args.world] if args.world else worlds.names():
            try:
                found = worlds.get(name).read().datasets
            except ValueError as e:
                raise ValueError(f'{name}: {e}') from None
            print(f'{name}: OK, {len(found)} dataset(s), {sum(len(d["islands"]) for d in found)} island(s).')
    except (ValueError, OSError) as e:
        sys.exit(f'Data error: {e}')


if __name__ == '__main__':
    main()
