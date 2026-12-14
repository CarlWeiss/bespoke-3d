"""Window cut-outs, shared by the windowed pantry bin and its window test sample, so the
test prints exactly the windows the bin will have.

Shapes (all print without supports; a window's *top* is the only part that overhangs):
  slots     straight vertical sides, 45-degree pointed top, round bottom. Every layer through
            the straight part is identical, so speeds repeat layer to layer: the most even walls.
  diamonds  sloped edges on every layer; offset rows make a woven lattice.
  hexagons  stretched hexagons with 45-degree points top and bottom, honeycomb rows.
            (Regular hexagons don't print well: pointy-top has 60-degree overhangs, flat-top
            needs a bridge.)
Each is w = 2a wide and 2c tall; b is the bar (solid) width between neighbours."""
import math

import cadquery as cq

SHAPES = ["Slots", "Diamonds", "Hexagons"]


def shape_key(name):
    """'Slots' / 'slot' / 's' -> 'slots' etc."""
    n = str(name).strip().lower()[:1]
    return {"s": "slots", "d": "diamonds", "h": "hexagons"}.get(n)


def pitch(shape, a, c, b):
    """(du, dv, offset): half the spacing across, the spacing between rows, and whether
    every other row is shifted half a step (so its windows sit over the bars below)."""
    if shape == "slots":
        return a + b / 2, 2 * c + b, False          # straight columns: posts run the full height
    if shape == "hexagons":
        du = a + b / 2
        return du, 2 * c - du + b * math.sqrt(2), True   # 45-degree edges stay b apart
    k = 1 + b * math.sqrt(1 / a ** 2 + 1 / c ** 2) / 2     # diamonds: edges stay b apart
    return a * k, c * k, True


def lattice(shape, u0, u1, v0, v1, a, c, b):
    """Centres of windows filling the rectangle u0..u1 x v0..v1, centred in it."""
    du, dv, offset = pitch(shape, a, c, b)
    rows = int(((v1 - v0) - 2 * c) // dv) + 1
    if rows < 1:
        return []
    v_start = v0 + c + ((v1 - v0) - 2 * c - (rows - 1) * dv) / 2
    um, half = (u0 + u1) / 2, (u1 - u0) / 2
    pts = []
    for r in range(rows):
        v = v_start + r * dv
        off = 0.5 if offset and r % 2 else 0.0
        j = -int(half // (2 * du)) - 1
        while (j + off) * 2 * du <= half:
            u = um + (j + off) * 2 * du
            if abs(u - um) + a <= half + 1e-6:
                pts.append((u, v))
            j += 1
    return pts


def window(shape, plane, u, v, origin, length, a, c):
    """One window cutter centred at (u, v) on `plane`, extruded `length` from `origin`."""
    wp = cq.Workplane(plane, origin=origin)
    if shape == "slots":
        cap = min(a, c)                      # 45-degree point on top
        yb = v - c + a                       # centre of the round bottom
        wp = wp.moveTo(u - a, v + c - cap).lineTo(u, v + c).lineTo(u + a, v + c - cap)
        if v + c - cap - yb > 1e-3:          # straight sides (none when the slot is as tall as wide)
            wp = wp.lineTo(u + a, yb)
        wp = wp.threePointArc((u, v - c), (u - a, yb)).close()
    elif shape == "hexagons":
        cap = min(a, c)                      # 45-degree points top and bottom
        wp = wp.polyline([(u, v + c), (u + a, v + c - cap), (u + a, v - c + cap),
                          (u, v - c), (u - a, v - c + cap), (u - a, v + c - cap)]).close()
    else:
        wp = wp.polyline([(u - a, v), (u, v - c), (u + a, v), (u, v + c)]).close()
    return wp.extrude(length).val()


def wall_windows(shape, W, D, t, corner, v0, v1, a, c, b):
    """Cutters for a rounded-rectangle shell W x D (centred, wall t): both sides and the
    back (+Y). Flat parts only, clear of the corners."""
    tools = []
    m = corner + b
    for u, v in lattice(shape, -D / 2 + m, D / 2 - m, v0, v1, a, c, b):
        for x in (-W / 2 - 1, W / 2 - t - 1):
            tools.append(window(shape, "YZ", u, v, (x, 0, 0), t + 2, a, c))
    for u, v in lattice(shape, -W / 2 + m, W / 2 - m, v0, v1, a, c, b):
        tools.append(window(shape, "XZ", u, v, (0, D / 2 + 1, 0), t + 2, a, c))   # XZ extrudes toward -Y
    return tools
