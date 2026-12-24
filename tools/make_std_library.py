"""Writes the standard smart materials std_*: one layer order, only the values differ per kind."""
import json, sys
from pathlib import Path
OUT = Path(__file__).resolve().parents[1] / "library" / "smart"
M = "main"


def L(name, type_, params, opacity=1.0, blend="normal", mask=None, enabled=True):
    return {"name": name, "type": type_, "enabled": enabled, "opacity": opacity, "blend": blend, "mask": mask, "params": params}


def G(name, gen, kind, opacity=1.0, blend="normal", role="base", from_below=0.0, below_gain=1.0, enabled=True, **r):
    p = {"file": "", "kind": kind, "recipe": {"gen": gen, "material": M, **r}}
    if kind == "mask":
        p.update(role=role, from_below=from_below, below_gain=below_gain)
    return L(name, "image", p, opacity, blend, enabled=enabled)


def stack(k):
    g = k["grad"]; f = k["form"]; hl = k["light"]; dk = k["dark"]
    out = [
        L("01 nền", "base_palette", {"role": "base"}),
        L("02a gradient vị trí, chân đậm", "tone", {"source": {"bake": "height", "invert": True, "levels": [0, 1]}, "levels": g["foot_levels"],
          "amount": -g["foot"], "tint_role": "shadow", "tint": 0.25}),
        L("02b gradient vị trí, đỉnh sáng", "tone", {"source": "height", "levels": g["top_levels"], "amount": g["top"], "tint_role": "light", "tint": 0.45}),
        G("03 rust, biến thiên tông", "std_rust", "mask", k["rust"][0], role=k["rust"][1], tile=k["rust"][2]),
        G("04a sắc độ từng mảnh", "std_part_tone", "color", 1.0, "soft_light", **k["part"]),
        G("04b gradient trong từng mảnh", "std_part_gradient", "color", 1.0, "soft_light", **k["part_grad"]),
        G("05 khối tối", "std_form", "mask", f["dark"], role="shadow", side="dark", source=f["source"], levels=f["dark_levels"], radius=f["radius"]),
        G("06a khối sáng", "std_form", "mask", f["light"], role="light", side="light", source=f["source"], levels=f["light_levels"], radius=f["radius"], breakup=0.4),
        L("06b sáng mặt hướng lên", "form_light", {"light_dir": [0, 0, 1], "wrap": 0.75, "shadow_amount": f["down"], "light_amount": f["up"], "height_dark": 0.0}),
    ]
    out += k["grain"]
    out += [
        G("08a viền tối, quầng", "std_line", "mask", dk["soft"], role="shadow", side="dark", width=dk["width"] * 2.6, glow=0.8, threshold=0.3, **{"break": 0.1}, relief=dk["relief"]),
        G("08b viền tối, nét", "std_line", "mask", dk["core"], role="cavity", side="dark", width=dk["width"], glow=0.0, threshold=0.45, **{"break": dk["break"]}, relief=dk["relief"]),
        G("09 viền sáng", "std_line", "mask", hl["opacity"], role="edge", from_below=hl["from_below"], below_gain=1.75, side="light", width=hl["width"],
          glow=hl["glow"], threshold=hl["threshold"], **{"break": hl["break"]}, up_bias=hl["up"]),
    ]
    return out + k.get("cover", [])


BASE = {
    "grad": {"foot": .34, "foot_levels": [.35, 1], "top": .13, "top_levels": [.42, 1]},
    "form": {"source": "ao", "dark": .8, "dark_levels": [.10, .70], "light": .35, "light_levels": [.80, 1.0], "radius": .05, "down": .75, "up": .35},
    "part": {"value": .15, "warm": .03}, "part_grad": {"amount": .06},
    "rust": (.22, "shadow", 2.0),
    "dark": {"width": .005, "soft": .45, "core": .80, "break": .30, "relief": 0.0},
    "light": {"width": .0038, "opacity": .80, "from_below": .45, "glow": .18, "threshold": .62, "break": .35, "up": .35},
}


def kind(**o):
    k = json.loads(json.dumps(BASE))
    for a, b in o.items():
        k[a] = {**k[a], **b} if isinstance(b, dict) and isinstance(k.get(a), dict) else b
    return k


ROCK = {"base": "#6b5c42", "light": "#8f7c58", "shadow": "#3d3325", "edge": "#cfb27c", "cavity": "#2f271b", "ink": "#2a2116", "wear": "#8a7a5c"}
WALL = {"base": "#8d8470", "light": "#b5aa90", "shadow": "#5a5247", "edge": "#ddd0b0", "cavity": "#3a332a", "ink": "#2e2820", "wear": "#a3977c"}
ROOF = {"base": "#a8553a", "light": "#cf7f55", "shadow": "#6a3230", "edge": "#eab184", "cavity": "#3d1f20", "ink": "#321a1a", "wear": "#c07148"}
WOOD = {"base": "#96683d", "light": "#c0915a", "shadow": "#5e3c26", "edge": "#e2bd84", "cavity": "#35200f", "ink": "#2c1b10", "wear": "#ad7f4e"}


