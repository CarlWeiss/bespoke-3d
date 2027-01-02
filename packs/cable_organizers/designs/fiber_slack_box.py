"""Fiber slack box: a shallow wall box that coils up spare fiber round two half-round guides.

The box is drawn as it prints and as it hangs: its back on the bed (z = 0), Y up the wall. The cable comes and
goes along the bottom edge or up the right side (or, with a coupler, any side), in a straight line to or from the coil,
through knockouts. The lid goes on either way round, so its text can be upright with the box either way up."""
import math
from types import SimpleNamespace

import cadquery as cq

from _label_make import FONTS, ONE_LAYER, fitted_text
from bespoke3d import Load, Param, Study, design, faces_in_box, layers, lines, nozzle
from bespoke3d.pieces import Piece

PLAIN, COUPLER = EXITS = ["Plain cable exit", "Coupler"]
BOTH, BOX, LID, TEST, KNOCK_TEST = PARTS = ["Box and lid", "Box", "Lid", "Coupler test", "Knockout test"]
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
TIE_HOLE, TIE_GAP = 4.5, 2.2      # the U-shaped hole for a cable tie: its width (for ties up to 3.6 mm) and height
TIE_DEEP = 3.5        # and how far the middle of it dips under the cable
SLOT = 8              # how far a mounting screw can move along its slot
# A flanged SC simplex coupler; a duplex LC one has the same footprint. Datasheets give a 13-13.3 x 9.5-9.6 mm
# opening, 2.4 mm screw holes 18 mm apart and a panel of at most 1.7 mm (TE, L-com, AFL).
PANEL, SCREWS, SCREW_HOLE, FLANGE = 1.7, 18, 2.4, 26
# where the coupler can go: in line with one of the coil's four sides, at either end of it, as its plug needs a long
# straight run. (wall, which end of that wall: -1 for its left or lower one)
PLACES = {"Bottom, right": ("bottom", 1), "Bottom, left": ("bottom", -1), "Right side, lower": ("right", -1),
          "Right side, upper": ("right", 1), "Top, right": ("top", 1), "Top, left": ("top", -1),
          "Left side, upper": ("left", 1), "Left side, lower": ("left", -1)}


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
    side, below, above = max(6, slot / 2 + 4), 10, 4        # from the coil to the walls
    wall, end = PLACES[p.coupler_at]
    if p.exit == COUPLER:
        along = FLANGE / 2 + CORNER - p.wall                # to the corner: the flange sits flat on the outside
        ahead = p.plug + 10 - out                           # straight room for the plug, its boot and the tie-down
        across = wall in ("left", "right")
        side = max(side, ahead if across else along)
        if (end < 0) if across else wall == "bottom":
            below = max(below, along if across else ahead)
        else:
            above = max(above, along if across else ahead)
    s.update(loop=loop, turns=turns, band=band, out=out, slot=slot, x=p.straight / 2 + out,
             half=p.straight / 2 + out + side, top=out + above, bottom=-(out + below))
    s["W"], s["H"] = 2 * (s["half"] + p.wall), s["top"] - s["bottom"] + 2 * p.wall
    s["rim"] = p.floor + p.inside
    s["mid"] = (s["top"] + s["bottom"]) / 2
    s["tabs"] = s["rim"] - LIP - 0.5
    # the coupler's braces stay under the lid's lip, or under its clips where they're on the same wall
    s["brace"] = s["rim"] - brace_room(p)
    s["clip"] = clip_size(p, s)
    s["panel"] = min(p.wall, math.floor(PANEL / nozzle().line + 1e-6) * nozzle().line)
    s["coupler_z"] = p.floor + 2 + 7                        # the flange clears the wall behind
    s["pocket"] = s["coupler_z"] + p.open_h / 2 + 1.5       # top of the thin part round the coupler; the brace is above
    return s


def brace_room(p):
    return 0.5 + (CLIP_DEEP if p.clips and PLACES[p.coupler_at][0] in ("left", "right") else LIP)


