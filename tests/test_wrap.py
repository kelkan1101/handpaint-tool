"""Wrap mode of exported textures: a sheet of strips repeats, an ordinary atlas does not, and the Unity script
keeps a wrap mode set by hand."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from _common import ROOT, copy_example, ok

sys.path.insert(0, str(ROOT))
from handpaint import wrap  # noqa: E402

SCRIPT = (ROOT / "handpaint/unity/HandPaintPostprocessor.cs").read_text("utf-8")
N = 256


def quad(u0, v0, u1, v1):
    a, b, c, d = (u0, v0), (u1, v0), (u1, v1), (u0, v1)
    return [[a, b, c], [a, c, d]]


def strips(seamless=1.0):
    """Horizontal strips; the first `seamless` part of the rows goes on across the left and right border."""
    x = np.arange(N) / N
    img = np.zeros((N, N, 3), np.uint8)
    for r in range(N):
        i = r // 32                      # each strip has its own colour and its own waves
        wave = np.sin(2 * np.pi * (3 * x + i * 0.37)) if r < seamless * N else 2 * x - 1
        img[r] = (30 + i * 24 + 25 * wave[:, None] * np.array([1, 0.8, 0.6])).clip(0, 255)
    return img


SHEET = np.array([t for i in range(8) for t in quad(0, i / 8, 1, (i + 1) / 8)], float)


class WrapRule(unittest.TestCase):
    def test_sheet_of_strips_repeats_sideways_only(self):
        self.assertEqual(wrap.modes(SHEET, strips()), ["repeat", "clamp"])
        self.assertEqual(wrap.modes(SHEET, strips(0.8)), ["repeat", "clamp"])
        self.assertEqual(wrap.modes(SHEET[..., ::-1], strips().transpose(1, 0, 2)), ["clamp", "repeat"])

    def test_sheet_cut_in_small_faces(self):
        uv = np.array([t for i in range(8) for k in range(5) for t in quad(k / 5, i / 8, (k + 1) / 5, (i + 1) / 8)], float)
        self.assertEqual(wrap.modes(uv, strips()), ["repeat", "clamp"])

    def test_picture_that_does_not_go_on_is_clamped(self):
        self.assertEqual(wrap.modes(SHEET, strips(0.3)), ["clamp", "clamp"])

    def test_atlas_with_margins_is_clamped_whatever_the_picture(self):
        uv = np.array([t for i in range(4) for t in quad(0.01, i / 4 + 0.01, 0.99, i / 4 + 0.24)], float)
        self.assertEqual(wrap.modes(uv, strips()), ["clamp", "clamp"])

    def test_uvs_outside_repeat_and_a_sloppy_border_does_not(self):
        noise = np.random.default_rng(2).integers(0, 255, (N, N, 3), dtype=np.uint8)
        self.assertEqual(wrap.modes(np.array(quad(0.1, 0.1, 3.2, 0.9)), noise), ["repeat", "clamp"])
        self.assertEqual(wrap.modes(np.array(quad(-0.004, 0.1, 1.004, 0.9)), noise), ["clamp", "clamp"])


class WrapExport(unittest.TestCase):
    def test_manifest_and_result_carry_it(self):
        with tempfile.TemporaryDirectory(prefix="hp_wrap_") as d:
            P = copy_example("sample_block", Path(d))
            r = ok("export", "unity", P, "--out", Path(d) / "out", "--no-zip")
            man = json.loads(next((Path(d) / "out").rglob("*.handpaint.json")).read_text("utf-8"))
        self.assertTrue(man["sets"])
        for s in man["sets"]:
            self.assertEqual((s["wrap_u"], s["wrap_v"]), ("clamp", "clamp"))
            self.assertEqual(r["wrap"][s["name"]], {"u": "clamp", "v": "clamp"})


class WrapInUnityScript(unittest.TestCase):
    """The script can't run without Unity: its decision is read from the source and run, the rest is read only."""

    def test_import_no_longer_forces_a_wrap_mode(self):
        body = SCRIPT[SCRIPT.index("void OnPreprocessTexture()"):SCRIPT.index("void OnPreprocessModel()")]
        lines = [x for x in body.splitlines() if "wrapMode" in x]
        self.assertEqual(len(lines), 1)
        self.assertIn("if (ti.importSettingsMissing && ", lines[0])

    def test_manifest_fields_exist_in_the_script(self):
        cls = re.search(r"class HandPaintSet\s*{(.*?)\n    }", SCRIPT, re.S)[1]
        self.assertLessEqual({"name", "albedo", "wrap_u", "wrap_v", "materials"}, set(re.findall(r"public string(?:\[\])? (\w+);", cls)))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_hand_set_wrap_is_kept(self):
        body = re.search(r"static string Step\([^)]*\)\s*{(.*?)\n        }", SCRIPT, re.S)[1]
        before = re.search(r'const string Before = "([^"]+)"', SCRIPT)[1]
        C, R, S = "Clamp,Clamp", "Repeat,Repeat", "Repeat,Clamp"
        cases = [  # texture now, last written, export wants, reset -> step
            (C, C, S, False, "write"),        # new export, or an asset from an older version
            (S, S, S, False, "same"),         # exported again
            (R, S, S, False, "kept"),         # changed by hand after the export
            (R, before, C, False, "kept"),    # set by hand on an asset with no record
            (C, S, S, False, "kept"),         # Clamp by hand on a strip sheet
            (R, S, S, True, "write"),         # Reset Selected Materials To Export
            (S, S, C, False, "write"),        # the texture stopped tiling
        ]
        js = f"const f=(current,last,wanted,reset)=>{{{body}}};console.log(JSON.stringify({json.dumps([c[:4] for c in cases])}.map((c)=>f(...c))))"
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertEqual(json.loads(r.stdout), [c[4] for c in cases])


if __name__ == "__main__":
    unittest.main()
