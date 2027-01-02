"""Shared by things that screw to a wall and hold something in a loop or hook: a flat back plate with a screw tab at
each end, and a band of even thickness bent along a path.

Everything is drawn lying on its side, the way it prints: X is out from the wall, Y is up the wall and Z (up from
the bed) is the width. So the layers run round the band, where the load pulls, and nothing overhangs.

A new part (a strap, a hose hanger, a pull) is a Path for its band, then wall_part()."""
import math

import cadquery as cq

from bespoke3d import nozzle


PEG_OUT, PEG_TIP = 1.5, 0.3       # the point that stops a part with one screw from turning: its length, and its tip's radius


class Path:
    """The middle line of a band, drawn from `start` in the direction `heading` (degrees). Each piece carries on
    from the last without a kink: Path((0, 0)).line(20).turn(10, 90).line(5)."""

    def __init__(self, start, heading=0.0):
        self.start, self.heading, self.parts = start, math.radians(heading), []

    def line(self, length):
        if length > 1e-6:
            self.parts.append((length, 0.0))
        return self

    def turn(self, radius, degrees):
        """An arc; positive degrees turn left (counterclockwise)."""
        a = math.radians(degrees)
        if abs(a) > 1e-9:
            self.parts.append((radius * abs(a), math.copysign(1 / radius, a)))
        return self

    @property
    def length(self):
        return sum(length for length, _ in self.parts)

    def at(self, s):
        """(x, y, direction) at distance s along the path."""
        x, y, h = *self.start, self.heading
        for length, bend in self.parts:
            d = min(s, length)
            if bend:
                h1 = h + d * bend
                x, y, h = x + (math.sin(h1) - math.sin(h)) / bend, y - (math.cos(h1) - math.cos(h)) / bend, h1
            else:
                x, y = x + d * math.cos(h), y + d * math.sin(h)
            s -= d
            if s <= 1e-9:
                break
        return x, y, h

    def cut(self, s0, s1):
        """The stretch of this path between two distances along it."""
        x, y, h = self.at(s0)
        out, s = Path((x, y), math.degrees(h)), 0.0
        for length, bend in self.parts:
            d = min(s1, s + length) - max(s0, s)
            if d > 1e-6:
                out.parts.append((d, bend))
            s += length
        return out

    def split(self, middle, gap):
        """The two stretches left by an opening round `middle`, its ends `gap` apart in a straight line."""
        lo, hi = 0.0, min(middle, self.length - middle)

        def across(half):
            a, b = self.at(middle - half), self.at(middle + half)
            return math.dist(a[:2], b[:2])

        if across(hi) <= gap:
            raise ValueError("The opening is too big for this ring: make the opening smaller or the ring bigger")
        for _ in range(50):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if across(mid) < gap else (lo, mid)
        return self.cut(0, middle - hi), self.cut(middle + hi, self.length)

    def band(self, thickness, width, round_start=False, round_end=False):
        """A solid `thickness` wide along the path and `width` tall, its free ends rounded."""
        half, stops = thickness / 2, [0.0]
        for length, _ in self.parts:
            stops.append(stops[-1] + length)

        def side(s, off):
            x, y, h = self.at(s)
            return x - off * math.sin(h), y + off * math.cos(h)

        def tip(s, way):
            x, y, h = self.at(s)
            return x + way * half * math.cos(h), y + way * half * math.sin(h)

        w = cq.Workplane("XY").moveTo(*side(0, half))
        for back in (False, True):
            off = -half if back else half
            for i in (reversed(range(len(self.parts))) if back else range(len(self.parts))):
                a, b = stops[i], stops[i + 1]
                to = side(a if back else b, off)
                w = w.threePointArc(side((a + b) / 2, off), to) if self.parts[i][1] else w.lineTo(*to)
            if back:
                w = w.threePointArc(tip(0, -1), side(0, half)) if round_start else w
            else:
                far = side(self.length, -half)
                w = w.threePointArc(tip(self.length, 1), far) if round_end else w.lineTo(*far)
        return w.close().extrude(width)


def screw_hole(screw):
    """(hole, head): the clearance hole and the countersink for a flat-head screw."""
    return screw + 0.5, 2 * screw + 1


def tab_length(screw, fillet):
    """How far the plate runs past the band, to fit a screw head clear of the fillet."""
    return fillet + screw_hole(screw)[1] + 4


def screw_y(high, screw, fillet):
    """How far up the wall the top screw is."""
    return high + fillet + screw_hole(screw)[1] / 2 + 1


def peg_y(low, fillet):
    """How far up the wall the peg is: near the plate's lower end, where it has the most leverage."""
    return low - fillet - 1


def peg(y, z):
    """A short blunt point on the back, pressed into the wall (drywall, say) as the screw is tightened. Its sides slope at
    45 degrees, so it prints without supports."""
    r = PEG_TIP + PEG_OUT
    return (cq.Workplane("XY").polyline([(1, 0), (1, r), (0, r), (-PEG_OUT, PEG_TIP), (-PEG_OUT, 0)]).close()
            .revolve(360, (0, 0, 0), (1, 0, 0)).translate((0, y, z)))


def wall_part(bands, low, high, plate, width, screw, fillet, soften, one_screw=False, point=False):
    """The bands joined to a back plate against the wall (x = 0), with a countersunk screw above and below.
    one_screw: only the one above. point: a small peg on the back at the other end, to dent the wall and stop it turning.
    low, high: the lowest and highest the bands reach on the plate; the screw tabs go past them.
    soften: 45-degree bevel on every outside edge, so cables don't chafe (and the first layer can spread)."""
    hole, head = screw_hole(screw)
    if width < head + 3:
        raise ValueError(f"Too narrow for a {screw:g} mm screw's head: make the width at least {head + 3:g} mm")
    if plate < (head - hole) / 2 + 1.5:
        raise ValueError(f"The back plate is too thin for a {screw:g} mm screw's countersink")
    tab = tab_length(screw, fillet)
    under = fillet + 4 if one_screw else tab
    body = (cq.Workplane("XY").box(plate, high - low + tab + under, width, centered=False)
            .translate((0, low - under, 0)).edges("|Z and >X").fillet(min(3, plate - 1)))
    for b in bands:
        body = body.union(b)
    body = body.clean()
    if fillet > 0:                 # the inside corners at the plate: that's where bending stress peaks
        roots = (cq.selectors.BoxSelector((plate - 0.05, low - 0.5, -1), (plate + 0.05, high + 0.5, width + 1))
                 & cq.selectors.ParallelDirSelector(cq.Vector(0, 0, 1)))
        body = body.edges(roots).fillet(fillet)
    body = body.faces("<Z or >Z").edges().chamfer(max(soften, nozzle().bevel))
    r, cone = hole / 2, (head - hole) / 2
    cutter = (cq.Workplane("XY").polyline([(-1, 0), (-1, r), (plate - cone, r), (plate, head / 2),
                                           (plate + 1, head / 2), (plate + 1, 0)]).close()
              .revolve(360, (0, 0, 0), (1, 0, 0)))
    top = screw_y(high, screw, fillet)
    for y in (top,) if one_screw else (low + high - top, top):
        body = body.cut(cutter.translate((0, y, width / 2)))
    return body.union(peg(peg_y(low, fillet), width / 2)) if point else body
