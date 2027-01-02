"""Cap: closes the top. A flat plate that rests on the rim, or sits inside it, flush, to be glued in. A skirt under it
fits down inside the opening, and it can have a hole in the middle (for pens, a cable, a straw).
Printed as its own piece, upside down (plate on the bed), so there's nothing to bridge: a top printed in place would
need supports sealed inside."""
import cadquery as cq

from _round_body import Outline, across, floor_z, outside, solid, taper_k
from bespoke3d import Param, layers, nozzle
from bespoke3d.modules import Module

ON_RIM, FLUSH = "On the rim", "Inside, flush"


def round_cap(p, bevel):
    """As printed. The skirt follows the wall when the inside narrows going down; otherwise it's straight."""
    T, D, t = p.cap_plate, p.cap_depth, across(p)
    k = max(0.0, taper_k(p))
    rim = p.diameter / 2 - t - p.cap_gap                # the skirt's outside, level with the rim
    flush = p.cap_fit == FLUSH
    top = rim if flush else outside(p)(p.height) + p.cap_edge
    r = rim - T * k if flush else rim                   # ... and where it meets the plate
    end, lead = r - D * k, min(0.8, t * 0.4)            # its far end is bevelled, to find its way in
    return solid(Outline(0, 0).to(top - bevel, 0).to(top - (bevel * k if flush else 0), bevel)
                 .to(r if flush else top, T).to(r, T)
                 .to(end + lead * k, T + D - lead).to(end - lead, T + D).to(end - t, T + D)
                 .to(r - t, T).to(0, T).to(0, 0).revolved())


def bin_cap(p, bevel):
    """As printed."""
    T, D, t = p.cap_plate, p.cap_depth, p.wall

    def box(inset, z, h):
        """Like the bin's own outline, `inset` mm in from it."""
        return (cq.Workplane("XY").box(p.width - 2 * inset, p.depth - 2 * inset, h, centered=(True, True, False))
                .edges("|Z").fillet(max(p.corner - inset, 0.5)).translate((0, 0, z)))
    plate = box(t + p.cap_gap if p.cap_fit == FLUSH else -p.cap_edge, 0, T).faces("<Z").edges().chamfer(bevel)
    skirt = box(t + p.cap_gap, T - 0.01, D + 0.01).faces(">Z").edges().chamfer(min(0.8, t * 0.4))
    return plate.union(skirt.cut(box(2 * t + p.cap_gap, T, D + 1))).val()


def hole(p, flat, bevel):
    """The cap with its hole cut, bevelled on the top face (the one on the bed) so pens don't catch on it."""
    skirt = [v for v in flat.Vertices() if v.Z > p.cap_plate + p.cap_depth - 0.01]     # its far end
    if p.shape == "Round":
        room = min(abs(v.X) for v in skirt)
    else:
        room = min(p.width, p.depth) / 2 - 2 * p.wall - p.cap_gap
    most = int(2 * (room - 1))
    if p.cap_hole > most:
        raise ValueError(f"The hole doesn't fit inside the cap: at most {most} mm, or make the container wider")
    r, up = p.cap_hole / 2, cq.Vector(0, 0, 1)
    return flat.cut(cq.Solid.makeCylinder(r, p.cap_plate + 2, cq.Vector(0, 0, -1), up),
                    cq.Solid.makeCone(r + bevel, r, bevel, cq.Vector(0, 0, 0), up)).clean()


def adjust(p):
    if p.shape == "Rectangular" and p.scoop:
        p.scoop = 0
        return ["The cap needs a full-height front wall to close against, so the front scoop is left out"]
    return []


def apply(ctx):
    p = ctx.p
    floor = p.floor if p.shape == "Rectangular" else floor_z(p)
    flush = p.cap_fit == FLUSH
    if p.cap_depth + (p.cap_plate if flush else 0) > p.height - floor - 1:
        raise ValueError("The cap's skirt would reach the floor: make it shorter, or the container taller")
    bevel = min(nozzle().bevel, p.cap_plate * 0.4)
    flat = round_cap(p, bevel) if p.shape == "Round" else bin_cap(p, bevel)
    if p.cap_hole:
        flat = hole(p, flat, bevel)
    shown = flat.rotate(cq.Vector(0, 0, 0), cq.Vector(1, 0, 0), 180)
    shown = shown.translate(cq.Vector(0, 0, p.height + (0 if flush else p.cap_plate)))
    ctx.pieces.append(("Cap", shown, (0, 0, ctx.lift), (0, 0, ctx.up + p.cap_depth + 20), flat))


MODULE = Module(
    "cap", "Cap (closes the top)", apply, order=80, adjust=adjust,
    # the insert's collar sits on the rim, where the cap would; vase mode can't print the cap's skirt
    requires="shape=Rectangular | !vase & !selfwater",
    help="A separate lid that closes the top, with a skirt that pushes down inside the opening. Resting on the rim it "
         "lifts off; flush inside, it's made to be glued in. It can have a hole in the middle. A bin's front scoop is left out, so the cap meets "
         "the wall all the way round.",
    params=[
        Param("cap_fit", "Cap sits", ON_RIM, kind="choice", options=[ON_RIM, FLUSH], easy=True,
              help="On the rim: covers the edge and lifts off. Inside, flush: level with the rim, to be glued in. Put "
                   "glue round the skirt, push it in, then stand the container upside down on a flat table to level it."),
        Param("cap_hole", "Hole in the cap (0 = none)", 0, 0, None, 0.5, easy=True,
              help="Across the hole in the middle of the cap, for pens, a cable or a straw."),
        Param("cap_depth", "How far it goes inside", 8, 3, 60, 1, easy=True,
              help="Length of the skirt inside the opening. Longer holds it straighter and tighter."),
        Param("cap_gap", "Gap round the cap", 0.2, 0, 1, 0.05,
              help="Between the skirt and the wall, on each side. Smaller is tighter: about 0.1 to push in hard or glue, "
                   "0.2 for a snug cap, 0.4 for a loose one. It depends on your printer and filament."),
        Param("cap_plate", lambda z: f"Cap thickness ({z.layer:g} per layer)", layers(2), lambda z: round(3 * z.layer, 2),
              layers(6), lambda z: z.layer, help="Of the plate on top, in whole layers."),
        Param("cap_edge", "Edge past the wall", 1, 0, 6, 0.5, needs=f"cap_fit={ON_RIM}",
              help="How far the cap sticks out past the outside, to get your fingers under. 0 is flush."),
    ],
)
