"""Builds a finished slide-in label (plate, text, border, fit mark), shared by the
"Container label" and "Label fit sampler" designs."""
import math

import cadquery as cq

from _label_spec import LABEL_FOOT_TRIM, LABEL_H, LABEL_T, LABEL_TAB, label_plate
from bespoke3d import Param, layers, nozzle

# Only fonts tested to give clean 3D letters (Bahnschrift, a variable font, does not).
FONTS = ["Segoe UI", "Rockwell", "Trebuchet MS", "Verdana", "Calibri", "Tahoma", "Arial",
         "Arial Narrow", "Gill Sans Ultra Bold Condensed"]

ONE_LAYER = lambda z: z.layer      # (layers(0.2) would be none at all on a 0.8 mm nozzle)

# Text style settings every label design offers (the wording itself differs per design).
TEXT_PARAMS = [
    Param("size", "Max letter height", 11, 4, 16, 0.5,
              help='The tallest the letters can be. Long words are shrunk to fit the label.'),
    Param("relief", "Text height", layers(0.6), ONE_LAYER, layers(1.2), ONE_LAYER,
              help='How far raised text stands up from the label face, in whole layers.'),
    Param("font", "Font", "Segoe UI", kind="choice", options=FONTS,
              help='Only fonts that were tested to give clean 3D letters.'),
    Param("border", "Border", 1, kind="toggle", unit="",
              help='An outline around the label face, raised or embedded like the text.'),
]

MARK_DEPTH = 0.4      # fit mark engraved this deep into the back (2 layers at 0.2)
GROOVE_R, GROOVE_DEPTH = 2.5, 0.6   # same round-bottomed grooves as the pantry bin's sides (about 3.2 mm wide)


def front_grooves(face_w, top_z, spacing):
    """Vertical round-ended grooves across the label face, like the bin's sides, inside the border."""
    r, y0, y1 = GROOVE_R, 3.5, LABEL_H - 3.5          # ends stay clear of the border
    span = face_w / 2 - 3 - GROOVE_R * 0.65            # outermost groove clear of the border
    n = max(1, round(2 * span / spacing))
    zc = top_z + r - GROOVE_DEPTH
    rod = (cq.Solid.makeCylinder(r, y1 - y0, cq.Vector(0, y0, zc), cq.Vector(0, 1, 0))
           .fuse(cq.Solid.makeSphere(r, cq.Vector(0, y0, zc)))
           .fuse(cq.Solid.makeSphere(r, cq.Vector(0, y1, zc))))
    return cq.Compound.makeCompound([rod.translate(cq.Vector(-span + i * 2 * span / n, 0, 0)) for i in range(n + 1)])


def fitted_text(txt, max_w, max_h, size, depth, font, z, y):
    """Text standing `depth` up from z, centred at (0, y), shrunk to fit inside max_w x max_h."""
    def make(sz):
        return (cq.Workplane("XY").workplane(offset=z)
                .text(txt, sz, depth, font=font, kind="bold", halign="center", valign="center")
                .translate((0, y, 0)))
    t = make(size)
    bb = t.val().BoundingBox()
    scale = min(1.0, max_w / max(bb.xlen, 1e-6), max_h / max(bb.ylen, 1e-6))
    if scale < 0.999:
        t = make(size * scale * 0.98)
        bb = t.val().BoundingBox()
    # valign="center" centres the em box, not the ink: re-centre on the actual letters
    return t.translate((0, y - (bb.ymin + bb.ymax) / 2, 0))


def _plate(loosen):
    """The plate with its pull tab's corners rounded, and the width of its front face."""
    T, H = LABEL_T, LABEL_H + LABEL_TAB
    plate, W = label_plate(H, loosen)
    # round the two top corners of the pull tab (the sloped edges at the top end)
    # (z from the foot trim up: only the sloped edges, not the short trimmed ones below them)
    zlo = LABEL_FOOT_TRIM + 0.05
    corners = (cq.selectors.BoxSelector((W / 2 - T - 0.2, H - 0.1, zlo), (W / 2 + 0.2, H + 0.1, T + 0.1))
               + cq.selectors.BoxSelector((-W / 2 - 0.2, H - 0.1, zlo), (-W / 2 + T + 0.2, H + 0.1, T + 0.1)))
    try:
        plate = plate.edges(corners).fillet(1.2)
    except Exception:
        pass  # square corners still work
    return plate, W - 2 * T


