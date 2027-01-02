"""Cable ring: a telco D-ring, screwed to a wall, backboard or rack to carry a bundle of cables."""
import math

from _wall_loop import Path, peg_y, screw_hole, screw_y, wall_part
from bespoke3d import Load, Param, Study, design, faces_in_box, lines

CLOSED, OPEN, HOOK = STYLES = ["Closed D", "Open D", "J-hook"]
TWO, ONE = SCREWS = ["Two", "One"]
LEAN_MAX, MOUTH_MIN = 60, 5       # the J-hook's front leans in by up to this angle, and leaves at least this opening (mm)
RINGS = f"style={CLOSED} | style={OPEN}"


def inside_height(p):
    return p.lip if p.style == HOOK else p.height


def ends(p):
    """The lowest and highest the ring reaches on its back plate."""
    high = inside_height(p) / 2
    return -high - p.thickness, high if p.style == HOOK else high + p.thickness


def leaning(p, r, angle):
    """How far in toward the wall the J-hook's tip comes when its front leans by `angle`, still reaching the lip's height
    with a corner of radius r, and the length of the straight part above the corner."""
    mid, rise, a = r + p.thickness / 2, p.lip - p.thickness / 2 - r, math.radians(angle)
    straight = (rise - mid * math.sin(a)) / math.cos(a)
    return mid * (1 - math.cos(a)) + straight * math.sin(a), straight


def steepest(p, r):
    """The furthest the front can lean before there's no straight part left."""
    mid, rise = r + p.thickness / 2, p.lip - p.thickness / 2 - r
    return LEAN_MAX if rise >= mid else min(LEAN_MAX, math.degrees(math.asin(max(rise, 0) / mid)))


def lean_angle(p):
    """The angle that brings the tip in by p.lean."""
    lo, hi = 0.0, steepest(p, p.corner)
    for _ in range(40):
        a = (lo + hi) / 2
        lo, hi = (a, hi) if leaning(p, p.corner, a)[0] < p.lean else (lo, a)
    return hi


def ring_path(p):
    """The middle of a ring's band: out along the bottom, up the front and back along the top."""
    t, high, r = p.thickness, p.height / 2, p.corner
    arm = p.plate / 2 + p.depth - r                     # the arms start inside the plate
    return (Path((p.plate / 2, -high - t / 2)).line(arm).turn(r + t / 2, 90).line(p.height - 2 * r)
            .turn(r + t / 2, 90).line(arm))


def opening(p):
    """The Open D's two bands, and how far the front one's tip is in from where it is to start with. The opening starts in
    the middle of the upper front corner, and moves back along the top as the tip is brought in by p.lean. Once the top
    band would be shorter than a stub it's left out (None), and the opening is from the tip to the back plate."""
    t, high, path = p.thickness, p.height / 2, ring_path(p)
    start = path.length - (p.plate / 2 + p.depth - p.corner) - (p.corner + t / 2) * math.pi / 4
    lower, upper = path.split(start, p.gap + t)
    room = lambda top: top.at(0)[0] >= p.plate + p.fillet + t
    if lower.at(lower.length)[1] < -high + p.height / 3 or not room(upper):
        raise ValueError("The opening is too big for this ring: make it smaller, the ring bigger, or use a J-hook")
    tip = lambda front: front.at(front.length)[0]
    first, lo, hi = tip(lower), start, path.length - (p.gap + t) / 2 - 0.1
    for _ in range(40 if p.lean else 0):
        mid = (lo + hi) / 2
        try:
            a, b = path.split(mid, p.gap + t)
            fits = room(b) and first - tip(a) <= p.lean
        except ValueError:
            fits = False
        if fits:
            lo, lower, upper = mid, a, b
        else:
            hi = mid
    if p.lean <= first - tip(lower) + 0.01:
        return lower, upper, first - tip(lower)
    want = max(first - p.lean, p.plate + p.gap + t / 2)
    if want > tip(lower):
        return lower, upper, first - tip(lower)
    lo, hi = lower.length, path.length
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if path.at(mid)[0] > want else (lo, mid)
    return path.cut(0, lo), None, first - want


