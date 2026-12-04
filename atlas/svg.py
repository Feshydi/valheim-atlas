"""Rendering validated datasets to SVG: land, markers, patterns, legend."""
import html
from typing import NamedTuple

from .catalog import BIOMES, OCEAN
from .datasets import DEFAULT_LABEL_OFFSET



def paint(fill=None, stroke=None):
    """A style of theme colours: each is the name of a CSS variable the theme sets (atlas/themes)."""
    return 'style="' + '; '.join(f'{prop}: var(--{name})' for prop, name in (('fill', fill), ('stroke', stroke)) if name) + '"'


class Scene(NamedTuple):
    land: str
    markers: str
    bounds: list  # [x, y, width, height] of all datasets in world coordinates
    home: list    # [x, y] of the first base or None
    legend: str
    island_count: int


def esc(value):
    return html.escape(str(value), quote=True)


# ---------- Biome patterns ----------

_STROKE_PATTERNS = {
    'mountains': 'M8 32 L20 13 L32 32 M24 21 L29 17 L39 32',
    'swamp': 'M8 30 V12 M8 18 L2 12 M8 22 L15 15 M26 35 Q33 30 40 35',
    'plains': 'M12 30 L9 21 M12 30 L18 17 M30 35 L34 24',
    'mistlands': 'M3 14 Q13 9 23 14 T43 14 M10 30 Q20 25 30 30',
    'ashlands': 'M7 32 L16 14 L23 30 M29 10 L34 19 L40 12',
    'deep_north': 'M15 10 V26 M8 18 H22 M10 13 L20 23 M20 13 L10 23',
    'unknown': 'M0 24 L24 0 M24 48 L48 24',
}


def patterns():
    def ink(biome):
        return f'{biome}-ink'

    custom = [
        f'<pattern id="pat-ocean" width="46" height="35" patternUnits="userSpaceOnUse"><path d="M3 16 q7 -5 15 0 t15 0" fill="none" {paint(stroke=ink(OCEAN))} stroke-width="1.2" opacity=".27"/></pattern>',
        f'<pattern id="pat-meadows" width="63" height="57" patternUnits="userSpaceOnUse"><path d="M18 28 l-5 -7 M24 28 v-11 M30 28 l5 -7 M47 51 l-4 -5 M52 51 v-8 M57 51 l4 -5" fill="none" {paint(stroke=ink("meadows"))} stroke-width="1.8" stroke-linecap="round" opacity=".75"/></pattern>',
        f'<pattern id="pat-black_forest" width="65" height="76" patternUnits="userSpaceOnUse"><g {paint(fill=ink("black_forest"))} opacity=".85"><path d="M27 12 L17 28 H22 L14 41 H40 L32 28 H37Z M25 40 H29 V47 H25Z"/><path d="M55 49 L48 60 H51 L46 69 H64 L59 60 H62Z M54 68 H57 V73 H54Z"/></g></pattern>',
    ]
    strokes = [
        f'<pattern id="pat-{biome}" width="48" height="48" patternUnits="userSpaceOnUse"><path d="{d}" {paint(stroke=ink(biome))} stroke-width="2" opacity=".65" fill="none" stroke-linecap="round"/></pattern>'
        for biome, d in _STROKE_PATTERNS.items()
    ]
    return '\n'.join(custom) + ''.join(strokes)


# ---------- Land ----------

def _fill(path, biome, texture=True):
    plain = f'<path d="{path}" {paint(fill=biome)}/>'
    return plain + (f'<path d="{path}" fill="url(#pat-{biome})"/>' if texture else '')


def _peak(x, y, w, h):
    return (f'<path d="M{x-w} {y+h} L{x} {y} L{x+w} {y+h}Z" {paint(fill="mountains-ink")}/>'
            f'<path d="M{x-w*.45} {y+h*.45} L{x} {y} L{x+w*.45} {y+h*.45} L{x+2} {y+h*.36} L{x-7} {y+h*.56}Z" {paint(fill="snow")}/>')


