"""Comic ink: two static UV maps baked from line art seen all around the model.

`hp ink bake` renders Freestyle line art of the lowpoly from a ring of cameras at a few
heights (blender_ops.render_ink_views), then projects every texel into each view:

  * a texel counts as *seen* in a view when it faces the camera and is not hidden (z-buffer);
  * it counts as *inked* by how dark the line render is at its spot.

A line drawn from only a few angles (the silhouette of a curved trunk, the far side of a
rim) would smear the texture if every view were simply added. So each texel keeps the
share of the views that saw it that also drew ink there, and only lines most views agree
on stay (`keep`). The result reads right from any angle, also when the prop is rotated;
the outer outline of curved shapes is left to the game shader's silhouette outline.

Outputs, in <project>/ink/<set>/ (or --out):
  ink_lines.png        black ink on white, no grey (greyscale PNG, the size of the texture)
  ink_lines_alpha.png  the same ink as black with alpha = coverage, to lay over another texture
  gray.png             grey tones only, no ink (see GRAY_MODES)
  ink.json             settings and numbers of the bake
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from .project import HPError, now

GRAY_MODES = {
    # luminance of the painted texture with the stack's ink layers left out
    "albedo": "grey from the painted colours (stack evaluated without its lineart layers)",
    # manga light: one key light from above, AO, cut into hard tone steps (depends on how the prop is turned)
    "tone": "hard light/shadow steps from a fixed key light and AO, like manga tone",
    # both: painted grey times the tone steps
    "mix": "painted grey multiplied by the tone steps",
}
RES_CHOICES = (512, 768, 1024, 1536, 2048)
DEFAULTS = {"azimuths": 36, "elevations": [15.0, 40.0, 65.0], "keep": 0.4, "width": 4.0,
            "crease": 134.0, "res": "auto", "gray": "albedo", "levels": None,
            "light": [-0.45, -0.55, 0.70]}


# ------------------------------------------------------------------ rasterising
def _raster(tri_xy, attrs, size, depth=None):
    """Triangles in pixel coords (T,3,2) with per-corner attrs (T,3,C).
    Returns (img, tri id per pixel, z-buffer); with depth (T,3) the nearest triangle wins."""
    C = attrs.shape[2]
    img = np.zeros((size, size, C), np.float32)
    ids = np.full((size, size), -1, np.int32)
    zb = np.full((size, size), np.inf, np.float32)
    for t in range(len(tri_xy)):
        a, b, c = tri_xy[t]
        x0 = max(int(np.floor(min(a[0], b[0], c[0]))), 0)
        x1 = min(int(np.ceil(max(a[0], b[0], c[0]))) + 1, size)
        y0 = max(int(np.floor(min(a[1], b[1], c[1]))), 0)
        y1 = min(int(np.ceil(max(a[1], b[1], c[1]))) + 1, size)
        if x1 <= x0 or y1 <= y0:
            continue
        den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(den) < 1e-12:
            continue
        xs, ys = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        w0 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / den
        w1 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / den
        w2 = 1 - w0 - w1
        ins = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not ins.any():
            continue
        sl = (slice(y0, y1), slice(x0, x1))
        if depth is not None:
            z = w0 * depth[t, 0] + w1 * depth[t, 1] + w2 * depth[t, 2]
            ins &= z < zb[sl]
            if not ins.any():
                continue
            zb[sl] = np.where(ins, z, zb[sl])
        if C:
            val = w0[..., None] * attrs[t, 0] + w1[..., None] * attrs[t, 1] + w2[..., None] * attrs[t, 2]
            img[sl] = np.where(ins[..., None], val, img[sl])
        ids[sl] = np.where(ins, t, ids[sl])
    return img, ids, zb


def _bilinear(im, x, y):
    h, w = im.shape
    x = np.clip(x - 0.5, 0, w - 1.001)
    y = np.clip(y - 0.5, 0, h - 1.001)
    x0 = x.astype(int)
    y0 = y.astype(int)
    fx, fy = x - x0, y - y0
    return (im[y0, x0] * (1 - fx) * (1 - fy) + im[y0, x0 + 1] * fx * (1 - fy)
            + im[y0 + 1, x0] * (1 - fx) * fy + im[y0 + 1, x0 + 1] * fx * fy)


def _smoothstep(a, b, x):
    t = np.clip((x - a) / max(b - a, 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


def texels(mesh: dict, size: int, tri_mask=None):
    """Position, smooth normal and face normal of every texel covered by UV0
    (only the triangles in tri_mask, e.g. the materials of one texture set)."""
    keep = np.arange(len(mesh["uv"])) if tri_mask is None else np.nonzero(tri_mask)[0]
    uvpx = np.stack([mesh["uv"][keep, :, 0] * size, (1 - mesh["uv"][keep, :, 1]) * size], -1)
    att = np.concatenate([mesh["pos"][keep], mesh["nrm"][keep]], -1).astype(np.float32)
    img, tid, _ = _raster(uvpx, att, size)
    inside = tid >= 0
    tid = np.where(inside, keep[np.maximum(tid, 0)], -1)
    P = img[inside][:, :3].astype(np.float64)
    N = img[inside][:, 3:].astype(np.float64)
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-9
    F = mesh["fnrm"][tid[inside]]
    return inside, P, N, F


# ------------------------------------------------------------------ gather
def gather(mesh: dict, views: list, size: int, tri_mask=None, log=print) -> dict:
    """Per texel: how many views saw it and how much ink those views drew on it.
    Every triangle hides what is behind it; only texels of tri_mask are gathered."""
    from PIL import Image
    from scipy import ndimage as ndi

    inside, P, N, F = texels(mesh, size, tri_mask)
    if not inside.any():
        raise HPError("no_uv", "no texel is covered by UV0")
    TP = mesh["pos"]
    T = len(TP)
    n = len(P)
    count = np.zeros(n, np.float32)     # views that saw the texel
    seen = np.zeros(n, np.float32)      # the same, weighted by facing
    line = np.zeros(n, np.float32)      # weighted ink
    for k, v in enumerate(views):
        Mw = np.array(v["cam_matrix_world"], np.float64)
        Mi = np.linalg.inv(Mw)
        R = int(v["res"])
        half = v["ortho_scale"] / 2
        pix = R / (2 * half)
        vd = Mw[:3, 2]                         # from the model towards the camera

        def to_cam(X):
            return np.concatenate([X, np.ones(X.shape[:-1] + (1,))], -1) @ Mi.T

        Tc = to_cam(TP)
        txy = np.stack([(Tc[..., 0] / half + 1) / 2 * R, (1 - (Tc[..., 1] / half + 1) / 2) * R], -1)
        _, _, zb = _raster(txy, np.zeros((T, 3, 0), np.float32), R, depth=-Tc[..., 2])
        Pc = to_cam(P)
        x = (Pc[:, 0] / half + 1) / 2 * R
        y = (1 - (Pc[:, 1] / half + 1) / 2) * R
        d = -Pc[:, 2]
        c = np.clip(N @ vd, 1e-3, 1)
        front = (F @ vd) > 0.0
        tan = np.minimum(np.sqrt(1 - c * c) / c, 10)
        xi = np.clip(x.astype(int), 0, R - 1)
        yi = np.clip(y.astype(int), 0, R - 1)
        zloc = zb[yi, xi]
        zmin3 = ndi.minimum_filter(np.where(np.isfinite(zb), zb, 1e9), 3)[yi, xi]
        tol = 0.004 * half + 1.5 / pix * tan     # depth slack: a little, more on grazing faces
        vis = front & (d <= np.maximum(np.where(np.isfinite(zloc), zloc, -np.inf), zmin3) + tol)
        L = 1 - np.asarray(Image.open(v["file"]).convert("L"), np.float32) / 255
        # a view that sees the surface at a grazing angle smears its line across many texels:
        # weight each view by how squarely it faces the texel
        w = (np.clip(N @ vd, 0, 1) ** 2) * vis
        count += vis
        seen += w
        line += _bilinear(L, x, y) * w
        if (k + 1) % 24 == 0:
            log(f"ink gather {k + 1}/{len(views)}")
    return {"inside": inside, "count": count, "seen": seen, "line": line}


def filtered_ink(g: dict, n_views: int, keep: float) -> tuple[np.ndarray, np.ndarray]:
    """Ink coverage 0..1 per texel (only lines most views agree on) and the raw share."""
    min_seen = max(3, int(round(0.03 * n_views)))
    ratio = np.where((g["count"] >= min_seen) & (g["seen"] > 1e-3), g["line"] / np.maximum(g["seen"], 1e-3), 0.0)
    lo, hi = keep - 0.10, keep + 0.15
    return _smoothstep(lo, hi, ratio).astype(np.float32), ratio.astype(np.float32)


def to_image(inside, vals, pad_px=8):
    """Texel values back into a square image, spread pad_px past the UV islands."""
    from scipy import ndimage as ndi

    size = inside.shape[0]
    im = np.zeros((size, size), np.float32)
    im[inside] = vals
    if pad_px > 0:
        dist, (iy, ix) = ndi.distance_transform_edt(~inside, return_indices=True)
        pad = (~inside) & (dist <= pad_px)
        im[pad] = im[iy[pad], ix[pad]]
    return im


def pad_image(inside, im, pad_px=8):
    from scipy import ndimage as ndi

    out = im.copy()
    if pad_px > 0:
        dist, (iy, ix) = ndi.distance_transform_edt(~inside, return_indices=True)
        pad = (~inside) & (dist <= pad_px)
        out[pad] = out[iy[pad], ix[pad]]
    return out


# ------------------------------------------------------------------ grey
def luma(rgb):
    return (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]).astype(np.float32)


def tone(bakes, light, levels: int):
    """Hard tone steps from one key light (direction in object space, Z up); the AO bake only darkens
    deep creases by one more step, so flat faces stay one clean tone."""
    from scipy import ndimage as ndi

    nrm = bakes.normal()
    l = np.array(light, np.float64)
    l /= np.linalg.norm(l) + 1e-9
    lam = np.clip((nrm * l).sum(-1), 0, 1)
    v = 0.25 + 0.75 * lam
    if not levels or levels < 2:
        ao = bakes.scalar("ao") if bakes.has("ao") else 1.0
        return (v * (0.4 + 0.6 * ao)).astype(np.float32)
    # the normal bake carries a little bevel noise; a face lit right at a step edge would break into
    # specks, so smooth the light before cutting it into steps
    v = ndi.gaussian_filter(ndi.median_filter(v, 9), 2.0)
    q = np.clip(np.floor(v * levels), 0, levels - 1)
    if bakes.has("ao"):
        ao = ndi.gaussian_filter(ndi.median_filter(bakes.scalar("ao"), 5), 2.0)
        q = np.where(ao < 0.55, np.maximum(q - 1, 0), q)
    lo = 0.22
    return (lo + (1 - lo) * q / (levels - 1)).astype(np.float32)


def posterize(v, levels):
    """levels >= 2: cut 0..1 into that many flat steps (darkest step kept above black)."""
    if not levels or levels < 2:
        return v.astype(np.float32)
    q = np.clip(np.floor(v * levels), 0, levels - 1)
    lo = 0.22
    return (lo + (1 - lo) * q / (levels - 1)).astype(np.float32)


# ------------------------------------------------------------------ files
def save_maps(out_dir: Path, ink, gray):
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    ink8 = np.round(np.clip(ink, 0, 1) * 255).astype(np.uint8)
    f_lines = out_dir / "ink_lines.png"
    Image.fromarray(255 - ink8, "L").save(f_lines)
    rgba = np.zeros(ink.shape + (4,), np.uint8)
    rgba[..., 3] = ink8
    f_alpha = out_dir / "ink_lines_alpha.png"
    Image.fromarray(rgba, "RGBA").save(f_alpha)
    f_gray = out_dir / "gray.png"
    Image.fromarray(np.round(np.clip(gray, 0, 1) * 255).astype(np.uint8), "L").save(f_gray)
    return f_lines, f_alpha, f_gray


def parse_elevations(txt):
    if isinstance(txt, (list, tuple)):
        vals = [float(x) for x in txt]
    else:
        try:
            vals = [float(x) for x in str(txt).split(",") if x.strip()]
        except ValueError:
            raise HPError("invalid_params", f"elevations must be numbers in degrees, comma separated: '{txt}'")
    if not vals or any(not -89.9 <= v <= 89.9 for v in vals):
        raise HPError("invalid_params", "elevations must be between -89.9 and 89.9 degrees")
    return vals


def check_params(azimuths, keep, width, crease, res, levels, gray):
    if not 4 <= azimuths <= 120:
        raise HPError("invalid_params", "views (cameras per ring) must be 4..120")
    if not 0.05 <= keep <= 0.95:
        raise HPError("invalid_params", "keep must be 0.05..0.95 (share of the views that must draw a line)")
    if not 0.5 <= width <= 16:
        raise HPError("invalid_params", "width must be 0.5..16 texels of the map")
    if not 90 <= crease <= 179:
        raise HPError("invalid_params", "crease must be 90..179 degrees (Freestyle crease angle)")
    if res != "auto" and res not in (256,) + RES_CHOICES:
        raise HPError("invalid_params", "res must be auto or one of 256, 512, 768, 1024, 1536, 2048")
    if levels is not None and not (levels == 0 or 2 <= levels <= 8):
        raise HPError("invalid_params", "levels must be 0 (smooth) or 2..8")
    if gray not in GRAY_MODES:
        raise HPError("invalid_params", f"unknown gray mode '{gray}'", known=list(GRAY_MODES))


def write_meta(out_dir: Path, data: dict):
    data = {"generated": now(), **data}
    (out_dir / "ink.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    return out_dir / "ink.json"


def framing(bbox_min, bbox_max):
    """Orthographic frame of every ink view (metres across), as in blender_ops.render_ink_views."""
    radius = max(math.dist(bbox_min, bbox_max) / 2, 1e-3)
    return radius * 2.1


def plan_render(px_per_m_map: float, ortho: float, width_texels: float, res="auto"):
    """Render size and line width in render pixels so the ink is about width_texels wide in the map.
    auto: the smallest size that samples the model at least 1.5x as finely as the map."""
    if res == "auto":
        need = 1.5 * px_per_m_map * ortho
        res = next((r for r in RES_CHOICES if r >= need), RES_CHOICES[-1])
    render_px_per_m = res / ortho
    width_render = width_texels / max(px_per_m_map, 1e-6) * render_px_per_m
    return int(res), float(max(width_render, 1.0)), float(render_px_per_m)
