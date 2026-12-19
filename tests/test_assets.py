"""Asset library: alphas and texture sets (hp assets list/add/sheet), and textures projected onto a mesh."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

from _common import ROOT, copy_example, hp, ok, stack_json
from test_pbr import make_set

sys.path.insert(0, str(ROOT))


class AssetLibrary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_assets_"))
        cls.old_lib = os.environ.get("HP_LIB")
        os.environ["HP_LIB"] = str(cls.tmp / "lib")   # a user library of our own, so nothing real is touched

    @classmethod
    def tearDownClass(cls):
        if cls.old_lib is None:
            os.environ.pop("HP_LIB", None)
        else:
            os.environ["HP_LIB"] = cls.old_lib
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_builtin_library_lists_with_licences(self):
        al = ok("assets", "list", "--kind", "alpha")["alphas"]
        tx = ok("assets", "list", "--kind", "texture")["textures"]
        self.assertGreaterEqual(len(al), 16)
        self.assertGreaterEqual(len(tx), 8)
        for row in al + tx:
            self.assertTrue(row.get("license"), row["name"])
        stone = next(t for t in tx if t["name"] == "stone_bricks")
        self.assertIn("albedo", stone["maps"])
        self.assertIn("height", stone["maps"])

    def test_add_alpha_needs_licence_and_becomes_a_brush_tip(self):
        pic = self.tmp / "my_crack.jpg"
        Image.fromarray((np.random.default_rng(1).random((300, 200)) * 255).astype(np.uint8)).convert(
            "RGB").save(pic)
        code, data = hp("assets", "add", pic, "--kind", "alpha", "--license", "")
        self.assertNotEqual(code, 0)
        self.assertEqual(data.get("code", data.get("error")), "no_license")
        r = ok("assets", "add", pic, "--kind", "alpha", "--license", "CC0-1.0", "--name", "my_crack",
               "--source", "test")
        self.assertEqual(r["added"], ["my_crack"])
        f = Path(os.environ["HP_LIB"]) / "assets" / "alphas" / "my_crack.png"
        self.assertEqual(Image.open(f).mode, "L")
        cr = json.loads((f.parent / "credits.json").read_text("utf-8"))
        self.assertEqual(cr["my_crack"]["license"], "CC0-1.0")
        from handpaint.paint import tip_names
        self.assertIn("my_crack", tip_names())
        self.assertIn("crack_branch", tip_names())   # a built-in library alpha
        code, data = hp("assets", "add", pic, "--kind", "alpha", "--license", "CC0-1.0", "--name", "my_crack")
        self.assertEqual(data.get("code", data.get("error")), "exists")

    def test_add_texture_zip_keeps_only_pictures(self):
        src = self.tmp / "set_src"
        make_set(src, size=128)
        (src / "readme.txt").write_text("not a picture", encoding="utf-8")
        z = self.tmp / "Rock_1K-PNG.zip"
        with zipfile.ZipFile(z, "w") as zf:
            for f in src.iterdir():
                zf.write(f, f"Rock_1K-PNG/{f.name}")
        r = ok("assets", "add", z, "--kind", "texture", "--license", "CC0-1.0", "--name", "rock_test")
        t = Path(r["dir"])
        names = sorted(p.name for p in t.iterdir())
        self.assertTrue(all(n.endswith(".png") for n in names), names)
        self.assertIn("rock_test_BaseColor.png", names)
        self.assertIn("rock_test_Height.png", names)
        self.assertEqual(Image.open(t / "rock_test_Height.png").mode, "I;16")
        rows = ok("assets", "list", "--kind", "texture")["textures"]
        self.assertIn("rock_test", [x["name"] for x in rows])

    def test_sheet(self):
        out = self.tmp / "sheet.png"
        r = ok("assets", "sheet", "--out", out)
        self.assertTrue(out.exists())
        self.assertGreaterEqual(r["alphas"], 16)


class TextureOnMesh(unittest.TestCase):
    """A library texture projected onto the wall block, one material at a time."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_texmesh_"))
        cls.P = copy_example("stone_wall_block", cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_triplanar_per_material_slot(self):
        r = ok("pbr", "import", self.P, "--texture", "stone_bricks", "--tile", "1.0",
               "--material", "M_Wall", "--slot", "wall")
        self.assertEqual(r["projection"]["mode"], "triplanar")
        self.assertEqual(r["slot"], "wall")
        layers = [l for l in stack_json(self.P)["layers"] if l["name"].startswith("PBR wall:")]
        self.assertTrue(layers)
        tones = [l for l in layers if l["type"] == "tone"]
        self.assertTrue(any(str(l["params"].get("source", "")).endswith("@wall") for l in tones), tones)
        maps = ok("pbr", "maps", self.P, "--slot", "wall")
        self.assertEqual(maps["projection"]["mode"] if isinstance(maps["projection"], dict)
                         else maps["projection"], "triplanar")
        # a second texture on the other material keeps the first one's layers
        ok("pbr", "import", self.P, "--texture", "stone_cobble", "--tile", "1.4",
           "--material", "M_Floor", "--slot", "floor")
        names = [l["name"] for l in stack_json(self.P)["layers"]]
        self.assertTrue(any(n.startswith("PBR wall:") for n in names))
        self.assertTrue(any(n.startswith("PBR floor:") for n in names))
        # re-import of one slot replaces only that slot's layers
        before = sum(n.startswith("PBR wall:") for n in names)
        ok("pbr", "import", self.P, "--texture", "stone_bricks", "--tile", "0.8",
           "--material", "M_Wall", "--slot", "wall")
        names2 = [l["name"] for l in stack_json(self.P)["layers"]]
        self.assertEqual(sum(n.startswith("PBR wall:") for n in names2), before)

    def test_unknown_texture(self):
        code, data = hp("pbr", "import", self.P, "--texture", "no_such_texture")
        self.assertNotEqual(code, 0)
        self.assertEqual(data.get("code", data.get("error")), "unknown_texture")


if __name__ == "__main__":
    unittest.main()
