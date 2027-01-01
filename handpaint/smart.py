"""Smart materials: a whole layer stack saved once and put on another model after it is imported and baked.

A smart material is a folder <lib>/smart/<name>/ with smart.json (and preview.png, images/ when kept):
{
  "schema_version": 1, "kind": "smart_material", "name": "terrain_rock_grass", "label": "...",
  "description": "...", "saved_from": {...},
  "slots": [{"name": "M05_Rock", "palette": {7 roles}, "pattern": {...} | null}, ...],
  "layers": [{"name", "type", "enabled", "opacity", "blend", "mask", "params", "material_params"?}, ...],
  "style": {...} | null, "look": "..." | null,
  "dropped": [{"name": "...", "type": "...", "reason": "..."}],
  "scale_noise": true            # optional: --scale also sizes the noise of plain layers (NOISE_SIZES)
}
Slots are the materials of the texture set it was saved from. Every place a layer names a material
(masks, tone / slope_blur sources, material_params, generator recipes) names a slot; `apply` renames
them to the target's materials: by name when every slot name is a material of the target, else in
order (slot 1 -> material 1 ...), or as `--map slot=material,...` says.

What carries over: palettes, joint patterns, the order of the layers, blend, opacity, enabled, masks,
every parameter, per-material settings, style knobs, soft material borders, and image layers that have a recipe (they are
made again from the new model's bakes and mesh). What does not: hand strokes (paint layers, carve), crack lines drawn by hand and
pictures painted for one UV layout (image layers without a recipe). Those are listed in "dropped";
`save-from --keep-uv` keeps the pictures for a model with the same UVs.
"""
from __future__ import annotations

import copy
import json
import re
import shutil
from pathlib import Path

from .project import HPError, now

SMART_VERSION = 1
# sizes in metres inside plain layers; scaled with the model only when smart.json has "scale_noise": true
NOISE_SIZES = {"color_variation": ["scale"], "brush_breakup": ["scale"], "cavity": ["breakup_scale"],
               "edge_highlight": ["breakup_scale"]}
NAME_RE = r"[a-z0-9_]{1,40}"


def smart_dir() -> Path:
    from .library import lib_dir
    return lib_dir() / "smart"


def _builtin_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "library" / "smart"


def ensure_builtins() -> list[str]:
    """Copy the smart materials shipped with the tool into the library folder when missing."""
    src, dst = _builtin_dir(), smart_dir()
    dst.mkdir(parents=True, exist_ok=True)
    out = []
    if src.resolve() == dst.resolve() or not src.is_dir():
        return out
    for d in sorted(src.iterdir()):
        if (d / "smart.json").is_file() and not (dst / d.name / "smart.json").exists():
            shutil.copytree(d, dst / d.name, dirs_exist_ok=True)
            out.append(d.name)
    return out


def _path(name: str) -> Path:
    if not re.fullmatch(NAME_RE, name or ""):
        raise HPError("bad_name", "smart material names use a-z, 0-9 and _ (up to 40)")
    return smart_dir() / name


def load(name: str) -> dict:
    ensure_builtins()
    f = _path(name) / "smart.json"
    if not f.exists():
        raise HPError("unknown_smart_material", f"no smart material '{name}'",
                      known=[e["name"] for e in list_all()], library=str(smart_dir()))
    return json.loads(f.read_text(encoding="utf-8"))


def list_all() -> list[dict]:
    ensure_builtins()
    out = []
    for f in sorted(smart_dir().glob("*/smart.json")):
        try:
            e = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            out.append({"name": f.parent.name, "error": "not valid JSON"})
            continue
        out.append({"name": e.get("name", f.parent.name), "label": e.get("label"),
                    "description": e.get("description", ""), "source": e.get("source"),
                    "slots": [s["name"] for s in e.get("slots", [])],
                    "palettes": {s["name"]: s.get("palette") for s in e.get("slots", [])},
                    "layers": len(e.get("layers", [])),
                    "generated_layers": sum(1 for l in e.get("layers", [])
                                            if l["type"] == "image" and l["params"].get("recipe")),
                    "preview": str(f.parent / "preview.png") if (f.parent / "preview.png").exists() else None})
    return out


