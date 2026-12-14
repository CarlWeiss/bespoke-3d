"""Cabinet riser: a raised shelf for cups and dishes that doubles the space in a cabinet.

Modelled the way it prints: upside down, the top surface flat on the bed (z = 0) and the legs
growing upward. Nothing overhangs more than 45 degrees, so it needs no supports. Turn it over to use it."""
import cadquery as cq

from _windows import SHAPES, lattice, shape_key, window
from bespoke3d import Load, Param, Study, design, layers, lines, nozzle
from bespoke3d.pieces import Piece

MM = 25.4
FULL, OPEN, FRAMES = STYLES = ["Full sides", "Open legs", "Detachable frames"]
ASSEMBLED, TOP, PAIR, TEST = PARTS = ["Whole riser (3 objects)", "Top", "Side frames (pair)", "Joint test"]
RIDGE = 1.5          # how far the slots' 45-degree ridges reach into the frames' grooves, mm


def outside_depth(p):
    return p.depth - p.gap


def slot_wall(p):
    """Walls either side of a frame's slot: sturdier than the other walls, in whole lines."""
    line = nozzle().line
    return round(round(1.5 * p.wall / line) * line, 2)


def slot_faces(p):
    """The slot between its outer and inner wall, as distances from the middle of the riser."""
    x1 = p.width / 2 - slot_wall(p)
    return x1, x1 - p.frame - 2 * p.fit


def frame_length(p):
    return outside_depth(p) - p.wall - 0.5       # the back wall is the stop


def frame_height(p):
    return p.height - p.top


def notes(p):
    """Sizes worth knowing that aren't settings themselves."""
    def both(*v):
        return " x ".join(f"{x:g}" for x in (round(a) for a in v)) + " mm (" + " x ".join(f"{a / MM:.2f}" for a in v) + " in)"
    out = [f"Shelf: {both(p.width, outside_depth(p))}, {both(p.height)} above the cabinet shelf"]
    high = both(p.height - p.top - p.rib)
    if p.style == FRAMES:
        out.append(f"Space underneath: {both(2 * (slot_faces(p)[1] - slot_wall(p)))} wide between the slots, {high} high")
        if p.part == ASSEMBLED:
            out.append("Opens in the slicer as 3 separate objects. In Bambu Studio they are laid out on two plates. Print the Joint test first")
    else:
        out.append(f"Space underneath: {both(p.width - 2 * p.wall)} wide, {high} high; "
                   f"front opening {both(p.width - 2 * p.leg)} wide")
    return out


def leg_ends(shape, p):
    if p.style == FRAMES:
        raise ValueError("This test needs a one-piece style: it can't model the sliding joints")
    return shape.faces(">Z").vals()


