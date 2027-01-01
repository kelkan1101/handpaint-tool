"""The Unity shader, the web material and the Python side show the same colour. No Unity and no browser here:
the functions are read from the shader sources themselves, run as numbers, and compared."""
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

from _common import ROOT

sys.path.insert(0, str(ROOT))
from handpaint import looks, shader, style  # noqa: E402

UNITY = (ROOT / "handpaint/unity/HandPaintPainted.shader").read_text("utf-8")
WEB = (ROOT / "handpaint/web/hp_material.js").read_text("utf-8")
V3 = lambda *a: np.array(a if len(a) == 3 else a * 3, float)


def _smooth(a, b, x):
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3 - 2 * t)


MATHS = {"saturate": lambda x: np.clip(x, 0, 1), "clamp": np.clip, "min": np.minimum, "max": np.maximum, "pow": np.power,
         "floor": np.floor, "smoothstep": _smooth, "lerp": lambda a, b, t: a + (b - a) * t, "mix": lambda a, b, t: a + (b - a) * t,
         "vec3": V3, "half3": V3}


def _expr(e: str) -> str:
    e = e.replace(".rgb", "")
    e = re.sub(r"(\w+ < [\d.]+) \? (\w+) : (\w+)", r"(\2 if \1 else \3)", e)
    m = re.fullmatch(r"(.+?) \? (.+) : (.+)", e)
    return f"({m[2]}) if ({m[1]}) else ({m[3]})" if m else e


def _function(src: str, name: str) -> str:
    """One HLSL or GLSL function as Python. Only what these short functions use."""
    m = re.search(rf"\b(?:half3|vec3|float3) {name}\(([^)]*)\)\s*{{(.*?)\n\s*}}", src, re.S)
    args = [a.split()[-1] for a in m[1].split(",") if a.strip()]
    out = [f"def {name[0].upper() + name[1:]}({', '.join(args)}):"]
    for st in re.sub(r"//[^\n]*", "", m[2]).split(";"):
        st = " ".join(st.split())
        if not st:
            continue
        head = re.match(r"if \((.+?)\) (?=\w+ = )", st)
        lead = f" if {head[1]}: " if head else " "
        st = st[head.end():] if head else st
        if st.startswith("return "):
            out.append(f"{lead}return {_expr(st[7:])}")
            continue
        for part in re.split(r", (?=\w+ = )", re.sub(r"^(half3|half|float3|float|vec3) ", "", st)):
            k, v = part.split(" = ", 1)
            out.append(f"{lead}{k} = {_expr(v)}")
    return "\n".join(out)


NAMES = {"_CelWrap": "uCelWrap", "_CelBands": "uCelBands", "_CelSoftness": "uCelSoft", "_CelShadowRatio": "uCelShadowRatio",
         "_CelLightRatio": "uCelLightRatio", "_CelShadowAmount": "uCelShadowAmount", "_CelLightAmount": "uCelLightAmount",
         "_CelOn": "uCelOn", "_ShadowTint": "uShadowTint", "_ShadowStrength": "uShadowStrength",
         "_LightResponse": "uLightResponse", "_AmbientResponse": "uAmbientResponse", "_AmbientReference": "uAmbientReference",
         "_VertexColor": "uVertexColor"}


def _line(src, start):
    return src[src.index(start) + len(start):].split(";")[0]


def _program(web: bool):
    src = WEB if web else UNITY
    n = [x[0].lower() + x[1:] if web else x for x in ("HpCelRatio", "HpRatio", "HpDark", "HpLight", "HpRelief")]
    code = "\n".join(_function(src, x) for x in n)
    if web:
        amb, sun = _line(src, "vec3 hpAmbient = "), _line(src, "vec3 hpSun = ")
        code = re.sub(r"\bhp(?=CelRatio)", "Hp", code)
    else:
        amb, sun = _line(src, "half3 ambient = "), _line(src, "half3 sun = ")
        amb = amb.replace("SampleSH(half3(0.0, 0.0, 0.0))", "uAmbient")
        sun = sun.replace("mainLight.color * mainLight.distanceAttenuation", "uSun")
    code += f"\ndef Result(ndl, mask):\n return HpLight(HpRatio(ndl, mask), HpDark(), {_expr(amb)}, {_expr(sun)})\n"
    for a, b in NAMES.items():
        code = re.sub(rf"\b{a}\b", b, code)
    env = dict(MATHS)
    exec(code, env)  # noqa: S102 - our own shader sources
    return env


def lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


REF = lin([0.5, 0.5, 0.55])


def palettes():
    """Every palette in the library, as it is and after each look."""
    out = []

    def walk(o):
        if isinstance(o, dict):
            if all(re.fullmatch("#[0-9a-fA-F]{6}", str(o.get(k))) for k in ("base", "shadow", "light")):
                out.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    for f in sorted((ROOT / "library").rglob("*.json")):
        walk(json.loads(f.read_text("utf-8")))
    res = [(p, None) for p in out]
    for name in ("anime_tuoi", "anime_mem", "anime_chieu"):
        look = looks.load(name)
        res += [(looks.transform_palette(p, look["palette"]), look.get("knobs")) for p in out]
    return res


def cases():
    for i, (pal, knobs) in enumerate(palettes()):
        raw = shader.cel_raw({"palettes": {"m": pal}, "layers": []}, ["m"], knobs)["m"]
        r = {**shader.cel_resolve(raw, {"cel_shadow_mix": (0, 0, 0.5)[i % 3], "cel_bands": (2, 3)[i % 2]}), "base": pal["base"]}
        for cel in (0, 1):
            yield {"uCelOn": cel, "uCelWrap": r["wrap"], "uCelBands": r["bands"], "uCelSoft": r["softness"],
                   "uCelShadowRatio": np.array(r["shadow_ratio"]), "uCelLightRatio": np.array(r["light_ratio"]),
                   "uCelShadowAmount": r["shadow_amount"], "uCelLightAmount": r["light_amount"],
                   "uShadowTint": lin([0.416, 0.345, 0.471]), "uShadowStrength": 0.55, "uAmbientReference": REF,
                   "uLightResponse": 1.0, "uAmbientResponse": 1.0, "uSun": V3(1), "uAmbient": REF}, r


PY_GAP = {"rtol": 5e-3, "atol": 1e-3}  # the shaders widen each step by 1e-4 (hard steps never divide by 0), shader.py does not: under one level of 255


def assert_paint(got, want, r):
    """Within PY_GAP, or under one level of 255 on screen: a base with almost no blue turns a tiny gap into a large ratio."""
    base = lin([int(r["base"][i:i + 2], 16) / 255 for i in (1, 3, 5)])
    level = np.abs((np.maximum(got * base, 0) ** (1 / 2.2) - np.maximum(want * base, 0) ** (1 / 2.2)) * 255)
    near = np.isclose(got, want, **PY_GAP) | (level < 1)
    if not near.all():
        np.testing.assert_allclose(got, want, **PY_GAP)


FACES = [(ndl, mask) for ndl in np.linspace(-1, 1, 9) for mask in (0.0, 0.6, 1.0)]


def painted(u, r, ndl, mask):
    """What 0.1.10 showed: the painted colour's ratio, before the shader knew about light colour and ambient."""
    if u["uCelOn"]:
        s = min(max((ndl + r["wrap"]) / (1 + r["wrap"]), 0), 1)
        s = shader.cel_steps(np.array(min(s, mask)), r["bands"], r["softness"])
        return np.maximum(shader.cel_ratio_srgb(s, r), 0) ** 2.2
    lit = 1 + (mask - 1) * _smooth(0, 0.2, ndl)
    return 1 + (u["uShadowTint"] - 1) * (1 - lit) * u["uShadowStrength"]


