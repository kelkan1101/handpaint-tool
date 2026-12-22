"""Build the stylized smart materials shipped in library/smart/ (0.1.6).

Each preset is painted the way docs/agent/stylized_material_workflow.md describes (base colour, AO masses,
colour drift, form light, material breakup, accents, cavity, edge, wear, gradient pass, hand line), on the
example mesh examples/sample_block.hpp, then saved with `hp smart save-from` and stored as a builtin with one
slot called `main`. Run again after changing a preset:

    python tools/make_stylized_presets.py [--only name,name] [--keep /tmp/presets]

Palettes come from the FieldKit 01 presets (library/materials/hp01_*.json) where one fits, lightened and
pushed warm/cool for a hand-painted look.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SRC_MAT = "M_Sample"
AO_DARK = {"bake": "ao", "invert": True, "levels": [0.03, 0.55]}
AO_LIGHT = {"bake": "ao", "levels": [0.9, 1.0]}


def L(type_, name, params=None, opacity=None, blend=None, mask=None):
    return {"type": type_, "name": name, "params": params or {}, "opacity": opacity, "blend": blend, "mask": mask}


def gen(name, recipe, opacity=1.0, blend="normal", kind="rgba"):
    return L("image", name, {"kind": kind, "recipe": recipe}, opacity, blend)


def common_top(edge_op=0.7, cav_op=0.6):
    return [
        L("cavity", "cavity (khe)", {"breakup": 0.25}, cav_op),
        L("edge_highlight", "edge highlight (viền sáng)", {"threshold": 0.2, "up_bias": 0.7}, edge_op),
    ]


PRESETS = {
    "stylized_rusty_iron": {
        "label": "Sắt gỉ stylized",
        "description": "Kim loại sơn tối, viền sáng rõ, mẻ cạnh, gỉ theo khe và chảy xuống (generator rust theo mask "
                       "FieldKit), bụi dưới chân. 12 lớp, 1 slot main.",
        "palette": {"base": "#5d6570", "light": "#8f99a5", "shadow": "#3a4049", "edge": "#d2dae2",
                    "cavity": "#22262c", "ink": "#15181c", "wear": "#a9b3bd"},
        "layers": [
            L("base_palette", "01 base color"),
            L("base_palette", "02 khối tối (AO)", {"role": "shadow"}, 0.75, mask=AO_DARK),
            L("base_palette", "03 khối sáng (AO đảo)", {"role": "light"}, 0.45, mask=AO_LIGHT),
            L("color_variation", "04 biến thiên màu", {"scale": 0.4, "value_amount": 0.06, "sat_amount": 0.05}),
            L("form_light", "05 ánh sáng khối (từ trên)", {"light_dir": [-0.2, -0.3, 1.0], "shadow_amount": 0.55,
                                                          "light_amount": 0.45, "bands": 3}),
            gen("06 gỉ (rust)", {"gen": "rust", "material": SRC_MAT, "coverage": 0.15, "patch": 0.3,
                                 "bands": 3}, 0.95),
            *common_top(edge_op=0.85),
            L("wear", "09 mẻ cạnh (wear)", {"threshold": 0.6, "amount": 0.9, "joint": 0.0, "top_bias": 0.5}, 0.85),
            gen("10 bụi chân (dirt)", {"gen": "dirt", "material": SRC_MAT, "coverage": 0.12, "top": 0.0}, 0.6),
            L("final_pass", "11 gradient cuối", {"dark_bottom": 0.1, "top_gloss": 0.2, "bounce_amount": 0.15}),
            gen("12 nét tay", {"gen": "hand_line", "material": SRC_MAT, "color": "#1c1f24"}, 0.6),
        ],
    },
    "stylized_stone_blocks": {
        "label": "Đá khối stylized",
        "description": "Đá vôi ấm kiểu hand-paint: mỗi mặt đá một sắc riêng, khối sáng tối theo AO, viền kem trên cạnh "
                       "lồi, nét tay ở chân tường và khe, rêu nhẹ trên mặt trên. 13 lớp, 1 slot main.",
        "palette": {"base": "#b7a283", "light": "#d8c6a2", "shadow": "#857257", "edge": "#efe2c0",
                    "cavity": "#55463a", "ink": "#3a2c21", "wear": "#c9b896"},
        "layers": [
            L("base_palette", "01 base color"),
            L("base_palette", "02 khối tối (AO)", {"role": "shadow"}, 0.85, mask=AO_DARK),
            L("base_palette", "03 khối sáng (AO đảo)", {"role": "light"}, 0.6, mask=AO_LIGHT),
            gen("04 mảng theo mặt đá", {"gen": "face_patches", "material": SRC_MAT}, 0.6, "soft_light", kind="color"),
            L("color_variation", "05 biến thiên màu", {"scale": 0.5, "value_amount": 0.07}),
            L("brush_breakup", "06 nét cọ", {"amount": 0.05, "levels": 4}),
            L("form_light", "07 ánh sáng khối", {"light_dir": [-0.35, -0.6, 1.0], "shadow_amount": 0.5,
                                                 "light_amount": 0.4}),
            gen("08 rêu mặt trên (moss)", {"gen": "moss", "material": SRC_MAT, "coverage": 0.08,
                                           "bands": 3}, 0.9),
            *common_top(edge_op=0.0, cav_op=0.55),
            gen("10 viền kem (cạnh lồi mesh)", {"gen": "edge_highlight_mesh", "material": SRC_MAT}, 0.75),
            L("wear", "11 mẻ cạnh", {"threshold": 0.66, "amount": 0.6, "joint": 0.0}, 0.6),
            gen("12 nét tay", {"gen": "hand_line", "material": SRC_MAT}, 0.7),
        ],
    },
    "stylized_mossy_rock": {
        "label": "Đá rêu stylized",
        "description": "Đá xám ấm phủ rêu trên mặt trên và trong khe, đất bám dưới chân, mặt đá đổi sắc từng mảng, "
                       "viền sáng và nét tay. 12 lớp, 1 slot main.",
        "palette": {"base": "#8b8576", "light": "#aea896", "shadow": "#605b50", "edge": "#d6cfb7",
                    "cavity": "#3c3830", "ink": "#2a2620", "wear": "#a29b88"},
        "layers": [
            L("base_palette", "01 base color"),
            L("base_palette", "02 khối tối (AO)", {"role": "shadow"}, 0.85, mask=AO_DARK),
            L("base_palette", "03 khối sáng (AO đảo)", {"role": "light"}, 0.55, mask=AO_LIGHT),
            gen("04 mảng theo mặt đá", {"gen": "face_patches", "material": SRC_MAT}, 0.6, "soft_light", kind="color"),
            L("color_variation", "05 biến thiên màu", {"scale": 0.45, "value_amount": 0.08, "sat_amount": 0.08}),
            L("form_light", "06 ánh sáng khối", {"light_dir": [-0.3, -0.5, 1.0], "shadow_amount": 0.55,
                                                 "light_amount": 0.4, "bands": 3}),
            gen("07 đất chân (dirt)", {"gen": "dirt", "material": SRC_MAT, "coverage": 0.16}, 0.75),
            gen("08 rêu (moss)", {"gen": "moss", "material": SRC_MAT, "coverage": 0.26, "bands": 3}, 0.95),
            *common_top(edge_op=0.0, cav_op=0.6),
            gen("10 viền sáng (cạnh lồi mesh)", {"gen": "edge_highlight_mesh", "material": SRC_MAT,
                                                  "color": "#d9d2b8"}, 0.7),
            gen("11 nét tay", {"gen": "hand_line", "material": SRC_MAT}, 0.7),
        ],
    },
    "stylized_wood_planks": {
        "label": "Gỗ stylized",
        "description": "Gỗ sồi ấm vẽ tay: vân gỗ dọc bằng nét cọ dài theo bậc, sáng tối theo khối 3 bậc, khe tối, "
                       "viền sáng và mẻ cạnh, bẩn nhẹ dưới chân. 11 lớp, 1 slot main.",
        "palette": {"base": "#a4703f", "light": "#c99560", "shadow": "#714a29", "edge": "#e8c08a",
                    "cavity": "#43291a", "ink": "#2c1a10", "wear": "#c4a079"},
        "layers": [
            L("base_palette", "01 base color"),
            L("base_palette", "02 khối tối (AO)", {"role": "shadow"}, 0.8, mask=AO_DARK),
            L("base_palette", "03 khối sáng (AO đảo)", {"role": "light"}, 0.5, mask=AO_LIGHT),
            L("brush_breakup", "04 vân gỗ (nét dài)", {"scale": 0.03, "length": 14.0, "direction": "vertical",
                                                      "amount": 0.12, "dab": 0.15, "levels": 4}),
            L("color_variation", "05 biến thiên màu", {"scale": 0.6, "value_amount": 0.06, "hue_amount": 0.01}),
            L("form_light", "06 ánh sáng khối", {"light_dir": [-0.3, -0.5, 1.0], "shadow_amount": 0.55,
                                                 "light_amount": 0.45, "bands": 3}),
            *common_top(edge_op=0.75, cav_op=0.65),
            L("wear", "09 mẻ cạnh", {"threshold": 0.62, "amount": 0.75, "joint": 0.0, "top_bias": 0.4}, 0.75),
            gen("10 bẩn chân (dirt)", {"gen": "dirt", "material": SRC_MAT, "coverage": 0.1}, 0.5),
            gen("11 nét tay", {"gen": "hand_line", "material": SRC_MAT, "color": "#2c1a10"}, 0.6),
        ],
    },
}


def build(name, spec, work: Path, lib: Path):
    from handpaint.cli import _evaluate, run_in_process
    from handpaint.generators import regen
    from handpaint.project import Project
    from handpaint.smart import save_from
    from handpaint.stack import Stack

    P = work / f"{name}.hpp"
    if P.exists():
        shutil.rmtree(P)
    shutil.copytree(ROOT / "examples" / "sample_block.hpp", P)
    p = Project.open(P)
    st = Stack(p, p.resolve_set(None))
    st.init("empty", force=True)
    prev = json.loads(json.dumps(st.data))
    st.data["palettes"][SRC_MAT] = dict(spec["palette"])
    for l in spec["layers"]:
        st._new_layer(l["type"], name=l["name"], params=l["params"] or None, opacity=l["opacity"],
                      blend=l["blend"], mask=l["mask"])
    st._save(f"preset {name}", prev)
    regen(p, st.set)
    p = Project.open(P)
    st = Stack(p, st.set)
    _evaluate(p, st)
    os.environ["HP_LIB"] = str(lib)
    res = save_from(p, st.set, name, label=spec["label"], description=spec["description"], force=True)
    d = Path(res["folder"])
    e = json.loads((d / "smart.json").read_text(encoding="utf-8"))
    e = json.loads(json.dumps(e, ensure_ascii=False).replace(f'"{SRC_MAT}"', '"main"'))
    e["source"] = "builtin"
    e["saved_from"]["project"] = "sample_block (HandPaint example)"
    (d / "smart.json").write_text(json.dumps(e, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    pv = run_in_process(["preview", str(P), "--camera", "three_quarter", "--size", "256",
                         "--out", str(d / "preview.png")])
    return {"name": name, "layers": res["layers"], "dropped": res["dropped"], "preview": pv.get("ok")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--keep", help="keep the work projects here")
    a = ap.parse_args()
    work = Path(a.keep) if a.keep else Path(tempfile.mkdtemp(prefix="hp_presets_"))
    work.mkdir(parents=True, exist_ok=True)
    lib = work / "_lib"
    names = a.only.split(",") if a.only else list(PRESETS)
    out = []
    for n in names:
        out.append(build(n, PRESETS[n], work, lib))
        src = lib / "smart" / n
        dst = ROOT / "library" / "smart" / n
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
