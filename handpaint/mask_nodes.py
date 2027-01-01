"""More kinds of mask node (0.1.14): noise, alpha pictures, another layer, and filters on any node.

  {"noise": "fbm" | "cells" | "streaks" | "spots", "scale": m, "octaves": 3, "seed": 1, "stretch": [1, 1, 1]}
  {"alpha": "paint_patches", "tile": m, "sharp": 6}          a library alpha laid on from three sides, no UV seams
  {"layer": "L4" or its name, "read": "alpha" | "grey" | "result"}
        a layer below: where it covers, how light its own colour is, or how light the picture is once it is laid on.
        A layer that is switched off can be read too, so it can serve as a map only.
  any node: "filter": [{"blur": m}, {"warp": m, "scale": m, "seed": 1},
                       {"slope_blur": m, "scale": m, "seed": 1, "mode": "min" | "max" | "avg"}]
        in that order, before levels / invert / steps. slope_blur drags the edge along the slope of a noise: min eats
        into the mask (chipped edges), max lets it run out.

Sizes are metres on the model and noise is taken at baked positions: the same picture at every texture size.
"""
from __future__ import annotations

import json

import numpy as np

from .project import HPError

NOISE = ("fbm", "cells", "streaks", "spots")
READ = ("alpha", "grey", "result")
FILTERS = {"blur": (), "warp": ("scale", "seed"), "slope_blur": ("scale", "seed", "mode")}
SIZES = ("scale", "tile", "blur", "warp", "slope_blur")


def _num(m, k, lo, hi, what):
    try:
        ok = lo <= float(m[k]) <= hi
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise HPError("bad_mask", f"{what} '{k}' must be a number from {lo} to {hi}", got=m.get(k))


def validate(m):
    """True when m is one of the nodes here. Filters are checked on any node."""
    for f in _filters(m):
        kind = [k for k in FILTERS if k in f] if isinstance(f, dict) else []
        if len(kind) != 1:
            raise HPError("bad_mask", "each filter is one of: blur, warp, slope_blur", got=f)
        _num(f, kind[0], 0, 10, "filter")
        bad = [k for k in f if k != kind[0] and k not in FILTERS[kind[0]]]
        if bad:
            raise HPError("bad_mask", f"filter {kind[0]} has no {bad}", known=list(FILTERS[kind[0]]))
        if "scale" in f:
            _num(f, "scale", 1e-4, 100, "filter")
        if f.get("mode", "min") not in ("min", "max", "avg"):
            raise HPError("bad_mask", "slope_blur mode is min, max or avg", got=f["mode"])
    if "noise" in m:
        if m["noise"] not in NOISE:
            raise HPError("bad_mask", f"noise is one of: {', '.join(NOISE)}", got=m["noise"])
        if "scale" in m:
            _num(m, "scale", 1e-4, 1000, "noise")
        if "octaves" in m:
            _num(m, "octaves", 1, 8, "noise")
        st = m.get("stretch", [1, 1, 1])
        if not (isinstance(st, list) and len(st) == 3 and all(isinstance(x, (int, float)) and x > 0 for x in st)):
            raise HPError("bad_mask", "noise stretch is three numbers above 0: x, y, z")
        return True
    if "alpha" in m:
        _picture(m["alpha"])
        if "tile" in m:
            _num(m, "tile", 1e-3, 1000, "alpha")
        return True
    if "layer" in m:
        if m.get("read", "alpha") not in READ:
            raise HPError("bad_mask", f"read is one of: {', '.join(READ)}", got=m["read"])
        return True
    return False


def _filters(m):
    f = m.get("filter") or []
    return f if isinstance(f, list) else [f]


def walk(m):
    if isinstance(m, dict):
        yield m
        for x in m.get("inputs") or []:
            yield from walk(x)


def layer_nodes(layer):
    """Every node of a layer's mask and source that reads another layer."""
    for m in (layer.get("mask"), (layer.get("params") or {}).get("source")):
        for n in walk(m):
            if "layer" in n:
                yield n


def below(layers, ref):
    """The nearest layer under the end of the list with that id, or else that name."""
    for k in ("id", "name"):
        for l in reversed(layers):
            if l.get(k) == ref:
                return l
    return None


