"""Shared size of the slide-in bin label, so every bin's holder fits every label.

Cross-section of the dovetail (looking down on the bin's front wall):

        wall -> |====|  label (LABEL_T thick, edges at 45 degrees)
               rail /    \\ rail
The label's back face (against the wall) is LABEL_W wide; its front face is
LABEL_W - 2 * LABEL_T wide. The rails' inner faces follow those 45-degree edges
with CLEAR clearance, so the label can only slide in from above.
"""
import math

import cadquery as cq

LABEL_W = 80.0      # width of the label's back face, mm
LABEL_H = 22.0      # height held by the rails, mm
LABEL_TAB = 2.5     # label stands this much above the rails, to pull it out
LABEL_T = 1.6       # plate thickness, mm (8 layers at 0.2)
CLEAR = 0.25        # sliding clearance on each 45-degree face, mm
RAIL_W = 4.0        # rail width outside the label, mm
RAIL_CAP = 0.8      # extra rail thickness in front of the label edge, mm
STOP = 1.5          # height of the ledge the label sits on, mm
LABEL_FOOT_TRIM = 0.3   # label's sharp bottom edges cut back by this (elephant's foot), mm


def label_rails(y0, z0, clear=CLEAR):
    """The holder: two dovetail rails and a ledge on a wall whose outside face is the
    plane y = y0 (facing -Y). The label's bottom edge sits at height z0."""
    half, T, c = LABEL_W / 2, LABEL_T, clear * 1.4142
    out = T + RAIL_CAP              # how far the rails stand off the wall

    def to_xy(pts):               # (x, distance out from wall) -> (x, y)
        return [(x, y0 - d) for x, d in pts]

    right = [(half + RAIL_W, -0.3), (half + c, -0.3), (half + c, 0), (half - T + c, T),
             (half - T + c, out), (half + RAIL_W, out)]
    left = [(-x, d) for x, d in reversed(right)]
    rails = None
    for pts in (right, left):
        r = (cq.Workplane("XY", origin=(0, 0, z0 - STOP)).polyline(to_xy(pts)).close()
             .extrude(LABEL_H + STOP))
        rails = r if rails is None else rails.union(r)

    # ledge under the label; its underside is a 45-degree chamfer so it prints without support
    w = LABEL_W + 2 * RAIL_W
    ledge = (cq.Workplane("YZ", origin=(-w / 2, 0, 0))
             .polyline([(y0 + 0.3, z0 - STOP - out - 0.3), (y0 + 0.3, z0), (y0 - out, z0), (y0 - out, z0 - STOP)])
             .close().extrude(w))
    return rails.union(ledge)


def label_plate(height, loosen=0.0):
    """The label's plate (no text): its dovetail cross-section extruded `height` along +Y,
    back face on z = 0. Returns (plate, back-face width).

    Back face W wide, front face narrower by LABEL_T on each side (45-degree edges); printed
    back-face-down, so the sloped edges lean inward and need no support. `loosen` moves each
    sloped edge in by that much (square to the edge), on top of the holder's CLEAR. The
    sharp bottom corners are trimmed by LABEL_FOOT_TRIM: the first layer squashes out a
    little ("elephant's foot"), and on a knife edge that bulge lands where the label rubs."""
    T, r = LABEL_T, LABEL_FOOT_TRIM
    W = LABEL_W - 2 * loosen * math.sqrt(2)
    pts = [(-W / 2 + r, 0), (W / 2 - r, 0), (W / 2 - r, r), (W / 2 - T, T), (-W / 2 + T, T), (-W / 2 + r, r)]
    plate = cq.Workplane("XZ").polyline(pts).close().extrude(-height)   # XZ extrudes along -Y; negative = +Y
    return plate, W
