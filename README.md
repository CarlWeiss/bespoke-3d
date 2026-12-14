# Bespoke 3D

Design and alter 3D-printable models to your exact measurements, then send them straight to your slicer.

Bespoke 3D runs on your own computer. Pick your printer, start from an example or from your own measurements,
change the size and features, and open the result in Bambu Studio or OrcaSlicer.

## What it does

- **Made to measure.** Measure what a container holds or the space it goes in, and it's sized to fit: round
  cups and pots, square boxes, bins and trays.
- **Features you switch on.** Grooves, windows, a front scoop, a pull handle, a label holder, a drip saucer,
  a self-watering insert, fuzzy skin, vase mode, stacking.
- **Collections.** Pieces that share one style (corners, walls, grooves, windows). Change the style once and
  every piece follows.
- **Your own models.** Import an STL or 3MF (Bambu Studio and PrusaSlicer projects included) to resize, turn,
  stretch one side, cut, split, drill holes or add text.
- **Sized for your printer.** Walls come out in whole lines of your nozzle and floors in whole layers, and
  anything too big for your bed is flagged.
- **Easy and Advanced.** Easy shows a gallery and the everyday settings. Advanced shows every setting, plus
  stress tests, multi-model projects and more.

## Getting started

You need Python 3.11 or newer.

```
pip install -r requirements.txt
python serve.py
```

Then open http://localhost:8791. The first time, it asks which printer and nozzle you have. The page loads
three.js from the web, so it needs an internet connection.

To send models to a slicer, install [Bambu Studio](https://bambulab.com/en/download/studio) or
[OrcaSlicer](https://github.com/SoftFever/OrcaSlicer). The app looks for them in their usual places on Windows.

## Packs

Packs add designs, starting points and ready-made models alongside the built-in ones. Switch them on and off in
**Printer setup**.

- **Experimental** (`packs/experimental`): print-fit tests and early example models. Off to start with.
- **Your things** (`packs/personal`): everything you save, your collections and the models you import, plus
  any designs of your own. It's always on, and git leaves it out, so your things stay on your computer.

To make a pack, add a folder in `packs/` with a `pack.json`:

```json
{ "title": "Display boxes", "description": "Boxes with a label and a window.", "default": false }
```

Then put any of these in it:

- `designs/`: design files, written like the ones in `designs/`. They can use the built-in helpers and add
  features to the Container with a `_mod_*.py` file.
- `presets/`: starting points, as `<design id>.json`.
- `imports/`: ready-made models, each an STL with a `.json` description.

## How it's built

- `serve.py`: the local server (it only answers this computer).
- `bespoke3d/`: the engine, built on [CadQuery](https://github.com/CadQuery/cadquery) and
  [manifold3d](https://github.com/elalish/manifold).
- `designs/`: the built-in designs, one Python file each.
- `presets/`: the built-in starting points.
- `viewer/`: the interface, a single page using [three.js](https://threejs.org).