def cover(coverage=.80, up=.55, overhang=.035, patch=.10, min_width=.30):
    r = dict(coverage=coverage, up=up, overhang=overhang, patch=patch, min_width=min_width)
    return [G("10a lớp phủ: cỏ", "std_cover", "mask", .96, role="wear", **r),
            G("10b lớp phủ: đậm nhạt trong cỏ", "std_cover_tone", "color", 1.0, "soft_light", **r)]


def cracks(per_m2, length, opacity=.85, width_scale=.9, brushes=("nut_toc", "khia_mep", "nut_chinh")):
    return [L("09b vết nứt", "crack_lines", {"lines": [], "width_scale": width_scale, "auto": {"material": M, "per_m2": per_m2,
              "length": length, "brushes": list(brushes)}}, opacity, mask={"material": M})]


GRASS = {**ROCK, "wear": "#7f9428"}
KINDS = {
    "std_rock": ("Chuẩn · bề mặt đá", "Đá stylized: mảng cọ phẳng, khối theo AO, viền sáng mảnh.", ROCK, kind(
        grain=[G("07 vân chất liệu: mảng cọ đá", "std_strokes", "color", 1.0, "soft_light", size=.13, amount=.10, fine=.35, flat=.30)], cover=cracks(14, .24))),
    "std_rock_grass": ("Chuẩn · đá và cỏ", "Cùng bộ đá, thêm lớp phủ cỏ trên mặt hướng lên, rủ qua mép.", GRASS, kind(
        grain=[G("07 vân chất liệu: mảng cọ đá", "std_strokes", "color", 1.0, "soft_light", size=.13, amount=.10, fine=.35, flat=.30)], cover=cracks(14, .24) + cover())),
    "std_wall": ("Chuẩn · tường đá xây", "Mỗi viên một sắc độ, khối theo map height, mạch vữa chìm.", WALL, kind(
        form={"source": "both", "dark": .85, "dark_levels": [.18, .80], "light": .30, "light_levels": [.35, .85], "radius": .05, "down": .45, "up": .35},
        part={"value": .26, "warm": .05}, part_grad={"amount": .12}, rust=(.22, "shadow", 2.0),
        dark={"relief": .8, "width": .006}, light={"width": .005, "opacity": .80, "threshold": .40},
        grain=[G("07 vân chất liệu: mảng cọ đá", "std_strokes", "color", 1.0, "soft_light", size=.075, amount=.13, fine=.45)], cover=cracks(6, .13, brushes=("nut_toc", "khia_mep")))),
    "std_roof_tile": ("Chuẩn · mái ngói", "Mỗi viên ngói một sắc độ, tối dưới hàng trên, sáng dần về mũi ngói.", ROOF, kind(
        grad={"foot": .22, "top": .10}, form={"source": "both", "dark": .80, "dark_levels": [.22, .85], "light": .20, "light_levels": [.4, .9], "radius": .04, "down": .4, "up": .25},
        part={"value": .30, "warm": .07}, part_grad={"amount": 0.0}, rust=(.18, "shadow", 1.4),
        dark={"relief": .6, "width": .0045}, light={"width": .0045, "opacity": .75, "up": .1, "threshold": .40},
        grain=[G("07 vân chất liệu: men ngói", "std_glaze", "color", 1.0, "soft_light", streaks=.035, streak_width=.030, amount=.20)])),
    "std_wood": ("Chuẩn · gỗ giả vân", "Vân gỗ vẽ giả theo chiều dài từng tấm ván, vòng qua mắt gỗ.", WOOD, kind(
        grad={"foot": .28, "top": .10}, form={"source": "ao", "dark": .75, "dark_levels": [.12, .75], "light": .20, "light_levels": [.85, 1.0], "radius": .05, "down": .35, "up": .30},
        part={"value": .24, "warm": .06}, part_grad={"amount": .05}, rust=(.16, "shadow", 1.6),
        dark={"relief": 0.0, "width": .0045}, light={"width": .0042, "opacity": .75, "threshold": .40},
        grain=[G("07 vân chất liệu: vân gỗ giả", "std_grain", "color", 1.0, "soft_light")])),
}

if __name__ == "__main__":
    for n, (label, desc, pal, k) in KINDS.items():
        d = OUT / n; d.mkdir(parents=True, exist_ok=True)
        e = {"schema_version": 1, "kind": "smart_material", "name": n, "label": label, "description": desc, "source": "builtin",
             "saved_from": {"project": "standard library", "set": "main", "mesh_size": None}, "slots": [{"name": M, "palette": pal, "pattern": None}],
             "layers": stack(k), "style": None, "look": None, "dropped": []}
        (d / "smart.json").write_text(json.dumps(e, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(n, len(e["layers"]))
