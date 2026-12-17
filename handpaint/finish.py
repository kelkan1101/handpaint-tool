"""Finishing layers from the hand-painted workflow: gradient map, thin-part glow, dirt streaks,
painterly filter and the final pass. Each takes the layers below and returns (rgb, alpha)."""
from __future__ import annotations

import numpy as np
from scipy import ndimage

from .project import HPError
from .stack import ROLES, parse_hex


# ------------------------------------------------------------------ OKLab
def _lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]], np.float32)
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]], np.float32)


def to_oklab(rgb):
    lms = _lin(np.asarray(rgb, np.float32)) @ _M1.T
    return np.cbrt(lms) @ _M2.T


def from_oklab(lab):
    lms = (np.asarray(lab, np.float32) @ np.linalg.inv(_M2).T) ** 3
    return _srgb(lms @ np.linalg.inv(_M1).T).astype(np.float32)


def luminance(rgb):
    return to_oklab(rgb)[..., 0]


# ------------------------------------------------------------------ helpers
def _valid(bakes):
    return bakes.raw("id")[..., :3].sum(-1) > 0.02


def _color(p, key, role, fallback_role):
    if p.get(key):
        return np.array(parse_hex(p[key]), np.float32)
    return role(fallback_role)


def _screen(base, top, t):
    out = 1 - (1 - base) * (1 - top)
    return base + (out - base) * t[..., None]


def validate_stops(stops):
    if stops is None:
        return
    if not isinstance(stops, list) or len(stops) < 2:
        raise HPError("bad_value", "stops must be a list of at least 2 [position, \"#rrggbb\"] pairs")
    for s in stops:
        if (not isinstance(s, (list, tuple)) or len(s) != 2 or not isinstance(s[0], (int, float))
                or not 0 <= s[0] <= 1 or not isinstance(s[1], str)):
            raise HPError("bad_value", "each stop is [position 0..1, \"#rrggbb\"]")
        parse_hex(s[1])


# ------------------------------------------------------------------ gradient map
AUTO_STOPS = [(0.0, "cavity"), (0.3, "shadow"), (0.6, "base"), (0.85, "light"), (1.0, "edge")]


def gradient_map(p, bakes, below, role, H, W):
    """Value (from the layers below, or a bake) mapped through colour stops, mixed in OKLab.
    With no stops each material uses its own palette: khe, tối, nền, sáng, cạnh."""
    src = p.get("source", "below")
    v = luminance(below) if src == "below" else bakes.scalar(src)
    lo, hi = p.get("levels", [0.0, 1.0])
    v = np.clip((v - lo) / max(hi - lo, 1e-4), 0, 1) ** float(p.get("gamma", 1.0))
    if p.get("stops"):
        stops = sorted(p["stops"], key=lambda s: s[0])
        pos = [float(s[0]) for s in stops]
        labs = [np.broadcast_to(to_oklab(np.array(parse_hex(s[1]), np.float32)), (H, W, 3)) for s in stops]
    else:
        pos = [s[0] for s in AUTO_STOPS]
        labs = [to_oklab(role(r)) for _, r in AUTO_STOPS]
    out = labs[0].copy()
    for i in range(len(pos) - 1):
        t = np.clip((v - pos[i]) / max(pos[i + 1] - pos[i], 1e-4), 0, 1)[..., None]
        seg = labs[i] + (labs[i + 1] - labs[i]) * t
        out = np.where((v >= pos[i])[..., None], seg, out)
    rgb = from_oklab(out)
    if p.get("keep_value"):
        # keep the brightness of the layers below, take only the colour
        lab = to_oklab(rgb)
        lab[..., 0] = to_oklab(below)[..., 0]
        rgb = from_oklab(lab)
    return rgb, np.ones((H, W), np.float32)


