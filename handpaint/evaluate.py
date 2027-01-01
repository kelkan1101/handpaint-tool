"""Evaluate a layer stack into an albedo texture (CPU, numpy, UV space).

All colour work is in sRGB values 0..1, the way a painter mixes on the palette.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .maps import Bakes
from .project import HPError
from .stack import ROLES, parse_hex
from .style import effective_params, pattern_scale, warmth_tint

BAKE_SCALARS = ["ao", "curvature", "convex", "concave", "thickness", "height", "pos_x", "pos_y",
                "pos_z", "up"]
COMBINE = ["multiply", "add", "subtract", "max", "min"]


# ------------------------------------------------------------------ helpers
def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / max(e1 - e0, 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


def levels(x, lo, hi, gamma=1.0):
    t = np.clip((x - lo) / max(hi - lo, 1e-6), 0, 1)
    return t ** (1.0 / max(gamma, 1e-3)) if gamma != 1.0 else t


def role_image(stack_data, materials, mid, role):
    lut = np.array([parse_hex(stack_data["palettes"].get(m, {}).get(role, "#ff00ff"))
                    for m in materials], np.float32)
    return lut[np.clip(mid, 0, len(lut) - 1)]


def blend(base, top, mode):
    if mode == "normal":
        return top
    if mode == "multiply":
        return base * top
    if mode == "screen":
        return 1 - (1 - base) * (1 - top)
    if mode == "add":
        return np.clip(base + top, 0, 1)
    if mode == "overlay":
        return np.where(base < 0.5, 2 * base * top, 1 - 2 * (1 - base) * (1 - top))
    if mode == "soft_light":
        return (1 - 2 * top) * base * base + 2 * top * base
    if mode == "color":
        # keep base luminance, take top hue/saturation
        lum = lambda c: (c * np.array([0.299, 0.587, 0.114], np.float32)).sum(-1, keepdims=True)
        return np.clip(top + (lum(base) - lum(top)), 0, 1)
    raise HPError("unknown_blend", mode)


# ------------------------------------------------------------------ masks
def validate_mask(m, materials):
    if not isinstance(m, dict):
        raise HPError("bad_mask", "a mask is a JSON object")
    from . import mask_nodes
    if mask_nodes.validate(m):
        return
    if "bake" in m:
        if m["bake"] not in BAKE_SCALARS:
            raise HPError("bad_mask", f"unknown bake source '{m['bake']}'", known=BAKE_SCALARS)
    elif "material" in m:
        mats = m["material"] if isinstance(m["material"], list) else [m["material"]]
        bad = [x for x in mats if x not in materials]
        if bad:
            raise HPError("bad_mask", f"unknown material(s) {bad}", known=materials)
    elif "op" in m:
        if m["op"] not in COMBINE:
            raise HPError("bad_mask", f"unknown combine op '{m['op']}'", known=COMBINE)
        for x in m.get("inputs", []):
            validate_mask(x, materials)
    elif "value" in m:
        pass
    else:
        raise HPError("bad_mask", "mask needs one of: bake, material, op, value, noise, alpha, layer")


def mask_value(m, bakes: Bakes, materials, ctx=None):
    if m is None:
        return None
    from . import mask_nodes
    own = mask_nodes.source(m, bakes, ctx)
    filt = (lambda x: mask_nodes.apply_filters(x, m, bakes, ctx)) if m.get("filter") else (lambda x: x)
    if own is not None:
        lo, hi = m.get("levels", [0.0, 1.0])
        v = levels(filt(own), lo, hi, m.get("gamma", 1.0))
    elif "bake" in m:
        v = filt(bakes.scalar(m["bake"]))
        lo, hi = m.get("levels", [0.0, 1.0])
        v = levels(v, lo, hi, m.get("gamma", 1.0))
    elif "material" in m:
        mats = m["material"] if isinstance(m["material"], list) else [m["material"]]
        idx = [materials.index(x) for x in mats]
        v = filt(np.isin(bakes.material_index(), idx).astype(np.float32))
    elif "op" in m:
        vals = [mask_value(x, bakes, materials, ctx) for x in m["inputs"]]
        v = vals[0]
        for w in vals[1:]:
            v = {"multiply": v * w, "add": v + w, "subtract": v - w,
                 "max": np.maximum(v, w), "min": np.minimum(v, w)}[m["op"]]
        v = filt(np.clip(v, 0, 1))
        if "levels" in m:
            lo, hi = m["levels"]
            v = levels(v, lo, hi, m.get("gamma", 1.0))
    else:
        v = np.full((bakes.size, bakes.size), float(m["value"]), np.float32)
    if m.get("invert"):
        v = 1 - v
    if m.get("steps"):
        q = int(m["steps"])
        v = np.round(v * q) / q
    return v.astype(np.float32)


def _bake_scalar(bakes, name):
    try:
        return bakes.scalar(name)
    except (KeyError, FileNotFoundError) as e:
        raise HPError("missing_map", f"map '{name}' is not available: {e}")


def tone_layer(p, bakes, materials, below, role, H, W, ctx=None):
    """Paint light or shadow into the colours below from a map (usually a PBR map), in flat steps.
    amount > 0 lightens toward white, < 0 darkens; tint pulls the result toward a palette role,
    so shadows go cool/brown and lights go warm the way they are painted by hand."""
    src = p.get("source")
    if isinstance(src, dict):
        v = mask_value(src, bakes, materials, ctx)
    else:
        v = _bake_scalar(bakes, str(src))
    lo, hi = p.get("levels") or [0.0, 1.0]
    v = levels(np.asarray(v, np.float32), lo, hi, p.get("gamma", 1.0))
    if p.get("steps"):
        q = int(p["steps"])
        v = np.round(v * q) / q
    amt = float(p.get("amount", 0.0))
    if amt >= 0:
        target = below + (1 - below) * amt
    else:
        target = below * (1 + amt)
    t = float(p.get("tint", 0.0))
    if t > 0:
        lum = lambda c: (c * np.array([0.299, 0.587, 0.114], np.float32)).sum(-1, keepdims=True)
        rc = role(p.get("tint_role") or ("shadow" if amt < 0 else "light"))
        tinted = rc * (lum(target) / np.maximum(lum(rc), 1e-3))
        target = target + (np.clip(tinted, 0, 1) - target) * t
    rgb = below + (np.clip(target, 0, 1) - below) * v[..., None]
    return rgb.astype(np.float32), np.ones((H, W), np.float32)


# ------------------------------------------------------------------ generators
def _uv_noise(size, seed, sigma):
    """Smooth 0..1 noise in texture space (for ink breakup only)."""
    from scipy import ndimage

    rng = np.random.default_rng(seed)
    n = ndimage.gaussian_filter(rng.random((size, size), np.float32), sigma, mode="wrap")
    n = (n - n.min()) / max(float(n.max() - n.min()), 1e-6)
    return n.astype(np.float32)


def _region_ctx(ctx, bakes, materials):
    """Region map, joint distances and stroke data, computed once per evaluation."""
    if ctx is None or ctx.get("lineart") is None:
        raise HPError("no_lineart", "this layer needs line art; run hp lineart generate")
    if "regions" not in ctx:
        from .lineart import region_map

        la = ctx["lineart"]
        reg, dist = region_map(bakes, la, materials, la.data["bbox_min"], la.data["bbox_size"],
                               pattern_scale(ctx.get("knobs")))
        ctx["regions"], ctx["joint_dist"] = reg, dist
    return ctx


def _noise_ctx(ctx, bakes):
    """Noise over the UV layout from baked positions in metres."""
    if ctx is None:
        ctx = {}
    if "noise" not in ctx:
        from .noise import NoiseField

        bmin = np.array(ctx.get("bbox_min", [0, 0, 0]), np.float32)
        bsize = np.array(ctx.get("bbox_size", [1, 1, 1]), np.float32)
        P = bakes.raw("position")[..., :3] * bsize + bmin
        valid = bakes.raw("id")[..., :3].sum(-1) > 0.02
        ctx["noise"] = NoiseField(P, valid)
        ctx["P_m"] = P
    return ctx["noise"]


def _hsv_shift(rgb, dh, ds, dv):
    import colorsys  # noqa: F401  (reference formula; vectorised below)

    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx, mn = rgb.max(-1), rgb.min(-1)
    v = mx
    d = mx - mn
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0)
    h = np.zeros_like(mx)
    m = d > 1e-6
    rc = np.where(m, (mx - r) / np.maximum(d, 1e-6), 0)
    gc = np.where(m, (mx - g) / np.maximum(d, 1e-6), 0)
    bc = np.where(m, (mx - b) / np.maximum(d, 1e-6), 0)
    h = np.where(r == mx, bc - gc, np.where(g == mx, 2.0 + rc - bc, 4.0 + gc - rc))
    h = np.where(m, (h / 6.0) % 1.0, 0)
    h = (h + dh) % 1.0
    s = np.clip(s * (1 + ds), 0, 1)
    v = np.clip(v * (1 + dv), 0, 1)
    i = np.floor(h * 6).astype(int) % 6
    f = h * 6 - np.floor(h * 6)
    p_, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    out = np.stack([np.choose(i, [v, q, p_, p_, t, v]), np.choose(i, [t, v, v, q, p_, p_]),
                    np.choose(i, [p_, p_, t, v, v, q])], -1)
    return out.astype(np.float32)


def gen_layer(layer, stack_data, bakes: Bakes, materials, below, ctx=None):
    """Return (rgb, alpha) for one layer, before mask and opacity."""
    t = layer["type"]
    knobs = (ctx or {}).get("knobs")
    p = effective_params(layer, knobs)
    mid = bakes.material_index()
    H = W = bakes.size
    role = lambda r: role_image(stack_data, materials, mid, r)

    if t == "fill":
        if p.get("color"):
            rgb = np.broadcast_to(np.array(parse_hex(p["color"]), np.float32), (H, W, 3)).copy()
        else:
            rgb = role(p.get("role", "base"))
        return rgb, np.ones((H, W), np.float32)

    if t == "base_palette":
        return role(p.get("role", "base")), np.ones((H, W), np.float32)

    if t == "form_light":
        n = bakes.normal()
        L = np.array(p["light_dir"], np.float32)
        L /= np.linalg.norm(L)
        lam = (n * L).sum(-1)
        w = float(p["wrap"])
        s = np.clip((lam + w) / (1 + w), 0, 1)                    # 0 dark side .. 1 facing the light
        if p.get("height_dark", 0) > 0:
            h = bakes.scalar("height")
            s = s * (1 - p["height_dark"] * (1 - h) ** 1.5)
        if p.get("bands", 0) >= 2:
            k = int(p["bands"])
            soft = float(p.get("band_softness", 0.35))
            f = s * (k - 1)
            base_i = np.floor(f)
            frac = f - base_i
            s = (base_i + smoothstep(0.5 - soft / 2, 0.5 + soft / 2, frac)) / (k - 1)
        base, shadow, light = role("base"), role("shadow"), role("light")
        if knobs:
            # warmth: warm light and cool shadow at the cool end, warmer both at the warm end
            shadow = np.clip(shadow * np.array(warmth_tint(knobs, 0.12), np.float32), 0, 1)
            light = np.clip(light * np.array(warmth_tint(knobs, 0.06), np.float32), 0, 1)
        dark_t = smoothstep(0.0, 0.5, s)[..., None]                 # shadow -> base
        lit_t = smoothstep(0.5, 1.0, s)[..., None]                  # base -> light
        dark = shadow + (base - shadow) * (1 - p["shadow_amount"] * (1 - dark_t))
        rgb = np.where(s[..., None] < 0.5, dark, base + (light - base) * lit_t * p["light_amount"])
        if p.get("keep_colors", True):
            # light the colours already painted (region colours, fills) instead of repainting the palette
            rgb = np.clip(below * (rgb / np.maximum(base, 0.02)), 0, 1)
        return rgb.astype(np.float32), np.ones((H, W), np.float32)

    if t == "cavity":
        a = p["ao_weight"] * (1 - bakes.scalar("ao")) + p["curv_weight"] * bakes.scalar("concave")
        lo, hi = p["levels"]
        a = levels(a, lo, hi, p.get("gamma", 1.0))
        if p.get("breakup", 0) > 0:
            n = _noise_ctx(ctx, bakes).get(p.get("breakup_scale", 0.05), 2, 41)
            a = a * (1 - p["breakup"] * smoothstep(0.35, 0.75, n))
        return role(p.get("role", "cavity")), a

    if t == "edge_highlight":
        cv = bakes.scalar("convex")
        a = smoothstep(p["threshold"], p["threshold"] + p["softness"], cv)
        if p.get("up_bias", 0) > 0:
            up = bakes.scalar("up")
            a = a * (1 - p["up_bias"] + p["up_bias"] * smoothstep(0.2, 0.9, up + 0.3))
        if p.get("gamma", 1.0) != 1.0:
            a = a ** (1 / p["gamma"])
        if p.get("breakup", 0) > 0:
            n = _noise_ctx(ctx, bakes).get(p.get("breakup_scale", 0.04), 2, 43)
            a = a * (1 - p["breakup"] * smoothstep(0.4, 0.7, n))
        return role(p.get("role", "edge")), a.astype(np.float32)

    if t == "region_fill":
        from .lineart import _rand01

        c = _region_ctx(ctx, bakes, materials)
        reg = c["regions"]
        ok = reg >= 0
        ids, inv = np.unique(reg[ok], return_inverse=True)
        lo, hi = ids & 0xFFFFFFFF, ids >> 32
        seed = int(p.get("seed", 3))
        r1 = _rand01(lo, hi, seed=seed) - 0.5
        r2 = _rand01(lo, hi, seed=seed + 1) - 0.5
        r3 = _rand01(lo, hi, seed=seed + 2) - 0.5
        rgb = role(p.get("role", "base")).copy()
        flat = rgb[ok]
        flat = _hsv_shift(flat, (r1 * 2 * p["hue_var"])[inv], (r3 * 2 * p["sat_var"])[inv],
                          (r2 * 2 * p["value_var"])[inv])
        rgb[ok] = flat
        # per-region overrides: a colour, or a palette role of that region's material
        ov = c["lineart"].overrides()
        if ov:
            for name, o in ov.items():
                if not (o.get("color") or o.get("role")):
                    continue
                sel = reg == int(name[1:], 16)
                if not sel.any():
                    continue
                if o.get("color"):
                    rgb[sel] = np.array(parse_hex(o["color"]), np.float32)
                else:
                    rgb[sel] = role(o["role"])[sel]
        a = np.ones((H, W), np.float32)
        return rgb.astype(np.float32), a

    if t == "lineart":
        from .lineart import raster_strokes

        c = _region_ctx(ctx, bakes, materials)
        la = c["lineart"]
        src = set(p.get("sources", []))
        size = bakes.size
        scale = size / 1024.0
        noise = _uv_noise(size, int(p.get("seed", 7)), 6 * scale)
        ink = np.zeros((H, W), np.float32)
        kinds = [k for k in ("hard_edge", "material_border", "open_edge") if k in src]
        if kinds:
            ink = raster_strokes(la.data["strokes"], size, p["width_px"] * scale, kinds=kinds,
                                 edges=p.get("edges", "all"), taper_px=p.get("taper_px", 6) * scale)
        if "pattern" in src:
            d_px = c["joint_dist"] * float(c.get("px_per_m", 200.0))
            w = p["pattern_width_px"] * scale * (1 + p.get("wobble", 0) * (noise - 0.5) * 1.6)
            pat = np.clip(w / 2 + 0.5 - d_px, 0, 1)
            pat[~np.isfinite(c["joint_dist"])] = 0
            merged = any(o.get("merge_into") for o in la.overrides().values())
            if merged:
                # keep joint ink only where two different regions meet, so merged stones lose their joint
                from scipy import ndimage

                reg = np.where(c["regions"] < 0, np.int64(-1), c["regions"])
                k = int(np.ceil(p["pattern_width_px"] * scale)) * 2 + 3
                hi = ndimage.maximum_filter(reg, size=k)
                lo = ndimage.minimum_filter(np.where(reg < 0, np.iinfo(np.int64).max, reg), size=k)
                pat = pat * ((hi != reg) | (lo != reg))
            ink = np.maximum(ink, pat)
        if p.get("breakup", 0) > 0:
            n2 = _uv_noise(size, int(p.get("seed", 7)) + 11, 2.5 * scale)
            ink = ink * (1 - p["breakup"] * smoothstep(0.55, 0.85, n2))
        return role(p.get("role", "ink")), ink.astype(np.float32)

    if t == "color_variation":
        nf = _noise_ctx(ctx, bakes)
        sc, oc, sd = p["scale"], p.get("octaves", 3), int(p.get("seed", 11))
        nv = nf.get(sc, oc, sd) - 0.5
        ns = nf.get(sc * 1.3, oc, sd + 1) - 0.5
        nh = nf.get(sc * 1.7, max(oc - 1, 1), sd + 2) - 0.5
        rgb = _hsv_shift(below, nh * 2 * p["hue_amount"], ns * 2 * p["sat_amount"], nv * 2 * p["value_amount"])
        return rgb, np.ones((H, W), np.float32)

    if t == "contact_shadow":
        ao = bakes.scalar("ao")
        a = levels(1 - ao, p["levels"][0], p["levels"][1], p.get("gamma", 1.0))
        if p.get("up_weight", 0) > 0:
            up = np.clip(bakes.normal()[..., 2], 0, 1)
            a = a * (1 - p["up_weight"] + p["up_weight"] * up)
        if p.get("joint_weight", 0) > 0 and ctx and ctx.get("lineart") is not None:
            c = _region_ctx(ctx, bakes, materials)
            d_px = c["joint_dist"] * float(c.get("px_per_m", 200.0))
            j = 1 - smoothstep(0, p.get("joint_px", 6.0) * bakes.size / 1024, d_px)
            j[~np.isfinite(c["joint_dist"])] = 0
            a = np.maximum(a, j * p["joint_weight"])
        return role(p.get("role", "shadow")), np.clip(a * p["strength"], 0, 1).astype(np.float32)

    if t == "wear":
        nf = _noise_ctx(ctx, bakes)
        n = nf.get(p["noise_scale"], 3, int(p.get("seed", 21)))
        m = smoothstep(0.05, 0.35, bakes.scalar("convex")) * p.get("edge", 1.0)
        if p.get("joint", 0) > 0 and ctx and ctx.get("lineart") is not None:
            c = _region_ctx(ctx, bakes, materials)
            d_px = c["joint_dist"] * float(c.get("px_per_m", 200.0))
            jm = 1 - smoothstep(0, p.get("joint_px", 7.0) * bakes.size / 1024, d_px)
            jm[~np.isfinite(c["joint_dist"])] = 0
            m = np.maximum(m, jm * p["joint"])
        if p.get("top_bias", 0) > 0:
            up = np.clip(bakes.normal()[..., 2], 0, 1)
            m = m * (1 - p["top_bias"] + p["top_bias"] * (0.4 + 0.6 * up))
        if p.get("cavity", 0) > 0:
            # hollows: low AO and concave spots, where dirt and rust collect
            cav = np.maximum(smoothstep(0.15, 0.55, 1 - bakes.scalar("ao")),
                             smoothstep(0.05, 0.35, bakes.scalar("concave")))
            m = np.maximum(m, cav * p["cavity"])
        if p.get("bottom", 0) > 0:
            z = bakes.raw("position")[..., 2]
            m = np.maximum(m, (1 - smoothstep(0.0, 0.35, z)) * p["bottom"])
        if p.get("drip", 0) > 0:
            # thin streaks hanging below each horizontal seam (every drip_period metres), walls only
            from .lineart import _rand01, plane_coords

            nn = bakes.normal()
            pos = ctx["P_m"] if ctx and "P_m" in ctx else bakes.raw("position")[..., :3]
            _, ss, tt = plane_coords(nn, pos)
            P = float(p.get("drip_period", 0.45))
            col = np.floor(ss / 0.03).astype(np.int64)
            seed = int(p.get("seed", 21)) + 5
            present = (_rand01(col, seed=seed) < 0.35).astype(np.float32)
            length = 0.05 + 0.25 * _rand01(col, seed=seed + 1)
            below = (1.0 - np.mod(tt / P, 1.0)) * P            # metres down from the seam above
            streak = present * (1 - smoothstep(0.0, 1.0, below / length))
            wall = smoothstep(0.6, 0.9, 1 - np.abs(nn[..., 2]))
            m = np.maximum(m, streak * wall * p["drip"])
        x = m * 0.7 + n * 0.6
        a = smoothstep(p["threshold"], p["threshold"] + p["softness"], x) * p["amount"]
        return role(p.get("role", "wear")), np.clip(a, 0, 1).astype(np.float32)

    if t == "brush_breakup":
        from .lineart import plane_coords

        nf = _noise_ctx(ctx, bakes)
        P = ctx["P_m"]
        ax, s_, t_ = plane_coords(bakes.normal(), P)
        L = float(p.get("length", 5.0))
        if p.get("direction", "horizontal") == "vertical":
            s_, t_ = t_, s_
        Q = np.stack([s_ / L, t_, ax.astype(np.float32) * 7.31], -1)[nf.valid]
        n = nf.get(p["scale"], 2, int(p.get("seed", 31)), P=Q)
        dab = nf.get(p["scale"] * 2.5, 2, int(p.get("seed", 31)) + 5)
        k = (n - 0.5) * 2 * (1 - p.get("dab", 0.4)) + (dab - 0.5) * 2 * p.get("dab", 0.4)
        if p.get("levels", 0) >= 2:
            q = int(p["levels"])
            k = np.round(k * q) / q
        rgb = np.clip(below * (1 + p["amount"] * k)[..., None], 0, 1)
        return rgb.astype(np.float32), np.ones((H, W), np.float32)

    if t == "color_light":
        return color_light(p, bakes, below, role, ctx, H, W)

    if t == "tone":
        return tone_layer(p, bakes, materials, below, role, H, W, ctx)

    if t == "image":
        img = load_layer_image(p.get("file", ""), (ctx or {}).get("set_dir"), H, W)
        kind = p.get("kind", "color")
        if kind == "light":
            # frozen color_light: the PNG holds ratio / 2, so 0.5 grey leaves the paint as it is
            return np.clip(below * img[..., :3] * 2.0, 0, 1).astype(np.float32), np.ones((H, W), np.float32)
        if kind == "mask":
            c, fb = role(p.get("role", "base")), float(p.get("from_below", 0.0))
            c = c * (1 - fb) + np.clip(below * float(p.get("below_gain", 1.0)), 0, 1) * fb
            return c.astype(np.float32), img[..., 0].astype(np.float32)
        a = img[..., 3] if kind == "rgba" else np.ones((H, W), np.float32)
        return img[..., :3].copy(), a.astype(np.float32)

    if t in ("gradient_map", "thickness_glow", "slope_blur", "stylize", "final_pass"):
        from . import finish

        if t == "gradient_map":
            return finish.gradient_map(p, bakes, below, role, H, W)
        if t == "thickness_glow":
            return finish.thickness_glow(p, bakes, below, role, H, W, light_dir)
        if t == "slope_blur":
            _noise_ctx(ctx, bakes)
            return finish.slope_blur(p, bakes, materials, role, ctx, H, W,
                                      lambda m, b, mt: mask_value(m, b, mt, ctx), _noise_ctx)
        if t == "stylize":
            return finish.stylize(p, bakes, below, H, W)
        return finish.final_pass(p, bakes, below, role, ctx, H, W, _noise_ctx)

    if t in ("material_blend", "crack_lines"):
        from . import border, cracks
        from .project import Project

        sd = Path(ctx["set_dir"])
        project = Project.open(str(sd.parents[1]))
        if t == "material_blend":
            return border.layer(p, lambda: _gen_ctx(ctx), project, sd.name, bakes, materials, below)
        return cracks.layer(p, lambda: _gen_ctx(ctx), project, sd.name, bakes, below)

    if t == "paint":
        from .paint import paint_layer

        nf = _noise_ctx(ctx, bakes)
        noise = nf.get(0.03, 2, int(p.get("seed", 41)))
        return paint_layer(p, ctx["P_m"], nf.valid, H, role, noise, _normals(bakes, ctx), _proj_root(ctx))

    raise HPError("unknown_layer_type", f"cannot evaluate layer type '{t}'")


def _gen_ctx(ctx):
    """The generators' view of the set (repaired positions, mesh), once per evaluate."""
    if ctx.get("_gctx") is None:
        from .generators import Ctx
        from .project import Project
        sd = Path(ctx["set_dir"])
        ctx["_gctx"] = Ctx(Project.open(str(sd.parents[1])), sd.name)
    return ctx["_gctx"]


