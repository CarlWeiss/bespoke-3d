"""Finding Bambu Studio's presets.  python -m unittest"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bespoke3d import bambu


class Presets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data, bundled = Path(tmp.name) / "data", Path(tmp.name) / "bundled"
        mine = data / "user" / "1" / "filament"
        for folder in (mine, bundled / "filament"):
            folder.mkdir(parents=True)
        (bundled / "filament" / "Base.json").write_text(json.dumps({"filament_type": ["PLA"]}))
        for name in ("My PLA", "My PLA (matte)"):
            (mine / f"{name}.json").write_text(json.dumps({"inherits": "Base", "note": name}))
        for k, v in (("DATA", data), ("BUNDLED", bundled)):
            p = patch.object(bambu, k, v)
            p.start()
            self.addCleanup(p.stop)

    def test_a_copy_from_a_project_is_the_original(self):
        for name, original in (("My PLA", "My PLA"), ("My PLA(box.bambu.3mf)", "My PLA"), ("My PLA(box (2).3mf)", "My PLA"),
                               ("My PLA (matte)(box.3mf)", "My PLA (matte)")):
            got = bambu._flat("filament", name)
            self.assertEqual((got["name"], got["note"], got["filament_type"]), (original, original, ["PLA"]))

    def test_one_that_is_not_there(self):
        for name in ("Gone", "Gone(box.3mf)", "My PLA (gone)"):
            with self.assertRaises(FileNotFoundError):
                bambu._flat("filament", name)


if __name__ == "__main__":
    unittest.main()
