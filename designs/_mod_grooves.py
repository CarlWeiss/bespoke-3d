"""Grooves up the outside: round-ended rods cut into the wall, evenly spaced, with a smooth band at the top and
bottom. Round bodies get them all the way round (leaning with the wall when it's tapered); rectangular ones on the
sides and back, and on the front too if asked (leaving the scoop, pull and label holder on plain wall)."""
import math

import cadquery as cq

from _bin_core import has_scoop, scoop_geometry
from _round_body import outside, taper_k
from bespoke3d import Param
from bespoke3d.modules import Module


def rod(r, lo, hi):
    """A rod of radius r along Z from lo to hi, with round ends past them."""
    s = math.sqrt(0.5)
    return (cq.Workplane("XZ").moveTo(0, lo - r).threePointArc((r * s, lo - r * s), (r, lo))
            .lineTo(r, hi).threePointArc((r * s, hi + r * s), (0, hi + r)).close()
            .revolve(360, (0, 0, 0), (0, 1, 0))).val()


def checked(p):
    """(w, depth): the groove's width and depth, once they're known to work on this wall."""
    w, depth = p.flute_width, p.flute_depth
    if depth > p.wall - 0.8 and not getattr(p, "vase_on", False):      # (vase mode: a solid, one line follows it)
        raise ValueError(f"The grooves are too deep for this wall: at most {max(0, p.wall - 0.8):.1f} mm, or thicken the wall")
    if depth > w / 2:
        raise ValueError("The grooves are deeper than half their width: make them wider or shallower")
    return w, depth


def round_grooves(p):
    """Rods lying along the outside of a round wall, leaning with it, evenly round."""
    ro, H = outside(p), p.height
    w, depth = checked(p)
    z0, z1 = p.band_bottom, H - p.band_top
    n = max(3, round(2 * math.pi * ro((z0 + z1) / 2) / p.flutes))
    if 2 * math.pi * min(ro(z0), ro(z1)) / n < w + 0.8:
        raise ValueError(f"The grooves run into each other: space them at least {w + 1:.1f} mm apart, or make them narrower")
    lean = math.atan(taper_k(p))
    cs, sn = math.cos(lean), math.sin(lean)
    R = ro((z0 + z1) / 2) / cs                  # how sharply the wall curves across a groove (a cone's, at mid-height)
    edge = math.sqrt(R * R - w * w / 4)         # the groove's edges; the curved wall bulges past the line between them
    d = depth - (R - edge)
    if d < 0.1:
        raise ValueError("The grooves are too shallow for their width on this diameter: make them deeper or narrower")
    r = (w * w / 4 + d * d) / (2 * d)           # rod that cuts w wide when it goes depth deep
    end = math.sqrt(2 * r * depth - depth ** 2) # how far its rounded ends reach along the surface
    lo, hi = z0 / cs + end, z1 / cs - end       # along the wall, from its bottom edge
    if hi - lo < 2:
        raise ValueError("No room for the grooves: make the smooth bands smaller, or the grooves narrower")
    off = r - depth                             # the rod's axis, out from the wall's surface
    one = rod(r, lo, hi).rotate(cq.Vector(0, 0, 0), cq.Vector(0, 1, 0), math.degrees(lean))
    one = one.translate(cq.Vector(ro(0) + off * cs, 0, -off * sn))
    return [one.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), 360 * i / n) for i in range(n)]


