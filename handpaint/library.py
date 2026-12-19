"""Material Library: palettes, joint patterns and layer settings shared between projects.

Each entry is one JSON file in <lib>/materials/<name>.json:
{
  "schema_version": 1, "name": "stone", "group": "stone", "label": "Đá",
  "description": "...", "source": "builtin" | "saved",
  "palette": {"base": "#..", "light": .., "shadow": .., "edge": .., "cavity": .., "ink": .., "wear": ..},
  "pattern": {"type": "ashlar", ...pattern params},
  "layer_params": {"<layer type>" or "<layer type>@<layer name>": {param: value, "enabled": false}}
}
Applying an entry to one material of a texture set writes its palette, its joint pattern, and
per-material layer settings (layer.material_params[material]); other materials keep theirs.
The library folder is HP_LIB if set, else /mnt/project-files/handpaint-lib where that exists, else
library/ next to the tool.
"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path

from .project import HPError, now

LIB_VERSION = 1
GROUPS = ["stone", "brick", "wood", "roof_tile", "cloth", "metal", "foliage"]
ROLES = ["base", "light", "shadow", "edge", "cavity", "ink", "wear"]

BUILTINS = {
    "stone": {
        "group": "stone", "label": "Đá",
        "description": "Sa thạch ấm xếp hàng, mặt trên lát đá; viền nâu, mòn sáng ở cạnh.",
        "palette": {"base": "#c8a173", "light": "#ead2a2", "shadow": "#8a6448", "edge": "#f4e4bf",
                    "cavity": "#5b3c2b", "ink": "#3a2216", "wear": "#a88460"},
        "pattern": {"type": "ashlar", "row_h": 0.22, "brick_len": 0.42, "jitter": 0.35,
                    "caps": "flagstone", "warp": 0.025, "seed": 1},
        "layer_params": {},
    },
    "brick": {
        "group": "brick", "label": "Gạch",
        "description": "Gạch nung đỏ cam xếp so le, mạch đều, màu từng viên lệch nhẹ.",
        "palette": {"base": "#b5654a", "light": "#d98b66", "shadow": "#7a3c2e", "edge": "#e8a97f",
                    "cavity": "#4a2219", "ink": "#3a1a12", "wear": "#c98a6a"},
        "pattern": {"type": "bricks", "row_h": 0.09, "brick_len": 0.24, "jitter": 0.06,
                    "warp": 0.008, "seed": 1},
        "layer_params": {
            "region_fill": {"hue_var": 0.02, "value_var": 0.14, "sat_var": 0.12},
            "lineart@ink pattern": {"pattern_width_px": 2.4},
            "wear": {"threshold": 0.66, "joint": 0.3},
        },
    },
    "wood": {
        "group": "wood", "label": "Gỗ",
        "description": "Ván gỗ nâu ấm chạy dài, vân gỗ là vệt cọ kéo dọc ván, cạnh sáng mảnh.",
        "palette": {"base": "#9a6a44", "light": "#c08a5a", "shadow": "#5e3d27", "edge": "#d6a874",
                    "cavity": "#3b2418", "ink": "#2e1a10", "wear": "#b58a62"},
        "pattern": {"type": "planks", "row_h": 0.14, "brick_len": 1.1, "jitter": 0.6,
                    "warp": 0.0, "seed": 1},
        "layer_params": {
            "region_fill": {"hue_var": 0.015, "value_var": 0.12, "sat_var": 0.08},
            "brush_breakup": {"amount": 0.16, "length": 14.0, "scale": 0.02, "dab": 0.12},
            "color_variation": {"value_amount": 0.05},
            "edge_highlight": {"threshold": 0.3},
            "wear": {"threshold": 0.7, "joint": 0.4},
        },
    },
    "roof_tile": {
        "group": "roof_tile", "label": "Ngói",
        "description": "Ngói đất nung xếp hàng so le, mép dưới mỗi viên cong phủ lên hàng dưới, bóng đậm dưới mép.",
        "palette": {"base": "#8e4a34", "light": "#b8694a", "shadow": "#552a1f", "edge": "#d68a64",
                    "cavity": "#2f1510", "ink": "#2a120c", "wear": "#a66e55"},
        "pattern": {"type": "shingles", "row_h": 0.11, "brick_len": 0.15, "jitter": 0.05,
                    "warp": 0.012, "seed": 1, "round": 0.5},
        "layer_params": {
            "region_fill": {"hue_var": 0.025, "value_var": 0.16, "sat_var": 0.15},
            "contact_shadow": {"joint_weight": 0.75, "joint_px": 10.0},
            "form_light": {"bands": 3, "band_softness": 0.3},
            "lineart@ink pattern": {"pattern_width_px": 2.8},
        },
    },
    "cloth": {
        "group": "cloth", "label": "Vải",
        "description": "Vải đỏ bạc màu, không có mạch, nếp gấp là vệt cọ dọc, mép không mòn.",
        "palette": {"base": "#a8473d", "light": "#c9675a", "shadow": "#6e2c27", "edge": "#dc8a7c",
                    "cavity": "#43201c", "ink": "#351814", "wear": "#b9837a"},
        "pattern": {"type": "none"},
        "layer_params": {
            "color_variation": {"value_amount": 0.1, "scale": 0.3},
            "brush_breakup": {"direction": "vertical", "amount": 0.08, "length": 8.0},
            "edge_highlight": {"threshold": 0.4, "softness": 0.4},
            "cavity": {"ao_weight": 1.0, "curv_weight": 0.4},
            "wear": {"amount": 0.3},
        },
    },
    "metal": {
        "group": "metal", "label": "Kim loại",
        "description": "Sắt sẫm chia tấm vuông, cạnh sáng gắt, sáng tối chia bậc, gỉ nâu đọng ở khe, mối nối và phần dưới, chảy vệt xuống.",
        "palette": {"base": "#6b6660", "light": "#9a948a", "shadow": "#3e3a36", "edge": "#d8cfbf",
                    "cavity": "#24211e", "ink": "#1b1916", "wear": "#9a6a46"},
        "pattern": {"type": "panels", "row_h": 0.45, "brick_len": 0.45, "jitter": 0.0,
                    "warp": 0.0, "seed": 1},
        "layer_params": {
            "region_fill": {"value_var": 0.05, "hue_var": 0.005},
            "form_light": {"bands": 3, "band_softness": 0.2},
            "edge_highlight": {"threshold": 0.12, "softness": 0.2},
            "wear": {"noise_scale": 0.03, "threshold": 0.66, "amount": 0.75, "edge": 0.1, "joint": 0.6,
                     "top_bias": 0.0, "cavity": 0.8, "bottom": 0.25, "drip": 0.9},
            "brush_breakup": {"amount": 0.03},
        },
    },
    "foliage": {
        "group": "foliage", "label": "Cây cỏ",
        "description": "Lá và cỏ xanh ấm chia thành từng búi, mực giữa các búi mảnh và đứt.",
        "palette": {"base": "#6f8a3c", "light": "#9fb455", "shadow": "#3f5a2a", "edge": "#c3cf78",
                    "cavity": "#26371b", "ink": "#1f2a14", "wear": "#8aa04a"},
        "pattern": {"type": "clumps", "cell": 0.2, "jitter": 0.95, "warp": 0.2, "seed": 1},
        "layer_params": {
            "region_fill": {"hue_var": 0.025, "value_var": 0.1, "toward": "light"},
            "form_light": {"wrap": 0.5},
            "edge_highlight": {"threshold": 0.3},
            "wear": {"enabled": False},
            "lineart@ink pattern": {"pattern_width_px": 1.3, "breakup": 0.7},
        },
    },
}


def lib_dir() -> Path:
    if os.environ.get("HP_LIB"):
        return Path(os.environ["HP_LIB"])
    shared = Path("/mnt/project-files/handpaint-lib")
    if shared.is_dir():
        return shared
    return Path(__file__).resolve().parent.parent / "library"   # next to the tool on a person's own computer


def _mat_dir() -> Path:
    return lib_dir() / "materials"


def _entry(name, d, source):
    e = {"schema_version": LIB_VERSION, "name": name, **copy.deepcopy(d), "source": source}
    return e


def ensure_builtins() -> list[str]:
    """Write the 7 starter materials into the library folder if they are missing."""
    md = _mat_dir()
    md.mkdir(parents=True, exist_ok=True)
    written = []
    for name, d in BUILTINS.items():
        f = md / f"{name}.json"
        if not f.exists():
            f.write_text(json.dumps(_entry(name, d, "builtin"), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            written.append(name)
    return written


def validate(e: dict):
    from .lineart import PATTERN_TYPES
    from .stack import LAYER_TYPES, parse_hex

    if not re.fullmatch(r"[a-z0-9_]{1,40}", e.get("name", "")):
        raise HPError("bad_name", "material names use a-z, 0-9 and _ (up to 40)")
    pal = e.get("palette") or {}
    miss = [r for r in ROLES if r not in pal]
    if miss:
        raise HPError("bad_material", f"palette is missing roles {miss}", roles=ROLES)
    for r in ROLES:
        parse_hex(pal[r])
    pt = (e.get("pattern") or {"type": "none"})
    if pt.get("type") not in PATTERN_TYPES:
        raise HPError("unknown_pattern", f"unknown pattern '{pt.get('type')}'", known=list(PATTERN_TYPES))
    allowed = set(PATTERN_TYPES[pt["type"]]) | {"type"}
    bad = [k for k in pt if k not in allowed]
    if bad:
        raise HPError("unknown_param", f"pattern {pt['type']} has no parameter(s) {bad}", known=sorted(allowed))
    for key, params in (e.get("layer_params") or {}).items():
        t = key.split("@", 1)[0]
        if t not in LAYER_TYPES:
            raise HPError("unknown_layer_type", f"layer_params key '{key}' names no layer type",
                          known=list(LAYER_TYPES))
        bad = [k for k in params if k != "enabled" and k not in LAYER_TYPES[t]]
        if bad:
            raise HPError("unknown_param", f"{t} has no parameter(s) {bad}", known=list(LAYER_TYPES[t]))


def load(name: str) -> dict:
    ensure_builtins()
    f = _mat_dir() / f"{name}.json"
    if not f.exists():
        raise HPError("unknown_material", f"no material '{name}' in the library",
                      known=[m["name"] for m in list_all()], library=str(lib_dir()))
    e = json.loads(f.read_text(encoding="utf-8"))
    validate(e)
    return e


def list_all(group: str | None = None) -> list[dict]:
    ensure_builtins()
    out = []
    for f in sorted(_mat_dir().glob("*.json")):
        try:
            e = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            out.append({"name": f.stem, "error": "not valid JSON"})
            continue
        if group and e.get("group") != group:
            continue
        out.append({"name": e.get("name", f.stem), "group": e.get("group"), "label": e.get("label"),
                    "source": e.get("source"), "pattern": (e.get("pattern") or {}).get("type"),
                    "description": e.get("description", ""), "palette": e.get("palette")})
    return out


def _matches(key: str, layer: dict) -> bool:
    t, _, nm = key.partition("@")
    return layer["type"] == t and (not nm or layer["name"] == nm)


def apply(project, set_name: str, name: str, targets: list[str]) -> dict:
    """Apply library entry `name` to materials `targets` of one texture set (one undo step)."""
    from .lineart import PATTERN_TYPES, LineArt
    from .stack import Stack

    e = load(name)
    project.require_draft()
    st = Stack(project, set_name)
    st.ensure()
    mats = st.materials()
    bad = [m for m in targets if m not in mats]
    if bad:
        raise HPError("unknown_material", f"set '{set_name}' has no material(s) {bad}", known=mats)
    prev = copy.deepcopy(st.data)
    touched = {}
    for m in targets:
        st.data["palettes"][m] = {r: e["palette"][r].lower() for r in ROLES}
        hits = []
        for layer in st.data["layers"]:
            mp = layer.get("material_params") or {}
            mp.pop(m, None)                      # forget the previous library material's settings
            for key, params in (e.get("layer_params") or {}).items():
                if _matches(key, layer):
                    mp[m] = {**mp.get(m, {}), **copy.deepcopy(params)}
                    hits.append(layer["id"])
            if mp:
                layer["material_params"] = mp
            else:
                layer.pop("material_params", None)
        st.data.setdefault("applied", {})[m] = {"material": name, "time": now()}
        touched[m] = sorted(set(hits))
    for layer in st.data["layers"]:
        st._check_layer(layer)
    # joint pattern lives with the line art
    la = LineArt(project, set_name)
    pattern_note = None
    patterns_before = {}
    pt = e.get("pattern") or {"type": "none"}
    if la.regions is None:
        pattern_note = "no line art yet: run hp lineart generate, then hp material apply again for the joints"
    else:
        for m in targets:
            if m in la.regions["patterns"]:
                patterns_before[m] = la.regions["patterns"][m]
            la.regions["patterns"][m] = {"type": pt["type"], **PATTERN_TYPES[pt["type"]],
                                         **{k: v for k, v in pt.items() if k != "type"}}
        la.save_regions()
    st._save(f"material apply {name} -> {','.join(targets)}", prev,
             extra={"patterns_before": patterns_before} if patterns_before else None)
    out = {"ok": True, "set": set_name, "material": name, "applied_to": targets,
           "layers_with_material_settings": touched, "pattern": pt["type"]}
    if pattern_note:
        out["note"] = pattern_note
    return out


def save_from(project, set_name: str, material: str, as_name: str, group: str | None = None,
              label: str | None = None, description: str | None = None, force: bool = False) -> dict:
    """Store one material of a texture set as a library entry (palette, joints, its layer settings)."""
    from .lineart import LineArt
    from .stack import Stack

    st = Stack(project, set_name)
    st.ensure()
    if material not in st.data["palettes"]:
        raise HPError("unknown_material", f"no material '{material}'", known=list(st.data["palettes"]))
    ensure_builtins()
    f = _mat_dir() / f"{as_name}.json"
    if f.exists() and not force:
        old = json.loads(f.read_text(encoding="utf-8"))
        raise HPError("exists", f"library already has '{as_name}' ({old.get('source')}); pass --force to replace it")
    applied = (st.data.get("applied") or {}).get(material, {})
    base = {}
    if applied.get("material"):
        try:
            base = load(applied["material"])
        except HPError:
            base = {}
    la = LineArt(project, set_name)
    pattern = {"type": "none"}
    if la.regions is not None and material in la.regions["patterns"]:
        pattern = dict(la.regions["patterns"][material])
    layer_params = {}
    by_type = {}
    for layer in st.data["layers"]:
        by_type.setdefault(layer["type"], []).append(layer)
    from .stack import LAYER_TYPES

    for layer in st.data["layers"]:
        if layer["type"] == "paint":
            continue                     # strokes belong to this mesh, not to the material
        defaults = LAYER_TYPES[layer["type"]]
        # what this material looks like: layer settings changed from the defaults, then its own
        diff = {k: copy.deepcopy(v) for k, v in layer["params"].items()
                if k not in ("sources", "strokes") and defaults.get(k) != v}
        if not layer.get("enabled", True):
            diff["enabled"] = False
        over = {**diff, **copy.deepcopy((layer.get("material_params") or {}).get(material) or {})}
        if not over:
            continue
        key = layer["type"] if len(by_type[layer["type"]]) == 1 else f"{layer['type']}@{layer['name']}"
        layer_params[key] = over
    e = {"schema_version": LIB_VERSION, "name": as_name,
         "group": group or base.get("group") or "stone",
         "label": label or as_name.replace("_", " "),
         "description": description or f"Lưu từ {project.data.get('name')} / {set_name} / {material}",
         "source": "saved", "saved_from": {"project": project.data.get("name"), "set": set_name,
                                           "material": material, "state": project.data.get("state"),
                                           "based_on": applied.get("material"), "time": now()},
         "palette": {r: st.data["palettes"][material][r] for r in ROLES},
         "pattern": pattern, "layer_params": layer_params}
    if e["group"] not in GROUPS:
        raise HPError("unknown_group", f"unknown group '{e['group']}'", known=GROUPS)
    validate(e)
    f.write_text(json.dumps(e, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"ok": True, "saved": as_name, "file": str(f), "group": e["group"],
            "layer_settings": sorted(layer_params), "pattern": pattern["type"]}