def _region(index, region):
    path, biome, peaks = esc(region['path']), region['biome'], region.get('peaks', [])
    # Drawn peaks replace the default pattern.
    return (f'<g data-region="{index}">' + _fill(path, biome, texture=not peaks)
            + f'<path d="{path}" fill="none" {paint(stroke=f"{biome}-ink")} stroke-width="1.7" stroke-dasharray="5 4"/>'
            + ''.join(_peak(*p) for p in peaks) + '</g>')


def _island(island, clip_id):
    outline = esc(island['outline'])
    regions = ''.join(_region(i, r) for i, r in enumerate(island.get('regions', [])))
    return (f'<g data-island="{esc(island["id"])}"><title>{esc(island.get("name", island["id"]))}</title>'
            f'<clipPath id="{clip_id}"><path d="{outline}"/></clipPath>'
            f'{_fill(outline, island["biome"])}<g clip-path="url(#{clip_id})">{regions}</g>'
            f'<path d="{outline}" fill="none" {paint(stroke="coast")} stroke-width="2.8" stroke-dasharray="8 5"/></g>')


# ---------- Dataset markers ----------

_ICONS = {
    'home': '<path d="M-16 -2 L0 -17 L16 -2Z" fill="#c77950" stroke="#985e40" stroke-width="1.5"/><rect x="-12" y="-2" width="24" height="19" rx="1" fill="#dbb27c" stroke="#986e48"/><path d="M-4 17 V5 H4 V17" fill="#77583d"/><rect x="5" y="0" width="5" height="5" fill="#7caab6"/>',
    'spawn': '<path d="M-12 8 L-16 -3 L-7 -13 L6 -9 L15 2 L10 11Z" fill="#b9bcc2" stroke="#7c828c"/><path d="M-7 -13 L-4 5 L10 11 M-16 -3 L-4 5 L15 2" fill="none" stroke="#e7e8e9"/>',
    'boss': '<circle r="6" fill="#c69a54" stroke="#654b2f" stroke-width="1.5"/>',
    'portal': '<circle r="11" fill="#986842" stroke="#f1b85c" stroke-width="3"/><circle r="6" fill="#45464b"/>',
    'trader': '<rect x="-10" y="-8" width="20" height="16" rx="2" fill="#d5ab5b" stroke="#72542f"/><path d="M-5 -8 V-13 H5 V-8 M-10 -1 H10" fill="none" stroke="#72542f" stroke-width="2"/>',
    'outpost': '<path d="M-11 10 V-3 L0 -13 L11 -3 V10Z" fill="#c49a63" stroke="#74583e" stroke-width="2"/>',
    'dock': f'<path d="M0 -12 V10 M-9 0 Q-9 12 0 12 Q9 12 9 0 M-5 -5 H5" fill="none" {paint(stroke="compass")} stroke-width="3"/>',
}
_DEFAULT_ICON = f'<circle r="8" {paint("paper", "marker-line")} stroke-width="2"/><circle r="3" {paint("marker-line")}/>'


def _icon(kind, kinds):
    """A drawing of its own, else the emoji of the kind in a circle, else a plain pin."""
    if kind in _ICONS:
        return _ICONS[kind]
    if kind in kinds:
        return (f'<circle r="13" {paint("paper", "marker-line")} stroke-width="1.4"/>'
                f'<text y="5.5" font-size="16" text-anchor="middle">{esc(kinds[kind][1])}</text>')
    return _DEFAULT_ICON