def bind(layer, under):
    """Point the nodes of a layer at layer ids; every layer read has to lie below."""
    for n in layer_nodes(layer):
        l = below(under, n["layer"])
        if l is None:
            raise HPError("bad_mask", f"the mask of '{layer.get('name')}' reads layer '{n['layer']}', which is not below it",
                          layers=[f"{x['id']} {x['name']}" for x in under])
        n["layer"] = l["id"]


def check_order(layers):
    for i, l in enumerate(layers):
        for n in layer_nodes(l):
            if below(layers[:i], n["layer"]) is None:
                raise HPError("layer_in_use", f"the mask of '{l['name']}' ({l['id']}) reads layer '{n['layer']}', which has to "
                                              "stay below it; change that mask first")


def names_for_ids(layer, layers):
    """Ids mean nothing in a smart material: nodes name the layer instead."""
    at = {l["id"]: l["name"] for l in layers}
    for n in layer_nodes(layer):
        n["layer"] = at.get(n["layer"], n["layer"])


def scaled(m, k):
    """The same node for a model k times as large."""
    for n in walk(m):
        for o in (n, *(f for f in _filters(n) if isinstance(f, dict))):
            for a in SIZES:
                if isinstance(o.get(a), (int, float)):
                    o[a] = round(float(o[a]) * k, 6)
    if isinstance(m, dict):
        for n in walk(m):
            if "noise" in n and "scale" not in n:
                n["scale"] = round(0.1 * k, 6)
            if "alpha" in n and "tile" not in n:
                n["tile"] = round(0.6 * k, 6)
    return m


# ------------------------------------------------------------------ values
def _picture(name):
    from PIL import Image
    from .assets import alpha_dirs
    for d in reversed(alpha_dirs()):
        p = d / f"{name}.png"
        if "/" not in str(name) and ".." not in str(name) and p.is_file():
            return np.asarray(Image.open(p).convert("L"), np.float32) / 255
    raise HPError("unknown_alpha", f"no alpha '{name}' in the library (hp assets list)")


def _field(ctx, bakes):
    from .evaluate import _noise_ctx
    if ctx is None:
        raise HPError("bad_mask", "this mask needs the baked position map")
    return _noise_ctx(ctx, bakes)


def source(m, bakes, ctx):
    """Value of a noise / alpha / layer node, before filters; None when m is another kind."""
    if "layer" in m:
        got = (ctx or {}).get("covers", {}).get((m["layer"], m.get("read", "alpha")))
        if got is None:
            raise HPError("bad_mask", f"a mask reads layer '{m['layer']}', which is not below it")
        return got
    if "noise" not in m and "alpha" not in m:
        return None
    nf = _field(ctx, bakes)
    key = ("node", json.dumps({k: v for k, v in m.items() if k not in ("filter", "levels", "gamma", "invert", "steps")},
                              sort_keys=True))
    if key in nf._c:
        return nf._c[key]
    out = np.zeros(nf.shape, np.float32)
    if "alpha" in m:
        from scipy.ndimage import gaussian_filter
        from .weathering import triplanar
        img, tile = _picture(m["alpha"]), float(m.get("tile", 0.6))
        fine = _texel(ctx, nf) * img.shape[0] / tile           # picture pixels under one texel: blur them together first
        if fine > 1.2:
            img = gaussian_filter(img, 0.4 * fine, mode="wrap")
        out[nf.valid] = triplanar(img, nf.P, bakes.normal()[nf.valid], tile, float(m.get("sharp", 6)))
    else:
        s, o, seed = float(m.get("scale", 0.1)), int(m.get("octaves", 3)), int(m.get("seed", 1))
        st = tuple(float(x) for x in m.get("stretch", [1, 1, 1]))
        kind = m["noise"]
        if kind in ("cells", "spots"):
            out[nf.valid] = _cells(nf.P / np.array(st, np.float32), s, seed, kind == "spots")
        elif kind == "streaks":
            out[:] = nf.get(s, o, seed, (st[0], st[1], st[2] * 9))
        else:
            out[:] = nf.get(s, o, seed, st)
    out.setflags(write=False)
    nf._c[key] = out
    return out


