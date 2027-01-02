"""The cable ring's three styles come out whole and to size.  python -m unittest"""
import json
import re
import unittest
from unittest.mock import patch

import cadquery as cq

from bespoke3d import NOZZLES, build_shape, get_setup, load_designs, packs, select_faces

STYLES = ("Closed D", "Open D", "J-hook")
ONE = "One"


class CableRing(unittest.TestCase):
    def setUp(self):
        self.setup_ = {**get_setup(), "nozzle": 0.4, "packs": {"cable_organizers": True}}
        p = patch("bespoke3d.get_setup", lambda: dict(self.setup_))
        p.start()
        self.addCleanup(p.stop)
        self.ring = load_designs()["cable_ring"]

    def build(self, **values):
        p, shape = self.ring.resolve(values), build_shape(self.ring, values)
        self.assertTrue(shape.val().isValid(), values)
        self.assertEqual(shape.solids().size(), 1, values)
        for sel in (self.ring.study.fixed[0], self.ring.study.loads[0].faces):
            self.assertTrue(select_faces(shape, sel, p), values)
        return p, shape

    def test_every_style_and_nozzle(self):
        for nozzle in NOZZLES:
            self.setup_["nozzle"] = nozzle
            for style in STYLES:
                with self.subTest(nozzle=nozzle, style=style):
                    p, shape = self.build(style=style)
                    box = shape.val().BoundingBox()
                    self.assertAlmostEqual(box.xlen, p.plate + p.depth + p.thickness, 2)
                    self.assertAlmostEqual(box.zlen, p.width, 2)
                    self.assertAlmostEqual(box.zmin, 0, 2)

    def test_sizes(self):
        for style in STYLES:
            for values in ({"depth": 20, "height": 40, "lip": 10, "gap": 5}, {"depth": 150, "height": 200, "lip": 120, "gap": 50},
                           {"corner": 3}, {"corner": 100}, {"thickness": 12, "plate": 12, "width": 50},
                           {"thickness": 3, "plate": 4, "soften": 1.2}, {"thickness": 3, "plate": 4, "soften": 1.2, "fillet": 1}, {"screw": 6, "width": 20, "fillet": 10}):
                with self.subTest(style=style, **values):
                    self.build(style=style, **values)

    def check_one_screw(self, **values):
        """A clear hole for the screw and none below; with the peg, a short point straight under it, without overhangs."""
        for peg in (1, 0):
            p, shape = self.build(screws=ONE, peg=peg, **values)
            low, high = self.ring.build.__globals__["ends"](p)
            b, mid, screw = shape.val().BoundingBox(), p.width / 2, high + p.fillet + p.screw + 1.5
            way = cq.Workplane("YZ", origin=(-5, screw, mid)).circle(p.screw / 2).extrude(200)
            self.assertFalse(way.intersect(shape).solids().vals())
            self.assertAlmostEqual(b.ymin, low - p.fillet - 4, 2)
            self.assertAlmostEqual(b.xmin, -1.5 if peg else 0, 2)
            held = {f.geomType() for f in select_faces(shape, self.ring.study.fixed[0], p)}
            self.assertEqual(held, {"CONE", "CYLINDER", "PLANE"} if peg else {"CONE", "CYLINDER"})
            back = shape.intersect(cq.Workplane("XY").box(50, 1000, 200).translate((-25, 0, 0))).solids().vals()
            self.assertEqual(len(back), peg)
            for v in back:
                c, q = v.Center(), v.BoundingBox()
                self.assertAlmostEqual(c.z, mid, 2)
                self.assertLess(c.y, low)
                self.assertGreater(q.ymin, b.ymin + 0.5)              # all of it is on the plate
                self.assertLess(q.zlen, 4)
                for f in v.Faces():                                 # no steeper than 45 degrees, to print on its side
                    if f.geomType() == "CONE":
                        self.assertAlmostEqual(q.zlen / 2 - 0.3, q.xlen, 2)

    def test_one_screw(self):
        for nozzle in NOZZLES:
            self.setup_["nozzle"] = nozzle
            for style in STYLES:
                with self.subTest(nozzle=nozzle, style=style):
                    self.check_one_screw(style=style)

    def test_one_screw_sizes(self):
        for style in STYLES:
            for values in ({"depth": 20, "height": 40, "lip": 10, "gap": 5}, {"thickness": 12, "plate": 12, "width": 50},
                           {"thickness": 3, "plate": 4, "soften": 1.2, "fillet": 1}, {"screw": 6, "width": 20, "fillet": 10}):
                with self.subTest(style=style, **values):
                    self.check_one_screw(style=style, **values)

    def test_hook_leans_in(self):
        """The tip comes in by as much as it's asked, at the same height, and leaves the opening the note says."""
        for values in ({}, {"depth": 50, "corner": 20}, {"lip": 80}, {"lip": 60, "depth": 30, "thickness": 8}, {"lip": 10, "depth": 40},
                       {"lip": 120, "depth": 150, "width": 30, "screws": ONE}):
            straight = self.build(style="J-hook", **values)[1].val().BoundingBox()
            for lean in (1, 10, 25, 100):
                with self.subTest(lean=lean, **values):
                    p, shape = self.build(style="J-hook", lean=lean, **values)
                    b, tip = shape.val().BoundingBox(), p.lip / 2 - p.thickness / 2
                    for side in ("xmin", "xmax", "ymin", "ymax"):
                        self.assertAlmostEqual(getattr(b, side), getattr(straight, side), 1)
                    self.assertLessEqual(p.lean, lean)
                    self.assertGreaterEqual(p.depth - p.lean, 5)
                    top = shape.intersect(cq.Workplane("XY").box(500, 0.02, p.width / 2).translate((250 + p.plate + 0.5, tip, p.width / 2)))
                    self.assertAlmostEqual(top.val().BoundingBox().xmin - p.plate, p.depth - p.lean, 1)
                    self.assertTrue(any(f"{p.depth - p.lean:g} mm" in n for n in p.notes if "Opening" in n))
        for lean in (5, 10, 20):                # a lip of the usual height goes all the way
            self.assertEqual(self.ring.resolve({"style": "J-hook", "lean": lean}).lean, lean)
        self.assertEqual(self.ring.resolve({"style": "J-hook"}).corner, self.ring.resolve({"style": "J-hook", "lean": 0}).corner)

    def test_open_ring_tip_comes_in(self):
        """The opening moves back along the top, as wide as before; then the stub goes, and the tip comes to the plate."""
        for values in ({}, {"gap": 25.4}, {"depth": 40, "height": 50, "gap": 10, "corner": 15}, {"corner": 3}, {"screws": ONE, "thickness": 8},
                       {"gap": 11.43, "height": 25.4, "depth": 25.4, "corner": 12.7, "screws": ONE}):
            was = self.build(style="Open D", **values)[1].val().BoundingBox()
            tips = []
            for lean in (0, 1, 10, 20, 100):
                with self.subTest(lean=lean, **values):
                    p, shape = self.build(style="Open D", lean=lean, **values)
                    b = shape.val().BoundingBox()
                    for side in ("xmin", "xmax", "ymin", "ymax"):
                        self.assertAlmostEqual(getattr(b, side), getattr(was, side), 1)
                    out = cq.Workplane("XY").box(500, 500, 100).translate((250 + p.plate + p.fillet + 0.5, 0, 0))
                    arms = shape.intersect(out).solids().vals()
                    self.assertLessEqual(p.lean, lean + 0.05)
                    lower, upper, _ = self.ring.build.__globals__["opening"](p)
                    tips.append(lower.at(lower.length)[0])
                    self.assertAlmostEqual(tips[0] - tips[-1], p.lean, 0)
                    self.assertEqual(len(arms), 2 if upper else 1)
                    if upper:
                        self.assertAlmostEqual(arms[0].distance(arms[1]), p.gap, 1)
                    else:
                        mouth = tips[-1] - p.thickness / 2 - p.plate
                        self.assertGreaterEqual(mouth, p.gap - 0.01)
                        self.assertTrue(any(f"{mouth:.1f} mm" in n for n in p.notes))
                    if lean == 100:
                        self.assertIsNone(upper)
                        self.assertAlmostEqual(mouth, p.gap, 0)
            self.assertEqual(tips, sorted(tips, reverse=True))
            self.assertGreater(tips[0] - tips[-1], 4)
        p = self.ring.resolve({"style": "Open D", "lean": 20})
        self.assertAlmostEqual(p.lean, 20, 1)
        self.assertTrue(any("from the back plate" in n for n in p.notes))

    def test_opening_is_clear(self):
        for gap in (5, 14, 30):
            p, shape = self.build(style="Open D", gap=gap)
            out = cq.Workplane("XY").box(500, 500, 100).translate((250 + p.plate + p.fillet + 1, 0, 0))
            arms = shape.intersect(out).solids().vals()
            self.assertEqual(len(arms), 2)
            self.assertAlmostEqual(arms[0].distance(arms[1]), gap, 1)

    def test_impossible_is_explained(self):
        for values in ({"width": 10}, {"style": "Open D", "height": 25, "gap": 50}):
            with self.assertRaises(ValueError):
                build_shape(self.ring, values)

    def test_starting_points(self):
        cards = json.loads((packs.PACKS_DIR / "cable_organizers/presets/cable_ring.json").read_text(encoding="utf-8"))
        self.assertEqual({c["params"]["style"] for c in cards.values()}, set(STYLES))
        for c in cards.values():
            self.assertLessEqual(set(c["params"]), {q.name for q in self.ring.params})
            self.build(**c["params"])


if __name__ == "__main__":
    unittest.main()
