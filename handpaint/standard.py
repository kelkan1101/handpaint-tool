"""The standard stylized library: the maps, generators and automatic cracks behind the std_* smart materials.

Maps, both made with the `position` bake (no extra bake pass)
  relief   height of the high poly over the low poly's face, in metres along the low face's normal. Projects baked
           before 0.1.9 get it from position.png. Not the same as the name `height`, which is the vertical position (Z).
  part     which loose piece of the high poly (stone, tile, plank) each texel shows. Without it, or with a high poly
           that is one fused mesh, the loose pieces or the flat areas of the low poly are used.
Generators (kind "mask": the PNG holds only a grey mask, the colour stays a palette role of the layer)
  std_form, std_part_tone, std_part_gradient, std_rust, std_line, std_grain, std_glaze, std_strokes, std_cover,
  std_cover_tone
Cracks: auto_cracks() draws the lines of a crack_lines layer that has an `auto` recipe, with the crack brushes.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .project import HPError


# ------------------------------------------------------------------ low poly under each texel
def low_fields(me, size):
    """(P, N, tri): position and face normal of the low poly at each texel, tri = -1 outside the islands."""
    from .meshio import face_normals
    V, tris, uv = me["V"], me["tris"], me["uv"]
    fn = face_normals(V, tris)
    P = np.zeros((size, size, 3), np.float32)
    N = np.zeros((size, size, 3), np.float32)
    G = np.full((size, size), -1, np.int32)
    for i, t in enumerate(tris):
        q = uv[i] * size
        x0, y0 = np.maximum(np.floor(q.min(0)).astype(int) - 1, 0)
        x1, y1 = np.minimum(np.ceil(q.max(0)).astype(int) + 1, size)
        if x0 >= x1 or y0 >= y1:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
        a, b, c = q
        ar = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if abs(ar) < 1e-9:
            continue
        w1 = ((gx - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (gy - a[1])) / ar
        w2 = ((b[0] - a[0]) * (gy - a[1]) - (gx - a[0]) * (b[1] - a[1])) / ar
        e = 0.75 / max(np.sqrt(abs(ar)), 1.0)
        ok = (w1 >= -e) & (w2 >= -e) & (w1 + w2 <= 1 + e)
        inside = (w1 >= 0) & (w2 >= 0) & (w1 + w2 <= 1)
        ok &= inside | (G[y0:y1, x0:x1] < 0)
        w1, w2 = w1[..., None], w2[..., None]
        p = V[t[0]] * (1 - w1 - w2) + V[t[1]] * w1 + V[t[2]] * w2
        P[y0:y1, x0:x1][ok] = p[ok]
        N[y0:y1, x0:x1][ok] = fn[i]
        G[y0:y1, x0:x1][ok] = i
    return P, N, G


def relief_metres(P_high, me):
    P, N, G = low_fields(me, P_high.shape[0])
    r = ((P_high - P) * N).sum(-1)
    r[G < 0] = 0
    return r.astype(np.float32), G >= 0


def write_relief(P_high, me, path):
    """16-bit grey: 0.5 = level with the low face; the range in metres goes in relief.json."""
    from .blender_ops import _write_png16
    r, ok = relief_metres(P_high, me)
    rng = float(max(np.percentile(np.abs(r[ok]), 99.5), 1e-4)) if ok.any() else 1e-4
    a = np.clip(0.5 + r / (2 * rng), 0, 1)
    a[~ok] = 0.5
    _write_png16(np.repeat(np.round(a * 65535).astype(np.uint16)[..., None], 3, -1), Path(path))
    Path(path).with_suffix(".json").write_text(json.dumps({"range_m": rng, "zero": 0.5}) + "\n", encoding="utf-8")
    return rng


def read_relief(ctx):
    """Relief in metres for a texture set: relief.png, else from the position bake (clipped to the low poly's
    bounding box there, so parts that stick out of the box read a little low)."""
    d = ctx.B.dir
    if (d / "relief.png").exists():
        from .maps import read_png
        rng = json.loads((d / "relief.json").read_text(encoding="utf-8"))["range_m"]
        return (read_png(d / "relief.png")[..., 0] - 0.5) * 2 * rng
    return relief_metres(ctx.P, ctx.mesh)[0]


def loose_parts(nv, edges):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    e = np.asarray(edges).reshape(-1, 2)
    return connected_components(coo_matrix((np.ones(len(e), np.int8), (e[:, 0], e[:, 1])), (nv, nv)), directed=False)[1]


# ------------------------------------------------------------------ generators
_COVER = {
    "material": None, "coverage": 0.80, "up": 0.55, "overhang": 0.035, "patch": 0.10, "min_width": 0.30, "narrow": 0.9,
    "shape_weight": 0.45, "edge_noise": 0.8, "seed": 23, "size_scale": 1.0}
GENS = {
    "std_form": ("mask", {
        "material": None, "source": "ao", "side": "dark", "levels": [0.12, 0.75], "radius": 0.06, "bands": 0,
        "band_soft": 0.35, "breakup": 0.25, "breakup_scale": 0.10, "seed": 3, "size_scale": 1.0},
        ["material"], "form mass from the AO map, the relief map or both (source ao | relief | both), side dark | light"),
    "std_part_tone": ("color", {
        "material": None, "value": 0.16, "warm": 0.05, "steps": 5, "seed": 7, "size_scale": 1.0},
        ["material"], "each stone, tile or plank its own tone (part map; low poly faces when there is none); grey 0.5 = "
                      "no change, blend soft_light"),
    "std_part_gradient": ("color", {
        "material": None, "amount": 0.18, "axis": "z", "gamma": 1.0, "flip": False, "seed": 5, "size_scale": 1.0},
        ["material"], "dark to light along each stone, tile or plank on its own height (axis z | long | short)"),
    "std_rust": ("mask", {
        "material": None, "texture": "metal_plate", "tile": 0.9, "blur_small": 5.0, "blur_cluster": 14.0,
        "contrast": 1.3, "size_scale": 1.0},
        ["material"], "rust-shaped tonal patches in the material's own colour (the role of the layer)"),
    "std_line": ("mask", {
        "material": None, "side": "light", "width": 0.006, "strength": 1.0, "threshold": 0.35, "glow": 0.25,
        "break": 0.35, "break_scale": 0.10, "up_bias": 0.35, "crevice": True, "relief": 0.0, "seed": 61,
        "size_scale": 1.0},
        ["material"], "thin line on the ridge of the curvature bake: side light = convex edges, dark = creases; "
                      "even width however wide the baked band is, plus a soft glow"),
    "std_grain": ("color", {
        "material": None, "period": 0.030, "amount": 0.30, "warp": 0.35, "stretch": 9.0, "knots": 1.2,
        "knot_size": 0.034, "line": 0.30, "bands": 0.10, "end_rings": True, "seed": 17, "size_scale": 1.0},
        ["material"], "stylized fake wood grain: a few long tapering lines along each plank that bend round knots, "
                      "each with a light lip; rings on end faces; grey 0.5 = no change, blend soft_light"),
    "std_glaze": ("color", {
        "material": None, "amount": 0.22, "streaks": 0.10, "streak_width": 0.012, "tip": 0.18, "bands": 4, "seed": 19,
        "size_scale": 1.0},
        ["material"], "roof tile paint: dark under the row above, light toward the tip, soft streaks down the slope"),
    "std_strokes": ("color", {
        "material": None, "size": 0.11, "amount": 0.16, "flat": 0.6, "stretch": 1.7, "fine": 0.35, "seed": 23,
        "size_scale": 1.0},
        ["material"], "flat brush dabs with clean rims, two sizes, value only; grey 0.5 = no change, blend soft_light"),
    "std_cover": ("mask", dict(_COVER),
        ["material"], "grass or moss lying on faces turned up and hanging over their rim; keeps to wide tops: a face "
                      "narrower than `min_width` (a stair tread, a ledge) stays bare but for its back corner"),
    "std_cover_tone": ("color", {**_COVER, "amount": 0.20},
        ["material"], "light and dark clumps inside the std_cover patch with the same settings; grey 0.5 = no change, "
                      "blend soft_light"),
}


def _ss(x, e0, e1):
    t = np.clip((x - e0) / (e1 - e0 if abs(e1 - e0) > 1e-9 else 1e-9), 0, 1)
    return t * t * (3 - 2 * t)


class Fields:
    """What the generators share: relief, parts, texel size, blurs that stay inside the UV islands."""

    def __init__(self, c):
        self.c = c
        self.P, self.N = c.P, c.N
        self.LP, self.LN, self.G = low_fields(c.mesh, c.H)
        self.ok = c.valid & (self.G >= 0)
        d = np.linalg.norm(self.LP[:, 1:] - self.LP[:, :-1], axis=-1)[self.ok[:, 1:] & self.ok[:, :-1]]
        self.px = float(np.median(d)) if len(d) else 0.002
        self._r = self._pt = None

    @property
    def relief(self):
        if self._r is None:
            self._r = read_relief(self.c)
        return self._r

    def blur(self, x, metres):
        from scipy.ndimage import gaussian_filter
        s = max(metres / self.px, 0.3)
        w = gaussian_filter(self.ok.astype(np.float32), s)
        return np.where(self.ok, gaussian_filter(x * self.ok, s) / np.maximum(w, 1e-4), x)

    def seam(self):
        if getattr(self, "_seam", None) is None:
            from scipy.ndimage import distance_transform_edt
            from scipy.spatial import cKDTree
            d = distance_transform_edt(self.ok)
            rim, core = self.ok & (d < 3.2), self.ok & (d >= 2.0)
            ci = np.flatnonzero(core)
            dd, j = cKDTree(self.LP.reshape(-1, 3)[ci]).query(self.LP[rim], k=10, workers=-1)
            w = np.exp(-(dd / (1.6 * self.px)) ** 2 + (dd[:, :1] / (1.6 * self.px)) ** 2)
            pad = distance_transform_edt(~self.ok, return_distances=False, return_indices=True)
            self._seam = (rim, ci[j], (w / w.sum(1, keepdims=True)).astype(np.float32), pad)
        return self._seam

    def bend(self):
        """Curvature read off the normal and position bakes (1 / metre, + convex, - crease). Far sharper than the
        AO-based curvature map, and needs no pass of its own."""
        if getattr(self, "_k", None) is None:
            from scipy.ndimage import maximum_filter, minimum_filter
            P, N, ok = self.P, self.N, self.ok
            tot = np.zeros(ok.shape, np.float32); wt = np.zeros(ok.shape, np.float32)
            for ax in (0, 1):
                a, b = [slice(None)] * 2, [slice(None)] * 2
                a[ax], b[ax] = slice(0, -1), slice(1, None)
                a, b = tuple(a), tuple(b)
                dP, dN = np.diff(P, axis=ax), np.diff(N, axis=ax)
                L2 = (dP ** 2).sum(-1)
                good = ok[a] & ok[b] & (L2 < (6 * self.px) ** 2)
                k = (dN * dP).sum(-1) / np.maximum(L2, (0.5 * self.px) ** 2) * good
                for s in (a, b):
                    tot[s] += k; wt[s] += good
            k = tot / np.maximum(wt, 1) * 2
            self._k = np.where(k > 0, minimum_filter(maximum_filter(k, 3), 3), k) * ok     # close pinholes on UV seams
        return self._k

    def ao(self):
        a = self.c.B.scalar("ao")
        return np.clip(a / max(float(np.percentile(a[self.ok], 90)), 1e-3), 0, 1)

    def parts(self):
        """(part index per texel, how it was found)"""
        if self._pt is None:
            c = self.c
            f = c.B.dir / "part.png"
            how = "part"
            if f.exists():
                from .maps import read_png
                p = np.round(read_png(f)[..., 0] * 65535).astype(np.int64) - 1
                u, cnt = np.unique(p[self.ok], return_counts=True)
                good = u[(cnt > 40) & (u >= 0)]
                bad = self.ok & ~np.isin(p, good)
            else:
                good = np.empty(0)
            if len(good) < 2:                       # one fused high poly: loose pieces of the low poly, then its faces
                me = c.mesh
                e = np.concatenate([me["tris"][:, [0, 1]], me["tris"][:, [1, 2]]])
                lab = loose_parts(len(me["V"]), e)[me["tris"][:, 0]]
                how = "low pieces"
                if lab.max() < 1:
                    lab, how = _face_groups(me, 34.0), "low faces"
                p = np.where(self.G >= 0, lab[np.maximum(self.G, 0)], -1)
                bad = np.zeros_like(self.ok)
            from scipy.ndimage import distance_transform_edt
            src = self.ok & ~bad
            iy, ix = distance_transform_edt(~src, return_distances=False, return_indices=True)
            p = p[iy, ix]
            order = part_order(c.B.dir) if how == "part" else None
            if order is None:
                _, p = np.unique(p, return_inverse=True)
            else:
                p = order[p]
            self._pt = (p.reshape(self.ok.shape), how)
        return self._pt

    def on_part(self):
        """Positions with bake misses put right. A ray that slips past the edge of its piece reads whatever stands
        behind it, metres away when several pieces share one texture; such a texel takes its place on the low poly."""
        if getattr(self, "_on", None) is None:
            p, _ = self.parts()
            pv, L = p[self.ok], self.LP[self.ok]
            size = np.zeros(p.max() + 1, np.float32)
            o = np.argsort(pv, kind="stable")
            for idx in np.split(o, np.flatnonzero(np.diff(pv[o])) + 1):
                q = L[idx]
                size[pv[idx[0]]] = np.median(np.linalg.norm(q - np.median(q, 0), axis=1))
            miss = self.ok & (np.linalg.norm(self.P - self.LP, axis=-1) > 0.5 * np.maximum(size[p], 1e-6))
            self._on = np.where(miss[..., None], self.LP, self.P) if miss.any() else self.P
        return self._on

    def part_frames(self):
        """Per part: centre, long / mid / short axes (columns), half lengths."""
        if getattr(self, "_fr", None) is None:
            def frame(q):
                m = q.mean(0)
                w, A = np.linalg.eigh(np.cov((q - m).T) + 1e-9 * np.eye(3)) if len(q) > 3 else (None, np.eye(3))
                A = A[:, ::-1]
                if A[2, 0] < 0:
                    A[:, 0] *= -1
                h = np.percentile(np.abs((q - m) @ A), 98, axis=0) if len(q) else np.ones(3)
                return m, A, np.maximum(h, 1e-3)

            p, _ = self.parts()
            out = {}
            pv, raw, X, N = p[self.ok], self.P[self.ok], self.on_part()[self.ok], self.LN[self.ok]
            o = np.argsort(pv, kind="stable")
            cut = np.flatnonzero(np.diff(pv[o])) + 1
            for idx in np.split(o, cut):
                idx = idx[:: max(len(idx) // 4000, 1)]
                f = frame(raw[idx])
                # less than 2 and 15 degrees off is not seen: there the finished picture stays as it was
                square = f[2][1] < 1.15 * f[2][2]
                if (raw[idx] != X[idx]).any():           # a few far texels are enough to turn the long axis sideways
                    g = frame(X[idx])
                    turn = np.degrees(np.arccos(np.clip(np.abs((f[1] * g[1]).sum(0)), 0, 1)))
                    if turn[0] > 2 or turn[1] > 15 and not square:
                        f, square = g, g[2][1] < 1.15 * g[2][2]
                if square:                               # the points alone do not say where the sides of a square leg are
                    e = _turns(N[idx], f[1])
                    if abs(e) >= 0.5 and abs(np.angle(e)) > np.radians(4 * 15):
                        t, A = np.angle(e) / 4, f[1].copy()
                        A[:, 1], A[:, 2] = (f[1][:, 1] * np.cos(t) + f[1][:, 2] * np.sin(t),
                                            f[1][:, 2] * np.cos(t) - f[1][:, 1] * np.sin(t))
                        f = (f[0], A, np.maximum(np.percentile(np.abs((X[idx] - f[0]) @ A), 98, axis=0), 1e-3))
                out[int(pv[idx[0]])] = f
            self._fr = out
        return self._fr


def part_order(d):
    """Number of each piece of the high poly in the random draws (tone, grain), or None for a bake older than 0.1.13.
    Those count only the pieces big enough to see, so one more visible piece at a larger size renumbered all after it."""
    f = Path(d) / "part_order.json"
    if not f.is_file():
        return None
    o = json.loads(f.read_text(encoding="utf-8"))
    first = [x for x in o["first"] if 0 <= x < o["pieces"]]
    out = np.empty(o["pieces"], np.int64)
    out[first + sorted(set(range(o["pieces"])) - set(first))] = np.arange(o["pieces"])
    return out


def _keep_order(d, n, p, ok, ok_at):
    """Written with part.png, whose pieces are p: the pieces big enough to see in a 1K texture get the first numbers, at
    every size. A project baked before 0.1.13 keeps the numbers its finished picture was made with."""
    from .maps import read_png
    f, old = d / "part_order.json", d / "part.png"
    if f.is_file() and json.loads(f.read_text(encoding="utf-8"))["pieces"] == n:
        return
    least = 40 * (p.shape[0] / 1024) ** 2
    if old.is_file() and not f.is_file():
        p, least = np.round(read_png(old)[..., 0] * 65535).astype(np.int64), 40
        ok = ok if ok.shape == p.shape else ok_at(p.shape[0])
    u, cnt = np.unique(p[ok], return_counts=True)
    f.write_text(json.dumps({"pieces": n, "first": [int(x) - 1 for x in u[(cnt > least) & (u > 0)]]}) + "\n", encoding="utf-8")


def _turns(n, A):
    """Which ways the sides of a piece face round its long axis: length 1 when they keep to four directions a quarter turn
    apart (its angle / 4 = how far those are off the piece's axes), near 0 when they face every way."""
    u, v = n @ A[:, 1], n @ A[:, 2]
    side = np.hypot(u, v) > 0.6
    return np.exp(4j * np.arctan2(v[side], u[side])).mean() if side.sum() > 40 else 1.0


def _round(n, A):
    """A log, a turned leg or a peg, and not a plank or a squared beam, whichever way that one is turned."""
    return abs(_turns(n, A)) < 0.5


def _face_groups(me, deg):
    from .meshio import edge_faces, face_normals
    fn = face_normals(me["V"], me["tris"])
    cs = np.cos(np.radians(deg))
    e = [(i, j) for fs in edge_faces(me["tris"]).values() for i in fs for j in fs if i < j and fn[i] @ fn[j] > cs]
    return loose_parts(len(me["tris"]), e if e else [(0, 0)])


def _fields(c):
    f = getattr(c, "_std", None)
    if f is None:
        f = c._std = Fields(c)
    return f


def _rand(n, seed, k):
    return np.random.default_rng([int(seed), k]).random(n).astype(np.float32)


def _grey(v, warm=0.0):
    v = np.asarray(v, np.float32)
    w = np.broadcast_to(np.asarray(warm, np.float32), v.shape)
    return np.stack([0.5 + v + w, 0.5 + v, 0.5 + v - 1.3 * w], -1)


def _mask(a, sel):
    return np.repeat((np.clip(a, 0, 1) * sel)[..., None], 3, -1)


def gen_form(c, r):
    F = _fields(c); sel = c.mask(r["material"]); k = r["size_scale"]
    v = np.zeros(sel.shape, np.float32)
    dark = r["side"] == "dark"
    if r["source"] in ("ao", "both"):
        a = F.ao()
        v = 1 - a if dark else a
    if r["source"] in ("relief", "both"):
        h = F.relief - F.blur(F.relief, r["radius"] * k)
        s = max(float(np.percentile(np.abs(h[sel & F.ok]), 96)), 1e-5)
        q = np.clip((-h if dark else h) / s * (0.8 if dark else 0.5) + (0.0 if dark else 0.5), 0, 1)
        v = q if r["source"] == "relief" else (np.maximum(v, q) if dark else v * (0.55 + 0.45 * q))
    a = _ss(v, *r["levels"])
    if r["breakup"] > 0:
        a = a * (1 - r["breakup"] * _ss(c.nz(r["breakup_scale"] * k, 2, int(r["seed"])), 0.45, 0.75))
    if r["bands"] >= 2:
        n = int(r["bands"]); f = a * n; i = np.floor(f)
        a = np.clip((i + _ss(f - i, 0.5 - r["band_soft"] / 2, 0.5 + r["band_soft"] / 2)) / n, 0, 1)
    return _mask(a, sel), {"cover": round(float(a[sel].mean()), 3)}


def gen_part_tone(c, r):
    F = _fields(c); sel = c.mask(r["material"])
    p, how = F.parts(); n = p.max() + 1
    v = _rand(n, r["seed"], 1) * 2 - 1
    if r["steps"] >= 2:
        v = np.round((v + 1) / 2 * (r["steps"] - 1)) / (r["steps"] - 1) * 2 - 1
    w = _rand(n, r["seed"], 2) * 2 - 1
    if how == "part":                                    # a piece that lies well under the rest is mortar or backing: dark, plain
        from scipy.ndimage import median
        there = np.unique(p[F.ok])
        med = np.atleast_1d(median(F.relief[F.ok], p[F.ok], there))
        mid = np.median(med); sunk = there[med < mid - max(4 * np.median(np.abs(med - mid)), 0.006)]
        v[sunk], w[sunk] = -1.0, 0.0
    d = v[p] * r["value"]
    d = d - d[sel].mean()
    img = _grey(d, w[p] * r["warm"]); img[~sel] = 0.5
    return img, {"parts": int(len(np.unique(p[sel]))), "from": how}


def gen_part_gradient(c, r):
    F = _fields(c); sel = c.mask(r["material"])
    p, how = F.parts()
    ax = r["axis"]
    s = F.P[..., 2] if ax == "z" else np.zeros(sel.shape, np.float32)
    if ax != "z":
        for i, (m, A, h) in F.part_frames().items():
            q = p == i
            a = A[:, 0 if ax == "long" else 1]
            s[q] = (F.P[q] - m) @ (a if a[2] >= 0 else -a)
    lo, hi = np.zeros(p.max() + 1), np.ones(p.max() + 1)
    pv, sv = p[F.ok], s[F.ok]
    o = np.argsort(pv, kind="stable")
    for idx in np.split(o, np.flatnonzero(np.diff(pv[o])) + 1):
        lo[pv[idx[0]]], hi[pv[idx[0]]] = np.percentile(sv[idx], [3, 97])
    t = np.clip((s - lo[p]) / np.maximum(hi[p] - lo[p], 1e-3), 0, 1) ** r["gamma"]
    t = 1 - t if r["flip"] else t
    img = _grey((t - 0.5) * 2 * r["amount"]); img[~sel] = 0.5
    return img.astype(np.float32), {"from": how}


def gen_rust(c, r):
    from .generators import gen_rust_variation
    sel = c.mask(r["material"])
    col, info = gen_rust_variation(c, {**r, "color_lo": "#000000", "color_hi": "#ffffff"})
    a = np.clip((col[..., 0] - 0.5) * r["contrast"] + 0.5, 0, 1)
    return _mask(a, sel), info


def _specks(a, ok, length):
    """Marks shorter than `length` texels: grain of the bake or pits of the sculpt, not lines. Marks that touch an
    island rim stay, they go on across the seam."""
    from scipy import ndimage as ndi
    lab, n = ndi.label(a > 0.04, np.ones((3, 3)))
    if not n:
        return np.zeros(a.shape, bool)
    box = np.array([[s[0].stop - s[0].start, s[1].stop - s[1].start] for s in ndi.find_objects(lab)])
    small = np.r_[False, np.hypot(box[:, 0], box[:, 1]) < length]
    small[np.unique(lab[ok & ~ndi.binary_erosion(ok, iterations=2)])] = False
    return small[lab]


def gen_line(c, r):
    F = _fields(c); sel = c.mask(r["material"]); k = r["size_scale"]
    light = r["side"] == "light"
    w = max(r["width"] * k, 1.6 * F.px)
    b = F.bend() if light else -F.bend()
    b = np.maximum(b, 0)                                 # 1 = the model's sharpest edges, whatever its size and bake radius
    b = np.clip(b / max(float(np.percentile(b[sel & F.ok], 97.5)), 0.12 / w), 0, 1.2)
    v1 = F.blur(b, 0.40 * w)
    ridge = v1 - 0.72 * F.blur(b, 1.5 * w)               # the crest of the band, however wide the bake rounded it
    core = _ss(ridge, 0.16 * r["threshold"], 0.62 * r["threshold"])
    glow = _ss(F.blur(b, 1.3 * w), 0.05, 0.42)
    dots = _specks(core, F.ok, 5 * w / F.px)
    core, glow = core * ~dots, glow * (1 - F.blur(dots.astype(np.float32), 0.8 * w))
    if r["relief"] > 0:                                  # joints: what lies clearly under its surroundings
        h = F.relief - F.blur(F.relief, 0.05 * k)
        hs = max(float(np.percentile(np.abs(h[sel & F.ok]), 97)), 1e-5)
        core = np.maximum(core, r["relief"] * _ss((-h if not light else h) / hs, 0.35, 0.8))
    seed = int(r["seed"])
    n = c.nz(r["break_scale"] * k, 2, seed)
    core = core * (1 - r["break"] * (1 - _ss(n, 0.32, 0.55))) * (0.8 + 0.4 * c.nz(0.3 * r["break_scale"] * k, 2, seed + 1))
    if light:
        up = _ss(F.N[..., 2], -0.35, 0.75)
        b = 1 - r["up_bias"] + r["up_bias"] * up
        core, glow = core * b, glow * b
        if r["crevice"]:
            vis = _ss(F.ao(), 0.30, 0.65)
            core, glow = core * vis, glow * vis
    a = np.maximum(np.clip(core, 0, 1), r["glow"] * glow) * r["strength"]
    return _mask(a, sel), {"line_px": int((core[sel] > 0.5).sum())}


def gen_grain(c, r):
    from .noise import fbm3
    F = _fields(c); sel = c.mask(r["material"]); k = r["size_scale"]
    p, how = F.parts(); seed = int(r["seed"])
    out = np.zeros(sel.shape, np.float32)
    ks = r["knot_size"] * k
    P = F.on_part()
    rounds = 0
    for i, (m, A, h) in F.part_frames().items():
        q = (p == i) & sel & F.ok
        if not q.any():
            continue
        per = r["period"] * k
        X = P[q] - m
        n = F.LN[q]
        a = A[:, 0]
        S = X @ a
        rng = np.random.default_rng([seed, i])
        end = np.abs(n @ a) > 0.8
        turned = _round(n, A)
        if turned:                                       # one sheet of grain rolled round the piece
            rounds += 1
            u, v = X @ A[:, 1], X @ A[:, 2]
            rad = max(float(np.median(np.hypot(u, v)[~end])), 1e-4)
            lines = max(int(round(2 * np.pi * rad / per)), 3)
            per = 2 * np.pi * rad / lines                # a whole number of lines, so the sheet closes without a seam
            ang = np.arctan2(v, u)
            T = ang * rad
            side = np.zeros(len(S), bool)
            key = np.full(len(S), rng.uniform(0, 50))
            roll = lambda w: (key + np.cos(ang) * rad / w, np.sin(ang) * rad / w)      # noqa: E731 - position round the piece
            Q = np.stack([S / (r["stretch"] * per), *roll(3.2 * per)], -1).astype(np.float32)
        else:
            b = np.cross(n, a); b /= np.maximum(np.linalg.norm(b, axis=1, keepdims=True), 1e-6)
            big = np.abs(b).argmax(1); b *= np.sign(b[np.arange(len(b)), big])[:, None]
            T = (X * b).sum(1)
            side = (np.abs(n @ A[:, 2]) < 0.6)
            key = rng.uniform(0, 50) + side * 7.3 + (n @ A[:, 2] > 0) * 3.1
            Q = np.stack([S / (r["stretch"] * per), T / (3.2 * per), key], -1).astype(np.float32)
        # slow sway of the whole grain along the plank
        t = T + (fbm3(Q, 1.0, 2, seed) - 0.5) * 2 * r["warp"] * 1.6 * per
        near = np.zeros(len(T), np.float32)
        # a plank shows its knots on both faces; a round piece has them once, spread over twice the surface
        nk = rng.poisson((2 if turned else 1) * r["knots"] * min(h[0] / 0.5, 1.5)) if h[1] > 1.2 * ks else 0
        for _ in range(nk):
            s0, t0 = rng.uniform(-.75, .75) * h[0], rng.uniform(-.45, .45) * h[1]
            z = ks * rng.uniform(.7, 1.15)
            if turned:                                   # anywhere round the piece, the shorter way round to it
                t0 = rng.uniform(-np.pi, np.pi) * rad
                t0 = t0 + 2 * np.pi * rad * np.round((T - t0) / (2 * np.pi * rad))
            ds, dt = (S - s0) / 2.1, T - t0
            rho = np.sqrt(ds ** 2 + dt ** 2)
            w = np.exp(-(rho / (1.7 * z)) ** 2) * ~side
            t = t * (1 - w) + (t0 + np.sign(dt) * rho + 0.3 * per) * w       # lines part and flow round the knot
            near = np.maximum(near, _ss(z * .62 - rho, -0.15 * z, 0.15 * z) * ~side)
        if r["end_rings"] and end.any():
            c2 = A[:, 1] * h[1] * .3
            t[end] = np.linalg.norm((X - c2) - (X @ a)[:, None] * a, axis=1)[end]
        g = t / per + rng.uniform(0, 9)
        lid = np.floor(g)
        # every line its own thickness; it thins out and stops along the plank
        name = lid % lines if turned else lid
        L = np.stack([S / (r["stretch"] * 1.5 * per), name * 1.77 + key, np.full(len(S), 0.5)], -1).astype(np.float32)
        th = fbm3(L, 1.0, 2, seed + 5)
        idr = (np.sin(name * 12.9898 + key * 3.1) * 43758.5453) % 1.0
        width = r["line"] * _ss(th, 0.36, 0.72) * (0.45 + 0.75 * idr)
        f = np.abs(g - lid - 0.5)
        line = _ss(width * 0.5 - f, -0.05, 0.05) * (width > 0.03)
        lip = _ss(width * 0.5 - np.abs(g - lid - 0.5 - (width * .5 + .09)), -0.05, 0.08) * (width > 0.05) * 0.4
        B = [S / (r["stretch"] * 2 * per), *(roll(per / .42) if turned else (g * .42, key * np.ones(len(S))))]
        band = np.round((fbm3(np.stack(B, -1).astype(np.float32), 1.0, 2, seed + 9)) * 3) / 3 - .5
        out[q] = r["bands"] * 2 * band * (1 - near) + (-line + lip) * r["amount"] * (1 - near) - near * r["amount"] * .75
    img = _grey(out, -out * 0.12); img[~sel] = 0.5
    return img, {"parts": len(F.part_frames()), "round_parts": rounds, "from": how}


def gen_glaze(c, r):
    from .noise import fbm3
    F = _fields(c); sel = c.mask(r["material"]); k = r["size_scale"]
    p, how = F.parts()
    g, _ = gen_part_gradient(c, {"material": r["material"], "axis": "z", "gamma": 1.0, "flip": True, "amount": 0.5})
    t = np.clip(g[..., 1], 0, 1)                         # 0 under the row above .. 1 at the tip
    N = F.LN
    dn = np.array([0, 0, -1.0]) + N[..., 2:3] * N
    dn /= np.maximum(np.linalg.norm(dn, axis=-1, keepdims=True), 1e-4)
    ac = np.cross(N, dn)
    off = _rand(p.max() + 1, r["seed"], 3)[p] * 40
    Q = np.stack([(F.P * ac).sum(-1) / (r["streak_width"] * k), (F.P * dn).sum(-1) / (r["streak_width"] * k * 9), off], -1)
    st = np.zeros(sel.shape, np.float32)
    st[F.ok] = fbm3(Q[F.ok].astype(np.float32), 1.0, 2, int(r["seed"])) - 0.5
    u = _ss(t + st * 0.35, 0.05, 0.75)
    if r["bands"] >= 2:
        b = int(r["bands"]); f = u * b; i = np.floor(f); u = (i + _ss(f - i, 0.3, 0.7)) / b
    v = (u - 0.55) * 2 * r["amount"] + st * 2 * r["streaks"] + _ss(t + st * .25, 0.80, 0.97) * r["tip"]
    img = _grey(v, v * 0.10); img[~sel] = 0.5
    return img.astype(np.float32), {"from": how}


def gen_strokes(c, r):
    from scipy.spatial import cKDTree
    from .noise import fbm3
    F = _fields(c); sel = c.mask(r["material"]); k = r["size_scale"]; seed = int(r["seed"])
    p, how = F.parts()
    Q = F.P[sel].astype(np.float32)
    wv = np.stack([fbm3(Q, 0.10 * k, 2, seed + i) - 0.5 for i in range(3)], -1)
    X = np.c_[(Q + wv * r["size"] * k * 0.9) * [1, 1, 1 / r["stretch"]], p[sel] * 5.0]     # strokes stop at the stone's edge
    rng = np.random.default_rng(seed); v = np.zeros(len(Q), np.float32)
    for size, am in ((r["size"] * k, 1.0), (r["size"] * k * 0.42, r["fine"])):
        n = int(min(len(Q), max(40, 2.2 * len(Q) * F.px ** 2 / size ** 2)))
        S = X[rng.choice(len(Q), n, replace=False)] + np.r_[rng.normal(0, size * .3, 3), 0]
        d, j = cKDTree(S).query(X, k=2, workers=-1)
        tone = np.round(rng.random(n) * 4) / 2 - 1
        edge = _ss(d[:, 1] - d[:, 0], 0.0, 0.10 * size) * r["flat"] + (1 - r["flat"]) * _ss(d[:, 1] - d[:, 0], 0, 0.7 * size)
        v += tone[j[:, 0]] * edge * am
    out = np.zeros(sel.shape, np.float32); out[sel] = v / (1 + r["fine"])
    img = _grey(out * r["amount"], out * r["amount"] * 0.10); img[~sel] = 0.5
    return img, {"from": how}


def open_width(c, up, reach):
    """0..1 for faces turned up: how well a disc of radius `reach` fits on the same flat top, somewhere over the texel.
    A wide top reads near 1 up to its rim; a stair tread half as deep as the disc is wide stays under about 0.6."""
    from scipy.spatial import cKDTree
    F = _fields(c)
    P, N, _ = c.surface()
    top = F.ok & (N[..., 2] > up)
    out = np.zeros(top.shape, np.float32)
    if not top.any():
        return out
    step = reach / 7
    X = P[top]
    key = np.floor(X / step).astype(np.int64)
    me = c.mesh                                          # metres of surface per texel, triangle by triangle
    A, B, C = (me["V"][me["tris"][:, k]] for k in range(3))
    u = me["uv"] * c.H
    e, f = u[:, 1] - u[:, 0], u[:, 2] - u[:, 0]
    dens = np.linalg.norm(np.cross(B - A, C - A), axis=1) / np.maximum(np.abs(e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]), 1e-6)
    _, i, inv = np.unique(key[:, 0] * 73856093 ^ key[:, 1] * 19349663 ^ key[:, 2] * 83492791, return_index=True,
                          return_inverse=True)
    S, SN, area = X[i], N[top][i], np.bincount(inv.ravel(), dens[F.G[top]])   # a point per cell, with the area of its texels
    T = cKDTree(S)
    share = np.zeros(len(S), np.float32)
    flat = []
    for a, near in enumerate(T.query_ball_point(S, reach, workers=-1)):
        near = np.asarray(near)
        d = S[near] - S[a]
        flat.append(near[np.abs(d @ SN[a]) < 0.10 * np.linalg.norm(d, axis=1) + 0.25 * step])
        share[a] = area[flat[-1]].sum()
    share /= np.pi * reach ** 2
    share = np.array([share[near].max() if len(near) else 0 for near in flat], np.float32)
    d, j = T.query(X, k=min(4, len(S)), workers=-1)
    d, j = d.reshape(len(X), -1), j.reshape(len(X), -1)
    w = 1 / (d + 0.2 * step)
    out[top] = (share[j] * w).sum(1) / w.sum(1)
    return np.clip(out, 0, 1)


