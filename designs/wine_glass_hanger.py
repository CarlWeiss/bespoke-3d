import math

import cadquery as cq

from bespoke3d import Load, Param, Study, design, faces_in_box

MIDDLE, EDGE = "Middle rail (T)", "Edge rail (L)"


def reach(p):
    """How far each flange sticks out past the web: wide enough that a glass foot fits
    between the webs of two neighbouring rails, with the slot gap between the flange tips."""
    return (p.foot + p.clearance - p.gap) / 2


def screw_positions(p):
    """Evenly spaced along the rail, p.inset from each end, no more than p.spacing apart."""
    span = p.length - 2 * p.inset
    n = max(2, math.ceil(span / p.spacing) + 1)
    return [p.inset + span * i / (n - 1) for i in range(n)]


def rows():
    return [("Rail spacing, center to center", "", {"web": 1, "foot": 1, "clearance": 1}),
            ("Gap between flange tips (stem slot)", "", {"gap": 1}),
            ("Room for the glass foot (height)", "", {"pocket": 1})]


@design(
    title="Wine glass rail",
    inside={"after": "clearance", "rows": rows()},
    description="Under-cabinet stemware rail that screws up into the underside of a cabinet or shelf. "
                "Mount several side by side: glasses slide in upside down, stem in the slot between two rails, "
                "foot resting on the flanges. Use Middle rails between rows and Edge rails at the two outsides. "
                "Prints as it hangs (flange on the bed) with no supports; screws go up through the web from below.",
    params=[
        Param("style", "Rail", MIDDLE, kind="choice", options=[MIDDLE, EDGE], unit="",
              help="Middle: flanges both sides, carries two rows of glasses. Edge: flange on one side only, "
                   "for the outside of the rack (or a single row along a wall)."),
        Param("length", "Length (front to back)", 250, 80, 340, 5,
              help="About the depth of the cabinet. Longer than the bed? Print two and butt them end to end."),
        Param("foot", "Largest glass foot diameter", 80, 50, 120, 1,
              help="Measure the widest foot of the glasses you'll hang. Sets how wide the flanges are."),
        Param("gap", "Stem slot gap", 14, 8, 25, 0.5,
              help="Between the flange tips of two rails. A few mm wider than your thickest stem, "
                   "narrower than the foot by a good margin."),
        Param("clearance", "Side clearance for the foot", 4, 1, 15, 0.5,
              help="Extra room across the pocket so feet slide freely past the webs."),
        Param("pocket", "Room for the foot (height)", 12, 6, 30, 0.5,
              help="Between the flange and the cabinet. Glass feet are usually 3-6 mm thick; "
                   "leave room to tip them in and out."),
        Param("flange", "Flange thickness", 4, 3, 10, 0.5,
              help="What the glass feet rest on. Thicker is stiffer at the tips."),
        Param("web", "Web width", 16, 12, 30, 0.5,
              help="The upright part that screws to the cabinet. Must fit the screw head's counterbore."),
        Param("screw", "Screw diameter", 4, 3, 6, 0.5,
              help="#8 wood screw ~ 4 mm, #6 ~ 3.5 mm. Holes are 0.5 mm over, with a counterbore for the head "
                   "from below."),
        Param("seat", "Material under the screw head", 6, 3, 15, 0.5, advanced=True,
              help="The counterbore stops this far below the mounting face, so screws need to be about "
                   "this + 15 mm long to bite into the wood."),
        Param("spacing", "Max screw spacing", 110, 40, 200, 5, advanced=True),
        Param("inset", "First screw from each end", 25, 12, 60, 1, advanced=True),
        Param("stop", "Stop at the back end", 1, kind="toggle", unit="",
              help="A wall across the back of the pockets so glasses can't slide out the back."),
        Param("stop_wall", "Back stop thickness", 3, 2, 8, 0.5, needs="stop"),
    ],
    study=Study(
        fixed=[">Z"],    # mounting face screwed to the cabinet
        loads=[Load("Glass feet on the flange tips",
                    lambda s, p: faces_in_box((-500, -1, p.flange - 0.1), (500, p.length + 1, p.flange + 0.1),
                                              normal=(0, 0, 1))(s), (0, 0, -1))],
        default_kg=3,
        note="Top of the web screwed to the cabinet; glass weight pressing down on the flanges.",
    ),
)
def build(p):
    r = reach(p)
    if r < 8:
        raise ValueError("Flanges would be under 8 mm: the foot must be well wider than the stem slot gap")
    head = 2 * p.screw + 1            # counterbore for a flat or pan head
    if p.web < head + 3:
        raise ValueError(f"Web too narrow for a {p.screw:g} mm screw's head: make it at least {head + 3:g} mm")
    if p.length < 2 * p.inset + 10:
        raise ValueError("Rail too short for screws that far from the ends")
    height = p.flange + p.pocket
    if p.seat > height - 3:
        raise ValueError("Material under the screw head is more than the rail is tall")

    w2 = p.web / 2
    x0 = -w2 if p.style == EDGE else -(w2 + r)       # flange from x0 to x1, web centred on x = 0
    x1 = w2 + r

    rail = cq.Workplane("XY").box(x1 - x0, p.length, p.flange, centered=False).translate((x0, 0, 0))
    # round the flange tips in plan so stems find the slot, and along their edges so they're kind to glass
    rail = rail.edges("|Z").fillet(min(8, r - 1))
    web = cq.Workplane("XY").box(p.web, p.length, height, centered=False).translate((-w2, 0, 0))
    rail = rail.union(web)
    fillet = min(2.5, p.pocket / 3)
    root = cq.selectors.BoxSelector((-w2 - 0.5, -1, p.flange - 0.5), (w2 + 0.5, p.length + 1, p.flange + 0.5))
    rail = rail.edges(root).edges("|Y").fillet(fillet)

    if p.stop:
        stop = (cq.Workplane("XY").box(x1 - x0 - 2, p.stop_wall, height, centered=False)
                .translate((x0 + 1, p.length - p.stop_wall, 0)))
        rail = rail.union(stop)

    # screw holes straight up through the web: counterbore from the bottom, 45 deg cone up to the
    # clearance hole (self-supporting, nothing to bridge), clearance hole out the top
    hole, cb_top = p.screw + 0.5, height - p.seat
    cone_top = cb_top + (head - hole) / 2
    if cone_top > height - 1.5:
        raise ValueError("Not enough material under the screw head: increase it in Advanced")
    cutter = (cq.Workplane("XZ").polyline([(0, -1), (head / 2, -1), (head / 2, cb_top), (hole / 2, cone_top),
                                           (hole / 2, height + 1), (0, height + 1)]).close()
              .revolve(360, (0, 0, 0), (0, 1, 0)))
    for y in screw_positions(p):
        rail = rail.cut(cutter.translate((0, y, 0)))
    return rail