def _cells(P, size, seed, spots=False):
    """One flat value per cell of a random mosaic; or soft dots of mixed size in about a third of the cells."""
    from scipy.spatial import cKDTree
    from .noise import _lattice
    lo, hi = np.floor(P.min(0) / size).astype(int) - 1, np.floor(P.max(0) / size).astype(int) + 2
    if np.prod((hi - lo).astype(float)) > 4e6:
        raise HPError("bad_mask", "noise cells are too small for this model; raise scale")
    g = np.stack(np.meshgrid(*[np.arange(a, b) for a, b in zip(lo, hi)], indexing="ij"), -1).reshape(-1, 3)
    jit = np.stack([_lattice(g[:, 0], g[:, 1], g[:, 2], seed + i) for i in (1, 2, 3)], -1)
    if spots:
        on = _lattice(g[:, 0], g[:, 1], g[:, 2], seed + 7) < 0.35
        r = (0.10 + 0.25 * _lattice(g[:, 0], g[:, 1], g[:, 2], seed + 8)[on] ** 2) * size
        d, j = cKDTree(((g + jit) * size)[on]).query(P, workers=-1)
        return np.clip(1.5 * (1 - d / r[j]), 0, 1).astype(np.float32)
    j = cKDTree((g + jit) * size).query(P, workers=-1)[1]
    return _lattice(g[:, 0], g[:, 1], g[:, 2], seed + 9)[j]


# ------------------------------------------------------------------ filters
def _texel(ctx, nf):
    if "_texel" not in ctx:
        P, v = ctx["P_m"], nf.valid
        d = np.linalg.norm(P[:, 1:] - P[:, :-1], axis=-1)[v[:, 1:] & v[:, :-1]]
        ctx["_texel"] = float(np.median(d)) if len(d) else 0.002
    return ctx["_texel"]


def _axes(ctx, nf):
    """Texels to move along x and y for one metre along a 3D direction: two vectors per texel."""
    if "_axes" not in ctx:
        P, v, px = ctx["P_m"], nf.valid, _texel(ctx, nf)
        T = []
        for ax in (1, 0):
            a = np.zeros_like(P)
            for s in (-1, 1):
                q, w = np.roll(P, -s, ax), np.roll(v, -s, ax)
                d = (q - P) * s
                ok = v & w & (np.linalg.norm(d, axis=-1) < 6 * px) & (np.abs(a).sum(-1) == 0)
                a[ok] = d[ok]
            T.append(a)
        x, y = T
        xx, yy, xy = (x * x).sum(-1), (y * y).sum(-1), (x * y).sum(-1)
        det = np.maximum(xx * yy - xy * xy, 1e-18)[..., None]
        good = (xx * yy - xy * xy > 1e-3 * xx * yy)[..., None] & v[..., None]
        ctx["_axes"] = (np.where(good, (x * yy[..., None] - y * xy[..., None]) / det, 0).astype(np.float32),
                        np.where(good, (y * xx[..., None] - x * xy[..., None]) / det, 0).astype(np.float32))
    return ctx["_axes"]


def _look(v, x, y):
    from scipy.ndimage import map_coordinates
    return map_coordinates(v, [y, x], order=1, mode="nearest")


def _strays(ctx, nf, x, y, r):
    """True where a shifted sample has landed on another island: far away on the model."""
    H, W = nf.shape
    i, j = np.clip(np.rint(y), 0, H - 1).astype(int), np.clip(np.rint(x), 0, W - 1).astype(int)
    far = np.linalg.norm(ctx["P_m"][i, j] - ctx["P_m"], axis=-1) > 2.5 * r + 3 * _texel(ctx, nf)
    return far & nf.valid[i, j]


def _carry(ctx, nf, v):
    """Padding takes the nearest island value, so a sample just over the border is not a hole."""
    from scipy.ndimage import distance_transform_edt
    if "_pad" not in ctx:
        ctx["_pad"] = distance_transform_edt(~nf.valid, return_distances=False, return_indices=True)
    i, j = ctx["_pad"]
    return v[i, j]


