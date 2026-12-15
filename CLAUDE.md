# Bespoke 3D

Design and alter 3D-printable models to your exact measurements, then send them straight to your slicer.

## Running it

- `python serve.py` (port 8080 by default), then open http://localhost:8080. The preview config is
  `.claude/launch.json` ("viewer").
- Designs reload on every request. Edits to `serve.py` or `bespoke3d/` need a server restart.

## Layout

- `bespoke3d/` is the engine (CadQuery): `Param`/`design` in `__init__.py`, feature modules (`modules.py`),
  STL/3MF import and editing (`imports.py`), slicer projects (`bambu.py`, `pieces.py`), stress tests (`fea.py`),
  packs (`packs.py`).
- `designs/` holds the core designs. The Container is one body (`_round_body.py`, `_bin_core.py`) plus `_mod_*.py`
  features; a new `_mod_` file shows up as a feature without touching the Container.
- `presets/` holds the core starting points: a preset with a `blurb` and `order` is a gallery card.
- `viewer/index.html` is the whole interface (three.js, one ES module): Easy and Advanced modes, gallery,
  made-to-measure form, collections.
- `packs/<name>/` adds designs, presets and ready-made models (`designs/`, `presets/`, `imports/`, `pack.json`).
  Packs are switched on in Printer setup. `packs/experimental` ships, off by default.
  `packs/personal` ("Your things") is always on, holds everything the user saves or imports, and is git-ignored.
- Packs are shared as .zip files (Printer setup: Share your designs / Add a pack from a file; `packs.export`,
  `packs.install`). An added pack is git-ignored (its own `.gitignore`) and removing it moves it to `packs/_removed`.

## Conventions

- Settings follow the target nozzle: walls in whole lines (`lines()`), floors in whole layers (`layers()`).
- `Param(easy=True)` shows a setting in Easy mode; `style=True` makes it shared by a collection.
- New experimental designs go in a pack first and move into `designs/` when they're ready.
