"""Drip saucer: a shallow dish for a pot to stand in, printed as its own piece, with ribs on its floor that hold
the pot up out of the water."""
from types import SimpleNamespace

import cadquery as cq

from _round_body import CLOSED, across, cup, hollow, taper_k
from bespoke3d import Param, nozzle
from bespoke3d.modules import Module


def outline(p):
    """The saucer's own sizes, as settings for a cup."""
    k, lift = taper_k(p), p.floor + p.saucer_ribs
    pot_r = lambda z: p.diameter / 2 - (p.height - z) * k               # pot's outside, in its own heights
    top = 2 * (pot_r(p.saucer_height - lift) + p.saucer_gap + across(p))
    return SimpleNamespace(**{**vars(p), "measure": "Outside", "height": p.saucer_height,
                              "diameter": top, "bottom_diameter": top - 2 * k * p.saucer_height})


def saucer(p, filled=False):
    """Same taper and wall as the pot, a constant gap from it all the way up, with ribs on its floor."""
    k, lift = taper_k(p), p.floor + p.saucer_ribs
    pot_r = lambda z: p.diameter / 2 - (p.height - z) * k
    top_inside = pot_r(p.saucer_height - lift) + p.saucer_gap
    dish = cup(outline(p), bottom=CLOSED, filled=filled)
    if p.saucer_ribs < 0.3 or filled:
        return dish
    lo = max(3.0, (pot_r(0) - p.wall) * 0.35)                           # under the pot's wall, clear of the middle
    hi = top_inside - (p.saucer_height - p.floor) * k - 1.5             # stop short of the saucer wall: water gets round
    n = 6 if pot_r(0) < 60 else 8
    w = max(1.6, 2 * nozzle().line)
    ribs = [cq.Solid.makeBox(hi - lo, w, p.saucer_ribs + 0.01, cq.Vector(lo, -w / 2, p.floor - 0.01))
            .rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), 360 * i / n) for i in range(n)]
    return dish.fuse(*ribs).clean()


def apply(ctx):
    p = ctx.p
    # in the view the pot stands on the ribs; taken apart, the saucer stays put and the pot lifts out of it
    ctx.lift = p.floor + p.saucer_ribs
    ctx.up = p.saucer_height + 15
    if getattr(ctx, "vase", False):       # vase mode: printed filled, shown one line thick
        flat = saucer(p, filled=True)
        ctx.pieces.append(("Saucer", hollow(outline(p), flat, CLOSED, nozzle().line), (0, 0, 0), (0, 0, 0), flat))
        return
    dish = saucer(p)
    ctx.pieces.append(("Saucer", dish, (0, 0, 0), (0, 0, 0), dish))


MODULE = Module(
    "saucer", "Drip saucer", apply, shapes=("Round",), order=60,
    help="A shallow dish for the pot to stand in, printed as its own piece, with the same taper and wall. "
         "Give the pot a drainage hole (or use the self-watering insert's overflow).",
    params=[
        Param("saucer_height", "Saucer height", 18, 8, 60, 1, easy=True),
        Param("saucer_gap", "Room round the pot", 5, 1, 30, 0.5,
              help="Between the pot and the saucer's wall: space for the water to spread, and for fingers."),
        Param("saucer_ribs", "Ribs the pot stands on", 3, 0, 10, 0.5, needs="!vase | selfwater",
              help="Height of the ribs on the saucer's floor that hold the pot up out of the water, so it can drain. "
                   "0 for none."),
    ],
)
