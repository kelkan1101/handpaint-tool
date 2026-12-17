"""PBR texture set -> hand-painted layers.

A PBR set (albedo, ambient occlusion, height, normal, roughness, metallic) made for the mesh's UVs is
kept under sets/<set>/pbr/ as plain pictures. Nothing here is used by the game shader: the maps are
only inputs, read by "tone" layers that paint light and shadow into the albedo in a few flat steps,
the way a texture artist paints them by hand.

Scalar maps the layers can read (all 0..1), as bake names in masks and tone layers:
  pbr_ao        open = 1, occluded = 0          pbr_occlusion  1 - ao
  pbr_height    as stored                       pbr_roughness / pbr_gloss (1 - roughness) / pbr_metallic
  pbr_ridge     raised detail: height above its blurred self (or convex normal if there is no height)
  pbr_groove    sunken detail: the opposite
  pbr_lit       detail facing the light (normal, or slope of the height), relative to a flat surface
  pbr_shade     detail facing away from the light
  pbr_shine     max(gloss, metallic): where a painted highlight belongs
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from .project import HPError

ROLES = ("albedo", "ao", "height", "normal", "roughness", "metallic")

# filename hints, matched on the lower-case stem split at _ - . and spaces (Substance, Quixel, ambientCG...)
HINTS = {
    "albedo": ("basecolor", "base_color", "albedo", "diffuse", "diff", "color", "col", "basecol"),
    "ao": ("ao", "ambientocclusion", "ambient_occlusion", "occlusion", "occ"),
    "height": ("height", "displacement", "disp", "bump", "heightmap"),
    "normal": ("normal", "normalgl", "normaldx", "nrm", "norm", "nor", "normal_opengl", "normal_directx"),
    "roughness": ("roughness", "rough", "rgh"),
    "metallic": ("metallic", "metalness", "metal", "mtl"),
}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tga", ".bmp", ".tif", ".tiff", ".webp", ".exr"}


def guess_role(filename: str) -> str | None:
    """Which PBR map a file is, from its name. Longer hints win (normal_dx before normal)."""
    stem = Path(filename).stem.lower()
    tokens = [t for t in re.split(r"[_\-.\s]+", stem) if t]
    joined = "_".join(tokens)
    best, best_len = None, 0
    for role, hints in HINTS.items():
        for h in hints:
            hit = h in tokens or (len(h) >= 5 and joined.endswith(h))
            if hit and len(h) > best_len:
                best, best_len = role, len(h)
    # "glossiness" maps are inverted roughness; keep them out of guessing to avoid a silent flip
    if best is None and ("gloss" in tokens or "glossiness" in tokens):
        return None
    return best


def scan_dir(d: Path) -> dict:
    found = {}
    for f in sorted(Path(d).iterdir()):
        if f.is_file() and f.suffix.lower() in IMAGE_EXT:
            r = guess_role(f.name)
            if r and r not in found:
                found[r] = f
    return found


def normal_format_of(filename: str) -> str | None:
    s = Path(filename).stem.lower()
    if "dx" in re.split(r"[_\-.\s]+", s) or "directx" in s or s.endswith("normaldx"):
        return "dx"
    if "gl" in re.split(r"[_\-.\s]+", s) or "opengl" in s or s.endswith("normalgl"):
        return "gl"
    return None


SLOT_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,31}$")


def check_slot(slot):
    if slot and not SLOT_RE.match(slot):
        raise HPError("bad_slot", "a slot name is letters, digits, _ or - (lower case)")
    return slot or None


def pbr_dir(set_dir: Path, slot=None) -> Path:
    return Path(set_dir) / "pbr" / slot if slot else Path(set_dir) / "pbr"


def read_manifest(set_dir: Path, slot=None) -> dict:
    f = pbr_dir(set_dir, slot) / "pbr.json"
    if f.exists():
        return json.loads(f.read_text("utf-8"))
    return {"maps": {}, "normal_format": "gl"}


def import_maps(set_dir: Path, files: dict, size: int, flip_v=False, normal_format=None, slot=None,
                sampler=None, info=None) -> dict:
    """Copy the given maps (role -> path) into sets/<set>/pbr/[<slot>/], at the bake size.
    Grey maps are stored as 16-bit grey PNGs, the normal and albedo as 8-bit RGB.

    sampler: None for maps made for this mesh's UVs (resized), or a function that wraps a tiling
    picture around the mesh (triplanar) and returns it laid out on the UVs."""
    from PIL import Image

    d = pbr_dir(set_dir, slot)
    d.mkdir(parents=True, exist_ok=True)
    man = read_manifest(set_dir, slot)
    if sampler is not None:
        man = {"maps": {}, "normal_format": "gl"}  # a new projection replaces every map of the slot
        for f in d.glob("*.png"):
            f.unlink()
        if "normal" in files and "height" in files:
            files = {k: v for k, v in files.items() if k != "normal"}
            notes0 = ["normal map left out: wrapped around the mesh, light and shade come from the height map"]
        elif "normal" in files:
            notes0 = ["normal map wrapped without re-aligning it per side; a height map gives cleaner light and shade"]
        else:
            notes0 = []
    else:
        notes0 = []
    man["projection"] = info or {"mode": "uv"}
    notes = list(notes0)
    for role, src in files.items():
        if role not in ROLES:
            raise HPError("unknown_pbr_map", f"'{role}' is not a PBR map", known=list(ROLES))
        src = Path(src)
        if not src.exists():
            raise HPError("no_file", f"{src} not found")
        try:
            im = Image.open(src)
            im.load()
        except Exception as e:
            raise HPError("bad_image", f"cannot read {src.name} as an image: {e}")
        if flip_v:
            im = im.transpose(Image.FLIP_TOP_BOTTOM)
        if sampler is not None:
            if role in ("albedo", "normal"):
                a = sampler(np.asarray(im.convert("RGB"), np.float32) / 255.0)
                Image.fromarray(np.round(np.clip(a, 0, 1) * 255).astype(np.uint8)).save(d / f"{role}.png")
            else:
                a = sampler(_grey(im)[..., None])[..., 0]
                Image.fromarray(np.round(np.clip(a, 0, 1) * 65535).astype(np.uint16)).save(d / f"{role}.png")
            man["maps"][role] = {"file": f"{role}.png", "source": src.name}
            if role == "normal":
                man["normal_format"] = normal_format or normal_format_of(src.name) or "gl"
            continue
        if role in ("albedo", "normal"):
            im = im.convert("RGB")
            if im.size != (size, size):
                im = im.resize((size, size), Image.LANCZOS)
                notes.append(f"{role} resized to {size}")
            out = d / f"{role}.png"
            im.save(out)
        else:
            a = _grey(im)
            if a.shape != (size, size):
                a = np.asarray(Image.fromarray(a.astype(np.float32), "F").resize((size, size), Image.BILINEAR))
                notes.append(f"{role} resized to {size}")
            out = d / f"{role}.png"
            Image.fromarray(np.round(np.clip(a, 0, 1) * 65535).astype(np.uint16)).save(out)
        man["maps"][role] = {"file": out.name, "source": src.name}
        if role == "normal":
            man["normal_format"] = normal_format or normal_format_of(src.name) or man.get("normal_format", "gl")
        if role == "normal" and man.get("normal_format") == "dx" and sampler is None:
            pass
    (d / "pbr.json").write_text(json.dumps(man, indent=2), "utf-8")
    _MEMO.clear()
    return {"maps": sorted(man["maps"]), "normal_format": man.get("normal_format", "gl"), "notes": notes}


def triplanar_sampler(pos_m: np.ndarray, nrm: np.ndarray, tile_m: float, sharpness: float = 4.0):
    """Wrap a tiling picture around the mesh: three flat projections (along X, Y, Z) blended by how
    much each surface faces that axis. pos_m: (H, W, 3) metres, nrm: (H, W, 3) unit object normals.
    Returns f(picture (h, w, C) 0..1) -> (H, W, C), laid out on the mesh's UVs."""
    from scipy import ndimage

    t = max(float(tile_m), 1e-4)
    w = np.abs(nrm) ** sharpness
    w = w / np.maximum(w.sum(-1, keepdims=True), 1e-6)
    # (u along the picture's width, v up the picture) per projection
    planes = [(pos_m[..., 1], pos_m[..., 2]),   # facing X: Y across, Z up
              (pos_m[..., 0], pos_m[..., 2]),   # facing Y: X across, Z up
              (pos_m[..., 0], pos_m[..., 1])]   # facing Z: X across, Y up

    def sample(pic):
        h, wd, C = pic.shape
        out = np.zeros(pos_m.shape[:2] + (C,), np.float32)
        for k, (u, v) in enumerate(planes):
            col = (u / t) * wd
            row = (1.0 - (v / t)) * h
            for c in range(C):
                out[..., c] += w[..., k] * ndimage.map_coordinates(pic[..., c], [row, col], order=1,
                                                                   mode="grid-wrap")
        return out

    return sample


