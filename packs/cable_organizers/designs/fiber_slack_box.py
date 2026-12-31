"""Fiber slack box: a shallow wall box that coils up spare fiber round two half-round guides.

The box is drawn as it prints and as it hangs: its back on the bed (z = 0), Y up the wall. The cable comes and
goes along the bottom edge or up the right side, in a straight line to or from the coil, through knockouts. The lid goes on
either way round, so its text can be upright with the box either way up."""
import math

import cadquery as cq

from _label_make import FONTS, ONE_LAYER, fitted_text
from bespoke3d import Load, Param, Study, design, faces_in_box, layers, lines, nozzle
from bespoke3d.pieces import Piece

PLAIN, COUPLER = EXITS = ["Plain cable exit", "Coupler"]
BOTH, BOX, LID, TEST = PARTS = ["Box and lid", "Box", "Lid", "Coupler test"]
TWO_COLORS, ENGRAVED = LETTERING = ["Two colors, flush", "Engraved, one color"]
CUSTOM = "Custom spot"
# where the text goes: how far across and how far up the lid, as fractions of the room there is
SPOTS = {"Top left": (0, 1), "Top middle": (0.5, 1), "Top right": (1, 1), "Middle": (0.5, 0.5),
         "Bottom left": (0, 0), "Bottom middle": (0.5, 0), "Bottom right": (1, 0), CUSTOM: None}

FILL = 0.5            # how much of the coil's space loosely wound cable really fills
CORNER = 5            # outside corner radius
LIP = 4               # how far the lid's lip reaches into the box
TEXT_EDGE = 7         # the lid's text stays this far in from its edges
RIDGE = 0.6           # the lid's snap ridges
CLIP_W = 6            # width of the hooks on the lid's locking clips
CLIP_DEEP = 8         # how far the clips reach into the box
CLIP_GAP = 1.2        # between a clip's spring and the lid
CLIP_POST = 4         # length of the posts that hold a spring's ends
CLIP_STRAIN = 0.015   # how far a spring's surface may stretch as it snaps in
BEAM = 2.5            # how far the brace over the coupler stands out from the wall
TIE = 5               # height of the blocks the cable is tied down to
SLOT = 8              # how far a mounting screw can move along its slot
# A flanged SC simplex coupler; a duplex LC one has the same footprint. Datasheets give a 13-13.3 x 9.5-9.6 mm
# opening, 2.4 mm screw holes 18 mm apart and a panel of at most 1.7 mm (TE, L-com, AFL).
PANEL, SCREWS, SCREW_HOLE, FLANGE = 1.7, 18, 2.4, 26


def size(p):
    """Everything worked out from the settings: coil, box and where the cable goes."""
    s = {}
    r, d = p.bend, p.cable
    room = p.inside - LIP - 0.5                             # height the coil has, under the tabs
    band = 0.0
    for _ in range(40):                                     # the coil's length depends on how wide it gets
        loop = 2 * math.pi * (r + band / 2) + 2 * p.straight
        turns = p.slack * 1000 / loop
        band = max(turns * p.cables * d * d / (FILL * room), 2.5 * d, 6)
    out = r + band
    slot = d + 0.5
    side = max(6, slot / 2 + 4)
    below = 10
    if p.exit == COUPLER:
        side = max(side, FLANGE / 2 + CORNER - p.wall)      # the flange sits flat on the outside
        below = max(below, p.plug - out)                    # straight room for the plug and its boot
    s.update(loop=loop, turns=turns, band=band, out=out, slot=slot, x=p.straight / 2 + out,
             half=p.straight / 2 + out + side, top=out + 4, bottom=-(out + below))
    s["W"], s["H"] = 2 * (s["half"] + p.wall), s["top"] - s["bottom"] + 2 * p.wall
    s["rim"] = p.floor + p.inside
    s["mid"] = (s["top"] + s["bottom"]) / 2
    s["tabs"] = s["rim"] - LIP - 0.5
    s["clip"] = clip_size(p, s)
    s["panel"] = min(p.wall, math.floor(PANEL / nozzle().line + 1e-6) * nozzle().line)
    s["coupler_z"] = p.floor + 2 + 7                        # the flange clears the wall behind
    s["pocket"] = s["coupler_z"] + p.open_h / 2 + 1.5       # top of the thin part round the coupler; the brace is above
    return s