# ------------------------------------------------------------------ renaming materials inside layers
def _remap_mask(m, mp):
    if not isinstance(m, dict):
        return m
    m = dict(m)
    if "material" in m:
        v = m["material"]
        m["material"] = [mp.get(x, x) for x in v] if isinstance(v, list) else mp.get(v, v)
    if "inputs" in m:
        m["inputs"] = [_remap_mask(x, mp) for x in m["inputs"]]
    return m


def remap_layer(layer: dict, mp: dict, drop_missing=False) -> dict:
    """Rename every material a layer names. mp maps old name -> new name. Per-material settings of
    materials not in mp are dropped when drop_missing."""
    from .generators import MATERIAL_KEYS
    l = copy.deepcopy(layer)
    if l.get("mask") is not None:
        l["mask"] = _remap_mask(l["mask"], mp)
    p = l.get("params") or {}
    if isinstance(p.get("source"), dict):
        p["source"] = _remap_mask(p["source"], mp)
    rc = p.get("recipe")
    if isinstance(rc, dict):
        for k in MATERIAL_KEYS.get(rc.get("gen"), []):
            if rc.get(k) is not None:
                rc[k] = mp.get(rc[k], rc[k])
    if isinstance(p.get("auto"), dict) and p["auto"].get("material"):
        p["auto"]["material"] = mp.get(p["auto"]["material"], p["auto"]["material"])
    if l.get("type") == "material_blend":
        for k in ("a", "b"):
            p[k] = mp.get(p.get(k), p.get(k))
    if l.get("material_params"):
        l["material_params"] = {mp[k] if k in mp else k: v for k, v in l["material_params"].items()
                                if k in mp or not drop_missing}
        if not l["material_params"]:
            l.pop("material_params")
    return l


def _mask_materials(m, acc):
    if isinstance(m, dict):
        if "material" in m:
            v = m["material"]
            acc.update(v if isinstance(v, list) else [v])
        for x in m.get("inputs", []):
            _mask_materials(x, acc)
    return acc