def _cover(c, r):
    key = json.dumps({k: r[k] for k in _COVER}, sort_keys=True)
    F = _fields(c)
    if getattr(F, "_cov", (None,))[0] != key:
        from .weathering import PRESETS, gen_weathering
        q = {**PRESETS["moss"], **{k: r[k] for k in ("material", "coverage", "overhang", "patch", "shape_weight", "edge_noise",
                                                    "seed", "size_scale")},
             "up_only": r["up"], "bands": 0, "body_var": 0.12, "thin": 0.10, "clusters": 0.8, "cavity": 0.2, "bottom": 0.0,
             "top": 0.0, "color_noise": 0.0, "color": "#808080", "color_halo": "#5c5c5c", "color_core": "#a6a6a6",
             "core": 0.35, "halo": 0.35, "softness": 0.06}
        if r["narrow"] > 0 and r["min_width"] > 0:
            reach = 0.5 * r["min_width"] * r["size_scale"]
            w = open_width(c, r["up"], reach)
            bare = r["narrow"] * (1 - _ss(w, 0.50, 0.78))
            corner = _ss(1 - F.ao(), 0.25, 0.60)         # the back of a tread keeps a little
            q["keep_off"] = np.where(w > 0, bare * (1 - 0.7 * corner), 0.0).astype(np.float32)
        F._cov = (key, *gen_weathering(c, q))
    return F._cov[1], F._cov[2]