_IMG_CACHE: dict = {}


def load_layer_image(rel, set_dir, H, W):
    """RGBA 0..1 float, resized to the bake size. Files live under sets/<set>/images/."""
    from pathlib import Path
    from PIL import Image

    if not rel or set_dir is None:
        raise HPError("no_image", "image layer has no file")
    f = (Path(set_dir) / rel).resolve()
    if Path(set_dir).resolve() not in f.parents:
        raise HPError("bad_image_path", "image layer file must be inside the set folder")
    if not f.exists():
        raise HPError("no_image", f"image file {rel} is missing")
    key = (str(f), f.stat().st_mtime_ns, H, W)
    if key not in _IMG_CACHE:
        if len(_IMG_CACHE) > 8:
            _IMG_CACHE.clear()
        im = Image.open(f).convert("RGBA")
        if im.size != (W, H):
            im = im.resize((W, H), Image.LANCZOS)
        _IMG_CACHE[key] = np.asarray(im, np.float32) / 255.0
    return _IMG_CACHE[key]


def light_dir(azimuth, elevation):
    az, el = np.radians(float(azimuth)), np.radians(float(elevation))
    return np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)], np.float32)


def color_light_parts(p, bakes, role, ctx, H, W):
    """(lit ratio rgb, line alpha, line rgb) for a color_light layer.
    The ratio is what the layers below are multiplied by; the line is painted over the result."""
    n = bakes.normal()
    L = light_dir(p["azimuth"], p["elevation"])
    lam = (n * L).sum(-1)
    w = float(p["wrap"])
    s_raw = np.clip((lam + w) / (1 + w), 0, 1)
    k = int(p.get("bands") or 0)
    s = s_raw
    if k >= 2:
        soft = float(p.get("softness", 0.12))
        f = s_raw * (k - 1)
        i = np.floor(f)
        s = (i + smoothstep(0.5 - soft / 2, 0.5 + soft / 2 + 1e-4, f - i)) / (k - 1)
    lc = np.array(parse_hex(p.get("light_color") or "#ffffff"), np.float32)
    sc = np.array(parse_hex(p.get("shadow_color") or "#000000"), np.float32)
    lit_t = (smoothstep(0.5, 1.0, s) * float(p["light_amount"]))[..., None]
    dark_t = ((1 - smoothstep(0.0, 0.5, s)) * float(p["shadow_amount"]))[..., None]
    # lit: towards the light colour (screen-like, keeps the paint's hue); dark: multiply by the shadow colour
    lit = 1 + (lc * 1.6 - 1) * lit_t
    dark = 1 + (sc - 1) * dark_t
    ratio = (lit * dark).astype(np.float32)

    line_a = np.zeros((H, W), np.float32)
    if p.get("line") and k >= 2:
        # distance in texels to each step boundary, from one-sided gradients so UV seams make no lines
        def onesided(a, axis):
            fwd = np.diff(a, axis=axis, append=np.take(a, [-1], axis=axis))
            bwd = np.diff(a, axis=axis, prepend=np.take(a, [0], axis=axis))
            return np.where(np.abs(fwd) < np.abs(bwd), fwd, bwd)
        valid = bakes.raw("id")[..., :3].sum(-1) > 0.02
        f = s_raw * (k - 1)
        g = np.hypot(onesided(f, 0), onesided(f, 1))
        g = np.where(g > 0.25, np.nan, g)  # a jump: seam or silhouette, not a boundary
        scale = W / 1024.0
        width = float(p["line_width_px"]) * scale
        jit = float(p.get("line_jitter", 0))
        if jit > 0:
            nz = _noise_ctx(ctx, bakes).get(float(p.get("line_scale", 0.3)), 2, int(p.get("seed", 51)))
            width = width * np.maximum(0.08, 1 + jit * 0.92 * np.clip((nz * 2 - 1) * 1.6, -1, 1))
        steps = range(k - 1) if p.get("line_all_steps") else [0]
        for b in steps:
            d = np.abs(f - (b + 0.5)) / np.maximum(g, 1e-5)
            d = np.where(np.isnan(d), 1e9, d)
            t = np.clip((d - (width * 0.5 - 0.75)) / 1.5, 0, 1)
            a = 1 - t * t * (3 - 2 * t)
            line_a = np.maximum(line_a, a)
        line_a = np.where(valid, line_a, 0).astype(np.float32) * float(p.get("line_opacity", 0.85))
    line_rgb = np.array(parse_hex(p["line_color"]), np.float32) if p.get("line_color") else role("ink")
    if line_rgb.ndim == 1:
        line_rgb = np.broadcast_to(line_rgb, (H, W, 3))
    return ratio, line_a, line_rgb


