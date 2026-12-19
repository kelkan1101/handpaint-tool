"""Looks: one-step art directions that set style knobs, layer settings, palette colours and the
game shader together. A look lives in <tool>/looks/<name>.json:

{
 "name": "anime_tuoi", "label": "...", "note": "...",
 "knobs": {"cleanliness": 0.9, ...},                        # style knobs (style.py)
 "layers": {"form_light": {"params": {...}, "opacity": 1, "enabled": true}, ...},
            # keys are layer types; "lineart_pattern" / "lineart_form" pick the two ink layers
 "palette": {"sat": 1.25, "value": 1.04, "shadow_hue": "#5e4f9a", "shadow_mix": 0.25,
             "ink_from_shadow": 0.35, "edge_white": 0.3, "wear_to_light": 0.6, ...},
 "shader": {"shadow_tint": "#7b6fa8", "outline_width_px": 1.4, ...}
}

Palette colours are always rebuilt from the colours the set had before its first look, so applying
looks one after another does not keep pushing saturation up. Editing a palette colour by hand makes
the edited palette the new starting point.
"""
from __future__ import annotations

import colorsys
import copy
import json
from pathlib import Path

from .project import HPError

LOOKS_DIR = Path(__file__).resolve().parent.parent / "looks"


def list_looks():
    out = []
    for f in sorted(LOOKS_DIR.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        out.append({"name": d.get("name", f.stem), "label": d.get("label", f.stem), "note": d.get("note", "")})
    return out


def load(name):
    f = LOOKS_DIR / f"{name}.json"
    if not f.exists():
        raise HPError("unknown_look", f"no look '{name}'", known=[x["name"] for x in list_looks()])
    return json.loads(f.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ colour helpers
def _rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def _hex(c):
    return "#" + "".join(f"{max(0, min(255, round(x * 255))):02x}" for x in c)


def _mix(a, b, t):
    return [x + (y - x) * t for x, y in zip(a, b)]


def _sv(c, sat=1.0, val=1.0):
    h, s, v = colorsys.rgb_to_hsv(*c)
    return list(colorsys.hsv_to_rgb(h, min(1, s * sat), min(1, v * val)))


def transform_palette(src: dict, P: dict) -> dict:
    """New palette from the source palette and the look's palette rules."""
    c = {k: _rgb(v) for k, v in src.items()}
    sat, val = P.get("sat", 1.0), P.get("value", 1.0)
    out = {k: _sv(v, sat, val) for k, v in c.items()}
    if "light_lift" in P:  # lit side: brighter, a touch warmer
        out["light"] = _mix(out["light"], _mix(out["light"], [1, 0.97, 0.88], 1), P["light_lift"])
    if P.get("shadow_hue"):  # shadow side leans to a cool hue instead of only getting darker
        t = P.get("shadow_mix", 0.25)
        hue = _rgb(P["shadow_hue"])
        lum = sum(out["shadow"]) / 3
        tinted = [h * lum / max(sum(hue) / 3, 1e-3) for h in hue]
        out["shadow"] = _sv(_mix(out["shadow"], tinted, t), P.get("shadow_sat", 1.0), P.get("shadow_value", 1.0))
        out["cavity"] = _mix(out["cavity"], out["shadow"], P.get("cavity_to_shadow", 0.3))
    if "ink_from_shadow" in P:  # coloured ink (darkened shadow colour) instead of near black
        dark = [x * P.get("ink_value", 0.55) for x in out["shadow"]]
        out["ink"] = _mix(out["ink"], dark, P["ink_from_shadow"])
    if "edge_white" in P:
        out["edge"] = _mix(out["edge"], [1, 0.98, 0.93], P["edge_white"])
    if "wear_to_light" in P:  # clean looks: wear reads as a lighter chip, not dirt
        out["wear"] = _mix(out["wear"], out["light"], P["wear_to_light"])
    return {k: _hex(v) for k, v in out.items()}


def _layer_key(layer):
    if layer["type"] == "lineart":
        return "lineart_pattern" if list(layer["params"].get("sources") or []) == ["pattern"] else "lineart_form"
    return layer["type"]


def apply(project, look_name: str, sets=None):
    """Apply a look to every set (or the given ones). Each set gets one history entry, so one undo
    per set takes the whole look back. Returns a summary."""
    from . import shader, style
    from .stack import LAYER_TYPES, Stack

    project.require_draft()
    L = load(look_name)
    sets = sets or project.set_names()
    style_before = copy.deepcopy(project.data.get("style"))
    shader_file = project.root / shader.FILE
    shader_before = shader_file.read_text(encoding="utf-8") if shader_file.exists() else None

    # project-wide parts first: knobs and shader
    knobs = dict(style.DEFAULT_KNOBS, **(L.get("knobs") or {}))
    style._check(knobs)
    project.data["style"] = {"preset": "look:" + look_name, "knobs": knobs}
    project.data["look"] = look_name
    project.save()
    if L.get("shader"):
        shader.set_values(project, [f"{k}={'' if v is None else v}" for k, v in L["shader"].items()])

    changed = {}
    for set_name in sets:
        st = Stack(project, set_name)
        if st.data is None:
            continue
        prev = copy.deepcopy(st.data)
        n = 0
        for layer in st.data["layers"]:
            spec = (L.get("layers") or {}).get(_layer_key(layer))
            if not spec:
                continue
            params = {k: v for k, v in (spec.get("params") or {}).items() if k in LAYER_TYPES[layer["type"]]}
            layer["params"].update(copy.deepcopy(params))
            for f in ("opacity", "enabled", "blend"):
                if f in spec:
                    layer[f] = spec[f]
            n += 1
        if L.get("palette"):
            meta = st.data.get("look") or {}
            cur = st.data["palettes"]
            src = meta.get("palettes_src") if meta.get("palettes_after") == cur else None
            src = copy.deepcopy(src or cur)
            st.data["palettes"] = {m: transform_palette(src.get(m, pal), L["palette"]) for m, pal in cur.items()}
            st.data["look"] = {"name": look_name, "palettes_src": src, "palettes_after": copy.deepcopy(st.data["palettes"])}
        else:
            st.data["look"] = {**(st.data.get("look") or {}), "name": look_name}
        extra = {"style_before": style_before or {}}
        if L.get("shader"):
            extra["files_before"] = {shader.FILE: shader_before}
        st._save(f"look {look_name}", prev, extra)
        changed[set_name] = n
    return {"look": look_name, "label": L.get("label", look_name), "layers_changed": changed,
            "knobs": knobs, "shader": shader.get(project)}