def _marker(marker, kinds):
    """A completed marker is dimmed, crossed out and its label struck through."""
    x, y = marker['position']
    dx, dy = marker.get('label_offset', DEFAULT_LABEL_OFFSET)
    lx, ly = x + dx, y + dy
    label, kind = esc(marker['label']), marker['kind']
    width = max(66, len(marker['label']) * 10.1 + 30)
    done = ('', '', '', '')
    if marker.get('done'):
        done = (' done', ' opacity=".55"', ' text-decoration="line-through"',
                f'<path d="M-10 -10 L10 10 M10 -10 L-10 10" {paint(stroke="danger")} stroke-width="2.8"/>')
    return (f'<g class="marker{done[0]}" data-kind="{esc(kind)}" data-marker="{esc(marker["id"])}"{done[1]}><title>{label}</title>'
            f'<path d="M{x} {y} L{lx} {ly}" {paint(stroke="marker-line")} stroke-width="1.5" fill="none"/>'
            f'<g transform="translate({x} {y})">{_icon(kind, kinds)}{done[3]}</g>'
            f'<rect x="{lx-width/2}" y="{ly-16}" width="{width}" height="32" rx="6" {paint("paper", "line")} stroke-width="1.3"/>'
            f'<text x="{lx}" y="{ly+5.5}" text-anchor="middle" font-size="17" font-weight="600" {paint("ink")}{done[2]}>{label}</text></g>')


# ---------- Legend ----------

def _legend_row(picture, name):
    return f'<div class="legend-row">{picture}<span>{esc(name)}</span></div>'


def _legend(biomes, used, kinds, words):
    """Biomes on the map, each as a tile of its map pattern, then the marker icons on it.

    Kinds the atlas does not know share one row.
    """
    rows = [
        _legend_row('<svg width="29" height="23" viewBox="0 0 58 46" aria-hidden="true">'
                    f'<rect width="58" height="46" {paint(key)}/>'
                    f'<rect width="58" height="46" fill="url(#pat-{key})"/></svg>', words[f'biome.{key}'])
        for key in BIOMES if key in biomes]
    icons = [(_icon(kind, kinds), name) for kind, (name, _) in kinds.items() if kind in used]
    if used - kinds.keys():
        icons.append((_DEFAULT_ICON, words['legend.other']))
    rows += [_legend_row(f'<svg class="icon" width="29" height="23" viewBox="-24 -19 48 38" aria-hidden="true">{icon}</svg>', name)
             for icon, name in icons]
    return ''.join(rows)


# ---------- Scene ----------

def _used_biomes(datasets):
    used = {OCEAN}
    for dataset in datasets:
        for island in dataset['islands']:
            used.add(island['biome'])
            used.update(r['biome'] for r in island.get('regions', []))
    return used


def _markers_of(dataset):
    return [m for island in dataset['islands'] for m in island.get('markers', [])]


def _home(datasets):
    for dataset in datasets:
        ox, oy = dataset['origin']
        for marker in _markers_of(dataset):
            if marker['kind'] == 'home':
                return [marker['position'][0] + ox, marker['position'][1] + oy]
    return None


def _bounds(datasets):
    boxes = []
    for dataset in datasets:
        if not dataset['islands']:
            continue  # an empty area has nothing to show
        (ox, oy), (x, y, w, h) = dataset['origin'], dataset['bounds']
        boxes.append((x + ox, y + oy, x + w + ox, y + h + oy))
    if not boxes:
        return [0, 0, 1000, 700]  # an empty world still needs a sheet to draw on
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    return [x0, y0, x1 - x0, y1 - y0]


def _layer(dataset, body):
    ox, oy = dataset['origin']
    return f'<g data-dataset="{esc(dataset["id"])}" transform="translate({ox} {oy})">{body}</g>'


def render(datasets, kinds, words):
    """kinds is {kind: (name, icon)}: the catalog plus the kinds added to this world; words, the dictionary to speak."""
    land = ''.join(
        _layer(d, ''.join(_island(island, f'clip-{di}-{ii}') for ii, island in enumerate(d['islands'])))
        for di, d in enumerate(datasets))
    markers = ''.join(_layer(d, ''.join(_marker(m, kinds) for m in _markers_of(d))) for d in datasets)
    used = {m['kind'] for d in datasets for m in _markers_of(d)}
    return Scene(land, markers, _bounds(datasets), _home(datasets), _legend(_used_biomes(datasets), used, kinds, words),
                 sum(len(d['islands']) for d in datasets))
