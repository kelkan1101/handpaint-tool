"""Fixes from output QC v01 (20/12): relative --out, an object without UV, bake radii in metres,
the maintex preset, and a clear environment error when a package is missing."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from _common import PY, ROOT, copy_example, hp, ok
from test_new_robust import TWO

NO_UV_SECOND = TWO.replace("vt 0.5 0.5\nvt 1 0.5\nvt 0.5 1\nf 4/4 5/5 6/6", "f 4 5 6")


class QcV01(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_qc_"))
        (cls.tmp / "two.obj").write_text(TWO, encoding="utf-8")
        (cls.tmp / "one_no_uv.obj").write_text(NO_UV_SECOND, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_object_without_uv_is_named(self):
        code, d = hp("new", self.tmp / "one_no_uv.obj", "--out", self.tmp / "nouv.hpp", "--size", 256)
        self.assertEqual(d.get("error"), "no_uv", d)
        self.assertEqual(d.get("objects"), ["b"])
        self.assertFalse((self.tmp / "nouv.hpp").exists())

    def test_relative_out_is_the_current_folder(self):
        env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=str(ROOT))
        work = self.tmp / "here"
        work.mkdir()
        r = subprocess.run([PY, "-m", "handpaint.cli", "new", str(self.tmp / "two.obj"), "--out", "rel.hpp",
                            "--size", "256"], cwd=work, env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout[-400:])
        self.assertTrue((work / "rel.hpp" / "project.json").exists())
        self.assertEqual(json.loads(r.stdout)["project"], str((work / "rel.hpp").resolve()))

    def test_bake_radii_in_metres_and_from_the_largest_object(self):
        d = ok("new", self.tmp / "two.obj", "--out", self.tmp / "r.hpp", "--size", 256, "--ao-distance", "0.5",
               "--curv-distance", "0.02", "--bevel", "0.004")
        b = d["bake_settings"]
        self.assertEqual((b["ao_distance"], b["curv_distance"], b["bevel_radius"]), (0.5, 0.02, 0.004))
        d2 = ok("new", self.tmp / "two.obj", "--out", self.tmp / "r2.hpp", "--size", 256)
        diag = d2["mesh"]["largest_part_diagonal"]
        self.assertAlmostEqual(diag, 2 ** 0.5, places=3)          # one triangle, not the 3 m wide pair
        self.assertAlmostEqual(d2["bake_settings"]["ao_distance"], round(0.3 * diag, 4), places=4)

    def test_maintex_preset_gives_the_basetex_back_when_off(self):
        P = copy_example("sample_block", self.tmp / "mt")
        ok("stack-init", P, "--preset", "maintex", "--force")
        ls = ok("layer", "list", P)["layers"]
        self.assertEqual([l["type"] for l in ls], ["form_light", "cavity", "edge_highlight"])
        self.assertEqual(ls[0]["params"]["light_dir"], [0.0, 0.0, 1.0])
        size = json.loads((P / "project.json").read_text("utf-8"))["texture_size"]
        rng = np.random.default_rng(3)
        img = (rng.random((size, size, 3)) * 255).astype(np.uint8)
        Image.fromarray(img).save(self.tmp / "bt.png")
        ok("basecolor", "import", P, self.tmp / "bt.png")
        ls = ok("layer", "list", P)["layers"]
        self.assertEqual(ls[0]["type"], "image")                    # BaseTex goes below the effects
        for l in ls[1:]:
            ok("layer", "update", P, l["id"], "--opacity", "0")
        ok("evaluate", P)
        ok("texture", P, "--channel", "final", "--out", self.tmp / "back.png")
        self.assertTrue(np.array_equal(np.asarray(Image.open(self.tmp / "back.png").convert("RGB")), img))

    def test_padding_follows_the_nearest_island_pixel(self):
        """Shading layers do not paint the padding from empty bakes: a padding pixel gets the change made at
        its nearest island pixel, so with a one-colour BaseTex it ends up the same colour as that pixel."""
        from scipy.ndimage import distance_transform_edt
        P = copy_example("sample_block", self.tmp / "pad")
        ok("stack-init", P, "--preset", "maintex", "--force")
        size = json.loads((P / "project.json").read_text("utf-8"))["texture_size"]
        Image.new("RGB", (size, size), (100, 120, 140)).save(self.tmp / "flat.png")
        ok("basecolor", "import", P, self.tmp / "flat.png")
        ok("evaluate", P)
        ok("texture", P, "--channel", "final", "--out", self.tmp / "pad.png")
        ok("texture", P, "--channel", "bake:id", "--out", self.tmp / "id.png")
        out = np.asarray(Image.open(self.tmp / "pad.png").convert("RGB")).astype(int)
        cover = np.asarray(Image.open(self.tmp / "id.png").convert("RGB")).astype(int).sum(-1) > 5
        _, (iy, ix) = distance_transform_edt(~cover, return_indices=True)
        far = ~cover & (distance_transform_edt(~cover) > 3)
        self.assertTrue(far.any())
        self.assertLessEqual(np.abs(out[far] - out[iy[far], ix[far]]).max(), 1)

    def test_missing_package_is_an_environment_error(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        code = ("import sys, builtins; real = builtins.__import__\n"
                "def imp(n, *a, **k):\n"
                "    if n == 'bpy': raise ModuleNotFoundError(\"No module named 'bpy'\", name='bpy')\n"
                "    return real(n, *a, **k)\n"
                "builtins.__import__ = imp\n"
                "from handpaint.cli import main; sys.exit(main(sys.argv[1:]))")
        P = copy_example("sample_block", self.tmp / "env")
        r = subprocess.run([PY, "-c", code, "bake", str(P)], env=env, capture_output=True, text=True,
                           encoding="utf-8", cwd=tempfile.gettempdir())
        d = json.loads(r.stdout)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(d["error"], "environment")
        self.assertEqual(d["missing"], "bpy")


if __name__ == "__main__":
    unittest.main()