def gen_cover(c, r):
    img, info = _cover(c, r)
    return _mask(img[..., 3], c.mask(r["material"])), info


def gen_cover_tone(c, r):
    img, info = _cover(c, r)
    v = (img[..., 0] - 0.5) / 0.15 * r["amount"] * np.clip(img[..., 3] * 1.4, 0, 1)
    out = _grey(v, v * 0.12)
    out[~c.mask(r["material"])] = 0.5
    return out.astype(np.float32), info


def _padded(fn):
    """Even out UV seams: rim texels take the mean of their nearest texels in 3D, from both sides of the seam, and
    the padding takes the rim's value."""
    def run(c, r):
        img, info = fn(c, r)
        rim, near, w, (iy, ix) = _fields(c).seam()
        flat = img.reshape(-1, img.shape[-1])
        out = img.copy()
        out[rim] = (flat[near] * w[..., None]).sum(1)
        return out[iy, ix], info
    return run


FN = {k: _padded(v) for k, v in {
    "std_form": gen_form, "std_part_tone": gen_part_tone, "std_part_gradient": gen_part_gradient, "std_rust": gen_rust,
    "std_line": gen_line, "std_grain": gen_grain, "std_glaze": gen_glaze, "std_strokes": gen_strokes,
    "std_cover": gen_cover, "std_cover_tone": gen_cover_tone}.items()}


