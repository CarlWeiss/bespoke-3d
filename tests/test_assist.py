"""The assistant's checks, with Claude's answers made up here: no network, and nothing to pay.  python -m unittest"""
import unittest
from unittest.mock import patch

from bespoke3d import assist, get_setup, load_designs
from tests.assist_phrases import PHRASES


def change(setting, value, room=0, why=""):
    return {"setting": setting, "value": str(value), "room_each_side": room, "why": why}


def answer(*changes, **more):
    return {"changes": list(changes), "assumptions": [], "question": "", "reply": "Done.", **more}


class Assist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.designs = load_designs()
        cls.box = cls.designs["container"]

    def setUp(self):
        # as if set up for a 0.4 nozzle, whatever this computer's is
        setup = {**get_setup(), "nozzle": 0.4, "bed_mm": [256, 256, 256], "assistant": True}
        for where in ("bespoke3d.get_setup", "bespoke3d.assist.get_setup"):
            p = patch(where, lambda: dict(setup))
            p.start()
            self.addCleanup(p.stop)

    def apply(self, *changes, **start):
        got = assist.apply(self.box, start, list(changes))
        return {c["name"]: c["to"] for c in got["changes"]}, got

    def test_simple(self):
        new, got = self.apply(change("height", 120), change("grooves", "off"), change("bottom", "with a hole"))
        self.assertEqual(new, {"height": 120, "grooves": 0, "bottom": "With a hole"})
        self.assertEqual((got["notes"], got["problems"]), ([], []))

    def test_unchanged_is_left_out(self):
        self.assertEqual(self.apply(change("height", 100))[0], {})

    def test_inside_sizes(self):
        self.assertEqual(self.apply(change("Inside diameter", 90, 2))[0], {"diameter": 98.2})      # 94 + two 2.1 walls
        new, _ = self.apply(change("Inside width", 100, 1), change("Inside depth", 60, 1), change("Inside height", 80),
                            change("shape", "Rectangular"), change("wall", 2.52))
        self.assertEqual(new, {"shape": "Rectangular", "wall": 2.52, "width": 107.04, "depth": 67.04, "height": 81.6})
        # set by its inside already: that setting has the same label
        self.assertEqual(self.apply(change("Inside diameter", 90, 2), measure="Inside")[0], {"inside": 94})

    def test_into_a_space(self):
        self.assertEqual(self.apply(change("width", 150, -1), shape="Rectangular")[0], {"width": 148})

    def test_switch_turned_on(self):
        new, got = self.apply(change("saucer_height", 25))
        self.assertEqual(new, {"saucer": 1, "saucer_height": 25})
        self.assertEqual([c["name"] for c in got["changes"] if c["auto"]], ["saucer"])

    def test_never_guesses_a_choice(self):
        for c in (change("width", 100), change("hole", 12)):         # needs another shape; needs another bottom
            new, got = self.apply(c)
            self.assertEqual(new, {})
            self.assertEqual(len(got["problems"]), 1)
        self.assertEqual(self.apply(change("saucer_height", 25), change("saucer", "off"))[0], {})     # asked to be off

    def test_limits_are_said(self):
        new, got = self.apply(change("rim", 9), change("height", 0.2), change("wall", 2))
        self.assertEqual(new, {"rim": 2, "height": 1})
        self.assertEqual(len(got["notes"]), 3)

    def test_nonsense(self):
        new, got = self.apply(change("height", "tall"), change("height", "9" * 400), change("nope", 3),
                              change("shape", "Star"), change("grooves", "maybe"), change("height", "4 in"))
        self.assertEqual(new, {})
        self.assertEqual(len(got["problems"]), 6)

    def test_every_design(self):
        for d in self.designs.values():
            self.assertIn(d.title, assist.describe(d))
            self.assertEqual(assist.apply(d, {}, [])["changes"], [])
            for p in (q.concrete() for q in d.params if q.kind == "text_list"):
                rows = [[f"{i}{j}" for j in range(len(p.options))] for i in range(max(1, int(p.min)))]
                got = assist.apply(d, {}, [change(p.name, "\n".join(" | ".join(r) for r in rows))])
                self.assertEqual({c["name"]: c["to"] for c in got["changes"]}.get(p.name), rows, (d.id, p.name, got))

    def test_ask_and_second_go(self):
        said = [answer(change("width", 90)), answer(change("diameter", 90), question=" Is that right? ")]
        with patch.object(assist, "_claude", side_effect=said) as claude:
            got = assist.ask(self.box, {"height": 50, "gone": 1}, "90 wide", history=[{"you": "hi", "answer": "Hello"}])
        self.assertEqual([(c["name"], c["to"]) for c in got["changes"]], [("diameter", 90)])
        self.assertEqual((got["question"], got["notes"]), ("Is that right?", []))
        self.assertEqual(claude.call_count, 2)
        messages = claude.call_args.args[1]
        self.assertEqual([m["role"] for m in messages], ["user", "assistant", "user", "assistant", "user"])
        self.assertIn('"height": 50', messages[2]["content"])
        self.assertIn("shape=Rectangular", messages[-1]["content"])

    def test_gives_up_after_second_go(self):
        with patch.object(assist, "_claude", return_value=answer(change("nope", 1), change("height", 90))) as claude:
            got = assist.ask(self.box, {}, "x")
        self.assertEqual(claude.call_count, 2)
        self.assertEqual([c["name"] for c in got["changes"]], ["height"])
        self.assertEqual(len(got["notes"]), 1)

    def test_off(self):
        with patch("bespoke3d.assist.get_setup", lambda: {"assistant": False}), patch.object(assist, "_claude") as claude:
            self.assertRaises(assist.AssistError, assist.ask, self.box, {}, "taller")
        claude.assert_not_called()

    def test_phrases_can_be_met(self):
        """What the real-Claude checks expect exists, and is a value the setting can take."""
        for c in PHRASES:
            d = self.designs[c["design"]]
            ps = {p.name: p.concrete() for p in d.params}
            for k, want in c.get("expect", {}).items():
                for v in want if isinstance(want, list) else [want]:
                    self.assertAlmostEqual(ps[k].clean(v), v, delta=0.25) if isinstance(v, float) else self.assertEqual(ps[k].clean(v) if not isinstance(want, list) else v, v)
            self.assertLessEqual(set(c.get("more", [])), set(ps))
            self.assertLessEqual(set(c.get("inside", {})), {lab for lab, _, _ in assist.sizes(d)})


if __name__ == "__main__":
    unittest.main()
