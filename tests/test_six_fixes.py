"""0.1.13: the weld of a large sorted mesh, wood grain in a shared texture, grain on round pieces, cracks at every size."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from _common import ROOT, ok, stack_json

sys.path.insert(0, str(ROOT))
from handpaint import generators, standard  # noqa: E402
from handpaint.generators import Ctx  # noqa: E402
from handpaint.project import Project  # noqa: E402

BLOCK = ROOT / "examples/meshes/sample_block_low.obj"


def run(code, *args, timeout=240):
    r = subprocess.run([sys.executable, "-c", code, *map(str, args)], capture_output=True, text=True, timeout=timeout,
                       env={**os.environ, "PYTHONPATH": str(ROOT)}, cwd=tempfile.gettempdir())
    if r.returncode:
        raise AssertionError(r.stderr[-1500:])
    return json.loads(r.stdout.strip().splitlines()[-1])


class Weld(unittest.TestCase):
    CODE = """
import json, sys, time
from handpaint import blender_ops as B
import bpy, numpy as np
n, above = int(sys.argv[1]), int(sys.argv[2])
B.WELD_SHUFFLE_ABOVE = above
B.reset_scene()
r = np.random.default_rng(1).random((n, 3))
r[1::2] = r[::2]                                       # every vertex twice, as a file split along its edges
r = r[np.lexsort((r[:, 2], r[:, 1], r[:, 0]))].astype(np.float32)
t = np.arange(n // 6 * 6).reshape(-1, 6)[:, [0, 2, 4]]
me = bpy.data.meshes.new("m"); me.from_pydata(r, [], t.tolist())
o = bpy.data.objects.new("m", me); bpy.context.scene.collection.objects.link(o)
s = time.time(); B._weld(o); s = time.time() - s
v = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", v)
l = np.empty(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", l)
np.save(sys.argv[3], v.reshape(-1, 3)[l])
print(json.dumps({"seconds": s, "vertices": len(me.vertices)}))
"""

    def test_sorted_vertices_do_not_stall(self):
        with tempfile.TemporaryDirectory() as d:
            a = run(self.CODE, 600_000, 100_000, Path(d) / "a.npy")
            self.assertEqual(a["vertices"], 300_000)
            self.assertLess(a["seconds"], 25)              # about 4 s; sorted as they come: a minute

    def test_shuffle_does_not_change_the_mesh(self):
        with tempfile.TemporaryDirectory() as d:
            a = run(self.CODE, 6000, 100_000, Path(d) / "a.npy")
            b = run(self.CODE, 6000, 1000, Path(d) / "b.npy")
            self.assertEqual(a["vertices"], b["vertices"])
            np.testing.assert_allclose(np.load(Path(d) / "a.npy"), np.load(Path(d) / "b.npy"), atol=1.1e-5)


class Piece:
    """One long piece along `axis`, unrolled: rows go round it, columns along it."""

    def __init__(self, sides, axis=(1, 0, 0), half=(0.6, 0.08), res=(240, 400), turn=0.0, far=0):
        a = np.array(axis, float) / np.linalg.norm(axis)
        e = np.cross(a, [0.3, 0.5, 0.8]); e /= np.linalg.norm(e); f = np.cross(a, e)
        H, W = res
        u = (np.arange(H) + .5) / H * sides
        k, w = np.floor(u), u - np.floor(u) - .5                      # which side, and where across it
        ang = turn + (k + .5) * 2 * np.pi / sides
        rad = half[1]; wide = 2 * rad * np.tan(np.pi / sides)
        n = np.cos(ang)[:, None] * e + np.sin(ang)[:, None] * f
        t = -np.sin(ang)[:, None] * e + np.cos(ang)[:, None] * f
        x = ((np.arange(W) + .5) / W * 2 - 1) * half[0]
        self.LP = ((n * rad + t * (w * wide)[:, None])[:, None] + x[None, :, None] * a + [3, 0, 1]).astype(np.float32)
        self.LN = np.repeat(n[:, None], W, 1).astype(np.float32)
        self.P = self.LP.copy()
        if far:                                                       # rays that met another piece, metres away
            self.P[:2, :far] = [-4.0, 2.5, 0.2]
        self.H, self.W, self.valid, self.a = H, W, np.ones((H, W), bool), a
        F = standard.Fields.__new__(standard.Fields)
        F.c, F.P, F.N, F.LP, F.LN, F.ok, F.px = self, self.P, self.LN, self.LP, self.LN, self.valid, 0.003
        F._r, F._pt = None, (np.zeros((H, W), int), "part")
        self._std = F

    def mask(self, _):
        return self.valid

    def grain(self, **kw):
        return standard.gen_grain(self, generators.full({"gen": "std_grain", "material": "M", **kw}))


class Grain(unittest.TestCase):
    def axis_error(self, p):
        return float(np.degrees(np.arccos(min(1, abs(p._std.part_frames()[0][1][:, 0] @ p.a)))))

    def test_far_texels_do_not_turn_the_grain(self):
        self.assertLess(self.axis_error(Piece(4, half=(0.15, 0.06))), 0.5)
        p = Piece(4, half=(0.15, 0.06), far=300)                       # 0.6% of the texels
        self.assertLess(self.axis_error(p), 0.5)
        q = p.P.reshape(-1, 3)[::24]; q = q - q.mean(0)
        self.assertGreater(np.degrees(np.arccos(abs(np.linalg.eigh(q.T @ q)[1][:, 2] @ p.a))), 20)       # what they did before

    def test_a_piece_with_no_far_texels_keeps_its_picture(self):
        p = Piece(4, half=(0.5, 0.05)); F = p._std
        self.assertIs(F.on_part(), F.P)

    def test_round_or_squared(self):
        for sides, turn, want in ((4, 0, False), (4, 0.6, False), (6, 0.2, True), (8, 0, True), (12, 0.1, True), (24, 0, True)):
            p = Piece(sides, turn=turn)
            self.assertEqual(standard._round(p.LN.reshape(-1, 3), p._std.part_frames()[0][1]), want, (sides, turn))

    def test_round_piece_has_no_repeats_and_no_seam(self):
        p = Piece(12, half=(0.6, 0.12), res=(480, 300))
        img, info = p.grain(knots=6.0)
        self.assertEqual(info["round_parts"], 1)
        g = img[..., 1] - .5
        rows = g.reshape(12, 40, 300)
        same = [np.corrcoef(rows[i].ravel(), rows[(i + s) % 12].ravel())[0, 1] for i in range(12) for s in (1, 6)]
        self.assertLess(max(same), 0.6)                                # sides side by side or opposite are not copies
        step = np.abs(np.diff(g, axis=0)).mean(1)
        self.assertLess(np.abs(g[0] - g[-1]).mean(), 1.5 * np.percentile(step, 99))       # first and last row meet

    def test_square_leg_has_knots_on_two_sides_only(self):
        for turn in (0, np.pi / 4):
            p = Piece(4, half=(0.6, 0.12), turn=turn)
            A = p._std.part_frames()[0][1]
            wide = np.abs(p.LN[::60, 0] @ A[:, 2]) > 0.6
            self.assertEqual(int(wide.sum()), 2)


class PieceNumbers(unittest.TestCase):
    def test_pieces_seen_at_1k_come_first_at_every_size(self):
        with tempfile.TemporaryDirectory() as t:
            for size in (1024, 2048):
                d = Path(t) / str(size); d.mkdir()
                p = np.zeros((size, size), np.uint16); s = size // 1024
                p[:100 * s, :100 * s] = 1; p[200 * s:300 * s, :100 * s] = 3
                p[500 * s:505 * s, :5 * s] = 2                         # 25 texels at 1K, 100 at 2K
                standard._keep_order(d, 4, p, p > 0, None)
                self.assertEqual(standard.part_order(d).tolist(), [0, 2, 1, 3])
            self.assertIsNone(standard.part_order(t))                  # an older bake is numbered as it was


class Cracks(unittest.TestCase):
    AUTO = {"material": None, "per_m2": 12.0, "length": 0.15}

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_six_"))
        for size in (512, 1024):
            P = cls.tmp / f"{size}.hpp"
            ok("new", BLOCK, "--out", P, "--size", size)
            ok("bake", P, "--samples", 2, "--maps", "ao,curvature,normal_os,position,id")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def ctx(self, size):
        return Ctx(Project.open(self.tmp / f"{size}.hpp"), "main", {})

    def test_same_cracks_at_every_size(self):
        code = """
import json, sys
import numpy as np
from handpaint.generators import Ctx, crack_paths, full
from handpaint.project import Project
from handpaint.standard import auto_cracks
c = Ctx(Project.open(sys.argv[1]), "main", {})
r = full({"gen": "cracks", "material": c.materials[-1], "count": 8, "spacing": 0.15, "start_height": 0.1, "length": [0.2, 0.4]})
old = crack_paths(c, r, native=True)
print(json.dumps({"auto": auto_cracks(c, json.loads(sys.argv[2])), "cracks": [np.asarray(p).tolist() for p, _ in crack_paths(c, r)],
                  "native": [np.asarray(p).tolist() for p, _ in old]}))
"""
        a, b = (run(code, self.tmp / f"{s}.hpp", json.dumps(self.AUTO)) for s in (512, 1024))
        self.assertGreater(len(b["auto"]), 2)
        self.assertGreater(len(b["cracks"]), 1)
        self.assertEqual(a["auto"], b["auto"])
        self.assertEqual(a["cracks"], b["cracks"])
        self.assertEqual(b["cracks"], b["native"])                     # 1K: the cracks of 0.1.12
        self.assertNotEqual(a["cracks"], a["native"])

    def test_finished_cracks_stay_on_a_larger_bake(self):
        """A crack picture of 0.1.12 has no paths next to it: the next bake writes them down first."""
        P = self.tmp / "old.hpp"
        shutil.copytree(self.tmp / "512.hpp", P)
        m = Project.open(P).data["sets"][0]["materials"][-1]
        ok("stack-init", P, "--preset", "empty")
        ok("layer", "add", P, "--type", "image", "--name", "nut", "--params", json.dumps({"recipe": {
            "gen": "cracks", "material": m, "count": 8, "spacing": 0.15, "start_height": 0.1, "length": [0.2, 0.4]}}))
        png = P / "sets/main" / stack_json(P)["layers"][-1]["params"]["file"]
        side = png.with_suffix(".paths.json")
        self.assertFalse(json.loads(side.read_text("utf-8"))["native"])
        side.unlink()
        ok("smart", "regen", P)
        before = json.loads(side.read_text("utf-8"))
        self.assertTrue(before["native"])
        side.unlink()
        ok("bake", P, "--samples", 2, "--maps", "ao,curvature,normal_os,position,id", "--size", 1024)
        after = json.loads(side.read_text("utf-8"))
        self.assertEqual(before["paths"], after["paths"])


if __name__ == "__main__":
    unittest.main()