class ShaderSync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.unity, cls.web = _program(False), _program(True)
        cls.cases = list(cases())

    def both(self, u, ndl, mask):
        for env in (self.unity, self.web):
            env.update(u)
        return self.unity["Result"](ndl, mask), self.web["Result"](ndl, mask)

    def test_neutral_light_shows_the_paint(self):
        for u, r in self.cases:
            for ndl, mask in FACES:
                want = painted(u, r, ndl, mask)
                for got, env in zip(self.both(u, ndl, mask), (self.unity, self.web)):
                    assert_paint(got, want, r)
                    np.testing.assert_allclose(got, env["HpRatio"](ndl, mask), atol=1e-12)

    def test_both_responses_off_ignore_the_light(self):
        off = {"uLightResponse": 0.0, "uAmbientResponse": 0.0, "uSun": V3(3, 0.5, 0), "uAmbient": V3(0.9, 0.0, 0.2)}
        for u, r in self.cases:
            for ndl, mask in FACES[::2]:
                want = painted(u, r, ndl, mask)
                for got in self.both({**u, **off}, ndl, mask):
                    assert_paint(got, want, r)

    def test_web_equals_unity_under_any_light(self):
        lights = [(V3(1, 0.32, 0.07), REF), (V3(0.3), REF), (V3(2.5, 2.2, 1.8), V3(0.05, 0.06, 0.16)), (V3(0), V3(0.4, 0.1, 0.1))]
        for i, (u, _) in enumerate(self.cases):
            sun, amb = lights[i % 4]
            for part in (1.0, 0.4):
                for ndl, mask in FACES[::2]:
                    a, b = self.both({**u, "uSun": sun, "uAmbient": amb, "uLightResponse": part, "uAmbientResponse": part}, ndl, mask)
                    np.testing.assert_allclose(a, b, atol=1e-9)
                    self.assertTrue((a >= 0).all())

    def test_values_of_the_unity_demo_scene(self):
        """White light of intensity 1, ambient 0.5 0.5 0.55 and the cel values of the Viking kit demo: the paint, step by step."""
        r = {"bands": 3, "softness": 0.15, "wrap": 0.25, "shadow_ratio": [0.76, 0.69, 0.86], "light_ratio": [1.12, 1.1, 1.05],
             "shadow_amount": 0.6, "light_amount": 0.7}
        u = {**self.cases[1][0], "uCelWrap": 0.25, "uCelBands": 3, "uCelSoft": 0.15, "uCelShadowAmount": 0.6, "uCelLightAmount": 0.7,
             "uCelShadowRatio": np.array(r["shadow_ratio"]), "uCelLightRatio": np.array(r["light_ratio"])}
        steps = {1.0: [1.084, 1.07, 1.035], 0.375: [1, 1, 1], -1.0: [0.856, 0.814, 0.916]}
        for ndl, srgb in steps.items():
            for got in self.both(u, ndl, 1.0):
                np.testing.assert_allclose(got, np.array(srgb) ** 2.2, atol=1e-6)

    def test_light_goes_to_the_right_part(self):
        u = {**self.cases[1][0], "uShadowTint": lin([0.4, 0.3, 0.45])}
        lit0, dark0 = self.both(u, 1.0, 1.0)[0], self.both(u, -1.0, 0.0)[0]
        orange = {**u, "uSun": V3(1, 0.3, 0.05)}
        self.assertLess(self.both(orange, 1.0, 1.0)[0][2], lit0[2])
        np.testing.assert_allclose(self.both(orange, -1.0, 0.0)[0], dark0)
        night = {**u, "uAmbient": REF * 0.2}
        np.testing.assert_allclose(self.both(night, -1.0, 0.0)[0], dark0 * 0.2)

    def test_mesh_data_is_off_by_default(self):
        """Finished materials have none of these properties saved: the defaults must leave them as they were."""
        head = UNITY[:UNITY.index("SubShader")]
        for p in ("_VertexColor", "_NormalMapOn"):
            self.assertRegex(head, rf'\{p} \("[^"]*", Float\) = 0\n')
        frag = UNITY[UNITY.index("half4 Frag("):]
        self.assertIn("float3 face = n;\n                if (_NormalMapOn > 0.5)", frag)
        self.assertIn("if (_VertexColor < 0.5) return half3(1.0, 1.0, 1.0);", UNITY)

    def test_vertex_colour_is_read_as_srgb(self):
        lines = {"unity": _line(UNITY, "if (_VertexColor < 1.5) c = "), "web": _line(WEB, "if (uVertexSrgb > 0.5) c = ")}
        env = {**MATHS, "step": lambda e, x: (x >= e) * 1.0}
        for k, e in lines.items():
            for c in ([0, 0.02, 0.04], [0.5, 0.41, 0.3], [1, 0.9, 0.05]):
                np.testing.assert_allclose(eval(e, {**env, "c": np.array(c, float)}), lin(c), atol=1e-12, err_msg=k)  # noqa: S307

    def test_normal_map_in_baked_mode(self):
        u = {**self.cases[0][0], "uCelOn": 0}
        for env in (self.unity, self.web):
            env.update(u)
            dark = env["HpDark"]()
            for ndl, mask in FACES:
                ratio = env["HpRatio"](ndl, mask)
                np.testing.assert_allclose(env["HpRelief"](ratio, dark, ndl, ndl, mask), ratio)         # flat map: the paint
                for m in np.linspace(-1, 1, 5):
                    got = env["HpRelief"](ratio, dark, m, ndl, mask)
                    self.assertTrue((got >= dark - 1e-12).all())                                       # never black
                    np.testing.assert_allclose(got, self.web["HpRelief"](ratio, dark, m, ndl, mask))
            one = V3(1)
            self.assertLess(env["HpRelief"](one, dark, 0.4, 0.7, 1.0)[0], 1)
            self.assertGreater(env["HpRelief"](one, dark, 0.9, 0.7, 1.0)[0], 1)
            np.testing.assert_allclose(env["HpRelief"](one, dark, 0.9, 0.7, 0.0), one)                  # in a cast shadow
            np.testing.assert_allclose(env["HpRelief"](one, dark, -0.2, -0.6, 1.0), one)                # turned away

    def test_properties_match_the_constant_buffer(self):
        props = set(re.findall(r'^\s*(?:\[[^\]]*\]\s*)*(_\w+) \("[^"]*", (?!2D)', UNITY[:UNITY.index("SubShader")], re.M))
        buf = re.search(r"CBUFFER_START\(UnityPerMaterial\)(.*?)CBUFFER_END", UNITY, re.S)[1]
        self.assertEqual(props, set(re.findall(r"(_\w+);", buf)) - {"_BaseMap_ST"})
        script = (ROOT / "handpaint/unity/HandPaintPostprocessor.cs").read_text("utf-8")
        used = set(re.findall(r'w\.(?:Float|Col|Vec)\("(_\w+)"', script))
        self.assertGreater(len(used), 10)
        self.assertEqual(used - props, set())

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_web_material_code_lands_in_three(self):
        js = """
import * as THREE from '%s'; import * as hp from '%s';
const m = hp.createPaintedMaterial(THREE, null, { light_mode: 'cel' }, null);
const md = hp.createPaintedMaterial(THREE, null, {}, null, { vertex_color: 'on', normal_map: new THREE.Texture(), normal_scale: 0.5 });
const s = { uniforms: {}, fragmentShader: THREE.ShaderLib.lambert.fragmentShader };
m.onBeforeCompile(s);
const u = m.userData.hpUniforms, root = new THREE.Group(); root.add(new THREE.Mesh(new THREE.BufferGeometry(), m));
const show = () => ({ sun: u.uSun.value.toArray(), ambient: u.uAmbient.value.toArray(), ref: u.uAmbientReference.value.toArray() });
const neutral = show();
hp.setGameLight(THREE, root, { light_color: '#ff8000', light_intensity: 2, ambient_color: '#000000' }); const lit = show();
hp.updateHandpaint(THREE, root, {}); const kept = show();
hp.setGameLight(THREE, root); const back = show();
const f = s.fragmentShader, names = [...f.matchAll(/uniform \\w+ (u[A-Z]\\w+);/g)].map((x) => x[1]);
console.log(JSON.stringify({ neutral, lit, kept, back, calls: f.split('hpLight(hpR, hpDark()').length - 1,
  colour: f.split('uVertexSrgb > 0.5').length - 1, face: THREE.ShaderChunk.normal_fragment_begin.includes('vec3 nonPerturbedNormal'),
  off: [m.vertexColors, m.normalMap], on: [md.vertexColors, !!md.normalMap, md.normalScale.x, md.userData.hpUniforms.uVertexSrgb.value],
  missing: names.filter((n) => !(n in s.uniforms)), n: names.length }));
""" % ((ROOT / "handpaint/web/vendor/three.module.min.js").as_uri(), "./hp_material.mjs")
        with tempfile.TemporaryDirectory(prefix="hp_sync_") as d:
            shutil.copy2(ROOT / "handpaint/web/hp_material.js", Path(d) / "hp_material.mjs")
            f = Path(d) / "t.mjs"
            f.write_text(js, "utf-8")
            r = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        o = json.loads(r.stdout)
        self.assertEqual((o["calls"], o["missing"]), (1, []))
        self.assertEqual((o["colour"], o["face"], o["off"], o["on"]), (1, True, [False, None], [True, True, 0.5, 1]))
        self.assertEqual(o["neutral"], o["back"])
        self.assertEqual(o["lit"], o["kept"])
        self.assertEqual(o["neutral"]["ambient"], o["neutral"]["ref"])
        np.testing.assert_allclose(o["neutral"]["ref"], REF, atol=1e-6)
        np.testing.assert_allclose(o["lit"]["sun"], lin([1, 128 / 255, 0]) * 2, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