def clip_size(p, s):
    """The lid's locking clips. Each is a spring lying along the side wall, held at both ends by posts, with a hook in
    the middle that snaps into a window in the wall. It bends along the layers, not across them, so it doesn't split.
    Two a side where there's room, or one."""
    t = max(2, round(1.3 / nozzle().line)) * nozzle().line
    inset = 13 if p.exit == COUPLER else 4                  # clear of the coupler's braces; the same at both ends, so
    low, high = s["bottom"] + inset, s["top"] - inset       # the lid goes on either way round
    room = high - low
    arm = math.sqrt(3 * t * 1.2 / CLIP_STRAIN)              # each side of the hook, for it to move 1.2 mm
    span = 2 * arm + CLIP_W
    if room >= 2 * span + 4 * CLIP_POST:
        ys = (low + CLIP_POST + span / 2, high - CLIP_POST - span / 2)
    else:
        span = min(span, room - 2 * CLIP_POST)
        ys = (low + room / 2,)
    arm = (span - CLIP_W) / 2
    hook = min(1.2, CLIP_STRAIN * arm ** 2 / (3 * t))
    return dict(t=t, span=span, ys=ys, hook=hook, catch=CLIP_DEEP - 0.5 - 2.1 * (hook + p.fit))


def screw_spots(p):
    """(x, y, travel) of the mounting screws: a pair up the middle, and a pair across it inside the guides, so either pair
    can go in one stud. All are clear of the coil. Each has a slot along the line of its pair, from x, y in toward the
    middle by `travel`, to line the box up by."""
    head = 2 * p.screw + 1
    up = p.bend - head / 2 - 3
    go = min(SLOT, up - head / 2 - 3)
    spots = [(0, -up, go), (0, up, go)] if go > 0 else [(0, 0, 0)]
    near = p.straight / 2 + p.wall + head / 2 + 0.5                         # between the guide's flat and round walls
    far = p.straight / 2 + p.bend - p.wall - head / 2 - 1
    if near <= far:
        x = min(max(up, near + SLOT), far)
        spots += [(-x, 0, min(SLOT, x - near)), (x, 0, min(SLOT, x - near))]
    return spots


def ways_in(p, s):
    """(on the right side?, how far along: x or y) of each knockout. Two along the bottom and two up the right side, less
    those in the coupler's corner. A cable through the side passes under the lid's clips, so a shallow box has none."""
    ways = [(False, -s["x"])] + ([(False, s["x"])] if p.exit == PLAIN else [])
    if p.inside >= side_needs(p, s):
        ways += [(True, -s["out"])] if p.exit == PLAIN else []
        ways.append((True, s["top"] + p.wall - CORNER - s["slot"] / 2 - 0.8))       # clear of the rounded corner
    return ways


def side_needs(p, s):
    return TIE + s["slot"] + (CLIP_DEEP if p.clips else LIP) + 0.5


def adjust(p):
    notes = []
    if p.exit == COUPLER:
        need = math.ceil(9 + p.open_h / 2 + 1.5 + BEAM + 1 + 0.5 + LIP)
        if p.inside < need:
            p.inside = need
            notes.append(f"Inside height raised to {need} mm to fit the coupler")
    s = size(p)
    if p.text_on:
        p.text_depth = min(p.text_depth, round(p.lid - 2 * nozzle().layer, 2))       # leaves some lid behind it
        if p.lettering == TWO_COLORS and p.lid_filament == p.text_filament:
            notes.append("The lid and its text are on the same filament, so the text won't show")
    spots = screw_spots(p)
    if len(spots) == 4:
        notes.append(f"Screws: {2 * spots[1][1]:.0f} mm apart up and down or {2 * spots[3][0]:.0f} mm side to side, at the "
                     f"outer ends of their slots, which run in by {spots[1][2]:.0f} mm")
    elif not spots[-1][0]:
        notes.append("No room for the sideways pair of screws inside guides this small")
    if p.inside < side_needs(p, s):
        notes.append(f"No knockouts up the side: they need an inside height of {math.ceil(side_needs(p, s))} mm")
    notes.append(f"Box: {s['W']:.0f} x {s['H']:.0f} x {s['rim'] + p.lid:.0f} mm with its lid")
    notes.append(f"{p.slack:g} m is about {math.ceil(s['turns'])} loops of {s['loop'] / 1000:.2f} m")
    return notes


