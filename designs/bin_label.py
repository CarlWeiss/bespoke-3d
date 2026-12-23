from dataclasses import replace

import cadquery as cq

from _label_make import ONE_LAYER, TEXT_PARAMS, make_label, two_color_label
from _label_spec import LABEL_H, LABEL_T, LABEL_TAB, LABEL_W
from bespoke3d import Param, design, layers, reuse
from bespoke3d.pieces import Piece

MAX_LABELS = 12
COLUMNS = 3          # 3 x 4 = 12 labels takes about 252 x 110 mm of the bed

ONE_COLOR, RAISED, EMBEDDED = LETTERING = ["Raised, one color", "Raised, two colors", "Embedded, two colors"]
TWO_COLORS = f"lettering={RAISED} | lettering={EMBEDDED}"

# How the lettering is made, then the shared text settings: the height only matters when it's raised
LETTERING_PARAMS = [
    Param("lettering", "Lettering", EMBEDDED, kind="choice", options=LETTERING,
          help="How the text and border are made. Embedded: set into the face and flush with it. In two colors, each "
               "label goes to Bambu Studio as one object with two parts, the label and its lettering, each on its "
               "own filament."),
    Param("face_down", "Print face down", 1, kind="toggle", unit="", needs=f"lettering={EMBEDDED}",
          help="The face prints on the build plate, so it takes the plate's finish and only the first few layers "
               "change filament. The view still shows the label face up; it's turned over on its way to the slicer. "
               "Off: it prints face up, and the changes come in the last few layers."),
    Param("depth", "Lettering depth", layers(0.6), ONE_LAYER, layers(0.8), ONE_LAYER,
          needs=f"lettering={EMBEDDED}",
          help="How deep the lettering goes into the face, in whole layers. Deeper hides the label's color better "
               "behind light letters; shallower means fewer filament changes. With grooves on it goes at least just "
               "past them."),
    Param("label_filament", "Label's filament", 1, 1, 16, 1, unit="", needs=TWO_COLORS, advanced=True,
          help="The slicer's filament (AMS slot) for the label itself: 1 is the first in Bambu Studio's list."),
    Param("letter_filament", "Lettering's filament", 2, 1, 16, 1, unit="", needs=TWO_COLORS, advanced=True,
          help="The slicer's filament (AMS slot) for the text and border: 2 is the second in Bambu Studio's list. "
               "Use the same kind of plastic as the label (PLA with PLA), so they stick together."),
    *(replace(q, needs=f"lettering={ONE_COLOR} | lettering={RAISED}") if q.name == "relief" else q
      for q in TEXT_PARAMS),
]


def adjust(p):
    notes = []
    if p.lettering == EMBEDDED and p.label_filament == p.letter_filament:
        notes.append("The label and its lettering are on the same filament, so embedded lettering won't show")
    if p.lettering == EMBEDDED and p.face_down and p.grooves:
        notes.append("Face down, the grooves print as small bridges over the plate and can come out rough: turn "
                     "Print face down off for clean ones")
    return notes