def corner(p):
    """The box's corner the coupler is by, as (-1 or 1, -1 or 1)."""
    wall, end = PLACES[p.coupler_at]
    return {"bottom": (end, -1), "top": (end, 1), "right": (1, end), "left": (-1, end)}[wall]


def place(p, s, q):
    """Something drawn for a coupler at the origin, in a wall along X with the outside toward -Y and the box's nearest
    corner toward +X, moved to where the coupler goes. Also takes a point or a direction (x, y, z)."""
    wall, end = PLACES[p.coupler_at]
    turn, flip, x, y = {"bottom": (0, end < 0, end * s["x"], s["bottom"]), "right": (90, end < 0, s["half"], end * s["out"]),
                        "top": (180, end > 0, end * s["x"], s["top"]), "left": (270, end > 0, -s["half"], end * s["out"])}[wall]
    if isinstance(q, tuple):
        c, k = round(math.cos(math.radians(turn))), round(math.sin(math.radians(turn)))
        a, b = -q[0] if flip else q[0], q[1]
        return c * a - k * b + x, k * a + c * b + y, q[2]
    return (q.mirror("YZ") if flip else q).rotate((0, 0, 0), (0, 0, 1), turn).translate((x, y, 0))


def by_origin(p, s):
    """The sizes the coupler's parts are drawn with, before `place`."""
    wall, end = PLACES[p.coupler_at]
    gap = s["half"] - s["x"] if wall in ("top", "bottom") else (s["top"] if end > 0 else -s["bottom"]) - s["out"]
    return {**s, "x": 0, "bottom": 0, "half": gap}


def places(p):
    """For the viewer: the spots the coupler can be put at by clicking."""
    if p.part not in (BOTH, BOX):
        return None
    out = []
    for name in PLACES:
        q = SimpleNamespace(**{**vars(p), "coupler_at": name})
        s = {**size(p), "coupler_z": p.floor + 9}
        a, b = place(q, s, (0, -p.wall, s["coupler_z"])), place(q, s, (0, -p.wall - 1, s["coupler_z"]))
        out.append({"label": name, "at": [round(v, 2) for v in a], "normal": [round(v - u) for u, v in zip(a, b)],
                    "set": {"exit": COUPLER, "coupler_at": name}, "on": p.exit == COUPLER and p.coupler_at == name})
    return {"what": "coupler", "spots": out, "remove": {"exit": PLAIN}}


def clip_size(p, s):
    """The lid's locking clips. Each is a spring lying along the side wall, held at both ends by posts, with a hook in
    the middle that snaps into a window in the wall. It bends along the layers, not across them, so it doesn't split.
    Two a side where there's room, or one."""
    t = max(2, round(1.3 / nozzle().line)) * nozzle().line
    inset = 13 if p.exit == COUPLER and PLACES[p.coupler_at][0] in ("top", "bottom") else 4                  # clear of the coupler's braces; the same at both ends, so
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
    """(wall, how far along it: x or y) of each knockout: two along the bottom and two up the right side. A box with a
    coupler has them on all four walls, less the two in the coupler's corner. A cable through the side passes under the
    lid's clips, so a shallow box has none there."""
    ways = [(wall, x) for wall in ("bottom", "top") for x in (-s["x"], s["x"])]
    if p.inside >= side_needs(p, s):
        up = min(s["out"], s["top"] + p.wall - CORNER - s["slot"] / 2 - 0.8,          # clear of the rounded corner,
                 s["top"] - tie_reach(s) - TIE_GAP / 2 - 0.4)                            # with room for a tie by the wall
        ways += [(wall, y) for wall in ("right", "left") for y in (-s["out"], up)]
    if p.exit == PLAIN:
        return [(wall, at) for wall, at in ways if wall in ("bottom", "right")]
    return [(wall, at) for wall, at in ways if way_corner(wall, at) != corner(p)]


def way_corner(wall, at):
    """The box's corner a knockout is by, as `corner`."""
    end = 1 if at > 0 else -1
    return {"bottom": (end, -1), "top": (end, 1), "right": (1, end), "left": (-1, end)}[wall]


