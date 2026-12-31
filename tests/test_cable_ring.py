"""The cable ring's three styles come out whole and to size.  python -m unittest"""
import json
import unittest
from unittest.mock import patch

import cadquery as cq

from bespoke3d import NOZZLES, build_shape, get_setup, load_designs, packs, select_faces

STYLES = ("Closed D", "Open D", "J-hook")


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
                           {"thickness": 3, "plate": 4, "soften": 1.2}, {"screw": 6, "width": 20, "fillet": 10}):
                with self.subTest(style=style, **values):
                    self.build(style=style, **values)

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
