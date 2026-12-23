"""The container's rectangular body (the pantry bin's shell and stacking foot) and what its modules share: the
scoop's shape, the label holder, the help texts and the squeeze test's patch."""
import math

import cadquery as cq

from bespoke3d import nozzle

from _label_spec import LABEL_H, LABEL_T, LABEL_TAB, LABEL_W, RAIL_CAP, RAIL_W, STOP, label_rails

CLEARANCE = 0.4   # gap between a bin's foot and the opening of the bin below
WALL_LABEL_FRONT = LABEL_W + 2 * RAIL_W + 2   # flat front the wall-mounted label holder needs


# What each bin setting does (shown by the viewer's "?" help).
BIN_HELP = {
    "width": "Outside width, side to side: the shelf space one bin takes. The inside is two walls narrower. "
             "With the label on, the bin must be at least 90 mm + 2 x corner radius wide.",
    "depth": "Outside depth, front to back. The label holder adds 2.4 mm at the front; the pull adds 22 mm.",
    "height": "Outside height of the back and sides. Leave about 30 mm above it on the shelf to reach in.",
    "front": "Height of the front wall below the scoop. Lower is easier to reach into; it must leave room "
             "above the label holder to slide a label in (the build says if it's too low).",
    "wall": "Side wall thickness, in whole lines of your nozzle (see Printer setup). Thicker is stiffer, "
            "heavier and slower to print.",
    "floor": "Bottom thickness, in whole layers of your nozzle's standard layer height.",
    "corner": "Rounding of the four vertical corners. Use the same value on every bin in a set so they match "
              "on the shelf. Smaller lets the label fit narrower bins.",
    "stack": "On: an inset foot that nests into a matching bin below. Off: a flat bottom, so bins of any "
             "size sit side by side.",
    "foot": "How far the stacking foot drops into the bin below. Only used when Stackable is on. "
            "A taller foot moves the label up, so the front wall may need to be higher.",
    "front_grooves": "Carries the grooves onto the front wall too. They stop under the scoop's lip and leave "
                     "the label holder and pull on smooth wall.",
    "scoop": "The U-shaped cut-out in the front wall and the rounded lip along its edge. Off gives a plain, "
             "full-height front wall (front wall height, lip and curve settings then don't apply, except that "
             "front wall height still places the front pull).",
    "grip": "Thickness of the rounded bead along the scoop edge, where your fingers hold the bin. 0 for a "
            "plain edge.",
    "rim_radius": "How gently the scoop's sides curve into the top rim. Bigger is softer on the hand.",
    "label": "Adds the slide-in holder for an 80 x 22 mm label (print labels with the Container label design). "
             "Its size never changes, so every label fits every bin.",
    "window_shape": "Hexagons printed best in your tests. Slots: straight sides, the most even layers. "
                    "Diamonds: woven look, but their sloped edges slow the printer on every layer.",
    "window": "Width of each window. Bigger windows mean fewer per layer (less "
              "stringing, faster) but a less stiff wall.",
    "window_tall": "Window height as a multiple of its width. Good values: hexagons 2.2, slots 3, diamonds 1.6.",
    "windows": "Cut windows in the sides and back. Off gives solid walls: stiffer, but heavier.",
    "bar": "Solid width between neighbouring windows. Wider is stiffer.",
    "win_band_top": "Solid band (no windows) under the rim, which keeps the rim stiff.",
    "win_band_bottom": "Solid band (no windows) above the base, which keeps small items in.",
    "handle": "Adds a cup pull on the front to slide the bin off the shelf (+22 mm depth). The label then "
              "moves onto the pull's face.",
    "handle_width": "Width of the pull. It's limited to the flat part of the front.",
    "handle_depth": "How far the pull stands off the front: room for your fingers.",
}


PALM = (80, 50)      # palm-sized squeeze patch on each side wall: length (along Y) x height (Z)


def palm_box(p):
    """(y half-length, z low, z high) of the squeeze patch: centred front-to-back, in the upper wall."""
    zc = min(p.height * 0.65, p.height - PALM[1] / 2 - 6)
    return PALM[0] / 2, zc - PALM[1] / 2, zc + PALM[1] / 2


