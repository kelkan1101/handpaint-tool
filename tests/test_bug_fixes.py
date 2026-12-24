"""Bugs from the 0.1.7 review: order of imported pictures, partial bakes, AO in crevices."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from _common import copy_example, first_set, hp, ok, stack_json


class Imports(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hp_fix_"))
        self.P = copy_example("sample_block", self.tmp)
        self.set = first_set(self.P)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pic(self, name, color):
        from PIL import Image
        f = self.tmp / name
        Image.new("RGBA", (64, 64), color).save(f)
        return f

    def test_pictures_stack_in_import_order(self):
        ok("stack", "init", self.P, "--preset", "empty", "--force")
        got = [ok("basecolor", "import", self.P, self.pic(f"{i}.png", c))["index"]
               for i, c in enumerate(["#806040ff", "#ffffff40", "#00000040"])]
        self.assertEqual(got, [0, 1, 2])

    def test_picture_moved_to_the_top_does_not_pull_the_next_one_up(self):
        ok("stack", "init", self.P, "--preset", "empty", "--force")
        for i in range(2):
            ok("basecolor", "import", self.P, self.pic(f"a{i}.png", "#806040ff"))
        ok("layer", "add", self.P, "--type", "cavity", "--index", "1")
        self.assertEqual(ok("basecolor", "import", self.P, self.pic("b.png", "#00000040"))["index"], 1)

    def rec(self):
        return json.loads((self.P / "project.json").read_text("utf-8"))["bakes"][self.set]

    def test_partial_bake_keeps_the_other_maps(self):
        ok("bake", self.P, "--maps", "id,position", "--samples", "1")
        ok("bake", self.P, "--maps", "id", "--samples", "1")
        r = self.rec()
        self.assertIn("position", r["maps"])
        for m in r["maps"].values():
            self.assertFalse(Path(m["file"]).is_absolute(), m["file"])

    def test_partial_bake_at_another_size_is_refused(self):
        before = self.rec()["size"]
        code, d = hp("bake", self.P, "--maps", "id", "--size", str(before // 2))
        self.assertNotEqual(code, 0)
        self.assertEqual(d["error"], "mixed_bake_size")
        self.assertEqual(self.rec()["size"], before)


if __name__ == "__main__":
    unittest.main()
