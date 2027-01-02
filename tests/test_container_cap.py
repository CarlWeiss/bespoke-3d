"""The container's cap fits its opening, whatever the body.  python -m unittest"""
import unittest
from unittest.mock import patch

import cadquery as cq

from bespoke3d import NOZZLES, build_shape, get_setup, load_designs

FLUSH = "Inside, flush"
BIN = {"shape": "Rectangular", "width": 120, "depth": 100, "windows": 0, "label": 0}
BODIES = {
    "straight": {}, "pot": {"tapered": 1, "saucer": 1, "bottom": "With a hole"}, "tube": {"bottom": "Open"},
    "wide base": {"tapered": 1, "bottom_diameter": 100}, "by the inside": {"measure": "Inside"}, "bin": BIN,
    "stacking bin": {**BIN, "stack": 1, "corner": 10}, "pantry bin": {"shape": "Rectangular", "height": 127},
}


def heights(shape):
    """(lowest, highest): from its corners, as a meshed shape's bounding box is padded."""
    z = [v.Z for v in shape.Vertices()]
    return min(z), max(z)


class Cap(unittest.TestCase):
    def setUp(self):
        self.setup_ = {**get_setup(), "nozzle": 0.4, "packs": {}}
        p = patch("bespoke3d.get_setup", lambda: dict(self.setup_))
        p.start()
        self.addCleanup(p.stop)
        self.design = load_designs()["container"]

    def parts(self, **values):
        p = self.design.resolve({"cap": 1, **values})
        return p, self.design.pieces(p)

    def check_fits(self, nozzle, **extra):
        self.setup_["nozzle"] = nozzle
        for name, values in BODIES.items():
            with self.subTest(body=name):
                p, parts = self.parts(**{**values, **extra})
                body, cap = parts[0].shape, parts[-1].shape
                self.assertEqual(parts[-1].name, "Cap")
                for q in parts:
                    self.assertTrue(q.shape.isValid())
                    self.assertEqual(len(q.shape.Solids()), 1)
                    self.assertAlmostEqual(heights(q.export)[0], 0, 2)       # all on the bed
                (_, rim), (low, high) = heights(body), heights(cap)
                self.assertAlmostEqual(high, rim + (0 if p.cap_fit == FLUSH else p.cap_plate), 2)             # the plate's on the rim
                self.assertAlmostEqual(low, rim - p.cap_depth - (p.cap_plate if p.cap_fit == FLUSH else 0), 2)             # the skirt's inside
                self.assertLess(body.intersect(cap).Volume(), 0.01)

    def test_gap(self):
        """The skirt is the gap smaller than the opening on each side."""
        for values in ({}, BIN):
            p, (body, cap) = self.parts(cap_gap=0.3, **values)
            opening = (p.width if p.shape == "Rectangular" else p.diameter) - 2 * p.wall
            widest = max(v.X for v in cap.shape.Vertices() if v.Z < p.height - 1)
            self.assertAlmostEqual(opening / 2 - 0.3, widest, 2)

    def test_hole(self):
        """It goes right through, is the size asked for, and can't cut into the skirt."""
        for values in ({}, {"cap_fit": FLUSH}, {"cap_fit": FLUSH, "tapered": 1}, BIN):
            with self.subTest(**values):
                _, (_, cap) = self.parts(cap_hole=40, **values)
                peg = lambda d: cq.Solid.makeCylinder(d / 2, 300, cq.Vector(0, 0, -50))
                self.assertLess(cap.shape.intersect(peg(39.98)).Volume(), 1e-3)
                self.assertGreater(cap.shape.intersect(peg(40.2)).Volume(), 1)
                with self.assertRaisesRegex(ValueError, "hole doesn't fit"):
                    self.parts(cap_hole=110, **values)

    def test_stress_tests_leave_it_out(self):
        for values in ({}, BIN):
            values = {"cap": 1, **values}
            self.assertEqual(build_shape(self.design, values).solids().size(), 2)
            self.assertEqual(build_shape(self.design, values, testing=True).solids().size(), 1)

    def test_scoop_left_out(self):
        p, _ = self.parts(shape="Rectangular", height=127)
        self.assertFalse(p.scoop)
        self.assertTrue(any("scoop" in n for n in p.notes))

    def test_not_with(self):
        for other in ("vase", "selfwater"):
            _, parts = self.parts(**{other: 1, "height": 150, "diameter": 160})
            self.assertNotIn("Cap", [q.name for q in parts or []])

    def test_too_deep(self):
        with self.assertRaisesRegex(ValueError, "reach the floor"):
            self.parts(height=20, cap_depth=19)


for _n in NOZZLES:      # a test each, so they can run side by side
    setattr(Cap, f"test_fits_{str(_n).replace('.', '_')}", lambda self, n=_n: self.check_fits(n))
    setattr(Cap, f"test_flush_{str(_n).replace('.', '_')}",
            lambda self, n=_n: self.check_fits(n, cap_fit=FLUSH, cap_hole=20))


if __name__ == "__main__":
    unittest.main()