def _grey(im) -> np.ndarray:
    """0..1 float grey from any picture mode, keeping 16-bit precision."""
    if im.mode in ("I;16", "I;16B", "I;16L", "I"):
        a = np.asarray(im, np.float32)
        return a / (65535.0 if a.max() > 255 else 255.0)
    if im.mode == "F":
        a = np.asarray(im, np.float32)
        hi = float(a.max())
        return a / hi if hi > 1.0 else a
    if im.mode in ("RGB", "RGBA", "P", "LA", "CMYK", "YCbCr"):
        im = im.convert("RGB")
        return np.asarray(im, np.float32)[..., 0] / 255.0  # packed maps: R; plain grey: R == G == B
    return np.asarray(im.convert("L"), np.float32) / 255.0


# ------------------------------------------------------------------ derived scalars
_MEMO: dict = {}
LIGHT_UV = np.array([-0.45, 0.55, 0.70], np.float32)  # from the upper left of the texture, as painters light it


def _load(set_dir: Path, role: str, slot=None):
    from .maps import read_png

    f = pbr_dir(set_dir, slot) / f"{role}.png"
    if not f.exists():
        return None
    return read_png(f)


def _robust(x, q=98.0):
    s = float(np.percentile(np.abs(x), q))
    return x / max(s, 1e-6)