def coupler_wall(shape, p):
    """The thin wall round the coupler, from inside: a tug on the patch cord pulls the coupler's clip against it."""
    if p.exit != COUPLER or p.part not in (BOX, TEST):
        raise ValueError("This test needs Exit set to Coupler, and Part set to Box or Coupler test")
    s = size(p)
    x, y = (0, 0) if p.part == TEST else (s["x"], s["bottom"])
    y -= p.wall - s["panel"]
    return faces_in_box((x - 6, y - 0.1, p.floor), (x + 6, y + 0.1, s["rim"]), normal=(0, 1, 0))(shape)


@design(
    title="Fiber slack box",
    description="Wall box that stores spare fiber (or any thin cable) in loose coils, never tighter than the bend "
                "radius you set. It sizes itself from the cable and how much you have. The cable ties down inside. "
                "Thin knockouts along the bottom and up the right side let it in and out: tear out the ones you need with "
                "pliers. It can also end at an SC / duplex LC coupler. Two screws in slots, up and down or side to side to suit "
                "the stud. The lid goes on either way round, to keep its text upright, and locks on "
                "with spring clips: to open it, press each one in through its window in the side. "
                "No supports needed. Indoor use: it isn't sealed.",
    adjust=adjust,
    pieces=lambda p: pieces(p),
    # or the slicer goes over each knockout twice, and it comes out nearly double its thickness
    slicer=lambda p: {"detect_thin_wall": "1"} if p.knock and p.part in (BOTH, BOX) else {},
    study=Study(
        name="Tug on the patch cord", fixed=["<Z"], loads=[Load("Coupler pulled outward", coupler_wall, (0, -1, 0))],
        default_kg=5,
        note="Back held against the wall; the patch cord tugged straight out of the coupler.",
        mesh_size=lambda p: 1.2 if p.part == TEST else 2.5,
    ),
    params=[
        Param("exit", "Exit", PLAIN, kind="choice", options=EXITS, unit="", easy=True,
              help="Coupler: an opening for a flanged SC simplex or duplex LC coupler (they're the same size), held by "
                   "its clip or two M2 screws. The cable's own plug goes in from inside the box."),
        Param("part", "Part to show and print", BOTH, kind="choice", options=PARTS, unit="", easy=True,
              help="Coupler test: just the bit of wall round the coupler, to check yours fits before printing the box."),
        Param("slack", "Slack to store", 5, 1, 30, 0.5, "m", easy=True, help="The length of each cable."),
        Param("cable", "Cable diameter", 2, 0.9, 6, 0.1, easy=True, help="Patch cord is usually 2 or 3 mm."),
        Param("cables", "Cables", 1, 1, 4, 1, "", easy=True, help="2 for a duplex cord that's two cords side by side."),
        Param("bend", "Smallest bend radius", 30, 10, 60, 1, easy=True,
              help="30 mm suits standard single-mode. Use the cable's datasheet if it asks for more."),
        Param("text_on", "Text on the lid", 1, kind="toggle", unit="", easy=True),
        Param("text", "Text", "FIBER SLACK", kind="text", unit="", needs="text_on", easy=True),
        Param("text2", "Second line (optional)", "", kind="text", unit="", needs="text_on", easy=True,
              help="Smaller, under the first: where the cable goes, say, or a circuit number."),
        Param("spot", "Where", "Bottom left", kind="choice", options=list(SPOTS), unit="", needs="text_on", easy=True,
              help="As you look at the box on the wall. Custom spot: put it anywhere with the two sliders."),
        Param("across", "Across (0 left, 100 right)", 50, 0, 100, 1, "%", needs=f"text_on & spot={CUSTOM}", easy=True,
              help="The text always stays on the lid: 0 is against the left margin, 100 against the right."),
        Param("up", "Up (0 bottom, 100 top)", 50, 0, 100, 1, "%", needs=f"text_on & spot={CUSTOM}", easy=True),
        Param("text_size", "Letter size", 9, 5, 40, 0.5, needs="text_on", easy=True,
              help="Long text is shrunk to fit across the lid."),
        Param("lettering", "Lettering", TWO_COLORS, kind="choice", options=LETTERING, unit="", needs="text_on", easy=True,
              help="Two colors: flush with the lid, in a second filament, changed only in the first few layers. "
                   "Engraved: sunk into the lid, in one filament."),
        Param("font", "Font", "Segoe UI", kind="choice", options=FONTS, unit="", needs="text_on"),
        Param("text_depth", "Text depth", layers(0.6), ONE_LAYER, layers(0.8), ONE_LAYER, needs="text_on", advanced=True),
        Param("lid_filament", "Lid's filament", 1, 1, 16, 1, "", needs=f"text_on & lettering={TWO_COLORS}", advanced=True,
              help="The slicer's filament (AMS slot) for the lid: 1 is the first in Bambu Studio's list."),
        Param("text_filament", "Text's filament", 2, 1, 16, 1, "", needs=f"text_on & lettering={TWO_COLORS}", advanced=True,
              help="The slicer's filament (AMS slot) for the text."),
        Param("screw", "Mounting screw diameter", 4, 3, 5, 0.5, help="#8 wood screw ~ 4 mm. Flat-head."),
        Param("inside", "Inside height (off the wall)", 22, 14, 50, 1,
              help="Deeper makes the box less wide for the same slack."),
        Param("fit", "Lid clearance per side", 0.2, 0.05, 0.4, 0.05, help="Raise it if the lid is too tight."),
        Param("clips", "Locking clips on the lid", 1, kind="toggle", unit="",
              help="Off: the lid holds only by its low ridges, and lifts off easily. The box and its lid have to match."),
        Param("knock", lambda z: f"Knockout thickness ({z.line:g} per line)", lines(lambda z: max(1, round(0.42 / z.line))), 0,
              lines(lambda z: max(1, round(0.9 / z.line))), lambda z: z.line, advanced=True,
              help="Thinner tears out more easily. 0 leaves every entry open."),
        Param("straight", "Straight between the guides", 30, 20, 100, 1, advanced=True,
              help="Longer loops, so fewer of them, in a wider box."),
        Param("plug", "Straight room for the plug", 65, 45, 100, 1, needs=f"exit={COUPLER}", advanced=True,
              help="From the coupler's wall to where the cable starts to bend: half the coupler, the plug and its boot."),
        Param("open_w", "Coupler opening width", 13.3, 12, 15, 0.1, needs=f"exit={COUPLER}", advanced=True),
        Param("open_h", "Coupler opening height", 9.7, 9, 11, 0.1, needs=f"exit={COUPLER}", advanced=True),
        Param("wall", lambda z: f"Wall thickness ({z.line:g} per line)", lines(lambda z: round(2.1 / z.line)),
              lines(lambda z: math.ceil(1.7 / z.line)), lines(lambda z: round(4 / z.line)), lambda z: z.line, advanced=True),
        Param("floor", "Back thickness", layers(2.4), layers(1.6), layers(5), lambda z: z.layer, advanced=True),
        Param("lid", "Lid thickness", layers(1.6), layers(1.2), layers(4), lambda z: z.layer, advanced=True),
    ],
)
def build(p):
    return compound(*[q.shape for q in pieces(p)])


