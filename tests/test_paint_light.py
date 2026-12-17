"""Brushes and carving, coloured light baked into layers, base colour from a picture, cel mode."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from _common import copy_example, hp, ok, stack_json

# a short line across the top of sample_block (object space, metres)
def _albedo(P):
    return np.asarray(Image.open(P / "cache" / "main" / "albedo.png").convert("RGB"), np.float32)


class PaintLightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_test_pl_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def fresh(self):
        return copy_example("sample_block", Path(tempfile.mkdtemp(dir=self.tmp)))

    def top_line(self, P):
        mesh = json.loads((P / "project.json").read_text("utf-8"))["mesh"]
        lo, size = np.array(mesh["bbox_min"]), np.array(mesh["bbox_size"])
        z = float(lo[2] + size[2]) - 0.001
        a = lo + size * [0.25, 0.5, 0]
        b = lo + size * [0.75, 0.5, 0]
        r = float(size[:2].min()) * 0.08
        return [[float(a[0]), float(a[1]), z], [float(b[0]), float(b[1]), z]], r

    # ------------------------------------------------------------ brushes
    def test_brush_list_has_presets_and_tips(self):
        d = ok("brush", "list")
        names = {b["name"] for b in d["brushes"]}
        self.assertTrue({"reu", "vet_nut", "tron", "vuong"} <= names, names)
        self.assertIn("crack", d["tips"])
        self.assertIn("square", d["tips"])

    def test_tip_brush_paints_and_unknown_tip_refused(self):
        P = self.fresh()
        ok("evaluate", P)
        before = _albedo(P)
        pts, r = self.top_line(P)
        ok("paint", P, "--strokes", json.dumps({"space": "pos", "points": pts, "radius": r * 2,
                                                "brush": "tron", "color": "#00ff00"}))
        ok("evaluate", P)
        after = _albedo(P)
        changed = (np.abs(after - before).max(-1) > 20)
        self.assertGreater(changed.sum(), 200)
        green = after[changed]
        self.assertGreater((green[:, 1] - green[:, 0]).mean(), 10)
        code, d = hp("paint", P, "--strokes", json.dumps({"space": "pos", "points": pts, "radius": r,
                                                          "tip": "no_such_tip", "color": "#00ff00"}))
        self.assertEqual(d.get("error"), "unknown_tip")

    def _paint_diff(self, stroke):
        P = self.fresh()
        ok("evaluate", P)
        before = _albedo(P)
        ok("paint", P, "--strokes", json.dumps(stroke))
        ok("evaluate", P)
        return np.abs(_albedo(P) - before).max(-1)

    def test_square_brush_pressure_and_mirror(self):
        P0 = self.fresh()
        mesh = json.loads((P0 / "project.json").read_text("utf-8"))["mesh"]
        lo, size = np.array(mesh["bbox_min"]), np.array(mesh["bbox_size"])
        z = float(lo[2] + size[2]) - 0.001
        a, b = lo + size * [0.12, 0.5, 0], lo + size * [0.35, 0.5, 0]
        pts = [[float(a[0]), float(a[1]), z], [float(b[0]), float(b[1]), z]]
        r = float(size[:2].min()) * 0.12
        base = {"space": "pos", "points": pts, "radius": r, "brush": "vuong", "color": "#00ff00", "seed": 3}
        full = self._paint_diff(dict(base, flow=0.8))
        light = self._paint_diff(dict(base, flow=0.8, pressure=[0.15, 0.15]))
        both = self._paint_diff(dict(base, flow=0.8, mirror="x"))
        n_full = (full > 20).sum()
        self.assertGreater(n_full, 200)
        self.assertLess(light.mean(), full.mean() * 0.7)       # light pressure paints fainter
        self.assertGreater((both > 20).sum(), n_full * 1.4)      # mirror paints the other side too
        P = self.fresh()
        for bad in ({"mirror": "q"}, {"pressure": [0.5]}, {"pressure": [0.5, 2]}):
            code, d = hp("paint", P, "--strokes", json.dumps(dict(base, **bad)))
            self.assertEqual(d.get("error"), "bad_value", bad)

    def test_carve_cuts_layer_and_restore_puts_back(self):
        P = self.fresh()
        ok("evaluate", P)
        base = _albedo(P)
        layers = stack_json(P)["layers"]
        ink = [l["id"] for l in layers if l["type"] == "lineart"]
        target = ink[0] if ink else layers[-1]["id"]
        pts, r = self.top_line(P)
        stroke = {"space": "pos", "points": pts, "radius": r * 2, "brush": "tron"}
        d = ok("paint", P, "--carve", target, "--strokes", json.dumps(stroke))
        self.assertEqual(d["carve_total"], 1)
        self.assertTrue(d["added"][0]["erase"])
        ok("evaluate", P)
        cut = _albedo(P)
        self.assertGreater((np.abs(cut - base).max(-1) > 3).sum(), 0)
        lay = [l for l in ok("layer", "list", P)["layers"] if l["id"] == target][0]
        self.assertEqual(len(lay["carve"]), 1)
        ok("paint", P, "--carve", target, "--strokes", json.dumps(dict(stroke, restore=True)))
        ok("evaluate", P)
        back = _albedo(P)
        self.assertLess(np.abs(back - base).mean(), 0.6)
        ok("undo", P); ok("undo", P)
        self.assertNotIn("carve", [l for l in stack_json(P)["layers"] if l["id"] == target][0])

    def test_tip_import_into_project(self):
        P = self.fresh()
        img = self.tmp / "star.png"
        a = np.zeros((64, 64), np.uint8); a[16:48, 16:48] = 255
        Image.fromarray(a, "L").save(img)
        d = ok("brush", "import", img, "--name", "Ngôi sao", "--preset", "--project", P)
        self.assertEqual(d["tip"], "ngoi_sao")
        self.assertTrue((P / "brushes" / "tips" / "ngoi_sao.png").is_file())
        self.assertIn("ngoi_sao", ok("brush", "list", P)["tips"])
        pts, r = self.top_line(P)
        ok("paint", P, "--strokes", json.dumps({"space": "pos", "points": pts, "radius": r,
                                                "brush": "ngoi_sao", "color": "#ff0000"}))

    # ------------------------------------------------------------ coloured light
    def test_color_light_bake_matches_live(self):
        P = self.fresh()
        d = ok("layer", "add", P, "--type", "color_light", "--params",
               json.dumps({"line": True, "bands": 3}))
        lid = d["layer"]["id"]
        ok("evaluate", P)
        live = _albedo(P)
        b = ok("light", "bake", P, lid)
        kinds = [l["params"]["kind"] for l in b["layers"]]
        self.assertEqual(kinds[0], "light")
        st = stack_json(P)
        self.assertFalse([l for l in st["layers"] if l["id"] == lid][0]["enabled"])
        ok("evaluate", P)
        baked = _albedo(P)
        self.assertLess(np.abs(live - baked).mean(), 1.0)
        code, d = hp("light", "bake", P, st["layers"][0]["id"])
        self.assertNotEqual(d.get("ok"), True)

    # ------------------------------------------------------------ base colour
    def test_basecolor_import_changes_albedo(self):
        P = self.fresh()
        ok("evaluate", P)
        before = _albedo(P)
        img = self.tmp / "bc.png"
        g = np.zeros((128, 128, 4), np.uint8); g[..., 2] = 255; g[..., 3] = 255; g[:, :64, 3] = 0
        Image.fromarray(g, "RGBA").save(img)
        d = ok("basecolor", "import", P, img)
        self.assertEqual(d["layer"]["type"], "image")
        self.assertEqual(d["layer"]["params"]["kind"], "rgba")
        ok("evaluate", P)
        after = _albedo(P)
        self.assertGreater(np.abs(after - before).mean(), 1.0)

    # ------------------------------------------------------------ cel mode
    def test_cel_mode_settings_and_flat_export(self):
        P = self.fresh()
        self.assertNotEqual(ok("shader", "get", P)["shader"].get("light_mode"), "cel")
        code, d = hp("shader", "set", P, "cel_bands=4")
        self.assertEqual(d.get("error"), "bad_value")
        ok("shader", "set", P, "light_mode=cel", "cel_bands=2")
        e = ok("evaluate", P)
        self.assertTrue(Path(e["albedo_flat"]).is_file())
        ok("export", "web", P)
        man = json.loads(next((P / "export").rglob("*.handpaint.json")).read_text("utf-8"))
        self.assertEqual(man.get("light_mode"), "cel")
        self.assertTrue(man.get("cel_resolved"))


if __name__ == "__main__":
    unittest.main()