# ------------------------------------------------------------------ thin-part glow
def thickness_glow(p, bakes, below, role, H, W, light_dir):
    thin = bakes.scalar("thickness")                       # white = thin
    valid = _valid(bakes)
    if p.get("levels"):
        lo, hi = p["levels"]
    else:
        # the bake is relative to the AO distance, so take the thinnest part of this asset
        lo, hi = np.percentile(thin[valid], [70, 99.5]) if valid.any() else (0.5, 1.0)
    a = np.clip((thin - lo) / max(hi - lo, 1e-4), 0, 1) ** float(p.get("gamma", 1.5))
    facing = float(p.get("facing", 0.5))
    if facing > 0:
        n = bakes.normal()
        L = light_dir(p["azimuth"], p["elevation"])
        w = float(p.get("wrap", 0.5))
        back = np.clip((-(n * L).sum(-1) + w) / (1 + w), 0, 1)   # sides turned away from the light
        a = a * (1 - facing + facing * back)
    a = (a * float(p.get("amount", 0.6)) * valid).astype(np.float32)
    rgb = _color(p, "glow_color", role, "light")
    rgb = np.broadcast_to(rgb, (H, W, 3)).astype(np.float32)
    return rgb, a


# ------------------------------------------------------------------ dirt streaks
def _uv_dir_of(P, vec):
    """Per texel (dy, dx) step in texels that moves along +vec over the surface, and the world
    size of one texel. P is (H, W, 3) positions."""
    def onesided(a, axis):
        fwd = np.diff(a, axis=axis, append=np.take(a, [-1], axis=axis))
        bwd = np.diff(a, axis=axis, prepend=np.take(a, [0], axis=axis))
        return np.where(np.linalg.norm(fwd, axis=-1, keepdims=True) < np.linalg.norm(bwd, axis=-1, keepdims=True), fwd, bwd)
    Pu = onesided(P, 1)   # world change per texel to the right
    Pv = onesided(P, 0)   # world change per texel down
    a = (Pu * Pu).sum(-1); b = (Pu * Pv).sum(-1); c = (Pv * Pv).sum(-1)
    ru = (Pu * vec).sum(-1); rv = (Pv * vec).sum(-1)
    det = a * c - b * b
    det = np.where(np.abs(det) < 1e-14, np.inf, det)
    du = (c * ru - b * rv) / det
    dv = (a * rv - b * ru) / det
    n = np.hypot(du, dv)
    du = du / np.maximum(n, 1e-9); dv = dv / np.maximum(n, 1e-9)
    texel = np.sqrt(np.maximum(np.minimum(a, c), 1e-14))
    return dv.astype(np.float32), du.astype(np.float32), texel.astype(np.float32), n > 1e-9


# dirt starts in the creases and on the outer edges, where rain runs off
DEFAULT_DIRT_SOURCE = {"op": "max", "inputs": [{"bake": "concave", "levels": [0.15, 0.6]},
                                               {"bake": "convex", "levels": [0.25, 0.8]}]}


def slope_blur(p, bakes, materials, role, ctx, H, W, mask_value, noise_ctx):
    """Dirt from a source mask (cracks and corners by default) running down the form."""
    src = mask_value(p.get("source") or DEFAULT_DIRT_SOURCE, bakes, materials)
    nf = noise_ctx(ctx, bakes)
    P = ctx["P_m"]
    valid = nf.valid
    up = np.array([0, 0, 1.0 if p.get("direction", "down") == "down" else -1.0], np.float32)
    dy, dx, texel, ok = _uv_dir_of(P, up)
    scale = W / 1024.0
    length = float(p.get("length_px", 28)) * scale
    steps = max(2, int(p.get("steps", 14)))
    decay = float(p.get("decay", 0.9))
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    acc = src.copy()
    alive = (valid & ok).astype(np.float32)
    srcf, Pf, vf = src.ravel(), P.reshape(-1, 3), valid.ravel()
    lim2 = (texel * 2.5) ** 2
    for k in range(1, steps + 1):
        d = length * k / steps
        iy = np.clip(np.rint(yy + dy * d), 0, H - 1).astype(np.int32)
        ix = np.clip(np.rint(xx + dx * d), 0, W - 1).astype(np.int32)
        flat = (iy * W + ix).ravel()
        s = srcf[flat].reshape(H, W)
        # stop at UV seams and edges: the sample must sit about d texels away in the world too
        diff = Pf[flat].reshape(H, W, 3) - P
        dist2 = np.einsum("ijk,ijk->ij", diff, diff)
        cont = vf[flat].reshape(H, W) & (dist2 < lim2 * (d + 2) ** 2)
        alive = alive * cont
        acc = np.maximum(acc, s * alive * decay ** k)
    nz = nf.get(float(p.get("noise_scale", 0.15)), 2, int(p.get("seed", 61)), stretch=(1.0, 1.0, 0.2))
    br = float(p.get("noise", 0.5))
    acc = acc * np.clip(1 - br + br * 2 * nz, 0, 1)
    a = (np.clip(acc, 0, 1) * float(p.get("amount", 0.7)) * valid).astype(np.float32)
    rgb = _color(p, "color", role, p.get("role", "cavity"))
    return np.broadcast_to(rgb, (H, W, 3)).astype(np.float32), a