def pieces(p):
    s = size(p)
    if p.part == TEST:
        if p.exit != COUPLER:
            raise ValueError("The coupler test needs Exit set to Coupler")
        return [Piece("Coupler test", coupler_test(p, s))]
    if p.part == LID:
        return lid_pieces(p, s, p.lid + (CLIP_DEEP if p.clips else LIP - 0.3))
    box = box_part(p, s)
    if p.part == BOX:
        return [Piece("Box", box)]
    return [Piece("Box", box), *lid_pieces(p, s, s["rim"] + p.lid, (0, 0, 60), s["W"] + 10)]


def lid_pieces(p, s, face, explode=(0, 0, 0), aside=0):
    """The lid, and its text when that's in a second color, shown the right way up with its face at z = `face`. They
    go to the slicer face down, `aside` to the right, as one object."""
    lid, ink = lid_part(p, s), lid_text(p, s)

    def piece(name, part, **more):
        shown = part.rotate((0, 0, 0), (0, 1, 0), 180).translate((0, 0, face))
        return Piece(name, shown, explode, part.translate((aside, 0, 0)), **more)

    if ink is None:
        return [piece("Lid", lid)]
    lid = lid.cut(ink)
    if p.lettering == ENGRAVED:
        return [piece("Lid", lid)]
    return [piece("Lid", lid, group="Lid", filament=int(p.lid_filament)),
            piece("Lid text", ink, group="Lid", filament=int(p.text_filament))]