@design(
    title="Cabinet riser",
    upside_down=True,
    description="A raised shelf for cups and dishes that fits a cabinet, with room for more underneath. One piece with "
                "full sides or open legs, or a top with side frames that slide off to get it into the cabinet. Shown the way you use it; it prints upside down, top on "
                "the bed, with no supports, and is sent to the slicer that way. Untick Flip over to see that.",
    adjust=notes,
    pieces=lambda p: pieces(p),
    params=[
        Param("depth", "Maximum depth", 269.875, 120, 340, 0.125,               # 10 5/8 in
              help="The most room there is, front to back. The clearance (Advanced) comes off this. 10 5/8 in = 269.9 mm."),
        Param("width", "Riser width", 254, 120, 340, 1,                          # 10 in
              help="Side to side. Two or more can stand next to each other along the shelf."),
        Param("height", "Riser height", 152, 60, 300, 1,                         # 6 in
              help="From the cabinet shelf up to the surface the cups stand on. 6 in = 152 mm."),
        Param("style", "Legs", FRAMES, kind="choice", options=STYLES,
              help="Full sides: one piece, stiffest. Open legs: one piece with a leg at each corner, lighter. Detachable "
                   "frames: two side frames slide into the top, so it goes into the cabinet in pieces."),
        Param("part", "Part to show and print", ASSEMBLED, kind="choice", options=PARTS, needs=f"style={FRAMES}",
              help="Whole riser opens in the slicer as separate objects (two plates). "
                   "Joint test checks the fit first."),
        Param("fit", "Joint clearance per side", 0.3, 0, 0.8, 0.05, needs=f"style={FRAMES}",
              help="Gap between a frame and its slot on each side. Raise it if the joint test is too tight."),
        Param("frame", "Frame thickness", 8, 6, 14, 0.5, needs=f"style={FRAMES}",
              help="Thickness of the side frames. Thicker is stiffer."),
        Param("slot_depth", "Joint depth", 24, 14, 50, 1, needs=f"style={FRAMES}",
              help="How deep the frames sit in the top. Deeper sways less."),
        Param("foot_rail", "Rail along the bottom of the frames", 1, kind="toggle", unit="", needs=f"style={FRAMES}",
              help="Joins the two legs of each frame at the bottom: much stiffer."),
        Param("side_rail", "Side rail depth", 30, 15, 80, 1, needs=f"style={OPEN}",
              help="Depth of the edge under each side, which carries the top between the legs."),
        Param("windows", "Windows in the sides", 1, kind="toggle", unit="", needs=f"style={FULL}",
              help="Openings in the side walls: less filament, and you can see through. Off is stiffer."),
        Param("window_shape", "Window shape", "Hexagons", kind="choice", options=SHAPES, needs=f"style={FULL} & windows",
              help="Hexagons printed best in the pantry bin window tests."),
        Param("window", "Window width", 16, 6, 40, 1, needs=f"style={FULL} & windows", help="Width of each window."),
        Param("window_tall", "Window height / width", 2.2, 1, 6, 0.1, "x", needs=f"style={FULL} & windows",
              help="Window height as a multiple of its width."),
        Param("bar", "Bar width between windows", 8, 3, 20, 0.5, needs=f"style={FULL} & windows",
              help="Solid width between neighbouring windows. Wider is stiffer."),
        Param("slots", "Drain slots in the top", 1, kind="toggle", unit="",
              help="Slots through the top so wet cups can drip and dry. They also save a little filament."),
        Param("slot", "Slot width", 12, 4, 24, 1, needs="slots",
              help="Width of the drain slots. Keep it well under the width of your cups' bases."),
        Param("brace", "Back brace", 1, kind="toggle", unit="",
              help="A deeper strip across the back that keeps the riser from swaying side to side."),
        Param("brace_h", "Back brace depth", 45, 20, 150, 1, needs="brace",
              help="How far the back brace reaches down from the top."),
        Param("feet", "Recesses for stick-on feet", 1, kind="toggle", unit="",
              help="A round recess under each corner for a stick-on rubber foot, so it can't slide or peel off sideways."),
        Param("foot_d", "Foot diameter", 9.5, 5, 20, 0.5, needs="feet",          # 3/8 in
              help="Diameter of your stick-on feet. 9.5 mm (3/8 in) and 12.7 mm (1/2 in) are common."),
        Param("foot_gap", "Room around the foot", 0.5, 0, 2, 0.1, needs="feet",
              help="Added to the diameter so the foot drops in."),
        Param("foot_depth", "Recess depth", 1, 0.5, 3, 0.1, needs="feet",
              help="How deep the foot sits. Keep it less than the foot's height, or the legs touch the shelf first."),
        Param("gap", "Clearance to the cabinet", 1, 0, 20, 0.5, advanced=True,
              help="Taken off the maximum depth so the riser slides in."),
        Param("wall", lambda z: f"Wall thickness ({z.line:g} per line)", lines(lambda z: round(2.4 / z.line)), lines(3),
              lines(lambda z: max(8, round(3.1 / z.line))), lambda z: z.line, advanced=True,
              help="Legs, rails and ribs, in whole lines of your nozzle."),
        Param("top", lambda z: f"Top thickness ({z.layer:g} per layer)", layers(2.4), layers(1.2), layers(6),
              lambda z: z.layer, advanced=True, help="The surface the cups stand on, in whole layers."),
        Param("ribs", "Ribs under the top", 5, 1, 12, 1, "", advanced=True,
              help="Ribs running side to side under the top. More ribs sag less."),
        Param("rib", "Rib height", 14, 4, 40, 1, advanced=True,
              help="Taller ribs sag much less, but take height from the space underneath."),
        Param("leg", "Leg width at the front and back", 20, 10, 80, 1, advanced=True,
              help="How far each leg wraps around the corner. Wider resists swaying; narrower is easier to reach into."),
        Param("gusset", "Leg gusset", 25, 0, 60, 1, advanced=True,
              help="Triangle joining each leg to the top, front and back."),
        Param("corner", "Corner radius", 7, 3, 30, 1, advanced=True, help="Rounding of the upright corners."),
    ],
    studies=[Study(
        name="Loaded with cups and dishes", fixed=[leg_ends], loads=[Load("Cups and dishes on the top", "<Z", (0, 0, 1))], default_kg=8,
        note="The riser standing on its legs with the weight spread over the top. "
             "8 kg is about 20 heavy mugs.",
        mesh_size=lambda p: max(4, 2.5 * p.wall),
    )],
)
def build(p):
    if p.style != FRAMES:
        return one_piece(p)
    if p.part == TOP:
        return top_part(p)
    return compound(*[q.shape for q in pieces(p)])