def _tangent_normal(set_dir: Path, man: dict, slot=None):
    """Unit tangent-space normal (x right, y up the texture, z out), from the normal map or the height."""
    n = _load(set_dir, "normal", slot)
    if n is not None:
        n = n[..., :3] * 2 - 1
        if man.get("normal_format", "gl") == "dx":
            n[..., 1] *= -1
    else:
        h = _load(set_dir, "height", slot)
        if h is None:
            return None
        h = h[..., 0]
        gy, gx = np.gradient(h)  # gy along rows (down the picture)
        k = 0.5 * h.shape[0] / 64.0  # a full 0..1 height over 1/64 of the texture is a 45 degree slope
        n = np.stack([-gx * k, gy * k, np.ones_like(h)], -1)
    n = n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-6)
    return n.astype(np.float32)


def scalar(set_dir: Path, name: str) -> np.ndarray:
    """One derived map, 0..1, at the stored size. KeyError if the map it needs was not imported."""
    from scipy import ndimage

    set_dir = Path(set_dir)
    name, _, slot = name.partition("@")
    slot = slot or None
    f = pbr_dir(set_dir, slot) / "pbr.json"
    stamp = f.stat().st_mtime_ns if f.exists() else 0
    key = (str(set_dir), name, slot, stamp)
    if key in _MEMO:
        return _MEMO[key]
    man = read_manifest(set_dir, slot)
    base = name[4:] if name.startswith("pbr_") else name
    _ld = lambda role: _load(set_dir, role, slot)  # noqa: E731

    def need(role):
        v = _ld(role)
        if v is None:
            raise KeyError(f"pbr_{base} needs a {role} map; import it with hp pbr import")
        return v[..., 0]

    if base in ("ao", "height", "roughness", "metallic"):
        v = need(base)
    elif base == "occlusion":
        v = 1 - need("ao")
    elif base == "gloss":
        v = 1 - need("roughness")
    elif base == "shine":
        parts = [1 - _ld("roughness")[..., 0] if _ld("roughness") is not None else None,
                 _ld("metallic")[..., 0] if _ld("metallic") is not None else None]
        parts = [p for p in parts if p is not None]
        if not parts:
            raise KeyError("pbr_shine needs a roughness or metallic map")
        v = np.maximum.reduce(parts)
    elif base in ("ridge", "groove"):
        h = _ld("height")
        if h is not None:
            h = h[..., 0]
            sigma = max(1.0, h.shape[0] / 256.0)
            d = h - ndimage.gaussian_filter(h, sigma * 3, mode="wrap")
        else:
            n = _tangent_normal(set_dir, man, slot)
            if n is None:
                raise KeyError(f"pbr_{base} needs a height or normal map")
            # divergence of the normal's slope: > 0 on domes and ridges, < 0 in grooves
            d = np.gradient(n[..., 0], axis=1) - np.gradient(n[..., 1], axis=0)
            d = ndimage.gaussian_filter(d, max(0.7, n.shape[0] / 1024.0), mode="wrap")
        d = _robust(d)
        v = np.clip(d if base == "ridge" else -d, 0, 1)
    elif base in ("lit", "shade"):
        n = _tangent_normal(set_dir, man, slot)
        if n is None:
            raise KeyError(f"pbr_{base} needs a normal or height map")
        L = LIGHT_UV / np.linalg.norm(LIGHT_UV)
        d = (n * L).sum(-1) - L[2]  # 0 on a flat surface
        d = _robust(d)
        v = np.clip(d if base == "lit" else -d, 0, 1)
    else:
        raise KeyError(name)
    v = np.ascontiguousarray(v, np.float32)
    v.setflags(write=False)
    _MEMO[key] = v
    return v