# ------------------------------------------------------------------ save
def save_from(project, set_name: str, as_name: str, label=None, description=None, keep_uv=False,
              force=False) -> dict:
    from .lineart import LineArt
    from .stack import ROLES, Stack

    st = Stack(project, set_name)
    st.ensure()
    d = _path(as_name)
    if (d / "smart.json").exists() and not force:
        old = json.loads((d / "smart.json").read_text(encoding="utf-8"))
        raise HPError("exists", f"smart material '{as_name}' already exists ({old.get('source')}); "
                                "pass --force to replace it")
    mats = st.materials()
    la = LineArt(project, set_name)
    slots = []
    for m in mats:
        pal = st.data["palettes"].get(m)
        pat = la.regions["patterns"].get(m) if la.regions is not None else None
        slots.append({"name": m, "palette": {r: pal[r] for r in ROLES} if pal else None,
                      "pattern": copy.deepcopy(pat) if pat else None})
    layers, dropped, kept_images = [], [], []
    tmp = d.with_name(d.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    (tmp / "images").mkdir(parents=True)
    from .mask_nodes import names_for_ids
    for l in st.data["layers"]:
        out = {k: copy.deepcopy(l[k]) for k in ("name", "type", "enabled", "opacity", "blend", "mask", "params")}
        if l.get("material_params"):
            out["material_params"] = copy.deepcopy(l["material_params"])
        names_for_ids(out, st.data["layers"])
        if l["type"] == "crack_lines" and l["params"].get("auto") and not keep_uv:
            out["params"]["lines"] = []              # drawn again on the target
            layers.append(out)
            continue
        if l["type"] in ("paint", "crack_lines") or (l["type"] == "image" and not l["params"].get("recipe")):
            what = "đường nứt (gắn với mesh này)" if l["type"] == "crack_lines" else "nét vẽ tay (gắn với mesh này)" if l["type"] == "paint" else "ảnh vẽ cho UV của mesh này"
            if keep_uv and l["type"] == "image":
                src = project.root / "sets" / set_name / l["params"].get("file", "")
                if src.is_file():
                    rel = f"images/{len(kept_images) + 1:02d}_{src.name}"
                    shutil.copy2(src, tmp / rel)
                    out["params"]["file"] = rel
                    out["uv_locked"] = True
                    kept_images.append(l["name"])
                    layers.append(out)
                    continue
            if keep_uv and l["type"] in ("paint", "crack_lines"):
                out["uv_locked"] = True
                layers.append(out)
                kept_images.append(l["name"])
                continue
            dropped.append({"name": l["name"], "type": l["type"], "reason": what})
            continue
        if l.get("carve"):
            if keep_uv:
                out["carve"] = copy.deepcopy(l["carve"])
            else:
                dropped.append({"name": l["name"], "type": "carve", "reason": "vết khắc tay trên lớp (gắn với mesh này)"})
        if l["type"] == "image":
            out["params"]["file"] = ""           # made again on the target
        layers.append(out)
    e = {"schema_version": SMART_VERSION, "kind": "smart_material", "name": as_name,
         "label": label or as_name.replace("_", " "),
         "description": description or f"Lưu từ {project.data.get('name')} / {set_name}",
         "source": "saved",
         "saved_from": {"project": project.data.get("name"), "set": set_name, "time": now(),
                        "texture_size": project.data.get("texture_size"), "mesh_size": project.data["mesh"].get("size")},
         "slots": slots, "layers": layers,
         "style": copy.deepcopy(project.data.get("style")), "look": project.data.get("look"),
         "dropped": dropped}
    if kept_images:
        e["uv_locked_layers"] = kept_images
    (tmp / "smart.json").write_text(json.dumps(e, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    prev = project.root / "cache" / set_name / "albedo.png"
    if prev.exists():
        from PIL import Image
        im = Image.open(prev).convert("RGB")
        im.thumbnail((256, 256))
        im.save(tmp / "preview.png")
    if not kept_images:
        shutil.rmtree(tmp / "images")
    if d.exists():
        shutil.rmtree(d)
    tmp.rename(d)
    return {"ok": True, "saved": as_name, "folder": str(d), "slots": [s["name"] for s in slots],
            "layers": len(layers), "generated_layers": [l["name"] for l in layers if l["type"] == "image"
                                                        and l["params"].get("recipe")],
            "uv_locked_layers": kept_images, "dropped": dropped}


# ------------------------------------------------------------------ apply
def resolve_mapping(slots: list[str], targets: list[str], explicit: dict | None = None) -> dict:
    explicit = dict(explicit or {})
    bad = [k for k in explicit if k not in slots]
    if bad:
        raise HPError("bad_map", f"--map names unknown slot(s) {bad}", slots=slots)
    badt = [v for v in explicit.values() if v not in targets]
    if badt:
        raise HPError("bad_map", f"--map names unknown material(s) {badt}", known=targets)
    if not explicit and all(s in targets for s in slots):
        return {s: s for s in slots}
    mp = dict(explicit)
    free = [t for t in targets if t not in mp.values()]
    for s in slots:
        if s in mp:
            continue
        if s in free:
            mp[s] = s
            free.remove(s)
    for s in slots:
        if s not in mp and free:
            mp[s] = free.pop(0)
    missing = [s for s in slots if s not in mp]
    if missing:
        raise HPError("not_enough_materials",
                      f"the smart material has {len(slots)} material slots ({', '.join(slots)}) but the set has "
                      f"{len(targets)} ({', '.join(targets)}); give the model more materials or pass "
                      f"--map slot=material for the ones to use",
                      slots=slots, materials=targets)
    return mp


def size_factor(e: dict, project, scale) -> float:
    """How much to scale the generators' sizes in metres (crack width, patch size, rim width ...).
    auto (default): the new model's bounding-box diagonal over the one the smart material was saved from,
    so a 0.8 m cliff module gets cracks and grass rims in proportion to a 3 m block. 1 = sizes as saved."""
    if scale in (None, "", "auto"):
        src = (e.get("saved_from") or {}).get("mesh_size")
        dst = project.data["mesh"].get("size") or project.data["mesh"].get("bbox_size")
        if not src or not dst:
            return 1.0
        import math
        return round(math.dist([0, 0, 0], dst) / max(math.dist([0, 0, 0], src), 1e-6), 4)
    try:
        v = float(scale)
    except ValueError:
        raise HPError("bad_args", "--scale is a number (1 = sizes as saved) or auto") from None
    if not 0.01 <= v <= 100:
        raise HPError("bad_args", "--scale must be between 0.01 and 100")
    return v


# layers that work on the whole set, over the materials: they stay on top, untouched, when one material is replaced
WHOLE_SET = ("material_blend", "crack_lines", "lineart")


def _is_material_mask(m):
    return isinstance(m, dict) and "material" in m and not (m.get("invert") or m.get("levels") or m.get("steps"))


def limit_layer(layer: dict, keep: list[str], materials: list[str]) -> dict | None:
    """The layer shown on the materials `keep` only; None when nothing of it is left."""
    m = layer.get("mask")
    rest, now_on = [], list(materials)
    for x in (m["inputs"] if isinstance(m, dict) and m.get("op") == "multiply"
              and not (m.get("invert") or m.get("levels") or m.get("steps")) else [m] if m is not None else []):
        if _is_material_mask(x):
            v = x["material"] if isinstance(x["material"], list) else [x["material"]]
            now_on = [t for t in now_on if t in v]
        else:
            rest.append(x)
    left = [t for t in now_on if t in keep]
    if not left:
        return None
    if left == now_on:
        return layer
    out = copy.deepcopy(layer)
    only = {"material": left if len(left) > 1 else left[0]}
    out["mask"] = {"op": "multiply", "inputs": [only, *rest]} if rest else only
    if out.get("material_params"):
        out["material_params"] = {k: v for k, v in out["material_params"].items() if k in left}
        if not out["material_params"]:
            out.pop("material_params")
    return out


def _apply_maps(e, slots, used, targets, mapping, to):
    """Which slot goes on which material: one dict, or one per material for a one-slot smart material put on several."""
    if to:
        if mapping:
            raise HPError("bad_args", "--to and --map say the same thing; give one of them")
        bad = [t for t in to if t not in targets]
        if bad or len(set(to)) != len(to):
            raise HPError("bad_map", f"--to names unknown or repeated material(s) {bad or to}", known=targets)
        need = [s for s in slots if s in used] or slots[:1]
        if len(need) == 1:
            return [{need[0]: t} for t in to]
        if len(need) != len(to):
            raise HPError("bad_map", f"this smart material has {len(need)} slots ({', '.join(need)}); --to needs one "
                                     "material for each, in that order", slots=need, known=targets)
        return [dict(zip(need, to))]
    try:
        return [resolve_mapping(slots, targets, mapping)]
    except HPError:
        if all(s not in used for s in slots[len(targets):]) and not mapping:
            return [resolve_mapping(slots[:len(targets)], targets)]
        raise


def _draw_auto_cracks(project, set_name, st):
    """First lines of the crack layers that carry an `auto` recipe."""
    from .generators import Ctx
    from .standard import auto_cracks
    done, ctx = [], None
    for l in st.data["layers"]:
        if l["type"] == "crack_lines" and l["params"].get("auto") and not l["params"]["lines"]:
            ctx = ctx or Ctx(project, set_name, st.data)
            l["params"]["lines"] = auto_cracks(ctx, l["params"]["auto"])
            st._check_layer(l)
            done.append({"layer": l["id"], "name": l["name"], "lines": len(l["params"]["lines"])})
    return done


def apply(project, set_name: str, name: str, mapping: dict | None = None, keep_style=False, scale=None,
          to: list[str] | None = None) -> dict:
    """Replace the stack of a set with the smart material (one undo step), then make its generated images.
    `to`: put it on these materials only; the layers of the other materials stay, limited to them."""
    from .generators import regen
    from .lineart import PATTERN_TYPES, LineArt
    from .stack import STACK_VERSION, Stack

    e = load(name)
    project.require_draft()
    st = Stack(project, set_name)
    targets = st.materials()
    slots = [s["name"] for s in e["slots"]]
    # slots that no layer and no palette depend on may stay unmapped when the target has fewer materials
    used = set()
    for l in e["layers"]:
        _mask_materials(l.get("mask"), used)
        _mask_materials((l.get("params") or {}).get("source"), used)
        used.update((l.get("material_params") or {}).keys())
        if l["type"] == "material_blend":
            used.update(l["params"].get(k) for k in ("a", "b") if l["params"].get(k))
        rc = (l.get("params") or {}).get("recipe") or {}
        from .generators import MATERIAL_KEYS
        used.update(rc.get(k) for k in MATERIAL_KEYS.get(rc.get("gen"), []) if rc.get(k))
        au = (l.get("params") or {}).get("auto") or {}
        if au.get("material"):
            used.add(au["material"])
    maps = _apply_maps(e, slots, used, targets, mapping, to)
    mp = maps[0]
    k = size_factor(e, project, scale)
    prev = copy.deepcopy(st.data)
    style_before = copy.deepcopy(project.data.get("style"))
    if st.data is None:
        st.data = {"schema_version": STACK_VERSION, "palettes": {}, "layers": [], "next_id": 1}
    from .stack import STARTER_PALETTES, _guess_palette
    pals = {m: dict(st.data["palettes"].get(m) or STARTER_PALETTES[_guess_palette(m)]) for m in targets}
    for m_ in maps:
        for s in e["slots"]:
            if s["name"] in m_ and s.get("palette"):
                pals[m_[s["name"]]] = dict(s["palette"])
    st.data["palettes"] = pals
    below, above, removed = [], [], []
    if to:
        others = [t for t in targets if t not in to]
        for l in st.data["layers"]:
            if l["type"] in WHOLE_SET and l.get("mask") is None:
                above.append(l)
                continue
            x = limit_layer(l, others, targets)
            if x is None:
                removed.append(l["name"])
            else:
                (above if above else below).append(x)
        if not below and others:                     # an empty stack: the others still need a colour
            below.append({"id": f"L{st.data['next_id']}", "name": "nền", "type": "base_palette", "enabled": True, "opacity": 1.0,
                          "blend": "normal", "mask": {"material": others}, "params": {"role": "base"}})
            st.data["next_id"] += 1
        rec = {t: {"name": name, "map": m_, "size_scale": k, "time": now()} for m_ in maps for t in m_.values()}
        st.data["applied_smart_to"] = {**(st.data.get("applied_smart_to") or {}), **rec}
    else:
        st.data["next_id"] = 1
        st.data["applied_smart"] = {"name": name, "map": mp, "size_scale": k, "time": now()}
        st.data.pop("applied_smart_to", None)
    st.data["layers"] = below
    kept, made = [], []
    sdir = _path(name)
    for l, mp_ in [(l, m_) for m_ in maps for l in e["layers"]]:
        spec = remap_layer(l, mp_, drop_missing=True)
        if to:
            spec = limit_layer(spec, list(mp_.values()), targets)
            if spec is None:
                continue
        lid = f"L{st.data['next_id']}"
        st.data["next_id"] += 1
        layer = {"id": lid, "name": spec["name"], "type": spec["type"], "enabled": spec.get("enabled", True),
                 "opacity": spec.get("opacity", 1.0), "blend": spec.get("blend", "normal"),
                 "mask": spec.get("mask"), "params": spec["params"]}
        from .stack import LAYER_TYPES
        layer["params"] = {**copy.deepcopy(LAYER_TYPES[spec["type"]]), **spec["params"]}
        if spec.get("material_params"):
            layer["material_params"] = spec["material_params"]
        if spec.get("carve"):
            layer["carve"] = spec["carve"]
        if spec.get("uv_locked") and spec["type"] == "image":
            src = sdir / spec["params"]["file"]
            rel = f"images/smart_{name}/{Path(spec['params']['file']).name}"
            dst = project.root / "sets" / set_name / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            layer["params"]["file"] = rel
            kept.append(layer["name"])
        elif spec["type"] == "image" and layer["params"].get("recipe"):
            layer["params"]["file"] = f"images/gen/{lid}.png"
            if k != 1.0:
                rc = layer["params"]["recipe"]
                rc["size_scale"] = round(float(rc.get("size_scale", 1.0)) * k, 4)
        if spec["type"] == "crack_lines" and layer["params"].get("auto"):
            layer["params"]["lines"] = []
            layer["params"]["auto"]["size_scale"] = round(float(layer["params"]["auto"].get("size_scale", 1.0)) * k, 4)
        if k != 1.0 and spec["type"] == "material_blend":
            layer["params"]["size_scale"] = round(float(layer["params"].get("size_scale", 1.0)) * k, 4)
        if k != 1.0 and e.get("scale_noise"):
            for key in NOISE_SIZES.get(spec["type"], []):
                layer["params"][key] = round(float(layer["params"][key]) * k, 5)
        if k != 1.0:
            from .mask_nodes import scaled
            scaled(layer.get("mask"), k)
            scaled(layer["params"].get("source"), k)
        st._check_layer(layer)
        st.data["layers"].append(layer)
        made.append(lid)
    st.data["layers"] += above
    crack_layers = _draw_auto_cracks(project, set_name, st)
    extra = {}
    keep_style = keep_style or bool(to)
    if not keep_style and e.get("style"):
        project.data["style"] = copy.deepcopy(e["style"])
        if e.get("look"):
            project.data["look"] = e["look"]
        project.save()
        extra["style_before"] = style_before
    # joint patterns go with the line art, when the set has one
    la = LineArt(project, set_name)
    patterns_before = {}
    notes = []
    for s, mp_ in [(s, m_) for m_ in maps for s in e["slots"]]:
        if s["name"] not in mp_ or not s.get("pattern"):
            continue
        if la.regions is None:
            if s["pattern"].get("type", "none") != "none":
                notes.append("no line art yet: run hp lineart generate, then apply again for the joints")
            continue
        t = mp_[s["name"]]
        if t in la.regions["patterns"]:
            patterns_before[t] = la.regions["patterns"][t]
        pt = s["pattern"]
        la.regions["patterns"][t] = {"type": pt["type"], **PATTERN_TYPES.get(pt["type"], {}),
                                     **{k: v for k, v in pt.items() if k != "type"}}
    if patterns_before or (la.regions is not None and any(s.get("pattern") for s in e["slots"])):
        la.save_regions()
        if patterns_before:
            extra["patterns_before"] = patterns_before
    if la.regions is None and any(l["type"] in ("lineart", "region_fill") for l in st.data["layers"]):
        notes.append("the line art and region layers need hp lineart generate on this model")
    st._save(f"smart apply {name}" + (f" to {', '.join(to)}" if to else ""), prev, extra=extra or None)
    generated = regen(project, set_name, only=made if to else None, new=made)
    return {"ok": True, "set": set_name, "smart_material": name, "map": mp if len(maps) == 1 else maps, "size_scale": k,
            **({"to": to, "kept_layers": len(below) + len(above), "replaced_layers": removed} if to else {}),
            **({"cracks": crack_layers} if crack_layers else {}),
            "layers": len(st.data["layers"]), "generated": generated, "uv_locked_layers": kept,
            "style": "kept" if keep_style or not e.get("style") else "from smart material",
            "dropped_when_saved": e.get("dropped", []), **({"notes": sorted(set(notes))} if notes else {})}


def delete(name: str) -> dict:
    d = _path(name)
    if not (d / "smart.json").exists():
        raise HPError("unknown_smart_material", f"no smart material '{name}'")
    shutil.rmtree(d)
    return {"ok": True, "deleted": name}
