"""The container's round body: a cup, straight or tapered, closed, with a hole in the bottom, or open.

The cross-section (bottom, outside wall, rim, inside wall, floor) is revolved round the Z axis."""
import math

import cadquery as cq
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
from OCP.ShapeFix import ShapeFix_Solid
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt

from bespoke3d import nozzle

MIN_HOLE = 2.0          # mm across: the smallest hole in the base
CLOSED, HOLE, OPEN = "Closed", "With a hole", "Open"


def floor_z(p):
    return 0 if p.bottom == OPEN else p.floor


def taper_k(p):
    """mm the radius grows for each mm up, from the top and bottom sizes. Outside sizes are at the very top and
    bottom; inside ones at the top and at the floor (where a pot inside it stands)."""
    if not p.tapered:
        return 0.0
    if p.measure == "Inside":
        return (p.inside - p.bottom_inside) / 2 / max(1.0, p.height - floor_z(p))
    return (p.diameter - p.bottom_diameter) / 2 / p.height


def lean(p):
    """Degrees the wall leans out from upright (minus: in)."""
    return math.degrees(math.atan(taper_k(p)))


def across(p):
    """The wall measured straight across (it's thicker that way when the wall leans), so it prints the set thickness."""
    return p.wall * math.hypot(1, taper_k(p))


def top_diameter(p):
    return p.inside + 2 * across(p) if p.measure == "Inside" else p.diameter


def outside(p):
    """The outside radius at height z, once p.diameter is the top's outside diameter."""
    R, H, k = p.diameter / 2, p.height, taper_k(p)
    return lambda z: R - (H - z) * k


def fit_hole(p):
    """The hole can't be wider than the inside at the floor: it stops where it would leave no ledge round it."""
    if p.bottom != HOLE:
        return []
    floor_inside = top_diameter(p) - 2 * (p.height - p.floor) * taper_k(p) - 2 * across(p)
    most = math.floor((floor_inside - 1) * 10) / 10        # leaves a ledge at least 0.5 mm wide
    if most < MIN_HOLE or p.hole <= most:
        return []
    p.hole = most
    return [f"Hole cut to {most:g} mm, just under the inside diameter at the floor. For no ledge at all, set Bottom to Open"]


class Outline:
    """A cross-section, as (r, z) points round the axis, built up edge by edge in the XZ plane to revolve."""

    def __init__(self, r, z):
        self.at, self.edges = (r, z), []

    def to(self, r, z):
        if math.dist(self.at, (r, z)) > 1e-6:
            self.edges.append(cq.Edge.makeLine(cq.Vector(self.at[0], 0, self.at[1]), cq.Vector(r, 0, z)))
        self.at = (r, z)
        return self

    def arc(self, mid, end):
        self.edges.append(cq.Edge.makeThreePointArc(*(cq.Vector(r, 0, z) for r, z in (self.at, mid, end))))
        self.at = end
        return self

    def revolved(self):
        """The faces it sweeps out going once round the Z axis (an edge from the axis makes a disc)."""
        wire = cq.Wire.assembleEdges(self.edges)
        return BRepPrimAPI_MakeRevol(wire.wrapped, gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 2 * math.pi).Shape()


def solid(*shapes):
    """The faces sewn into one closed solid."""
    sew = BRepBuilderAPI_Sewing(1e-3)
    for s in shapes:
        sew.Add(s)
    sew.Perform()
    shells = cq.Shape.cast(sew.SewedShape()).Shells()
    if len(shells) != 1 or not shells[0].Closed():
        raise ValueError("The cup's surfaces didn't close up into a solid (try a slightly different size)")
    fix = ShapeFix_Solid(BRepBuilderAPI_MakeSolid(shells[0].wrapped).Solid())
    fix.Perform()                                   # faces the right way out
    return cq.Shape.cast(fix.Solid())


def cup(p, bottom=None, filled=False):
    """The cross-section (bottom, outside wall, rim, inside wall, floor) revolved round the axis. filled: the solid
    the outside wraps (for vase mode, where the slicer follows only the outside)."""
    bottom = bottom or p.bottom
    H, t = p.height, across(p)
    if abs(lean(p)) > 40:
        raise ValueError(f"The wall leans {abs(lean(p)):.0f}° from upright: more than 40° won't print without supports. "
                         "Bring the top and bottom sizes closer, or make it taller")
    ro = outside(p)

    def ri(z):
        return ro(z) - t

    if (p.wall < 0.8 and not filled) or ri(H) < 8 or ri(0) < 8:
        where = "at the bottom" if ri(0) < ri(H) else "at the top"
        raise ValueError(f"The walls leave less than 16 mm inside {where}: make it wider, bring the top and bottom sizes closer, or the wall thinner")
    floor = 0 if bottom == OPEN else p.floor
    if floor > H / 2:
        raise ValueError("The base is too thick for this height")
    if bottom == HOLE and p.hole / 2 > ri(floor) - 0.49:
        raise ValueError("The hole is as wide as the inside: make it smaller, or set Bottom to Open")
    bevel = min(nozzle().bevel, p.wall * 0.4)
    rim = min(p.rim, p.wall * 0.45, H - bevel - 0.1)
    rim = rim if rim >= 0.05 else 0
    top = H - rim

    if filled:
        return solid(Outline(0, 0).to(ro(0) - bevel, 0).to(ro(bevel), bevel).to(ro(H), H).to(0, H).to(0, 0).revolved())
    start = {HOLE: (p.hole / 2, 0), OPEN: (ri(0), 0)}.get(bottom, (0, 0))
    path = Outline(*start).to(ro(0) - bevel, 0).to(ro(bevel), bevel).to(ro(top), top)
    if rim:
        s = math.sqrt(0.5)
        c = ro(top) - rim
        path.arc((c + rim * s, top + rim * s), (c, H))
        c = ri(top) + rim
        path.to(c, H).arc((c - rim * s, top + rim * s), (ri(top), top))
    else:
        path.to(ro(H), H).to(ri(H), H)
    if bottom == OPEN:
        path.to(*start)                 # down the inside to where it started
    else:
        path.to(ri(floor), floor).to(0 if bottom == CLOSED else p.hole / 2, floor)
        if bottom == HOLE:
            path.to(*start)             # (closed: the floor ends on the axis, where the bottom began)
    return solid(path.revolved())


def hollow(p, body, bottom, t):
    """A filled body (cup(filled=True), perhaps with grooves cut in it) with the inside taken out, t mm in from the
    plain outside: how a vase-mode print looks, for the view."""
    ro, H, floor = outside(p), p.height, (-1 if bottom == OPEN else p.floor)
    t = t * math.hypot(1, taper_k(p))
    inside = solid(Outline(0, floor).to(ro(floor) - t, floor).to(ro(H + 1) - t, H + 1).to(0, H + 1).to(0, floor).revolved())
    return body.cut(inside).clean()


def premeshed(shape):
    """Mesh it now, so the export finds it already meshed: all cores at once, as finely as the viewer's export
    asks (0.05 mm), 0.3 rad between neighbouring triangles."""
    BRepMesh_IncrementalMesh(shape.wrapped, 0.05, False, 0.3, True)
    return shape
