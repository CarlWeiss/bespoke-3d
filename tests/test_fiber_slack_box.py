"""The fiber slack box: whole parts, a lid that fits, room for the coil and the coupler.  python -m unittest"""
import json
import math
import unittest
from unittest.mock import patch

import cadquery as cq

from bespoke3d import NOZZLES, build_shape, get_setup, load_designs, select_faces

PLAIN, COUPLER = "Plain cable exit", "Coupler"


class SlackBox(unittest.TestCase):
    def setUp(self):
        self.setup_ = {**get_setup(), "nozzle": 0.4, "packs": {"cable_organizers": True}}
        p = patch("bespoke3d.get_setup", lambda: dict(self.setup_))
        p.start()
        self.addCleanup(p.stop)
        self.box = load_designs()["fiber_slack_box"]
        self.size = self.box.build.__globals__["size"]

    def parts(self, **values):
        p = self.box.resolve(values)
        out = {q.name: q for q in self.box.pieces(p)}
        for q in out.values():
            self.assertTrue(q.shape.val().isValid(), (q.name, values))
            if q.name != "Lid text":
                self.assertEqual(q.shape.solids().size(), 1, (q.name, values))
            on_bed = (q.shape if q.export is None else q.export).val().BoundingBox()
            self.assertAlmostEqual(on_bed.zmin, 0, 3)
        return p, self.size(p), out

    def check(self, **values):
        p, s, out = self.parts(**values)
        clash = out["Box"].shape.intersect(out["Lid"].shape)
        self.assertLess(sum(v.Volume() for v in clash.solids().vals()), 0.01, values)
        self.assertGreaterEqual(s["band"] * (p.inside - 4.5) * 0.5 + 1e-6, s["turns"] * p.cables * p.cable ** 2)
        return p, s, out

    def test_nozzles(self):
        for nozzle in NOZZLES:
            self.setup_["nozzle"] = nozzle
            for exit in (PLAIN, COUPLER):
                with self.subTest(nozzle=nozzle, exit=exit):
                    _, s, _ = self.check(exit=exit)
                    self.assertLessEqual(s["panel"], 1.7)
                    self.assertGreater(s["panel"], 1)

    def test_sizes(self):
        for exit in (PLAIN, COUPLER):
            for v in ({"slack": 1, "cable": 0.9, "bend": 10, "inside": 14}, {"slack": 30, "cable": 3, "cables": 2, "bend": 60},
                      {"cable": 6, "slack": 10, "inside": 50}, {"screw": 5, "straight": 20, "wall": 4, "floor": 5}):
                with self.subTest(exit=exit, **v):
                    self.check(exit=exit, **v)

    def test_lid_locks(self):
        """Lifted 1 mm, every hook meets the box; the springs have room to bend in until the hooks clear it."""
        def overlap(box, lid):
            return [v.Volume() for v in box.intersect(lid).solids().vals()]

        def slab(x0, x1, y, wide, z0, z1):
            return cq.Workplane("XY").box(x1 - x0, wide, z1 - z0).translate(((x0 + x1) / 2, y, (z0 + z1) / 2))

        for nozzle in NOZZLES:
            self.setup_["nozzle"] = nozzle
            for v in ({}, {"exit": COUPLER}, {"inside": 14, "slack": 1, "cable": 0.9, "bend": 10}, {"fit": 0.4}, {"wall": 4},
                      {"bend": 50, "cable": 4}):
                with self.subTest(nozzle=nozzle, **v):
                    p, s, out = self.check(**v)
                    c, box, lid, rim = s["clip"], out["Box"].shape, out["Lid"].shape, s["rim"]
                    self.assertGreaterEqual(c["hook"], 0.4 if v.get("bend") == 10 else 1)
                    self.assertEqual(len(c["ys"]), 2 if v.get("bend") == 50 else 1)
                    for side in (-1, 1):
                        for y in c["ys"]:
                            x0, x1 = sorted((side * (s["half"] - p.fit - c["t"] - 0.01), side * (s["half"] + 3)))
                            spring = lid.intersect(slab(x0, x1, y, c["span"] - 0.02, rim - 20, rim - 0.01))
                            self.assertEqual(spring.solids().size(), 1)
                            self.assertAlmostEqual(spring.val().BoundingBox().zmax, rim - 1.2, 3)       # free of the lid
                            self.assertGreater(sum(overlap(box, spring.translate((0, 0, 1)))), 0.5)
                            for up in (0, 1, 3, 6):
                                bent = spring.translate((-side * (c["hook"] + 0.02), 0, up))
                                self.assertLess(sum(overlap(box, bent)), 0.01, up)
        self.setup_["nozzle"] = 0.4
        self.check(clips=0)

    def test_screws_either_way(self):
        """A pair up and down and a pair side to side, each with a clear way in for the screw and its driver."""
        spots = self.box.build.__globals__["screw_spots"]
        for v in ({}, {"bend": 50, "cable": 4}, {"exit": COUPLER, "screw": 5}, {"bend": 60, "wall": 4, "straight": 100}, {"bend": 20}):
            with self.subTest(**v):
                p, s, out = self.check(**v)
                at = spots(p)
                self.assertEqual(len(at), 4)
                for x, y, _ in at:
                    way = cq.Workplane("XY").circle(p.screw / 2).extrude(p.floor + 5).union(
                        cq.Workplane("XY").circle(p.screw).extrude(s["rim"]).translate((0, 0, p.floor + 2))).translate((x, y, 0))
                    self.assertLess(sum(v.Volume() for v in way.intersect(out["Box"].shape).solids().vals()), 0.01, (x, y))
        p = self.box.resolve({"bend": 50, "cable": 4})
        at = spots(p)
        self.assertAlmostEqual(at[1][1], at[3][0])          # a square pattern, for this one
        self.assertEqual(len(spots(self.box.resolve({"bend": 10}))), 1)

    def test_cable_path_is_clear(self):
        """The cable drops in from above and runs straight from the slot to the coil; the coil's space is empty."""
        p, s, out = self.check(knock=0)
        box, r = out["Box"].shape, p.cable / 2
        z = p.floor + 5 + r + 0.3
        for x in (-s["x"], s["x"]):
            run = cq.Workplane("XZ", origin=(x, -5, z)).circle(r).extrude(-s["bottom"] + 10)
            for part in out.values():
                self.assertFalse(run.intersect(part.shape).solids().vals(), (x, part.name))
        ways = [at for wall, at in self.box.build.__globals__["ways_in"](p, s) if wall == "right"]
        self.assertEqual(len(ways), 2)
        for y in ways:                      # in from the right, under the lid's clips
            run = cq.Workplane("YZ", origin=(p.straight / 2 + 10, y, z)).circle(r).extrude(s["half"] + 10 - p.straight / 2)
            for part in out.values():
                self.assertFalse(run.intersect(part.shape).solids().vals(), (y, part.name))
        mid, h = p.bend + s["band"] - r - 0.1, 3
        ring = cq.Workplane("XY").slot2D(p.straight + 2 * mid, 2 * mid).slot2D(p.straight + 2 * p.bend + 0.2, 2 * p.bend + 0.2)
        ring = ring.extrude(h).translate((0, 0, p.floor + 0.1))
        self.assertLess(sum(v.Volume() for v in ring.intersect(box).solids().vals()), 1)

    def test_knockouts(self):
        """Every way in is closed by a thin panel that fills its slot, free along its top edge."""
        self.assertEqual(self.box.slicer_for({}), {"wall_generator": "arachne"})
        self.assertEqual(self.box.slicer_for({"knock": 0}), {})
        for nozzle in NOZZLES:
            self.setup_["nozzle"] = nozzle
            for exit, count in ((PLAIN, {"bottom": 2, "right": 2}), (COUPLER, {"bottom": 1, "right": 1, "top": 2, "left": 2})):
                with self.subTest(nozzle=nozzle, exit=exit):
                    p = self.box.resolve({"exit": exit, "part": "Box"})
                    shut, open_ = (build_shape(self.box, {"exit": exit, "part": "Box", "knock": k}) for k in (p.knock, 0))
                    s = self.size(p)
                    panels = shut.cut(open_).solids().vals()
                    walls = []
                    self.assertLess(p.knock, 0.9)                       # breaks out, or cuts with a utility knife
                    for v in panels:
                        b = v.BoundingBox()
                        thin, wide = sorted((b.xlen, b.ylen))
                        self.assertAlmostEqual(thin, p.knock, 2)
                        self.assertAlmostEqual(b.zmax, s["rim"], 2)
                        self.assertAlmostEqual(wide, s["slot"], 1)
                        walls += [w for w, on in (("bottom", b.ymax < s["bottom"]), ("top", b.ymin > s["top"]),
                                                  ("right", b.xmin > s["half"]), ("left", b.xmax < -s["half"])) if on]
                    self.assertEqual({w: walls.count(w) for w in walls}, count)
                    self.assertEqual(len(walls), len(panels))
        self.setup_["nozzle"] = 0.4
        self.assertEqual(len(self.box.build.__globals__["ways_in"](p := self.box.resolve({"inside": 14}), self.size(p))), 2)

    def test_knockout_test_piece(self):
        """A small piece with one closed slot of each thickness, the default among them."""
        part = "Knockout test"
        self.assertEqual(self.box.slicer_for({"part": part, "knock": 0}), {"wall_generator": "arachne"})
        for nozzle, count in ((0.2, 3), (0.4, 3), (0.6, 2), (0.8, 2)):
            self.setup_["nozzle"] = nozzle
            for v in ({}, {"cable": 6, "wall": 4}, {"cable": 0.9, "exit": COUPLER}):
                with self.subTest(nozzle=nozzle, **v):
                    p, s, out = self.parts(part=part, **v)
                    shape, sizes = out[part].shape, self.box.build.__globals__["knock_sizes"]()
                    self.assertEqual(len(sizes), count)
                    self.assertIn(self.box.resolve({}).knock, sizes)
                    b = shape.val().BoundingBox()
                    self.assertLess(b.xlen, 50)
                    pitch = b.xlen / count
                    for i, k in enumerate(sizes):       # how much plastic there is through the middle of each slot
                        x = b.xmin + pitch * (i + 0.5)
                        probe = cq.Workplane("XY").box(1, 20, 1).translate((x, -p.wall / 2, s["rim"] - 3))
                        self.assertAlmostEqual(sum(q.Volume() for q in probe.intersect(shape).solids().vals()), k, 2)

    def test_slots(self):
        """A screw fits anywhere along its slot, up and down for one pair and left to right for the other, and its head
        can't pull through."""
        spots = self.box.build.__globals__["screw_spots"]
        for v in ({"bend": 50, "cable": 4}, {}, {"bend": 50, "screw": 5, "exit": COUPLER}):
            with self.subTest(**v):
                p = self.box.resolve({**v, "part": "Box"})
                box, head = build_shape(self.box, {**v, "part": "Box"}), 2 * p.screw
                self.assertEqual([go for *_, go in spots(p)], [8] * 4)
                for x, y, go in spots(p):
                    far = max(abs(x), abs(y))
                    for k in (0, go / 2, go):
                        at = (x - x / far * k, y - y / far * k)
                        shank = cq.Workplane("XY").circle(p.screw / 2).extrude(30).translate((*at, -5))
                        self.assertFalse(shank.intersect(box).solids().vals())
                        pulled = cq.Workplane("XY").circle(head / 2).extrude(1).translate((*at, 0.5))
                        self.assertGreater(sum(v.Volume() for v in pulled.intersect(box).solids().vals()), 0.9 * p.screw ** 2)      # both sides of the head

    def test_lid_goes_on_either_way_round(self):
        for v in ({}, {"exit": COUPLER}, {"bend": 50, "cable": 4}, {"bend": 50, "cable": 4, "exit": COUPLER}):
            with self.subTest(**v):
                p, s, out = self.check(**v)
                box, lid = out["Box"].shape, out["Lid"].shape
                turned = lid.rotate((0, s["mid"], 0), (0, s["mid"], 1), 180)
                self.assertLess(sum(v.Volume() for v in turned.intersect(box).solids().vals()), 0.01)
                caught = turned.translate((0, 0, 1)).intersect(box).solids().size()
                self.assertEqual(caught, 2 * len(s["clip"]["ys"]))
                for wall, x in self.box.build.__globals__["ways_in"](p, s):           # the cable still has its gap
                    if wall in ("bottom", "top"):
                        cable = cq.Workplane("XZ", origin=(x, s[wall] + 6, s["rim"] - 2)).circle(p.cable / 2).extrude(12)
                        self.assertFalse(cable.intersect(turned).solids().vals(), (wall, x))

    def test_coupler_and_plug_fit(self):
        for slack in (1, 5, 30):
            p, s, out = self.check(exit=COUPLER, slack=slack)
            # the coupler's body, then the plug behind it, 40 mm in from the wall, and its boot
            body = cq.Workplane("XY").box(13.1, 40 + 12, 9.5).translate((s["x"], s["bottom"] + 14, s["coupler_z"]))
            boot = cq.Workplane("XY").box(5, 25, 5).translate((s["x"], s["bottom"] + 52, s["coupler_z"]))
            for part in out.values():
                self.assertFalse(body.union(boot).intersect(part.shape).solids().vals(), (slack, part.name))
            self.assertGreaterEqual(-s["bottom"], 65 - 1e-6)

    def test_tie_down_before_the_coupler(self):
        """The cable runs straight past the post to its plug, and a cable tie can go round both."""
        for v in ({}, {"bend": 50, "cable": 4}, {"cable": 6, "slack": 10}, {"slack": 1, "cable": 0.9, "bend": 10}):
            with self.subTest(**v):
                p, s, out = self.check(exit=COUPLER, **v)
                box, r, x, y = out["Box"].shape, p.cable / 2, s["x"], s["bottom"] + p.plug + 5.5
                self.assertLessEqual(y + 4.5, 0.01)              # before the cable starts to bend
                run = cq.Workplane("XZ", origin=(x, 0, s["coupler_z"])).circle(r).extrude(-s["bottom"] - 40)
                block = lambda x0, x1, z0, z1: cq.Workplane("XY").box(x1 - x0, 3.6, z1 - z0).translate(
                    ((x0 + x1) / 2, y, (z0 + z1) / 2))
                low, high = s["coupler_z"] - r - 2.8, s["coupler_z"] + r + 0.1
                tie = [block(x - r - 1.6, x + r + 6.9, low, low + 1.4), block(x - r - 1.6, x + r + 6.9, high, high + 1.4),
                       block(x + r + 5.4, x + r + 6.9, low, high + 1.4), block(x - r - 1.6, x - r - 0.1, low, high + 1.4)]
                for part in out.values():
                    for q in (run, *tie):
                        self.assertFalse(q.intersect(part.shape).solids().vals(), part.name)
                held = block(x + r + 1, x + r + 4, low + 2, high - 1).intersect(box)
                self.assertGreater(sum(v.Volume() for v in held.solids().vals()), 1)      # the post is inside the loop

    def check_ties(self, **v):
        """A 3.6 mm cable tie goes down one side of each cable, under it and up the other side, with plastic to pull on."""
        g = self.box.build.__globals__
        p, s, out = self.check(**v)
        reach, top = g["tie_reach"](s), p.floor + 5
        r = (reach ** 2 + 3.5 ** 2) / 7
        for wall, at, deep in g["tie_spots"](p, s):
            put = lambda q: g["on_wall"](s, wall, q)
            y = s["bottom"] + deep
            tie = cq.Workplane("XZ", origin=(at, y + 1.8, top - 3.5 + r)).circle(r + 0.65).circle(r - 0.65).extrude(3.6)
            for k in (-1, 1):                                # its ends, straight up out of the box to thread it
                tie = tie.union(cq.Workplane("XY").box(1.3, 3.6, 40, centered=(True, True, False)).translate((at + k * reach, y, top + 0.3)))
            self.assertLess(sum(q.Volume() for q in put(tie).intersect(out["Box"].shape).solids().vals()), 0.01, (wall, at))
            loop = cq.Workplane("XZ", origin=(at, y + 1.8, top - 3.5 + r)).circle(r - 0.65).extrude(3.6)
            held = put(loop).intersect(out["Box"].shape).solids().vals()
            self.assertGreater(sum(q.Volume() for q in held), 20, (wall, at))
            cable = cq.Workplane("XZ", origin=(at, y + 4, top + p.cable / 2 + 0.01)).circle(p.cable / 2).extrude(8)
            self.assertFalse(put(cable).intersect(out["Box"].shape).solids().vals(), (wall, at))
        return len(g["ways_in"](p, s)) - len(g["tie_spots"](p, s))

    def test_ties_plain(self):
        for v in ({}, {"bend": 50, "cable": 4}, {"cable": 6, "slack": 10}, {"cable": 0.9, "slack": 5}):
            with self.subTest(**v):
                self.assertEqual(self.check_ties(**v), 0)
        self.check_ties(slack=1, cable=0.9, bend=10)

    def test_ties_with_a_coupler(self):
        for at in ("Bottom, right", "Right side, upper", "Top, left", "Left side, lower"):
            with self.subTest(at=at):
                self.assertEqual(self.check_ties(exit=COUPLER, bend=50, cable=4, coupler_at=at), 0)

    def test_ties_with_a_coupler_other_sizes(self):
        for at, v in (("Bottom, right", {}), ("Left side, upper", {}), ("Top, right", {"cable": 6, "slack": 10})):
            with self.subTest(at=at, **v):
                self.assertEqual(self.check_ties(exit=COUPLER, coupler_at=at, **v), 0)

    def check_place(self, name, **v):
        """The coupler at `name`: its plug, the cable tie, the coil and a cable in by the knockout all have a clear way."""
        g = self.box.build.__globals__
        p, s, out = self.check(exit=COUPLER, coupler_at=name, **v)
        put, z, r = (lambda q: g["place"](p, s, q)), s["coupler_z"], p.cable / 2
        box = lambda x0, x1, y0, y1, z0, z1: cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0).translate(
            ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
        reach = p.plug + 10
        ways = [put(box(-6.55, 6.55, -12, 40, z - 4.75, z + 4.75)), put(box(-2.5, 2.5, 39, 64.5, z - 2.5, z + 2.5)),
                put(cq.Workplane("XZ", origin=(0, 40, z)).circle(r).extrude(40 - reach))]
        y, low, high = p.plug + 5.5, z - r - 2.8, z + r + 0.1
        ways += [put(box(a, b, y - 1.8, y + 1.8, c, d)) for a, b, c, d in (
            (-r - 1.6, r + 6.9, low, low + 1.4), (-r - 1.6, r + 6.9, high, high + 1.4),
            (r + 5.4, r + 6.9, low, high + 1.4), (-r - 1.6, -r - 0.1, low, high + 1.4))]
        self.assertEqual(len(g["feeds"](p, s)), 3, name)         # one by each of the other corners
        self.assertEqual(len(g["ways_in"](p, s)), 6, name)
        zc = p.floor + 5 + r + 0.3
        for wall, at in g["ways_in"](p, s):      # from just inside the wall to level with the coil
            side = wall in ("left", "right")
            face = {"right": s["half"], "left": -s["half"]}.get(wall) or s[wall]
            deep = (abs(face) - p.straight / 2 - 10 if side else abs(face) - 5) - 0.1
            mid = math.copysign(abs(face) - 0.1 - deep / 2, face)
            run = cq.Workplane("XY").circle(r).extrude(deep, both=False).translate((0, 0, -deep / 2))
            run = run.rotate((0, 0, 0), (0, 1, 0) if side else (1, 0, 0), 90)
            ways.append(run.translate((mid, at, zc) if side else (at, mid, zc)))
        mid = p.bend + s["band"] - r - 0.1
        ring = cq.Workplane("XY").slot2D(p.straight + 2 * mid, 2 * mid).slot2D(p.straight + 2 * p.bend + 0.2, 2 * p.bend + 0.2)
        ways.append(ring.extrude(3).translate((0, 0, p.floor + 0.1)))
        for part in out.values():
            for i, q in enumerate(ways):
                self.assertLess(sum(v.Volume() for v in q.intersect(part.shape).solids().vals()), 1 if i == len(ways) - 1 else 0.01,
                                (name, part.name, i))
        # the opening is there, right through the wall, and the lid still goes on either way round and catches
        a, b = put((0, 1, z)), put((0, -p.wall - 1, z))
        spot = next(q for q in g["places"](p)["spots"] if q["on"])
        self.assertEqual((spot["label"], len(g["places"](p)["spots"])), (name, 8))
        self.assertAlmostEqual(math.dist(spot["at"], b), 1, 1)
        turned = out["Lid"].shape.rotate((0, s["mid"], 0), (0, s["mid"], 1), 180)
        self.assertLess(sum(v.Volume() for v in turned.intersect(out["Box"].shape).solids().vals()), 0.01)
        for lid in (out["Lid"].shape, turned):
            self.assertEqual(lid.translate((0, 0, 1)).intersect(out["Box"].shape).solids().size(), 2 * len(s["clip"]["ys"]))

    def check_wall(self, wall):
        for name in [n for n in self.box.build.__globals__["PLACES"] if n.startswith(wall)]:
            for v in ({}, {"bend": 50, "cable": 4}, {"slack": 1, "cable": 0.9, "bend": 12}, {"cable": 6, "slack": 10}):
                with self.subTest(name=name, **v):
                    self.check_place(name, **v)

    def test_coupler_along_the_bottom(self):
        self.check_wall("Bottom")

    def test_coupler_up_the_right(self):
        self.check_wall("Right")

    def test_coupler_along_the_top(self):
        self.check_wall("Top")

    def test_coupler_up_the_left(self):
        self.check_wall("Left")

    def test_coupler_spots_only_where_it_shows(self):
        spots = self.box.spots
        self.assertFalse(any(q["on"] for q in spots(self.box.resolve({}))["spots"]))
        self.assertIsNone(spots(self.box.resolve({"part": "Lid"})))
        names = {json.dumps(q["at"]) for q in spots(self.box.resolve({"part": "Box"}))["spots"]}
        self.assertEqual(len(names), 8)

    def test_coupler_test_piece(self):
        _, _, out = self.parts(exit=COUPLER, part="Coupler test")
        self.assertLess(out["Coupler test"].shape.val().Volume(), 8000)
        with self.assertRaises(ValueError):
            self.parts(part="Coupler test")

    def test_stress_test_finds_the_coupler(self):
        for nozzle in NOZZLES:
            self.setup_["nozzle"] = nozzle
            for part, at in (("Box", "Bottom, right"), ("Box", "Bottom, left"), ("Coupler test", "Top, left")):
                values = {"exit": COUPLER, "part": part, "coupler_at": at}
                shape = build_shape(self.box, values)
                self.assertEqual(len(select_faces(shape, self.box.study.loads[0].faces, self.box.resolve(values))), 1)

    def test_text_in_every_spot(self):
        """On the lid's face, inside its edges, in the right corner as seen from the front, and flush."""
        corners = {"Top left": (-1, 1), "Top right": (1, 1), "Bottom left": (-1, -1), "Bottom right": (1, -1)}
        for spot in (*corners, "Middle", "Custom spot"):
            for text2 in ("", "Rack 2 port 14"):
                with self.subTest(spot=spot, text2=text2):
                    p, s, out = self.parts(part="Lid", spot=spot, text2=text2, across=100, up=100)
                    lid, ink = out["Lid"], out["Lid text"]
                    a, b = lid.shape.val().BoundingBox(), ink.shape.val().BoundingBox()
                    self.assertAlmostEqual(a.zmax, b.zmax, 3)
                    self.assertGreaterEqual(min(b.xmin - a.xmin, a.xmax - b.xmax, b.ymin - a.ymin, a.ymax - b.ymax), 6.9)
                    self.assertLess(sum(v.Volume() for v in lid.shape.intersect(ink.shape).solids().vals()), 0.01)
                    self.assertEqual((lid.group, ink.group), ("Lid", "Lid"))
                    self.assertNotEqual(lid.filament, ink.filament)
                    sx, sy = corners.get(spot, (1, 1) if spot == "Custom spot" else (0, 0))
                    gaps = {-1: b.xmin - a.xmin, 1: a.xmax - b.xmax}, {-1: b.ymin - a.ymin, 1: a.ymax - b.ymax}
                    for side, gap in zip((sx, sy), gaps):
                        if side:
                            self.assertAlmostEqual(gap[side], 7, 1)
                        else:
                            self.assertAlmostEqual(gap[-1], gap[1], 1)

    def test_text_reads_the_right_way_round(self):
        """An L's foot points right as you look at the lid from the front."""
        _, _, out = self.parts(part="Lid", text="L")
        ink = out["Lid text"].shape
        b = ink.val().BoundingBox()
        self.assertLess(ink.val().Center().x, (b.xmin + b.xmax) / 2)
        self.assertLess(ink.val().Center().y, (b.ymin + b.ymax) / 2)

    def test_text_styles(self):
        plain = self.parts(part="Lid", text_on=0)[2]
        self.assertEqual(list(self.parts(part="Lid", text=" ")[2]), ["Lid"])
        cut = self.parts(part="Lid", lettering="Engraved, one color")[2]
        self.assertEqual((list(plain), list(cut)), (["Lid"], ["Lid"]))
        self.assertLess(cut["Lid"].shape.val().Volume(), plain["Lid"].shape.val().Volume() - 10)

    def test_long_text_is_shrunk(self):
        for nozzle in NOZZLES:
            self.setup_["nozzle"] = nozzle
            p, s, out = self.parts(part="Lid", text="A VERY LONG NAME FOR A SMALL FIBER SLACK BOX", text_size=40, lid=1.2)
            self.assertLessEqual(out["Lid text"].shape.val().BoundingBox().xlen, s["W"] - 13.9)
            self.assertLess(p.text_depth, p.lid)


if __name__ == "__main__":
    unittest.main()