# ------------------------------------------------------------------ painterly filter
def _shift(a, dy, dx):
    pad = [(abs(dy), abs(dy)), (abs(dx), abs(dx))] + [(0, 0)] * (a.ndim - 2)
    b = np.pad(a, pad, mode="edge")
    H, W = a.shape[:2]
    return b[abs(dy) - dy: abs(dy) - dy + H, abs(dx) - dx: abs(dx) - dx + W]


def stylize(p, bakes, below, H, W):
    """Kuwahara filter: flat patches with crisp edges, like broad brush strokes."""
    r = max(1, int(round(float(p.get("radius_px", 4)) * W / 1024.0 / 2)))
    size = r + 1 if r % 2 == 0 else r + 2
    h = size // 2
    valid = _valid(bakes).astype(np.float32)
    lum = luminance(below)

    def box(x):
        return ndimage.uniform_filter(x, size=size, mode="nearest")
    wsum = box(valid) + 1e-6
    m = np.stack([box(below[..., i] * valid) for i in range(3)], -1) / wsum[..., None]
    ml = box(lum * valid) / wsum
    var = box(lum * lum * valid) / wsum - ml * ml
    best_var = np.full((H, W), np.inf, np.float32)
    out = below.copy()
    for sy in (-h, h):
        for sx in (-h, h):
            v = _shift(var, sy, sx)
            mm = _shift(m, sy, sx)
            pick = v < best_var
            best_var = np.where(pick, v, best_var)
            out = np.where(pick[..., None], mm, out)
    out = np.where(valid[..., None] > 0, out, below)
    return np.clip(out, 0, 1).astype(np.float32), np.ones((H, W), np.float32)


# ------------------------------------------------------------------ final pass
def final_pass(p, bakes, below, role, ctx, H, W, noise_ctx):
    rgb = below.copy()
    h = bakes.scalar("height")
    n = bakes.normal()
    valid = _valid(bakes)
    # bounce light from the ground on the lower parts, strongest on faces turned down
    ba = float(p.get("bounce_amount", 0.25))
    if ba > 0:
        bc = np.broadcast_to(_color(p, "bounce_color", role, "light"), (H, W, 3))
        down = np.clip(-n[..., 2], 0, 1)
        t = (0.35 + 0.65 * down) * (1 - np.clip(h / max(float(p.get("bounce_height", 0.3)), 1e-3), 0, 1)) * ba
        rgb = _screen(rgb, bc, t)
    # fade towards grey and a little darker near the ground
    ds = float(p.get("desat_bottom", 0.3))
    db = float(p.get("dark_bottom", 0.1))
    if ds > 0 or db > 0:
        f = 1 - np.clip(h / max(float(p.get("fade_height", 0.4)), 1e-3), 0, 1)
        lab = to_oklab(rgb)
        lab[..., 1:] *= (1 - ds * f)[..., None]
        lab[..., 0] *= (1 - db * f)
        rgb = from_oklab(lab)
    # a soft highlight on the top surfaces
    g = float(p.get("top_gloss", 0.25))
    if g > 0:
        gc = np.broadcast_to(_color(p, "gloss_color", role, "light"), (H, W, 3))
        up = np.clip(n[..., 2], 0, 1) ** 3
        cv = bakes.scalar("convex")
        t = up * (0.4 + 0.6 * cv) * np.clip((h - 0.5) * 2.5, 0, 1) * g
        rgb = _screen(rgb, gc, t)
    # light value noise so flat areas don't look printed
    na = float(p.get("noise_amount", 0.04))
    if na > 0:
        nz = noise_ctx(ctx, bakes).get(float(p.get("noise_scale", 0.08)), 3, int(p.get("seed", 71)))
        rgb = rgb * (1 + (nz * 2 - 1) * na)[..., None]
    rgb = np.where(valid[..., None], np.clip(rgb, 0, 1), below)
    return rgb.astype(np.float32), np.ones((H, W), np.float32)
