# Bespoke 3D

Design and alter 3D-printable models to your exact measurements, then send them straight to your slicer.

Bespoke 3D runs on your own computer. Pick your printer, start from an example or from your own measurements,
change the size and features, and open the result in Bambu Studio or OrcaSlicer.

## Why I made this

Most of what I want to print isn't something I can download. It's for one particular spot: a bin that fits one
shelf, a cover for the nursery pot a plant came home in, an adapter for a hose that nothing in the shop matches.
Finding a model that was close and reworking it in CAD took longer than the print, and when it didn't quite fit,
I'd be back at the start.

What I noticed is that these one-off things are mostly the same few objects underneath. A pen holder, a planter and
a pantry bin are all a container: a floor, walls, a rim, and a handful of features like grooves, windows, a scoop
or a label holder. A spice shelf and a cabinet riser are both a shelf with something holding it up. Once that shared
structure is built properly, with walls that print cleanly and parts that carry their load, a new item is just new
measurements and the features it needs.

So Bespoke 3D is the tool I wanted: type in the measurements, switch on what the thing needs, see it, check it
before spending any filament (that it fits the bed, prints in whole lines, and holds up under a load), then send it
to the slicer. The time goes into the thing I'm making rather than into the CAD. And because the designs share
their building blocks, every improvement, like a better rim or a stronger hook, helps everything built from them.

That same structure is what makes it a good place to work with AI. Every design is a short, readable Python file
built from the same pieces, so an AI assistant can pick one up, change it, or write a new one alongside it, then
build it and test it right away: the app reloads designs as they change, checks every build, and can stress-test
the result. Describe what you need, and the AI builds it the same way a hand-made design is built, with the same
checks. Bring your favorite model.

## What it does

- **Made to measure.** Measure what a container holds or the space it goes in, and it's sized to fit: round
  cups and pots, square boxes, bins and trays.
- **Features you switch on.** Grooves, windows, a front scoop, a pull handle, a label holder, a drip saucer,
  a self-watering insert, a cap, fuzzy skin, vase mode, stacking.
- **Collections.** Pieces that share one style (corners, walls, grooves, windows). Change the style once and
  every piece follows.
- **Your own models.** Import an STL or 3MF (Bambu Studio and PrusaSlicer projects included) to resize, turn,
  stretch one side, cut, split, drill holes or add text.
- **Sized for your printer.** Walls come out in whole lines of your nozzle and floors in whole layers, and
  anything too big for your bed is flagged.
- **Straight to the slicer.** Open one model, or several at once as a single arranged project. Or have Bambu Studio slice
  it in the background, to see its actual print time without leaving the app.
- **Built for AI to work in.** Designs are plain Python on shared building blocks, so an AI assistant can customize
  one, build a new one, and test it, with the same checks as everything else.
- **Share what you make.** Bundle your designs, saved settings and models into a pack file for someone else to add.
- **Easy and Advanced.** Easy shows a gallery and the everyday settings. Advanced shows every setting, plus
  stress tests (how a part holds up under a load), multi-model projects and more.

## Built-in designs

| Design | What it's for |
| --- | --- |
| Container | Round or rectangular cups, pots, boxes, bins and trays, with switchable features |
| Container label | Slide-in labels for the Container's label holder, a sheet of them at once: two colors with the text flush in the face, printed face down, or raised text |
| Cabinet riser | A raised shelf for cups and dishes that doubles the space in a cabinet; prints without supports |
| Tiered can riser | A stepped riser so back-row cans stay visible |
| Wall spice shelf | A screw-mounted shelf for inside a pantry door or on a wall |
| Vacuum connections | Replacement ends for a cut ringed hose of any size: one plugs into the vacuum, one takes the tools, and a screw-on collar locks the hose in. Ready-made 2½" profiles |
| Wall hook | A screw-mounted coat hook |
| Wine glass rail | An under-cabinet rail that holds stemware |

The Container comes with ready-made starting points: a pen holder, a pantry bin, a cover pot for a nursery pot, a
plant pot with a saucer, a self-watering pot and a storage box.

## Getting started

You need Python 3.11 or newer.

```
pip install -r requirements.txt
python serve.py
```

Then open http://localhost:8080 (or pass a different port: `python serve.py 9000`). The first time, it asks which
printer and nozzle you have. The page loads three.js from the web, so it needs an internet connection.

