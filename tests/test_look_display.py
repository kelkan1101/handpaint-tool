"""A look on the display only: the game light changes, the painted texture and the stack do not."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from _common import copy_example, first_set, ok, sha, stack_json


class LookDisplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hp_lookd_"))
        self.P = copy_example("sample_block", self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def state(self):
        ok("evaluate", self.P)
        data = json.loads((self.P / "project.json").read_text("utf-8"))
        return sha(self.P / "cache" / first_set(self.P) / "albedo.png"), stack_json(self.P), data.get("style"), data.get("look")

    def test_display_keeps_texture_and_undo_restores_shader(self):
        before, sh0 = self.state(), ok("shader", "get", self.P)
        d = ok("look", "apply", self.P, "anime_chieu", "--only", "display")
        self.assertEqual(d["only"], "display")
        self.assertEqual(before, self.state())
        sh1 = ok("shader", "get", self.P)
        self.assertNotEqual(sh0["shader"], sh1["shader"])
        self.assertNotEqual(sh0["cel"], sh1["cel"])
        ok("undo", self.P)
        self.assertEqual(sh0, ok("shader", "get", self.P))

    def test_auto_is_all_without_pictures_and_display_with_one(self):
        self.assertEqual(ok("look", "apply", self.P, "anime_mem")["only"], "all")
        ok("undo", self.P)
        from PIL import Image
        img = self.tmp / "t.png"
        Image.new("RGB", (64, 64), (120, 90, 60)).save(img)
        ok("basecolor", "import", self.P, img)
        before = self.state()
        d = ok("look", "apply", self.P, "anime_mem")
        self.assertEqual(d["only"], "display")
        self.assertIn("--only all", d["note"])
        self.assertEqual(before, self.state())

    def test_full_look_ends_the_display_look(self):
        ok("look", "apply", self.P, "anime_mem", "--only", "display")
        ok("look", "apply", self.P, "anime_tuoi", "--only", "all")
        self.assertNotIn("display_look", json.loads((self.P / "shader.json").read_text("utf-8")))


if __name__ == "__main__":
    unittest.main()
