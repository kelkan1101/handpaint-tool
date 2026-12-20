"""Comic ink bake: two static maps (ink lines only, grey only), settings checks, the gather maths."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from _common import copy_example, hp, ok


class InkBakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_ink_"))
        cls.P = copy_example("market_stall", cls.tmp)
        # few small views keep the test quick; the maths is the same as the default 108 views
        cls.res = ok("ink", "bake", cls.P, "--views", "8", "--elevations", "20,55", "--res", "512")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_two_maps_and_alpha(self):
        from PIL import Image

        size = json.loads((self.P / "project.json").read_text())["texture_size"]
        lines = Image.open(self.res["ink_lines"])
        gray = Image.open(self.res["gray"])
        alpha = Image.open(self.res["ink_lines_alpha"])
        self.assertEqual((lines.mode, lines.size), ("L", (size, size)))
        self.assertEqual((gray.mode, gray.size), ("L", (size, size)))
        self.assertEqual(alpha.mode, "RGBA")
        a = np.asarray(alpha)
        self.assertTrue((a[..., :3] == 0).all(), "the alpha map is black ink, all colour in alpha")
        self.assertTrue(np.array_equal(255 - a[..., 3], np.asarray(lines)), "alpha map and line map hold the same ink")
        cov = self.res["stats"]["ink_coverage_pct"]
        self.assertTrue(0.3 < cov < 40, f"ink should be lines, not empty or a fill: {cov}%")
        meta = json.loads(Path(self.res["meta"]).read_text())
        self.assertEqual(meta["settings"]["views_per_ring"], 8)
        self.assertFalse((self.P / "cache" / "main" / "ink_views").exists(), "view renders are removed")

    def test_gray_has_no_ink(self):
        """The grey map leaves the stack's lineart layers out: same as the albedo with them off."""
        from PIL import Image

        gray = np.asarray(Image.open(self.res["gray"]), np.float32) / 255
        stack = json.loads((self.P / "sets" / "main" / "stack.json").read_text())
        self.assertTrue(any(l["type"] == "lineart" for l in stack["layers"]))
        for l in stack["layers"]:
            if l["type"] == "lineart":
                l["enabled"] = False
        (self.P / "sets" / "main" / "stack.json").write_text(json.dumps(stack))
        alb = np.asarray(Image.open(ok("evaluate", self.P)["albedo"]).convert("RGB"), np.float32) / 255
        luma = 0.2126 * alb[..., 0] + 0.7152 * alb[..., 1] + 0.0722 * alb[..., 2]
        self.assertLess(float(np.abs(luma - gray).max()), 2.5 / 255)

    def test_bad_settings_are_refused(self):
        code, data = hp("ink", "bake", self.P, "--keep", "1.5")
        self.assertNotEqual(code, 0)
        self.assertEqual(data.get("error"), "invalid_params")
        code, data = hp("ink", "bake", self.P, "--elevations", "95")
        self.assertEqual(data.get("error"), "invalid_params")

    def test_filter_keeps_lines_most_views_agree_on(self):
        from handpaint import ink

        g = {"count": np.array([20, 20, 20, 1], np.float32), "seen": np.array([10, 10, 10, 1], np.float32),
             "line": np.array([9, 4.5, 1, 1], np.float32), "inside": None}
        cov, ratio = ink.filtered_ink(g, 108, 0.4)
        self.assertGreater(cov[0], 0.99)            # 90% of the views drew it
        self.assertGreater(cov[1], 0.5)             # 45%
        self.assertLess(cov[2], 0.01)               # 10%: a line only a few angles see
        self.assertEqual(cov[3], 0)                 # seen by too few views to judge

    def test_tone_steps(self):
        from handpaint import ink

        v = ink.posterize(np.linspace(0, 1, 101, dtype=np.float32), 3)
        self.assertEqual(len(np.unique(v)), 3)
        self.assertEqual(ink.plan_render(150, 4.0, 4.0)[0], 1024)


if __name__ == "__main__":
    unittest.main()