def mark_palms(body, p):
    """Split the outer face of each side wall along a palm-sized patch, so the "Squeezed at the
    sides" test can push on just that patch. Only adds edges: the shape, and the print, are unchanged."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Splitter
    from OCP.TopTools import TopTools_ListOfShape
    hy, z0, z1 = palm_box(p)
    args, tools = TopTools_ListOfShape(), TopTools_ListOfShape()
    solid = body.val()
    args.Append(solid.wrapped)
    for sign in (-1, 1):
        patch = cq.Face.makePlane(2 * hy, z1 - z0, cq.Vector(sign * p.width / 2, 0, (z0 + z1) / 2),
                                  cq.Vector(sign, 0, 0))
        tools.Append(patch.wrapped)
    sp = BRepAlgoAPI_Splitter()
    sp.SetArguments(args); sp.SetTools(tools); sp.Build()
    if not sp.IsDone():
        return body
    solids = cq.Shape.cast(sp.Shape()).Solids()
    if len(solids) != 1 or not solids[0].isValid():
        return body                      # couldn't mark it: the test then reports no patch
    return cq.Workplane("XY").add(solids[0])


def side_squeeze(sign):
    """Outside face(s) of one side wall inside the palm patch (see mark_palms).
    sign -1 = left (-X), +1 = right (+X)."""
    def pick(shape, p):
        x0, out = sign * p.width / 2, []
        hy, z0, z1 = palm_box(p)
        for f in shape.faces().vals():
            bb = f.BoundingBox()
            if abs(bb.xmin - x0) > 0.05 or abs(bb.xmax - x0) > 0.05:
                continue                      # not on the wall's outer plane
            if bb.ymin < -hy - 0.05 or bb.ymax > hy + 0.05 or bb.zmin < z0 - 0.05 or bb.zmax > z1 + 0.05:
                continue                      # not inside the patch
            out.append(f)
        if not out:
            raise ValueError("No side wall to squeeze here (the bin may be too short)")
        return out
    return pick


def helped(*params):
    """Fill in each param's help text from BIN_HELP (unless it has its own)."""
    for p in params:
        p.help = p.help or BIN_HELP.get(p.name, "")
    return list(params)


def base_bevel():
    """45-degree bevel around the bottom edge. The first layers spread out ("elephant's foot");
    the bevel takes up that bulge, so the sides stay straight and neighbouring bins sit flush.
    Sized for the target nozzle (0.5 mm for a 0.4 nozzle; more for bigger nozzles)."""
    return nozzle().bevel


def min_corner(p):
    """Smallest corner radius the shell can take (the foot's inset corner must stay round)."""
    if not (getattr(p, "stack", 1) and p.foot > 0):
        return 6
    return max(6, math.ceil(round(2 * p.wall + CLEARANCE + 1, 3)))    # 1 mm radius left inside the foot


def too_narrow(p, need, what):
    """The label needs `need` mm of flat front. The corners are never changed to make room
    (bins in a set should match on the shelf), so say exactly what would make it fit."""
    fixes = [f"make it at least {math.ceil(need + 2 * p.corner)} mm wide"]
    c = math.floor((p.width - need) / 2)
    if c >= min_corner(p):
        fixes.append(f"use corners of {c} mm or less (on all your bins, so they match)")
    fixes.append("turn the label off")
    return ValueError(f"Bin is too narrow for {what} with {p.corner:g} mm corners: "
                      + ", ".join(fixes[:-1]) + ", or " + fixes[-1])


def scoop_geometry(p):
    """Shared numbers for the scoop cut and the grip bead."""
    W, H, t = p.width, p.height, p.wall
    R2 = p.rim_radius                      # outward curve where the scoop meets the rim
    a = W / 2 - p.corner - 4 - R2          # half-width of the scoop's straight sides
    dz = H - p.front
    rb = max(p.grip / 2, t / 2 + 0.3) if p.grip > 0 else 0
    # radius of the U's bottom corners; leaves room for the bead's straight run above
    # the curve on shallow scoops (otherwise the bead's path doubles back and fails)
    rr = min(40, dz - R2 - max(2, rb + 1), a - 10)
    return a, R2, rr, rb


def grip(shape, p):
    """The grip: where fingers wrap the lip. The bottom run plus the lower curves of the U,
    about a hand's width (or the flat scoop bottom if there's no bead)."""
    if not p.scoop:
        raise ValueError("This test holds the bin by its front scoop: turn Front scoop and grip on")
    a, R2, rr, rb = scoop_geometry(p)
    out = []
    for f in shape.faces().vals():
        c = f.Center()
        if c.y > -p.depth / 2 + p.wall + rb + 1 or abs(c.x) > a or c.z > p.front + rr * 0.6 + rb or c.z < p.front - rb - 0.6:
            continue
        if rb == 0 and f.normalAt().toTuple()[2] < 0.99:
            continue
        out.append(f)
    return out


def bin_shell(p):
    """The plain bin: walls, floor, the base bevel and the stacking foot. Returns (body, side_z0): side_z0 is
    where the full-size walls start above the foot."""
    W, D, H, t = p.width, p.depth, p.height, p.wall
    inset = t + CLEARANCE
    # the inset foot only exists on stacking bins; a plain bin sits flat on the shelf
    foot = p.foot if getattr(p, "stack", 1) else 0
    need = min_corner(p)
    if foot > 0 and p.corner < need:
        raise ValueError(f"Corner radius is too small for a stacking foot with {t:g} mm walls: use at least "
                         f"{need} mm corners, thinner walls, or turn Stackable off")

    def rbox(w, d, z0, h, r):
        return (cq.Workplane("XY").box(w, d, h, centered=(True, True, False))
                .edges("|Z").fillet(max(r, 0.5)).translate((0, 0, z0)))

    if foot > 0:
        # Foot is inset so it drops into the bin below; a 45-degree chamfer joins it
        # to the full-size walls, so there's no overhang to support.
        fw, fd = W - 2 * inset, D - 2 * inset
        main = rbox(W, D, foot, H - foot, p.corner).faces("<Z").edges().chamfer(inset * 0.999)
        foot_box = rbox(fw, fd, 0, foot + 0.01, p.corner - inset).faces("<Z").edges().chamfer(base_bevel())
        outer = foot_box.union(main)
        inner = (rbox(fw - 2 * t, fd - 2 * t, p.floor, foot + inset + t, p.corner - inset - t)
                 .union(rbox(W - 2 * t, D - 2 * t, foot + inset + t * 0.5, H, p.corner - t)))
        side_z0 = foot + inset
    else:
        outer = rbox(W, D, 0, H, p.corner).faces("<Z").edges().chamfer(base_bevel())
        inner = rbox(W - 2 * t, D - 2 * t, p.floor, H, p.corner - t)
        side_z0 = 0
    return outer.cut(inner), side_z0


