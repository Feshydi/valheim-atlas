# Valheim No Map — Field Atlas

A local hand-drawn map for playing Valheim without the in-game map. You draw the lands you have discovered right in the browser or describe them in JSON files, and the atlas shows them in the browser: islands, biomes, key locations and your personal markers.

The atlas does not read the seed, save files or in-game coordinates — the map contains only what you enter yourself. It works offline and needs no extra packages.

## Running

You need Python 3.9 or newer and a modern browser.

1. Open a terminal in the project folder.
2. Run `python map.py` (Windows: `py map.py`; macOS/Linux: `python3 map.py`).
3. A browser opens with the map. If it does not, copy the `http://127.0.0.1:...` address from the terminal.
4. To stop the server, press Ctrl+C in the terminal.

Keep the terminal open while you use the map. The server listens on `127.0.0.1` only, so it is reachable from this computer alone.

### As an application

`ValheimAtlas.exe` is the same atlas in one file: it needs no Python and opens in a window of its own instead of a browser. Closing the window stops it.

- **The window** is drawn by WebView2, the web view that comes with Windows 10 and 11.
- **The world** is the same folder the script uses, described below.
- **What the window caches** goes to `%LOCALAPPDATA%\ValheimAtlas\window`, which is emptied when the window is closed.
- **Building it:** `python -m pip install pyinstaller pywebview`, then run `build.bat`; the result is `dist\ValheimAtlas.exe`. Windows may warn about an unsigned program the first time it is started.

The same window is available without building anything: `python -m pip install pywebview`, then `python map.py --app`. This is the only place the atlas uses a package outside the standard library; everything else runs without it.

## Your world

A world is a folder of JSON geography datasets. By default it is `%APPDATA%\ValheimAtlas\data` on Windows (paste that into the Explorer address bar to open it) and `~/.local/share/ValheimAtlas/data` elsewhere; the folder is created on the first start.

- **Start your own world:** start the atlas and draw the map, or put your own datasets into the world folder. An empty folder is an empty sea. The format is described below.
- **Keep several worlds:** store each one in its own folder and run `python map.py --data path/to/folder`. Personal markers are stored in the same folder, so worlds never mix.
- **Add a discovery:** create a new area in the browser, or put each new independent group of islands into a separate file. Files are read in name order with numbers compared as numbers, so `area_2.json` comes before `area_10.json`.
- **Refine old geography:** replace the file with a new revision. Two datasets with the same `id` in one folder are an error, so keep backups outside the world folder.

After editing, press "Reload" in the app — there is no need to restart the server. If the data contains an error, the map is replaced by a message with the file name and the reason.

## Controls

- **Zoom:** mouse wheel (around the cursor), the buttons, or the `+` / `−` keys.
- **Pan:** drag with the left button, or use the arrow keys.
- **Whole map:** the "Whole map" button or the `0` key.
- **Home:** centres the map on the first `home` marker from the datasets. The button is disabled if there is none.
- **Markers:** the "Markers" button shows and hides all points; "Filters" filters them by kind and by the "completed" flag.
- **Reload:** rereads all JSON files. Zoom and position are preserved.
- **Touch screen:** drag with one finger, zoom with two. Not tested on a physical touch device.

The legend lists the biomes present on the map, each drawn with its map pattern, plus the ocean, and below them the marker icons in use: those from the datasets and those of your personal markers. North is always up.

### Personal markers

These are points you place directly on the map, without editing JSON.

- **Place:** double-click the map, or press "+ Marker" and then click the spot.
- **Edit or delete:** click or right-click your marker.
- **Move:** drag the marker.
- **Mark as completed:** the "Completed / cleared" checkbox in the marker dialog.

Markers are saved automatically to `markers.json` in the world folder. The atlas never overwrites a damaged `markers.json`; it reports an error instead.

### Drawing the map

The "Draw" button opens the drawing tools. They need the running server, so an exported HTML file does not have them.

- **Area:** the list at the top of the panel. An area is a dataset: a named group of islands, such as one archipelago, in a file of its own. The list holds every dataset of the world, in the order they were added. "New" asks for a name and creates the area at once; new islands go to the selected area. "Rename" changes the name of the selected area, "Delete" removes it with everything in it.
- **Island:** pick a biome, optionally type a name, then click the coastline point by point. The outline is closed and smoothed automatically. Finish with Enter, the "Finish" button, or a click on the first point.
- **Region:** an area of another biome inside an island. Start with a click inside an island, then outline the area; whatever sticks out past the coast is clipped. A Mountains region gets snowy peaks, placed automatically and placed again whenever its outline is edited.
- **Marker:** a map marker — a drawn icon with a caption, stored in the dataset like the island it stands on. Click an island to place one, click a marker to change or delete it. Drag its icon to move the marker, or drag its label to put the label on any side of the icon. This is not the same as a personal marker from "+ Marker".
- **Edit:** click an island or region to load its points. Drag a point to move it, click to add a point on the nearest side, right-click a point to remove it. You can also change the biome and the island name. Enter saves.
- **Erase:** click a region to delete it, or an island to delete it together with its regions and dataset markers.
- **Undo and redo:** Ctrl+Z and Ctrl+Y (or the buttons). While you are placing points they step through the points; otherwise they step through saved changes, including erasing. The history of saved changes lasts until the browser tab is closed. It is also dropped when the dataset files are changed outside the page (edited by hand, or from another tab) or the tab is pointed at another world, so that an old step can never overwrite newer work. For the same reason a page that was loaded before the files changed cannot save: it says so and asks you to press Reload.
- **Cancel:** Esc clears the current outline; pressed again, it puts the tool away.

