"""Soft material borders, crack brushes, cameras solved from a reference picture, and the editor and agent routes to them."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from _common import ROOT, copy_example, first_set, hp, ok, sha, stack_json

sys.path.insert(0, str(ROOT))


def albedo(P):
    ok("evaluate", P)
    return np.asarray(Image.open(P / "cache" / first_set(P) / "albedo.png").convert("RGB"), np.int16)


def ref_camera(P, size=800):
    """A made-up picture of the project seen from a known camera, with pairs taken from the mesh's own corners."""
    from handpaint import refcam
    from handpaint.meshio import read_glb
    from handpaint.project import Project
    from handpaint.stack import Stack
    p = Project.open(str(P))
    V = np.unique(np.asarray(read_glb(p.mesh_path, Stack(p, first_set(P)).materials())["V"], float).round(4), axis=0)
    mid, rad = V.mean(0), np.linalg.norm(V - V.mean(0), axis=1).max()
    q = [0.6, 0.5, 0.03, np.log(1500.0), 420, 380, *mid, np.log(5 * rad)]
    pick = V[np.random.default_rng(1).choice(len(V), 14, replace=False)]
    uv = refcam._project(q, pick)[0]
    return [[*map(float, a), *map(float, b)] for a, b in zip(uv, pick)], size


class BlendCrackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_bc_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def fresh(self, name):
        return copy_example(name, Path(tempfile.mkdtemp(dir=self.tmp)))

    # ------------------------------------------------------------ border
    def test_border_is_local_follows_colour_and_undoes(self):
        P = self.fresh("stone_wall_block")
        before = albedo(P)
        l = ok("layer", "add", P, "--type", "material_blend", "--params", '{"a":"M_Wall","b":"M_Floor"}')["layer"]
        types = [x["type"] for x in stack_json(P)["layers"]]
        self.assertLess(types.index("material_blend"), types.index("lineart"))       # under the ink
        self.assertAlmostEqual(l["params"]["size_scale"], 3.0918 / 5.731, places=2)  # in proportion to the model
        on = albedo(P)
        share = (np.abs(on - before).max(-1) > 1).mean()
        self.assertGreater(share, 0.002)
        self.assertLess(share, 0.35)
        # a new floor colour reaches the wall side of the border, with no edit of the layer
        ok("palette", "set", P, "--material", "M_Floor", "--role", "base", "--color", "#20c020")
        ok("layer", "update", P, l["id"], "--enabled", "false")
        off2 = albedo(P)
        ok("layer", "update", P, l["id"], "--enabled", "true")
        on2 = albedo(P)
        d = on2 - off2
        greener = (d[..., 1] - d[..., 0] > 6)
        self.assertGreater(greener.sum(), 50)
        # the geometry part comes from the cache the second time
        self.assertTrue(list((P / "cache" / "main").glob("border_*.npz")))
        for _ in range(4):
            ok("undo", P)
        self.assertTrue((albedo(P) == before).all())

    def test_border_styles_and_errors(self):
        P = self.fresh("ruin_pillar")
        l = ok("layer", "add", P, "--type", "material_blend")["layer"]          # materials filled in
        self.assertEqual({l["params"]["a"], l["params"]["b"]}, {"M_Floor", "M_Stone"})
        shas = set()
        for s in ("brush", "fade", "steps"):
            ok("layer", "update", P, l["id"], "--params", json.dumps({"style": s}))
            albedo(P)
            shas.add(sha(P / "cache" / "main" / "albedo.png"))
        self.assertEqual(len(shas), 3)
        for bad in ({"style": "x"}, {"a": "M_None"}, {"a": "M_Stone", "b": "M_Stone"}, {"width_a": -1}):
            self.assertNotEqual(hp("layer", "update", P, l["id"], "--params", json.dumps(bad))[0], 0, bad)
        one = self.fresh("sample_block")
        code, d = hp("layer", "add", one, "--type", "material_blend")
        self.assertEqual(d["error"], "one_material")

    # ------------------------------------------------------------ cracks
    def test_crack_add_level_remove(self):
        P = self.fresh("sample_block")
        before = albedo(P)
        line = {"points": [[-0.3, -0.5, 0.9], [0.0, -0.5, 0.7], [0.3, -0.5, 0.6]]}
        d = ok("crack", "add", P, "--lines", json.dumps([line, dict(line, brush="nut_toc", width=0.01, seed=9)]))
        self.assertEqual(d["added"], ["c1", "c2"])
        full = np.abs(albedo(P) - before).max(-1)
        self.assertGreater((full > 8).sum(), 30)
        self.assertLess((full > 1).mean(), 0.05)
        lv = ok("crack", "level", P, "nhat")
        self.assertEqual((lv["opacity"], lv["width_scale"]), (0.7, 0.5))
        self.assertLess(np.abs(albedo(P) - before).sum(), 0.75 * full.sum() * 3)
        self.assertEqual(ok("crack", "remove", P, "c1")["lines_total"], 1)
        self.assertEqual(ok("crack", "add", P, "--lines", json.dumps(line))["added"], ["c1"])   # a free id
        self.assertEqual(ok("crack", "remove", P, "c1,c2")["lines_total"], 0)
        self.assertTrue((albedo(P) == before).all())

    def test_crack_errors(self):
        P = self.fresh("sample_block")
        for bad, err in ((["--lines", '[{"points":[[0,0,0]]}]'], "bad_line"),
                         (["--lines", '[{"points":[[0,0,0],[1,0,0]],"brush":"x"}]'], "unknown_brush"),
                         (["--lines", '[{"points":[[0,0],[1,0]]}]'], "bad_line"),
                         (["--lines", '[{"points":[[1,1],[4,4]]}]', "--camera", "khong_co"], "unknown_camera")):
            code, d = hp("crack", "add", P, *bad)
            self.assertEqual((code != 0, d.get("error")), (True, err), bad)
        self.assertEqual(hp("crack", "remove", P, "c1")[1]["error"], "no_crack_layer")

    def test_project_brush_file(self):
        P = self.fresh("sample_block")
        (P / "brushes").mkdir(exist_ok=True)
        f = P / "brushes" / "cracks.json"
        f.write_text('{"brushes": {"to": {"label": "To", "width": 0.05}, "nut_toc": {"width": 0.02}}}', "utf-8")
        b = {x["name"]: x for x in ok("crack", "brushes", P)["brushes"]}
        self.assertEqual((b["to"]["width"], b["nut_toc"]["width"], b["nut_toc"]["label"]), (0.05, 0.02, "Nứt tóc"))
        f.write_text('{"brushes": {"to": {"profile": [[0, 1]]}}}', "utf-8")
        self.assertEqual(hp("crack", "brushes", P)[1]["error"], "bad_brush")

    # ------------------------------------------------------------ camera
    def test_camera_and_cracks_on_picture(self):
        P = self.fresh("sample_block")
        pairs, size = ref_camera(P)
        img = self.tmp / "anh.png"
        Image.new("RGB", (size, size - 60), (90, 90, 90)).save(img)
        d = ok("camera", "solve", P, "--image", img, "--pairs", json.dumps(pairs), "--name", "goc_a")
        self.assertLess(d["mean_error_px"], 0.6)
        self.assertEqual([c["name"] for c in ok("camera", "list", P)["cameras"]], ["goc_a"])
        # a pixel on the picture and the model point it was made from
        from handpaint.picking import project_points
        cam = json.loads((P / "cameras" / "goc_a.json").read_text("utf-8"))
        line = {"points": [[400, 360], [430, 385]]}
        ok("crack", "add", P, "--lines", json.dumps(line), "--camera", "goc_a")
        pts = np.array([l for l in stack_json(P)["layers"] if l["type"] == "crack_lines"][0]["params"]["lines"][0]["points"])
        x, y, *_ = project_points(pts, cam)
        self.assertLess(np.hypot(x[0] - 400, y[0] - 360), 0.5)
        self.assertLess(np.hypot(x[-1] - 430, y[-1] - 385), 0.5)
        code, e = hp("crack", "add", P, "--lines", '{"points":[[2,2],[5,5]]}', "--camera", "goc_a")
        self.assertEqual(e["error"], "off_mesh")
        self.assertEqual(hp("camera", "solve", P, "--image", img, "--pairs", json.dumps(pairs[:5]))[1]["error"], "few_points")
        flat = [[a, b, c, 0.0, e] for a, b, c, _, e in pairs]
        self.assertEqual(hp("camera", "solve", P, "--image", img, "--pairs", json.dumps(flat))[1]["error"], "flat_points")
        self.assertEqual(hp("camera", "solve", P, "--image", img, "--pairs", json.dumps(pairs), "--name", "front")[1]["error"], "bad_name")
        ok("camera", "remove", P, "goc_a")
        self.assertEqual(list((P / "cameras").iterdir()), [])

    def test_blender_sees_the_same_camera(self):
        try:
            import bpy  # noqa: F401
        except ImportError:
            self.skipTest("needs Blender")
        P = self.fresh("sample_block")
        pairs, size = ref_camera(P)
        img = self.tmp / "anh2.png"
        Image.new("RGB", (size, size)).save(img)
        ok("camera", "solve", P, "--image", img, "--pairs", json.dumps(pairs), "--name", "goc_a")
        out = self.tmp / "v.png"
        ok("preview", P, "--camera", "goc_a", "--size", "400", "--out", out)
        from handpaint.meshio import read_glb
        from handpaint.picking import project_points
        from handpaint.project import Project
        from handpaint.stack import Stack
        p = Project.open(str(P))
        V = np.asarray(read_glb(p.mesh_path, Stack(p, first_set(P)).materials())["V"], float)
        cam = json.loads((P / "cameras" / "goc_a.json").read_text("utf-8"))
        x, y, *_ = project_points(V, dict(cam, res=400))
        im = np.asarray(Image.open(out).convert("RGB"), int)[20:]          # below the label
        ys, xs = np.nonzero(np.abs(im - im[-1, -1]).sum(-1) > 24)
        self.assertLess(np.abs(np.array([x.min(), x.max(), y.max()]) - [xs.min(), xs.max(), ys.max() + 20]).max(), 2.5)

    # ------------------------------------------------------------ smart materials
    def test_smart_material_keeps_border_drops_cracks(self):
        import os
        os.environ["HP_LIB"] = str(self.tmp / "lib")
        try:
            P = self.fresh("stone_wall_block")
            ok("layer", "add", P, "--type", "material_blend", "--params", '{"a":"M_Wall","b":"M_Floor"}')
            ok("crack", "add", P, "--lines", '{"points":[[0,0,0.1],[0.2,0,0.1]]}')
            d = ok("smart", "save-from", P, "--as", "thu_mep")
            self.assertIn("crack_lines", [x["type"] for x in d["dropped"]])
            Q = self.fresh("ruin_pillar")
            ok("smart", "apply", "thu_mep", Q, "--map", "M_Wall=M_Stone,M_Floor=M_Floor", "--scale", "2")
            l = [x for x in stack_json(Q)["layers"] if x["type"] == "material_blend"][0]["params"]
            self.assertEqual((l["a"], l["b"]), ("M_Stone", "M_Floor"))
            self.assertAlmostEqual(l["size_scale"], 2 * 0.539, places=2)
        finally:
            os.environ.pop("HP_LIB")

    # ------------------------------------------------------------ editor
    def test_page_camera_maths(self):
        """crack.js puts the three.js camera exactly under the picture, at any zoom and pan."""
        node = shutil.which("node")
        if not node:
            self.skipTest("needs node")
        from handpaint import refcam
        P = self.fresh("sample_block")
        pairs, size = ref_camera(P)
        cam = refcam.solve(pairs, size)
        js = """
import { readFileSync } from 'node:fs';
const src = readFileSync(process.argv[2], 'utf8');
const { pictureCamera, zoomAt, fit } = await import('data:text/javascript;base64,' + Buffer.from(src).toString('base64'));
const { cam, pairs } = JSON.parse(readFileSync(process.argv[3], 'utf8'));
let v = fit(1200, 700, 800, 800), worst = 0;
for (let r = 0; r < 3; r++) {
  const c = pictureCamera(cam, v, 1200, 700);
  for (const [px, py, x, y, z] of pairs) {
    const p = [x, z, -y].map((a, k) => a - c.world[12 + k]);
    const e = [0, 1, 2].map((k) => p[0] * c.world[4 * k] + p[1] * c.world[4 * k + 1] + p[2] * c.world[4 * k + 2]).concat(1);
    const q = [0, 1, 2, 3].map((i) => [0, 1, 2, 3].reduce((s, j) => s + c.projection[4 * j + i] * e[j], 0));
    worst = Math.max(worst, Math.hypot((q[0] / q[3] + 1) * 600 - v.x - v.k * px, (1 - q[1] / q[3]) * 350 - v.y - v.k * py) / v.k);
  }
  v = zoomAt(v, 300, 500, 1.7);
}
console.log(worst);
"""
        (self.tmp / "t.mjs").write_text(js, "utf-8")
        (self.tmp / "c.json").write_text(json.dumps({"cam": cam, "pairs": pairs}), "utf-8")
        r = subprocess.run([node, self.tmp / "t.mjs", ROOT / "handpaint/web/crack.js", self.tmp / "c.json"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(float(r.stdout), 1.5)


if __name__ == "__main__":
    unittest.main()
