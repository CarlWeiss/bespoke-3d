"""Vase mode: Bambu Studio's spiral vase. It prints a solid bottom, then a single line spiralling up round the
outside: no seam, quick and smooth, but one line thin.

Vase mode follows only the outside of what it's given, so the slicer gets the pot filled in. This module runs
first: it swaps the body for the filled cup, the modules after it cut into that (the grooves go into its outside),
and at the end the view gets it hollowed out to one line (to the groove floors, where there are grooves), as it
prints. The saucer does the same. Round bodies only, and not with the self-watering insert (it can't print as one
line)."""
from _round_body import CLOSED, HOLE, OPEN, hollow
from bespoke3d import nozzle, vase_param, vase_slicer
from bespoke3d.modules import Module


def adjust(p):
    """What vase mode needs: a wall one line thick, no rim to round, no saucer ribs, no hole in the bottom."""
    p.vase_on = True              # (the groove module reads this: in vase mode there's no wall to cut through)
    p.wall = nozzle().line
    p.rim = 0
    p.saucer_ribs = 0
    if p.bottom == HOLE:
        p.bottom = CLOSED
        return ["Vase mode can't leave a hole in the bottom: it's closed. For a tube, set Bottom to Open"]
    return []


def apply(ctx):
    ctx.vase = True               # (the body is already the filled cup: the container builds it so when vase_on)

    def view(ctx):
        p = ctx.p
        t = nozzle().line + (p.flute_depth if getattr(p, "grooves", 0) else 0)
        ctx.view = hollow(p, ctx.body, p.bottom, t)
    ctx.finish.append(view)


def slicer(p):
    return vase_slicer(0 if p.bottom == OPEN else p.floor)


_switch = vase_param()
MODULE = Module(
    "vase", _switch.label, apply, shapes=("Round",), order=5, requires="!selfwater", adjust=adjust, slicer=slicer,
    help=_switch.help,
)