def lid_text(p, s):
    """The text, `text_depth` deep, where the lid's face prints (on the bed, so it's turned over). None if there's none."""
    lines_ = [t for t in (p.text.strip(), p.text2.strip()) if t] if p.text_on else []
    if not lines_:
        return None
    w, h, gap = s["W"] - 2 * TEXT_EDGE, s["H"] - 2 * TEXT_EDGE, 0.35 * p.text_size
    across, up = SPOTS[p.spot] or (p.across / 100, p.up / 100)
    sizes = [p.text_size, 0.65 * p.text_size]
    rows = [fitted_text(t, w, (h - gap) / 2, z, p.text_depth, p.font, -p.text_depth, 0) for t, z in zip(lines_, sizes)]
    boxes = [t.val().BoundingBox() for t in rows]
    widest, tall = max(b.xlen for b in boxes), sum(b.ylen for b in boxes) + gap * (len(rows) - 1)
    left = -w / 2 + across * (w - widest)                       # of the whole block of text, seen from the front
    top = s["mid"] - h / 2 + up * (h - tall) + tall
    letters = []
    for t, b in zip(rows, boxes):
        t = t.translate((left + across * (widest - b.xlen) - b.xmin, top - b.ymax, 0))
        letters += [v for q in t.vals() for v in q.Solids()]
        top -= b.ylen + gap
    ink = letters[0].fuse(*letters[1:]).clean() if len(letters) > 1 else letters[0]     # (some fonts' letters touch)
    return cq.Workplane("XY").add(ink).rotate((0, 0, 0), (0, 1, 0), 180)


def compound(*parts):
    return cq.Workplane("XY").add(cq.Compound.makeCompound([v for q in parts for v in q.solids().vals()]))


def block(w, d, h, x, y, z):
    """w x d x h, standing at z with its middle at x, y."""
    return cq.Workplane("XY").box(w, d, h, centered=(True, True, False)).translate((x, y, z))


def rounded(w, d, h, x, y, z, r):
    return block(w, d, h, 0, 0, 0).edges("|Z").fillet(max(r, 0.5)).translate((x, y, z))


def tab(x, y, z, angle, reach):
    """A tab pointing along `angle` from (x, y), its top at z, to hold the coil down. Sloped at 45 degrees underneath,
    so it prints without supports, with a rounded tip."""
    t = (cq.Workplane("XZ").polyline([(-1, z), (reach, z), (reach, z - 1.2), (0, z - 1.2 - reach), (-1, z - 1.2 - reach)])
         .close().extrude(4, both=True).edges("|Z and >X").fillet(2))
    return t.rotate((0, 0, 0), (0, 0, 1), angle).translate((x, y, 0))


def guide(p, s, side):
    """A half-round wall for the coil to go round, with three tabs over the coil."""
    cx, r, h = side * p.straight / 2, p.bend, s["tabs"] - p.floor + 0.5

    def half_round(radius, inset):
        c = cq.Workplane("XY").circle(radius).extrude(h)
        return c.intersect(block(radius, 3 * radius, h, side * (inset + radius / 2), 0, 0))

    g = half_round(r, 0).cut(half_round(r - p.wall, p.wall)).translate((cx, 0, p.floor - 0.5))
    reach = min(0.6 * s["band"], 7, h - 3)
    for a in (-60, 0, 60):
        a += 0 if side > 0 else 180
        c, k = math.cos(math.radians(a)), math.sin(math.radians(a))
        g = g.union(tab(cx + r * c, r * k, s["tabs"], a, reach))
    return g


