"""Smart materials: save a whole stack (with generated image layers), put it on another baked model."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from _common import copy_example, hp, ok, sha, stack_json

LIB = Path(tempfile.mkdtemp(prefix="hp_smartlib_"))
os.environ["HP_LIB"] = str(LIB)          # _common.hp passes the environment on


def add(P, *argv):
    return ok("layer", "add", P, *argv)


class SmartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_smart_"))
        # source: stone_wall_block (M_Floor, M_Wall), a stack with plain, masked and generated layers
        cls.src = copy_example("stone_wall_block", cls.tmp / "a")
        P = cls.src
        ok("stack-init", P, "--preset", "empty", "--force")
        ok("palette", "set", P, "--material", "M_Wall", "--role", "base", "--color", "#7a694d")
        ok("palette", "set", P, "--material", "M_Floor", "--role", "base", "--color", "#728628")
        add(P, "--type", "base_palette", "--name", "base")
        add(P, "--type", "base_palette", "--name", "ao dark", "--params", '{"role":"shadow"}',
            "--mask", '{"bake":"ao","invert":true,"levels":[0.03,0.55]}', "--opacity", "0.9")
        cls.gen = add(P, "--type", "image", "--name", "wall faces", "--blend", "soft_light", "--opacity", "0.6",
                      "--params", '{"recipe":{"gen":"face_patches","material":"M_Wall"}}',
                      "--mask", '{"material":"M_Wall"}')
        add(P, "--type", "image", "--name", "rim", "--opacity", "0.9",
            "--params", '{"recipe":{"gen":"grass_overhang","material":"M_Floor","onto":"M_Wall"}}')
        add(P, "--type", "image", "--name", "edges", "--opacity", "0.75",
            "--params", '{"recipe":{"gen":"edge_highlight_mesh","material":"M_Wall","avoid":"M_Floor","angle":33}}')
        add(P, "--type", "image", "--name", "line", "--opacity", "0.7",
            "--params", '{"recipe":{"gen":"hand_line","material":"M_Wall","lip_layer":"rim"}}')
        add(P, "--type", "cavity", "--name", "cavity", "--mask", '{"material":"M_Wall"}', "--opacity", "0.5")
        add(P, "--type", "paint", "--name", "my strokes",
            "--params", '{"strokes":[{"space":"uv","points":[[0.1,0.1],[0.2,0.2]],"radius":0.01,"color":"#ff0000"}]}')
        ok("evaluate", P)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)
        shutil.rmtree(LIB, ignore_errors=True)

    def fresh(self, name):
        return copy_example(name, Path(tempfile.mkdtemp(dir=self.tmp)))

    # ---------------------------------------------------------------- generated layers
    def test_layer_add_makes_the_picture(self):
        g = self.gen["generated"][0]
        self.assertEqual(g["gen"], "face_patches")
        self.assertGreater(g["face_groups"], 3)
        f = self.src / "sets" / "main" / self.gen["layer"]["params"]["file"]
        self.assertTrue(f.is_file())

    def test_regen_is_repeatable(self):
        st = stack_json(self.src)
        files = [self.src / "sets" / "main" / l["params"]["file"] for l in st["layers"]
                 if l["type"] == "image" and l["params"].get("recipe")]
        before = [sha(f) for f in files]
        d = ok("smart", "regen", self.src, "--no-evaluate")
        self.assertEqual(len(d["generated"]), 4)
        self.assertEqual(before, [sha(f) for f in files])

    def test_bad_recipe_is_refused(self):
        code, d = hp("layer", "add", self.src, "--type", "image",
                     "--params", '{"recipe":{"gen":"cracks","material":"Nope"}}')
        self.assertNotEqual(code, 0)
        self.assertEqual(d["error"], "unknown_material")
        code, d = hp("layer", "add", self.src, "--type", "image", "--params", '{"recipe":{"gen":"magic"}}')
        self.assertEqual(d["error"], "unknown_generator")

    # ---------------------------------------------------------------- save
    def test_save_keeps_the_stack_not_the_uv_pictures(self):
        d = ok("smart", "save-from", self.src, "--as", "wall_test", "--force")
        self.assertEqual(d["slots"], ["M_Floor", "M_Wall"])
        self.assertEqual(len(d["generated_layers"]), 4)
        self.assertEqual([x["name"] for x in d["dropped"]], ["my strokes"])
        e = json.loads((LIB / "smart" / "wall_test" / "smart.json").read_text("utf-8"))
        self.assertEqual([l["name"] for l in e["layers"]],
                         ["base", "ao dark", "wall faces", "rim", "edges", "line", "cavity"])
        faces = e["layers"][2]
        self.assertEqual((faces["blend"], faces["opacity"], faces["mask"]), ("soft_light", 0.6, {"material": "M_Wall"}))
        self.assertEqual(faces["params"]["file"], "")     # the picture is made again on the target
        self.assertEqual(e["slots"][1]["palette"]["base"], "#7a694d")
        self.assertFalse((LIB / "smart" / "wall_test" / "images").exists())
        self.assertTrue((LIB / "smart" / "wall_test" / "preview.png").exists())
        names = [x["name"] for x in ok("smart", "list")["smart_materials"]]
        self.assertIn("wall_test", names)
        self.assertIn("terrain_rock_grass_m05", names)    # shipped with the tool

    def test_save_refuses_to_overwrite(self):
        ok("smart", "save-from", self.src, "--as", "wall_once", "--force")
        code, d = hp("smart", "save-from", self.src, "--as", "wall_once")
        self.assertEqual(d["error"], "exists")

    def test_keep_uv_keeps_pictures_and_strokes(self):
        d = ok("smart", "save-from", self.src, "--as", "wall_uv", "--keep-uv", "--force")
        self.assertEqual(d["dropped"], [])
        self.assertIn("my strokes", d["uv_locked_layers"])

    # ---------------------------------------------------------------- apply
    def test_apply_to_another_baked_model(self):
        ok("smart", "save-from", self.src, "--as", "wall_apply", "--force")
        P = self.fresh("ruin_pillar")                    # M_Floor, M_Stone
        before = stack_json(P)
        d = ok("smart", "apply", "wall_apply", P)
        self.assertEqual(d["map"], {"M_Floor": "M_Floor", "M_Wall": "M_Stone"})
        self.assertEqual(len(d["generated"]), 4)
        self.assertTrue(Path(d["albedo"]).is_file())
        st = stack_json(P)
        self.assertEqual(len(st["layers"]), 7)
        self.assertEqual(st["layers"][2]["mask"], {"material": "M_Stone"})
        self.assertEqual(st["layers"][2]["params"]["recipe"]["material"], "M_Stone")
        self.assertEqual(st["layers"][3]["params"]["recipe"]["onto"], "M_Stone")
        self.assertEqual(st["palettes"]["M_Stone"]["base"], "#7a694d")
        for l in st["layers"]:
            if l["type"] == "image":
                self.assertTrue((P / "sets" / "main" / l["params"]["file"]).is_file())
        ok("undo", P)
        self.assertEqual(stack_json(P), before)

    def test_apply_with_map_and_scale(self):
        ok("smart", "save-from", self.src, "--as", "wall_map", "--force")
        P = self.fresh("market_stall")                   # M_Wood, M_Roof
        d = ok("smart", "apply", "wall_map", P, "--map", "M_Wall=M_Roof,M_Floor=M_Wood", "--scale", "2",
               "--no-evaluate")
        self.assertEqual(d["map"], {"M_Wall": "M_Roof", "M_Floor": "M_Wood"})
        self.assertEqual(d["size_scale"], 2.0)
        st = stack_json(P)
        self.assertEqual(st["layers"][2]["params"]["recipe"]["size_scale"], 2.0)
        code, d = hp("smart", "apply", "wall_map", P, "--map", "Nope=M_Roof")
        self.assertEqual(d["error"], "bad_map")

    def test_apply_needs_enough_materials(self):
        ok("smart", "save-from", self.src, "--as", "wall_two", "--force")
        P = self.fresh("sample_block")                   # one material
        code, d = hp("smart", "apply", "wall_two", P)
        self.assertNotEqual(code, 0)
        self.assertEqual(d["error"], "not_enough_materials")

    def test_shipped_terrain_material_applies(self):
        P = self.fresh("stone_wall_block")
        d = ok("smart", "apply", "terrain_rock_grass_m05", P, "--map", "rock=M_Wall,grass=M_Floor")
        self.assertEqual(len(d["generated"]), 8)
        self.assertEqual(len(stack_json(P)["layers"]), 12)


if __name__ == "__main__":
    unittest.main()
