"""Game shader settings for one project, kept in shader.json at the project root.

Two light modes:
- baked (default): light and shade are painted into the albedo, so the shader only adds what painting
  can't know: shadows cast by other objects, and an outline around the silhouette that follows the camera.
- cel: the texture keeps the painted colour without the form light layer (cavity, edge light, ink and
  so on stay painted), and the shader splits it into 2 or 3 light steps from the real light direction,
  using each material's palette shadow and light colours. Cast shadows fall into the shadow step.

The game light is neutral unless the game says otherwise (LIGHT RESPONSE in the Unity shader, setGameLight in
hp_material.js); review pictures from Blender are always under neutral light, where the painted colour is exact.

The same settings drive the three.js material (web/hp_material.js), the Unity URP shader
(export unity) and the Blender stand-in used for review pictures.
"""
from __future__ import annotations

import json
import re

from .project import HPError

FILE = "shader.json"

SETTINGS = {
    "shadow_tint": ("#6a5878", "colour that cast shadows multiply towards (cool mauve reads well on warm paint)"),
    "shadow_strength": (0.55, "0 no cast shadows, 1 full shadow tint"),
    "shadow_softness": (0.35, "edge softness of cast shadows, 0 hard to 1 very soft"),
    "outline_color": (None, "silhouette outline colour; empty = the ink colour of the first material"),
    "outline_width_px": (2.0, "outline width in screen pixels at 1080p, same at any distance"),
    "outline_opacity": (1.0, "0 hides the silhouette outline"),
    "outline_jitter": (0.0, "hand-drawn outline: 0 even width, 1 strong thick-thin changes along the line"),
    "outline_jitter_scale": (0.3, "length in metres of one thick-thin swell along the outline"),
    "light_mode": ("baked", "baked = light and shade painted in the texture; cel = the shader splits light into steps that follow the game light"),
    "cel_bands": (None, "cel mode: 2 or 3 light steps; empty = from the form light layer (3 if it is smooth)"),
    "cel_softness": (None, "cel mode: edge softness between steps, 0 hard to 1 soft; empty = from the form light layer"),
    "cel_wrap": (None, "cel mode: how far light wraps round to the dark side, 0 to 1; empty = from the form light layer"),
    "cel_shadow_mix": (0.0, "cel mode: 0 shadow step uses the palette shadow colour, 1 uses shadow_tint"),
    "exposure": (1.0, "multiplies the painted colour; keep 1 so the game matches the texture"),
    "ambient_tint": ("#ffffff", "multiplies everything; use for time of day"),
}


def defaults(p=None) -> dict:
    d = {k: v[0] for k, v in SETTINGS.items()}
    if p is not None and d["outline_color"] is None:
        d["outline_color"] = _first_ink(p)
    return d


def _first_ink(p) -> str:
    try:
        from .stack import Stack

        for s in p.set_names():
            st = Stack(p, s)
            if st.data:
                pal = st.data.get("palettes") or {}
                for m in st.materials():
                    if pal.get(m, {}).get("ink"):
                        return pal[m]["ink"]
    except Exception:  # noqa: BLE001 - a missing stack just means the default ink
        pass
    return "#2b1a10"


def get(p) -> dict:
    f = p.root / FILE
    saved = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    out = defaults(p)
    out.update({k: v for k, v in saved.items() if k in SETTINGS and v is not None})
    return out


LIGHT_MODES = ("baked", "cel")


def _coerce(key, val):
    want = SETTINGS[key][0]
    if key == "light_mode":
        v = val.strip().lower()
        if v not in LIGHT_MODES:
            raise HPError("bad_value", "light_mode must be baked or cel")
        return v
    if key in ("cel_bands", "cel_softness", "cel_wrap") and val.strip().lower() in ("", "none", "auto", "default"):
        return None
    if key == "cel_bands":
        if val.strip() not in ("2", "3"):
            raise HPError("bad_value", "cel_bands must be 2 or 3 (or auto)")
        return int(val)
    if key.endswith(("_tint", "_color")):
        if val in ("", "none", "default"):
            return None
        if not re.fullmatch(r"#?[0-9a-fA-F]{6}", val):
            raise HPError("bad_value", f"{key} needs a colour like #6a5878")
        return "#" + val.lstrip("#").lower()
    try:
        x = float(val)
    except ValueError:
        raise HPError("bad_value", f"{key} needs a number") from None
    lim = {"outline_width_px": (0, 12), "exposure": (0.2, 3), "outline_jitter_scale": (0.02, 5)}.get(key, (0, 1))
    if not lim[0] <= x <= lim[1]:
        raise HPError("bad_value", f"{key} must be between {lim[0]} and {lim[1]}")
    return x if not isinstance(want, int) or isinstance(want, bool) else int(x)


def set_values(p, items: list[str]) -> tuple[dict, dict]:
    """Apply key=value items. Returns (changes, current settings)."""
    p.require_draft()
    kv = {}
    for item in items:
        if "=" not in item:
            raise HPError("bad_args", f"write settings as name=value, got '{item}'")
        k, v = (x.strip() for x in item.split("=", 1))
        if k not in SETTINGS:
            raise HPError("unknown_param", f"no shader setting '{k}'", known=list(SETTINGS))
        kv[k] = _coerce(k, v)
    f = p.root / FILE
    saved = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    saved.update(kv)
    saved = {k: v for k, v in saved.items() if v is not None}
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
    tmp.replace(f)
    return kv, get(p)