def entry(p, s, x):
    """The cutter for a cable's slot in the bottom wall: open at the top so the cable drops in, and flared at both
    faces so it never bears on an edge."""
    y1, r, z = s["bottom"], s["slot"] / 2, p.floor + TIE
    flare = min(0.8, p.wall / 3)

    def u(at, grow, depth, taper=0):
        w = r + grow
        return (cq.Workplane("XZ", origin=(x, at, 0)).moveTo(-w, s["rim"] + 2).lineTo(-w, z + r)
                .threePointArc((0, z + r - w), (w, z + r)).lineTo(w, s["rim"] + 2).close().extrude(depth, taper=taper))

    # (XZ extrudes toward -Y)
    cut = u(y1 + 1, 0, p.wall + 2)
    inner = u(y1, flare, flare, 45)
    outer = u(0, flare, flare, 45).mirror("XZ").translate((0, y1 - p.wall, 0))
    return cut.union(inner).union(outer)


def knockout(p, s, x):
    """The thin panel that closes a slot, halfway through the wall. Its top edge is free, to take hold of with pliers."""
    r, z = s["slot"] / 2 + 0.2, p.floor + TIE + s["slot"] / 2
    return (cq.Workplane("XZ", origin=(x, s["bottom"] - (p.wall - p.knock) / 2, 0)).moveTo(-r, s["rim"]).lineTo(-r, z)
            .threePointArc((0, z - r), (r, z)).lineTo(r, s["rim"]).close().extrude(p.knock))


def tie_block(p, s, x):
    """A block under the cable, and the tunnel through it for a small cable tie round both."""
    y = s["bottom"] + 6
    return (block(max(8, s["slot"] + 4), 8, TIE + 0.5, x, y, p.floor - 0.5).edges(">Z").chamfer(0.8),
            block(max(8, s["slot"] + 4) + 2, 4.5, 2.4, x, y, p.floor + 0.6))


def on_side(s, q):
    """Something drawn on the bottom edge at x, moved to the right side at y = x."""
    return q.rotate((0, 0, 0), (0, 0, 1), 90).translate((s["half"] + s["bottom"], 0, 0))


def coupler_cuts(p, s):
    """The opening, its two screw holes, and a pocket inside that thins the wall for the coupler's clip."""
    x, z, y = s["x"], s["coupler_z"], s["bottom"]
    out = [block(p.open_w, p.wall + 2, p.open_h, x, y - p.wall / 2, z - p.open_h / 2)]
    for k in (-1, 1):
        out.append(cq.Workplane("XZ", origin=(x + k * SCREWS / 2, y + 1, z)).circle(SCREW_HOLE / 2).extrude(p.wall + 2))
    deep = p.wall - s["panel"]
    if deep > 0.01:
        out.append(block(FLANGE, deep + 1, s["pocket"] - p.floor, x, y - deep / 2 + 0.5, p.floor))
    return out


def coupler_braces(p, s):
    """The wall round the coupler has to be thin, so it's framed: a gusset down to the back on each side and a beam
    across the top, sloped underneath to print without supports."""
    x, y, top, foot = s["x"], s["bottom"], s["tabs"], p.floor - 0.5

    def side_on(pts, x0, x1):
        return cq.Workplane("YZ", origin=(x0, 0, 0)).polyline([(y + a, z) for a, z in pts]).close().extrude(x1 - x0)

    gusset = [(-0.5, foot), (12, foot), (12, p.floor + 2), (BEAM, top), (-0.5, top)]
    left, right = x - FLANGE / 2, x + FLANGE / 2
    return [side_on(gusset, left - p.wall, left), side_on(gusset, right, s["half"] + 0.5),
            side_on([(-0.5, s["pocket"]), (0, s["pocket"]), (BEAM, s["pocket"] + BEAM), (BEAM, top), (-0.5, top)],
                    left - 0.5, right + 0.5)]