# ------------------------------------------------------------------ pieces of the high poly
def _pieces(me):
    """(triangle centres, piece number per triangle, box of each piece)"""
    V, T = me["V"], me["tris"]
    lab = loose_parts(len(V), np.concatenate([T[:, [0, 1]], T[:, [1, 2]]]))
    _, lab = np.unique(lab[T[:, 0]], return_inverse=True)
    n = int(lab.max()) + 1
    lo, hi = np.full((n, 3), np.inf), np.full((n, 3), -np.inf)
    for k in range(3):
        np.minimum.at(lo, lab, V[T[:, k]])
        np.maximum.at(hi, lab, V[T[:, k]])
    return V[T].mean(1), lab, hi - lo


def store_pieces(project, source):
    """Count the stones, tiles or planks of a high poly when a project is made. They are read from the file as given:
    the import welds pieces that touch. Kept in mesh/high_parts.npz for write_parts."""
    from .meshio import read_glb
    try:
        c, lab, box = _pieces(read_glb(source if Path(source).suffix.lower() == ".glb" else project.highpoly_path, weld=1e-7))
    except (HPError, ValueError, KeyError, OSError):
        return None
    n = len(box)
    if not 4 <= n <= 60000:
        return None
    np.savez_compressed(project.root / "mesh" / "high_parts.npz", centre=c.astype(np.float32), part=lab.astype(np.uint16))
    return {"count": n, "width": round(float(np.median(np.sort(box, 1)[:, 1])), 4)}