def way_name(wall, at):
    if wall in ("bottom", "top"):
        return f"{wall} {'right' if at > 0 else 'left'}"
    return f"{'upper' if at > 0 else 'lower'} {wall} side"


def feeds(p, s):
    """Names of the knockouts to bring the cable in by for the coupler: those that go round the coil the same way."""
    wall, end = PLACES[p.coupler_at]
    clockwise = (end > 0) == (wall in ("bottom", "right"))
    return [way_name(wall, at) for wall, at in ways_in(p, s) if ((at < 0) == (wall in ("bottom", "right"))) == clockwise]


def tie_reach(s):
    """From the cable to the middle of each end of the hole for its tie."""
    return max(4, s["slot"] / 2 + 1.9)


def tie_spots(p, s):
    """(wall, how far along, how far in from the wall) of the block to tie each cable down to. The two in a corner are kept
    apart, so their holes don't meet; one with no room beside the coil is left out."""
    spots, holes = [], []
    long, wide = tie_reach(s) + TIE_GAP / 2, TIE_HOLE / 2           # half the hole's size, across the cable and along it
    for wall, at in ways_in(p, s):
        up = wall in ("bottom", "top")
        face = abs(s[wall]) if up else s["half"]
        for deep in range(6, 60):
            along, off = abs(at) - tie_reach(s) - 2.2, face - deep - 4          # the block's corner nearest the coil
            a, b = (along, off) if up else (off, along)
            if off < 0 or math.hypot(max(a - p.straight / 2, 0), max(b, 0)) < s["out"]:
                break
            q = (face - deep) * (1 if wall in ("top", "right") else -1)
            hole = (at, q, long, wide) if up else (q, at, wide, long)
            if all(abs(hole[0] - h[0]) >= hole[2] + h[2] + 1.2 or abs(hole[1] - h[1]) >= hole[3] + h[3] + 1.2 for h in holes):
                spots.append((wall, at, deep))
                holes.append(hole)
                break
    return spots


def side_needs(p, s):
    return TIE + s["slot"] + (CLIP_DEEP if p.clips else LIP) + 0.5


def adjust(p):
    notes = []
    if p.part == KNOCK_TEST:
        return ["Knockouts " + ", ".join(f"{k:g}" for k in knock_sizes()) + " mm thick, as marked. Cut each one out, then set "
                "Knockout thickness (Advanced) to the one you like"]
    if p.exit == COUPLER:
        need = math.ceil(9 + p.open_h / 2 + 1.5 + BEAM + 1 + brace_room(p))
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
    if p.exit == COUPLER:
        *some, last = feeds(p, s)
        by = f"{', '.join(some)} or {last}" if some else last
        notes.append(f"Bring the cable in by the {by} knockout, to go round the coil the right way "
                     "for the coupler")
    tied = {(wall, at) for wall, at, _ in tie_spots(p, s)}
    loose = [way_name(wall, at) for wall, at in ways_in(p, s) if (wall, at) not in tied]
    if loose:
        notes.append(f"No room in a box this small to tie the cable down at: {', '.join(loose)}")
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
    if p.part == BOX and PLACES[p.coupler_at][0] != "bottom":
        raise ValueError("Set Part to Coupler test for this: the wall is the same wherever the coupler goes")
    x, y = (0, 0) if p.part == TEST else place(p, s, (0, 0, 0))[:2]
    y -= p.wall - s["panel"]
    return faces_in_box((x - 6, y - 0.1, p.floor), (x + 6, y + 0.1, s["rim"]), normal=(0, 1, 0))(shape)