def adjust(p):
    """Rounds the front corners as far as they'll go."""
    notes = []
    p.soften = min(p.soften, p.fillet)                  # a bevel wider than the fillet can break the corner it runs round
    room = p.depth - p.fillet - 6                       # leaves a flat for the cables to lie on
    room = min(room, p.lip - p.thickness / 2 if p.style == HOOK else p.height / 2)
    before, p.corner = p.corner, min(p.corner, round(max(room, 1), 2))
    if p.style == HOOK and p.lean:
        # a smaller corner leaves more of the front to lean
        most = lambda r: leaning(p, r, steepest(p, r))[0]
        least = min(3, p.corner)
        p.lean = math.floor(10 * max(0, min(p.lean, p.depth - MOUTH_MIN, most(least)))) / 10
        while p.corner > least and most(p.corner) < p.lean:
            p.corner = round(max(p.corner - 0.25, least), 2)
        notes.append(f"Opening at the top: {p.depth - p.lean:g} mm")
    if p.style == OPEN and p.lean:
        try:
            p.lean = math.floor(10 * opening(p)[2] + 0.1) / 10
            front, top, _ = opening(p)
        except ValueError:                              # (said when it's built)
            return notes
        far = f"{front.at(front.length)[0] - p.thickness / 2 - p.plate:.1f} mm"
        notes.append(f"The front's tip is {far} from the back plate" if top else
                     f"The front's tip comes right over, in place of the stub at the top: the opening is {far}, from it to the back plate")
    if p.corner < before:
        notes.append(f"Front corners reduced to {p.corner:g} mm to fit")
    return notes


def held(shape, p):
    """Where the wall holds it: the whole back with two screws; with one, only the screw's countersink and the peg, if any."""
    high = ends(p)[1]
    if p.screws == TWO:
        return faces_in_box((-0.1, -1e3, -1), (0.1, 1e3, p.width + 1), normal=(-1, 0, 0))(shape)
    y, r, z = screw_y(high, p.screw, p.fillet), screw_hole(p.screw)[1] / 2 + 0.1, p.width / 2
    return (faces_in_box((-0.1, y - r, z - r), (p.plate - 0.1, y + r, z + r))(shape)
            + faces_in_box((-50, -1e3, -1), (-0.05, 1e3, p.width + 1))(shape))


def cradle(shape, p):
    """The flat top of the lower arm, where the cables lie."""
    y = -inside_height(p) / 2
    return faces_in_box((p.plate, y - 0.1, 0), (p.plate + p.depth, y + 0.1, p.width), normal=(0, 1, 0))(shape)


