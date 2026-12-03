# Valheim Atlas

**English** · [Русский](README.ru.md)

A hand-drawn map for playing Valheim without the in-game map. You draw the lands you have discovered as you find them — islands, biomes, mountains, the places that matter — and mark whatever you want to come back to. Keep one map for each Valheim world you play.

The atlas does not read the seed, save files or in-game coordinates: the map holds only what you put on it. It works offline.

![The map of a world](docs/map.png)

## Download

On Windows 10 or 11, download **`ValheimAtlas.exe`** from the [latest release](https://github.com/Feshydi/valheim-atlas/releases/latest) and run it. There is nothing to install. It opens in a window of its own; closing the window closes the atlas.

The first time, Windows SmartScreen may warn that the program is not signed: choose "More info", then "Run anyway".

Your maps are kept in `%APPDATA%\ValheimAtlas\worlds`, so a newer version of the atlas finds them where the old one left them.

## Language

The atlas speaks English and Russian. It starts in the language of your system; to change it, open "World" and pick another one under "Language".

## Worlds

The atlas keeps any number of worlds: one for each Valheim world you play. Each is a folder of its own inside the worlds folder, `%APPDATA%\ValheimAtlas\worlds` (paste that into the Explorer address bar to open it). The first start creates an empty world called "My world" (in Russian, «Мой мир»).

The "World" button opens the list of worlds:

- **Open** another world by picking it in the list. The atlas starts with the world that was open last.
- **New** asks for a name and opens an empty world: an empty sea to draw on.
- **Rename** renames the world and its folder.
- **Delete** moves the folder of the world into `.deleted` inside the worlds folder, with the date and time added to its name. Nothing is destroyed: move the folder back to get the world back, or delete it there for good. The last world cannot be deleted.

A world name is also a folder name: letters, digits, spaces and `. ( ) - '`, up to 59 characters.

To back a world up, or give it to a friend, copy its folder; to bring one in, put the folder into the worlds folder. What is inside is described under "For developers".

### One world, many hands

Everything that changes a world goes through one door, and the rule at that door is always the same: a change is accepted only if whoever made it was looking at the world as it is right now. This holds for drawing, personal markers, new kinds, undo and redo alike.

- **Several windows** may show the same world. What you do in one appears in the others within a couple of seconds, without pressing anything.
- **Editing the JSON by hand** works the same way: save the file and the map follows by itself. If the file has an error, the map is replaced by a message with the file name and the reason, and comes back as soon as the file is fixed.
- **Two changes at the same moment** cannot overwrite each other. The page whose change comes second first takes in what the other one did, then makes its own change on top of that, by itself. Only if both were about the very same thing — you were reshaping an island that someone else has just renamed or redrawn — is your change dropped, with a message saying so; nothing is ever written over a change you have not seen.
- **If the atlas stops answering**, the map says so, and says so again when it is back.

## Moving around

- **Zoom:** mouse wheel (around the cursor), the buttons, or the `+` / `−` keys.
- **Pan:** drag with the left button, or use the arrow keys.
- **Whole map:** the "Whole map" button or the `0` key.
- **Home:** centres the map on the first `home` marker from the datasets. The button is disabled if there is none.
- **Markers:** the "Markers" button shows and hides all points; "Filters" shows or hides them by kind, and can hide the completed ones.
- **Touch screen:** drag with one finger, zoom with two. Not tested on a physical touch device.

The legend lists the biomes present on the map, each drawn with its map pattern, plus the ocean, and below them the marker icons in use: those from the datasets and those of your personal markers. North is always up.

## Personal markers

These are points you place directly on the map, without editing JSON.

- **Place:** double-click the map, or press "+ Marker" and then click the spot.
- **Edit or delete:** click or right-click your marker.
- **Move:** drag the marker.
- **Mark as completed:** the "Completed / cleared" checkbox in the marker dialog.

Markers are saved automatically to `markers.json` in the folder of the world, one change at a time: a marker you add, move, edit or delete never disturbs markers changed elsewhere. If a save does not get through, the marker stays on the page as you left it and the atlas offers to retry. The atlas never writes into a world it could not read in full, so a damaged file is reported, not overwritten.

![A new personal marker](docs/marker.png)

## Drawing the map

The "Draw" button opens the drawing tools.

- **Area:** the list at the top of the panel. An area is a dataset: a named group of islands, such as one archipelago, in a file of its own. The list holds every dataset of the world, in the order they were added. "New" asks for a name and creates the area at once; new islands go to the selected area. "Rename" changes the name of the selected area, "Delete" removes it with everything in it.
- **Island:** pick a biome, optionally type a name, then click the coastline point by point. The outline is closed and smoothed automatically. Finish with Enter (also from the name field), the "Finish" button, or a click on the first point.
- **Region:** an area of another biome inside an island. Start with a click inside an island, then outline the area; whatever sticks out past the coast is clipped. A Mountains region gets snowy peaks, placed automatically and placed again whenever its outline is edited.
- **Marker:** a map marker — a drawn icon with a caption, stored in the dataset like the island it stands on. Click an island to place one, click a marker to change or delete it. Drag its icon to move the marker, or drag its label to put the label on any side of the icon. This is not the same as a personal marker from "+ Marker".
- **Edit:** click an island or region to load its points. Drag a point to move it, click to add a point on the nearest side, right-click a point to remove it. You can also change the biome and the island name. Enter saves.
- **Erase:** click a region to delete it, or an island to delete it together with its regions and dataset markers.
- **Undo and redo:** Ctrl+Z and Ctrl+Y (or the buttons). While you are placing points they step through the points; otherwise they step through saved changes of the map: islands, regions, map markers and areas, including erasing. The atlas keeps the last 30 changes of each world for as long as it runs, and every window showing the world shares them. A file edited by hand ends that history: there is no stepping back across a change the atlas did not make. Personal markers and new kinds are not part of it.
- **Cancel:** Esc clears the current outline; pressed again, it puts the tool away.

While a tool is active, dragging still pans the map and the wheel still zooms it.

![Editing the outline of an island](docs/editor.png)

---

# For developers

The atlas is a small local web application: a Python server (standard library only) that serves one page, and that page drawn in a window of its own or in any browser. `ValheimAtlas.exe` is that same code, packed with Python and [pywebview](https://pywebview.flowrl.com/) into one file.

## Running from the source code

This is how the atlas runs on macOS and Linux, where there is no `ValheimAtlas.exe`, and how it is worked on. You need Python 3.9 or newer and a modern browser: `git clone https://github.com/Feshydi/valheim-atlas.git`, then:

1. Open a terminal in the project folder.
2. Run `python map.py` (Windows: `py map.py`; macOS/Linux: `python3 map.py`).
3. A browser opens with the map. If it does not, copy the `http://127.0.0.1:...` address from the terminal.
4. To stop the server, press Ctrl+C in the terminal.

Keep the terminal open while you use the map. The server listens on `127.0.0.1` only, so it is reachable from this computer alone.

The same window as the exe's: `python -m pip install pywebview`, then `python map.py --app`. The window is the only part of the atlas that needs a package outside the standard library.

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
- `--export` creates a standalone HTML file that opens without Python and can be shared. Navigation and personal markers work in it, but it has no editor and the JSON files are not reread: export again after editing the world. What the person who opened the file does to the markers is kept in their browser, under the name of the world, and applied on top of the markers of the file each time it is opened, so a newer export of the same world shows both its new markers and their changes.

## Building the exe

`python -m pip install pyinstaller pywebview`, then run `build.bat`; the result is `dist\ValheimAtlas.exe`. The window is drawn by WebView2, which comes with Windows 10 and 11. What the window caches goes to `%LOCALAPPDATA%\ValheimAtlas\window`. Nothing of yours is kept there, and it can be deleted at any time.

## Inside a world folder

- every `.json` file except the two below is a dataset: an area of the map, described in "Data format";
- `markers.json` holds the personal markers;
- `kinds.json` holds the marker kinds added to the world;
- `.lock` is an empty file the atlas locks while it writes a change, so that only one change is written at a time, even by two copies of the atlas.

The worlds folder also holds `.settings.json` (which world was open last) and `.deleted` (deleted worlds). Outside Windows it is `~/.local/share/ValheimAtlas/worlds`; `--data` points the atlas at another one.

A new area is saved in the folder of the world as `area_1.json`, `area_2.json` and so on, taking the number after the highest one, so the files keep the order in which the areas were added; the name you give lives inside the file. Datasets written by hand are edited in place, in their own files, and keep every field they have, though the file is re-indented. Deleting an area deletes its file; Ctrl+Z brings back exactly the file that was there.

An outline written by hand has no editable points, so the first time you edit it the editor places points along it, and on saving the outline is redrawn through them — very close to the original, but not identical. Islands you do not touch keep their outlines exactly.

No file of a world may be larger than 8 MB. Files are read in name order with numbers compared as numbers, so `area_2.json` comes before `area_10.json`. Two datasets with the same `id` in one world are an error.

## Languages

Every text the atlas shows, from the buttons to the names of biomes and marker kinds and the messages of the server, is in a dictionary: `atlas/locales/<code>.json`, one per language, `{"key": "text"}`. English (`en.json`) is the source and has every key; `{name}` in a text stands for a value filled in.

To add a language:

1. Copy `en.json` to `<code>.json`, where `<code>` is the two-letter code of the language as a browser asks for it (`de`, `fr`, `pl`, …).
2. Translate the texts. Keep the keys, and keep every `{name}` placeholder of a text.
3. Run the tests: they check that every dictionary has exactly the keys of `en.json`, with the same placeholders.

Nothing else changes: the new language appears in the list at once, and a system in that language starts in it. A README in the language can sit next to this one as `README.<code>.md`.

The command line (`--check`, errors on start) speaks English only.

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
| `markers` | no | Key locations. |

### Region

`regions` are drawn in order on top of the main biome and are clipped to the coastline automatically, so their outline may extend beyond the island.

| Field | Required | Meaning |
|---|---|---|
| `biome` | yes | The region's biome. |
| `path` | yes | The outline as an SVG path. |
| `peaks` | no | Drawn peaks: a list of `[x, y, half-width, height]`. When present, it replaces the biome's default pattern. |

### Dataset marker

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Unique within the dataset. |
| `kind` | yes | Marker kind. |
| `label` | yes | Caption, up to 120 characters. |
| `position` | yes | `[x, y]` in local coordinates. |
| `label_offset` | no | Offset of the caption from the point, `[0, 30]` by default. Change it when captions overlap. |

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

Every kind works both for personal markers and for map markers. On the map, `home`, `spawn`, `boss`, `portal`, `trader`, `outpost` and `dock` have a drawing of their own; the others show the emoji of the kind in a circle.

**Your own kinds.** In the marker editor choose "New kind…" at the end of the kind list, type a name and an icon (any emoji), and save the marker: the kind is added to the world and stays in the list under "Your own". The kinds are stored in `kinds.json` in the world folder as `custom_1`, `custom_2` and so on; to rename or remove one, edit that file. A number is never given twice, so markers of a removed kind never turn into another kind. An exported HTML file shows your kinds but cannot add new ones.

A kind the atlas does not know — a typo in a hand-written dataset, or a kind removed from `kinds.json` — is not an error: its markers are drawn as a plain pin.

The filter panel and the legend list only the kinds that are on the map.

## Project structure

```
map.py               # entry point: argument parsing
build.bat            # builds dist\ValheimAtlas.exe with PyInstaller
atlas/
  catalog.py         # catalogs: biomes, colours, marker kinds
  i18n.py            # languages: picking one, putting messages in words
  locales/           # the dictionaries, en.json and one file per other language
  validation.py      # shared checks for numbers, coordinates, text, outlines
  datasets.py        # what a dataset must look like
  markers.py         # what the list of personal markers must look like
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

All geography lives in JSON. Colours, patterns, icons and controls live in the `atlas/` package; a new biome or marker kind is added in `atlas/catalog.py`, its pattern or icon in `atlas/svg.py`.

## Tests

```
python -m unittest
```

No extra packages are needed. Unit tests check each `atlas/` module in isolation. Integration tests start a real server, run `map.py` with arguments, and open the page in a headless browser, where the `tests/integration/browser_scenario.js` scenario acts as a user: zoom, dragging, markers, filters, drawing, saving, and changes arriving from another page.

Browser tests need Chrome, Chromium or Edge; without one they are skipped and the rest still run. A new `function name(...)` declaration in `app.js` that the scenario never calls fails the test; arrow functions are not tracked.
