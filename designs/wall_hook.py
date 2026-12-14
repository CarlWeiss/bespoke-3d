import cadquery as cq

from bespoke3d import Load, Param, Study, design, faces_in_box


@design(
    title="Wall hook",
    description="Screw-mounted coat hook. Countersunk holes on the front, flat back.",
    params=[
        Param("root_depth", "Arm depth at wall", 12, 6, 20, 1),
        Param("fillet", "Root fillet", 4, 0, 6, 0.5),
        Param("width", "Arm width", 12, 6, 20, 1),
        Param("plate_height", "Plate height", 76, 60, 110, 1),
        Param("plate_thickness", "Plate thickness", 5, 3, 8, 0.5),
        Param("screw", "Screw diameter", 4, 3, 5, 0.5),
    ],
    study=Study(
        fixed=["<Y"],  # back face screwed flat to the wall
        loads=[Load("Coat in cradle", faces_in_box((-50, 26, -9), (50, 36, 5), normal_not="X"), (0, 0, -1))],
        default_kg=5,
        note="Back face fixed to a rigid wall; load straight down in the cradle.",
    ),
)
def build(p):
    t = p.plate_thickness
    hole_z = p.plate_height / 2 - 10
    if hole_z - p.screw < 5 + p.root_depth + p.fillet:
        raise ValueError("Lower screw hole hits the arm: increase plate height or reduce arm depth/fillet")

    plate = cq.Workplane("XZ").rect(24, p.plate_height).extrude(-t).edges("|Y").fillet(4)
    plate = plate.faces(">Y").workplane().pushPoints([(0, hole_z), (0, -hole_z)]).cskHole(p.screw, p.screw * 2, 90)
    arm = (
        cq.Workplane("YZ")
        .moveTo(0, -5 - p.root_depth).lineTo(30, -13)
        .threePointArc((42, -1), (36, 14)).lineTo(30, 12)
        .threePointArc((34, 0), (28, -7))
        .lineTo(0, -5).close()
        .extrude(p.width).translate((-p.width / 2, 0, 0))
    )
    hook = plate.union(arm)
    if p.fillet > 0:
        root = (cq.selectors.BoxSelector((-p.width, t - 0.5, -6 - p.root_depth), (p.width, t + 0.5, -4))
                & cq.selectors.ParallelDirSelector(cq.Vector(1, 0, 0)))
        hook = hook.edges(root).fillet(p.fillet)
    return hook