def color_light(p, bakes, below, role, ctx, H, W):
    ratio, la, lrgb = color_light_parts(p, bakes, role, ctx, H, W)
    rgb = np.clip(below * ratio, 0, 1)
    rgb = rgb + (lrgb - rgb) * la[..., None]
    return rgb.astype(np.float32), np.ones((H, W), np.float32)


def _material_overrides(layer, stack_data, bakes, materials, below, ctx, rgb, a):
    """A layer can carry material_params {material: {param: value, "enabled": bool}}, set by a
    Material Library entry: those materials get the layer computed again with their own values."""
    mp = layer.get("material_params") or {}
    if not mp:
        return rgb, a
    mid = bakes.material_index()
    a = np.broadcast_to(a, mid.shape).astype(np.float32)
    for mname, over in mp.items():
        if mname not in materials:
            continue
        sel = mid == materials.index(mname)
        if not sel.any():
            continue
        if over.get("enabled", True) is False:
            a = np.where(sel, 0.0, a)
            continue
        params = {k: v for k, v in over.items() if k != "enabled"}
        if not params:
            continue
        l2 = {**layer, "params": {**layer["params"], **params}}
        r2, a2 = gen_layer(l2, stack_data, bakes, materials, below, ctx)
        rgb = np.where(sel[..., None], r2, rgb)
        a = np.where(sel, np.broadcast_to(a2, mid.shape), a)
    return rgb.astype(np.float32), a.astype(np.float32)


