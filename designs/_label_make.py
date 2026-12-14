"""Builds a finished slide-in label (plate, text, border, fit mark), shared by the
"Bin label" and "Label fit sampler" designs."""
import cadquery as cq

from _label_spec import LABEL_FOOT_TRIM, LABEL_H, LABEL_T, LABEL_TAB, label_plate
from bespoke3d import Param

# Only fonts tested to give clean 3D letters (Bahnschrift, a variable font, does not).
FONTS = ["Segoe UI", "Rockwell", "Trebuchet MS", "Verdana", "Calibri", "Tahoma", "Arial",
         "Arial Narrow", "Gill Sans Ultra Bold Condensed"]

# Text style settings every label design offers (the wording itself differs per design).
TEXT_PARAMS = [
    Param("size", "Max letter height", 11, 4, 16, 0.5,
              help='The tallest the letters can be. Long words are shrunk to fit the label.'),
    Param("relief", "Text height", 0.6, 0.2, 1.2, 0.2,
              help='How far the text stands up from the label face. For two-colour text, change filament at the layer where the text starts.'),
    Param("font", "Font", "Segoe UI", kind="choice", options=FONTS,
              help='Only fonts that were tested to give clean 3D letters.'),
    Param("border", "Border", 1, kind="toggle", unit="",
              help='A raised outline around the label face.'),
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
    """Raised text centred at (0, y), shrunk to fit inside max_w x max_h."""
    def make(sz):
        return (cq.Workplane("XY").workplane(offset=z)
                .text(txt, sz, depth + 0.05, font=font, kind="bold", halign="center", valign="center")
                .translate((0, y, 0)))
    t = make(size)
    bb = t.val().BoundingBox()
    scale = min(1.0, max_w / max(bb.xlen, 1e-6), max_h / max(bb.ylen, 1e-6))
    if scale < 0.999:
        t = make(size * scale * 0.98)
        bb = t.val().BoundingBox()
    # valign="center" centres the em box, not the ink: re-centre on the actual letters
    return t.translate((0, y - (bb.ymin + bb.ymax) / 2, 0))


def make_label(text, line2, size, relief, font, border, loosen, back_mark=True, grooves=0):
    """A finished label. Back face on z = 0 (printed face-down), slides along +Y.
    back_mark engraves the fit value ("loosen") into the back, readable from behind, so
    you can tell which fit a label was printed at; it's hidden against the bin."""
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

    face_w = W - 2 * T                                        # usable front face width
    inner_w, inner_h = face_w - 6, LABEL_H - 5                # keep text off the edges
    z = T - 0.05      # sink text/border slightly into the plate so the union is clean
    if grooves:
        plate = plate.cut(cq.Workplane("XY").add(front_grooves(face_w, T, grooves)))
        z -= GROOVE_DEPTH      # text and border stand up from the groove floor, so no letter bridges a groove
        relief += GROOVE_DEPTH
    line1, line2 = text.strip(), line2.strip()
    parts = []
    if line1 and line2:
        parts.append(fitted_text(line1, inner_w, inner_h * 0.58, size, relief, font, z, LABEL_H * 0.64))
        parts.append(fitted_text(line2, inner_w, inner_h * 0.34, size * 0.6, relief, font, z, LABEL_H * 0.26))
    elif line1 or line2:
        parts.append(fitted_text(line1 or line2, inner_w, inner_h, size, relief, font, z, LABEL_H / 2))

    if border:
        bw = 0.8
        ring = (cq.Workplane("XY").workplane(offset=z).center(0, LABEL_H / 2)
                .rect(face_w - 2, LABEL_H - 2).extrude(relief + 0.05)
                .cut(cq.Workplane("XY").workplane(offset=z).center(0, LABEL_H / 2)
                     .rect(face_w - 2 - 2 * bw, LABEL_H - 2 - 2 * bw).extrude(relief + 0.05))
                .edges("|Z").fillet(0.4))
        parts.append(ring)

    for part in parts:
        plate = plate.union(part, clean=True)

    if back_mark:
        # mirrored, so it reads the right way round when you turn the label over
        mark = (cq.Workplane("XY").workplane(offset=-0.05)
                .text(f"FIT {loosen:.2f}", 5, MARK_DEPTH + 0.05, font="Arial", kind="bold",
                      halign="center", valign="center")
                .mirror("YZ").translate((0, LABEL_H / 2, 0)))
        plate = plate.cut(mark)
    return plate