@design(
    title="Cable ring",
    description="Telco D-ring for running cables along a wall, backboard or rack. Closed, open at the top front so "
                "cables drop in, or a J-hook, whose tip can lean in to keep cables in. Two countersunk screws, one above and one below, or "
                "just the one above, with a small point on the back that bites into drywall so it can't turn. "
                "Shown on its side, the way it prints: strongest like that, and no supports.",
    adjust=adjust,
    params=[
        Param("style", "Style", CLOSED, kind="choice", options=STYLES, unit="", easy=True,
              help="Closed D: cables are threaded through and can't get out. Open D: an opening at the top front, to "
                   "add or remove cables at any time. J-hook: open above, quickest to load."),
        Param("gap", "Opening", 14, 5, 50, 1, needs=f"style={OPEN}", easy=True,
              help="Clear space for a cable to pass. A bit more than your thickest cable or its plug."),
        Param("lip", "Front lip height", 35, 10, 120, 1, needs=f"style={HOOK}", easy=True,
              help="From where the cables lie to the top of the hook."),
        Param("lean", "Bring the tip in toward the wall", 0, 0, 100, 1, needs=f"style={HOOK} | style={OPEN}", easy=True,
              help="So cables can't slip out as easily. J-hook: leans the front in at the top; 0 is straight up, and there's "
                   "always an opening of at least 5 mm. Open D: moves the opening back along the top; 0 is at the front "
                   "corner, and all the way brings the tip right over to the back plate."),
        Param("height", "Inside height", 85, 25, 200, 1, needs=RINGS, easy=True),
        Param("depth", "Inside depth (out from the wall)", 66, 20, 150, 1, easy=True),
        Param("width", "Width", 16, 10, 50, 1, easy=True,
              help="Along the cables. Wider is stronger and easier on them."),
        Param("corner", "Front corner radius", 40, 3, 100, 1, help="Bigger looks more like a D."),
        Param("thickness", "Ring thickness", lines(lambda z: round(5 / z.line)), lines(lambda z: round(3 / z.line)),
              lines(lambda z: round(12 / z.line)), lambda z: z.line, easy=True,
              help="The most effective way to make it stronger."),
        Param("screws", "Screws", TWO, kind="choice", options=SCREWS, unit="", easy=True,
              help="One: just the one above. For lighter bundles, as it takes the whole load."),
        Param("peg", "Point on the back, to stop it turning", 1, kind="toggle", unit="", needs=f"screws={ONE}", easy=True,
              help="1.5 mm long: it presses a small dent in drywall as you tighten the screw, with no hole to drill. Turn it "
                   "off for a hard wall, where it would hold the ring away."),
        Param("screw", "Screw diameter", 4, 3, 6, 0.5, easy=True,
              help="#8 wood screw ~ 4 mm, #6 ~ 3.5 mm, #10 (rack screw) ~ 5 mm. Flat-head; holes are 0.5 mm over."),
        Param("plate", "Back plate thickness", lines(lambda z: round(5 / z.line)), lines(lambda z: round(4 / z.line)),
              lines(lambda z: round(12 / z.line)), lambda z: z.line, advanced=True),
        Param("fillet", "Fillet at the plate", 4, 1, 10, 0.5, advanced=True,
              help="Rounds the corners where the ring meets the plate, where it would crack first."),
        Param("soften", "Edge bevel", 1, 0.5, 1.2, 0.1, advanced=True, help="Takes the edge off, so cables don't chafe."),
    ],
    study=Study(
        fixed=[held],
        loads=[Load("Cables lying in the ring", cradle, (0, -1, 0))],
        default_kg=3,
        note="Back face fixed to a rigid wall (with one screw: held only by the screw and its point); cable weight pulling down "
             "on the lower arm.",
        mesh_size=lambda p: p.thickness / 1.5,
    ),
)
def build(p):
    t, high = p.thickness, inside_height(p) / 2
    plate = (*ends(p), p.plate, p.width, p.screw, p.fillet, p.soften, p.screws == ONE, p.screws == ONE and p.peg)
    r = p.corner
    if p.depth - r < p.fillet + 5:
        raise ValueError("Not enough depth: make the ring deeper or the fillet at the plate smaller")
    if p.style == HOOK:
        lean = lean_angle(p) if p.lean else 0
        path = Path((p.plate / 2, -high - t / 2)).line(p.plate / 2 + p.depth - r).turn(r + t / 2, 90 + lean)
        bands = [path.line(leaning(p, r, lean)[1]).band(t, p.width, round_end=True)]
        return wall_part(bands, *plate)

    if p.style == OPEN:
        # to start with in the middle of the upper front corner: cables drop in, and their weight keeps them away from it
        lower, upper, _ = opening(p)
        bands = [lower.band(t, p.width, round_end=True)] + ([upper.band(t, p.width, round_start=True)] if upper else [])
    else:
        bands = [ring_path(p).band(t, p.width)]
    return wall_part(bands, *plate)
