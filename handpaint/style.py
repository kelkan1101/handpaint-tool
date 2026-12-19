"""Style knobs (Artistic Generator): five global 0..1 knobs that scale generator parameters.

0.5 on every knob leaves the layer parameters exactly as written in the stack.
Presets live in <tool>/styles/<name>.json so many assets can share one look; a
project keeps its own copy of the knobs in project.json under "style".
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from .project import HPError

KNOBS = {
    "light_dark": "strength of light and shadow",
    "edge_emphasis": "edge highlights and ink width",
    "cleanliness": "1 = clean, little wear and colour shift; 0 = dirty and worn",
    "detail_density": "smaller stones and finer noise",
    "warmth": "warm (1) or cool (0) light and shadow",
}
DEFAULT_KNOBS = {k: 0.5 for k in KNOBS}
STYLES_DIR = Path(__file__).resolve().parent.parent / "styles"

# layer type -> param -> list of (knob, factor). Effective value = v * (1 + factor * (knob - 0.5) * 2),
# so factor 0.5 means x0.5 at knob 0 and x1.5 at knob 1. Negative factors work the other way.
# Params given as [lo, hi] lists or with "add:" use an additive form: v + factor * (knob - 0.5) * 2.
KNOB_MAP = {
    "form_light": {"shadow_amount": [("light_dark", 0.35)], "light_amount": [("light_dark", 0.45)],
                   "height_dark": [("light_dark", 0.6)]},
    "contact_shadow": {"strength": [("light_dark", 0.5)]},
    "slope_blur": {"amount": [("cleanliness", -0.8)]},
    "final_pass": {"noise_amount": [("cleanliness", -0.6)]},
    "color_light": {"shadow_amount": [("light_dark", 0.35)], "light_amount": [("light_dark", 0.45)],
                    "line_width_px": [("edge_emphasis", 0.45)], "line_jitter": [("cleanliness", -0.5)]},
    "cavity": {"ao_weight": [("light_dark", 0.35)], "curv_weight": [("edge_emphasis", 0.3)],
               "breakup": [("cleanliness", -0.8)]},
    "edge_highlight": {"threshold": [("edge_emphasis", -0.35)], "softness": [("edge_emphasis", 0.25)],
                       "breakup": [("cleanliness", -0.8)]},
    "lineart": {"width_px": [("edge_emphasis", 0.45)], "pattern_width_px": [("edge_emphasis", 0.45)],
                "breakup": [("cleanliness", -0.9)], "wobble": [("cleanliness", -0.5)]},
    "region_fill": {"value_var": [("cleanliness", -0.6)], "sat_var": [("cleanliness", -0.5)]},
    "color_variation": {"value_amount": [("cleanliness", -0.8)], "sat_amount": [("cleanliness", -0.6)],
                        "scale": [("detail_density", -0.45)]},
    "wear": {"amount": [("cleanliness", -0.9)], "noise_scale": [("detail_density", -0.4)]},
    "brush_breakup": {"amount": [("cleanliness", -0.7)], "scale": [("detail_density", -0.4)]},
}
# pattern sizes (regions.json) scale with detail_density
PATTERN_KEYS = ("cell", "brick_len", "row_h")
PATTERN_FACTOR = -0.35


def knob_scale(knobs, name, factor):
    return 1.0 + factor * (float(knobs.get(name, 0.5)) - 0.5) * 2.0


def effective_params(layer, knobs):
    """Layer params after the style knobs. Returns a new dict."""
    p = copy.deepcopy(layer["params"])
    if not knobs:
        return p
    for param, rules in KNOB_MAP.get(layer["type"], {}).items():
        if param not in p or p[param] is None:
            continue
        s = 1.0
        for knob, f in rules:
            s *= knob_scale(knobs, knob, f)
        if isinstance(p[param], (int, float)) and not isinstance(p[param], bool):
            p[param] = float(p[param]) * max(s, 0.0)
    return p


def pattern_scale(knobs):
    return max(knob_scale(knobs or {}, "detail_density", PATTERN_FACTOR), 0.2)


def warmth_tint(knobs, amount=0.07):
    """RGB multipliers for the warmth knob (1,1,1 at 0.5)."""
    w = (float((knobs or {}).get("warmth", 0.5)) - 0.5) * 2
    return [1 + amount * w, 1 + amount * 0.25 * w, 1 - amount * w]


# ------------------------------------------------------------------ project / presets
def get(project):
    st = project.data.get("style") or {}
    knobs = dict(DEFAULT_KNOBS)
    knobs.update(st.get("knobs", {}))
    return {"preset": st.get("preset", "default"), "knobs": knobs}


def _check(knobs):
    bad = [k for k in knobs if k not in KNOBS]
    if bad:
        raise HPError("unknown_knob", f"no style knob(s) {bad}", known=list(KNOBS))
    for k, v in knobs.items():
        if not isinstance(v, (int, float)) or not 0 <= v <= 1:
            raise HPError("bad_value", f"knob {k} must be a number from 0 to 1")


def set_knobs(project, knobs: dict, preset: str | None = None):
    project.require_draft()
    cur = get(project)
    if preset:
        cur = {"preset": preset, "knobs": dict(DEFAULT_KNOBS, **load_preset(preset)["knobs"])}
    _check(knobs)
    cur["knobs"].update({k: float(v) for k, v in knobs.items()})
    project.data["style"] = cur
    project.save()
    return cur


def list_presets():
    STYLES_DIR.mkdir(exist_ok=True)
    return sorted(p.stem for p in STYLES_DIR.glob("*.json"))


def load_preset(name):
    f = STYLES_DIR / f"{name}.json"
    if not f.exists():
        if name == "default":
            return {"name": "default", "knobs": dict(DEFAULT_KNOBS)}
        raise HPError("unknown_preset", f"no style preset '{name}'", known=list_presets())
    return json.loads(f.read_text(encoding="utf-8"))


def save_preset(name, knobs, note=""):
    if not name.replace("_", "").replace("-", "").isalnum():
        raise HPError("bad_name", "preset names use letters, digits, - and _")
    _check(knobs)
    STYLES_DIR.mkdir(exist_ok=True)
    f = STYLES_DIR / f"{name}.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"name": name, "note": note, "knobs": knobs}, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, f)
    return str(f)