def _normals(bakes, ctx):
    if ctx.get("_N") is None:
        ctx["_N"] = bakes.normal()
    return ctx["_N"]


def _proj_root(ctx):
    sd = ctx.get("set_dir")
    return Path(sd).parents[1] if sd else None


def layer_carve(layer, bakes, ctx):
    """Alpha multiplier from the layer's carve strokes, or None."""
    if not layer.get("carve"):
        return None
    from .paint import carve_alpha

    nf = _noise_ctx(ctx, bakes)
    noise = nf.get(0.03, 2, 43)
    return carve_alpha(layer["carve"], ctx["P_m"], nf.valid, bakes.size, noise, _normals(bakes, ctx), _proj_root(ctx))


# layers that bring colour in (pictures, palette fills, strokes): applied as they are, padding included
SOURCE_TYPES = {"image", "fill", "base_palette", "region_fill", "paint"}


def _padding_source(bakes, ctx):
    """(outside mask, rows, cols): for every pixel outside the UV islands, its nearest island pixel.
    None when no id bake tells where the islands are."""
    if "_near" in ctx:
        return ctx["_near"]
    near = None
    try:
        cover = bakes.raw("id")[..., :3].sum(-1) > 0.02
    except Exception:  # noqa: BLE001  (no id map baked)
        cover = None
    if cover is not None and cover.any() and not cover.all():
        from scipy.ndimage import distance_transform_edt
        _, (iy, ix) = distance_transform_edt(~cover, return_indices=True)
        outside = ~cover
        near = (outside, iy[outside], ix[outside])
    ctx["_near"] = near
    return near