# (Tried: stacking the frames inside the upturned top with separators, all on one plate. Slower: 7 h 30 and 610 g
# against 6 h 00 and 494 g on two plates, sliced with Bambu's H2D 0.6 nozzle / 0.30 mm Standard profile.)
def pieces(p):
    """The detachable riser's separate pieces (None: the model is a single piece)."""
    if p.style != FRAMES or p.part == TOP:
        return None
    if p.part == TEST:
        a, b = joint_test(p)
        return [Piece("Joint test - slot", a), Piece("Joint test - frame", b)]
    fr, h = frame(p), frame_height(p)
    flat = [fr.translate((0, s * (h / 2 + 3), 0)) for s in (-1, 1)]
    if p.part == PAIR:
        return [Piece("Left frame", flat[0]), Piece("Right frame", flat[1])]
    top = top_part(p)
    x, out = sum(slot_faces(p)) / 2, (0, -1.15 * frame_length(p), 0)     # frames slide out of the front
    side = p.width / 2 + frame_length(p) / 2 + 80                        # beside the top, clear of it, for the slicer
    return [Piece("Top", top),
            Piece("Left frame", stand(fr, p, -x), out, flat[0].translate((side, 0, 0))),
            Piece("Right frame", stand(fr, p, x), out, flat[1].translate((side, 0, 0)))]


def compound(*parts):
    solids = [s for q in parts for s in (q.vals() if isinstance(q, cq.Workplane) else [q])]
    return cq.Workplane("XY").add(cq.Compound.makeCompound(solids))


