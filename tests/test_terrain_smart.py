"""0.1.7: terrain_cliff_mossy, terrain_rock_bare and the generators they brought."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from _common import copy_example, hp, ok, stack_json

LIB = Path(tempfile.mkdtemp(prefix="hp_terrainlib_"))
os.environ["HP_LIB"] = str(LIB)


def picture(P, layer):
    return np.asarray(Image.open(P / "sets" / "main" / layer["params"]["file"]), np.float32) / 255


class TerrainSmartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_terrain_"))
        cls.P = copy_example("sample_block", cls.tmp / "a")
        cls.res = ok("smart", "apply", "terrain_cliff_mossy", cls.P)
        cls.st = stack_json(cls.P)
        cls.by = {l["name"][:3].strip(): l for l in cls.st["layers"]}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)
        shutil.rmtree(LIB, ignore_errors=True)

    def ctx(self):
        from handpaint.generators import Ctx
        from handpaint.project import Project
        return Ctx(Project.open(self.P), "main").repaired()

    def test_listed_and_applied(self):
        e = {s["name"]: s for s in ok("smart", "list")["smart_materials"]}
        for n in ("terrain_cliff_mossy", "terrain_rock_bare"):
            self.assertEqual((e[n]["source"], e[n]["slots"], e[n]["layers"]), ("builtin", ["main"], 16))
            self.assertTrue(e[n]["preview"])
        self.assertEqual(len(self.res["generated"]), 7)
        self.assertTrue(Path(self.res["albedo"]).is_file())

    def test_moss_stays_on_top(self):
        a = picture(self.P, self.by["11"])[..., 3]
        c = self.ctx()
        inside = c.valid
        top = inside & (c.N[..., 2] > 0.8)
        wall = inside & (np.abs(c.N[..., 2]) < 0.3)
        self.assertGreater((a[top] > 0.4).mean(), 0.2)
        k = self.res["size_scale"]
        tops = np.unique(np.round(c.P[top][:, 2], 2))
        drop = np.min(np.where(tops[None] >= c.P[wall][:, 2:3] - 0.02, tops[None] - c.P[wall][:, 2:3], 9), axis=1)
        self.assertEqual(int(((a[wall] > 0.4) & (drop > 0.038 * k * 1.7 + 0.02)).sum()), 0)

    def test_edge_line_only_brightens(self):
        l = self.by["09"]
        self.assertEqual(l["params"]["kind"], "light")
        im = picture(self.P, l)
        self.assertGreaterEqual(im.min(), 0.49)
        self.assertGreater((im.max(-1) > 0.65).sum(), 500)

    def test_noise_scales_with_the_model(self):
        k = self.res["size_scale"]
        self.assertNotEqual(k, 1.0)
        self.assertAlmostEqual(self.by["05"]["params"]["scale"], 0.13 * k, places=4)
        P = copy_example("sample_block", self.tmp / "b")
        ok("smart", "apply", "stylized_mossy_rock", P, "--scale", "2", "--no-evaluate")
        v = [l for l in stack_json(P)["layers"] if l["type"] == "color_variation"][0]
        self.assertEqual(v["params"]["scale"], 0.45)       # not asked for by that one

    def test_bare_rock_has_no_moss(self):
        P = copy_example("ruin_pillar", self.tmp / "c")
        d = ok("smart", "apply", "terrain_rock_bare", P, "--map", "main=M_Stone")
        gens = [g["gen"] for g in d["generated"]]
        self.assertIn("brush_patches", gens)
        self.assertNotIn("moss", gens)

    def test_bad_values_are_refused(self):
        for r in ('{"gen":"cracks","material":"M_Sample","start_on":"top"}',
                  '{"gen":"brush_patches","material":"M_Sample","colors":["#12"]}'):
            code, d = hp("layer", "add", self.P, "--type", "image", "--params", '{"recipe":' + r + "}")
            self.assertNotEqual(code, 0)
            self.assertIn(d["error"], ("bad_recipe", "bad_color"))


if __name__ == "__main__":
    unittest.main()