# ------------------------------------------------------------------ layer recipe
def layer_prefix(slot=None) -> str:
    return f"PBR {slot}:" if slot else "PBR:"


def recipe(maps: set, strength: float = 1.0, slot=None) -> list[dict]:
    """The tone layers to build for the maps present. Each is a layer spec for Stack.insert_many."""
    s = float(strength)
    has_detail = bool({"normal", "height"} & maps)
    out = []
    pre = layer_prefix(slot)
    at = f"@{slot}" if slot else ""

    def tone(name, source, levels, steps, amount, tint_role, tint, opacity=1.0):
        out.append({"ltype": "tone", "name": f"{pre} {name}", "opacity": opacity,
                    "params": {"source": source, "levels": levels, "steps": steps,
                               "amount": round(amount * s, 3), "tint_role": tint_role, "tint": tint}})

    if "ao" in maps:
        tone("bóng khe (AO)", f"pbr_occlusion{at}", [0.12, 0.75], 3, -0.45, "shadow", 0.55)
    if has_detail:
        tone("mặt tối chi tiết", f"pbr_shade{at}", [0.08, 0.55], 2, -0.30, "shadow", 0.45)
        tone("mặt sáng chi tiết", f"pbr_lit{at}", [0.08, 0.55], 2, 0.22, "light", 0.40)
        tone("khe sâu", f"pbr_groove{at}", [0.40, 0.95], 2, -0.35, "cavity", 0.50)
        tone("sáng mép", f"pbr_ridge{at}", [0.30, 0.80], 2, 0.38, "edge", 0.50)
    if "metallic" in maps:
        tone("kim loại tối", f"pbr_metallic{at}", [0.3, 0.7], 1, -0.30, "cavity", 0.30)
    if ("roughness" in maps or "metallic" in maps) and has_detail:
        tone("điểm bóng", {"op": "multiply", "inputs": [{"bake": f"pbr_shine{at}", "levels": [0.35, 0.85]},
                                                       {"bake": f"pbr_lit{at}", "levels": [0.05, 0.45]}]},
             [0.25, 0.65], 1, 0.60, "edge", 0.30)
    elif "roughness" in maps or "metallic" in maps:
        tone("điểm bóng", f"pbr_shine{at}", [0.55, 0.9], 1, 0.30, "edge", 0.30, 0.6)
    return out
