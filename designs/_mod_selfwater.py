"""Self-watering insert: a second piece that hangs inside the pot by its collar and holds the soil above a water
reservoir, with a slotted wick leg down to the pot's floor. The pot gets a closed bottom and an overflow hole."""
import cadquery as cq
import numpy as np

from _round_body import CLOSED, Outline, across, solid, taper_k
from bespoke3d import Param
from bespoke3d.modules import Module


def chain_offset(pts, d):
    """The polyline `pts` (r, z) moved `d` to its left, corners mitred."""
    pts = np.asarray(pts, float)
    seg = np.diff(pts, axis=0)
    nrm = np.stack([-seg[:, 1], seg[:, 0]], axis=1) / np.linalg.norm(seg, axis=1)[:, None]
    out = [pts[0] + d * nrm[0]]
    for i in range(1, len(pts) - 1):
        a, b = nrm[i - 1], nrm[i]
        out.append(pts[i] + d * (a + b) / (1 + a @ b))
    out.append(pts[-1] + d * nrm[-1])
    return np.array(out)


def insert(p):
    """Hangs inside the pot by a 45° collar resting on the pot's rim; heights are the pot's own.
    Slotted wick leg -> 45° funnel -> wall -> 45° collar. Thickness: the wall setting all over."""
    R, H, k, t = p.diameter / 2, p.height, taper_k(p), p.wall
    ri = lambda z: R - (H - z) * k - across(p)                          # the pot's inside
    a = lambda z: ri(z) - p.insert_gap                                  # the insert's outside
    rl = p.wick_leg / 2
    zb = p.floor + 1.0                                                  # leg stands just clear of the pot's floor
    zf = p.floor + p.reservoir                                          # bottom of the soil, round the leg
    zw = (ri(H) - p.insert_gap - H * k - rl + zf) / (1 - k)             # funnel meets the wall
    z_collar = H - p.insert_gap / (1 - k)                               # collar leaves the wall (45° to the pot's rim)
    if rl - t < 5:
        raise ValueError("The wick leg is too narrow for this wall: make it wider")
    if a(zw) < rl + 3 or zf - zb < 6:
        raise ValueError("No room for the wick leg: make it narrower, or the water deeper")
    if z_collar - zw < 10:
        raise ValueError("The water and the funnel under the soil take up the whole pot: make the water shallower, "
                         "the wick leg wider, or the pot taller")
    r_out = R                                                           # the collar ends flush with the pot's outside
    z_top = z_collar + (r_out - a(z_collar))
    outside = [(0, zb), (rl, zb), (rl, zf), (a(zw), zw), (a(z_collar), z_collar), (r_out, z_top), (r_out, z_top + 1.5)]
    inside = chain_offset(outside, t)
    # from the middle of the bottom, up the outside, over the top and back down the inside to the middle
    path = Outline(*outside[0])
    for q in outside[1:] + [tuple(q) for q in inside[::-1]]:
        path.to(*q)
    body = solid(path.revolved())
    # slots up the leg, and the notch in the collar for pouring water down the gap
    slot_lo, slot_hi = zb + 3, zf - 2
    cuts = []
    if slot_hi - slot_lo >= 4:
        cuts += [cq.Solid.makeBox(t + 2, 2.5, slot_hi - slot_lo, cq.Vector(rl - t - 1, -1.25, slot_lo))
                 .rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), 360 * i / 6 + 30) for i in range(6)]
    notch_w = min(25.0, R * 0.6)
    cuts.append(cq.Solid.makeBox(r_out - a(z_collar) + 2, notch_w, z_top - z_collar + 5,
                                 cq.Vector(a(z_collar), -notch_w / 2, z_collar + 0.6)))
    return body.cut(*cuts).clean()


def overflow(p):
    """A 5 mm hole through the back of the pot (-y), its bottom at the top of the water."""
    z = p.floor + p.reservoir - 2.5
    wall_at = p.diameter / 2 - (p.height - z) * taper_k(p)
    return cq.Solid.makeCylinder(2.5, 30, cq.Vector(0, -wall_at + 15, z), cq.Vector(0, -1, 0))


def adjust(p):
    p.bottom = CLOSED              # the water sits in the pot
    return []


def apply(ctx):
    p = ctx.p
    if p.overflow:
        ctx.body = ctx.body.cut(overflow(p))
    ins = insert(p)
    # printed upside down, standing on its collar: the collar, wall and funnel all lean at 45° or less
    flipped = ins.rotate(cq.Vector(0, 0, 0), cq.Vector(1, 0, 0), 180)
    flipped = flipped.translate(cq.Vector(0, 0, -flipped.BoundingBox().zmin))
    ctx.pieces.append(("Insert", ins, (0, 0, ctx.lift), (0, 0, ctx.up + p.height * 0.9), flipped))


MODULE = Module(
    "selfwater", "Self-watering insert", apply, shapes=("Round",), order=70, adjust=adjust,
    help="A second piece that hangs inside the pot by its collar and holds the soil above a water reservoir. "
         "A slotted leg in the middle reaches the bottom and wicks water up into the soil. Top up the water "
         "through the notch in the collar. The pot gets a closed bottom.",
    params=[
        Param("reservoir", "Water depth", 25, 8, 150, 1, easy=True,
              help="From the pot's floor to the bottom of the soil. The overflow hole keeps the water just below that."),
        Param("wick_leg", "Wick leg diameter", 30, 16, 80, 1,
              help="Soil fills the leg and draws water up from the reservoir through its slots."),
        Param("insert_gap", "Gap round the insert", 3, 1.5, 10, 0.5,
              help="Between the insert and the pot's wall. The water you pour into the notch runs down it."),
        Param("overflow", "Overflow hole", 1, kind="toggle", unit="",
              help="A small hole at the back of the pot at the top of the water, so overfilling can't drown the roots. "
                   "Leave it off for a pot that mustn't drip (and don't overfill)."),
    ],
)
