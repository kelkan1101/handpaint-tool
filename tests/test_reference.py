"""0.1.6: weathering generators (rust, moss, dirt), reference picture -> smart material, stylized presets."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from _common import ROOT, copy_example, ok, stack_json

LIB = Path(tempfile.mkdtemp(prefix="hp_reflib_"))
os.environ["HP_LIB"] = str(LIB)


def make_reference(path: Path):
    """A grey metal swatch with orange-brown rust patches, made here so the test needs no download."""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as ndi

    rng = np.random.default_rng(4)
    n = ndi.gaussian_filter(rng.random((256, 256)), 9, mode="wrap")
    n = (n - n.min()) / (n.max() - n.min())
    img = np.zeros((256, 256, 3), np.float32) + np.array([0.52, 0.55, 0.58])
    img += (rng.random((256, 256, 1)) - 0.5) * 0.04
    m = n > 0.78
    img[m] = np.array([0.55, 0.30, 0.16])
    Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(path)
    return float(m.mean())


class ReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_ref_"))
        cls.ref = cls.tmp / "rusty_metal.png"
        cls.rust_share = make_reference(cls.ref)

    def fresh(self, name):
        d = Path(tempfile.mkdtemp(dir=self.tmp))
        P = copy_example(name, d)
        ok("stack-init", P, "--preset", "empty", "--force")
        return P

    def test_rust_generator_hits_its_coverage(self):
        P = self.fresh("stone_wall_block")
        rec = {"gen": "rust", "material": "M_Wall", "coverage": 0.2}
        d = ok("layer", "add", P, "--type", "image", "--params", json.dumps({"kind": "rgba", "recipe": rec}),
               "--mask", json.dumps({"material": "M_Wall"}))
        g = d["generated"][0] if isinstance(d.get("generated"), list) else d["generated"]
        self.assertEqual(g["shape_texture"], "hp01_mask_rust")
        self.assertGreater(g["streak_texels"], 0)          # walls get streaks below the patches
        self.assertGreater(g["coverage_any"], 0.2)
        self.assertLess(g["coverage"], 0.35)

    def test_moss_and_dirt_presets_run(self):
        P = self.fresh("ruin_pillar")
        for gen in ("moss", "dirt"):
            rec = {"gen": gen, "material": "M_Stone", "bands": 3}
            ok("layer", "add", P, "--type", "image", "--params", json.dumps({"kind": "rgba", "recipe": rec}))
        self.assertEqual(len(stack_json(P)["layers"]), 2)

    def test_analyze_finds_the_rust(self):
        d = ok("ref", "analyze", self.ref, "--out", self.tmp / "sheet.png")
        self.assertTrue((self.tmp / "sheet.png").is_file())
        kinds = [a["kind"] for a in d["accents"]]
        self.assertIn("rust", kinds)
        a = d["accents"][kinds.index("rust")]
        self.assertAlmostEqual(a["share"], self.rust_share, delta=0.05)

    def test_draft_compare_and_save(self):
        P = self.fresh("stone_wall_block")
        d = ok("ref", "draft", P, "--image", self.ref, "--material", "M_Wall", "--save-as", "ref_test_metal")
        types = [l["type"] for l in stack_json(P)["layers"]]
        self.assertIn("image", types)                       # one weathering layer for the rust
        self.assertTrue(d["fit"]["steps"])
        self.assertTrue((Path(d["smart"]["folder"]) / "smart.json").is_file())
        c = ok("ref", "compare", P, "--image", self.ref, "--material", "M_Wall", "--no-evaluate")
        self.assertGreater(c["score"], 60)
        self.assertTrue(Path(c["image"]).is_file())
        # the draft with its palette fit is one undo step
        ok("undo", P)
        self.assertEqual(stack_json(P)["layers"], [])

    def test_stylized_presets_apply(self):
        names = [s["name"] for s in ok("smart", "list")["smart_materials"]]
        for n in ("stylized_rusty_iron", "stylized_stone_blocks", "stylized_mossy_rock", "stylized_wood_planks"):
            self.assertIn(n, names)
        P = self.fresh("ruin_pillar")
        d = ok("smart", "apply", "stylized_rusty_iron", P, "--map", "main=M_Stone")
        self.assertGreaterEqual(len(d["generated"]), 3)

    def test_mcp_lists_reference_tools_and_guide(self):
        sys.path.insert(0, str(ROOT))
        from handpaint.mcp_server import Server
        s = Server()
        names = {t["name"] for t in s.handle({"method": "tools/list"})["tools"]}
        self.assertTrue({"reference_analyze", "reference_draft", "reference_compare", "material_guide"} <= names)
        r = s.handle({"method": "tools/call", "params": {"name": "material_guide", "arguments": {"topic": "reference"}}})
        self.assertIn("reference_compare", r["content"][0]["text"])
        self.assertEqual(len(s.handle({"method": "prompts/list"})["prompts"]), 2)


if __name__ == "__main__":
    unittest.main()
