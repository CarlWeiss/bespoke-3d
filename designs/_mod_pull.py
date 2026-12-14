"""Front pull handle: a cup pull on the bin's front wall, under the scoop, to slide it off the shelf."""
import math

import cadquery as cq

from _bin_core import BIN_HELP
from _label_spec import LABEL_H
from bespoke3d import Param
from bespoke3d.modules import Module


def handle_geometry(p):
    """Where the front pull sits. Its front plate's top is level with the scoop bottom."""
    P = p.handle_depth                 # how far the pull stands off the front wall
    tp = 2.4                           # front plate / cheek / floor thickness
    f = p.front
    zf = f - (LABEL_H + 5)             # bottom of the plate's vertical front face
    zw = zf - P                        # where the 45-degree underside meets the wall
    return P, tp, f, zf, zw


def pull_width(p):
    return min(p.handle_width, p.width - 2 * p.corner)     # never wider than the flat part of the front


def pull_face(shape, p):
    """Inside face of the pull's front plate: where fingertips pull."""
    if p.shape != "Rectangular" or not p.handle:
        raise ValueError("This test needs the front pull: turn the handle on")
    P, tp, f, zf, zw = handle_geometry(p)
    y = -p.depth / 2 - P + tp
    out = []
    for fc in shape.faces().vals():
        c = fc.Center()
        n = fc.normalAt().toTuple()
        if abs(c.y - y) < 0.3 and n[1] > 0.9 and zf - 1 < c.z < f + 1:
            out.append(fc)
    return out


def reserve(ctx):
    P, tp, f, zf, zw = handle_geometry(ctx.p)
    hw = pull_width(ctx.p)
    return [(-hw / 2, hw / 2, zw - 1, f + 1)]


def apply(ctx):
    """Cup pull on the front wall, centred under the scoop. Fingers drop into the pocket from above and pull.
    Its front face is where the label holder goes, if there is one (ctx.label_at). Side view:

        wall |   | <- front plate (label on its outside)
             |   |
             | _/   <- pocket floor
             |/     <- 45-degree underside, prints without support
    """
    p = ctx.p
    D = p.depth
    P, tp, f, zf, zw = handle_geometry(p)
    hw = pull_width(p)
    y0 = -D / 2
    if hw < 40:
        raise ValueError("Bin is too narrow for a pull: widen it or use smaller corners")
    if zw < ctx.side_z0 + 2:
        raise ValueError(f"Front wall is too low for the pull and label: raise it to at least "
                         f"{ctx.side_z0 + 2 + LABEL_H + 5 + P:.0f} mm, or make the pull shallower")

    def side_prism(pts, x0, width):
        # pts are (y, z); the YZ plane extrudes along +X
        return cq.Workplane("YZ", origin=(x0, 0, 0)).polyline(pts).close().extrude(width)

    outer = side_prism([(y0 + 0.3, zw), (y0 + 0.3, f), (y0 - P, f), (y0 - P, zf)], -hw / 2, hw)
    fl = tp * math.sqrt(2)             # floor thickness measured vertically on the 45-degree slope
    pocket = side_prism([(y0, zw + fl), (y0, f + 1), (y0 - P + tp, f + 1), (y0 - P + tp, zf + fl)],
                        -hw / 2 + tp, hw - 2 * tp)
    body = outer.cut(pocket)
    # soften the top edges where fingers hook over
    try:
        body = body.edges(cq.selectors.BoxSelector((-hw / 2 - 1, y0 - P - 1, f - 0.1), (hw / 2 + 1, y0 + 1, f + 0.1))).fillet(0.8)
    except Exception:
        pass
    ctx.body = ctx.body.union(body)
    ctx.label_at = (y0 - P, zf + 5, hw)          # the plate's front face: where the label holder goes


MODULE = Module(
    "handle", "Front pull handle", apply, shapes=("Rectangular",), order=40, help=BIN_HELP["handle"], reserve=reserve,
    params=[
        Param("handle_width", "Pull width", 100, 92, 200, 1, help=BIN_HELP["handle_width"]),
        Param("handle_depth", "Pull depth (finger room)", 22, 16, 30, 1, help=BIN_HELP["handle_depth"]),
    ],
)