def one_piece(p):
    W, D, H, t = p.width, outside_depth(p), p.height, p.wall
    under = p.top + p.rib                      # ribs, and the front rail that hides them, reach this deep
    back = max(under, p.top + p.brace_h) if p.brace else under
    half = W / 2 - p.leg                       # half-width of the front and back openings
    g = p.gusset
    if half < 25:
        raise ValueError("Legs are too wide for this riser: make them narrower or the riser wider")
    if g > half - 10:
        raise ValueError(f"Leg gusset is too big for this width: use {int(half - 10)} mm or less")
    if H < max(under, back) + g + 15:
        raise ValueError(f"Riser is too low for its ribs, brace and gussets: make it at least "
                         f"{int(max(under, back) + g + 15) + 1} mm high, or make those smaller")
    if p.leg < p.corner + t:
        raise ValueError(f"Leg width must be at least {p.corner + t:.1f} mm with these corners")

    # rounded box, open at the top of the print (the underside in use)
    def rbox(w, d, z0, h, r):
        return (cq.Workplane("XY").box(w, d, h, centered=(True, True, False))
                .edges("|Z").fillet(max(r, 0.5)).translate((0, 0, z0)))
    outer = rbox(W, D, 0, H, p.corner).faces("<Z").edges().chamfer(min(nozzle().bevel, p.top * 0.6))
    body = outer.cut(rbox(W - 2 * t, D - 2 * t, p.top, H, p.corner - t))

    # ribs, side to side
    n = int(p.ribs)
    bay = (D - 2 * t - n * t) / (n + 1)
    if bay < 12:
        raise ValueError("Too many ribs for this depth")
    ys = [-D / 2 + t + (i + 1) * bay + i * t for i in range(n)]
    for y in ys:
        body = body.union(cq.Workplane("XY").box(W - t, t, p.rib + 0.5, centered=(True, False, False))
                          .translate((0, y, p.top - 0.5)))

    # front and back openings; their corners slope at 45 degrees into gussets
    for y0, z0 in ((-D / 2 - 1, under), (D / 2 - t - 1, back)):
        pts = [(-half + g, z0), (half - g, z0)]
        pts += [(half, z0 + g)] if g else []
        pts += [(half, H + 1), (-half, H + 1)]
        pts += [(-half, z0 + g)] if g else []
        body = body.cut(cq.Workplane("XZ", origin=(0, y0, 0)).polyline(pts).close().extrude(-(t + 2)))

    cutters = []
    if p.style == OPEN:                        # openings in the sides, like the front and back
        z0, hy = max(under, p.top + p.side_rail), D / 2 - p.leg
        if hy - g < 10 or H < z0 + g + 15:
            raise ValueError("Legs, gussets or side rails are too big for this riser: make them smaller")
        pts = [(-hy + g, z0), (hy - g, z0)]
        pts += [(hy, z0 + g)] if g else []
        pts += [(hy, H + 1), (-hy, H + 1)]
        pts += [(-hy, z0 + g)] if g else []
        body = body.cut(cq.Workplane("YZ", origin=(-W / 2 - 1, 0, 0)).polyline(pts).close().extrude(W + 2))
    if p.style == FULL and p.windows:
        a, c, m = p.window / 2, p.window * p.window_tall / 2, p.corner + p.bar
        cents = lattice(shape_key(p.window_shape), -D / 2 + m, D / 2 - m, under + 10, H - 14, a, c, p.bar)
        if not cents:
            raise ValueError("No windows fit in the sides: make them smaller or turn Windows off")
        for u, v in cents:
            for x in (-W / 2 - 1, W / 2 - t - 1):
                cutters.append(window(shape_key(p.window_shape), "YZ", u, v, (x, 0, 0), t + 2, a, c))
    cutters += drain_slots(p, W - 2 * t - 24, D, n, bay)
    if cutters:
        body = body.cut(compound(*cutters))
    return add_feet(body, p) if p.feet else body


