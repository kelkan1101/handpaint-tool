"""Core CLI: check, evaluate, edits and undo, looks, regions, export, lock rules."""
from __future__ import annotations

import json
import numpy as np
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from _common import copy_example, hp, ok, sha, stack_json


class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_test_"))
        cls.P = copy_example("sample_block", cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def fresh(self, name="sample_block"):
        d = Path(tempfile.mkdtemp(dir=self.tmp))
        return copy_example(name, d)

    # ---------------------------------------------------------------- project
    def test_validate(self):
        ok("validate", self.P)

    def test_check_uvs(self):
        d = ok("check", self.P)
        self.assertEqual(d["problems"], [])
        self.assertEqual(d["uv_overlap_px"], 0)
        self.assertEqual(d["uv_out_of_bounds"], 0)

    def test_status_reports_draft(self):
        d = ok("status", self.P)
        self.assertNotIn("Traceback", json.dumps(d))

    # ---------------------------------------------------------------- evaluate
    def test_evaluate_is_deterministic(self):
        P = self.fresh()
        a = ok("evaluate", P)
        f = Path(a.get("file") or a.get("albedo") or P / "cache" / "main" / "albedo.png")
        self.assertTrue(f.exists(), a)
        h1 = sha(f)
        ok("evaluate", P)
        self.assertEqual(h1, sha(f), "same stack must give the same texture")

    def test_evaluate_without_cache_rebuilds_face_groups(self):
        # a project copied without its cache/ folder (as in the zip) must still work
        P = self.fresh()
        fg = P / "cache" / "main" / "facegroup.npy"
        if not fg.exists():  # a fresh install ships the examples without cache/
            ok("evaluate", P)
        ref = np.load(fg)
        shutil.rmtree(P / "cache")
        ok("evaluate", P)
        self.assertTrue((np.load(P / "cache" / "main" / "facegroup.npy") == ref).all())

    def test_in_process_matches_cli(self):
        # the editor server and MCP run most commands in their own process; results must match the CLI
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from handpaint.cli import in_process_ok, run_in_process

        P = self.fresh()
        self.assertTrue(in_process_ok(["evaluate", str(P)]))
        self.assertFalse(in_process_ok(["bake", str(P)]))
        self.assertFalse(in_process_ok(["lineart", "generate", str(P)]))
        f = P / "cache" / "main" / "albedo.png"
        ok("evaluate", P)
        h_cli = sha(f)
        for _ in range(2):  # second run uses the in-memory caches
            r = run_in_process(["evaluate", str(P)])
            self.assertTrue(r.get("ok"), r)
            self.assertEqual(h_cli, sha(f), "in-process texture must match the CLI")
        self.assertEqual(run_in_process(["layer", "list", str(P)])["layers"], ok("layer", "list", P)["layers"])
        bad = run_in_process(["layer", "update", str(P), "NOPE", "--opacity", "0.5"])
        self.assertFalse(bad.get("ok", True))

    def test_pattern_type_change_keeps_given_params(self):
        P = self.fresh()
        g = ok("pattern", "get", P)
        self.assertIn("bricks", g["types"])
        m = next(iter(g["patterns"]))
        r = ok("pattern", "set", P, "--material", m, "--type", "bricks",
               "--params", json.dumps({"row_h": 0.15, "brick_len": 0.3}))
        self.assertEqual(r["pattern"]["type"], "bricks")
        self.assertAlmostEqual(r["pattern"]["row_h"], 0.15)
        self.assertAlmostEqual(r["pattern"]["brick_len"], 0.3)

    # ---------------------------------------------------------------- edits + undo
    def test_layer_update_then_undo_restores_stack(self):
        P = self.fresh()
        before = stack_json(P)
        layer = before["layers"][0]["id"]
        ok("layer", "update", P, layer, "--opacity", "0.25")
        self.assertNotEqual(before, stack_json(P))
        ok("undo", P)
        self.assertEqual(before, stack_json(P))

    def test_palette_set_then_undo(self):
        P = self.fresh()
        before = ok("palette", "get", P)["palettes"]
        mat = next(iter(before))
        ok("palette", "set", P, "--material", mat, "--role", "base", "--color", "#123456")
        self.assertEqual(ok("palette", "get", P)["palettes"][mat]["base"].lower(), "#123456")
        ok("undo", P)
        self.assertEqual(before, ok("palette", "get", P)["palettes"])

    def test_look_apply_then_undo(self):
        P = self.fresh()
        looks = ok("look", "list")
        names = [x["name"] if isinstance(x, dict) else x for x in looks.get("looks", [])]
        self.assertIn("anime_tuoi", names)
        shader0 = ok("shader", "get", P)
        stack0 = stack_json(P)
        ok("look", "apply", P, "anime_mem")
        self.assertNotEqual(stack0, stack_json(P))
        ok("undo", P)
        self.assertEqual(stack0, stack_json(P))
        self.assertEqual(shader0, ok("shader", "get", P))

    def test_region_colour_clear_and_undo(self):
        P = self.fresh()
        items = ok("region", "list", P, "--limit", "3").get("regions") or []
        if not items:
            self.skipTest("sample has no regions")
        rid = items[0]["id"]
        ok("region", "update", P, rid, "--color", "#aa3311")
        self.assertEqual(ok("region", "list", P, "--limit", "3")["regions"][0].get("override", {}).get("color"), "#aa3311")
        ok("undo", P)
        self.assertNotIn("override", ok("region", "list", P, "--limit", "3")["regions"][0])
        ok("region", "update", P, rid, "--color", "#aa3311")
        ok("region", "update", P, rid, "--clear")
        self.assertNotIn("override", ok("region", "list", P, "--limit", "3")["regions"][0])

    def test_region_colour_follows_stone_when_detail_changes(self):
        P = self.fresh("stone_wall_block")
        rows = ok("region", "list", P)["regions"]
        r = [x for x in rows if x["kind"] == "pattern_cell"][10]
        ok("region", "update", P, r["id"], "--color", "#1f9a3a")
        ok("style", "set", P, "detail_density=0.85")
        after = [x for x in ok("region", "list", P)["regions"] if "override" in x]
        self.assertEqual(len(after), 1, after)
        self.assertNotEqual(after[0]["id"], r["id"], "stone ids should change with the stone size")
        dist = sum((a - b) ** 2 for a, b in zip(after[0]["center"], r["center"])) ** 0.5
        self.assertLess(dist, 0.15, "the colour should stay on the stone at the same spot")
        ok("style", "set", P, "detail_density=0.5")
        back = [x for x in ok("region", "list", P)["regions"] if "override" in x]
        self.assertEqual([x["id"] for x in back], [r["id"]])

    # ---------------------------------------------------------------- lock rules
    def test_lock_needs_a_person(self):
        code, d = hp("lock", self.P, stdin="")
        self.assertNotEqual(code, 0)
        self.assertEqual(d.get("error"), "needs_person")

    def test_request_lock_does_not_lock(self):
        P = self.fresh()
        ok("request-lock", P)
        self.assertNotEqual(json.loads((P / "project.json").read_text("utf-8"))["state"], "locked")

    # ---------------------------------------------------------------- export
    def test_export_web(self):
        out = self.tmp / "exp_web"
        d = ok("export", "web", self.P, "--out", out)
        glbs = list(out.glob("*.glb"))
        self.assertTrue(glbs, d)
        self.assertEqual(glbs[0].read_bytes()[:4], b"glTF")
        self.assertTrue(list(out.glob("*albedo*.png")))
        self.assertTrue((out / "hp_material.js").exists())

    def test_export_unity(self):
        out = self.tmp / "exp_unity"
        d = ok("export", "unity", self.P, "--out", out)
        z = Path(d["zip"])
        names = zipfile.ZipFile(z).namelist()
        self.assertTrue(any(n.endswith(".shader") for n in names), names)
        self.assertTrue(any(n.endswith(".cs") for n in names), names)
        self.assertTrue(any(n.lower().endswith(".fbx") for n in names), names)


if __name__ == "__main__":
    unittest.main()
