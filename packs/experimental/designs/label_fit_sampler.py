import cadquery as cq

from _label_make import TEXT_PARAMS, make_label
from _label_spec import LABEL_H, LABEL_TAB
from bespoke3d import Param, design


@design(
    title="Label fit sampler",
    section="Pantry bin extras",
    easy=False,           # a test piece: Advanced mode only
    description="Full labels at several fit settings, printed together. Each has its fit value engraved "
                "on the back. Slide each into the holder (the Label fit test or a bin) and pick the one "
                "that slides in easily but doesn't rattle; then use that value in the Bin label's "
                "\"Fit: loosen edges by\". Every label is identical apart from its fit, so the fit is "
                "the only thing you're comparing. Print flat, text up, with the filament and settings "
                "you'll print labels with.",
    params=[
        Param("text", "Text (same on every label)", "RICE", kind="text",
              help='The wording on every sample label (all identical, so only the fit differs).'),
        Param("line2", "Second line (optional)", "", kind="text",
              help='An optional smaller second line.'),
        *TEXT_PARAMS,
        Param("start", "First label's fit value", 0.05, 0, 0.6, 0.05,
              help='Fit value of the first label; each next label is loosened by the step.'),
        Param("step", "Step between labels", 0.05, 0.05, 0.2, 0.05,
              help='How much looser each label is than the one before.'),
        Param("count", "Labels", 4, 2, 6, 1, "",
              help='How many labels to print.'),
    ],
)
def build(p):
    gap = 4
    pitch = LABEL_H + LABEL_TAB + gap
    solids = []
    for i in range(int(p.count)):
        s = round(min(p.start + i * p.step, 0.6), 2)
        lab = make_label(p.text, p.line2, p.size, p.relief, p.font, p.border, s, back_mark=True)
        solids += lab.translate((0, i * pitch, 0)).vals()
    return cq.Workplane("XY").add(cq.Compound.makeCompound(solids))