def ridge(p, s, side, z, grow):
    """A snap ridge on the lid's lip, or (with grow) the groove for it in the box's wall."""
    x, r = side * (s["half"] - (0 if grow else p.fit)), RIDGE + grow
    length = 0.4 * (s["top"] - s["bottom"]) + 4 * grow
    return (cq.Workplane("XZ", origin=(0, s["mid"] + length / 2, 0))
            .polyline([(x - side * 0.3, z - r - 0.3), (x + side * r, z), (x - side * 0.3, z + r + 0.3)])
            .close().extrude(length))


def clip(p, s, side, y):
    """One of the lid's clips, as the lid prints. The spring is a bridge from post to post, clear of the lid; the
    hook's catching face slopes just enough to print without supports."""
    c, x, z = s["clip"], s["half"] - p.fit, p.lid
    reach, end = c["hook"] + p.fit, z + CLIP_DEEP
    top = z + c["catch"] + 0.5 * reach
    part = block(c["t"], c["span"] + 1, CLIP_DEEP - CLIP_GAP, side * (x - c["t"] / 2), y, z + CLIP_GAP)
    for k in (-1, 1):
        part = part.union(block(3, CLIP_POST, CLIP_DEEP + 0.3, side * (x - 1.5), y + k * (c["span"] + CLIP_POST) / 2, z - 0.3))
    pts = [(x - 0.5, z + c["catch"]), (x, z + c["catch"]), (x + reach, top), (x + reach, top + 0.5), (x, end), (x - 0.5, end)]
    hook = (cq.Workplane("XZ", origin=(0, y + CLIP_W / 2, 0)).polyline([(side * a, b) for a, b in pts])
            .close().extrude(CLIP_W))
    return part.union(hook)


def clip_window(p, s, side, y):
    """The hole in the box's side wall that a clip's hook springs into, and is pressed back through."""
    c = s["clip"]
    top, low = s["rim"] - c["catch"] - 0.5 * p.fit + 0.15, s["rim"] - CLIP_DEEP - 0.4
    return block(p.wall + 2, CLIP_W + 1, top - low, side * (s["half"] + p.wall / 2 + 0.95), y, low)