def _blur(v, metres, ctx, nf):
    from scipy.ndimage import distance_transform_edt, gaussian_filter
    from scipy.spatial import cKDTree
    px, ok = _texel(ctx, nf), nf.valid
    s = metres / px
    if s < 0.3:
        return v
    w = gaussian_filter(ok.astype(np.float32), s)
    out = np.where(ok, gaussian_filter(v * ok, s) / np.maximum(w, 1e-4), 0).astype(np.float32)
    # near an island border the other side of the seam is missing: average over the surface itself there
    near = ok & (distance_transform_edt(np.pad(ok, 1))[1:-1, 1:-1] < 2.2 * s)
    if near.any():
        cell = max(metres * 0.6, px)
        wide = ok & (distance_transform_edt(np.pad(ok, 1))[1:-1, 1:-1] < 6 * s + 2)
        Q = ctx["P_m"][wide]
        q = np.floor((Q - Q.min(0)) / cell).astype(np.int64)
        n = q.max(0) + 1
        _, at = np.unique(q[:, 0] * n[1] * n[2] + q[:, 1] * n[2] + q[:, 2], return_inverse=True)
        cnt = np.bincount(at).astype(np.float32)
        mean = np.bincount(at, v[wide]) / cnt
        cen = np.stack([np.bincount(at, Q[:, a]) / cnt for a in range(3)], -1)
        k = min(20, len(cen))
        d, j = cKDTree(cen).query(ctx["P_m"][near], k=k, workers=-1)
        d, j = d.reshape(len(d), -1), j.reshape(len(j), -1)
        g = np.exp(-0.5 * (d / metres) ** 2) * cnt[j]
        out[near] = (g * mean[j]).sum(1) / np.maximum(g.sum(1), 1e-9)
    return out


def _slope(nf, ctx, scale, seed):
    """Unit direction in which a noise rises, as texels per metre in x and y."""
    from .noise import fbm3
    key = ("slope", round(scale, 6), seed)
    if key not in ctx:
        e = scale * 0.08
        base = fbm3(nf.P, scale, 2, seed)
        g = np.stack([fbm3(nf.P + np.eye(3, dtype=np.float32)[a] * e, scale, 2, seed) - base for a in range(3)], -1)
        g /= np.maximum(np.linalg.norm(g, axis=-1, keepdims=True), 1e-6)
        ctx[key] = _to_texels(g, nf, ctx)
    return ctx[key]


def _to_texels(g, nf, ctx):
    ax, ay = _axes(ctx, nf)
    dx, dy = np.zeros(nf.shape, np.float32), np.zeros(nf.shape, np.float32)
    dx[nf.valid], dy[nf.valid] = (g * ax[nf.valid]).sum(-1), (g * ay[nf.valid]).sum(-1)
    return dx, dy


def apply_filters(v, m, bakes, ctx):
    from .noise import fbm3
    fs = _filters(m)
    if not fs:
        return v
    nf = _field(ctx, bakes)
    v = np.asarray(v, np.float32)
    H, W = v.shape
    for f in fs:
        if "blur" in f:
            v = _blur(v, float(f["blur"]), ctx, nf)
            continue
        kind = "warp" if "warp" in f else "slope_blur"
        r = float(f[kind])
        if r <= 0:
            continue
        scale, seed = float(f.get("scale", 4 * r)), int(f.get("seed", 1))
        src = _carry(ctx, nf, v)
        yy, xx = np.mgrid[:H, :W].astype(np.float32)
        if kind == "warp":
            g = np.stack([fbm3(nf.P, scale, 2, seed + i) - 0.5 for i in (0, 1, 2)], -1) * 2
            dx, dy = _to_texels(g * r, nf, ctx)
            out = _look(src, xx + dx, yy + dy)
        else:
            mode, steps = f.get("mode", "min"), 10
            dx, dy = _slope(nf, ctx, scale, seed)
            dx, dy = _carry(ctx, nf, dx), _carry(ctx, nf, dy)
            x, y, out = xx, yy, src.copy()
            for _ in range(steps):
                sx, sy = _look(dx, x, y), _look(dy, x, y)
                x, y = x + sx * r / steps, y + sy * r / steps
                s = _look(src, x, y)
                out = {"min": np.minimum, "max": np.maximum, "avg": np.add}[mode](out, s)
            if mode == "avg":
                out = out / (steps + 1)
        v = np.where(nf.valid, np.where(_strays(ctx, nf, xx + dx, yy + dy, r) if kind == "warp" else
                                        _strays(ctx, nf, x, y, r), v, out), 0).astype(np.float32)
    return v