def spots(n):
    """Where each of n labels goes: up to COLUMNS across, the first at the top left, centred on the bed."""
    cols = min(COLUMNS, n)
    px, py = LABEL_W + 4, LABEL_H + LABEL_TAB + 4
    nrows = (n + cols - 1) // cols
    return [((i % cols - (cols - 1) / 2) * px, (nrows - 1 - i // cols) * py - (nrows - 1) * py / 2) for i in range(n)]


# Labels are remembered (reuse) and placed without copying them, so changing one label of a sheet only makes that one
# again: a full sheet takes many seconds from scratch.
def placed(label, x, y, turned=False):
    """A label or its lettering, at (x, y) on the sheet. Turned: face down, half a turn about its long middle line (not
    mirrored, so the text still reads right)."""
    at = cq.Location(cq.Vector(x, y, 0))
    if turned:
        at = at * cq.Location(cq.Vector(0, 0, LABEL_T), cq.Vector(0, 1, 0), 180)
    return cq.Workplane("XY").add([s.moved(at) for s in label.vals()])


def two_color_labels(p):
    """Each label's (body, lettering or None), all at the origin."""
    embedded = p.lettering == EMBEDDED
    return [reuse(two_color_label, text, line2, p.size, p.depth if embedded else p.relief, p.font, p.border,
                  p.loosen, p.back_mark, p.groove_spacing if p.grooves else 0, embedded) for text, line2 in p.labels]


def pieces(p):
    """In two colors: each label as one object for the slicer, made of the label and its lettering. (In one color
    the sheet is a single object, so there are no pieces.)"""
    if p.lettering == ONE_COLOR:
        return None
    turned = p.lettering == EMBEDDED and p.face_down
    out = []
    for i, ((x, y), row, bodies) in enumerate(zip(spots(len(p.labels)), p.labels, two_color_labels(p)), 1):
        words = "".join(c for c in " ".join(row) if c.isprintable()).strip()
        name = " ".join(filter(None, ["Label", str(i) if len(p.labels) > 1 else "", words]))
        for part, shape, filament in zip(("label", "lettering"), bodies, (p.label_filament, p.letter_filament)):
            if shape is None:
                continue
            out.append(Piece(f"{name} - {part}", placed(shape, x, y), export=placed(shape, x, y, turned),
                             group=name, filament=int(filament)))
    return out


@design(
    title="Container label",
    description=f"Slide-in labels for the Container's label holder ({LABEL_W:g} x {LABEL_H:g} mm). Add a row per "
                "label to print a whole set at once. The lettering is embedded flush with the face in a second color, "
                "and the label prints face down for a smooth face. It can also be raised, in one color or two. "
                "Grooves on the front can match the container's sides. The fit setting is engraved on the back.",
    adjust=adjust,
    pieces=pieces,
    params=[
        Param("labels", "Labels", [["RICE", ""]], 0, MAX_LABELS, 1, unit="", kind="text_list",
              options=["Text", "Second line (optional)"],
              help='One row per label: the main text and an optional smaller second line. Up to 12 print together as one set.'),
        *LETTERING_PARAMS,
        Param("grooves", "Grooves on the front", 0, kind="toggle", unit="",
              help="Shallow vertical grooves across the face, like the container's sides. Raised lettering stands on top of them; embedded lettering fills them where it crosses."),
        Param("groove_spacing", "Groove spacing", 10, 5, 20, 0.5, needs="grooves",
              help="Adjusted slightly so the grooves sit evenly across the face."),
        # Printed test (PLA, H2D, 0.6 mm nozzle): 0.10 is a snug, good fit after a few push-ins.
        # Different nozzle/printer/filament? Use the "Label fit sampler" to find yours.
        Param("loosen", "Fit: loosen edges by", 0.1, 0, 0.6, 0.05,
              help='Makes the label slightly narrower so it slides in more easily. 0.10 fit well on your printer (0.6 nozzle); the Label fit sampler finds the right value for another setup.'),
        Param("back_mark", "Fit value on the back", 1, kind="toggle", unit="",
              help='Engraves the fit value on the back (hidden against the container), so you can tell prints apart.'),
    ],
)
def build(p):
    if p.lettering == ONE_COLOR:
        labels = [reuse(make_label, text, line2, p.size, p.relief, p.font, p.border, p.loosen, p.back_mark,
                        p.groove_spacing if p.grooves else 0) for text, line2 in p.labels]
    else:           # the two bodies side by side, as pieces() sends them
        labels = [cq.Workplane("XY").add([s for b in bodies if b is not None for s in b.vals()])
                  for bodies in two_color_labels(p)]
    solids = [s for lab, (x, y) in zip(labels, spots(len(labels))) for s in placed(lab, x, y).vals()]
    if len(solids) == 1:
        return cq.Workplane("XY").add(solids[0])
    return cq.Workplane("XY").add(cq.Compound.makeCompound(solids))
