import cadquery as cq

from _bin_core import base_bevel, helped
from _windows import pitch, shape_key, window
from bespoke3d import layers, lines, Param, design

MARK_DEPTH = 0.5      # engraved code on each sample's end


@design(
    title="Window test",
    section="Pantry bin extras",
    easy=False,           # a test piece: Advanced mode only
    description="Short sections of the windowed bin's wall, one per window style, to check print "
                "quality (stringing, seams, even layers) in a few grams instead of a whole bin. Each has "
                "a row of windows on its long sides (two side by side, with a bar between), the bin's wall, floor, corners and bottom bevel, and a code engraved on one end: shape letter, then "
                "width / bar, e.g. H16/6 = hexagons 16 mm wide with 6 mm bars. Shape is Slots, Diamonds "
                "or Hexagons (first letter is enough). Print them together, with the settings you'll "
                "use for the bin.",
    params=helped(
        Param("samples", "Samples", [["Hexagons", "16", "6", "2.2"], ["Slots", "14", "5", "3"]], 0, 4, 1,
              unit="sample", kind="text_list",
              options=["Shape", "Width (mm)", "Bar (mm)", "Height / width"],
              help='One row per sample: shape (Slots, Diamonds or Hexagons; the first letter is enough), window width, bar width and height/width. Each prints as its own piece with a code like H16/6 on its end.'),
        Param("wall", lambda z: f"Wall thickness ({z.line:g} per line)", lines(lambda z: round(2.2 / z.line)), lines(2), lines(8), lambda z: z.line),
        Param("corner", "Corner radius", 7, 6, 30, 1),
        Param("depth", "Sample depth", 30, 20, 60, 1,
              help='Front-to-back size of each sample. Only needs room for the code on the end.'),
        Param("rows", "Rows of windows (2 shows the offset rows too)", 1, 1, 3, 1, "",
              help='1 is enough to judge print quality. 2 adds the offset row, to see the diagonal bars too (taller, more plastic).'),
        Param("band", "Solid band top and bottom", 5, 3, 16, 1,
              help='Solid wall above and below the windows.'),
        # a floor like the bin's: holds the thin walls to the bed (an open tube can pop off)
        Param("floor", "Floor thickness (0 = open bottom)", layers(1.6), 0, layers(3), lambda z: z.layer),
    ),
)
def build(p):
    solids, x = [], 0.0
    for i, row in enumerate(p.samples):
        shape = shape_key(row[0])
        if not shape:
            raise ValueError(f"Sample {i + 1}: shape must be Slots, Diamonds or Hexagons")
        try:
            win, bar, tall = float(row[1]), float(row[2] or 5), float(row[3] or 1.6)
        except ValueError:
            raise ValueError(f"Sample {i + 1}: width, bar and height / width must be numbers")
        if not (6 <= win <= 40 and 3 <= bar <= 12 and 1 <= tall <= 6):
            raise ValueError(f"Sample {i + 1}: use a width of 6-40 mm, a bar of 3-12 mm and a "
                             "height / width of 1-6")
        s = sample(p, shape, win, bar, tall)
        bb = s.val().BoundingBox()
        solids += s.translate((x - bb.xmin, 0, 0)).vals()
        x += bb.xlen + 8
    shape = cq.Compound.makeCompound(solids)
    shape = shape.translate((-shape.BoundingBox().center.x, 0, 0))
    return cq.Workplane("XY").add(solids[0] if len(solids) == 1 else shape)


def sample(p, shape, win, bar, tall):
    """One sample: a rounded-rectangle tube just long enough for two windows across and
    `rows` rows high, windows in the long sides only (like the bin's side walls)."""
    t, r = p.wall, p.corner
    a, c = win / 2, win * tall / 2
    du, dv, offset = pitch(shape, a, c, bar)                   # same spacing as the bin
    L = 2 * (r + bar) + 2 * du + 2 * a + 0.5                   # long side (X): two windows per row
    D = max(p.depth, 2 * r + 4)
    H = 2 * p.band + 2 * c + (int(p.rows) - 1) * dv + 0.5
    if D - 2 * r < 12:
        raise ValueError("Sample is too shallow for the code on its end: make it deeper")

    def rbox(w, d, z0, h, rr):
        return (cq.Workplane("XY").box(w, d, h, centered=(True, True, False))
                .edges("|Z").fillet(max(rr, 0.5)).translate((0, 0, z0)))

    outer = rbox(L, D, 0, H, r).faces("<Z").edges().chamfer(base_bevel())
    fl = p.floor if p.floor > 0 else -1                       # inside starts on the floor (or goes through)
    body = outer.cut(rbox(L - 2 * t, D - 2 * t, fl, H + 2, r - t))
    # Windows in both long walls: two side by side with a bar between (the stop-start that
    # causes stringing); offset rows (diamonds, hexagons) put the next row over that bar.
    tools = []
    half = L / 2 - (r + bar)
    for row in range(int(p.rows)):
        v = p.band + c + row * dv
        us = [-2 * du, 0, 2 * du] if offset and row % 2 else [-du, du]
        for u in us:
            if abs(u) + a > half + 1e-6:
                continue
            for y in (-D / 2 - 1, D / 2 - t - 1):
                # XZ extrudes toward -Y, so start on the far side of each wall
                tools.append(window(shape, "XZ", u, v, (0, y + t + 2, 0), t + 2, a, c))
    body = body.cut(cq.Workplane("XY").add(cq.Compound.makeCompound(tools)))

    # engrave e.g. "S14/5" on a short end, readable from that end
    txt = f"{shape[0].upper()}{win:g}/{bar:g}"
    size = min(6, H - 4, (D - 2 * r) / max(len(txt) * 0.62, 1))
    # on the -X end: the YZ plane's +Y runs left-to-right seen from -X, so it reads normally
    mark = (cq.Workplane("YZ", origin=(-L / 2 - 0.1, 0, H / 2))
            .text(txt, size, MARK_DEPTH + 0.1, font="Arial", kind="bold", halign="center", valign="center"))
    return body.cut(mark)
