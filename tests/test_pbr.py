"""PBR set -> hand-painted layers (hp pbr import / pbr maps, the tone layer type)."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from _common import ROOT, copy_example, hp, ok, stack_json

sys.path.insert(0, str(ROOT))


def _albedo(P):
    return np.asarray(Image.open(P / "cache" / "main" / "albedo.png").convert("RGB"), np.float32)


def make_set(d: Path, size=256):
    """A small fake PBR set: bumps in the height, AO in the dents, a metal stripe."""
    d.mkdir(parents=True, exist_ok=True)
    y, x = np.mgrid[0:size, 0:size] / size
    h = (np.sin(x * 18) * np.sin(y * 18) * 0.5 + 0.5)
    ao = 0.35 + 0.65 * h
    gy, gx = np.gradient(h * 4)
    n = np.dstack([-gx, -gy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    metal = ((y > 0.45) & (y < 0.55)).astype(float)
    rough = 0.8 - 0.5 * metal
    alb = np.dstack([0.55 + 0.1 * h, 0.5 + 0.08 * h, 0.45 + 0.05 * h])
    g8 = lambda a: Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    g8(alb).save(d / "rock_BaseColor.png")
    g8(ao).save(d / "rock_AmbientOcclusion.png")
    g8(h).save(d / "rock_Displacement.png")
    g8(n * 0.5 + 0.5).save(d / "rock_NormalGL.png")
    g8(rough).save(d / "rock_Roughness.png")
    g8(metal).save(d / "rock_Metalness.png")
    return d


class PBRTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_test_pbr_"))
        cls.base = copy_example("sample_block", cls.tmp)
        ok("evaluate", cls.base)
        cls.before = _albedo(cls.base)
        cls.maps = make_set(cls.tmp / "maps")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def fresh(self):
        d = Path(tempfile.mkdtemp(dir=self.tmp))
        P = d / "p.hpp"
        shutil.copytree(self.base, P)
        return P

    def test_guess_role(self):
        from handpaint import pbr
        cases = {"Rock_BaseColor.png": "albedo", "rock_diff_2k.jpg": "albedo", "x_AmbientOcclusion.png": "ao",
                 "x_ao.png": "ao", "x_Displacement.png": "height", "x_height.png": "height",
                 "x_NormalGL.png": "normal", "x_nor_dx_2k.png": "normal", "x_Roughness.png": "roughness",
                 "x_Metalness.png": "metallic", "readme.txt": None}
        for name, role in cases.items():
            self.assertEqual(pbr.guess_role(name), role, name)
        self.assertEqual(pbr.normal_format_of("x_NormalDX.png"), "dx")

    def test_import_makes_layers_and_changes_texture(self):
        P = self.fresh()
        r = ok("pbr", "import", P, "--dir", self.maps)
        names = [l["name"] for l in r["layers"]]
        self.assertTrue(any("albedo" in n for n in names), names)
        self.assertTrue(any("AO" in n for n in names), names)
        self.assertGreaterEqual(len(names), 5)
        st = stack_json(P)
        tones = [l for l in st["layers"] if l["type"] == "tone"]
        self.assertTrue(tones)
        a = _albedo(P)
        self.assertGreater(np.abs(a - self.before).max(), 20)
        m = ok("pbr", "maps", P)
        self.assertIn("ao", m["maps"])
        self.assertIn("pbr_occlusion", m["derived"])

    def test_reimport_replaces_not_stacks(self):
        P = self.fresh()
        ok("pbr", "import", P, "--dir", self.maps)
        n1 = len(stack_json(P)["layers"])
        ok("pbr", "import", P, "--dir", self.maps, "--strength", "0.5")
        n2 = len(stack_json(P)["layers"])
        self.assertEqual(n1, n2)

    def test_keep_base_and_undo(self):
        P = self.fresh()
        n0 = len(stack_json(P)["layers"])
        r = ok("pbr", "import", P, "--dir", self.maps, "--keep-base")
        self.assertFalse(any("albedo" in l["name"] for l in r["layers"]))
        ok("undo", P)
        self.assertEqual(len(stack_json(P)["layers"]), n0)

    def test_missing_map_is_a_clear_error(self):
        P = self.fresh()
        ok("layer", "add", P, "--type", "tone", "--params", json.dumps({"source": "pbr_occlusion"}))
        code, data = hp("evaluate", P)
        self.assertNotEqual(code, 0)
        self.assertEqual(data.get("error"), "missing_map")

    def test_tone_on_tool_bake(self):
        P = self.fresh()
        ok("layer", "add", P, "--type", "tone", "--params",
           json.dumps({"source": "ao", "levels": [0.2, 0.8], "amount": -0.5, "steps": 3}))
        ok("evaluate", P)
        self.assertGreater(np.abs(_albedo(P) - self.before).max(), 10)


if __name__ == "__main__":
    unittest.main()