def drain_slots(p, span, D, n, bay):
    """Cutters for slots through the top, in the bays between the ribs."""
    if not p.slots:
        return []
    if bay < p.slot + 6:
        raise ValueError(f"Drain slots don't fit between the ribs: use slots of {max(0, int(bay - 6))} mm or less, or fewer ribs")
    length, bar = 3.2 * p.slot, max(10, p.slot * 0.8)
    pitch = length + bar
    k = int((span + bar) // pitch)
    out = []
    for i in range(n + 1):
        y = -D / 2 + p.wall + i * (bay + p.wall) + bay / 2
        for j in range(k):
            x = (j - (k - 1) / 2) * pitch
            out.append(cq.Workplane("XY", origin=(x, y, -1)).slot2D(length, p.slot).extrude(p.top + 2).val())
    return out


# --- stick-on feet ----------------------------------------------------------

PAD_EDGE = 2.5       # solid rim around each foot recess, mm


def foot_pad(p, corner):
    """(distance of the recess's middle from the two outside faces, pad size)."""
    r = (p.foot_d + p.foot_gap) / 2
    c = max(r + PAD_EDGE, corner - (corner - r - PAD_EDGE) / 2 ** 0.5)     # keep the rim whole at a rounded corner
    return c, c + r + PAD_EDGE


def add_feet(body, p):
    """Pads inside the leg ends with a recess in each. They flare out at 45 degrees, so they print without supports."""
    W, D, H, t = p.width, outside_depth(p), p.height, p.wall
    c, size = foot_pad(p, p.corner)
    if size > min(W, D) / 2 - 5:
        raise ValueError("Feet are too big for this riser: use smaller ones")
    thick = p.foot_depth + 1.8
    z1 = H - thick
    z0 = z1 - (size - t)
    if z0 < p.top + p.rib:
        raise ValueError("Riser is too low for these feet: make it taller or use smaller feet")
    outline = cq.Workplane("XY").box(W, D, H, centered=(True, True, False)).edges("|Z").fillet(p.corner)

    def square(sx, sy, d, z):                  # d x d square in one corner of the riser
        x, y = sx * W / 2, sy * D / 2
        pts = [(x, y, z), (x - sx * d, y, z), (x - sx * d, y - sy * d, z), (x, y - sy * d, z)]
        return cq.Wire.makePolygon([cq.Vector(*q) for q in pts], close=True)
    for sx in (-1, 1):
        for sy in (-1, 1):
            flare = cq.Solid.makeLoft([square(sx, sy, t, z0), square(sx, sy, size, z1)], True)
            pad = cq.Solid.extrudeLinear(square(sx, sy, size, z1), [], cq.Vector(0, 0, thick))
            body = body.union(cq.Workplane("XY").add(flare).union(cq.Workplane("XY").add(pad)).intersect(outline))
    holes = [cq.Solid.makeCylinder((p.foot_d + p.foot_gap) / 2, p.foot_depth + 1,
                                   cq.Vector(sx * (W / 2 - c), sy * (D / 2 - c), H - p.foot_depth))
             for sx in (-1, 1) for sy in (-1, 1)]
    return body.cut(compound(*holes))


# --- detachable frames -----------------------------------------------------

def top_part(p):
    """The top, upside down: plate, ribs, and two slots the frames slide into from the front.
    Each slot wall has a 45-degree ridge that runs in a groove in the frame, so it can't drop out."""
    W, D, t, sw = p.width, outside_depth(p), p.wall, slot_wall(p)
    x1, x0 = slot_faces(p)
    xi = x0 - sw                               # inside face of the inner slot wall
    zs = p.top + p.slot_depth
    back = max(zs, p.top + p.brace_h) if p.brace else zs
    if xi < 25:
        raise ValueError("Riser is too narrow for this frame thickness")
    if p.rib > p.slot_depth:
        raise ValueError(f"Ribs can't be taller than the joints are deep: use {p.slot_depth:g} mm or less")
    if p.height < back + 30:
        raise ValueError(f"Riser is too low for its joints and brace: make it at least {int(back + 30) + 1} mm high")
    n = int(p.ribs)
    bay = (D - 2 * t - n * t) / (n + 1)
    if bay < 12:
        raise ValueError("Too many ribs for this depth")

    def box(w, d, h, x, y, z):                 # x, y, z: its lowest corner
        return cq.Workplane("XY").box(w, d, h, centered=False).translate((x, y, z))
    zb, r = p.top - 0.5, min(p.corner, sw)
    walls = box(W, t, back - zb, -W / 2, D / 2 - t, zb)                               # back wall: brace and stop
    walls = walls.union(box(2 * x0 - 1, t, p.rib + 0.5, -x0 + 0.5, -D / 2, zb))       # front rail, between the slots
    for i in range(n):
        walls = walls.union(box(2 * x0 - 1, t, p.rib + 0.5, -x0 + 0.5, -D / 2 + t + (i + 1) * bay + i * t, zb))
    zr = p.top + p.slot_depth * 0.6
    for s in (-1, 1):
        for a, b in ((x1, W / 2), (xi, x0)):
            lo, hi = sorted((s * a, s * b))
            walls = walls.union(box(hi - lo, D, p.slot_depth + 0.5, lo, -D / 2, zb))
        for face, d in ((x1, -1), (x0, 1)):    # ridges point into the slot
            pts = [(s * (face - d * 0.2), zr - RIDGE - 0.2), (s * (face + d * RIDGE), zr),
                   (s * (face - d * 0.2), zr + RIDGE + 0.2)]
            walls = walls.union(cq.Workplane("XZ", origin=(0, D / 2, 0)).polyline(pts).close().extrude(D))
    # keep everything inside the top's rounded outline
    outline = cq.Workplane("XY").box(W, D, back, centered=(True, True, False)).edges("|Z").fillet(r)
    body = (cq.Workplane("XY").box(W, D, p.top, centered=(True, True, False)).edges("|Z").fillet(r)
            .faces("<Z").edges().chamfer(min(nozzle().bevel, p.top * 0.6)))
    body = body.union(walls.intersect(outline))
    cutters = drain_slots(p, 2 * xi - 16, D, n, bay)
    return body.cut(compound(*cutters)) if cutters else body


def frame(p):
    """One side frame lying flat, as it prints: X = front to back, +Y = up (the edge in the slot), Z = thickness.
    Both faces have the same groove, so the two frames are identical."""
    L, h, T = frame_length(p), frame_height(p), p.frame
    leg, beam, foot = p.leg + 5, p.slot_depth + 14, 14
    lo, hi = (-h / 2 + foot if p.foot_rail else -h / 2 - 1), h / 2 - beam
    if hi - lo < 20 or L - 2 * leg < 40:
        raise ValueError("Frames are too small for these legs and joints: make the riser taller or the legs narrower")
    body = cq.Workplane("XY").box(L, h, T, centered=(True, True, False)).edges("|Z").fillet(3)
    hole = cq.Workplane("XY").box(L - 2 * leg, hi - lo, T + 2, centered=(True, False, False)).translate((0, lo, -1))
    if p.gusset >= 1:
        hole = hole.edges("|Z" if p.foot_rail else "|Z and >Y").fillet(min(p.gusset, (hi - lo) / 2 - 1, 40))
    body = body.cut(hole).faces("<Z").edges().chamfer(min(nozzle().bevel, 0.6))
    # grooves for the ridges: their 45-degree faces stay `fit` away from the ridge's
    dn = RIDGE - p.fit + p.fit * 2 ** 0.5
    y = h / 2 - p.slot_depth * 0.6
    for z, d in ((0, 1), (T, -1)):
        pts = [(y - dn - 1, z - d), (y, z + d * dn), (y + dn + 1, z - d)]
        body = body.cut(cq.Workplane("YZ", origin=(-L / 2 - 1, 0, 0)).polyline(pts).close().extrude(L + 2))
    if p.feet:     # thicker block at each bottom corner (on the inner face), with the recess in its end
        d = p.foot_d + p.foot_gap
        tb, w = max(T, d + 2 * PAD_EDGE), d + 2 * PAD_EDGE
        if w > leg:
            raise ValueError(f"Feet are too big for these legs: make the legs at least {w - 5:g} mm wide or use smaller feet")
        for sx in (-1, 1):
            x = sx * (L - w) / 2
            block = (cq.Workplane("XY").box(w, p.foot_depth + 8, tb, centered=(True, False, False))
                     .edges("|Z").fillet(1.5).faces("<Z").edges().chamfer(min(nozzle().bevel, 0.6)))
            body = body.union(block.translate((x, -h / 2, 0)))
            body = body.cut(cq.Workplane("XY").add(cq.Solid.makeCylinder(
                d / 2, p.foot_depth + 1, cq.Vector(x, -h / 2 - 1, tb / 2), cq.Vector(0, 1, 0))))
    return body


def stand(fr, p, x):
    """Put a flat frame where it goes under the (upside-down) top, centred at x."""
    y = -outside_depth(p) / 2 + frame_length(p) / 2
    turn = 90 if x > 0 else -90        # the foot blocks face inward
    return (fr.translate((0, 0, -p.frame / 2)).rotate((0, 0, 0), (1, 0, 0), -90)     # up (+Y) -> toward the top (-Z)
            .rotate((0, 0, 0), (0, 0, 1), turn).translate((x, y, p.top + frame_height(p) / 2)))


def joint_test(p):
    """30 mm of a slot and 30 mm of a frame's top edge, printed the same way up as the real parts."""
    left = slot_faces(p)[1] - slot_wall(p) - 8
    w, D, L, h = p.width / 2 - left, outside_depth(p), frame_length(p), p.slot_depth + 14
    a = top_part(p).intersect(cq.Workplane("XY").box(w, 30, 200, centered=False).translate((left, -D / 2, -1)))
    b = frame(p).intersect(cq.Workplane("XY").box(30, h, p.frame, centered=False)
                           .translate((L / 2 - 30, frame_height(p) / 2 - h, 0)))
    return (a.translate((-left - w - 4, D / 2 - 15, 0)),
            b.translate((-(L / 2 - 30) + 4, -frame_height(p) / 2 + h / 2, 0)))
