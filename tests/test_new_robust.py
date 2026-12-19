"""`hp new` with several objects in one file, after a failure, on a half-made folder; quiet exit; help."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from _common import PY, ROOT, hp, ok

TWO = """o a
v 0 0 0
v 1 0 0
v 0 1 0
vt 0 0
vt 1 0
vt 0 1
f 1/1 2/2 3/3
o b
v 2 0 0
v 3 0 0
v 2 1 0
vt 0.5 0.5
vt 1 0.5
vt 0.5 1
f 4/4 5/5 6/6
"""
NO_UV = """o a
v 0 0 0
v 1 0 0
v 0 1 0
f 1 2 3
o b
v 2 0 0
v 3 0 0
v 2 1 0
f 4 5 6
"""


class NewRobust(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_new_"))
        (cls.tmp / "two_objects.obj").write_text(TWO, encoding="utf-8")
        (cls.tmp / "no_uv.obj").write_text(NO_UV, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_several_objects_join(self):
        out = self.tmp / "two.hpp"
        r = ok("new", self.tmp / "two_objects.obj", "--out", out, "--size", "256")
        self.assertEqual(r["mesh"]["faces"], 2)
        self.assertEqual(sorted(r["mesh"]["parts"]), ["a", "b"])
        self.assertTrue((out / "project.json").exists())

    def test_failed_new_leaves_nothing_and_can_rerun(self):
        out = self.tmp / "rerun.hpp"
        code, data = hp("new", self.tmp / "no_uv.obj", "--out", out, "--size", "256")
        self.assertNotEqual(code, 0)
        self.assertEqual(data.get("error"), "no_uv")
        self.assertFalse(out.exists(), "a failed hp new left a folder behind")
        ok("new", self.tmp / "two_objects.obj", "--out", out, "--size", "256")

    def test_half_made_folder(self):
        out = self.tmp / "half.hpp"
        for d in ("bakes", "cache", "export", "history", "locks", "mesh", "sets"):
            (out / d).mkdir(parents=True)
        ok("new", self.tmp / "two_objects.obj", "--out", out, "--size", "256")   # cleaned up by itself
        other = self.tmp / "foreign"
        other.mkdir()
        (other / "notes.txt").write_text("mine", encoding="utf-8")
        code, data = hp("new", self.tmp / "two_objects.obj", "--out", other, "--size", "256")
        self.assertEqual(data.get("error"), "exists")
        self.assertTrue((other / "notes.txt").exists())
        ok("new", self.tmp / "two_objects.obj", "--out", other, "--size", "256", "--force")
        # a real project is never replaced, even with --force
        code, data = hp("new", self.tmp / "two_objects.obj", "--out", other, "--size", "256", "--force")
        self.assertEqual(data.get("error"), "exists")
        self.assertTrue((other / "project.json").exists())

    def test_quiet_exit_and_help(self):
        env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=str(ROOT))
        out = self.tmp / "quiet.hpp"
        r = subprocess.run([PY, "-m", "handpaint.cli", "new", str(self.tmp / "two_objects.obj"), "--out", str(out),
                            "--size", "256"], capture_output=True, text=True, env=env, cwd=tempfile.gettempdir(), encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("Not freed memory blocks", r.stdout + r.stderr)
        h = subprocess.run([PY, "-m", "handpaint.cli", "--help"], capture_output=True, text=True, env=env,
                           cwd=tempfile.gettempdir(), encoding="utf-8", errors="replace")
        self.assertIn("hp stack init", h.stdout)


if __name__ == "__main__":
    unittest.main()
