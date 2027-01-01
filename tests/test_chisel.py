"""0.1.14: chiselled rock generators, mask nodes (noise, alpha, other layer, filters), tone steps in ref compare."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from _common import ROOT, hp, ok, stack_json

sys.path.insert(0, str(ROOT))
from handpaint import chisel, generators, mask_nodes, reference  # noqa: E402
from handpaint import evaluate as ev  # noqa: E402
from handpaint.cli import _ctx  # noqa: E402
from handpaint.generators import Ctx, full  # noqa: E402
from handpaint.project import HPError, Project  # noqa: E402

ROCK = ROOT / "examples/meshes/rock_columns_low.obj"
M = "M_Da"
TMP: Path


def setUpModule():
    global TMP
    TMP = Path(tempfile.mkdtemp(prefix="hp_chisel_"))
    for size in (512, 1024):
        P = TMP / f"{size}.hpp"
        ok("new", ROCK, "--out", P, "--size", size)
        ok("bake", P, "--samples", 2, "--maps", "ao,curvature,normal_os,position,id")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def ctx(size=512, stack=None):
    return Ctx(Project.open(TMP / f"{size}.hpp"), "main", stack or {})


def gen(c, name, **r):
    return generators._FN[name](c, full({"gen": name, "material": M, **r}))


def same_place(a, b):
    """Share of the model where a 512 and a 1K picture agree: both read at the 512 texels."""
    b = b.reshape(512, 2, 512, 2, -1).mean((1, 3))
    return np.abs(a - b)


class Light(unittest.TestCase):
    def test_each_face_has_one_tone(self):
        c = ctx()
        v, info = gen(c, "chisel_light", part="half")
        D = c._planes[1]
        self.assertGreater(info["faces"], 30)
        for at in D.at:
            if len(at) > 50:                                          # all but the texels that soften the border
                x = v[..., 0].ravel()[at]
                self.assertGreater((np.abs(x - np.median(x)) < 1e-6).mean(), .5)

    def test_tones_keep_the_ratios_of_the_picture(self):
        r = full({"gen": "chisel_light", "material": M})
        at = lambda *n: chisel.brightness(chisel.tones(np.array(n, float) / np.linalg.norm(n), r))  # noqa: E731
        self.assertAlmostEqual(at(0, 0, 1), 1.0, places=2)
        self.assertAlmostEqual(at(-0.7, -0.7, 0), 0.77, places=2)      # toward the light
        self.assertLess(at(1, 0.2, 0), 0.5)

    def test_back_is_not_dark_in_mixed_light(self):
        n = np.array([0.5, 0.86, 0])
        one, mixed = (chisel.brightness(chisel.tones(n, full({"gen": "chisel_light", "material": M, "light": m}))) for m in ("one", "mixed"))
        self.assertGreater(mixed, one)
        lit = lambda n: chisel.brightness(chisel.tones(np.array(n), full({"gen": "chisel_light", "material": M, "light": "mixed"})))  # noqa: E731
        self.assertAlmostEqual(lit([0, -1.0, 0]), lit([0, 1.0, 0]), delta=0.03)          # front and back alike
        t = [lit([np.cos(a), np.sin(a), 0]) for a in np.radians(np.arange(0, 361, 5))]
        self.assertLess(np.abs(np.diff(t)).max(), 0.09)               # no jump between faces of nearly one direction

    def test_flat_faces_stay_whole(self):
        # two triangles 10 degrees apart are one face; a valley of 40 degrees keeps its two sides apart
        V = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [2, 0, .17], [2, 1, .17], [3, 0, 1.0], [3, 1, 1.0]], float)
        T = np.array([[0, 1, 2], [1, 3, 2], [1, 4, 3], [4, 5, 3], [4, 6, 5], [6, 7, 5]])
        lab = chisel.group_faces(V, T, 5, 0, 0, 20, 60, 100)[0]
        self.assertEqual(len(set(lab[:2])), 1)
        self.assertEqual(len(set(lab[:4])), 2)                        # a hollow bend, even a small one, is a border
        V[:, 2] *= -1
        self.assertEqual(len(set(chisel.group_faces(V, T, 5, 0, 0, 20, 30, 0)[0])), 2)
        c = ctx()
        r = full({"gen": "chisel_facets", "material": M})
        D = chisel.planes(c, r)
        n = [chisel.Facets(f, r, D.k).n for f in D.faces]
        self.assertLessEqual(max(n), 2)
        self.assertTrue(all(k == 1 for k, f in zip(n, D.faces) if f.n[2] > 0.75))

    def test_bad_choice_is_refused(self):
        for bad in ({"part": "left"}, {"light": "sun"}, {"min_area": -1}):
            with self.assertRaises(HPError):
                generators.validate({"gen": "chisel_light", "material": M, **bad}, [M])


class SizeDoesNotMatter(unittest.TestCase):
    def check(self, name, limit, **r):
        a, b = (gen(ctx(s), name, **r)[0] for s in (512, 1024))
        d = same_place(a, b)[ctx().valid]
        self.assertLess(float((d.max(-1) > 0.2).mean()), limit, name)

    def test_facets(self):
        self.check("chisel_facets", 0.02, show="tone")

    def test_cracks(self):
        self.check("chisel_facets", 0.03, show="cracks")

    def test_strokes(self):
        self.check("chisel_strokes", 0.02)

    def test_chips(self):
        self.check("chisel_edges", 0.08)

    def test_strip(self):
        self.check("chisel_strip", 0.08)
        a, b = (gen(ctx(), "chisel_strip", level=x)[0] for x in ("light", "hard"))
        v = ctx().valid
        self.assertGreater(float(np.abs(b[v] - .5).mean()), float(np.abs(a[v] - .5).mean()))
        self.assertGreater(float((np.abs(a[v] - .5) < 1e-3).mean()), 0.5)                   # most of the stone is left alone

    def test_patches(self):
        self.check("chisel_patches", 0.03)
        for s in (512, 1024):
            self.assertEqual(gen(ctx(s), "chisel_patches")[1]["patches"], gen(ctx(), "chisel_patches")[1]["patches"])

    def test_same_number_of_strokes_and_cracks(self):
        for name, key in (("chisel_strokes", "strokes"), ("chisel_facets", "stamped")):
            a, b = (gen(ctx(s), name, **({"show": "cracks"} if name == "chisel_facets" else {}))[1][key] for s in (512, 1024))
            self.assertLessEqual(abs(a - b), 0.03 * b, name)


class Grooves(unittest.TestCase):
    def test_contact_lines_lie_on_both_pieces(self):
        A = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], float)
        B = np.array([[[.2, .2, -1], [.2, .2, 1], [.4, .2, 1]]], float)
        n = lambda t: np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]) / np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]))  # noqa: E731
        s = chisel._cut(A, n(A), B, n(B))
        self.assertEqual(len(s), 1)
        np.testing.assert_allclose(sorted(s[0][:, 0]), [0.2, 0.3], atol=1e-9)
        np.testing.assert_allclose(s[0][:, 1:], [[.2, 0], [.2, 0]], atol=1e-9)
        self.assertEqual(len(chisel._cut(A, n(A), A + [0, 0, 1], n(A))), 0)

    def test_hooks_at_the_ends_are_cut(self):
        line = np.array([[0, 0, 0], [0, 0, 1.0], [.02, 0, .99], [-.02, 0, .96]])
        self.assertEqual(len(chisel._trim(line, 0.06)), 2)
        corner = np.array([[0, 0, 0], [0, 0, 1.0], [.5, 0, 1.0]])
        self.assertEqual(len(chisel._trim(corner, 0.06)), 3)

    def test_three_parts_lie_side_by_side(self):
        c = ctx(1024)
        ink, sh, lip = (gen(c, "chisel_grooves", part=p)[0][..., 0] for p in ("ink", "shadow", "lip"))
        self.assertGreater((ink > .5).sum(), 200)
        self.assertGreater((sh > .3).sum(), (ink > .5).sum())
        self.assertGreater((lip > .3).sum(), 50)
        self.assertLess(((ink > .6) & (lip > .6)).sum(), 0.1 * (lip > .6).sum())


class Patches(unittest.TestCase):
    """The wide light at the corners (0.1.15)."""
    def grey(self, **r):
        img, info = gen(ctx(), "chisel_patches", **r)
        return img[..., 0][ctx().valid], info

    def test_lies_on_tops_and_leaves_most_of_the_stone(self):
        v, info = self.grey(side=0)
        self.assertGreater(info["patches"], 0)
        up = chisel.planes(ctx(), generators.full({"gen": "chisel_patches", "material": M}))
        n = np.array([f.n[2] for f in up.faces] + [0.0])[up.of][ctx().valid]
        on = up.of[ctx().valid] >= 0                              # not the padding round the islands
        self.assertGreater(float(n[on & (v > .3)].min()), 0.4)
        self.assertLess(float((v > .1).mean()), 0.25)

    def test_strength_and_crispness(self):
        a, b = self.grey(amount=.4)[0], self.grey(amount=.8)[0]
        np.testing.assert_allclose(a * 2, b, atol=0.02)
        img = gen(ctx(), "chisel_patches_warm", lift=.2, warm=.05)[0][ctx().valid]
        self.assertTrue((img >= .5 - .03).all())                # it lights, and never darkens more than the warm shift of the blue
        on = img[img[:, 0] > .55]
        self.assertGreater(float(on[:, 0].mean()), float(on[:, 2].mean()))                 # warmer than the stone below
        band = [float(((v > .15 * v.max()) & (v < .6 * v.max())).sum()) for v in (self.grey(crisp=.2)[0], self.grey(crisp=.95)[0])]
        self.assertGreater(band[0], 1.5 * band[1])
        self.assertGreater(band[1], 0)                          # still a soft border, never a hard cut
        self.assertEqual(float(self.grey(count=0)[0].max()), 0)

    def test_settings_out_of_range_are_refused(self):
        for bad in ({"amount": 9}, {"share": 2}, {"length": 0}):
            with self.assertRaises(HPError):
                generators.validate({"gen": "chisel_patches", "material": M, **bad}, [M])
        generators.validate({"gen": "chisel_strokes", "material": M, "amount": 9}, [M])      # as before 0.1.15

    def test_a_notch_gets_none(self):
        t = np.array([[[0, 0, 0], [2, 0, 0], [1, 1, 0]], [[0, 0, 0], [1, 1, 0], [0, 2, 0]]], float)
        f = chisel.Face(0, np.array([0, 0, 1.0]), t, 2.0)
        self.assertTrue(chisel._on_face(f, np.array([.9, .9, 0])))
        self.assertFalse(chisel._on_face(f, np.array([1.1, 1.1, 0])))


class Tips(unittest.TestCase):
    def test_own_set_replaces_the_builtin_one(self):
        from PIL import Image
        lib = TMP / "lib"
        d = lib / "assets/alphas"
        d.mkdir(parents=True)
        old = os.environ.get("HP_LIB")
        os.environ["HP_LIB"] = str(lib)
        try:
            n = len(chisel.tips("gouache"))
            self.assertGreaterEqual(n, 9)
            for i in range(3):
                Image.new("L", (32, 64), 255).save(d / f"gouache_mine_{i}.png")
            self.assertEqual([k for k, _ in chisel.tips("gouache")], [f"gouache_mine_{i}" for i in range(3)])
            self.assertTrue(all(s is not None for _, s in chisel.pairs("crack_main")))
        finally:
            os.environ.pop("HP_LIB") if old is None else os.environ.__setitem__("HP_LIB", old)

    def test_stamp_needs_both_pictures(self):
        img, info = gen(ctx(), "chisel_stamp")
        self.assertEqual(info["stamped"], 1)
        self.assertGreater(np.abs(img[ctx().valid] - .5).max(), .2)
        with self.assertRaises(HPError):
            gen(ctx(), "chisel_stamp", picture="paper_grain")

    def test_stamp_takes_a_whole_sheet_round_middle_grey(self):
        from handpaint.paint import load_tip
        for n in ("mang_lon", "nut_cheo", "mat_vat_canh", "mang_nut", "nut_day", "lop_1_bac", "lop_nhieu_bac"):
            a = load_tip(f"van_da_{n}_xam")
            self.assertLess(np.abs(np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]]) - .5).max(), .01, n)     # the rim changes nothing
            self.assertGreater(np.abs(a - .5).max(), .2, n)
        img, info = gen(ctx(), "chisel_stamp", picture="van_da_nut_cheo_xam", size=1.0, fit=False)
        self.assertEqual(info["stamped"], 1)
        far = np.abs(img[ctx().valid][:, 0] - .5)
        self.assertGreater(far.max(), .2)
        self.assertGreater((far < .02).mean(), .5)        # flat stone keeps its colour

    def test_sheet_lies_the_way_it_is_drawn(self):
        from PIL import Image
        lib, old = TMP / "lib_sheet", os.environ.get("HP_LIB")
        (lib / "assets/alphas").mkdir(parents=True)
        a = np.full((64, 64), 128, np.uint8)
        a[8:24, 8:24] = 20                                # dark at the top left
        Image.fromarray(a).save(lib / "assets/alphas/thu_xam.png")
        os.environ["HP_LIB"] = str(lib)
        try:
            c = ctx()
            img, _ = gen(c, "chisel_stamp", picture="thu_xam", turn=0, fit=False, size=.3, count=1, seed=3)
        finally:
            os.environ.pop("HP_LIB") if old is None else os.environ.__setitem__("HP_LIB", old)
        D = c._planes[1]
        hit = img[..., 0].ravel() < .3
        f = max(D.faces, key=lambda f: hit[D.at[f.k]].sum())
        right = np.cross([0, 0, 1.0], f.n)                # as you look at the face
        X = c.P.reshape(-1, 3)
        dark = X[D.at[f.k]][hit[D.at[f.k]]].mean(0)
        whole = gen(c, "chisel_stamp", picture="van_da_nut_day_xam", turn=0, fit=False, size=.3, count=1, seed=3)[0][..., 0].ravel()
        mid = X[D.at[f.k]][np.abs(whole[D.at[f.k]] - .5) > .01].mean(0)
        self.assertLess((dark - mid) @ right, -.04)
        self.assertGreater((dark - mid)[2], .04)


class MaskNodes(unittest.TestCase):
    def setUp(self):
        self.P = TMP / "mask.hpp"
        shutil.copytree(TMP / "512.hpp", self.P)
        ok("stack-init", self.P, "--preset", "empty")

    def tearDown(self):
        shutil.rmtree(self.P)

    def value(self, m):
        p = Project.open(self.P)
        from handpaint.maps import Bakes
        c = {**_ctx(p, "main"), "covers": {}}
        ev.validate_mask(m, [M])
        return ev.mask_value(m, Bakes(p.bake_dir("main"), [M]), [M], c)

    def test_every_node_gives_a_mask(self):
        for m in [{"noise": n, "scale": .1} for n in mask_nodes.NOISE] + [
                {"alpha": "paint_patches", "tile": .8}, {"bake": "ao", "filter": [{"blur": .03}]},
                {"noise": "cells", "scale": .1, "filter": [{"warp": .02}, {"slope_blur": .02, "mode": "max"}], "levels": [.2, .8]}]:
            v = self.value(m)
            self.assertTrue(np.isfinite(v).all() and v.min() >= 0 and v.max() <= 1, m)
            self.assertGreater(v.std(), .02, m)

    def test_filters_do_what_they_say(self):
        m = {"noise": "cells", "scale": .12}
        v, soft = self.value(m), self.value({**m, "filter": [{"blur": .03}]})
        ok_ = ctx().valid
        self.assertLess(soft[ok_].std(), v[ok_].std())
        self.assertAlmostEqual(float(soft[ok_].mean()), float(v[ok_].mean()), delta=.02)
        for mode, sign in (("min", -1), ("max", 1)):
            self.assertGreater(sign * (self.value({**m, "filter": [{"slope_blur": .03, "mode": mode}]})[ok_].mean() - v[ok_].mean()), .01)

    def test_bad_nodes_are_refused(self):
        for m in ({"noise": "perlin"}, {"alpha": "no_such_picture"}, {"alpha": "../credits"}, {"bake": "ao", "filter": [{"melt": 1}]},
                  {"noise": "fbm", "scale": 0}, {"bake": "ao", "filter": [{"blur": 1, "warp": 1}]}):
            with self.assertRaises(HPError, msg=str(m)):
                ev.validate_mask(m, [M])

    def test_mask_from_another_layer(self):
        P = self.P
        ok("layer", "add", P, "--type", "base_palette", "--name", "nen")
        ok("layer", "add", P, "--type", "fill", "--name", "ban do", "--params", '{"color": "#000000"}', "--mask",
           '{"noise": "cells", "scale": 0.2, "levels": [0.5, 0.51]}')
        ok("layer", "update", P, "ban do", "--enabled", "false")       # off, and still good as a map
        ok("layer", "add", P, "--type", "fill", "--name", "do", "--params", '{"color": "#ff0000"}', "--mask", '{"layer": "ban do"}')
        L = stack_json(P)["layers"]
        self.assertEqual(L[2]["mask"]["layer"], L[1]["id"])            # kept by id, so a new name does no harm
        ok("evaluate", P)
        from PIL import Image
        a = np.asarray(Image.open(P / "cache/main/albedo.png").convert("RGB")).astype(int)[ctx().valid]
        red = (a == [255, 0, 0]).all(-1).mean()
        self.assertTrue(.2 < red < .8, red)
        self.assertFalse((a == 0).all(-1).any())
        for args in (("remove", P, "ban do"), ("move", P, "ban do", "--to", 2)):
            code, out = hp("layer", *args)
            self.assertNotEqual(code, 0)
            self.assertEqual(out["error"], "layer_in_use")
        code, out = hp("mask-set", P, "nen", "--mask", '{"layer": "do"}')
        self.assertEqual(out["error"], "bad_mask")                     # only layers below

    def test_sizes_follow_the_model(self):
        m = mask_nodes.scaled({"op": "max", "inputs": [{"noise": "fbm", "scale": .1}, {"alpha": "paper_grain", "filter": [{"blur": .02}]}]}, 2)
        self.assertEqual(m["inputs"], [{"noise": "fbm", "scale": .2}, {"alpha": "paper_grain", "tile": 1.2, "filter": [{"blur": .04}]}])


class RockMaterial(unittest.TestCase):
    def test_apply_save_and_compare(self):
        P = TMP / "rock.hpp"
        shutil.copytree(TMP / "512.hpp", P)
        ok("smart", "apply", "chisel_rock", P)
        L = {l["name"][:3]: l for l in stack_json(P)["layers"]}
        self.assertFalse(L["10 "]["enabled"])                          # the new highlight and the large gash are choices
        self.assertFalse(L["07b"]["enabled"])
        self.assertEqual(L["10b"]["params"]["recipe"]["gen"], "std_line")
        from PIL import Image
        a = np.asarray(Image.open(P / "cache/main/albedo.png").convert("RGB"), float) @ [.299, .587, .114]
        c = ctx()
        t = {p: gen(c, "chisel_light", part=p, light="mixed")[0][..., 0] for p in ("top", "half", "shade", "rim")}
        ao = c.B.scalar("ao") > .9
        top = np.median(a[c.valid & ao & (t["top"] > .95)])
        lit = np.median(a[c.valid & ao & (sum(t.values()) < .05)])
        half = np.median(a[c.valid & ao & (t["half"] > .95) & (t["shade"] + t["rim"] + t["top"] < .05)])
        self.assertAlmostEqual(lit / top, .77, delta=.05)
        self.assertAlmostEqual(half / top, .53, delta=.06)
        lib, old = TMP / "lib2", os.environ.get("HP_LIB")
        os.environ["HP_LIB"] = str(lib)
        try:
            ok("smart", "save-from", P, "--as", "da_thu")
            e = json.loads((lib / "smart/da_thu/smart.json").read_text("utf-8"))
            m = next(l for l in e["layers"] if l["name"].startswith("10b"))["mask"]
            self.assertTrue(m["layer"].startswith("10 "))              # by name in the library
            ok("smart", "apply", "da_thu", P)
        finally:
            os.environ.pop("HP_LIB") if old is None else os.environ.__setitem__("HP_LIB", old)

    def test_std_rock_has_not_changed(self):
        import hashlib
        h = hashlib.sha256((ROOT / "library/smart/std_rock/smart.json").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        self.assertEqual(h, STD_ROCK)


STD_ROCK = "b23c23c7b4164cc3d30421d891016a072e4ed6d83aba1e0f93858d673ba4879f"


class Compare(unittest.TestCase):
    def test_tone_steps_and_line_width(self):
        v = np.r_[np.full(300, .8), np.full(300, .6), np.full(300, .4), np.full(300, .3)] + np.random.default_rng(1).normal(0, .004, 1200)
        np.testing.assert_allclose(reference._steps4(v), [.8, .6, .4, .3], atol=.01)
        im = np.full((400, 400), .6)
        im[40:360, 198:202] = .2
        w = reference._line_width(im, np.ones(im.shape, bool), 400, 8)
        self.assertAlmostEqual(w * 400, 4, delta=1.2)
        self.assertIsNone(reference._line_width(np.full((400, 400), .6), np.ones((400, 400), bool), 400, 8))


if __name__ == "__main__":
    unittest.main()