def _brings_colour(layer):
    """True for a layer that brings colour in, padding included. A baked colour light is an image of light,
    so it shades like the live layer it came from."""
    if layer["type"] not in SOURCE_TYPES:
        return False
    return not (layer["type"] == "image" and layer.get("params", {}).get("kind") in ("light", "mask"))


_GREY = np.array([0.299, 0.587, 0.114], np.float32)


def evaluate(stack_data, bakes: Bakes, materials, keep_steps=False, solo=None, ctx=None):
    """Composite the stack. Returns (rgb, steps) where steps is [(layer, rgb_after)]."""
    H = W = bakes.size
    ctx = ctx if ctx is not None else {}
    out = np.full((H, W, 3), 0.5, np.float32)
    steps = []
    skip = ctx.get("skip_types") or ()
    near = _padding_source(bakes, ctx)
    from .mask_nodes import layer_nodes
    read = {n["layer"] for l in stack_data["layers"] for n in layer_nodes(l)}      # layers whose cover a mask reads
    covers = ctx["covers"] = {}
    for layer in stack_data["layers"]:
        shown = layer.get("enabled", True) and layer["type"] not in skip and (solo is None or layer["id"] in solo)
        if not shown and layer["id"] not in read:
            continue
        rgb, a = gen_layer(layer, stack_data, bakes, materials, out, ctx)
        rgb, a = _material_overrides(layer, stack_data, bakes, materials, out, ctx, rgb, a)
        mv = mask_value(layer.get("mask"), bakes, materials, ctx)
        if mv is not None:
            a = a * mv
        cv = layer_carve(layer, bakes, ctx)
        if cv is not None:
            a = a * cv
        if layer["id"] in read:
            covers[layer["id"], "alpha"] = np.clip(a, 0, 1).astype(np.float32)
            own = rgb if layer["type"] != "image" or layer["params"].get("kind") != "light" else \
                load_layer_image(layer["params"].get("file", ""), ctx.get("set_dir"), H, W)[..., :3]
            covers[layer["id"], "grey"] = (own * _GREY).sum(-1).astype(np.float32)
            covers[layer["id"], "result"] = (out * _GREY).sum(-1)
        if not shown:
            continue
        a = (a * float(layer.get("opacity", 1.0)))[..., None]
        delta = (blend(out, rgb, layer.get("blend", "normal")) - out) * a
        if near is not None and not _brings_colour(layer):
            # outside the UV islands the bakes hold nothing, so a shading layer would paint the padding with
            # whatever empty bakes give (dark cavity, flat form). Carry each padding pixel the change made at
            # the nearest island pixel instead: the padding keeps its own colour (the BaseTex) and shades like
            # the island edge, so smaller mip levels do not pull a dark or dirty rim into the islands.
            outside, iy, ix = near
            delta[outside] = delta[iy, ix]
        out = np.clip(out + delta, 0, 1)
        if layer["id"] in read:
            covers[layer["id"], "result"] = (out * _GREY).sum(-1)
        if keep_steps:
            steps.append((layer, out.copy()))
    knobs = (ctx or {}).get("knobs")
    if knobs and float(knobs.get("warmth", 0.5)) != 0.5:
        out = np.clip(out * np.array(warmth_tint(knobs, 0.05), np.float32), 0, 1)
    return out, steps


def save_rgb(rgb, path):
    from PIL import Image

    Image.fromarray(np.round(np.clip(rgb, 0, 1) * 255).astype(np.uint8), "RGB").save(path)
