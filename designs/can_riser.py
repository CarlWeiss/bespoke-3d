import cadquery as cq

from bespoke3d import Load, Param, Study, design, faces_facing


@design(
    title="Tiered can riser",
    description="Stepped shelf riser so back-row cans stay visible. Hollow underneath with internal ribs; small lips stop cans sliding off.",
    params=[
        Param("width", "Width", 200, 80, 250, 5),
        Param("tiers", "Tiers", 3, 2, 4, 1, ""),
        Param("step_depth", "Step depth", 70, 50, 100, 5),
        Param("step_height", "Step height", 35, 20, 60, 5),
        Param("wall", "Wall thickness", 2.4, 1.2, 5, 0.2),
        Param("ribs", "Internal ribs", 2, 0, 6, 1, ""),
        Param("lip", "Front lip height", 3, 0, 8, 1),
    ],
    study=Study(
        fixed=["<Z"],  # bottom edges of walls and ribs resting on the shelf
        loads=[Load("Cans on the steps", faces_facing((0, 0, 1), z_min=1), (0, 0, -1))],
        default_kg=6,
        note="Riser on a flat shelf; weight of cans spread over all step tops.",
        mesh_size=lambda p: 1.5 * p.wall,
    ),
)
def build(p):
    n, sd, sh, t, W = int(p.tiers), p.step_depth, p.step_height, p.wall, p.width
    L = n * sd
    if sh <= t + 2 or sd <= 2 * t + 5:
        raise ValueError("Steps are too small for this wall thickness")

    # stair outline in the YZ plane (front at y=0, back at y=L)
    outer = [(0, 0), (L, 0)]
    for k in range(n, 0, -1):
        outer += [(k * sd, k * sh), ((k - 1) * sd, k * sh)]
    # cavity outline: everything moved in by the wall thickness, open at the bottom
    inner = [(t, -1), (L - t, -1), (L - t, n * sh - t)]
    for k in range(n, 0, -1):
        inner += [((k - 1) * sd + t, k * sh - t)]
        if k > 1:
            inner += [((k - 1) * sd + t, (k - 1) * sh - t)]
    inner += [(t, -1)]

    body = cq.Workplane("YZ").polyline(outer).close().extrude(W).translate((-W / 2, 0, 0))

    ribs = int(p.ribs)
    bays = ribs + 1
    bay_w = (W - (ribs + 2) * t) / bays
    if bay_w < 10:
        raise ValueError("Too many ribs for this width")
    for i in range(bays):
        x0 = -W / 2 + t + i * (bay_w + t)
        cavity = cq.Workplane("YZ").polyline(inner[:-1]).close().extrude(bay_w).translate((x0, 0, 0))
        body = body.cut(cavity)

    if p.lip > 0:
        for k in range(1, n + 1):
            lip = cq.Workplane("XY").box(W, 2, p.lip, centered=(True, False, False)).translate((0, (k - 1) * sd, k * sh))
            body = body.union(lip)
    return body