def spread(span, pitch):
    """Positions from -span to span, pitch apart or a little more (a lone one goes in the middle)."""
    n = int(2 * span // pitch)
    return [-span + i * (2 * span / n) if n else 0.0 for i in range(n + 1)]


def flat_size(p):
    """(r, off, half): the rod's radius, how far its axis stands off a flat wall, half the groove's width."""
    w, depth = checked(p)
    if p.flutes <= w + 0.8:
        raise ValueError(f"Groove spacing ({p.flutes:g} mm) must be more than the groove width ({w:g} mm) "
                         f"plus 0.8 mm, or the grooves run into each other")
    r = (w * w / 4 + depth * depth) / (2 * depth)
    return r, r - depth, w / 2


def bin_grooves(p, side_z0):
    """Rods standing along the bin's sides and back."""
    W, D = p.width, p.depth
    r, off, half = flat_size(p)
    lo, hi = side_z0 + p.band_bottom + half, p.height - p.band_top - half
    if hi - lo < 2:
        return []
    one = rod(r, lo, hi)
    tools = []
    for y in spread(D / 2 - p.corner - half - 2, p.flutes):
        tools += [one.translate(cq.Vector(W / 2 + off, y, 0)), one.translate(cq.Vector(-W / 2 - off, y, 0))]
    for x in spread(W / 2 - p.corner - half - 2, p.flutes):
        tools.append(one.translate(cq.Vector(x, D / 2 + off, 0)))
    return tools


def front_grooves(p, side_z0, rb, keep_out=()):
    """The grooves carried onto the front wall (-Y). Each column stops under the scoop's lip and skips the
    keep_out boxes (x0, x1, z0, z1), so the label holder and pull sit on plain wall."""
    r, off, half = flat_size(p)
    a, R2, rr, _ = scoop_geometry(p)
    scoop = has_scoop(p)
    y = -p.depth / 2 - off
    tools = []
    for x in spread(p.width / 2 - p.corner - half - 2, p.flutes):
        top = p.front - rb - 3 if scoop and abs(x) < a + R2 + half + 1 else p.height - p.band_top
        runs = [(side_z0 + p.band_bottom, top)]
        for x0, x1, z0, z1 in keep_out:
            if x0 - half - 1.5 < x < x1 + half + 1.5:
                runs = [seg for lo, hi in runs for seg in ((lo, min(hi, z0 - 1.5)), (max(lo, z1 + 1.5), hi))]
        for lo, hi in runs:
            lo, hi = lo + half, hi - half        # the round ends stay inside the run
            if hi - lo >= 2:
                tools.append(rod(r, lo, hi).translate(cq.Vector(x, y, 0)))
    return tools


def apply(ctx):
    p = ctx.p
    if ctx.shape == "Round":
        tools = round_grooves(p)
    else:
        tools = bin_grooves(p, ctx.side_z0)
        if p.front_grooves:
            tools += front_grooves(p, ctx.side_z0, ctx.rb, ctx.keep_out)
    if tools:
        ctx.body = ctx.body.cut(cq.Compound.makeCompound(tools)).clean()


MODULE = Module(
    "grooves", "Grooves", apply, default=1, order=30, style=True,
    # on a bin, grooves and windows would cut the same walls
    requires="shape=Round | !windows",
    help="Shallow grooves running up the outside, with a smooth band at the top and bottom. They break up the "
         "layer lines; off is smooth.",
    params=[
        Param("flutes", "Groove spacing", 10, 2, 40, 0.5, easy=True,
              help="From one groove to the next, center to center (round the middle of a round body, adjusted "
                   "slightly so a whole number goes round). Must be more than the groove width."),
        Param("flute_width", "Groove width", 3.2, 1, 15, 0.1,
              help="How wide each groove is where it meets the wall. Wider grooves at the same depth are flatter "
                   "and softer-looking; narrow ones read as fine lines."),
        Param("flute_depth", "Groove depth", 0.6, 0.2, 3, 0.1,
              help="How far it cuts into the wall. At most the wall thickness less 0.8 mm."),
        Param("band_top", "Smooth band at the top", 8, 2, 60, 1),
        Param("band_bottom", "Smooth band at the bottom", 5, 2, 60, 1),
        Param("front_grooves", "Grooves on the front too", 0, kind="toggle", unit="", needs="shape=Rectangular", easy=True,
              help="Carries the grooves onto the front wall too. They stop under the scoop's lip and leave the "
                   "label holder and pull on smooth wall."),
    ],
)