To send models to a slicer, install [Bambu Studio](https://bambulab.com/en/download/studio) or
[OrcaSlicer](https://github.com/SoftFever/OrcaSlicer). The app looks for them in their usual places on Windows.

The stress tests need `gmsh`, `scikit-fem` and `pyamg` (all in `requirements.txt`). Everything else works without
them.

## Describing a change

Instead of finding the right setting, you can say what you want: *"make it fit a 90 mm jar, with drainage"*. The
matching settings change, the model rebuilds, and a list shows what changed, with an **Undo**.

It's off to start with. To use it:

1. Install [Claude Code](https://claude.com/claude-code), then run `claude` once and sign in with your own account.
2. Start Bespoke 3D.
3. Switch on **Assistant** in **Settings**.

Requests count towards your Claude plan's usage limits, the same as using Claude Code. If `ANTHROPIC_API_KEY` is set on
your computer, Claude Code uses that instead, and bills it separately.

What you type goes to Anthropic, with the open design's settings (including the text on its labels), under your Claude
account's privacy settings. Bespoke 3D never sees your sign-in. Everything else in the app works without it.

## Packs

Packs add designs, starting points and ready-made models alongside the built-in ones. Switch them on and off in
**Settings**.

- **Experimental** (`packs/experimental`): print-fit tests and early example models. Off to start with.
- **Cable organizers** (`packs/cable_organizers`): a cable ring (a telco D-ring, closed or open, or a J-hook, on one
  or two screws) and a
  fiber slack box with an optional SC / duplex LC coupler. Off to start with.
- **Your things** (`packs/personal`): everything you save, your collections and the models you import, plus
  any designs of your own. It's always on, and git leaves it out, so your things stay on your computer.

### Sharing packs

In **Settings**, **Share your designs** saves a pack file (`.zip`) of the designs and models you choose,
along with their saved settings. **Add a pack from a file** shows what a pack file holds, then adds it, switched
on. A pack you've added can be removed again from the same screen (it's moved to `packs/_removed`).

A pack's designs are Python code that runs on your computer, so only add packs from people you trust.

### Making a pack by hand

Add a folder in `packs/` with a `pack.json`:

```json
{ "title": "Display boxes", "description": "Boxes with a label and a window.", "default": false }
```

Then put any of these in it:

- `designs/`: design files, written like the ones in `designs/`. They can use the built-in helpers and add
  features to the Container with a `_mod_*.py` file.
- `presets/`: starting points, as `<design id>.json`.
- `imports/`: ready-made models, each an STL with a `.json` description.

`"default"` says whether the pack starts switched on.

## Writing a design

A design is one Python file that builds a [CadQuery](https://github.com/CadQuery/cadquery) shape from its
settings (units are mm, Z up):

```python
import cadquery as cq
from bespoke3d import design, Param, Study, Load, faces_in_box

@design(
    title="Wall hook",
    params=[
        Param("width", "Arm width", 12, 6, 20, 1, easy=True),   # name, label, default, min, max, step
        Param("screw", "Screw diameter", 4, 3, 5, 0.5),
    ],
    study=Study(                                                 # optional: the stress test's setup
        fixed=["<Y"],                                            # faces held in place
        loads=[Load("Coat", faces_in_box((-50, 26, -9), (50, 36, 5)), (0, 0, -1))],
        default_kg=5,
    ),
)
def build(p):
    ...                                                          # p.width, p.screw; return a cq.Workplane
```

Designs are reloaded on every request, so edits show up the next time the model rebuilds. Some useful pieces:

- `Param(easy=True)` shows a setting in Easy mode; `advanced=True` tucks it under Advanced.
- `Param(style=True)` makes a setting part of a collection's shared look.
- `kind="choice"`, `"toggle"`, `"text"` or `"text_list"` for settings that aren't numbers; `needs="..."` hides a
  setting until a switch is on.
- `lines(n)` and `layers(mm)` make a setting follow the target nozzle: walls in whole lines, floors in whole layers.
- A `_mod_<name>.py` file with a `MODULE = Module(...)` adds a switchable feature to the Container without
  touching the Container itself.

See `designs/wall_hook.py` for a complete small design, and `bespoke3d/__init__.py` and `bespoke3d/modules.py`
for everything a design can use.

New, experimental designs belong in a pack first, and move into `designs/` once they're ready.

## Building with AI

Open the project in an AI coding assistant (Claude Code, Cursor, Copilot or any other) and ask for what you need:

- *"Make a drawer divider that fits a 380 × 450 mm drawer, with three compartments."*
- *"Add a hinged lid as a Container feature."*
- *"The wall hook bends under a heavy coat: make it stronger without making it bigger."*

The project is set up so an assistant can do this well:

- **It knows its way around.** `CLAUDE.md` describes the layout and conventions. Claude Code reads it
  automatically; point other assistants to it. The existing designs are working examples to copy from.
- **Changes show up straight away.** Designs reload on every request, so there's nothing to restart.
- **It can check its own work.** The local API builds a design and returns its size and print checks
  (`POST /api/build`), runs a stress test under a load (`POST /api/fea`), and slices it in Bambu Studio for its
  print time (`POST /api/slice`). The full list is at the top of
  `serve.py`.
- **New work stays separate.** A new design goes in a pack (your own `packs/personal`, or a new one), so it never
  touches the built-in designs until you decide it's ready.

## How it's built

- `serve.py`: the local server and its JSON API (it only answers this computer).
- `bespoke3d/`: the engine, built on [CadQuery](https://github.com/CadQuery/cadquery) and
  [manifold3d](https://github.com/elalish/manifold).
  - `__init__.py`: designs and settings
  - `modules.py`: the Container's switchable features
  - `imports.py`: importing and editing STL and 3MF files
  - `bambu.py`, `pieces.py`: slicer projects, and slicing in Bambu Studio in the background for its print time
  - `fea.py`: stress tests
  - `packs.py`: packs, and sharing them as files
  - `assist.py`: the assistant, which turns a plain request into settings changes
- `designs/`: the built-in designs, one Python file each (files starting with `_` are shared helpers and
  Container features).
- `presets/`: the built-in starting points. One with a `blurb` and an `order` shows as a card in Easy mode's gallery.
- `viewer/`: the interface, a single page using [three.js](https://threejs.org).
- `tests/`: run them with `python -m unittest`, which needs no network. `python tests/assist_phrases.py` instead
  sends sample requests to Claude for real, so it counts towards your Claude plan.

Your settings are kept in `setup.json`, and built models in `viewer/cache/`; both are left out of git.

[BOM.md](BOM.md) lists every library and program Bespoke 3D uses, with versions and licenses.
