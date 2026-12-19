"""Environment check: the report on this Python, missing packages, and finding an older .venv to reuse."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from _common import PY, ROOT, ok


def fake_venv(root: Path, bpy=True, version="3.11.9"):
    root.mkdir(parents=True)
    (root / "pyvenv.cfg").write_text(f"home = C:\\Python311\nversion = {version}\n", encoding="utf-8")
    exe = root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    sp = root / ("Lib/site-packages" if os.name == "nt" else "lib/python3.11/site-packages")
    sp.mkdir(parents=True)
    if bpy:
        (sp / "bpy").mkdir()
        (sp / "bpy-4.2.0.dist-info").mkdir()


class EnvCheck(unittest.TestCase):
    def test_doctor_reports_ready(self):
        r = ok("doctor")
        self.assertTrue(r["ok"])
        self.assertTrue(r["blender"].startswith("4.2"))
        self.assertEqual(r["missing"], [])

    def test_find_old_venv(self):
        tmp = Path(tempfile.mkdtemp(prefix="hp_env_"))
        try:
            fake_venv(tmp / "handpaint_tool (2)" / "HandPaint" / ".venv")
            fake_venv(tmp / "other" / ".venv", bpy=False)
            fake_venv(tmp / "py312" / ".venv", version="3.12.1")
            env = dict(os.environ, PYTHONPATH=str(ROOT), HOME=str(tmp), USERPROFILE=str(tmp),
                       HP_VENV=str(tmp / "shared"))
            r = subprocess.run([PY, "-m", "handpaint.envcheck", "--find-old", "--json", "--root", str(tmp)],
                               capture_output=True, text=True, encoding="utf-8", env=env)
            found = [Path(x["venv"]).name for x in json.loads(r.stdout)]
            paths = [x["venv"] for x in json.loads(r.stdout)]
            self.assertEqual(len([p for p in paths if str(tmp) in p]), 1, paths)
            self.assertIn("handpaint_tool (2)", next(p for p in paths if str(tmp) in p))
            self.assertTrue(all(n == ".venv" for n in found))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_missing_list_is_pip_specs(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        r = subprocess.run([PY, "-m", "handpaint.envcheck", "--missing"], capture_output=True, text=True,
                           encoding="utf-8", env=env)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "")     # the test Python has everything


if __name__ == "__main__":
    unittest.main()
