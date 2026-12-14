import cadquery as cq

from _label_spec import CLEAR, LABEL_H, LABEL_W, RAIL_W, label_rails
from bespoke3d import Param, design


@design(
    title="Label fit test",
    section="Pantry bin extras",
    easy=False,           # a test piece: Advanced mode only
    description="A short piece of bin wall with the label holder, to check that a printed label "
                "slides in and stays put before printing a full bin. Prints upright like the bin "
                "(the rails come out the same way). The clearance is engraved on the foot.",
    params=[
        Param("clear", "Sliding clearance", CLEAR, 0.1, 0.5, 0.05,
              help='Gap between the rails and the label. More is looser.'),
        Param("wall", "Wall thickness", 2, 1.2, 4, 0.2,
              help='Thickness of the test wall the rails sit on.'),
    ],
)
def build(p):
    w = LABEL_W + 2 * RAIL_W + 6          # wall width
    z0 = 6                                # label's bottom edge (room for the ledge's chamfer)
    h = z0 + LABEL_H + 3                  # wall height
    foot_d, foot_t = 22, 2.4

    # wall: outside face at y = 0 (where the rails go), thickness toward +Y
    wall = cq.Workplane("XY").box(w, p.wall, h, centered=(True, False, False))
    # foot behind the wall so it stands up on the bed and on a table
    foot = cq.Workplane("XY").box(w, foot_d, foot_t, centered=(True, False, False))
    part = wall.union(foot).union(label_rails(0, z0, p.clear))

    # engrave the clearance on top of the foot so test pieces can be told apart
    label = (cq.Workplane("XY").workplane(offset=foot_t - 0.6)
             .center(0, p.wall + (foot_d - p.wall) / 2)
             .text(f"{p.clear:.2f}", 8, 1, kind="bold", halign="center", valign="center"))
    return part.cut(label)