def _lettering(text, line2, size, font, border, face_w, z, height, edge=1.0, border_w=0.8):
    """The text and border as a list of shapes, standing `height` up from z. The border is border_w wide and
    `edge` in from the edge of the face."""
    inner_w, inner_h = face_w - 6, LABEL_H - 5                # keep text off the edges
    line1, line2 = text.strip(), line2.strip()
    parts = []
    if line1 and line2:
        parts.append(fitted_text(line1, inner_w, inner_h * 0.58, size, height, font, z, LABEL_H * 0.64))
        parts.append(fitted_text(line2, inner_w, inner_h * 0.34, size * 0.6, height, font, z, LABEL_H * 0.26))
    elif line1 or line2:
        parts.append(fitted_text(line1 or line2, inner_w, inner_h, size, height, font, z, LABEL_H / 2))
    if border:
        w, h = face_w - 2 * edge, LABEL_H - 2 * edge
        at = cq.Workplane("XY").workplane(offset=z).center(0, LABEL_H / 2)
        parts.append(at.rect(w, h).extrude(height)
                     .cut(at.rect(w - 2 * border_w, h - 2 * border_w).extrude(height))
                     .edges("|Z").fillet(0.4))
    return parts


def _engrave_fit(plate, loosen):
    """The fit value in the back, mirrored, so it reads the right way round when you turn the label over."""
    return plate.cut(cq.Workplane("XY").workplane(offset=-0.05)
                     .text(f"FIT {loosen:.2f}", 5, MARK_DEPTH + 0.05, font="Arial", kind="bold",
                           halign="center", valign="center")
                     .mirror("YZ").translate((0, LABEL_H / 2, 0)))


def make_label(text, line2, size, relief, font, border, loosen, back_mark=True, grooves=0):
    """A finished label in one color, its text raised. Back face on z = 0 (printed face-down), slides along +Y.
    back_mark engraves the fit value ("loosen") into the back, readable from behind, so
    you can tell which fit a label was printed at; it's hidden against the bin."""
    plate, face_w = _plate(loosen)
    z = LABEL_T - 0.05      # sink text/border slightly into the plate so the union is clean
    if grooves:
        plate = plate.cut(cq.Workplane("XY").add(front_grooves(face_w, LABEL_T, grooves)))
        z -= GROOVE_DEPTH      # text and border stand up from the groove floor, so no letter bridges a groove
        relief += GROOVE_DEPTH
    for part in _lettering(text, line2, size, font, border, face_w, z, relief + 0.05):
        plate = plate.union(part, clean=True)
    return _engrave_fit(plate, loosen) if back_mark else plate


def groove_sink():
    """How far down lettering of its own color starts in a grooved face: the fewest whole layers that pass the
    groove floor, so every letter sits in a flat-bottomed pocket."""
    layer = nozzle().layer
    return math.ceil((GROOVE_DEPTH + 0.05) / layer) * layer


def two_color_label(text, line2, size, height, font, border, loosen, back_mark=True, grooves=0, embedded=True):
    """A label as two bodies that meet exactly: (label, lettering), placed as make_label does. The lettering is None
    when there's no text or border. Embedded: `height` deep in a pocket, flush with the face. Otherwise it stands
    `height` up from the face."""
    line = nozzle().line
    plate, face_w = _plate(loosen)
    sink = height if embedded else 0
    if grooves:
        plate = plate.cut(cq.Workplane("XY").add(front_grooves(face_w, LABEL_T, grooves)))
        sink = max(sink, groove_sink())
    # the border, and the strip of face outside it, in whole lines (about 0.8 and 1 mm)
    whole = lambda mm: max(1, round(mm / line)) * line
    parts = _lettering(text, line2, size, font, border, face_w, LABEL_T - sink, sink + (0 if embedded else height),
                       whole(1.0), whole(0.8))
    if back_mark:
        plate = _engrave_fit(plate, loosen)
    letters = [s for part in parts for v in part.vals() for s in v.Solids()]
    if not letters:
        return plate, None
    # (fused: in some fonts neighboring letters touch or overlap)
    ink = letters[0].fuse(*letters[1:]).clean() if len(letters) > 1 else letters[0]
    return (plate.cut(cq.Workplane("XY").add(ink)) if sink else plate), cq.Workplane("XY").add(ink)
