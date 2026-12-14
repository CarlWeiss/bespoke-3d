import cadquery as cq

from _label_make import TEXT_PARAMS, make_label
from _label_spec import LABEL_H, LABEL_T, LABEL_TAB, LABEL_W
from bespoke3d import Param, design

MAX_LABELS = 12
COLUMNS = 3          # 3 x 4 = 12 labels takes about 252 x 110 mm of the bed


@design(
    title="Bin label",
    section="Pantry bin extras",
    description=f"Slide-in labels for the pantry bin's holder ({LABEL_W:g} x {LABEL_H:g} mm). Add a row per "
                "label to print a whole set at once. Prints flat, text up. Grooves on the front can match the bin's sides. For two-colour text, add a "
                f"filament change at the layer where the text starts ({LABEL_T:g} mm). The fit setting "
                "is engraved on the back.",
    params=[
        Param("labels", "Labels", [["RICE", ""]], 0, MAX_LABELS, 1, unit="", kind="text_list",
              options=["Text", "Second line (optional)"],
              help='One row per label: the main text and an optional smaller second line. Up to 12 print together as one set.'),
        *TEXT_PARAMS,
        Param("grooves", "Grooves on the front", 0, kind="toggle", unit="",
              help="Shallow vertical grooves across the face, like the bin's sides. The text and border stand on top of them."),
        Param("groove_spacing", "Groove spacing", 10, 5, 20, 0.5, needs="grooves",
              help="Adjusted slightly so the grooves sit evenly across the face."),
        # Printed test (PLA, H2D, 0.6 mm nozzle): 0.10 is a snug, good fit after a few push-ins.
        # Different nozzle/printer/filament? Use the "Label fit sampler" to find yours.
        Param("loosen", "Fit: loosen edges by", 0.1, 0, 0.6, 0.05,
              help='Makes the label slightly narrower so it slides in more easily. 0.10 fit well on your printer (0.6 nozzle); the Label fit sampler finds the right value for another setup.'),
        Param("back_mark", "Fit value on the back", 1, kind="toggle", unit="",
              help='Engraves the fit value on the back (hidden against the bin), so you can tell prints apart.'),
    ],
)
def build(p):
    rows = p.labels
    cols = min(COLUMNS, len(rows))
    px, py = LABEL_W + 4, LABEL_H + LABEL_TAB + 4          # spacing on the bed
    nrows = (len(rows) + cols - 1) // cols
    solids = []
    for i, (text, line2) in enumerate(rows):
        c, r = i % cols, i // cols
        x = (c - (cols - 1) / 2) * px                      # centre the set on the bed
        y = ((nrows - 1) - r) * py - (nrows - 1) * py / 2  # first label at the top
        lab = make_label(text, line2, p.size, p.relief, p.font, p.border, p.loosen, p.back_mark,
                         p.groove_spacing if p.grooves else 0)
        solids += lab.translate((x, y, 0)).vals()
    if len(solids) == 1:
        return cq.Workplane("XY").add(solids[0])
    return cq.Workplane("XY").add(cq.Compound.makeCompound(solids))
