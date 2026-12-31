"""The fiber slack box: whole parts, a lid that fits, room for the coil and the coupler.  python -m unittest"""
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
        ways = [at for side, at in self.box.build.__globals__["ways_in"](p, s) if side]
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
        self.assertEqual(self.box.slicer_for({}), {"detect_thin_wall": "1"})
        self.assertEqual(self.box.slicer_for({"knock": 0}), {})
        for nozzle in NOZZLES:
            self.setup_["nozzle"] = nozzle
            for exit, count in ((PLAIN, 4), (COUPLER, 2)):
                with self.subTest(nozzle=nozzle, exit=exit):
                    p = self.box.resolve({"exit": exit, "part": "Box"})
                    shut, open_ = (build_shape(self.box, {"exit": exit, "part": "Box", "knock": k}) for k in (p.knock, 0))
                    s = self.size(p)
                    panels = shut.cut(open_).solids().vals()
                    self.assertEqual(len(panels), count)
                    self.assertLess(p.knock, 0.9)
                    for v in panels:
                        b = v.BoundingBox()
                        thin, wide = sorted((b.xlen, b.ylen))
                        self.assertAlmostEqual(thin, p.knock, 2)
                        self.assertAlmostEqual(b.zmax, s["rim"], 2)
                        self.assertAlmostEqual(wide, s["slot"], 1)
                        self.assertTrue(b.ymax < s["bottom"] or b.xmin > s["half"])      # along the bottom or the right
        self.setup_["nozzle"] = 0.4
        self.assertEqual(len(self.box.build.__globals__["ways_in"](p := self.box.resolve({"inside": 14}), self.size(p))), 2)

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
                for x in [at for side, at in self.box.build.__globals__["ways_in"](p, s) if not side]:           # the cable still has its gap
                    cable = cq.Workplane("XZ", origin=(x, s["bottom"] + 8, s["rim"] - 2)).circle(p.cable / 2).extrude(12)
                    self.assertFalse(cable.intersect(turned).solids().vals())

    def test_coupler_and_plug_fit(self):
        for slack in (1, 5, 30):
            p, s, out = self.check(exit=COUPLER, slack=slack)
            # the coupler's body, then the plug behind it, 40 mm in from the wall, and its boot
            body = cq.Workplane("XY").box(13.1, 40 + 12, 9.5).translate((s["x"], s["bottom"] + 14, s["coupler_z"]))
            boot = cq.Workplane("XY").box(5, 25, 5).translate((s["x"], s["bottom"] + 52, s["coupler_z"]))
            for part in out.values():
                self.assertFalse(body.union(boot).intersect(part.shape).solids().vals(), (slack, part.name))
            self.assertGreaterEqual(-s["bottom"], 65 - 1e-6)

    def test_coupler_test_piece(self):
        _, _, out = self.parts(exit=COUPLER, part="Coupler test")
        self.assertLess(out["Coupler test"].shape.val().Volume(), 8000)
        with self.assertRaises(ValueError):
            self.parts(part="Coupler test")

    def test_stress_test_finds_the_coupler(self):
        for nozzle in NOZZLES:
            self.setup_["nozzle"] = nozzle
            for part in ("Box", "Coupler test"):
                values = {"exit": COUPLER, "part": part}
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
