#!/usr/bin/env python3
"""Local, offline Valheim No Map atlas. Python 3.9+, standard library only."""
import argparse
import sys
from pathlib import Path

from atlas.datasets import load_datasets
from atlas.kinds import read_kinds
from atlas.markers import read_markers
from atlas.page import build_page
from atlas.server import serve

ROOT = Path(__file__).resolve().parent


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'data')
    parser.add_argument('--port', type=int, default=0, help='0: pick a free port')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--export', type=Path, help='Write a standalone HTML file and exit')
    parser.add_argument('--check', action='store_true', help='Validate and count datasets')
    return parser.parse_args()


def main():
    args = parse_args()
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
