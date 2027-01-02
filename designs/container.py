"""Container: one design for cups, pots and bins. Pen holders, plant pots and pantry bins are its presets.

It's a body plus modules. The body is Round (a cup, straight or tapered, from _round_body) or Rectangular (a bin
with rounded corners and an optional stacking foot, from _bin_core). The modules are the designs/_mod_*.py files,
each an on/off feature with its own settings: grooves, windows, front scoop, pull handle, label holder, drip
saucer, self-watering insert, cap, fuzzy skin, vase mode. A new feature is a new _mod_ file (see bespoke3d/modules.py); it shows up
here by itself.

The build: the body, then each module that's on, in order. Before any of them runs, each says which parts of the
front wall it needs left plain (ctx.keep_out), so the grooves can stop short of the pull and label holder. A
module can also add pieces printed on their own (ctx.pieces: the saucer, the insert, the cap)."""
from dataclasses import replace
from types import SimpleNamespace

import cadquery as cq

from _bin_core import BIN_HELP, bin_shell, grip, mark_palms, side_squeeze
from _mod_pull import pull_face
from _round_body import CLOSED, HOLE, MIN_HOLE, OPEN, cup, fit_hole, premeshed, top_diameter
from bespoke3d import Load, Param, Study, design, layers, lines, lowest_faces_facing
from bespoke3d.modules import both, load_modules
from bespoke3d.pieces import Piece

ROUND, RECT = "Round", "Rectangular"
SHAPES = [ROUND, RECT]
R, B = f"shape={ROUND}", f"shape={RECT}"
MODULES = load_modules()

BODY = [
    Param("shape", "Shape", ROUND, kind="choice", options=SHAPES,
          help="Round: a cup or pot, straight or tapered (pen holder, plant pot). Rectangular: a bin with rounded "
               "corners (pantry bin)."),
    # round
    Param("measure", "Set the diameter by", "Outside", kind="choice", options=["Outside", "Inside"], needs=R,
          help="Inside keeps the room inside the same when the wall changes."),
    # no upper limits on size: the print checks warn when it's bigger than the printer's plate
    Param("diameter", "Outside diameter", 80, 30, None, 1, needs=both(R, "measure=Outside"),
          help="At the top, when it's tapered."),
    Param("inside", "Inside diameter", 76, 20, None, 1, needs=both(R, "measure=Inside"), help="At the top, when it's tapered."),
    Param("tapered", "Tapered", 0, kind="toggle", unit="", needs=R,
          help="Different sizes at the top and bottom: the diameter above is then the top, and you set the bottom "
               "here. Smaller at the bottom tapers it like a flower pot; bigger makes it wider at the base. "
               "The wall can lean up to 40° from upright either way."),
    Param("bottom_diameter", "Outside diameter at the bottom", 64, 20, None, 1, needs=both(R, "tapered & measure=Outside")),
    Param("bottom_inside", "Inside diameter at the bottom", 60, 16, None, 1, needs=both(R, "tapered & measure=Inside"),
          help="At the floor, where a nursery pot inside it would stand."),
    # rectangular
    Param("width", "Width", 153, 40, None, 1, needs=B, help=BIN_HELP["width"]),
    Param("depth", "Depth", 293, 40, None, 1, needs=B, help=BIN_HELP["depth"]),
    # both
    Param("height", "Height", 100, 1, None, 1,
          help="Outside height. For a bin, leave about 30 mm above it on the shelf to reach in."),
    # (vase mode prints one line, whatever this says)
    Param("wall", lambda z: f"Wall thickness ({z.line:g} per line)", lines(lambda z: round(2.2 / z.line)), lines(2),
          lines(lambda z: round(5 / z.line)), lambda z: z.line, help=BIN_HELP["wall"], needs=f"{B} | !vase | selfwater"),
    Param("bottom", "Bottom", CLOSED, kind="choice", options=[CLOSED, HOLE, OPEN], needs=both(R, "!selfwater"),
          help="With a hole: a ring round the bottom edge (pens rest on it; for a plant pot it's the drainage hole). "
               "Open: a plain tube."),
    Param("hole", "Hole diameter", 20, MIN_HOLE, None, 0.5, needs=both(R, f"bottom={HOLE} & !selfwater"),
          help="Across the hole in the middle of the base. It can be anything up to just under the inside diameter. "
               "Pens slip through if it's bigger than the bundle."),
    Param("floor", lambda z: f"Base thickness ({z.layer:g} per layer)", layers(1.6), lambda z: round(3 * z.layer, 2),
          layers(5), lambda z: z.layer, needs=f"{B} | bottom={CLOSED} | bottom={HOLE} | selfwater",
          help="Of the bottom (or the ring round the hole), in whole layers of your nozzle's standard layer height."),
    Param("rim", "Rim rounding", 0.8, 0, 2, 0.1, needs=both(R, "!vase | selfwater")),
    Param("corner", "Corner radius", 7, 6, 30, 1, needs=B, advanced=True, help=BIN_HELP["corner"]),
    # off by default: stacking bins need a matching bin below, which limits mixing sizes
    Param("stack", "Stackable (inset foot)", 0, kind="toggle", unit="", needs=B, help=BIN_HELP["stack"]),
    Param("foot", "Stacking foot height", 5, 0, 10, 1, needs=both(B, "stack"), help=BIN_HELP["foot"]),
]
# what Easy mode shows of the body: its sizes and kind of bottom (walls, floors, corners and stacking are Advanced)
EASY = {"shape", "measure", "diameter", "inside", "tapered", "bottom_diameter", "bottom_inside", "width", "depth",
        "height", "bottom", "hole"}