def write_parts(project, set_name="main", high=None, d=None):
    """part.png without a bake pass: the point each texel hit (low position + relief) takes the piece number of the
    nearest high poly face. Returns the number of pieces, or None when the high poly is one mesh."""
    from scipy.spatial import cKDTree
    from .blender_ops import _write_png16
    from .meshio import read_glb
    from .maps import read_png
    d = d or project.bake_dir(set_name)
    f = project.root / "mesh" / "high_parts.npz"
    if high is None and f.is_file():
        with np.load(f) as z:
            c, lab = z["centre"].astype(float), z["part"].astype(np.int64)
    else:
        c, lab, _ = _pieces(read_glb(high or project.highpoly_path, weld=1e-7))
    n = int(lab.max()) + 1
    if not 2 <= n <= 60000:
        (d / "part.png").unlink(missing_ok=True)
        (d / "part_order.json").unlink(missing_ok=True)
        return None
    size = read_png(d / "relief.png").shape[0]
    rng = json.loads((d / "relief.json").read_text(encoding="utf-8"))["range_m"]
    me = read_glb(project.mesh_path)
    P, N, G = low_fields(me, size)
    X = P + N * ((read_png(d / "relief.png")[..., :1] - 0.5) * 2 * rng)
    ok = G >= 0
    p = np.zeros(ok.shape, np.uint16)
    p[ok] = lab[cKDTree(c).query(X[ok], workers=-1)[1]] + 1
    _keep_order(d, n, p, ok, lambda s: low_fields(me, s)[2] >= 0)
    _write_png16(np.repeat(p[..., None], 3, -1), d / "part.png")
    return n


