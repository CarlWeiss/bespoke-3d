import cadquery as cq

from bespoke3d import Load, Param, Study, design, lowest_faces_facing


@design(
    title="Wall spice shelf",
    description="Screw-mounted shelf for inside a pantry door or wall, with a front rail and gussets.",
    params=[
        Param("length", "Length", 200, 80, 250, 5),
        Param("depth", "Shelf depth", 60, 35, 120, 5),
        Param("back_height", "Back height", 60, 30, 120, 5),
        Param("rail", "Front rail height", 20, 0, 50, 1),
        Param("thickness", "Plate thickness", 3, 2, 6, 0.2),
        Param("gusset", "Gusset size", 30, 0, 60, 1),
        Param("screw", "Screw diameter", 4, 3, 5, 0.5),
    ],
    study=Study(
        fixed=["<Y"],  # back face screwed to the wall/door
        loads=[Load("Jars on the shelf", lowest_faces_facing((0, 0, 1)), (0, 0, -1))],
        default_kg=3,
        note="Back screwed flat to a wall; jar weight spread over the shelf floor.",
        mesh_size=lambda p: 1.5 * p.thickness,
    ),
)
def build(p):
    L, Dp, Hb, t = p.length, p.depth, p.back_height, p.thickness
    if p.gusset >= min(Dp, Hb) - t:
        raise ValueError("Gussets must be smaller than the shelf depth and back height")

    back = cq.Workplane("XY").box(L, t, Hb, centered=(True, False, False))          # y 0..t
    # countersunk screw holes from the front, above the gussets
    zh = Hb - max(10, (Hb - p.gusset - t) / 2) if p.gusset else Hb - 12
    xs = [-(L / 2 - 25), L / 2 - 25] + ([0] if L > 180 else [])
    back = back.faces(">Y").workplane(centerOption="CenterOfBoundBox").pushPoints(
        [(x, -(zh - Hb / 2)) for x in xs]).cskHole(p.screw, p.screw * 2, 90)

    shelf = cq.Workplane("XY").box(L, Dp, t, centered=(True, False, False))          # floor
    body = back.union(shelf)
    if p.rail > 0:
        body = body.union(cq.Workplane("XY").box(L, t, p.rail + t, centered=(True, False, False))
                          .translate((0, Dp - t, 0)))

    if p.gusset > 0:
        g = p.gusset
        xs_g = [-(L / 2 - t / 2), L / 2 - t / 2] + ([0] if L > 160 else [])
        for x in xs_g:
            tri = (cq.Workplane("YZ").polyline([(t, t), (t, t + g), (t + g, t)]).close()
                   .extrude(t).translate((x - t / 2, 0, 0)))
            body = body.union(tri)
    # round the inside corner between back and floor: that's where bending stress peaks
    corner = (cq.selectors.BoxSelector((-L, t - 0.1, t - 0.1), (L, t + 0.1, t + 0.1))
              & cq.selectors.ParallelDirSelector(cq.Vector(1, 0, 0)))
    try:
        body = body.edges(corner).fillet(min(3, t))
    except Exception:
        pass  # fillet can fail where gussets cut the edge; shape is still valid without it
    return body