def has_scoop(p):
    """Whether the scoop fits (a narrow or shallow one is left out)."""
    a, R2, rr, rb = scoop_geometry(p)
    return bool(p.scoop) and a > 20 and rr > 3


def scoop_cut(body, p):
    """The U-shaped front scoop (front is -Y), cut. Its sides curve outward into the rim (no sharp point where
    fingers go) and a rolled bead runs along the edge as a comfortable grip. Returns (body, rb), rb the bead's
    radius (0: none)."""
    D, H, t = p.depth, p.height, p.wall
    a, R2, rr, rb = scoop_geometry(p)
    f = p.front
    if not has_scoop(p):
        return body, 0
    k = 1 - 0.7071
    y_in = -D / 2 + t + 2
    cutter = (cq.Workplane("XZ", origin=(0, y_in, 0))
              .moveTo(-a - R2, H + 20).lineTo(-a - R2, H)
              .threePointArc((-a - R2 * k, H - R2 * k), (-a, H - R2))
              .lineTo(-a, f + rr)
              .threePointArc((-a + rr * k, f + rr * k), (-a + rr, f))
              .lineTo(a - rr, f)
              .threePointArc((a - rr * k, f + rr * k), (a, f + rr))
              .lineTo(a, H - R2)
              .threePointArc((a + R2 * k, H - R2 * k), (a + R2, H))
              .lineTo(a + R2, H + 20).close()
              .extrude(t + 4))
    body = body.cut(cutter)

    # soften the cut edges (both faces of the wall) where they're not covered by the bead
    cut_edges = cq.selectors.BoxSelector((-a - R2 - 1, -D / 2 - 0.1, f - 0.5), (a + R2 + 1, -D / 2 + t + 0.1, H + 0.5))
    try:
        body = body.edges(cut_edges - cq.selectors.ParallelDirSelector(cq.Vector(0, 1, 0))).fillet(min(0.7, t * 0.42))
    except Exception:
        pass  # still printable with square edges

    if rb > 0:
        # bead along the U: up each side to where the rim curve starts, round-capped ends
        y_mid = -D / 2 + t / 2
        z_top = H - R2 - rb
        path = (cq.Workplane("XZ", origin=(0, y_mid, 0))
                .moveTo(-a, z_top).lineTo(-a, f + rr)
                .threePointArc((-a + rr * k, f + rr * k), (-a + rr, f))
                .lineTo(a - rr, f)
                .threePointArc((a - rr * k, f + rr * k), (a, f + rr))
                .lineTo(a, z_top))
        ring = cq.Workplane(cq.Plane(origin=(-a, y_mid, z_top), xDir=(1, 0, 0), normal=(0, 0, -1))).circle(rb)
        bead = ring.sweep(path, transition="round")
        for x in (-a, a):
            bead = bead.union(cq.Workplane("XY").sphere(rb).translate((x, y_mid, z_top)))
        body = body.union(bead)
    return body, rb


def label_box(side_z0):
    """The wall label holder's footprint on the front wall (x0, x1, z0, z1)."""
    z0, half = side_z0 + 5, LABEL_W / 2 + RAIL_W
    return (-half, half, z0 - STOP - LABEL_T - RAIL_CAP - 0.3, z0 + LABEL_H)


def label_holder(p, side_z0, rb):
    """Place the fixed-size holder on the front wall. Bin params only move it (y0, z0);
    its shape comes from _label_spec alone, so every bin size takes the same label. If a
    size can't fit it, raise an error rather than scaling the holder."""
    D, H, f = p.depth, p.height, p.front
    y0 = -D / 2                     # outside face of the front wall
    z0 = side_z0 + 5                # where the label's bottom edge sits

    if p.width - 2 * p.corner < WALL_LABEL_FRONT:
        raise too_narrow(p, WALL_LABEL_FRONT, f"the {LABEL_W:g} mm label holder")
    top_free = (f - rb - 1) if p.scoop else H - 2
    if top_free - (z0 + LABEL_H) < LABEL_H + LABEL_TAB + 1:
        raise ValueError("Not enough wall above the label holder to slide a label in: make the "
                         + ("front wall" if p.scoop else "bin")
                         + f" at least {math.ceil(z0 + 2 * LABEL_H + LABEL_TAB + 1 + (rb + 1 if p.scoop else 2))} mm high")

    return label_rails(y0, z0)
