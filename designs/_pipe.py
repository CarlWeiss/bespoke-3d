"""Shared by the round, pipe-like designs (vacuum hose, duct): turned profiles and screw threads."""
import math

import cadquery as cq


def revolve(pts):
    """A solid turned about the Z axis from (r, z) points round its outline."""
    clean = []
    for q in pts:                                     # one rib ends where the next starts
        if not clean or math.dist(q, clean[-1]) > 1e-6:
            clean.append(q)
    if math.dist(clean[0], clean[-1]) < 1e-6:
        clean.pop()
    return cq.Workplane("XZ").polyline(clean).close().revolve(360, (0, 0, 0), (0, 1, 0))


def thread(r, depth, pitch, z0, length, phase=None):
    """A spiral rib with 45 degree sides (prints without supports) on a round surface of radius r, from z0 for
    length. depth > 0 stands out from a core; depth < 0 stands in from a bore. phase: a height where the rib's
    middle crosses +X, so two threads can be made to mesh. The rib grows out of the wall at 45 degrees at its
    bottom end, as a cut flat across there would leave its first turn overhanging with nothing under it."""
    sink = -0.3 if depth > 0 else 0.3                 # root buried in the wall, so the union is solid
    phase = z0 if phase is None else phase
    start = phase + (math.floor((z0 - phase) / pitch) - 1) * pitch      # start and end past the band, then trim
    helix = cq.Wire.makeHelix(pitch, length + 3 * pitch, r + sink, center=cq.Vector(0, 0, start))
    half = min(abs(depth), pitch * 0.45)              # half the rib's width at its root
    tri = cq.Workplane("XZ").polyline([(r + sink, start - half), (r + depth, start), (r + sink, start + half)]).close()
    rib = tri.sweep(cq.Workplane("XY").add(helix), isFrenet=True)
    # the band the rib is trimmed to: its edge on the rib's side starts at the wall and slopes out (or in) at 45
    # degrees, so the rib's start is a 45 degree ramp, not a flat underside
    s, ramp = (1 if depth > 0 else -1), abs(depth) + 1
    band = revolve([(r - 2 * s, z0), (r, z0), (r + s * ramp, z0 + ramp),
                    (r + s * ramp, z0 + length), (r - 2 * s, z0 + length)])
    return rib.intersect(band)


def ring_of(shape, n):
    """n copies of a shape round the Z axis, as one compound (to cut slots or grooves in one go)."""
    return cq.Workplane("XY").add(cq.Compound.makeCompound(
        [shape.val().rotate(cq.Vector(), cq.Vector(0, 0, 1), 360 * i / n) for i in range(n)]))


def inset(pts, t):
    """The line t in from a turned shape's outside (toward the axis), from its (r, z) points listed bottom to top:
    each edge moved in square to itself, the corners mitred. With the axis it closes the inside to cut away, so the
    wall is t thick all the way, round beads and steps too (as a vase-mode print is)."""
    pts = [q for i, q in enumerate(pts) if i == 0 or math.dist(q, pts[i - 1]) > 1e-6]
    edges = []
    for (r0, z0), (r1, z1) in zip(pts, pts[1:]):
        L = math.dist((r0, z0), (r1, z1))
        dr, dz = (r1 - r0) / L, (z1 - z0) / L
        nr, nz = -dz * t, dr * t                      # in square to the edge: toward the axis going up
        edges.append(((r0 + nr, z0 + nz), (r1 + nr, z1 + nz), (dr, dz)))
    out = [edges[0][0]]
    for (a0, a1, da), (b0, b1, db) in zip(edges, edges[1:]):
        cross = da[0] * db[1] - da[1] * db[0]
        if abs(cross) < 1e-9:                         # straight on: the offset edges meet end to end
            out.append(a1)
            continue
        s = ((b0[0] - a0[0]) * db[1] - (b0[1] - a0[1]) * db[0]) / cross
        out.append((a0[0] + da[0] * s, a0[1] + da[1] * s))
    out.append(edges[-1][1])
    return out


def turned_shell(pts, t):
    """(the hollow shell t thick, the shape filled in) of a turned outside, open at both ends."""
    inner = inset(pts, t)
    zb, zt = min(z for _, z in pts), max(z for _, z in pts)
    filled = revolve([(0, zb)] + pts + [(0, zt)])
    hole = revolve([(0, zb - 1), (inner[0][0], zb - 1)] + inner + [(inner[-1][0], zt + 1), (0, zt + 1)])
    return filled.cut(hole), filled
