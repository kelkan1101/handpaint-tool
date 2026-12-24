"""TRIAL (not on main): cracks kept as lines on the model, drawn with a crack brush.

A line: {"points": [[x,y,z],...] metres, first point = where the crack opens, "brush": name, "width": metres
(null = brush's), "strength": 0..1, "seed": n}. A brush says how width and darkness run along the line, how the
line kinks, and which branches grow from it. Colour comes from the layers below (darker core, lighter lip), so one
brush fits every stone colour, and width_scale / layer opacity thin or fade all cracks at once.
"""
from __future__ import annotations

import numpy as np

# width profile: list of [position 0..1, share of width]; fade = darkness left at the end; kink = sideways jitter as
# a share of the segment; branches = [count, length share, width share]
BRUSHES = {
    "nut_chinh": {"label": "Nứt chính", "width": 0.022, "profile": [[0, 0.25], [0.05, 1.0], [0.2, 0.68], [0.5, 0.45], [1, 0.12]],
                  "fade": 0.55, "kink": 0.16, "step": 0.10, "branches": [1, 0.22, 0.5]},
    "nut_toc": {"label": "Nứt tóc", "width": 0.012, "profile": [[0, 0.7], [0.3, 1.0], [1, 0.3]],
                "fade": 0.4, "kink": 0.20, "step": 0.07, "branches": [0, 0, 0]},
    "khia_mep": {"label": "Khía mép", "width": 0.030, "profile": [[0, 0.3], [0.14, 1.0], [0.45, 0.6], [1, 0.05]],
                 "fade": 0.85, "kink": 0.06, "step": 0.08, "branches": [0, 0, 0]},
    "nut_y": {"label": "Nứt chữ Y", "width": 0.022, "profile": [[0, 0.25], [0.06, 1.0], [0.5, 0.6], [1, 0.12]],
              "fade": 0.6, "kink": 0.16, "step": 0.09, "branches": [2, 0.45, 0.7]},
    "nut_giua": {"label": "Nứt giữa mặt", "width": 0.020, "profile": [[0, 0.05], [0.4, 1.0], [1, 0.05]],
                 "fade": 0.8, "kink": 0.14, "step": 0.08, "branches": [0, 0, 0]},
}


def _resample(pts, step):
    pts = np.asarray(pts, float)
    ln = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    n = max(2, int(round(ln[-1] / step)) + 1)
    t = np.linspace(0, ln[-1], n)
    return np.stack([np.interp(t, ln, pts[:, k]) for k in range(3)], 1), ln[-1]


def build(line, tree, SP, SN, wobble=1.0):
    """One stored line -> [(points, width per point, darkness per point)], branches included."""
    b = BRUSHES[line.get("brush", "nut_chinh")]
    rng = np.random.default_rng(int(line.get("seed", 1)))
    w0 = float(line.get("width") or b["width"])
    pts, L = _resample(line["points"], min(b["step"], 0.25 * max(_len(line["points"]), 1e-3)))
    out = []

    def stick(q):
        return SP[tree.query(q)[1]]

    def kinked(p):
        nr = SN[tree.query(p)[1]]
        t = np.gradient(p, axis=0)
        s = np.cross(nr, t)
        s /= np.maximum(np.linalg.norm(s, axis=1, keepdims=True), 1e-9)
        j = rng.normal(0, 1, len(p)) * b["kink"] * b["step"] * wobble
        j[0] = 0
        return stick(p + s * j[:, None]), s

    def add(p, w, dark):
        u = np.linspace(0, 1, len(p))
        x, y = zip(*b["profile"])
        fine, _ = _resample(p, 0.0025)
        fine = _smooth(stick(fine), 12.0)   # texel centres are a grid: smooth the snapped path or it looks stepped
        v = np.linspace(0, 1, len(fine))
        out.append((fine, w * np.interp(v, x, y), dark * (1 - (1 - b["fade"]) * v)))
        return u

    p, side = kinked(pts)
    k = float(line.get("strength", 1.0))
    add(p, w0, k)
    nb, bl, bw = b["branches"]
    for i in range(nb if len(p) > 3 else 0):
        at = int(np.clip(round((0.3 + 0.35 * i + 0.12 * rng.random()) * (len(p) - 1)), 1, len(p) - 2))
        t = p[at + 1] - p[at]
        t /= max(np.linalg.norm(t), 1e-9)
        sg = 1 if (i + int(line.get("seed", 1))) % 2 else -1
        d = t * 0.8 + side[at] * sg * 0.7
        q = p[at] + np.linspace(0, 1, 6)[:, None] * d * L * bl
        q, _ = kinked(q)
        add(np.vstack([p[at], q[1:]]), w0 * bw * np.interp(at / len(p), *zip(*b["profile"])) * 1.2, k * 0.8)
    return out


