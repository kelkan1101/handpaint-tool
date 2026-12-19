"""Unity export that can run again and again on the same Unity project without breaking the scene:
an explicit target per export, files updated in place (names and .meta kept), nothing new on a repeat,
another project cannot overwrite the asset, and a failed export leaves the old files as they were."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from _common import ROOT, copy_example, hp, ok, sha

sys.path.insert(0, str(ROOT))


def fake_unity(into: Path) -> Path:
    u = into / "UnityProj"
    (u / "Assets").mkdir(parents=True)
    (u / "ProjectSettings").mkdir()
    (u / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 2022.3.0f1\n", encoding="utf-8")
    return u


def add_metas(folder: Path) -> dict:
    """What Unity does on import: a .meta with a GUID next to every file."""
    out = {}
    for f in sorted(folder.iterdir()):
        if f.is_file() and not f.name.endswith(".meta"):
            m = f.with_name(f.name + ".meta")
            if not m.exists():
                m.write_text(f"fileFormatVersion: 2\nguid: {sha(f)[:32]}\n", encoding="utf-8")
            out[m.name] = m.read_text(encoding="utf-8")
    return out


class UnityReexport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_unity_"))
        cls.P = copy_example("sample_block", cls.tmp)
        cls.U = fake_unity(cls.tmp)
        cls.A = cls.U / "Assets" / "HandPaint" / "Assets" / "block_a"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_refuses_a_folder_that_is_not_unity(self):
        code, data = hp("unity", "link", self.P, "--unity", self.tmp, "--id", "x1")
        self.assertNotEqual(code, 0)
        self.assertEqual(data.get("code", data.get("error")), "not_unity_project")
        code, data = hp("unity", "link", self.P, "--unity", self.U, "--id", "bad id!")
        self.assertNotEqual(code, 0)

    def test_2_link_export_repeat_and_recolour(self):
        r = ok("unity", "link", self.P, "--unity", self.U, "--id", "block_a")
        self.assertEqual(r["id"], "block_a")
        self.assertIn("block_a", [t["id"] for t in ok("unity", "targets", self.P)["targets"]])

        first = ok("export", "unity", self.P, "--target", "block_a")
        self.assertIn("Assets/HandPaint/Assets/block_a/block_a.fbx", first["added"])
        self.assertFalse(list((self.U / "Temp").glob("hp_*")), "staging folder left behind")
        metas = add_metas(self.A)
        files = sorted(x.name for x in self.A.iterdir())

        again = ok("export", "unity", self.P, "--target", "block_a")
        self.assertEqual((again["added"], again["updated"], again["removed"]), ([], [], []))
        self.assertTrue(again["fbx"]["reused"])

        # change one colour: only the albedo is rewritten, in place
        mat = next(iter(ok("palette", "get", self.P)["palettes"]))
        ok("palette", "tint", self.P, "--material", mat, "--color", "#3d6fa8")
        third = ok("export", "unity", self.P, "--target", "block_a")
        self.assertEqual(third["added"], [])
        self.assertEqual(third["removed"], [])
        self.assertTrue(third["updated"])
        self.assertTrue(any(u.endswith("_albedo.png") for u in third["updated"]), third["updated"])
        self.assertTrue(all(u.endswith(("_albedo.png", ".handpaint.json")) for u in third["updated"]),
                        third["updated"])
        fourth = ok("export", "unity", self.P, "--target", "block_a")
        self.assertEqual((fourth["added"], fourth["updated"]), ([], []))

        self.assertEqual(sorted(x.name for x in self.A.iterdir()), files, "files appeared or went away")
        for name, text in metas.items():
            self.assertEqual((self.A / name).read_text(encoding="utf-8"), text, f"{name} changed")

    def test_3_another_project_cannot_take_the_asset(self):
        other = copy_example("sample_block", self.tmp / "other")
        code, data = hp("export", "unity", other, "--unity", self.U, "--id", "block_a")
        self.assertNotEqual(code, 0)
        self.assertEqual(data.get("code", data.get("error")), "target_taken")

    def test_4_failed_export_leaves_old_files(self):
        from handpaint import export
        from handpaint.project import Project
        from handpaint.project import HPError

        before = {f.name: sha(f) for f in self.A.iterdir() if f.is_file()}
        real = export._validate_stage

        def broken(*a, **kw):
            raise HPError("export_failed", "simulated failure")
        export._validate_stage = broken
        try:
            with self.assertRaises(HPError):
                export.export_unity(Project.open(self.P), target="block_a")
        finally:
            export._validate_stage = real
        after = {f.name: sha(f) for f in self.A.iterdir() if f.is_file()}
        self.assertEqual(before, after)
        self.assertFalse(list((self.U / "Temp").glob("hp_*")))

    def test_5_palette_tint_keeps_shades_apart(self):
        pals = ok("palette", "get", self.P)["palettes"]
        mat = list(pals)[-1]
        r = ok("palette", "tint", self.P, "--material", mat, "--color", "#a8473d")["palettes"][mat]
        self.assertEqual(r["base"], "#a8473d")
        self.assertEqual(len(set(r.values())), len(r), "tint collapsed roles into one colour")


if __name__ == "__main__":
    unittest.main()
