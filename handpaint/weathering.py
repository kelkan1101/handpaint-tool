"""Weathering on the form: rust, moss and dirt as generated RGBA image layers (0.1.6).

One engine, three presets. Where the effect grows is a mix of
  * clusters      large blotches, domain-warped value noise in metres (patch = their size)
  * form          hollows (low AO, concave curvature), convex edges, the bottom of the object, the top
  * shape texture a grey mask from the asset library (FieldKit `hp01_mask_rust` by default for rust),
                  projected triplanar in metres, so the hand-painted shapes of the sample come through
The mix is cut at the level that covers exactly `coverage` of the material, with ragged edges from fine
noise. Rust also gets speckles (pitting) around the patches and streaks running down the walls below the
patches and below sharp top edges (found by looking straight up the mesh from each wall texel).

Colours: a ramp `color_halo` (thin stain at the rim) -> `color` (body) -> `color_core` (dense middle, darker),
so a patch reads as rust and not as one flat orange shape. `bands` > 0 snaps the body to painted steps.

The rust sample `hp01_mask_rust` (FieldKit 01, synced from the codex branch) is the reference these
defaults were tuned on: about 13 % covered at half strength, many specks around a few big clusters, shapes
about 1.4 times taller than wide (streaks), grey steps inside the patches.
"""
from __future__ import annotations

import numpy as np

from .project import HPError

COMMON = {
    "material": None, "coverage": 0.17, "patch": 0.35, "warp": 0.6, "edge_noise": 0.55, "softness": 0.05,
    "cavity": 0.6, "edges": 0.35, "bottom": 0.35, "top": 0.0, "clusters": 0.8,
    "shape_texture": None, "shape_tile": 1.0, "shape_weight": 0.6,
    "speckles": 0.0, "speckle_size": 0.012, "streaks": 0.0, "streak_length": 0.35, "streak_width": 0.03,
    "streak_from_edges": 0.0,
    "color": "#7d4424", "color_halo": "#a0703f", "color_core": "#3f2416", "core": 0.35, "halo": 0.35,
    "up_only": 0.0, "overhang": 0.03,
    "color_noise": 0.08, "bands": 0, "opacity_body": 1.0, "body_var": 0.3, "thin": 0.55, "seed": 17, "size_scale": 1.0,
}

PRESETS = {
    "rust": {**COMMON, "shape_texture": "hp01_mask_rust", "speckles": 0.55, "streaks": 0.65,
             "streak_from_edges": 0.35},
    "moss": {**COMMON, "coverage": 0.22, "patch": 0.5, "cavity": 0.45, "edges": 0.0, "bottom": 0.2, "top": 0.75,
             "shape_texture": "hp01_mask_moss", "shape_weight": 0.5, "edge_noise": 0.7,
             "color": "#6f8a2c", "color_halo": "#94a843", "color_core": "#4b6420", "core": 0.5, "halo": 0.3,
             "color_noise": 0.1, "seed": 23},
    "dirt": {**COMMON, "coverage": 0.25, "patch": 0.6, "cavity": 0.9, "edges": 0.0, "bottom": 0.8,
             "shape_texture": "hp01_mask_dust", "shape_weight": 0.45, "edge_noise": 0.35, "softness": 0.12,
             "streaks": 0.3, "streak_length": 0.25, "streak_width": 0.05,
             "color": "#6e5a3e", "color_halo": "#8a7656", "color_core": "#4d3f2c", "core": 0.4, "halo": 0.5,
             "color_noise": 0.05, "seed": 29},
}

ABOUT = {
    "rust": "rust patches on the form: clusters in hollows, on edges and low down, ragged rims, speckles, "
            "streaks running down below; shapes from the FieldKit rust mask; colour ramp halo/body/core",
    "moss": "moss on tops and in hollows, soft clustered patches from the FieldKit moss mask",
    "dirt": "dirt gathering in hollows and at the bottom, soft edges, short streaks",
}


