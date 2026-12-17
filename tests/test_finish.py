"""Finishing layers: gradient map, thin-part glow, dirt streaks, painterly filter, final pass."""
from __future__ import annotations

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


class FinishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_test_fin_"))
        cls.base = copy_example("sample_block", cls.tmp)
        ok("evaluate", cls.base)
        cls.before = _albedo(cls.base)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def fresh(self):
        d = Path(tempfile.mkdtemp(dir=self.tmp))
        P = d / "p.hpp"
        shutil.copytree(self.base, P)
        return P

    def add_and_diff(self, ltype, params=None, **kw):
        P = self.fresh()
        args = ["layer", "add", P, "--type", ltype]
        if params is not None:
            import json
            args += ["--params", json.dumps(params)]
        for k, v in kw.items():
            args += [f"--{k}", str(v)]
        ok(*args)
        ok("evaluate", P)
        a = _albedo(P)
        return P, np.abs(a - self.before).max(-1)

    def test_oklab_round_trip(self):
        from handpaint import finish
        rng = np.random.default_rng(1)
        c = rng.random((64, 3)).astype(np.float32)
        self.assertLess(np.abs(finish.from_oklab(finish.to_oklab(c)) - c).max(), 2e-3)

    def test_each_layer_changes_the_texture(self):
        for t in ("gradient_map", "thickness_glow", "slope_blur", "stylize", "final_pass"):
            with self.subTest(t=t):
                _, d = self.add_and_diff(t, opacity=1)
                self.assertGreater((d > 6).mean(), 0.002, t)

    def test_gradient_map_custom_stops_and_material_stops(self):
        P, d = self.add_and_diff("gradient_map", {"stops": [[0, "#203060"], [1, "#a0d0ff"]]}, opacity=1)
        a = _albedo(P)
        # blue stops: blue now dominates red on most of the texture
        self.assertGreater((a[..., 2] > a[..., 0]).mean(), 0.5)
        lid = stack_json(P)["layers"][-1]["id"]
        code, data = hp("layer", "update", P, lid, "--params", '{"stops": [[0, "#zzz"]]}')
        self.assertNotEqual(code, 0)
        self.assertEqual(data["error"], "bad_value")

    def test_bad_values_refused(self):
        P = self.fresh()
        for t, prm in (("slope_blur", '{"direction": "sideways"}'), ("gradient_map", '{"source": "nope"}')):
            code, data = hp("layer", "add", P, "--type", t, "--params", prm)
            self.assertNotEqual(code, 0, t)
            self.assertEqual(data["error"], "bad_value", t)

    def test_stylize_flattens_detail(self):
        P, _ = self.add_and_diff("stylize", {"radius_px": 10})
        a = _albedo(P)
        lum_b = self.before.mean(-1)
        lum_a = a.mean(-1)
        # local contrast between neighbouring texels goes down
        g = lambda x: np.abs(np.diff(x, axis=1)).mean()
        self.assertLess(g(lum_a), g(lum_b))


if __name__ == "__main__":
    unittest.main()