def help_table() -> dict:
    return {k: v[1] for k, v in SETTINGS.items()}


# ------------------------------------------------------------------ cel mode data
DEFAULT_FORM = {"shadow_amount": 0.85, "light_amount": 0.7, "wrap": 0.35, "bands": 0, "band_softness": 0.35}


def cel_raw(stack_data: dict, materials: list, knobs: dict | None) -> dict:
    """Per material: palette base/shadow/light (sRGB 0..1, after the warmth knob, as the form light layer
    uses them) and the form light layer's amounts, wrap, steps and softness. Plain numbers, so the same
    resolve maths can run in Python, three.js and Unity."""
    from .stack import parse_hex
    from .style import effective_params, warmth_tint

    form = next((l for l in stack_data.get("layers", []) if l.get("type") == "form_light" and l.get("enabled", True)), None)
    fp = dict(DEFAULT_FORM)
    if form is not None:
        fp.update({k: v for k, v in effective_params(form, knobs).items() if k in DEFAULT_FORM})
    bands = int(fp.get("bands") or 0)
    raw_bands = bands if bands in (2, 3) else 3
    soft = float(fp.get("band_softness", 0.35)) if bands >= 2 else 0.12
    ws = warmth_tint(knobs, 0.12) if knobs else [1, 1, 1]
    wl = warmth_tint(knobs, 0.06) if knobs else [1, 1, 1]
    out = {}
    pal = stack_data.get("palettes", {})
    for m in materials:
        pm = pal.get(m, {})
        base = list(parse_hex(pm.get("base", "#a8a8a8")))
        shadow = [min(1.0, max(0.0, c * t)) for c, t in zip(parse_hex(pm.get("shadow", "#6a6a6a")), ws)]
        light = [min(1.0, max(0.0, c * t)) for c, t in zip(parse_hex(pm.get("light", "#d8d8d8")), wl)]
        out[m] = {"base": [round(x, 5) for x in base], "shadow": [round(x, 5) for x in shadow],
                  "light": [round(x, 5) for x in light],
                  "shadow_amount": round(float(fp["shadow_amount"]), 4), "light_amount": round(float(fp["light_amount"]), 4),
                  "wrap": round(float(fp["wrap"]), 4), "bands": raw_bands, "softness": round(soft, 4)}
    return out


def cel_resolve(raw: dict, settings: dict) -> dict:
    """What the shader needs for one material: steps, softness, wrap, shadow/light ratios to the base
    colour (sRGB) and the two amounts. Mirrors resolveCel in hp_material.js."""
    from .stack import parse_hex

    def pick(key, rk):
        v = settings.get(key)
        return raw[rk] if v is None else v

    mix = float(settings.get("cel_shadow_mix", 0.0) or 0.0)
    tint = parse_hex(settings.get("shadow_tint") or "#6a5878")
    base = [max(c, 0.02) for c in raw["base"]]
    shadow = [s + (t - s) * mix for s, t in zip(raw["shadow"], tint)]
    return {"bands": int(pick("cel_bands", "bands")), "softness": float(pick("cel_softness", "softness")),
            "wrap": float(pick("cel_wrap", "wrap")),
            "shadow_ratio": [round(s / b, 5) for s, b in zip(shadow, base)],
            "light_ratio": [round(l / b, 5) for l, b in zip(raw["light"], base)],
            "shadow_amount": raw["shadow_amount"], "light_amount": raw["light_amount"]}


def cel_materials(p) -> dict:
    """{material: raw cel data} over every set of the project."""
    from . import style
    from .looks import display_stack
    from .stack import Stack

    knobs = style.get(p)["knobs"]
    out = {}
    for name in p.set_names():
        st = Stack(p, name)
        if st.data:
            data, kn = display_stack(p, st.data, knobs)
            out.update(cel_raw(data, st.materials(), kn))
    return out


def cel_ratio_srgb(s, r):
    """Brightness ratio to the flat colour for light amount s (0 dark .. 1 lit), sRGB, numpy arrays.
    s: (...,), r: resolved data with arrays shaped (...,3) or plain lists."""
    import numpy as np

    sr = np.asarray(r["shadow_ratio"], np.float32)
    lr = np.asarray(r["light_ratio"], np.float32)
    sa = np.asarray(r["shadow_amount"], np.float32)
    la = np.asarray(r["light_amount"], np.float32)
    s = s[..., None]
    dark_t = _smooth(0.0, 0.5, s)
    lit_t = _smooth(0.5, 1.0, s)
    if sa.ndim:
        sa = sa[..., None]
        la = la[..., None]
    dark = sr + (1 - sr) * (1 - sa * (1 - dark_t))
    lit = 1 + (lr - 1) * lit_t * la
    return np.where(s < 0.5, dark, lit)


def cel_steps(s, bands, soft):
    """Quantise 0..1 light into steps; same as the form light layer and the game shaders."""
    import numpy as np

    k = np.maximum(np.asarray(bands, np.float32), 2.0)
    soft = np.asarray(soft, np.float32)
    f = s * (k - 1)
    i = np.floor(f)
    fr = f - i
    return np.clip((i + _smooth(0.5 - soft / 2, 0.5 + soft / 2, fr)) / (k - 1), 0, 1)


def _smooth(e0, e1, x):
    import numpy as np

    t = np.clip((x - e0) / np.maximum(e1 - e0, 1e-6), 0, 1)
    return t * t * (3 - 2 * t)