def _ss(x, e0, e1):
    t = np.clip((x - e0) / max(e1 - e0, 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


def _hex(h):
    s = str(h).lstrip("#")
    if len(s) != 6:
        raise HPError("bad_color", f"colour '{h}' must be #rrggbb")
    return np.array([int(s[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255


def _alpha_image(name):
    """A grey mask from the asset library (alphas first, then a texture's base colour as grey)."""
    from PIL import Image
    from .assets import alpha_dirs, texture_files

    for d in alpha_dirs():
        for ext in (".png", ".jpg", ".jpeg"):
            f = d / f"{name}{ext}"
            if f.is_file():
                return np.asarray(Image.open(f).convert("L"), np.float32) / 255
    try:
        files = texture_files(name)
    except HPError:
        files = {}
    src = files.get("albedo") or files.get("basecolor")
    if src is None:
        raise HPError("bad_recipe", f"shape_texture '{name}' is not an alpha or a texture of the asset library")
    return np.asarray(Image.open(src).convert("L"), np.float32) / 255


def triplanar(img, P, N, tile, sharp=6.0):
    """Sample a tiling grey picture on positions P (metres) with normals N, `tile` metres per repeat."""
    from scipy import ndimage as ndi

    T0, T1 = img.shape
    w = np.abs(N) ** sharp
    w /= np.maximum(w.sum(-1, keepdims=True), 1e-6)

    def samp(u, v):
        # v down the picture = down the world, so painted drips stay vertical on walls
        y = ((-v / tile) % 1.0) * T0
        x = ((u / tile) % 1.0) * T1
        return ndi.map_coordinates(img, [y, x], order=1, mode="grid-wrap")

    out = np.zeros(len(P), np.float32)
    # x-facing: (y, z); y-facing: (x, z); z-facing: (x, y), each with its own offset to hide repeats
    out += w[:, 0] * samp(P[:, 1] + 0.37 * tile, P[:, 2])
    out += w[:, 1] * samp(P[:, 0] + 0.11 * tile, P[:, 2] + 0.23 * tile)
    out += w[:, 2] * samp(P[:, 0] + 0.61 * tile, P[:, 1] + 0.47 * tile)
    return out


def _streaks(c, src, wall, length, width, seed, sel):
    """For wall texels: how much of `src` sits straight above, within `length` metres, faded with distance.
    Streaks are thin: gated by noise stretched along Z (columns about `width` wide)."""
    from scipy.spatial import cKDTree
    from .noise import fbm3

    V = c.valid
    Pv = c.P[V]
    Nv = c.N[V]
    sv = src[V]
    tree = cKDTree(Pv)
    idx_w = np.where(wall[V] & sel[V])[0]
    if len(idx_w) == 0:
        return np.zeros(V.shape, np.float32)
    acc = np.zeros(len(idx_w), np.float32)
    K = 10
    step = length / K
    tol = max(step * 0.9, 0.01)
    for k in range(1, K + 1):
        q = Pv[idx_w] + np.array([0, 0, k * step], np.float32)
        d, j = tree.query(q, distance_upper_bound=tol, workers=-1)
        ok = np.isfinite(d)
        jj = np.where(ok, j, 0)
        same_side = (Nv[jj] * Nv[idx_w]).sum(-1) > 0.3
        v = np.where(ok & same_side, sv[jj], 0.0)
        fade = (1.0 - (k - 1) / K) ** 1.3
        acc = np.maximum(acc, v * fade)
    out = np.zeros(V.shape, np.float32)
    flat = np.zeros(V.sum(), np.float32)
    flat[idx_w] = acc
    out[V] = flat
    # thin columns, different length per column
    col = np.zeros(V.shape, np.float32)
    col[V] = fbm3(Pv, width, 2, seed + 71, stretch=(1.0, 1.0, 14.0))
    gate = _ss(col, 0.48, 0.62)
    lenvar = np.zeros(V.shape, np.float32)
    lenvar[V] = fbm3(Pv, width * 3, 2, seed + 73, stretch=(1.0, 1.0, 6.0))
    return np.clip(out * gate * (0.55 + 0.9 * lenvar), 0, 1)


def _ledges(c, r, sel, k, seed):
    """Where `up_only` lets the patch grow: 1 on faces turned up at least that far (normal Z), then down
    over their rim by an uneven `overhang` metres. 0 elsewhere."""
    from scipy.spatial import cKDTree
    from .noise import fbm3

    nz = c.N[..., 2]
    top = _ss(nz, float(r["up_only"]) - 0.12, float(r["up_only"]) + 0.08) * sel
    hang = float(r["overhang"]) * k
    src = (top > 0.6) & c.valid
    rest = sel & (top < 0.99)
    if hang <= 0 or not src.any() or not rest.any():
        return top
    S = c.P[src]
    if len(S) > 120000:
        S = S[np.random.default_rng(4).choice(len(S), 120000, replace=False)]
    Q = c.P[rest]
    d, j = cKDTree(S).query(Q, distance_upper_bound=hang * 1.6 + 1e-6, workers=-1)
    ok = np.isfinite(d)
    dz = np.where(ok, S[np.where(ok, j, 0), 2] - Q[:, 2], -1.0)
    reach = hang * (0.25 + 1.3 * _ss(fbm3(Q, 2.4 * hang, 2, seed + 31), 0.35, 0.75))
    t = np.clip((np.where(ok, d, 9.0) - 0.2 * reach) / (0.8 * reach), 0, 1)
    fall = np.where(ok & (dz > -0.1 * hang), 1 - t * t * (3 - 2 * t), 0.0) * 0.85
    out = top.copy()
    out[rest] = np.maximum(out[rest], fall)
    return out


def gen_weathering(c, r):
    """Generator body for `rust`, `moss`, `dirt` (c is generators.Ctx, r the full recipe)."""
    from .noise import fbm3

    if r["up_only"] > 0:
        c = c.repaired()        # a wall texel whose bake ray hit a top face must not grow moss
    V = c.valid
    sel = c.mask(r["material"]) if r.get("material") else V.copy()
    if sel.sum() < 16:
        raise HPError("bad_recipe", "the material of this recipe has no texels in the set")
    k = float(r["size_scale"])
    seed = int(r["seed"])
    Pv = c.P[V]
    patch = float(r["patch"]) * k

    def field(scale, oct_, sd, P=None, stretch=(1.0, 1.0, 1.0)):
        out = np.zeros(V.shape, np.float32)
        out[V] = fbm3(Pv if P is None else P, scale, oct_, sd, stretch=stretch)
        return out

    # clusters: domain-warped fbm (warp moves the lookup by up to `warp` patch sizes)
    if r["warp"] > 0:
        wx = fbm3(Pv, patch * 0.7, 2, seed + 1) - 0.5
        wy = fbm3(Pv, patch * 0.7, 2, seed + 2) - 0.5
        wz = fbm3(Pv, patch * 0.7, 2, seed + 3) - 0.5
        Pw = Pv + np.stack([wx, wy, wz], -1) * (r["warp"] * patch)
    else:
        Pw = Pv
    clus = field(patch, 4, seed, P=Pw, stretch=(1.0, 1.0, 1.25))

    # form: where weathering collects
    B = c.B
    form = np.zeros(V.shape, np.float32)
    wsum = 0.0
    if r["cavity"] > 0 and B.has("ao"):
        cav = _ss(1 - B.scalar("ao"), 0.1, 0.6)
        if B.has("curvature"):
            cav = np.maximum(cav, _ss(B.scalar("concave"), 0.05, 0.4))
        form += r["cavity"] * cav
        wsum += r["cavity"]
    if r["edges"] > 0 and B.has("curvature"):
        form += r["edges"] * _ss(B.scalar("convex"), 0.08, 0.45)
        wsum += r["edges"]
    if r["bottom"] > 0 or r["top"] > 0:
        z = c.P[..., 2]
        zs = z[sel]
        z0, z1 = np.percentile(zs, 2), np.percentile(zs, 98)
        h = np.clip((z - z0) / max(z1 - z0, 1e-4), 0, 1)
        if r["bottom"] > 0:
            form += r["bottom"] * (1 - _ss(h, 0.0, 0.45))
            wsum += r["bottom"]
        if r["top"] > 0:
            form += r["top"] * _ss(c.N[..., 2], 0.35, 0.85)
            wsum += r["top"]
    if wsum > 0:
        form /= wsum

    F = r["clusters"] * clus + form * (0.6 + 0.8 * clus)
    shape_info = None
    if r["shape_texture"] and r["shape_weight"] > 0:
        img = _alpha_image(r["shape_texture"])
        sh = np.zeros(V.shape, np.float32)
        sh[V] = triplanar(img, Pv, c.N[V], float(r["shape_tile"]) * k)
        F = F + r["shape_weight"] * 1.6 * sh
        shape_info = r["shape_texture"]
    # ragged rim: fine noise pushes the cut line in and out
    if r["edge_noise"] > 0:
        fine = field(patch * 0.12, 3, seed + 9)
        F = F + r["edge_noise"] * 0.35 * (fine - 0.5)
    ledge = count = None
    if r["up_only"] > 0:
        # `coverage` is then the share of the ledges, not of the whole material
        ledge = _ledges(c, r, sel, k, seed)
        F = F - 0.5 * (1 - ledge)
        if r.get("keep_off") is not None:            # std_cover: narrow tops stay bare, and what hangs from them
            off = r["keep_off"]
            hang = (ledge > 0.1) & (off <= 0) & (c.N[..., 2] <= float(r["up_only"])) & V
            on = off > 0
            if hang.any() and on.any():
                from scipy.spatial import cKDTree
                d, j = cKDTree(c.P[on]).query(c.P[hang], distance_upper_bound=2.0 * float(r["overhang"]) * k + 1e-6, workers=-1)
                off = off.copy()
                off[hang] = np.where(np.isfinite(d), off[on][np.minimum(j, on.sum() - 1)], 0.0)
            F = F - 1.4 * off
            count = sel & (off < 0.4)                # coverage is the share of the wide tops
        sel = sel & (ledge > 0.1)
        if sel.sum() < 16:
            return np.zeros(V.shape + (4,), np.float32), {"coverage": 0.0, "coverage_any": 0.0,
                                                          "note": "no face turned up enough for up_only"}
    F[~sel] = -9.0
    if count is not None:
        count &= sel

    cov = float(np.clip(r["coverage"], 0.0, 0.95))
    vals = F[count] if count is not None and count.sum() > 15 else F[sel]
    t = float(np.quantile(vals, 1 - cov)) if cov > 0 else float(vals.max() + 1)
    top_v = float(np.quantile(vals, 0.998))
    soft = max(float(r["softness"]), 1e-3) * max(top_v - t, 1e-3)
    body = _ss(F, t - soft, t + soft)
    def depth_pre(x):
        return np.clip((x - t) / max(top_v - t, 1e-3), 0, 1)
    depth = depth_pre(F)          # 0 at the rim .. 1 in the densest middle
    halo = _ss(F, t - soft - r["halo"] * 0.35 * max(top_v - t, 1e-3), t - soft) * (1 - body)

    # inside a patch the rust is not one flat sheet: thinner and thicker areas, as in the sample's grey steps
    bv = 1.0 - float(r["body_var"]) * (1 - _ss(field(patch * 0.3, 3, seed + 5), 0.3, 0.7)) * (1 - _ss(depth_pre(F), 0.3, 0.8))
    # and it is thinner near the rim, dense in the middle (the sample: 30 % touched, 13 % past half, 1.4 % solid)
    dens = (1 - float(r["thin"])) + float(r["thin"]) * depth ** 0.7
    alpha = np.maximum(body * r["opacity_body"] * bv * dens, halo * 0.3)
    if r["speckles"] > 0:
        sp = field(r["speckle_size"] * k, 2, seed + 13)
        near = _ss(F, t - 0.9 * max(top_v - t, 1e-3), t)
        specks = _ss(sp, 0.70, 0.74) * near * r["speckles"]
        alpha = np.maximum(alpha, specks * 0.9)
        depth = np.where(specks > body, 0.5, depth)
    streak_px = 0
    if r["streaks"] > 0 or r["streak_from_edges"] > 0:
        src = body * r["streaks"]
        if r["streak_from_edges"] > 0 and B.has("curvature"):
            topedge = _ss(B.scalar("convex"), 0.2, 0.5) * _ss(c.N[..., 2], 0.2, 0.8)
            src = np.maximum(src, topedge * r["streak_from_edges"] * _ss(clus, 0.35, 0.6))
        wall = np.abs(c.N[..., 2]) < 0.72
        st = _streaks(c, src, wall, float(r["streak_length"]) * k, float(r["streak_width"]) * k, seed, sel)
        st = st * sel * (1 - body)
        alpha = np.maximum(alpha, st * 0.8)
        depth = np.where(st > body, 0.25 * st, depth)
        streak_px = int((st > 0.3).sum())

    # colour ramp: halo -> body -> core, with a little value / hue drift
    ch, cb, cc = _hex(r["color_halo"]), _hex(r["color"]), _hex(r["color_core"])
    d = depth
    if r["bands"] and int(r["bands"]) >= 2:
        q = int(r["bands"])
        d = np.round(d * (q - 1)) / (q - 1)
    core_t = _ss(d, r["core"] * 0.6, r["core"] * 0.6 + 0.35)[..., None]
    halo_t = (1 - _ss(d, 0.0, 0.12))[..., None]
    rgb = cb[None, None] * (1 - core_t) + cc[None, None] * core_t
    rgb = rgb * (1 - halo_t * r["halo"]) + ch[None, None] * (halo_t * r["halo"])
    rim = (halo > body)[..., None]
    rgb = np.where(rim, ch[None, None], rgb)
    if r["color_noise"] > 0:
        n = field(patch * 0.25, 3, seed + 21) - 0.5
        rgb = rgb * (1 + 2 * r["color_noise"] * n[..., None])
    alpha = np.clip(alpha, 0, 1) * sel
    if ledge is not None:
        alpha = alpha * _ss(ledge, 0.15, 0.5)
    img = np.zeros(V.shape + (4,), np.float32)
    img[..., :3] = np.clip(rgb, 0, 1)
    img[..., 3] = alpha
    m = sel
    return img, {"coverage": round(float((alpha[m] > 0.5).mean()), 3),
                 "coverage_any": round(float((alpha[m] > 0.05).mean()), 3),
                 "shape_texture": shape_info, "streak_texels": streak_px}