# ------------------------------------------------------------------ cracks
AUTO_CRACKS = {"material": None, "per_m2": 5.0, "length": 0.20, "brushes": ["nut_toc", "khia_mep", "nut_chinh"], "seed": 11,
               "size_scale": 1.0}


def check_auto(a, materials, project_root=None):
    from .cracks import brushes
    if not isinstance(a, dict) or set(a) - set(AUTO_CRACKS):
        raise HPError("bad_recipe", f"crack_lines auto is an object with {', '.join(AUTO_CRACKS)}")
    a = {**AUTO_CRACKS, **a}
    if a["material"] is not None and a["material"] not in materials:
        raise HPError("unknown_material", f"crack_lines auto names unknown material '{a['material']}'", known=materials)
    known = brushes(project_root)
    bad = [b for b in a["brushes"] if b not in known] if isinstance(a["brushes"], list) else [a["brushes"]]
    if bad or not a["brushes"]:
        raise HPError("unknown_brush", f"no crack brush {bad}", known=list(known))
    for k, lo, hi in (("per_m2", 0, 500), ("length", 0.001, 50), ("size_scale", 0.001, 100)):
        if not lo <= float(a[k]) <= hi:
            raise HPError("bad_value", f"crack_lines auto {k} must be between {lo} and {hi}")
    return a