# what a collection shares of the body: its walls and radii (and how far a stacking foot drops, so they nest)
STYLE = {"wall", "rim", "corner", "foot"}
BODY = [replace(q, easy=q.name in EASY, style=q.name in STYLE) for q in BODY]
PARAMS = BODY + [q for m in MODULES for q in m.settings(SHAPES)]
_names = [q.name for q in PARAMS]
assert len(_names) == len(set(_names)), f"two settings share a name: {sorted(n for n in _names if _names.count(n) > 1)}"


def rows():
    """The sizes shown in the viewer, whichever diameter is being set."""
    # the diameters worked out from the wall: not in vase mode (one line instead, and the wall setting is hidden)
    o, i = both(R, "measure=Outside", "!vase | selfwater"), both(R, "measure=Inside", "!vase | selfwater")
    straight, tapered = "!tapered", "tapered"
    return [("Inside diameter", both(o, straight), {"diameter": 1, "wall": -2}),
            ("Inside diameter at the top", both(o, tapered), {"diameter": 1, "wall": -2}),
            ("Inside diameter at the bottom", both(o, tapered), {"bottom_diameter": 1, "wall": -2}),
            ("Outside diameter", both(i, straight), {"inside": 1, "wall": 2}),
            ("Outside diameter at the top", both(i, tapered), {"inside": 1, "wall": 2}),
            ("Outside diameter at the bottom", both(i, tapered), {"bottom_inside": 1, "wall": 2}),
            ("Inside depth", both(R, f"bottom={CLOSED} | bottom={HOLE} | selfwater"), {"height": 1, "floor": -1}),
            ("Inside depth", both(R, f"bottom={OPEN} & !selfwater"), {"height": 1}),
            ("Inside width", B, {"width": 1, "wall": -2}),
            ("Inside depth", B, {"depth": 1, "wall": -2}),
            ("Inside height", B, {"height": 1, "floor": -1})]


def on(p):
    return [m for m in MODULES if m.on(p, p.shape)]


def adjust(p):
    notes = []
    for m in on(p):
        if m.adjust:
            notes += m.adjust(p) or []
    if p.shape == ROUND:
        notes += fit_hole(p)
    return notes


def slicer(p):
    out = {}
    for m in on(p):
        if m.slicer:
            out.update(m.slicer(p))
    return out


def bins_only(pick):
    """A test's face picker that only makes sense on a bin."""
    def only(shape, p):
        if p.shape != RECT:
            raise ValueError("This test is for a bin: set Shape to Rectangular")
        return pick(shape, p)
    return only


MESH = lambda p: max(3.6, 2.5 * p.wall)


