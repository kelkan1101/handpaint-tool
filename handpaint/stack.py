"""Layer stack per texture set: sets/<set>/stack.json, with undo history.

stack.json
{
  "schema_version": 1,
  "palettes": {"<material>": {"base": "#c9a57a", "light": ..., "shadow": ..., "edge": ...,
                              "cavity": ..., "ink": ..., "wear": ...}},
  "layers": [ {"id": "L1", "name": "...", "type": "form_light", "enabled": true,
               "opacity": 1.0, "blend": "normal", "mask": null, "params": {...}}, ... ]
}
Layers are listed bottom first. A mask is a small node tree (see evaluate.mask_value).
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from .project import HPError, Project, now

STACK_VERSION = 1
ROLES = ["base", "light", "shadow", "edge", "cavity", "ink", "wear"]
BLENDS = ["normal", "multiply", "screen", "overlay", "soft_light", "add", "color"]

# Built-in starter palettes (warm desert stone, as in the reference pictures).
# hp material apply replaces them with a Material Library entry.
STARTER_PALETTES = {
    "stone_wall": {"base": "#c8a173", "light": "#ead2a2", "shadow": "#8a6448", "edge": "#f4e4bf",
                   "cavity": "#5b3c2b", "ink": "#3a2216", "wear": "#a88460"},
    "flagstone": {"base": "#b48e68", "light": "#d9bb8c", "shadow": "#7c5d45", "edge": "#ead4a8",
                  "cavity": "#4f3526", "ink": "#3a2216", "wear": "#9a7a58"},
    "default": {"base": "#a8a8a8", "light": "#d8d8d8", "shadow": "#6a6a6a", "edge": "#eeeeee",
                "cavity": "#404040", "ink": "#262626", "wear": "#909090"},
}

LAYER_TYPES = {
    "fill": {"color": None, "role": "base"},
    "base_palette": {"role": "base"},
    "form_light": {
        "light_dir": [-0.35, -0.75, 1.0],   # object space, Z up; from the camera's upper left in iso view
        "wrap": 0.35,          # how far light reaches round the form (0 hard, 1 very soft)
        "shadow_amount": 0.85,  # 0..1 how far into the shadow colour the dark side goes
        "light_amount": 0.7,    # 0..1 how far into the light colour the lit side goes
        "height_dark": 0.25,    # darken towards the bottom of the object (0 off)
        "bands": 0,             # 0 smooth, 2..6 painterly steps
        "band_softness": 0.35,
    },
    "cavity": {"role": "cavity", "ao_weight": 0.8, "curv_weight": 1.0,
               "levels": [0.1, 0.6], "gamma": 1.0, "breakup": 0.3, "breakup_scale": 0.05},
    "edge_highlight": {"role": "edge", "threshold": 0.22, "softness": 0.3, "up_bias": 0.8,
                       "gamma": 1.0, "breakup": 0.3, "breakup_scale": 0.04},
    # large soft colour drift over the form (noise on 3D position, no seams)
    "color_variation": {"scale": 0.5, "octaves": 3, "value_amount": 0.07, "hue_amount": 0.008,
                        "sat_amount": 0.08, "seed": 11},
    # broad darkening where surfaces meet (AO), strongest on floors and in stone joints
    "contact_shadow": {"role": "shadow", "levels": [0.05, 0.55], "gamma": 1.3, "strength": 0.6,
                       "up_weight": 0.5, "joint_weight": 0.35, "joint_px": 6.0},
    # chipped, lighter stone on edges and joints, broken up by noise
    "wear": {"role": "wear", "noise_scale": 0.05, "threshold": 0.62, "softness": 0.12,
             "amount": 0.85, "edge": 1.0, "joint": 0.6, "joint_px": 7.0, "top_bias": 0.3, "seed": 21,
             "cavity": 0.0, "bottom": 0.0, "drip": 0.0, "drip_period": 0.45},
    # painterly strokes: streaky value change along each face, plus round dabs
    "brush_breakup": {"scale": 0.035, "length": 5.0, "direction": "horizontal", "amount": 0.06,
                      "dab": 0.4, "levels": 0, "seed": 31},
    # one colour per region (stone, slab, face group): palette role varied by a per-region random
    "region_fill": {"role": "base", "hue_var": 0.012, "value_var": 0.09, "sat_var": 0.10,
                    "toward": "shadow", "seed": 3},
    # brown ink: mesh edges plus pattern joints (stone courses, flagstones)
    "lineart": {"role": "ink", "sources": ["hard_edge", "material_border", "open_edge", "pattern"],
                "edges": "all", "width_px": 4.5, "pattern_width_px": 3.0, "taper_px": 6.0,
                "wobble": 0.35, "breakup": 0.25, "seed": 7},
    # soft border between two materials, from the colours below on both sides (handpaint/border.py)
    "material_blend": {"a": None, "b": None, "width_a": 0.20, "width_b": 0.075, "meet": 0.58,
                       "strength": 1.0, "style": "brush", "ragged": 0.6, "scale": 0.28, "steps": 2,
                       "spots": 0.4, "soft_px": 5.0, "size_scale": None, "seed": 5},
    # cracks as lines on the model, dark core plus thin light lip (handpaint/cracks.py); auto = how a smart material
    # draws the first lines on a new model (standard.auto_cracks), null = drawn by hand only
    "crack_lines": {"lines": [], "width_scale": 1.0, "dark": 0.62, "tint": None, "lip": 0.45, "lip_side": 1.0,
                    "wobble": 0.5, "size_scale": None, "auto": None},
    # hand strokes (agent or artist): list of strokes, see paint.py
    "paint": {"strokes": [], "seed": 41},
    # a coloured light shining on the model, painted into the texture in steps (cel look).
    # azimuth/elevation in degrees, object space, Z up. The line is a hand-drawn stroke along the
    # light/shadow boundary. "hp light bake" freezes it into image layers.
    "color_light": {"azimuth": 245.0, "elevation": 50.0, "light_color": "#ffe2a8", "light_amount": 0.45,
                    "shadow_color": "#5c4b8a", "shadow_amount": 0.5, "wrap": 0.15, "bands": 2,
                    "softness": 0.12, "line": False, "line_color": None, "line_width_px": 3.0,
                    "line_opacity": 0.85, "line_jitter": 0.5, "line_scale": 0.3, "line_all_steps": False,
                    "seed": 51},
    # a picture over the UVs: kind "color" paints it as it is (base colour import); kind "light"
    # multiplies the layers below by twice its value (a frozen color_light); kind "rgba" uses its alpha
    # recipe: made from the bakes + mesh by a generator (handpaint/generators.py), so `hp smart regen`
    # can make it again on another model; null = a fixed picture for these UVs
    # kind "mask": the PNG is a grey mask only; the colour is the palette role `role`, mixed `from_below` (0..1)
    # with the colour underneath times `below_gain`, so a new palette recolours it without making the PNG again
    "image": {"file": "", "kind": "color", "recipe": None, "role": "base", "from_below": 0.0, "below_gain": 1.0},
    # light or shadow painted into the colours below from a map, in flat steps (PBR conversion):
    # source is a map name (pbr_occlusion, pbr_lit, pbr_ridge, ao, curvature...) or a mask spec;
    # amount > 0 lightens, < 0 darkens; tint pulls toward the palette role tint_role
    "tone": {"source": "pbr_occlusion", "levels": [0.0, 1.0], "gamma": 1.0, "steps": 0, "amount": -0.3,
             "tint_role": "shadow", "tint": 0.4},
    # --- finishing layers (handpaint/finish.py)
    # colour from value: the brightness of the layers below (or a bake) picks a colour from the stops,
    # mixed in OKLab. stops null = each material's own palette (khe, tối, nền, sáng, cạnh).
    "gradient_map": {"source": "below", "levels": [0.0, 1.0], "gamma": 1.0, "stops": None,
                     "keep_value": False},
    # thin parts (leaf tips, cloth edges, ears) glow as if lit from behind
    "thickness_glow": {"amount": 0.5, "levels": None, "gamma": 1.5, "glow_color": None,
                       "azimuth": 65.0, "elevation": 20.0, "facing": 0.5, "wrap": 0.5},
    # dirt from a source mask running down the form, broken up by noise
    "slope_blur": {"source": None, "direction": "down", "length_px": 28.0, "steps": 14, "decay": 0.9,
                   "amount": 0.7, "role": "cavity", "color": None, "noise": 0.5, "noise_scale": 0.15,
                   "seed": 61},
    # painterly filter on the layers below: flat patches with crisp edges
    "stylize": {"radius_px": 6.0},
    # last touches: bounce light from the ground, fade near the ground, top highlight, value noise
    "final_pass": {"bounce_color": None, "bounce_amount": 0.25, "bounce_height": 0.3,
                   "desat_bottom": 0.2, "dark_bottom": 0.08, "fade_height": 0.25,
                   "top_gloss": 0.25, "gloss_color": None, "noise_amount": 0.04, "noise_scale": 0.08,
                   "seed": 71},
}
DEFAULT_BLEND = {"fill": "normal", "base_palette": "normal", "form_light": "normal",
                 "cavity": "normal", "edge_highlight": "normal", "thickness_glow": "screen"}
DEFAULT_OPACITY = {"cavity": 0.75, "edge_highlight": 0.75, "lineart": 0.95, "wear": 0.8,
                   "gradient_map": 0.6, "slope_blur": 0.6}


def _guess_palette(material: str) -> str:
    m = material.lower()
    if any(k in m for k in ("floor", "ground", "tile", "flag", "san", "nen")):
        return "flagstone"
    if any(k in m for k in ("wall", "stone", "rock", "tuong", "da")):
        return "stone_wall"
    return "default"


class Stack:
    def __init__(self, project: Project, set_name: str):
        self.p = project
        self.set = set_name
        self.dir = project.root / "sets" / set_name
        self.path = self.dir / "stack.json"
        self.hist_dir = project.root / "history" / set_name
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.data = None

    # -------------------------------------------------------------- basics
    def materials(self) -> list[str]:
        for s in self.p.data["sets"]:
            if s["name"] == self.set:
                return s["materials"] or ["default"]
        return ["default"]

    def ensure(self):
        if self.data is None:
            raise HPError("no_stack", f"set '{self.set}' has no layer stack yet; run hp stack init")

    def init(self, preset: str = "basic", force: bool = False):
        self.p.require_draft()
        if self.data is not None and not force:
            raise HPError("exists", "this set already has a stack; pass --force to replace it")
        prev = copy.deepcopy(self.data)
        pals = {m: dict(STARTER_PALETTES[_guess_palette(m)]) for m in self.materials()}
        self.data = {"schema_version": STACK_VERSION, "palettes": pals, "layers": [], "next_id": 1}
        if preset == "basic":
            for t in ("base_palette", "region_fill", "color_variation", "form_light", "contact_shadow",
                      "cavity", "edge_highlight", "wear", "brush_breakup"):
                self._new_layer(t)
            # two ink layers so pattern ink and form ink can be tuned or hidden on their own
            self._new_layer("lineart", name="ink pattern", params={"sources": ["pattern"]})
            self._new_layer("lineart", name="ink form",
                            params={"sources": ["hard_edge", "material_border", "open_edge"]})
        elif preset == "maintex":
            # for a BaseTex the artist already placed on the UVs (hp basecolor import goes below these):
            # form shading lit from straight above, so copies rotated about the vertical axis still agree,
            # plus cavity (concave) and edge highlight (convex), each with its own opacity. No palette, no ink,
            # no noise layers: switched off or at opacity 0 they give the BaseTex back pixel for pixel.
            # Grey palette and multiply / screen blends: the layers only darken or lighten the BaseTex, so its hue
            # stays (a warm stone palette would paint brown into grey crevices and cream onto edges).
            self.data["palettes"] = {m: dict(STARTER_PALETTES["default"]) for m in self.materials()}
            self._new_layer("form_light", name="form (top light)",
                            params={"light_dir": [0.0, 0.0, 1.0], "wrap": 0.5, "shadow_amount": 0.45,
                                    "light_amount": 0.35, "height_dark": 0.2})
            self._new_layer("cavity", blend="multiply", opacity=0.6)
            self._new_layer("edge_highlight", blend="screen", opacity=0.35)
        elif preset != "empty":
            raise HPError("unknown_preset", f"unknown preset '{preset}'", known=["basic", "maintex", "empty"])
        self._save("stack init " + preset, prev)

    def _new_layer(self, ltype, name=None, params=None, blend=None, opacity=None, mask=None, index=None):
        if ltype not in LAYER_TYPES:
            raise HPError("unknown_layer_type", f"unknown layer type '{ltype}'", known=list(LAYER_TYPES))
        p = copy.deepcopy(LAYER_TYPES[ltype])
        if params:
            unknown = [k for k in params if k not in p]
            if unknown:
                raise HPError("unknown_param", f"{ltype} has no parameter(s) {unknown}", known=list(p))
            p.update(params)
        lid = f"L{self.data['next_id']}"
        self.data["next_id"] += 1
        layer = {"id": lid, "name": name or ltype.replace("_", " "), "type": ltype, "enabled": True,
                 "opacity": DEFAULT_OPACITY.get(ltype, 1.0) if opacity is None else opacity,
                 "blend": blend or DEFAULT_BLEND.get(ltype, "normal"), "mask": mask, "params": p}
        self._check_layer(layer)
        if index is not None:
            from .mask_nodes import bind
            bind(layer, self.data["layers"][:index])
        if index is None:
            self.data["layers"].append(layer)
        else:
            self.data["layers"].insert(index, layer)
        return layer

    def _check_layer(self, layer):
        if layer["blend"] not in BLENDS:
            raise HPError("unknown_blend", f"unknown blend '{layer['blend']}'", known=BLENDS)
        if not 0 <= float(layer["opacity"]) <= 1:
            raise HPError("bad_value", "opacity must be between 0 and 1")
        if layer["type"] == "paint":
            from .paint import validate_stroke
            if not isinstance(layer["params"].get("strokes"), list):
                raise HPError("bad_stroke", "params.strokes must be a list")
            for st_ in layer["params"]["strokes"]:
                validate_stroke(st_, project_root=self.p.root)
                if st_.get("space") == "screen":
                    raise HPError("bad_stroke", "screen strokes are converted by hp paint; store pos or uv strokes")
        if layer.get("carve") is not None:
            from .paint import validate_stroke
            if not isinstance(layer["carve"], list):
                raise HPError("bad_stroke", "carve must be a list of strokes")
            for st_ in layer["carve"]:
                validate_stroke(st_, carve=True, project_root=self.p.root)
                if st_.get("space") == "screen":
                    raise HPError("bad_stroke", "screen strokes are converted by hp paint; store pos or uv strokes")
            if not layer["carve"]:
                layer.pop("carve")
        role = layer["params"].get("role")
        if role is not None and role not in ROLES:
            raise HPError("unknown_role", f"unknown palette role '{role}'", known=ROLES)
        trole = layer["params"].get("tint_role") if layer["type"] == "tone" else None
        if trole is not None and trole not in ROLES:
            raise HPError("unknown_role", f"unknown palette role '{trole}'", known=ROLES)
        for mname, over in (layer.get("material_params") or {}).items():
            if mname not in self.materials():
                raise HPError("unknown_material", f"material_params names unknown material '{mname}'",
                              known=self.materials())
            bad = [k for k in over if k != "enabled" and k not in LAYER_TYPES[layer["type"]]]
            if bad:
                raise HPError("unknown_param", f"{layer['type']} has no parameter(s) {bad}",
                              known=list(LAYER_TYPES[layer["type"]]))
            r = over.get("role")
            if r is not None and r not in ROLES:
                raise HPError("unknown_role", f"unknown palette role '{r}'", known=ROLES)
        if layer["type"] in ("material_blend", "crack_lines") and layer["params"].get("size_scale") is None:
            from .border import model_scale
            layer["params"]["size_scale"] = model_scale(self.p)   # sizes in proportion to the model
        if layer["type"] == "material_blend":
            from .border import auto_materials, validate as validate_blend
            validate_blend(auto_materials(layer["params"], self.materials()), self.materials())
        if layer["type"] == "crack_lines":
            from .cracks import new_ids, validate as validate_cracks
            validate_cracks(layer["params"], self.p.root)
            if layer["params"].get("auto") is not None:
                from .standard import check_auto
                layer["params"]["auto"] = check_auto(layer["params"]["auto"], self.materials(), self.p.root)
            new_ids(layer["params"]["lines"], [])
        if layer["type"] == "gradient_map":
            from .finish import validate_stops
            validate_stops(layer["params"].get("stops"))
            for over in (layer.get("material_params") or {}).values():
                validate_stops(over.get("stops"))
            src = layer["params"].get("source", "below")
            if src != "below" and src not in ("ao", "curvature", "convex", "concave", "thickness", "height",
                                              "pos_x", "pos_y", "pos_z", "up"):
                raise HPError("bad_value", f"gradient_map source must be 'below' or a bake name, not '{src}'")
        if layer["type"] == "slope_blur":
            if layer["params"].get("direction", "down") not in ("down", "up"):
                raise HPError("bad_value", "slope_blur direction must be 'down' or 'up'")
            if layer["params"].get("source") is not None:
                from .evaluate import validate_mask
                validate_mask(layer["params"]["source"], self.materials())
        if layer["type"] == "image" and layer["params"].get("recipe") is not None:
            from .generators import validate as validate_recipe
            validate_recipe(layer["params"]["recipe"], self.materials())
            if layer["params"].get("kind") not in ("color", "light", "rgba", "mask"):
                raise HPError("bad_value", "image kind must be color, light, rgba or mask")
        if layer["mask"] is not None:
            from .evaluate import validate_mask
            validate_mask(layer["mask"], self.materials())

        from .mask_nodes import bind
        layers = (self.data or {}).get("layers", [])
        at = next((i for i, l in enumerate(layers) if l is layer or l["id"] == layer.get("id")), len(layers))
        bind(layer, layers[:at])

    def find(self, lid):
        self.ensure()
        for i, l in enumerate(self.data["layers"]):
            if l["id"] == lid or l["name"] == lid:
                return i, l
        raise HPError("unknown_layer", f"no layer '{lid}'", layers=[l["id"] for l in self.data["layers"]])

    # -------------------------------------------------------------- edits
    def add(self, ltype, **kw):
        self.p.require_draft()
        self.ensure()
        prev = copy.deepcopy(self.data)
        if ltype == "material_blend" and kw.get("index") is None:   # under the ink, cracks and hand strokes
            top = [i for i, l in enumerate(self.data["layers"]) if l["type"] in ("lineart", "crack_lines", "paint")]
            kw["index"] = top[0] if top else None
        layer = self._new_layer(ltype, **kw)
        self._save(f"layer add {layer['id']} {ltype}", prev)
        return layer

    def update(self, lid, params=None, **fields):
        self.p.require_draft()
        prev = copy.deepcopy(self.data)
        i, layer = self.find(lid)
        if params:
            unknown = [k for k in params if k not in LAYER_TYPES[layer["type"]]]
            if unknown:
                raise HPError("unknown_param", f"{layer['type']} has no parameter(s) {unknown}",
                              known=list(LAYER_TYPES[layer["type"]]))
            layer["params"].update(params)
        for k, v in fields.items():
            if v is not None:
                layer[k] = v
        if fields.get("mask") == "none":
            layer["mask"] = None
        self._check_layer(layer)
        self._save(f"layer update {layer['id']}", prev)
        return layer

    def insert_many(self, op, layers, index, disable=None):
        """Add several finished layers at once (one undo step); optionally switch one layer off."""
        self.p.require_draft()
        self.ensure()
        prev = copy.deepcopy(self.data)
        out = []
        for k, spec in enumerate(layers):
            out.append(self._new_layer(index=index + k, **spec))
        if disable:
            self.find(disable)[1]["enabled"] = False
        self._save(op, prev)
        return out

    def _order_or_back(self, prev):
        """Refuse an edit that takes a layer away from under a mask that reads it."""
        from .mask_nodes import check_order
        try:
            check_order(self.data["layers"])
        except HPError:
            self.data = prev
            raise

    def remove(self, lid):
        self.p.require_draft()
        prev = copy.deepcopy(self.data)
        i, layer = self.find(lid)
        self.data["layers"].pop(i)
        self._order_or_back(prev)
        self._save(f"layer remove {layer['id']}", prev)
        return layer

    def move(self, lid, to: int):
        self.p.require_draft()
        prev = copy.deepcopy(self.data)
        i, layer = self.find(lid)
        self.data["layers"].pop(i)
        to = max(0, min(to, len(self.data["layers"])))
        self.data["layers"].insert(to, layer)
        self._order_or_back(prev)
        self._save(f"layer move {layer['id']} to {to}", prev)
        return layer

    def set_palette(self, material, role, color):
        self.p.require_draft()
        self.ensure()
        prev = copy.deepcopy(self.data)
        if material not in self.data["palettes"]:
            raise HPError("unknown_material", f"no material '{material}'", known=list(self.data["palettes"]))
        if role not in ROLES:
            raise HPError("unknown_role", f"unknown palette role '{role}'", known=ROLES)
        parse_hex(color)
        self.data["palettes"][material][role] = color.lower()
        self._save(f"palette {material}.{role}={color}", prev)

    def tint_palette(self, material, color):
        """Recolour a whole material palette from one new base colour: every role keeps its
        lightness offset from the base and takes the new base's hue and saturation shift."""
        import colorsys
        self.p.require_draft()
        self.ensure()
        prev = copy.deepcopy(self.data)
        if material not in self.data["palettes"]:
            raise HPError("unknown_material", f"no material '{material}'", known=list(self.data["palettes"]))
        new = parse_hex(color)
        pal = self.data["palettes"][material]
        ob = parse_hex(pal.get("base", color))
        oh, ol, os_ = colorsys.rgb_to_hls(*ob)
        nh, nl, ns = colorsys.rgb_to_hls(*new)
        out = {}
        for r in ROLES:
            if r not in pal:
                continue
            h, l, s = colorsys.rgb_to_hls(*parse_hex(pal[r]))
            h2 = (h + (nh - oh)) % 1.0
            s2 = min(1.0, max(0.0, s * (ns / os_) if os_ > 1e-3 else ns))
            l2 = min(1.0, max(0.0, l + (nl - ol)))
            rgb = colorsys.hls_to_rgb(h2, l2, s2)
            out[r] = "#" + "".join(f"{int(round(min(1, max(0, c)) * 255)):02x}" for c in rgb)
        out["base"] = color.lower()
        pal.update(out)
        self._save(f"palette {material} tinted to {color}", prev)

    # -------------------------------------------------------------- history
    def _save(self, op, prev, extra=None):
        self.dir.mkdir(parents=True, exist_ok=True)
        self.hist_dir.mkdir(parents=True, exist_ok=True)
        # next number after the highest one; counting files would reuse a number after an undo
        n = max((int(f.stem) for f in self.hist_dir.glob("*.json") if f.stem.isdigit()), default=0) + 1
        (self.hist_dir / f"{n:04d}.json").write_text(json.dumps(
            {"op": op, "time": now(), "before": prev, **(extra or {})}, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def record(self, op, files_before=None, style_before=None):
        """Put an edit made outside stack.json (region colours, ink lines, style knobs) in this set's
        history, so one undo takes it back like any layer edit. files_before maps a path relative to
        the project to its old text (None = the file did not exist)."""
        if self.data is None:
            return  # no stack yet: nothing to hang the entry on
        extra = {}
        if files_before:
            extra["files_before"] = files_before
        if style_before is not None:
            extra["style_before"] = style_before
        self._save(op, copy.deepcopy(self.data), extra)

    def history(self):
        out = []
        for f in sorted(self.hist_dir.glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            out.append({"n": int(f.stem), "op": d["op"], "time": d["time"]})
        return out

    def undo(self):
        self.p.require_draft()
        files = sorted(self.hist_dir.glob("*.json"))
        if not files:
            raise HPError("nothing_to_undo", "no history for this set")
        last = files[-1]
        d = json.loads(last.read_text(encoding="utf-8"))
        self.data = d["before"]
        if self.data is None:
            self.path.unlink(missing_ok=True)
        else:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(tmp, self.path)
        if d.get("patterns_before"):
            # a material apply also changed the joint pattern; put the old one back
            from .lineart import LineArt
            la = LineArt(self.p, self.set)
            if la.regions is not None:
                la.regions["patterns"].update(d["patterns_before"])
                la.save_regions()
        for rel, txt in (d.get("files_before") or {}).items():
            f = (self.p.root / rel).resolve()
            if self.p.root.resolve() not in f.parents:
                continue
            if txt is None:
                f.unlink(missing_ok=True)
            else:
                tmp = f.with_suffix(".tmp")
                tmp.write_text(txt, encoding="utf-8")
                os.replace(tmp, f)
        if "style_before" in d:
            self.p.data["style"] = d["style_before"]
            self.p.save()
        last.unlink()
        return d["op"]


def parse_hex(c: str):
    s = c.lstrip("#")
    if len(s) != 6:
        raise HPError("bad_color", f"colour '{c}' must be #rrggbb")
    try:
        return tuple(int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        raise HPError("bad_color", f"colour '{c}' must be #rrggbb") from None
