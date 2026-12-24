"""The standard library std_*: one layer order, one material at a time, colours from the palette, relief and part maps."""
from __future__ import annotations

import json
import math
import os
import shutil
import struct
import tempfile
import unittest
from pathlib import Path

from _common import copy_example, hp, ok, sha, stack_json

LIB = Path(tempfile.mkdtemp(prefix="hp_stdlib_"))
os.environ["HP_LIB"] = str(LIB)
KINDS = ("std_rock", "std_rock_grass", "std_wall", "std_roof_tile", "std_wood")


def pixels(path):
    import numpy as np
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB")).astype(int)


def box(c, h):
    """24 corners, 12 triangles, UV per face in 0..1."""
    P, U, T = [], [], []
    for f, (a, s) in enumerate((a, s) for a in range(3) for s in (-1, 1)):
        u, v = [i for i in range(3) if i != a]
        n = len(P)
        for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = [0.0, 0.0, 0.0]
            p[a], p[u], p[v] = s * h[a], x * h[u], y * h[v]
            P.append([p[i] + c[i] for i in range(3)])
            U.append([(f % 3 + 0.08 + 0.84 * (x + 1) / 2) / 3, (f // 3 + 0.08 + 0.84 * (y + 1) / 2) / 2])
        q = [n, n + 1, n + 2, n, n + 2, n + 3]
        T += q if (s > 0) == (a != 1) else [q[i] for i in (0, 2, 1, 3, 5, 4)]
    return P, U, T


def write_glb(path, boxes):
    """Z up in, glTF Y up out; one mesh, one material."""
    P, U, T = [], [], []
    for b in boxes:
        p, u, t = box(*b)
        T += [i + len(P) for i in t]
        P += [[x, z, -y] for x, y, z in p]
        U += u
    a = b"".join(struct.pack("<3f", *p) for p in P)
    b = b"".join(struct.pack("<2f", *u) for u in U)
    c = struct.pack(f"<{len(T)}I", *T)
    view, off = [], 0
    for x in (a, b, c):
        view.append({"buffer": 0, "byteOffset": off, "byteLength": len(x)})
        off += len(x)
    lo, hi = [min(p[i] for p in P) for i in range(3)], [max(p[i] for p in P) for i in range(3)]
    js = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
                     "materials": [{"name": "M_Wall"}],
                     "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]}],
                     "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3", "min": lo, "max": hi},
                                   {"bufferView": 1, "componentType": 5126, "count": len(U), "type": "VEC2"},
                                   {"bufferView": 2, "componentType": 5125, "count": len(T), "type": "SCALAR"}],
                     "bufferViews": view, "buffers": [{"byteLength": off}]}).encode()
    js += b" " * (-len(js) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(js) + off) + struct.pack("<I4s", len(js), b"JSON") + js
                     + struct.pack("<I4s", off, b"BIN\0") + a + b + c)


class StandardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="hp_std_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)
        shutil.rmtree(LIB, ignore_errors=True)

    def fresh(self, name):
        return copy_example(name, Path(tempfile.mkdtemp(dir=self.tmp)))

    def test_one_order_of_layers(self):
        P, seen = self.fresh("sample_block"), {}
        for k in KINDS:
            r = ok("smart", "apply", k, P)
            seen[k] = [l["name"] for l in stack_json(P)["layers"]]
            self.assertTrue(Path(r["albedo"]).is_file())
        base = [n[:3] for n in seen["std_rock"] if n[:2] <= "09" and not n.startswith("09b")]
        for k, names in seen.items():
            self.assertEqual([n[:3] for n in names if n[:2] <= "09" and not n.startswith("09b")], base, k)
            self.assertEqual(names, sorted(names), k)
        self.assertTrue(any(n.startswith("10") for n in seen["std_rock_grass"]))
        a = sha(r["albedo"])
        self.assertEqual(sha(ok("smart", "apply", KINDS[-1], P)["albedo"]), a)      # same picture every time

    def test_new_palette_recolours_without_new_pictures(self):
        P = self.fresh("sample_block")
        before = ok("smart", "apply", "std_rock_grass", P)
        d = P / "sets" / "main" / "images" / "gen"
        if not d.is_dir():
            d = next((P / "sets").glob("*/images/gen"))
        pics = {f.name: sha(f) for f in d.glob("*.png")}
        old, mat = pixels(before["albedo"]), next(iter(stack_json(P)["palettes"]))
        ok("palette", "set", P, "--material", mat, "--role", "wear", "--color", "#c03020")
        ok("evaluate", P)
        new = pixels(before["albedo"])
        self.assertEqual(pics, {f.name: sha(f) for f in d.glob("*.png")})
        self.assertGreater((abs(new - old).sum(-1) > 60).mean(), 0.01)

    def test_to_one_material_keeps_the_others(self):
        P = self.fresh("stone_wall_block")
        ok("smart", "apply", "std_rock", P, "--to", "M_Floor")
        a = ok("smart", "apply", "std_wall", P, "--to", "M_Wall")
        one = pixels(a["albedo"])
        n = len(stack_json(P)["layers"])
        b = ok("smart", "apply", "std_wood", P, "--to", "M_Wall")
        self.assertEqual(b["to"], ["M_Wall"])
        self.assertTrue(b["replaced_layers"])
        two = pixels(b["albedo"])
        s = stack_json(P)
        self.assertLess(len(s["layers"]), n + 3)                    # the old wall layers are gone, not piled up
        self.assertEqual(set(s["applied_smart_to"]), {"M_Floor", "M_Wall"})
        ids = pixels(next((P / "bakes").glob("*/id.png")))
        cols = [c for c in {tuple(x) for x in ids.reshape(-1, 3)[::97]} if sum(c) > 6]
        same = [(one == two).all(-1)[(ids == c).all(-1)].mean() for c in cols]
        self.assertGreater(max(same), 0.995)                        # one material untouched
        self.assertLess(min(same), 0.5)                             # the other repainted
        code, r = hp("smart", "apply", "std_wood", P, "--to", "M_Nope")
        self.assertNotEqual(code, 0)
        self.assertEqual(r["error"], "bad_map")
        ok("undo", P)
        self.assertEqual(len(stack_json(P)["layers"]), n)

    def test_automatic_cracks_can_be_edited_and_saved(self):
        P = self.fresh("stone_wall_block")
        r = ok("smart", "apply", "std_rock", P, "--to", "M_Wall")
        self.assertGreater(r["cracks"][0]["lines"], 0)
        lay = next(l for l in stack_json(P)["layers"] if l["type"] == "crack_lines")
        ok("crack", "remove", P, lay["params"]["lines"][0]["id"])
        left = next(l for l in stack_json(P)["layers"] if l["type"] == "crack_lines")["params"]["lines"]
        self.assertEqual(len(left), len(lay["params"]["lines"]) - 1)
        ok("smart", "save-from", P, "--as", "my_std")
        e = json.loads((LIB / "smart" / "my_std" / "smart.json").read_text(encoding="utf-8"))
        kept = next(l for l in e["layers"] if l["type"] == "crack_lines")
        self.assertEqual(kept["params"]["lines"], [])
        self.assertTrue(kept["params"]["auto"])

    def test_relief_and_parts_from_a_bake(self):
        """A flat wall with nine loose stones in front: the stones stand out, the joints lie deeper, nine parts + backing."""
        stones = [((x * 0.34, -0.02, z * 0.34), (0.15, 0.05, 0.15)) for x in (-1, 0, 1) for z in (-1, 0, 1)]
        write_glb(self.tmp / "low.glb", [((0, 0, 0), (0.5, 0.06, 0.5))])
        write_glb(self.tmp / "high.glb", stones + [((0, 0.02, 0), (0.5, 0.03, 0.5))])
        P = self.tmp / "wall.hpp"
        r = ok("new", self.tmp / "low.glb", "--high", self.tmp / "high.glb", "--out", P, "--size", "256")
        self.assertEqual(r["mesh"]["high_pieces"]["count"], 10)
        self.assertLess(r["bake_settings"]["bevel_radius"], 0.012 * math.dist((0, 0, 0), (1, 0.12, 1)))
        b = ok("bake", P, "--samples", "4", "--maps", "ao,normal_os,position,id,curvature")
        self.assertEqual(b["maps"]["part"]["pieces"], 10)
        import numpy as np
        from handpaint.maps import read_png
        d = next((P / "bakes").iterdir())
        rel, part = read_png(d / "relief.png")[..., 0], np.round(read_png(d / "part.png")[..., 0] * 65535).astype(int)
        rng = json.loads((d / "relief.json").read_text(encoding="utf-8"))["range_m"]
        metres = (rel - 0.5) * 2 * rng
        from handpaint.meshio import read_glb
        from handpaint.standard import low_fields
        _, N, tri = low_fields(read_glb(next((P / "mesh").glob("*low*.glb"), None) or next((P / "mesh").glob("*.glb"))), 256)
        wall = (tri >= 0) & (N[..., 1] < -0.9)
        level = [round(float(np.median(metres[wall & (part == k)])), 3) for k in range(1, 11)]
        self.assertEqual(sum(abs(v - 0.01) < 0.004 for v in level), 9, level)      # stones: 1 cm in front of the low face
        self.assertLess(min(level), -0.02, level)                                  # joints: the backing, 5 cm behind it
        ok("smart", "apply", "std_wall", P)


if __name__ == "__main__":
    unittest.main()