def box_part(p, s):
    w, mid = p.wall, s["mid"]
    body = rounded(s["W"], s["H"], s["rim"], 0, mid, 0, CORNER).faces("<Z").edges().chamfer(nozzle().bevel)
    body = body.cut(rounded(2 * s["half"], s["top"] - s["bottom"], s["rim"], 0, mid, p.floor, CORNER - w))
    for side in (-1, 1):
        body = body.union(guide(p, s, side))
        z = s["rim"] - CLIP_DEEP - 0.5 if p.clips else s["tabs"]        # under the clips
        body = body.union(tab(side * s["half"], 0, z, 180 if side > 0 else 0, 6))
        body = body.union(tab(side * p.straight / 2, s["top"], s["tabs"], -90, min(6, 0.6 * s["band"])))

    # mounting screws, in raised pads that take the countersink
    hole, head = p.screw + 0.5, 2 * p.screw + 1
    up, cone = p.floor + 2, (head - hole) / 2
    cutter = (cq.Workplane("XZ").polyline([(0, -1), (hole / 2, -1), (hole / 2, up - cone), (head / 2, up),
                                           (head / 2, up + 1), (0, up + 1)]).close().revolve(360, (0, 0, 0), (0, 1, 0)))
    pad = cq.Workplane("XY").circle(head / 2 + 2).extrude(2.5)
    pads, holes = [], []
    for x, y, go in screw_spots(p):
        a, b = pad, cutter
        if go > 0.5:            # a slot, countersunk all along
            a = pad.union(pad.translate((0, -go, 0))).union(block(head + 4, go, 2.5, 0, -go / 2, 0))
            b = cutter.union(cutter.translate((0, -go, 0))).union(
                cq.Workplane("XZ").polyline([(-hole / 2, -1), (hole / 2, -1), (hole / 2, up - cone), (head / 2, up),
                                             (head / 2, up + 1), (-head / 2, up + 1), (-head / 2, up), (-hole / 2, up - cone)])
                .close().extrude(go))
        turn = 180 if y < 0 else 0 if y > 0 else -90 if x > 0 else 90           # in toward the middle
        pads.append(a.rotate((0, 0, 0), (0, 0, 1), turn).translate((x, y, p.floor - 0.5)))
        holes.append(b.rotate((0, 0, 0), (0, 0, 1), turn).translate((x, y, 0)))
    for q in pads:
        body = body.union(q)

    tunnels, slots, panels = [], [], []
    for side, at in ways_in(p, s):
        put = (lambda q: on_side(s, q)) if side else (lambda q: q)
        x = s["half"] - 10 if side else math.inf
        if math.hypot(x - p.straight / 2, abs(at) - s["slot"] / 2 - 2) > s["out"]:       # there's room beside the coil
            tie, tunnel = tie_block(p, s, at)
            body = body.union(put(tie))
            tunnels.append(put(tunnel))
        slots.append(put(entry(p, s, at)))
        if p.knock:
            panels.append(put(knockout(p, s, at)))
    # (cut after everything's added: the corner's two tie blocks run together, and the guides meet some of the pads)
    for q in holes + tunnels + slots:
        body = body.cut(q)
    for q in panels:
        body = body.union(q)
    if p.exit == COUPLER:
        for b in coupler_braces(p, s):
            body = body.union(b)
        for c in coupler_cuts(p, s):
            body = body.cut(c)
    for side in (-1, 1):
        if not p.clips:
            body = body.cut(ridge(p, s, side, s["rim"] - LIP / 2, 0.1))
        for y in s["clip"]["ys"] if p.clips else ():
            body = body.cut(clip_window(p, s, side, y))
    # a notch in the top edge, to pry the lid off with a fingernail or a coin
    return body.cut(block(16, 2, 3, 0, s["top"] + w, s["rim"] - 1.4))


def lid_part(p, s):
    """The lid as it prints: its face on the bed, the lip up. Turned over, left and right swap."""
    body = rounded(s["W"], s["H"], p.lid, 0, s["mid"], 0, CORNER).faces("<Z").edges().chamfer(min(nozzle().bevel, p.lid / 2))
    a, b, r = 2 * (s["half"] - p.fit), s["top"] - s["bottom"] - 2 * p.fit, max(CORNER - p.wall, 0.5) - p.fit
    t = max(3, round(1.3 / nozzle().line)) * nozzle().line
    lip = rounded(a, b, LIP, 0, s["mid"], p.lid - 0.3, r).cut(
        rounded(a - 2 * t, b - 2 * t, LIP + 1, 0, s["mid"], p.lid - 0.5, r - t))
    body = body.union(lip)
    for side in (-1, 1):
        if not p.clips:
            body = body.union(ridge(p, s, side, p.lid + LIP / 2, 0))
        for y in s["clip"]["ys"] if p.clips else ():            # in place of that length of lip
            body = body.cut(block(2 * t + 3, s["clip"]["span"] + 1, LIP + 1, side * s["half"], y, p.lid)).union(clip(p, s, side, y))
    for x in [at for side, at in ways_in(p, s) if not side]:       # room for the cables, whichever way round it goes on
        for at, y in ((-x, s["bottom"]), (x, s["top"])):
            body = body.cut(block(s["slot"] + 4, 2 * t + 3, LIP + 1, at, y, p.lid))
    return body


def coupler_test(p, s):
    """The corner of the box with the coupler in it, braces and all, up to where the lid starts."""
    x0, x1 = s["x"] - FLANGE / 2 - p.wall, s["half"] + p.wall
    part = box_part(p, s).intersect(block(x1 - x0, 14 + p.wall, s["tabs"], (x0 + x1) / 2, s["bottom"] + 7 - p.wall / 2, 0))
    return cq.Workplane("XY").add(max(part.solids().vals(), key=lambda v: v.Volume())).translate((-s["x"], -s["bottom"], 0))