def auto_cracks(c, a):
    """Crack lines for one material: they start on a convex edge, run in over the face, mostly downwards, and stop at
    the end of the stone. The same lines an artist draws with the crack tool, so each can be removed or redrawn.
    The same cracks at every texture size (placing.py)."""
    from scipy.spatial import cKDTree
    from .cracks import _walk
    from .placing import layout
    a = {**AUTO_CRACKS, **a}
    c = layout(c)
    F = _fields(c)
    P, N, _ = c.surface()
    sel = (c.mask(a["material"]) if a["material"] else c.valid) & F.ok
    k = float(a["size_scale"])
    rng = np.random.default_rng(int(a["seed"]))
    area = float(sel.sum()) * F.px ** 2
    want = min(int(round(area / k ** 2 * float(a["per_m2"]))), 400)
    b = F.blur(np.maximum(F.bend(), 0), 2 * F.px)
    if want < 1 or not sel.any():
        return []
    mid, high, top = np.percentile(b[sel], [60, 90, 99])
    level = (b <= max(mid, 0.05 * top)).ravel()           # flat enough to run a crack over
    edge = sel & (b > max(high, 0.05 * top)) & (F.ao() > 0.45) & (N[..., 2] > -0.5)
    idx = np.flatnonzero(edge)
    if not len(idx):
        return []
    part = F.parts()[0].ravel()
    X, NN = P.reshape(-1, 3), N.reshape(-1, 3)
    si = np.flatnonzero(sel)
    SP, SN, tree = X[si], NN[si], cKDTree(X[si])
    L0 = float(a["length"]) * k
    out, taken = [], []
    for t in rng.permutation(idx)[: want * 40]:
        if len(out) >= want:
            break
        p = X[t]
        if taken and np.min(np.linalg.norm(np.array(taken) - p, axis=1)) < 0.9 * L0:
            continue
        # step off the rounded edge on to the flatter side next to it, then keep going that way
        near = si[tree.query_ball_point(p, 0.12 * L0)]
        flat = near[level[near] & (part[near] == part[t])]
        if len(flat) < 8:
            continue
        q = flat[rng.integers(len(flat))]
        n = NN[q]
        d = X[q] - p
        if abs(n[2]) < 0.8:
            d = d / max(np.linalg.norm(d), 1e-9) + np.array([0, 0, -0.8])
        d = d - n * (d @ n)
        if np.linalg.norm(d) < 1e-6:
            continue
        d = d / np.linalg.norm(d)
        s = np.cross(n, d)
        d = d + s * rng.normal(0, 0.35)
        length = L0 * rng.uniform(0.5, 1.4)
        w = _walk(X[q], d, length, max(length / 9, 1.5 * F.px), tree, SP, SN)
        same = part[si[tree.query(w)[1]]] == part[t]
        w = w[: len(w) if same.all() else int(np.argmin(same))]
        if len(w) < 4 or np.linalg.norm(w[-1] - w[0]) < 0.35 * L0:
            continue
        taken.append(p)
        out.append({"points": np.round(np.vstack([p, w]), 5).tolist(), "brush": a["brushes"][len(out) % len(a["brushes"])],
                    "strength": round(float(rng.uniform(0.6, 1.0)), 2), "seed": int(rng.integers(1, 9999))})
    return out