def _smooth(p, sigma):
    from scipy.ndimage import gaussian_filter1d
    if len(p) < 5:
        return p
    q = gaussian_filter1d(p, sigma, axis=0, mode="nearest")
    q[0], q[-1] = p[0], p[-1]
    return q


def _len(p):
    return float(np.linalg.norm(np.diff(np.asarray(p, float), axis=0), axis=1).sum())


def crack_fields(p, g):
    """(core, lip) coverage 0..1."""
    from scipy.spatial import cKDTree
    from .noise import fbm3
    from .generators import _texel
    P, N, _ = g.surface()
    v = g.valid
    SP, SN = P[v], N[v]
    tree = cKDTree(SP)
    px = _texel(g)
    core, lip = np.zeros(len(SP), np.float32), np.zeros(len(SP), np.float32)
    ws = float(p["width_scale"])
    for line in p["lines"]:
        for pts, w, dk in build(line, tree, SP, SN, float(p["wobble"]) * 2):
            r = float(w.max()) * ws * 2.5 + 4 * px
            idx = np.unique(np.concatenate([np.asarray(i, int) for i in tree.query_ball_point(pts, r)]))
            Q = SP[idx]
            # a crack belongs to the surface it runs on: skip texels of a wall facing elsewhere that is only close by
            d, j = cKDTree(pts).query(Q)
            n_line = SN[tree.query(pts)[1]]
            ok = ((SN[idx] * n_line[j]).sum(1) > 0.25)
            wv = w[j] * ws * (0.75 + 0.5 * fbm3(Q, 0.12, 2, 9))
            half = np.maximum(wv * 0.5, 0.0)
            # thinner than a texel: keep the line, lower the darkness by the missing width
            thin = np.minimum(1.0, 2 * half / px)
            a = np.clip((np.maximum(half, 0.5 * px) - d) / (1.5 * px) + 0.5, 0, 1) * thin * dk[j] * ok
            core[idx] = np.maximum(core[idx], a)
            # lip on one side of the whole crack: below it on walls, towards -y (viewer) on tops
            t = np.gradient(pts, axis=0)
            side = np.cross(n_line, t)
            side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
            away = np.where(np.abs(n_line[:, 2:3]) < 0.8, [[0, 0, -1.0]], [[0.25, -1.0, 0]])
            sg = 1.0 if (side * away).sum() >= 0 else -1.0
            off = ((Q - pts[j]) * side[j]).sum(1) * sg * float(p["lip_side"])
            wl = np.maximum(half * 0.9, 0.7 * px)
            band = np.clip((wl - np.abs(d - half - wl)) / (1.5 * px) + 0.5, 0, 1) * np.clip(off / (0.6 * px), 0, 1) * dk[j] * ok
            lip[idx] = np.maximum(lip[idx], band * thin)
    C, K = np.zeros(v.shape, np.float32), np.zeros(v.shape, np.float32)
    C[v], K[v] = core, np.clip(lip - core, 0, 1)
    return C, K


def crack_layer(p, fields, below):
    from .stack import parse_hex
    C, K = fields
    dark = below * (1 - float(p["dark"]))
    if p.get("tint"):
        t = np.array(parse_hex(p["tint"]), np.float32)
        dark = 0.6 * dark + 0.4 * t * (1 - float(p["dark"]) * 0.5)
    light = np.clip(below * (1 + 0.55 * float(p["lip"])) + 0.03 * float(p["lip"]), 0, 1)
    rgb = below * (1 - K[..., None]) + light * K[..., None]
    rgb = rgb * (1 - C[..., None]) + dark * C[..., None]
    return rgb.astype(np.float32), np.ones(C.shape, np.float32)