@design(
    title="Container",
    pieces=lambda p: pieces(p),
    tested=lambda p: _parts(p)[0][1],        # without its saucer, insert or cap
    adjust=adjust,
    slicer=slicer,
    inside={"after": "wall", "rows": rows()},
    description="Cups, pots and bins from one design: pick a round or rectangular body, then switch on what it "
                "needs: grooves, windows, a front scoop and grip, a pull handle, a label holder, a drip saucer, a "
                "self-watering insert or a cap. Saved settings hold the pen holder, plant pots and pantry bins. Everything "
                "prints without supports.",
    params=PARAMS,
    studies=[
        Study(name="Lifted by the front edge", fixed=[bins_only(grip)],
              loads=[Load("Contents on the floor", lowest_faces_facing((0, 0, 1)), (0, 0, -1))], default_kg=4,
              note="Full bin grabbed one-handed by the scoop and lifted. 4 kg is about a bin full of rice.",
              mesh_size=MESH),
        Study(name="Weight on the rim", fixed=["<Z"], loads=[Load("Weight on the rim", ">Z", (0, 0, -1))],
              default_kg=10, note="Two full bins (or anything heavy) resting on its rim, as when stacked.",
              mesh_size=MESH),
        Study(name="Squeezed at the sides", fixed=["<Z"],
              loads=[Load("Left hand", bins_only(side_squeeze(-1)), (1, 0, 0), share=0.5),
                     Load("Right hand", bins_only(side_squeeze(1)), (-1, 0, 0), share=0.5)],
              default_kg=10,
              note="Both side walls pinched inward at mid-height, as when you grab the bin by its sides. "
                   "10 kg total (5 kg per hand) is a firm two-handed squeeze. Shows how much the sides "
                   "flex and where the walls (and windows) are weakest.",
              mesh_size=MESH),
        Study(name="Pulled off the shelf", fixed=["<Z"],
              loads=[Load("Fingers in the pull", pull_face, (0, -1, 0))], default_kg=5,
              note="A hard yank on the pull with the bin's base held by friction. 5 kg of force (49 N) "
                   "is far more than sliding a full bin needs (about 1.5 kg).",
              mesh_size=MESH),
    ],
)
def container(p):
    parts = _parts(p)
    if len(parts) == 1:
        return parts[0][1]
    return cq.Workplane("XY").add(cq.Compound.makeCompound([shape for _, shape, _, _ in parts]))


def pieces(p):
    """The body, saucer, insert and cap as separate pieces (None: it's all one piece, sent to the slicer as shown)."""
    parts = _parts(p)
    if len(parts) == 1 and parts[0][3] is None:
        return None
    return [Piece(name, shape, explode, out) for name, shape, explode, out in parts]


_LAST = {}      # the build and the pieces ask for the same parts: make them once


def _parts(p):
    """[(name, shape where it's shown, how far it moves apart, shape laid out to print)]."""
    key = repr(sorted((k, v) for k, v in vars(p).items() if k != "notes"))
    if key not in _LAST:
        _LAST.clear()
        _LAST[key] = _make_parts(SimpleNamespace(**vars(p)))
    return _LAST[key]


def _make_parts(p):
    # finish: fn(ctx) run after every module (vase mode hollows the view there); view: what's shown, when it isn't
    # what's printed (ctx.body)
    ctx = SimpleNamespace(p=p, shape=p.shape, side_z0=0, rb=0, keep_out=[], label_at=None, pieces=[], lift=0.0, up=0.0,
                          vase=False, finish=[], view=None)
    if p.shape == ROUND:
        p.diameter = top_diameter(p)
        ctx.body = cup(p, filled=getattr(p, "vase_on", False))     # (vase mode: filled, see _mod_vase)
    else:
        ctx.body, ctx.side_z0 = bin_shell(p)
    mods = on(p)
    for m in mods:
        if m.reserve:
            ctx.keep_out += m.reserve(ctx)
    for m in mods:
        m.apply(ctx)
    for f in ctx.finish:
        f(ctx)
    view = ctx.body if ctx.view is None else ctx.view
    if p.shape == RECT:
        body = ctx.body if isinstance(ctx.body, cq.Workplane) else cq.Workplane("XY").add(ctx.body)
        view = mark_palms(body, p)
        if not ctx.pieces:
            return [("Model", view, (0, 0, 0), None)]
        view = ctx.body = view.val()
    if not ctx.pieces:
        return [("Model", premeshed(view), (0, 0, 0), None if view is ctx.body else premeshed(ctx.body))]
    # in the view: the pieces where they go together. To print: side by side along x, 10 mm apart
    name = "Bin" if p.shape == RECT else "Pot" if p.saucer or p.selfwater else "Cup"
    parts = [(name, view, (0, 0, ctx.lift), (0, 0, ctx.up), ctx.body)] + ctx.pieces
    out, x = [], 0.0
    for name, shape, at, explode, flat in parts:
        shape = premeshed(shape)
        bb = flat.BoundingBox()
        out.append((name, shape.moved(cq.Location(cq.Vector(*at))), explode,
                    premeshed(flat).moved(cq.Location(cq.Vector(x - bb.xmin, 0, 0)))))
        x += bb.xlen + 10
    return out