@design(
    title="Fiber slack box",
    description="Wall box that stores spare fiber (or any thin cable) in loose coils, never tighter than the bend "
                "radius you set. It sizes itself from the cable and how much you have. The cable ties down inside. "
                "Thin knockouts along the bottom and up the right side let it in and out: cut out the ones you need with "
                "a utility knife. It can also end at an SC / duplex LC coupler, with knockouts on all four sides. Two screws in slots, up and down or side to side to suit "
                "the stud. The lid goes on either way round, to keep its text upright, and locks on "
                "with spring clips: to open it, press each one in through its window in the side. "
                "No supports needed. Indoor use: it isn't sealed.",
    adjust=adjust,
    spots=places,
    pieces=lambda p: pieces(p),
    # Classic walls print a one-line knockout as a line of its own that only touches the wall at each end, which leaves a
    # gap. Arachne bends the wall's own line in to meet it.
    slicer=lambda p: {"wall_generator": "arachne"} if p.part == KNOCK_TEST or p.knock and p.part in (BOTH, BOX) else {},
    study=Study(
        name="Tug on the patch cord", fixed=["<Z"], loads=[Load("Coupler pulled outward", coupler_wall, (0, -1, 0))],
        default_kg=5,
        note="Back held against the wall; the patch cord tugged straight out of the coupler.",
        mesh_size=lambda p: 1.2 if p.part == TEST else 2.5,
    ),
    params=[
        Param("exit", "Exit", PLAIN, kind="choice", options=EXITS, unit="", easy=True,
              help="Coupler: an opening for a flanged SC simplex or duplex LC coupler (they're the same size), held by "
                   "its clip or two M2 screws. The cable's own plug goes in from inside the box, with a "
                   "tie-down just before it."),
        Param("coupler_at", "Coupler position", "Bottom, right", kind="choice", options=list(PLACES), unit="",
              needs=f"exit={COUPLER}", easy=True,
              help="Or press Move coupler by the model, and click where it goes. As you look at the box on the wall."),
        Param("part", "Part to show and print", BOTH, kind="choice", options=PARTS, unit="", easy=True,
              help="Coupler test: just the bit of wall round the coupler, to check yours fits before printing the box. "
                   "Knockout test: a short piece of wall with knockouts of each thickness, to try cutting out."),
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
              lines(lambda z: max(1, round(1.26 / z.line))), lambda z: z.line, advanced=True,
              help="Cut out the ones you need with a utility knife. Thinner cuts more easily. 0 leaves every entry open."),
        Param("straight", "Straight between the guides", 30, 20, 100, 1, advanced=True,
              help="Longer loops, so fewer of them, in a wider box."),
        Param("plug", "Straight room for the plug", 65, 45, 100, 1, needs=f"exit={COUPLER}", advanced=True,
              help="From the coupler's wall to the tie-down on the cable: half the coupler, the plug and its boot."),
        Param("open_w", "Coupler opening width", 13.3, 12, 15, 0.1, needs=f"exit={COUPLER}", advanced=True),
        Param("open_h", "Coupler opening height", 9.7, 9, 11, 0.1, needs=f"exit={COUPLER}", advanced=True),
        Param("wall", lambda z: f"Wall thickness ({z.line:g} per line)", lines(lambda z: round(2.9 / z.line)),
              lines(lambda z: math.ceil(1.7 / z.line)), lines(lambda z: round(4 / z.line)), lambda z: z.line, advanced=True),
        Param("floor", "Back thickness", layers(3.2), layers(1.6), layers(5), lambda z: z.layer, advanced=True),
        Param("lid", "Lid thickness", layers(2.4), layers(1.2), layers(4), lambda z: z.layer, advanced=True),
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
    if p.part == KNOCK_TEST:
        return [Piece("Knockout test", knock_test(p, s))]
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
    """The thin panel that closes a slot, halfway through the wall. Its top edge is free, so it cuts out down both sides."""
    r, z = s["slot"] / 2 + 0.2, p.floor + TIE + s["slot"] / 2
    return (cq.Workplane("XZ", origin=(x, s["bottom"] - (p.wall - p.knock) / 2, 0)).moveTo(-r, s["rim"]).lineTo(-r, z)
            .threePointArc((0, z - r), (r, z)).lineTo(r, s["rim"]).close().extrude(p.knock))


def tie_block(p, s, x, deep):
    """A block under the cable, and the U-shaped hole for a cable tie round both. The tie goes in from above on one side of
    the cable and comes back up on the other, so there's no need to reach in from the side."""
    y, reach, top = s["bottom"] + deep, tie_reach(s), p.floor + TIE
    r = (reach ** 2 + TIE_DEEP ** 2) / (2 * TIE_DEEP)
    ring = (cq.Workplane("XZ", origin=(x, y + TIE_HOLE / 2, top - TIE_DEEP + r)).circle(r + TIE_GAP / 2)
            .circle(r - TIE_GAP / 2).extrude(TIE_HOLE))
    return (block(2 * reach + 4.4, 8, TIE + 0.5, x, y, p.floor - 0.5),
            ring.intersect(block(40, 8, TIE + 0.4, x, y, p.floor)))


def on_wall(s, wall, q):
    """Something drawn on the bottom edge at x, moved to another wall: at the same x on the top, or at y = x on a side."""
    if wall == "bottom":
        return q
    if wall == "top":
        return q.mirror("XZ").translate((0, s["top"] + s["bottom"], 0))
    q = q.rotate((0, 0, 0), (0, 0, 1), 90).translate((s["half"] + s["bottom"], 0, 0))
    return q if wall == "right" else q.mirror("YZ")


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
    x, y, top, foot = s["x"], s["bottom"], s["brace"], p.floor - 0.5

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


def plug_tie(p, s):
    """A post beside the cable, just before its plug in the coupler, so nothing in the coil can pull on the plug. A cable
    tie goes under the cable, through the post, up behind it and back over the notch in its top. Beside the cable, not
    under it, it's clear of the coil."""
    r, z = p.cable / 2, s["coupler_z"]
    x, y, top = s["x"] + r + 0.2, s["bottom"] + p.plug + 5.5, z + r + 1.5
    post = block(5, 9, top - p.floor + 0.5, x + 2.5, y, p.floor - 0.5).edges("|Z").fillet(0.8)
    return post.cut(block(7, 4.5, 2.4, x + 2.5, y, z - r - 3)).cut(block(7, 4.5, 3, x + 2.5, y, top - 1.5))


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
    for wall, at, deep in tie_spots(p, s):
        tie, tunnel = tie_block(p, s, at, deep)
        body = body.union(on_wall(s, wall, tie))
        tunnels.append(on_wall(s, wall, tunnel))
    for wall, at in ways_in(p, s):
        put = lambda q: on_wall(s, wall, q)
        slots.append(put(entry(p, s, at)))
        if p.knock:
            panels.append(put(knockout(p, s, at)))
    # (cut after everything's added: a corner's two tie blocks can touch, and the guides meet some of the pads)
    for q in holes + tunnels + slots:
        body = body.cut(q)
    for q in panels:
        body = body.union(q)
    if p.exit == COUPLER:
        o = by_origin(p, s)
        for b in [*coupler_braces(p, o), plug_tie(p, o)]:
            body = body.union(place(p, s, b))
        for c in coupler_cuts(p, o):
            body = body.cut(place(p, s, c))
    for side in (-1, 1):
        if not p.clips:
            body = body.cut(ridge(p, s, side, s["rim"] - LIP / 2, 0.1))
        for y in s["clip"]["ys"] if p.clips else ():
            body = body.cut(clip_window(p, s, side, y))
    # a notch in the top edge, to pry the lid off with a fingernail or a coin
    return body.cut(block(16, 2, 3, 0, s["top"] + w, s["rim"] - 1.4))


def lid_ribs(p, s, t):
    """A grid of ribs under the lid, no deeper than its lip, so they're clear of the coil; and clear of the clips'
    springs and the gaps for the cables."""
    deep, y0, y1 = LIP - 0.5, s["bottom"] + 1, s["top"] - 1
    inner = s["x"] - s["slot"] / 2 - 4                              # between the cables
    wide = s["half"] - 6 if p.inside - LIP >= TIE + s["slot"] else inner        # or over them, where it's deep enough
    out = []
    n = max(2, round(2 * inner / 35) + 1)
    for i in range(n):
        out.append(block(t, y1 - y0, deep + 0.3, -inner + 2 * inner * i / (n - 1), s["mid"], p.lid - 0.3))
    n = max(1, round((y1 - y0) / 35) - 1)
    for i in range(n):
        out.append(block(2 * wide, t, deep + 0.3, 0, y0 + (y1 - y0) * (i + 1) / (n + 1), p.lid - 0.3))
    return out


def lid_part(p, s):
    """The lid as it prints: its face on the bed, the lip up. Turned over, left and right swap."""
    body = rounded(s["W"], s["H"], p.lid, 0, s["mid"], 0, CORNER).faces("<Z").edges().chamfer(min(nozzle().bevel, p.lid / 2))
    a, b, r = 2 * (s["half"] - p.fit), s["top"] - s["bottom"] - 2 * p.fit, max(CORNER - p.wall, 0.5) - p.fit
    t = max(3, round(1.3 / nozzle().line)) * nozzle().line
    lip = rounded(a, b, LIP, 0, s["mid"], p.lid - 0.3, r).cut(
        rounded(a - 2 * t, b - 2 * t, LIP + 1, 0, s["mid"], p.lid - 0.5, r - t))
    body = body.union(lip)
    for q in lid_ribs(p, s, t):
        body = body.union(q)
    for side in (-1, 1):
        if not p.clips:
            body = body.union(ridge(p, s, side, p.lid + LIP / 2, 0))
        for y in s["clip"]["ys"] if p.clips else ():            # in place of that length of lip
            body = body.cut(block(2 * t + 3, s["clip"]["span"] + 1, LIP + 1, side * s["half"], y, p.lid)).union(clip(p, s, side, y))
    # room for the cables, whichever way round it goes on
    for x, y in {(k * at, s[edge]) for wall, at in ways_in(p, s) if wall in ("bottom", "top")
                 for k, edge in ((-1, wall), (1, "top" if wall == "bottom" else "bottom"))}:
        body = body.cut(block(s["slot"] + 4, 2 * t + 3, LIP + 1, x, y, p.lid))
    return body


def coupler_test(p, s):
    """The corner of the box with the coupler in it, braces and all, up to where the lid starts."""
    p = SimpleNamespace(**{**vars(p), "coupler_at": "Bottom, right"})
    s = size(p)
    x0, x1 = s["x"] - FLANGE / 2 - p.wall, s["half"] + p.wall
    part = box_part(p, s).intersect(block(x1 - x0, 14 + p.wall, s["tabs"], (x0 + x1) / 2, s["bottom"] + 7 - p.wall / 2, 0))
    return cq.Workplane("XY").add(max(part.solids().vals(), key=lambda v: v.Volume())).translate((-s["x"], -s["bottom"], 0))


def knock_sizes():
    """The thicknesses on the knockout test, in whole lines: about 0.4, 0.8 and 1.3 mm."""
    line = nozzle().line
    return sorted({round(max(1, round(mm / line)) * line, 2) for mm in (0.42, 0.84, 1.26)})


def knock_test(p, s):
    """A short piece of the box's wall, full height and on some of its back, with a knockout of each thickness, thinnest on
    the left and each marked with its size."""
    sizes, pitch, deep = knock_sizes(), max(s["slot"] + 10, 16), 16
    s = {**s, "bottom": 0}
    wide = pitch * len(sizes)
    body = block(wide, deep + p.wall, p.floor, 0, (deep - p.wall) / 2, 0).union(block(wide, p.wall, s["rim"], 0, -p.wall / 2, 0))
    body = body.faces("<Z").edges().chamfer(nozzle().bevel)
    spots = [(pitch * (i - (len(sizes) - 1) / 2), k) for i, k in enumerate(sizes)]
    for x, k in spots:
        mark = fitted_text(f"{k:g}", pitch - 3, 6, 6, 1.6, FONTS[0], p.floor - 0.6, deep / 2)
        body = body.cut(entry(p, s, x)).cut(mark.translate((x, 0, 0)))
    for x, k in spots:
        body = body.union(knockout(SimpleNamespace(**{**vars(p), "knock": k}), s, x))
    return body
