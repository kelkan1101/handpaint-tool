"""TRIAL (not on main): distance to a material or a mask in 3D, and the `material_blend` layer.

material_blend mixes the colours the layers below already have on the two sides of a border, so it is computed
again on every evaluate: change the moss colour and the blend follows. Nothing is saved as a picture.
"""
from __future__ import annotations

import numpy as np

from .project import HPError

STYLES = ("fade", "brush", "steps")
DEFAULTS = {"a": None, "b": None, "width_a": 0.20, "width_b": 0.075, "meet": 0.58, "strength": 1.0,
            "style": "brush", "ragged": 0.6, "scale": 0.28, "steps": 2, "spots": 0.4, "soft_px": 5.0,
            "size_scale": 1.0, "seed": 5}


def _ss(x, e0, e1):
    t = np.clip((x - e0) / np.maximum(np.asarray(e1) - e0, 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


def _unit(n):
    return (n - n.mean()) / max(float(n.std()), 1e-4)


def closest(Q, V, tris, reach):
    """Distance from points Q to a triangle mesh (exact point-triangle distance), 9 m where it is over `reach`."""
    from scipy.spatial import cKDTree
    A, B, C = V[tris[:, 0]], V[tris[:, 1]], V[tris[:, 2]]
    # candidates: triangles sampled densely enough that the nearest one is among the nearest samples
    n = np.clip(np.ceil(np.maximum(np.linalg.norm(B - A, axis=1), np.linalg.norm(C - A, axis=1)) / 0.04), 1, 60).astype(int)
    pts, own = [], []
    for i, m in enumerate(n):
        u, v = np.meshgrid(np.linspace(0, 1, m + 1), np.linspace(0, 1, m + 1))
        s = u + v <= 1 + 1e-9
        u, v = u[s][:, None], v[s][:, None]
        pts.append(A[i] + u * (B[i] - A[i]) + v * (C[i] - A[i]))
        own.append(np.full(len(u), i))
    own = np.concatenate(own)
    tree = cKDTree(np.concatenate(pts))
    out = np.full(len(Q), 9.0)
    near = np.isfinite(tree.query(Q, distance_upper_bound=reach + 0.04, workers=-1)[0])
    if not near.any():
        return out
    Q = Q[near]
    _, j = tree.query(Q, k=6, workers=-1)
    best = np.full(len(Q), np.inf)
    for col in range(j.shape[1]):
        f = own[j[:, col]]
        best = np.minimum(best, _pt_tri(Q, A[f], B[f], C[f]))
    out[near] = best
    return out


def _pt_tri(P, A, B, C):
    ab, ac, ap = B - A, C - A, P - A
    n = np.cross(ab, ac)
    nn = np.maximum((n * n).sum(1), 1e-18)
    w2 = (np.cross(ab, ap) * n).sum(1) / nn
    w1 = (np.cross(ap, ac) * n).sum(1) / nn
    inside = (w1 >= 0) & (w2 >= 0) & (w1 + w2 <= 1)
    d = np.where(inside, np.abs((ap * n).sum(1)) / np.sqrt(nn), np.inf)
    for a, b in ((A, B), (B, C), (C, A)):
        e = b - a
        t = np.clip(((P - a) * e).sum(1) / np.maximum((e * e).sum(1), 1e-18), 0, 1)[:, None]
        d = np.minimum(d, np.linalg.norm(P - a - t * e, axis=1))
    return d


class Border:
    """Two sides a, b of a border and each texel's distance to the other side, in metres. Cached per evaluate."""

    def __init__(self, gctx, a, b, reach=1.0):
        from scipy.spatial import cKDTree
        self.kept = {}
        P, N, _ = gctx.surface()
        self.P, self.N = P, N
        me = gctx.mesh
        self.ma, self.mb = gctx.mask(a), gctx.mask(b)
        if not self.ma.any() or not self.mb.any():
            raise HPError("no_faces", f"material '{a}' or '{b}' has no pixels on this set")
        self.da = np.full(P.shape[:2], 9.0, np.float32)   # on a: distance to b
        self.db = np.full(P.shape[:2], 9.0, np.float32)
        side = lambda m: me["tris"][me["mat"] == gctx.materials.index(m)]  # noqa: E731
        self.da[self.ma] = closest(P[self.ma], me["V"], side(b), reach)
        self.db[self.mb] = closest(P[self.mb], me["V"], side(a), reach)
        self.ta = cKDTree(P[self.ma])
        self.tb = cKDTree(P[self.mb])


class MaskBorder:
    """The same two sides inside ONE material: b = where another layer (painted moss) covers, a = the rest."""

    def __init__(self, gctx, a, cover):
        from scipy.spatial import cKDTree
        self.kept = {}
        P, N, _ = gctx.surface()
        self.P, self.N = P, N
        all_ = gctx.mask(a)
        self.mb, self.ma = all_ & (cover > 0.5), all_ & (cover <= 0.5)
        self.da = np.full(P.shape[:2], 9.0, np.float32)
        self.db = np.full(P.shape[:2], 9.0, np.float32)
        self.ta, self.tb = cKDTree(P[self.ma]), cKDTree(P[self.mb])
        self.da[self.ma] = self.tb.query(P[self.ma], workers=-1)[0]
        self.db[self.mb] = self.ta.query(P[self.mb], workers=-1)[0]


def _side_colour(B, tree, col, Q, k=12):
    """Colour of the other side at Q, from its nearest pixels (which pixels is kept with the border)."""
    key = (id(tree), len(Q))
    if key not in B.kept:
        d, i = tree.query(Q, k=k, workers=-1)
        B.kept[key] = i, 1 / (d + 0.01) ** 2
    i, w = B.kept[key]
    return (col[i] * w[..., None]).sum(1) / w.sum(1)[:, None]


def _soft(below, mask, px):
    from scipy import ndimage as ndi
    w = np.maximum(ndi.gaussian_filter(mask.astype(np.float32), px), 1e-4)
    return np.stack([ndi.gaussian_filter(below[..., k] * mask, px) / w for k in range(3)], -1)


def blend_layer(p, B: Border, below):
    """(rgb, alpha). p: DEFAULTS. meet = share of b's colour right at the contact, the same from both sides."""
    from .noise import fbm3
    from .weathering import _alpha_image, triplanar
    H, W = below.shape[:2]
    k, seed = float(p["size_scale"]), int(p["seed"])
    style, rag = p["style"], float(p["ragged"])
    rgb, al = below.copy(), np.zeros((H, W), np.float32)
    meet = float(p["meet"])
    for m, tree, src, dist, width, top, sgn in (
            (B.ma, B.tb, B.mb, B.da, p["width_a"] * k, meet, 1), (B.mb, B.ta, B.ma, B.db, p["width_b"] * k, 1 - meet, -1)):
        if width <= 0:
            continue
        near = m & (dist < width * (4 if sgn > 0 else 2))
        if not near.any():
            continue
        Q, d = B.P[near], dist[near]
        rgb[near] = _side_colour(B, tree, _soft(below, src, float(p["soft_px"]))[src], Q)
        if style == "fade":
            a = (1 - _ss(d, 0.0, width)) * top
        else:
            n = _unit(fbm3(Q, float(p["scale"]) * k * (1 if sgn > 0 else 0.43), 3, seed + (0 if sgn > 0 else 3)))
            w = np.clip(width * (1 + 0.8 * rag * n), 0.3 * width, 1.9 * width)
            a = 1 - _ss(d, 0.0, w)
            if sgn > 0 and rag > 0:
                t = _unit(triplanar(_alpha_image("hp01_mask_moss"), Q, B.N[near], 0.9 * k))
                a = np.clip(a + 0.9 * rag * np.clip(t, -1.2, 1.2) * a * (1 - a), 0, 1)
            if style == "steps":
                q = max(1, int(p["steps"]))
                e = a * q + 0.0
                f = np.floor(e)
                a = (f + _ss(e - f, 0.42, 0.58)) / q
            a = a * top
            if sgn > 0 and p["spots"] > 0:
                s = _unit(fbm3(Q, 0.42 * k, 3, seed + 26))
                s = _ss(s, 1.45, 2.1) * (1 - _ss(d, 1.3 * width, 3.7 * width)) * float(p["spots"])
                a = np.maximum(a, s)
        al[near] = a * float(p["strength"])
    return rgb.astype(np.float32), al