While a tool is active, dragging still pans the map and the wheel still zooms it.

Areas created in the browser are saved in the world folder as `area_1.json`, `area_2.json` and so on; a new area takes the number after the highest one, so the files keep the order in which the areas were added, and the name you give lives inside the file. Datasets written by hand are edited in place, in their own files, and keep all their fields, though the file is re-indented. The exception is a top-level `file` or `state` field: the editor uses these two names itself and does not save them. Deleting an area deletes its file; Ctrl+Z brings it back, into the same file and the same place in the list, while the tab is open.

An outline written by hand has no editable points, so the first time you edit it the editor places points along it, and on saving the outline is redrawn through them — very close to the original, but not identical. Islands you do not touch keep their outlines exactly.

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
| `id` | yes | Non-empty string, unique among the datasets in the folder. |
| `origin` | yes | `[x, y]` — the dataset's offset on the shared map. |
| `bounds` | yes | `[x, y, width, height]` in local coordinates; width and height are positive. "Whole map" is computed from them, so the rectangle must cover all outlines and labels. |
| `islands` | yes | List of islands. |
| `name`, `revision`, `notes` | no | Notes for yourself; the atlas does not show them. |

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
| `label` | yes | Caption. |
| `position` | yes | `[x, y]` in local coordinates. |
| `label_offset` | no | Offset of the caption from the point, `[0, 30]` by default. Change it when captions overlap. |

### Coordinates and outlines

- Units are arbitrary, not metres: only proportions matter. X grows to the east, Y to the south.
- Coordinates inside a dataset are local; the dataset is shifted onto the shared map by `origin`. Choose the world origin `(0, 0)` yourself — the spawn point, for example.
- Outlines are ordinary SVG paths starting with `M`: `L` is a line, `Q` a quadratic curve, `C` a cubic curve, `Z` closes the path. The other SVG commands are allowed as well.

The editor also stores a `points` list next to each `outline` and `path` it draws; it is what "Edit" loads. A hand-written dataset does not need it.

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

**Your own kinds.** In the marker editor choose "New kind…" at the end of the kind list, type a name and an icon (any emoji), and save the marker: the kind is added to the world and stays in the list under "Your own". The kinds are stored in `kinds.json` in the world folder as `custom_1`, `custom_2` and so on; to rename or remove one, edit that file. An exported HTML file shows your kinds but cannot add new ones.

A kind the atlas does not know — a typo in a hand-written dataset, or a kind removed from `kinds.json` — is not an error: its markers are drawn as a plain pin.

The filter panel and the legend list only the kinds that are on the map.

## Commands

```
python map.py --data path/to/folder     # another world
python map.py --check                   # validate the datasets and exit
python map.py --export map.html         # save the map as a single HTML file
python map.py --port 8765 --no-browser  # fixed port, do not open the browser
python map.py --app                     # a window of its own; closing it stops the atlas
```

- `--check` validates fields, types and identifiers. It does not judge geometry: overlapping coastlines and plausible outlines are up to you.
- `--export` creates a standalone HTML file that opens without Python and can be shared. Navigation and personal markers work in it, but the markers are stored in the browser of whoever opened the file rather than in `markers.json`, and the JSON datasets are not reread. Export again after editing the data.

## Project structure

```
map.py               # entry point: argument parsing
build.bat            # builds dist\ValheimAtlas.exe with PyInstaller
atlas/
  catalog.py         # catalogs: biomes, colours, marker kinds
  validation.py      # shared checks for numbers, coordinates, outlines
  storage.py         # atomic JSON file writing
  datasets.py        # loading and validating geography datasets
  markers.py         # personal markers: validation, reading, writing
  kinds.py           # marker kinds added to a world
  drawing.py         # saving what is drawn in the browser
  svg.py             # rendering of land, markers, patterns and the legend
  page.py            # building the self-contained HTML page
  server.py          # local HTTP server
  web/               # template.html, style.css, app.js, icon.svg (inlined into the page); icon.ico for the exe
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

No extra packages are needed. Unit tests check each `atlas/` module in isolation. Integration tests start a real server, run `map.py` with arguments, and open the page in a headless browser, where the `tests/integration/browser_scenario.js` scenario acts as a user: zoom, dragging, markers, filters, saving, reloading, drawing.

Browser tests need Chrome, Chromium or Edge; without one they are skipped and the rest still run. A new `function name(...)` declaration in `app.js` that the scenario never calls fails the test; arrow functions are not tracked.
