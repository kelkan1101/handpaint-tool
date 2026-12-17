"""Import a mesh from scratch (bake + stack + default look). Slow: set HP_SLOW=1."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from _common import EXAMPLES, SLOW, hp, ok


@unittest.skipUnless(SLOW, "slow test (about 1 minute): set HP_SLOW=1 to run")
class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hp_imp_"))
        for f in ("sample_block_low.obj", "sample_block_low.mtl"):
            shutil.copy(EXAMPLES / "meshes" / f, self.tmp / f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_new_ready_uses_default_look(self):
        d = ok("new", self.tmp / "sample_block_low.obj", "--ready", "--size", "256")
        P = Path(d.get("project") or d.get("root") or self.tmp / "sample_block_low.hpp")
        self.assertTrue((P / "project.json").exists(), d)
        style = ok("style", "get", P)
        self.assertIn("anime_tuoi", json.dumps(style))
        ok("evaluate", P)

    def test_new_ready_without_look(self):
        d = ok("new", self.tmp / "sample_block_low.obj", "--ready", "--size", "256", "--look", "none")
        P = Path(d.get("project") or d.get("root") or self.tmp / "sample_block_low.hpp")
        self.assertNotIn("anime_tuoi", json.dumps(ok("style", "get", P)))


if __name__ == "__main__":
    unittest.main()
