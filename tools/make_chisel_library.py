"""Writes the smart material chisel_rock: chiselled, hand-painted rock after F's picture of 01/01/2027 (std_rock is a
different material and stays as it is)."""
import json

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from make_std_library import G, L, OUT  # noqa: E402

from handpaint.chisel import GENS  # noqa: E402

PALETTE = {"base": "#bd9973", "light": "#dabc92", "shadow": "#7d624b", "cavity": "#7d6450", "ink": "#473424", "edge": "#e6cda6",
           "wear": "#7e6f67"}
SIDES = {"light": "mixed"}


def layers(light=SIDES):
    return [
        L("01 nền, mặt hướng sáng", "base_palette", {"role": "base"}),
        G("02a mặt nghiêng khỏi sáng", "chisel_light", "mask", role="shadow", part="half", **light),
        G("02b mặt khuất sáng", "chisel_light", "mask", role="cavity", part="shade", **light),
        G("02c ánh tím mặt khuất", "chisel_light", "mask", .5, role="wear", part="rim", **light),
        G("02d mặt trên", "chisel_light", "mask", role="light", part="top", **light),
        L("03 chân đậm dần", "tone", {"source": {"bake": "height", "invert": True, "levels": [0, 1]}, "levels": [.30, 1],
                                     "amount": -.12, "tint_role": "shadow", "tint": .2}),
        G("04 mảng đẽo", "chisel_facets", "light", show="tone", **light),
        G("05 nét cọ dọc mặt", "chisel_strokes", "light"),
        L("06 loang màu nhẹ", "tone", {"source": {"alpha": "paint_patches", "tile": .9, "filter": [{"warp": .02, "scale": .12}]},
                                       "levels": [.1, .9], "amount": -.07, "tint_role": "shadow", "tint": .2}),
        G("07 vết nứt chia mảng", "chisel_facets", "light", show="cracks", **light),
        G("07b vết nứt lớn (tuỳ chọn)", "chisel_stamp", "light", enabled=False),
        G("07c mảng nứt phóng lớn, nhẹ (tuỳ chọn)", "chisel_stamp", "light", enabled=False, picture="stamp_slab_01", count=3, size=1.15,
          fit=False, amount=.30, turn=8.0),
        G("08 khối tối trong hốc", "std_form", "mask", .52, role="ink", side="dark", source="ao", levels=[.05, .50], radius=.03),
        G("09a rãnh: bóng mềm", "chisel_grooves", "mask", .65, role="ink", part="shadow", **light),
        G("09b rãnh: mép sáng", "chisel_grooves", "mask", .55, role="edge", from_below=.5, below_gain=1.35, part="lip", **light),
        G("09c rãnh: nét mực", "chisel_grooves", "mask", .92, role="ink", part="ink", **light),
        # the look F chose on 01/01/2027 (variant A)
        G("10a mảng sáng lớn ở góc đá", "chisel_patches", "mask", 1.0, role="edge", from_below=.6, below_gain=1.25, **light),
        # the other look, both on and 10a off: the patch is the stone itself, lighter and peach, as measured on the projected picture ...
        G("10a2 mảng sáng ngả cam (tuỳ chọn, thay cho 10a)", "chisel_patches_warm", "light", enabled=False, **light),
        # ... and tops and lit sides go a step darker round it; faces in shade stay as they are
        {**L("10a3 nền đá dịu quanh mảng sáng (tuỳ chọn, đi cùng 10a2)", "tone", {
            "source": {"op": "multiply", "inputs": [
                {"layer": "10a2 mảng sáng ngả cam (tuỳ chọn, thay cho 10a)", "read": "grey", "invert": True, "levels": [.502, .540]},
                {"layer": "02b mặt khuất sáng", "invert": True}]},
            "levels": [0, 1], "amount": -.11}), "enabled": False},
        G("10 cạnh sáng rộng hẹp, mẻ góc (tuỳ chọn)", "chisel_edges", "mask", .8, role="edge", from_below=.35, below_gain=1.4,
          enabled=False, **light),
        # the highlight approved on 24/12/2026, kept to the edges between painted faces: layer 10 is off but serves as the map
        {**G("10b viền sáng", "std_line", "mask", .75, role="edge", from_below=.45, below_gain=1.45, side="light", width=.0038,
             glow=.18, threshold=.62, **{"break": .35}, up_bias=.35),
         "mask": {"layer": "10 cạnh sáng rộng hẹp, mẻ góc (tuỳ chọn)", "filter": [{"blur": .007}], "levels": [.02, .20]}},
        G("10c dải cạnh mẻ (tuỳ chọn)", "chisel_strip", "light", enabled=False, **light),
        L("11 hạt màu nhẹ", "tone", {"source": {"alpha": "grain_cloudy", "tile": .55}, "levels": [0, 1], "amount": -.05,
                                     "tint_role": "shadow", "tint": 0}),
    ]


def spelled_out(ls):
    """Every number of the chisel_* recipes is written down: the editor shows them, and a later default changes nothing."""
    for l in ls:
        r = l["params"].get("recipe") or {}
        if r.get("gen") in GENS:
            l["params"]["recipe"] = {**{k: v for k, v in GENS[r["gen"]][1].items() if k != "size_scale"}, **r}
    return ls


if __name__ == "__main__":
    e = {"schema_version": 1, "kind": "smart_material", "name": "chisel_rock", "label": "Đá đẽo vẽ tay",
         "description": "Đá đẽo phẳng kiểu vẽ tay: mỗi mặt một độ sáng, nét cọ dọc mặt, mảng đẽo có vết nứt, rãnh ba phần. Ở các lớp chisel_*, "
                        "light = mixed là một hướng đèn xoay theo quanh khối nên mặt sau cùng sắc độ với mặt trước, one là một hướng đèn cố định, view4 là bốn phía như nhau. Lớp 07b (vết nứt lớn) và 07c (mảng nứt phóng lớn, nhẹ) tắt sẵn. Lớp 10a2 và 10a3 (mảng sáng ngả cam và nền đá dịu quanh nó, thay cho 10a), 10 (cạnh sáng rộng hẹp, mẻ góc) và 10c (dải cạnh mẻ, bốn mức) tắt sẵn.",
         "source": "builtin", "saved_from": {"project": "chisel library", "set": "main", "mesh_size": [1.35, 1.05, 1.2]},
         "slots": [{"name": "main", "palette": PALETTE, "pattern": None}], "layers": spelled_out(layers()), "style": None, "look": None,
         "dropped": []}
    d = OUT / "chisel_rock"
    d.mkdir(parents=True, exist_ok=True)
    (d / "smart.json").write_text(json.dumps(e, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("chisel_rock", len(e["layers"]))
