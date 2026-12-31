"""Cable ring: a telco D-ring, screwed to a wall, backboard or rack to carry a bundle of cables."""
import math

from _wall_loop import Path, wall_part
from bespoke3d import Load, Param, Study, design, faces_in_box, lines

CLOSED, OPEN, HOOK = STYLES = ["Closed D", "Open D", "J-hook"]
RINGS = f"style={CLOSED} | style={OPEN}"


def inside_height(p):
    return p.lip if p.style == HOOK else p.height


def adjust(p):
    """Rounds the front corners as far as they'll go."""
    room = p.depth - p.fillet - 6                       # leaves a flat for the cables to lie on
    room = min(room, p.lip - p.thickness / 2 if p.style == HOOK else p.height / 2)
    if p.corner > room:
        p.corner = round(max(room, 1), 2)
        return [f"Front corners reduced to {p.corner:g} mm to fit"]


def cradle(shape, p):
    """The flat top of the lower arm, where the cables lie."""
    y = -inside_height(p) / 2
    return faces_in_box((p.plate, y - 0.1, 0), (p.plate + p.depth, y + 0.1, p.width), normal=(0, 1, 0))(shape)


@design(
    title="Cable ring",
    description="Telco D-ring for running cables along a wall, backboard or rack. Closed, open at the top front so "
                "cables drop in, or a simple J-hook. Two countersunk screws, one above and one below. "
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
        Param("height", "Inside height", 85, 25, 200, 1, needs=RINGS, easy=True),
        Param("depth", "Inside depth (out from the wall)", 66, 20, 150, 1, easy=True),
        Param("width", "Width", 16, 10, 50, 1, easy=True,
              help="Along the cables. Wider is stronger and easier on them."),
        Param("corner", "Front corner radius", 40, 3, 100, 1, help="Bigger looks more like a D."),
        Param("thickness", "Ring thickness", lines(lambda z: round(5 / z.line)), lines(lambda z: round(3 / z.line)),
              lines(lambda z: round(12 / z.line)), lambda z: z.line, easy=True,
              help="The most effective way to make it stronger."),
        Param("screw", "Screw diameter", 4, 3, 6, 0.5, easy=True,
              help="#8 wood screw ~ 4 mm, #6 ~ 3.5 mm, #10 (rack screw) ~ 5 mm. Flat-head; holes are 0.5 mm over."),
        Param("plate", "Back plate thickness", lines(lambda z: round(5 / z.line)), lines(lambda z: round(4 / z.line)),
              lines(lambda z: round(12 / z.line)), lambda z: z.line, advanced=True),
        Param("fillet", "Fillet at the plate", 4, 1, 10, 0.5, advanced=True,
              help="Rounds the corners where the ring meets the plate, where it would crack first."),
        Param("soften", "Edge bevel", 1, 0.5, 1.2, 0.1, advanced=True, help="Takes the edge off, so cables don't chafe."),
    ],
    study=Study(
        fixed=["<X"],     # back face screwed flat to the wall
        loads=[Load("Cables lying in the ring", cradle, (0, -1, 0))],
        default_kg=3,
        note="Back face fixed to a rigid wall; cable weight pulling down on the lower arm.",
        mesh_size=lambda p: p.thickness / 1.5,
    ),
)
def build(p):
    t, high = p.thickness, inside_height(p) / 2
    r = p.corner
    if p.depth - r < p.fillet + 5:
        raise ValueError("Not enough depth: make the ring deeper or the fillet at the plate smaller")
    arm = p.plate / 2 + p.depth - r                     # the arms start inside the plate
    path = Path((p.plate / 2, -high - t / 2)).line(arm).turn(r + t / 2, 90)
    if p.style == HOOK:
        bands = [path.line(p.lip - t / 2 - r).band(t, p.width, round_end=True)]
        return wall_part(bands, -high - t, high, p.plate, p.width, p.screw, p.fillet, p.soften)

    path.line(p.height - 2 * r).turn(r + t / 2, 90).line(arm)
    if p.style == OPEN:
        # in the middle of the upper front corner: cables drop in, and their weight keeps them away from it
        corner = path.length - arm - (r + t / 2) * math.pi / 4
        lower, upper = path.split(corner, p.gap + t)
        if lower.at(lower.length)[1] < -high + p.height / 3 or upper.at(0)[0] < p.plate + p.fillet + t:
            raise ValueError("The opening is too big for this ring: make it smaller, the ring bigger, or use a J-hook")
        bands = [lower.band(t, p.width, round_end=True), upper.band(t, p.width, round_start=True)]
    else:
        bands = [path.band(t, p.width)]
    return wall_part(bands, -high - t, high + t, p.plate, p.width, p.screw, p.fillet, p.soften)
