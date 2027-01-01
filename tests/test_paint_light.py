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

    # ------------------------------------------------------------ grass brushes
    def test_grass_brushes_and_their_pictures(self):
        from handpaint.paint import load_tip, presets
        pre = presets()
        for k in ("co_mang", "co_mang_sang", "co_nhanh_le", "co_cum_dai", "co_bui", "co_ba_la", "co_bui_ba_la", "bui_la_hoa",
                  "rai_co_ba_la", "la_ba_la_le", "rai_la_nhon", "bui_la_nhon_le"):
            self.assertTrue(pre[k]["label"])
            for t in pre[k].get("tips") or [pre[k]["tip"]]:
                a = load_tip(t)
                self.assertEqual(a.shape[0], a.shape[1], t)
                self.assertGreater(a.max(), .95, t)
                self.assertLessEqual(a.shape[0], 1024, t)
                self.assertEqual(max(a[0].max(), a[-1].max(), a[:, 0].max(), a[:, -1].max()), 0, t)     # a free rim
        for a, b in zip(pre["co_mang"]["tips"], pre["co_mang_sang"]["tips"]):        # the light lies on its own mass
            self.assertLess((load_tip(b) > load_tip(a) + .02).mean(), 1e-4)

    def test_grass_rim_brush_is_thin_soft_and_along_the_stroke(self):
        from handpaint.paint import load_tip, presets, stroke_alpha, validate_stroke
        b = presets()["co_vien_mem"]
        self.assertEqual(b["label"], "Viền cỏ mềm")
        self.assertEqual(len(set(b["tips"])), 7)
        for t in b["tips"]:
            a, dense = load_tip(t), load_tip(t.replace("_shade", "_shape"))
            self.assertEqual(a.shape[0], a.shape[1], t)
            self.assertGreater(a.max(), .95, t)
            self.assertEqual(max(a[0].max(), a[-1].max(), a[:, 0].max(), a[:, -1].max()), 0, t)     # no straight border
            self.assertLess(a.mean(), dense.mean(), t)
        P, N, ok_ = self._plane()
        for seed in range(6):
            s = {"space": "pos", "points": [[.1, .5, 0], [.9, .5, 0]], "radius": .1, "brush": "co_vien_mem", "color": "#82a63a", "seed": seed}
            validate_stroke(s)
            a = stroke_alpha(s, P, ok_, 256, N=N)
            self.assertLess(a.max(), .92)                  # the stone shows through
            self.assertGreater(a.max(), .4)
            across = (a > .05).sum(0)[40:216] / 256
            self.assertGreater((across > 0).mean(), .9)    # no gaps along the border
            self.assertLess(np.median(across), .17)        # thinner than one dab is wide
        turned = stroke_alpha(dict(s, points=[[.5, .1, 0], [.5, .9, 0]]), P, ok_, 256, N=N)
        self.assertLess(np.median((turned > .05).sum(1)[40:216] / 256), .17)       # also along an upright stroke

    def test_rock_sheet_brushes(self):
        from handpaint.assets import list_alphas
        from handpaint.paint import load_tip, presets, stroke_alpha, validate_stroke
        rows = {r["name"]: r for r in list_alphas() if r["name"].startswith("van_da_")}
        self.assertEqual(len(rows), 21)
        pre = {k: v for k, v in presets().items() if k.startswith("van_da_")}
        self.assertEqual(sorted(pre), sorted(k for k in rows if not k.endswith("_xam")))     # a grey sheet is no brush
        self.assertTrue(all(r["license"] == "owner" and r["label"] for r in rows.values()))
        P, N, ok_ = self._plane()
        for k, b in pre.items():
            a = load_tip(b["tip"])
            self.assertGreater(a.max(), .95, k)
            self.assertEqual(max(a[0].max(), a[-1].max(), a[:, 0].max(), a[:, -1].max()), 0, k)     # no straight border
            s = {"space": "pos", "points": [[.5, .5, 0]], "radius": .4, "brush": k, "color": "#473424"}
            validate_stroke(s)
            self.assertGreater(stroke_alpha(s, P, ok_, 256, N=N).max(), .15, k)
        for light in ("van_da_nut_day_khe", "van_da_mang_nut_khe"):        # F: use these lightly only
            self.assertLess(pre[light]["flow"], .6 * pre["van_da_nut_cheo_khe"]["flow"])

    def _plane(self, n=256):
        y, x = np.mgrid[:n, :n].astype(np.float32) / n
        P = np.stack([x, 1 - y, np.zeros_like(x)], -1)
        return P, np.broadcast_to(np.float32([0, 0, 1]), P.shape), np.ones((n, n), bool)

    def test_tips_by_lot_flip_and_lay(self):
        from handpaint.paint import stroke_alpha, validate_stroke
        from handpaint.project import HPError
        P, N, ok_ = self._plane()
        base = {"space": "pos", "points": [[.2, .5, 0], [.8, .5, 0]], "radius": .09, "spacing": 1, "hardness": 1, "color": "#00ff00"}
        one = stroke_alpha(dict(base, tip="grass_cover_02_shape"), P, ok_, 256, N=N)
        two = stroke_alpha(dict(base, tips=["grass_cover_02_shape", "grass_sprig_01_shape"]), P, ok_, 256, N=N)
        flip = stroke_alpha(dict(base, tip="grass_cover_02_shape", flip=True), P, ok_, 256, N=N)
        self.assertGreater(np.abs(one - two).mean(), .005)
        self.assertGreater(np.abs(one - flip).mean(), .005)
        np.testing.assert_array_equal(two, stroke_alpha(dict(base, tips=["grass_cover_02_shape", "grass_sprig_01_shape"]),
                                                        P, ok_, 256, N=N))
        own = stroke_alpha(dict(base, brush="co_mang", tip="round"), P, ok_, 256, N=N)     # a stroke's own tip wins
        np.testing.assert_array_equal(own, stroke_alpha(dict(base, brush="co_mang", tips=["round"]), P, ok_, 256, N=N))
        for bad in ({"tips": []}, {"tips": "round"}, {"tips": ["no_such_tip"]}, {"lay": "sideways"}):
            with self.assertRaises(HPError):
                validate_stroke(dict(base, **bad))

    def test_flat_lay_runs_over_a_bevel_and_stands_upright(self):
        from handpaint.paint import load_tip, stroke_alpha
        P, N, ok_ = self._plane()
        d = {"space": "pos", "points": [[.5, .5, 0]], "radius": .3, "hardness": 1, "tip": "grass_cover_02_shape", "color": "#00ff00"}
        level = stroke_alpha(dict(d, lay="flat"), P, ok_, 256, N=N)
        np.testing.assert_allclose(level, stroke_alpha(d, P, ok_, 256, N=N), atol=1e-6)
        bend = N.copy()
        bend[:, 160:] = np.float32([.6, 0, .8])           # shading turns 37 degrees at a bevel, the place stays
        np.testing.assert_allclose(stroke_alpha(dict(d, lay="flat"), P, ok_, 256, N=bend), level, atol=1e-6)
        self.assertGreater(np.abs(stroke_alpha(d, P, ok_, 256, N=bend) - level).max(), .5)
        y, x = np.mgrid[:256, :256].astype(np.float32) / 256
        wall = np.stack([x, np.zeros_like(x), 1 - y], -1)   # seen from the front: x to the right, z up
        got = stroke_alpha(dict(d, points=[[.5, 0, .5]], lay="flat"), wall, ok_, 256,
                           N=np.broadcast_to(np.float32([0, -1, 0]), wall.shape))
        np.testing.assert_allclose(got, level, atol=1e-5)
        self.assertGreater(load_tip("grass_cover_02_shape").mean(), .1)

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
