"""Bugs from the 0.1.7 review: order of imported pictures, partial bakes, AO in crevices."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from _common import copy_example, first_set, hp, ok, stack_json


class Imports(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hp_fix_"))
        self.P = copy_example("sample_block", self.tmp)
        self.set = first_set(self.P)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pic(self, name, color):
        from PIL import Image
        f = self.tmp / name
        Image.new("RGBA", (64, 64), color).save(f)
        return f

    def test_pictures_stack_in_import_order(self):
        ok("stack", "init", self.P, "--preset", "empty", "--force")
        got = [ok("basecolor", "import", self.P, self.pic(f"{i}.png", c))["index"]
               for i, c in enumerate(["#806040ff", "#ffffff40", "#00000040"])]
        self.assertEqual(got, [0, 1, 2])

    def test_picture_moved_to_the_top_does_not_pull_the_next_one_up(self):
        ok("stack", "init", self.P, "--preset", "empty", "--force")
        for i in range(2):
            ok("basecolor", "import", self.P, self.pic(f"a{i}.png", "#806040ff"))
        ok("layer", "add", self.P, "--type", "cavity", "--index", "1")
        self.assertEqual(ok("basecolor", "import", self.P, self.pic("b.png", "#00000040"))["index"], 1)

    def rec(self):
        return json.loads((self.P / "project.json").read_text("utf-8"))["bakes"][self.set]

    def test_partial_bake_keeps_the_other_maps(self):
        ok("bake", self.P, "--maps", "id,position", "--samples", "1")
        ok("bake", self.P, "--maps", "id", "--samples", "1")
        r = self.rec()
        self.assertIn("position", r["maps"])
        for m in r["maps"].values():
            self.assertFalse(Path(m["file"]).is_absolute(), m["file"])

    def test_partial_bake_at_another_size_is_refused(self):
        before = self.rec()["size"]
        code, d = hp("bake", self.P, "--maps", "id", "--size", str(before // 2))
        self.assertNotEqual(code, 0)
        self.assertEqual(d["error"], "mixed_bake_size")
        self.assertEqual(self.rec()["size"], before)


class GameLight(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_light_choice_survives_a_reload(self):
        here = Path(__file__).resolve().parent
        r = subprocess.run(["node", here / "light_restore.mjs", here.parent / "handpaint/web/app.js"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {"first_cel": "game", "first_baked": "flat", "game_after_reload": "game",
                                                "other_project": "flat", "flat_after_reload": "flat"})


class EvenAO(unittest.TestCase):
    """The trial AO (off by default): `ao_mode` even + `projection` nearest in project.json."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hp_ao_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def obj(self, name, quads):
        """quads: 4 corners each, counter-clockwise seen from outside, plus the UV rectangle u0 v0 u1 v1."""
        t = []
        for q, (u0, v0, u1, v1) in quads:
            t += ["v %g %g %g" % p for p in q]
            t += ["vt %g %g" % p for p in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
        t += ["f " + " ".join(f"{4 * i + k}/{4 * i + k}" for k in (1, 2, 3, 4)) for i in range(len(quads))]
        (self.tmp / name).write_text("\n".join(t) + "\n")
        return self.tmp / name

    def ao(self, low, high):
        import numpy as np
        from PIL import Image
        P = self.tmp / "p.hpp"
        ok("new", low, "--high", high, "--size", "256", "--out", P)
        f = P / "project.json"
        d = json.loads(f.read_text("utf-8"))
        d["bake"].update(ao_mode="even", projection="nearest", smooth_px=0, bevel_radius=0.1)
        f.write_text(json.dumps(d), "utf-8")
        ok("bake", P, "--maps", "ao", "--samples", "8")
        return np.asarray(Image.open(next((P / "bakes").glob("*/ao.png"))).convert("L")) / 255.0

    @staticmethod
    def flat(x0, x1, y, up=True):
        q = [(x0, y, 1), (x1, y, 1), (x1, y, 0), (x0, y, 0)]
        return q if up else q[::-1]

    def test_piece_laid_over_another_reads_the_top_one(self):
        uv = (0.05, 0.05, 0.95, 0.95)
        low = self.obj("low.obj", [(self.flat(0, 1, 0), uv)])
        high = self.obj("high.obj", [(self.flat(0, 1, 0.001), uv), (self.flat(0.5, 1, 0.003, up=False), uv),
                                     (self.flat(0.5, 1, 0.012), uv)])
        a = self.ao(low, high)
        self.assertGreater(a[40:216, 148:224].min(), 0.8)     # the covered strip under the top piece would be 0
        ok("bake", self.tmp / "p.hpp", "--maps", "position", "--samples", "1")
        rec = json.loads((self.tmp / "p.hpp/project.json").read_text("utf-8"))["bakes"]
        maps = next(iter(rec.values()))["maps"]
        self.assertLessEqual({"ao", "position", "relief"}, set(maps))
        self.assertAlmostEqual(maps["relief"]["range_m"], 0.012, delta=0.004)     # the top piece, not the covered one

    def test_right_angle_crevice_is_half_dark(self):
        """A solid step: floor and wall meet at 90 degrees, so half of the sky is hidden (0.1.7 reads it lighter, 0.7 here)."""
        pts = [(0, 0), (0, 1), (-0.6, 1), (-0.6, -0.3), (1, -0.3), (1, 0)]
        uv = [(0.02, 0.02, 0.32, 0.98), *((0.36 + 0.08 * i, 0.02, 0.42 + 0.08 * i, 0.98) for i in range(4)),
              (0.68, 0.02, 0.98, 0.98)]
        quads = []
        for i, r in enumerate(uv):
            (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % 6]
            quads.append(([(x0, y0, 2), (x0, y0, 0), (x1, y1, 0), (x1, y1, 2)], r))
        # the UV rectangles run u along z; swapped here so v runs along z
        quads = [([q[0], q[3], q[2], q[1]][::-1], r) for q, r in quads]
        a = self.ao(self.obj("low.obj", quads), self.obj("high.obj", quads))
        self.assertLess(a[80:176, 5:10].mean(), 0.62)          # texels touching the crease
        self.assertGreater(a[80:176, 74:80].mean(), 0.9)      # far from it


if __name__ == "__main__":
    unittest.main()
