# Valheim Atlas

**English** · [Русский](README.ru.md)

An atlas for playing Valheim in no-map mode. Explore the world and draw what you find: islands, biomes, mountains, and markers for the places you want to come back to. Each Valheim world keeps a map of its own.

The atlas doesn't peek into the game: no seed, no save files, no coordinates. The map shows only what you have drawn. Your maps stay on your computer; no internet needed.

![The map of a world](docs/map.png)

## Download

On Windows 10 or 11, download **`ValheimAtlas.exe`** from the [latest release](https://github.com/Feshydi/valheim-atlas/releases/latest) and run it. There is nothing to install.

The first time, Windows SmartScreen may warn that the program is not signed: choose "More info", then "Run anyway".

To update, replace the exe with the new one. Your maps are kept in `%APPDATA%\ValheimAtlas\worlds` and stay where they are.

## Language and theme

The atlas is in English and Russian. It starts in the language of your system; to change it, press the gear (settings) at the end of the toolbar and pick one under "Language". Missing your language? You can [add it](#languages).

There are three themes: light, dark and old parchment. Pick one under "Theme" in the same settings.

## Worlds

Keep one world in the atlas for each Valheim world you play. The "World" button opens the list:

- Pick a world in the list to open it. The atlas starts with the world you opened last.
- **New** creates an empty world.
- **Rename** changes the name of the open world.
- **Delete** moves the world into the `.deleted` folder inside the worlds folder; move it back to restore it.

Each world is a folder in `%APPDATA%\ValheimAtlas\worlds` (paste the path into the Explorer address bar to open it). To back up or share a world, copy its folder; to add one, put its folder there.

A world can be open in several windows at once: changes show up in all of them.

## Moving around

The buttons for the map are in a column on the right, under the compass.

- **Zoom:** the mouse wheel, the `+` and `−` buttons, or the same keys.
- **Pan:** drag with the left button, or use the arrow keys.
- **Whole map** (the frame): shows the whole map; the `0` key does the same.
- **Home** (the house): centres the map on the first "Base" marker.
- **Filters:** show or hide markers, all at once or by kind, and hide the completed ones.

## Markers

An icon with a caption for a place on an island: a portal, a boss, a chest, a cave to clear.

- **Add:** double-click an island.
- **Edit or delete:** click the marker.
- **Move:** drag its icon, onto another island too; drag the caption to move only the caption.
- **Done:** tick "Completed / cleared" in the marker dialog. The marker is crossed out, and "Hide completed" in "Filters" hides it.

A marker belongs to its island: deleting the island deletes its markers. Markers are saved automatically.

![A new marker](docs/marker.png)

## Drawing the map

The "Edit" button opens the tools for drawing the map.

- **Area:** a group of islands, such as one archipelago. Create one before your first island: press "New" at the top of the panel. New islands go into the area selected there.
- **Island:** pick a biome, type a name if you like, then click along the coastline. Finish with Enter, the "Finish" button, or a click on the first point. The outline is smoothed automatically.
- **Region:** a patch of another biome inside an island. Click inside the island and outline the patch; whatever goes past the coast is cut off. A Mountains region gets snowy peaks by itself.
- **Edit:** click an island or a region. Drag a point to move it, click next to the outline to add one, right-click a point to remove it. The biome and the name can be changed here too. Enter saves.
- **Erase:** click a region to delete it, or an island to delete it with its regions and markers.
- **Undo / Redo:** Ctrl+Z and Ctrl+Y, or the buttons. While you draw they undo points; otherwise, changes to the map and its markers.
- **Cancel:** Esc drops the outline you are drawing; press it again to put the tool away.

![Editing the outline of an island](docs/editor.png)

---

# For developers

The atlas is a small local web application: a Python server (standard library only) serves one page, shown in a window of its own or in any browser. `ValheimAtlas.exe` is that same code, packed with Python and [pywebview](https://pywebview.flowrl.com/) into one file.

## Running from the source code

This is how the atlas runs on macOS and Linux, where there is no `ValheimAtlas.exe`, and how it is worked on. You need Python 3.9 or newer and a modern browser. Get the code with `git clone https://github.com/Feshydi/valheim-atlas.git`, then:

1. Open a terminal in the project folder.
2. Run `python map.py` (Windows: `py map.py`; macOS/Linux: `python3 map.py`).
3. A browser opens with the map. If it does not, copy the `http://127.0.0.1:...` address from the terminal.
4. To stop the server, press Ctrl+C in the terminal.

Keep the terminal open while you use the map. The server listens on `127.0.0.1` only, so it is reachable from this computer alone.

To get the exe's window instead of a browser: `python -m pip install pywebview`, then `python map.py --app`. The window is the only part of the atlas that needs a package outside the standard library.

## Commands

```
python map.py --world "My world"        # open this world rather than the one opened last
python map.py --data path/to/folder     # another worlds folder
python map.py --check                   # validate every world and exit; with --world, only that one
python map.py --export map.html         # save a world as a single HTML file (--world picks which)
python map.py --export map.html --language ru  # ... in another language
python map.py --port 8765 --no-browser  # fixed port, do not open the browser (the exe always opens its window)
python map.py --app                     # a window of its own; closing it stops the atlas
```

- `--check` validates fields, types and identifiers. It does not judge geometry: overlapping coastlines and plausible outlines are up to you.
- `--export` creates a standalone HTML file that opens without Python and can be shared. It only shows the map: zoom, pan, filters and "Hide completed" work, nothing can be changed; export again after changing the world.

## Building the exe

`python -m pip install pyinstaller pywebview`, then run `build.bat`; the result is `dist\ValheimAtlas.exe`. The window is drawn by WebView2, which comes with Windows 10 and 11. The window's cache is in `%LOCALAPPDATA%\ValheimAtlas\window`; it holds none of your maps and can be deleted at any time.

## Inside a world folder

- every `.json` file except `kinds.json` is a dataset: an area of the map with its islands and their markers, described in "Data format";
- `kinds.json` holds the marker kinds added to the world;
- `.lock` is an empty file the atlas locks while it writes a change, so that only one change is written at a time, even by two copies of the atlas.

The worlds folder also holds `.settings.json` (the world opened last and the language) and `.deleted` (deleted worlds). Outside Windows it is `~/.local/share/ValheimAtlas/worlds`; `--data` points the atlas at another one.

New areas are saved as `area_1.json`, `area_2.json` and so on; the area name is inside the file. Datasets written by hand are edited in place and keep all their fields.

An outline written by hand has no editable points, so the first time you edit it the editor places points along it, and on saving the outline is redrawn through them — very close to the original, but not identical. Islands you do not touch keep their outlines exactly.

No file of a world may be larger than 8 MB. Files are read in name order with numbers compared as numbers, so `area_2.json` comes before `area_10.json`. Two datasets with the same `id` in one world are an error.

## Languages

Every text the atlas shows, from buttons to biome names, marker kinds and server messages, is in a dictionary: `atlas/locales/<code>.json`, one per language, `{"key": "text"}`. English (`en.json`) is the source and has every key; `{name}` in a text stands for a value filled in.

To add a language:

1. Copy `en.json` to `<code>.json`, where `<code>` is the two-letter code of the language as a browser asks for it (`de`, `fr`, `pl`, …).
2. Translate the texts. Keep the keys, and keep every `{name}` placeholder of a text.
3. Run the tests: they check that every dictionary has exactly the keys of `en.json`, with the same placeholders.
4. Open a pull request with the new file.

Nothing else changes: the new language appears in the list at once, and on a system set to that language the atlas starts in it. To translate the README too, add `README.<code>.md` and a link to it in the language line at the top of every README.

The command line (`--check`, errors on start) speaks English only.

## Themes

Every colour of the atlas, of the page and of the map alike, comes from a theme, except the drawn icons of a few marker kinds, which keep their own colours like emoji: `atlas/themes/<id>.json`, one per theme, with its `name` in each language, its `scheme` (`light` or `dark`, for the browser's own controls) and its `colors`, each of which becomes a CSS variable. The light theme (`light.json`) is the source.

To add a theme:

1. Copy `light.json` to `<id>.json`.
2. Change the colours and the name. A language the name is missing in shows it in English.
3. Run the tests: they check that every theme has exactly the colours of `light.json`.
4. Open a pull request with the new file.

## Data format (version 1)

One file is one dataset: a group of islands sharing a coordinate origin.

```json
{
  "schema_version": 1,
  "id": "example_islands",
  "name": "Example",
  "revision": "1",
  "origin": [450, -800],
  "bounds": [0, 0, 200, 200],
  "islands": [
    {
      "id": "example_1",
      "name": "Example island",
      "biome": "meadows",
      "outline": "M20 30 Q100 0 165 60 Q200 120 130 170 Q20 200 15 110Z",
      "regions": [
        {"biome": "black_forest", "path": "M100 0 H200 V200 H140 Q80 100 100 0Z"},
        {"biome": "mountains", "path": "M30 100 H90 V160 H30Z", "peaks": [[60, 110, 14, 30]]}
      ],
      "markers": [
        {"id": "portal_1", "kind": "portal", "label": "Portal 1", "position": [60, 110], "label_offset": [0, 38]}
      ]
    }
  ]
}
```

### Dataset

| Field | Required | Meaning |
|---|---|---|
| `schema_version` | yes | Always `1`. |
| `id` | yes | Up to 120 characters, unique among the datasets of the world. |
| `origin` | yes | `[x, y]` — the dataset's offset on the shared map. |
| `bounds` | yes | `[x, y, width, height]` in local coordinates; width and height are positive. "Whole map" is computed from them, so the rectangle must cover all outlines and labels. |
| `islands` | yes | List of islands. |
| `name` | no | The name of the area in the editor, up to 120 characters. |
| `revision`, `notes`, anything else | no | Notes for yourself; the atlas keeps them and does not show them. |

### Island

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Unique within the dataset. |
| `biome` | yes | The island's main biome. |
| `outline` | yes | The coastline as an SVG path. |
| `name` | no | Tooltip; without it the `id` is shown. |
| `regions` | no | Areas of other biomes inside the island. |
| `markers` | no | The markers on the island. |

### Region

`regions` are drawn in order on top of the main biome and are clipped to the coastline automatically, so their outline may extend beyond the island.

| Field | Required | Meaning |
|---|---|---|
| `biome` | yes | The region's biome. |
| `path` | yes | The outline as an SVG path. |
| `peaks` | no | Drawn peaks: a list of `[x, y, half-width, height]`. When present, it replaces the biome's default pattern. |

### Marker

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Unique within the dataset. |
| `kind` | yes | Marker kind. |
| `label` | yes | Caption, up to 120 characters. |
| `position` | yes | `[x, y]` in local coordinates. |
| `label_offset` | no | Offset of the caption from the point, `[0, 30]` by default. Change it when captions overlap. |
| `done` | no | `true` once the place is completed or cleared: the marker is drawn dimmed and crossed out. `false` by default. |

A marker is moved to another island by moving it to that island's `markers`, in the coordinates of its dataset. Every change of a marker made in the atlas rewrites its dataset, so undo covers markers like the rest of the map; a marker dragged to an island of another area changes both datasets in one step.

### Coordinates and outlines

- Units are arbitrary, not metres: only proportions matter. X grows to the east, Y to the south.
- Coordinates inside a dataset are local; the dataset is shifted onto the shared map by `origin`. Choose the world origin `(0, 0)` yourself — the spawn point, for example.
- Outlines are ordinary SVG paths starting with `M`: `L` is a line, `Q` a quadratic curve, `C` a cubic curve, `Z` closes the path. The other SVG commands are allowed as well.

The editor also stores a `points` list next to each `outline` and `path` it draws: at least three `[x, y]` pairs, the corners the outline is smoothed through. It is what "Edit" loads. A hand-written dataset does not need it.

### Biomes

`meadows`, `black_forest`, `mountains`, `swamp`, `plains`, `mistlands`, `ashlands`, `deep_north`, `unknown`.

If the biome of a discovered land is not clear yet, use `unknown`.

### Marker kinds

A kind is a short identifier of lowercase letters, digits and underscores. The atlas knows these, and offers them in groups in the marker editor:

| Group | Kinds |
|---|---|
| Places | `home`, `portal`, `boss`, `spawn`, `trader`, `dock`, `outpost`, `vegvisir`, `runestone`, `ruins`, `village`, `shipwreck`, `danger`, `poi` |
| Dungeons | `dungeon`, `burial_chamber`, `troll_cave`, `crypt`, `frost_cave`, `infested_mine` |
| Ores and minerals | `resource`, `copper`, `tin`, `iron`, `silver`, `black_metal`, `flametal`, `obsidian`, `flint`, `crystal`, `tar`, `surtling_core`, `chitin`, `dragon_egg`, `soft_tissue`, `sap` |
| Wood | `fine_wood`, `core_wood`, `ancient_bark`, `yggdrasil_wood` |
| Plants and food | `raspberries`, `blueberries`, `cloudberries`, `mushrooms`, `thistle`, `dandelion`, `carrot`, `turnip`, `onion`, `barley`, `flax`, `magecap`, `jotun_puffs`, `beehive`, `fishing` |
| Creatures | `boar`, `deer`, `wolf`, `lox`, `hen`, `serpent` |

On the map, `home`, `spawn`, `boss`, `portal`, `trader`, `outpost` and `dock` have a drawing of their own; the others show the emoji of the kind in a circle.

**Your own kinds.** In the marker editor choose "New kind…" at the end of the kind list, type a name and an icon (any emoji), and save the marker: the kind is added to the world and stays in the list under "Your own". The kinds are stored in `kinds.json` in the world folder as `custom_1`, `custom_2` and so on; to rename or remove one, edit that file. A number is never given twice, so markers of a removed kind never turn into another kind.

A kind the atlas does not know — a typo in a hand-written dataset, or a kind removed from `kinds.json` — is not an error: its markers are drawn as a plain pin.

The filter panel and the legend list only the kinds that are on the map.

## Project structure

```
map.py               # entry point: argument parsing
build.bat            # builds dist\ValheimAtlas.exe with PyInstaller
atlas/
  catalog.py         # catalogs: biomes, marker kinds
  i18n.py            # languages: picking one, putting messages in words
  locales/           # the dictionaries, en.json and one file per other language
  theming.py         # themes: their names and the CSS variables of their colours
  themes/            # the themes, light.json and one file per other theme
  validation.py      # shared checks for numbers, coordinates, text, outlines
  datasets.py        # what a dataset must look like
  kinds.py           # what the table of added marker kinds must look like
  storage.py         # atomic file writing, JSON reading
  world.py           # worlds on disk: reading, revisions, the one way to change them, undo
  svg.py             # rendering of land, markers, patterns and the legend
  page.py            # the page shell and the scene put into it
  server.py          # local HTTP server
  web/               # template.html, style.css, app.js, icon.svg (inlined into the page); icon.ico for the exe
docs/                # the pictures in the README; docs/ru/ for README.ru.md
README.ru.md         # this README in Russian
tests/
  helpers.py         # shared fixtures: a dataset builder, a temporary folder
  unit/              # unit tests, one file per atlas module
  integration/       # the server over HTTP, the command line, the page in a browser
```

All geography lives in JSON. Colours, patterns, icons and controls live in the `atlas/` package; a new biome or marker kind is added in `atlas/catalog.py`, its pattern or icon in `atlas/svg.py`, its name (`biome.<id>` or `kind.<id>`) in every dictionary, and the colours of a biome (`<id>` and `<id>-ink`) in every theme.

## Tests

```
python -m unittest
```

No extra packages are needed. Unit tests check each `atlas/` module in isolation. Integration tests start a real server, run `map.py` with arguments, and open the page in a headless browser, where the `tests/integration/browser_scenario.js` scenario acts as a user: zoom, dragging, markers, filters, drawing, saving, and changes arriving from another page.

Browser tests need Chrome, Chromium or Edge; without one they are skipped and the rest still run. A new `function name(...)` declaration in `app.js` that the scenario never calls fails the test; arrow functions are not tracked.

## Contributing

Pull requests are welcome: new languages, themes, fixes, new features. For a bigger change, open an issue first so we can agree on it before you spend time on it. Run `python -m unittest` before sending.

## License

[MIT](LICENSE). Contributions are accepted under the same license.
