"""Chiselled rock, the way it is painted by hand: one tone per flat face, strokes that run down the face, painted
facets with cracks, grooves in three parts and a bevel light of uneven width (0.1.14).

Everything is read from the flat faces of the low poly. `Planes` joins triangles into faces, gives the narrow bevel
strips to the face next to them, and knows the edges between faces. Places are drawn by lot on the mesh, never among the
texels, so 512, 1K and 4K get the same picture.

Generators (the PNG of a "mask" kind holds only grey, the colour stays a palette role of the layer)
  chisel_light    mask   part top | half | shade | rim: which faces get that tone. The lit tone is the base below.
  chisel_facets   light  show tone | cracks: big faces split into a few painted facets, some borders become cracks
  chisel_strokes  light  gouache strokes along each face, in a few hues, kept inside the facet
  chisel_grooves  mask   part ink | shadow | lip
  chisel_strip    light  a painted strip of chipped edge along the edges
  chisel_edges    mask   bevel light of uneven width with chips, brighter toward the light
  chisel_patches  mask   wide patches of light that open at the lit corners of a stone and run out along its edges (0.1.15);
                         chisel_patches_warm (light) lays them as a lighter, warmer stone colour
"""
from __future__ import annotations

import numpy as np

from .project import HPError
from .standard import _fields, _mask, _ss

_LIGHT = {"light": "one", "azimuth": 227.0, "elevation": 42.0}
_PLANES = {"angle": 11.0, "min_area": 0.0035, "min_width": 0.030, "flat": 20.0, "join": 34.0, "small": 0.045}
_FACETS = {"size": 0.34, "stretch": 2.3, "most": 2, "cracks": 0.5, "facet_seed": 11}
SHADE = {"top": 1.0, "lit": 0.77, "half": 0.53, "shade": 0.44}          # measured on F's rock picture, 01/01/2027
GENS = {
    "chisel_light": ("mask", {
        "material": None, "part": "top", **_LIGHT, "rim_azimuth": None, "vary": 0.06, "seed": 3, **_PLANES, "size_scale": 1.0},
        ["material"], "one tone per flat face: which faces are top | half | shade | rim (the lit tone is the base colour "
                      "below), or random = one grey per face, a map for masks; light one = a fixed light, view4 = lit from the upper left on each of the four "
                      "sides, mixed = a fixed light in front that turns with you round the back, so the back has the same tones"),
    "chisel_facets": ("light", {
        "material": None, "show": "tone", **_LIGHT, **_FACETS, "tone": 0.06, "warm": 0.012, "plane_value": 0.03,
        "separate": 0.18, "width": 0.0062, "bevel": 0.011, "wedge": 0.020, "depth": 0.58, "lip": 0.20, "splits": 4.0, "split_size": 0.26, "stamps": 0.35, "stamp_size": 0.28, "stamp_tips": "crack_main", **_PLANES,
        "size_scale": 1.0},
        ["material"], "big faces split into a few painted facets (show tone), some borders are cracks with a lit lip, some "
                      "open into a dark wedge (show cracks); kind light, multiplies the colours below"),
    "chisel_strokes": ("light", {
        "material": None, "tips": "gouache", "size": 0.050, "ratio": 4.0, "cover": 1.1, "amount": 1.25, "opacity": 0.85, "crisp": 0.8,
        "turn": 5.0, "colors": None, "facets": True, "seed": 23, **_PLANES, "size_scale": 1.0},
        ["material"], "gouache strokes running down each face, in a few hues around the colour below (colors = a list of "
                      "#rrggbb to use instead); tips = alphas whose name starts so; they stop at the face and facet border"),
    "chisel_stamp": ("light", {
        "material": None, "picture": "stamp_gash_01", "count": 1, "size": 0.45, "fit": True, "amount": 1.0, "turn": 12.0, "seed": 5,
        **_PLANES, "size_scale": 1.0},
        ["material"], "one large shaded picture (a gash, broken rock) on each of the `count` biggest faces; picture = a name in the "
                      "library with two alphas, <name>_shape and <name>_shade, or one sheet round middle grey whose name ends in _xam; fit false = keep the size even where it runs past the face; its light is painted in, so it is hardly turned"),
    "chisel_grooves": ("mask", {
        "material": None, "part": "ink", **_LIGHT, "width": 0.0060, "shadow": 0.014, "crisp": 0.8, "bevel": 0.012, "crease": 16.0,
        "baked": True, "seed": 41, **_PLANES, "size_scale": 1.0},
        ["material"], "groove in three parts: ink (a line thick and thin), shadow (on the side turned from the light; crisp 0 = soft on both sides, 1 = a flat painted band), lip (light on the rim "
                      "that faces the light); found on creases of the mesh, where pieces meet, and in the baked creases"),
    "chisel_edges": ("mask", {
        "material": None, **_LIGHT, "width": 0.0070, "uneven": 1.0, "corner": 0.7, "chips": 1.6, "chip_size": 0.055,
        "chip_tips": "chip_corner", "turn": 14.0, "seed": 31, **_PLANES, "size_scale": 1.0},
        ["material"], "bevel light on the convex edges between faces: uneven width in straight steps, wider at corners, "
                      "chips, brighter where the edge faces the light; never broken"),
    "chisel_patches": ("mask", {
        "material": None, **_LIGHT, "size": 0.10, "length": 0.50, "crisp": 0.70, "amount": 0.86, "side": 0.35, "count": 2, "share": 0.85,
        "turn": 24.0, "seed": 37, **_PLANES, "size_scale": 1.0},
        ["material"], "wide patches of light on the top of a stone: widest at a corner that faces the light, running out along its edges, with a "
                      "narrow strip down the upright edge; size = width at the corner, length = how far it runs, crisp 0 = melts into the "
                      "stone, 1 = cut out, amount = strength, side = width of the upright strip against size (0 = none), count = corners "
                      "per face at most, share = how many of them get one"),
    "chisel_patches_warm": ("light", {
        "material": None, **_LIGHT, "size": 0.10, "length": 0.50, "crisp": 0.70, "amount": 0.86, "lift": 0.14, "warm": 0.035, "side": 0.35, "count": 2, "share": 0.85,
        "turn": 24.0, "seed": 37, **_PLANES, "size_scale": 1.0},
        ["material"], "the same patches (see chisel_patches), painted as the stone's own colour made lighter (lift) and, on tops, warmer "
                      "(warm): peach instead of the edge colour. Goes with a tone layer that takes the stone round it a step down"),
    "chisel_strip": ("light", {
        "material": None, **_LIGHT, "level": "medium", "size": 0.050, "amount": 0.45, "turn": 24.0, "seed": 31, **_PLANES,
        "size_scale": 1.0},
        ["material"], "a painted strip of chipped edge laid along the convex edges, on the side that faces the light; level light | "
                      "medium | heavy | hard (the four edge_strip pictures); size = its width; its light and dark are painted in"),
}
STRIPS = {"light": "edge_strip_04", "medium": "edge_strip_02", "heavy": "edge_strip_03", "hard": "edge_strip_01"}
CHOICES = {"level": tuple(STRIPS), "light": ("one", "view4", "mixed"), "show": ("tone", "cracks")}
PARTS = {"chisel_light": ("top", "half", "shade", "rim", "random"), "chisel_grooves": ("ink", "shadow", "lip")}
RANGES = {"angle": (1, 60), "flat": (0, 60), "join": (0, 80), "small": (0, 100), "most": (1, 9), "min_area": (0, 100), "min_width": (0, 10), "size": (0.001, 50), "stretch": (0.2, 10),
          "cracks": (0, 1), "ratio": (0.5, 12), "cover": (0, 6), "opacity": (0, 1), "crisp": (0, 1), "width": (0, 1), "chips": (0, 200), "stamps": (0, 200), "splits": (0, 400), "split_size": (0.001, 50), "count": (0, 100),
          "stamp_size": (0.001, 50),
          "chip_size": (0.0005, 5), "size_scale": (0.001, 1000)}


def check(r):
    for k, ok in {**CHOICES, "part": PARTS.get(r["gen"], ())}.items():
        if k in r and r[k] not in ok:
            raise HPError("bad_recipe", f"{r['gen']} {k} is one of {', '.join(ok)}", got=r[k])
    more = {"length": (0.001, 50), "amount": (0, 4), "lift": (0, 1), "warm": (0, 0.5), "side": (0, 2), "share": (0, 1)} if r["gen"].startswith("chisel_patches") else {}
    for k, (lo, hi) in {**RANGES, **more}.items():
        if k in r and not lo <= float(r[k]) <= hi:
            raise HPError("bad_recipe", f"{r['gen']} {k} must be between {lo} and {hi}", got=r[k])


# ------------------------------------------------------------------ light
def light_vector(r):
    a, e = np.radians(float(r["azimuth"])), np.radians(float(r["elevation"]))
    return np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])


def _round_back(d, curve=[]):
    """How much a wall turned d degrees from the light is lit, -1..1: a fixed light over the front half; over the back
    half it rises again, without a jump, so the side seen from behind is lit from the upper left like the front."""
    if not curve:
        from scipy.interpolate import PchipInterpolator
        at = np.array([-160, -137, -122, -108, -90, -76, -36, 0, 43, 58, 72, 90, 125, 142, 172])
        v = np.array([0.80, 0.74, 0.47, 0.24, 0.05, 0.17, 0.74, 1.0, 0.74, 0.47, 0.22, -0.08, -0.45, 0.10, 0.60])
        curve.append(PchipInterpolator(np.r_[at - 360, at, at + 360], np.r_[v, v, v]))
    return float(curve[0]((d + 180) % 360 - 180))


def tones(n, r, nudge=0.0):
    """Share of each tone for a face with normal n: laid on in this order over the lit colour."""
    flat = float(np.hypot(n[0], n[1])) + 1e-9
    az = float(r["azimuth"])
    if r["light"] in ("one", "mixed"):
        a = np.radians(az)
        x = (n[0] * np.cos(a) + n[1] * np.sin(a)) / flat
        if r["light"] == "mixed":
            x = _round_back(np.degrees(np.arctan2(n[1], n[0])) - az)
        x -= nudge
        half, shade = 1 - _ss(x, 0.25, 0.70), 1 - _ss(x, -0.90, 0.05)
        ra = np.radians(r.get("rim_azimuth") if r.get("rim_azimuth") is not None else az + 133.0)
        rim = _ss((n[0] * np.cos(ra) + n[1] * np.sin(ra)) / flat, 0.86, 0.99)
    else:
        # the side you look at is the nearest of the four; faces turned left of it are lit, faces turned right are not
        side = az + 43.0
        d = (np.degrees(np.arctan2(n[1], n[0])) - side + 45) % 90 - 45
        x = d / 45 + nudge
        half, shade = _ss(x, -0.10, 0.34), _ss(x, 0.45, 1.0)
        rim = _ss(x, 0.62, 0.90)
        e = _ss(abs(d), 38, 45) * 0.5                     # halfway between two sides: no hard choice
        half, shade, rim = half + (0.5 - half) * e, shade * (1 - e), rim * (1 - e)
    up = _ss(n[2], 0.42, 0.82)
    return {"half": float(half), "shade": float(shade), "rim": float(rim * (1 - _ss(n[2], 0.3, 0.6))), "top": float(up)}


def brightness(t):
    v = SHADE["lit"] + (SHADE["half"] - SHADE["lit"]) * t["half"]
    v += (SHADE["shade"] - v) * t["shade"]
    return v + (SHADE["top"] - v) * t["top"]


# ------------------------------------------------------------------ flat faces of the low poly
class Face:
    """One flat face: normal, axes u (across) and v (down the face), its triangles."""

    def __init__(self, k, n, tri, area):
        self.k, self.n, self.tri, self.area = k, n, tri, area
        v = np.array([0, 0, -1.0]) + n[2] * n
        if np.linalg.norm(v) < 0.35:                      # a level top: strokes run toward the viewer
            w = np.array([0.35, -1.0, 0.0])
            v = w - (n @ w) * n
        self.v = v / np.linalg.norm(v)
        self.u = np.cross(self.v, n)
        c = (tri.mean(1) * self.tri_area()[:, None]).sum(0) / max(area, 1e-12)
        self.key = [int(x) for x in np.round(c * 1000).astype(np.int64) % (2 ** 31)]

    def tri_area(self):
        t = self.tri
        return 0.5 * np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)

    def rim(self):
        """Outline of the face as segments: edges that only one of its triangles has."""
        seen = {}
        for t in self.tri:
            for a, b in ((0, 1), (1, 2), (2, 0)):
                k = tuple(sorted((tuple(np.round(t[a], 5)), tuple(np.round(t[b], 5)))))
                seen[k] = seen.get(k, 0) + 1
        return np.array([k for k, n in seen.items() if n == 1]).reshape(-1, 2, 3)

    def rng(self, seed):
        return np.random.default_rng([int(seed), *self.key])

    def scatter(self, rng, n):
        """Points spread evenly over the face, from its triangles: the same at every texture size."""
        a = self.tri_area()
        t = self.tri[rng.choice(len(a), n, p=a / a.sum())]
        r1, r2 = np.sqrt(rng.random(n))[:, None], rng.random(n)[:, None]
        return t[:, 0] * (1 - r1) + t[:, 1] * r1 * (1 - r2) + t[:, 2] * r1 * r2


def join_faces(V, T, fn, lab, N, A, shared, flat, join, small):
    """Neighbours that lie nearly flat together become one face, whatever their size (bend under `flat` degrees); a small
    one is also taken in by a neighbour it bends to a little more (under `join`). The flattest border goes first. Never
    across a valley: there two blocks meet."""
    import heapq
    if flat <= 0 and join <= 0:
        return lab
    M, A, up, near = N * A[:, None], A.copy(), list(range(len(N))), [set() for _ in N]
    cen, dip = V[T].mean(1), {}                           # per border: length, and length x degrees where it is hollow
    for (a, b), f in shared.items():
        for x in range(len(f)):
            for y in range(x + 1, len(f)):
                i, j = int(lab[f[x]]), int(lab[f[y]])
                if i != j:
                    near[i].add(j)
                    near[j].add(i)
                    turn = np.degrees(np.arccos(np.clip(fn[f[x]] @ fn[f[y]], -1, 1)))
                    hollow = (cen[f[y]] - cen[f[x]]) @ (fn[f[x]] - fn[f[y]]) > 0
                    ln = np.linalg.norm(V[a] - V[b])
                    u = dip.setdefault((min(i, j), max(i, j)), [0.0, 0.0])
                    u[0] += ln
                    u[1] += ln * turn * (1 if hollow else -1)

    def bend(i, j):
        return float(np.degrees(np.arccos(np.clip(M[i] @ M[j] / (np.linalg.norm(M[i]) * np.linalg.norm(M[j]) + 1e-15), -1, 1))))
    def slim(i):                                          # a sliver is never a surface of its own
        return 2 * A[i] < 0.105 * np.sqrt(small) * sum(dip[min(i, x), max(i, x)][0] for x in near[i])
    heap, ver = [], [0] * len(N)

    def push(i):
        thin = slim(i)
        for j in sorted(near[i]):
            u = dip[min(i, j), max(i, j)]
            if u[1] > 9 * u[0]:
                continue
            b = bend(i, j)
            if b < (1.6 * join if thin or slim(j) else join if min(A[i], A[j]) < small else flat):
                heapq.heappush(heap, (round(b, 6), min(i, j), max(i, j), ver[i] + ver[j]))
    for i in range(len(N)):
        push(i)
    while heap:
        _, i, j, v = heapq.heappop(heap)
        if up[i] != i or up[j] != j or v != ver[i] + ver[j]:
            continue
        i, j = (i, j) if A[i] >= A[j] else (j, i)
        up[j] = i
        M[i], A[i] = M[i] + M[j], A[i] + A[j]
        ver[i] += 1000003
        for x in near[j]:
            near[x].discard(j)
            if x != i:
                near[x].add(i)
                near[i].add(x)
                u, w = dip.setdefault((min(i, x), max(i, x)), [0.0, 0.0]), dip[min(j, x), max(j, x)]
                u[0], u[1] = u[0] + w[0], u[1] + w[1]
        near[i].discard(i)
        push(i)

    def root(i):
        while up[i] != i:
            i = up[i]
        return i
    return np.array([root(i) for i in range(len(N))])[lab]


def group_faces(V, T, angle, min_area, min_width, flat=0, join=0, small=0):
    """(face number per triangle, normals, areas). Grown from the largest triangle; faces too small or too narrow are
    bevels and joints: each of their triangles goes to the big face it bends to least."""
    import heapq
    cr = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    L = np.linalg.norm(cr, axis=1)
    fn, A = cr / np.maximum(L, 1e-15)[:, None], L / 2
    near = [[] for _ in T]
    shared = {}
    for i, t in enumerate(T):
        for a, b in ((0, 1), (1, 2), (2, 0)):
            shared.setdefault((min(t[a], t[b]), max(t[a], t[b])), []).append(i)
    for f in shared.values():
        for i in f:
            near[i] += [j for j in f if j != i]
    lab, R = -np.ones(len(T), int), []
    cs, cs2 = np.cos(np.radians(angle)), np.cos(np.radians(min(angle * 1.3, 89)))
    for s in np.argsort(-A, kind="stable"):
        if lab[s] >= 0:
            continue
        k = len(R)
        lab[s] = k
        m, todo = fn[s] * A[s], [s]
        while todo:
            i = todo.pop()
            for j in near[i]:
                if lab[j] < 0 and fn[j] @ m > cs * np.linalg.norm(m) and fn[j] @ fn[s] > cs2:
                    lab[j] = k
                    m = m + fn[j] * A[j]
                    todo.append(j)
        R.append(m / max(np.linalg.norm(m), 1e-15))
    R, area = np.array(R), np.bincount(lab, A)
    rim = np.zeros(len(R))
    for (a, b), f in shared.items():
        if len({lab[i] for i in f}) > 1 or len(f) == 1:
            for k in {lab[i] for i in f}:
                rim[k] += np.linalg.norm(V[a] - V[b])
    big = (area >= min_area) & (2 * area / np.maximum(rim, 1e-9) >= min_width)
    if big.any() and not big.all():
        out, heap = np.where(big[lab], lab, -1), []

        def push(i):
            for j in near[i]:
                if out[j] < 0:
                    heapq.heappush(heap, (1 - float(fn[j] @ R[out[i]]), int(j), int(out[i])))
        for i in np.flatnonzero(out >= 0):
            push(i)
        while heap:
            _, j, k = heapq.heappop(heap)
            if out[j] < 0:
                out[j] = k
                push(j)
        lone = out < 0                                    # loose pieces with no big face at all stay as they were
        out[lone] = lab[lone]
        lab = out
    used, lab = np.unique(lab, return_inverse=True)
    lab = np.unique(join_faces(V, T, fn, lab, R[used], np.bincount(lab, A), shared, flat, join, small), return_inverse=True)[1]
    N = np.stack([np.bincount(lab, fn[:, i] * A) for i in range(3)], 1)
    return lab, N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-15), np.bincount(lab, A), shared


class Planes:
    def __init__(self, c, r):
        F = _fields(c)
        me, k = c.mesh, float(r["size_scale"])
        V, T = np.asarray(me["V"], float), me["tris"]
        lab, N, A, shared = group_faces(V, T, float(r["angle"]), float(r["min_area"]) * k * k, float(r["min_width"]) * k,
                                      float(r["flat"]), float(r["join"]), float(r["small"]) * k * k)
        self.F, self.px, self.k = F, F.px, k
        self.tri = lab
        self.faces = [Face(i, N[i], V[T[lab == i]], A[i]) for i in range(len(N))]
        self.of = np.where(F.G >= 0, lab[np.maximum(F.G, 0)], -1)
        flat = self.of.ravel()
        o = np.argsort(flat, kind="stable")
        o = o[flat[o] >= 0]
        cut = np.searchsorted(flat[o], np.arange(len(N) + 1))
        self.at = [o[cut[i]:cut[i + 1]] for i in range(len(N))]
        cen, fn = V[T].mean(1), np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-15)
        pair = {}
        for (a, b), f in shared.items():
            for x in range(len(f)):
                for y in range(x + 1, len(f)):
                    i, j = lab[f[x]], lab[f[y]]
                    if i != j:
                        bend = float((cen[f[y]] - cen[f[x]]) @ (N[i] - N[j]))
                        ln = np.linalg.norm(V[a] - V[b])
                        here = np.degrees(np.arccos(np.clip(fn[f[x]] @ fn[f[y]], -1, 1)))
                        here *= np.sign((cen[f[y]] - cen[f[x]]) @ (fn[f[x]] - fn[f[y]]))
                        pair.setdefault((min(i, j), max(i, j)), []).append((a, b, bend * ln, here * ln, ln))
        self.edges = [Edge(V, i, j, s, N) for (i, j), s in sorted(pair.items())]
        ends = np.array([p for e in self.edges for line in e.lines for p in (line[0], line[-1])]).reshape(-1, 3)
        q, cnt = np.unique(np.round(ends, 5), axis=0, return_counts=True) if len(ends) else (ends, np.zeros(0))
        self.corners = q[cnt >= 3]

    def sel(self, c, material):
        return c.mask(material) & self.F.ok


class Edge:
    """The border between two faces, its segments joined into lines."""

    def __init__(self, V, i, j, segs, N):
        self.i, self.j = i, j
        self.convex = sum(s[2] for s in segs) < 0
        self.valley = sum(s[3] for s in segs) / max(sum(s[4] for s in segs), 1e-12)     # degrees of the bend at the border
        self.turn = float(np.degrees(np.arccos(np.clip(N[i] @ N[j], -1, 1))))
        link = {}
        for a, b, *_ in segs:
            link.setdefault(a, []).append(b)
            link.setdefault(b, []).append(a)
        left = {(min(a, b), max(a, b)) for a, b, *_ in segs}
        self.lines = []
        while left:
            tips = sorted(a for a in link if sum((min(a, b), max(a, b)) in left for b in link[a]) == 1)
            a = tips[0] if tips else min(min(e) for e in left)
            line = [a]
            while True:
                nxt = sorted(b for b in link[a] if (min(a, b), max(a, b)) in left)
                if not nxt:
                    break
                left.discard((min(a, nxt[0]), max(a, nxt[0])))
                a = nxt[0]
                line.append(a)
            self.lines.append(V[line])


def planes(c, r):
    key = tuple(float(r[k]) for k in (*_PLANES, "size_scale"))
    kept = getattr(c, "_planes", None)
    if kept is None or kept[0] != key:
        kept = c._planes = (key, Planes(c, r))
    return kept[1]


def _walk_samples(line, step):
    """Points every `step` along a line, with the distance from its start."""
    seg = np.linalg.norm(np.diff(line, axis=0), axis=1)
    s = np.r_[0, np.cumsum(seg)]
    t = np.linspace(0, s[-1], max(2, int(np.ceil(s[-1] / step)) + 1))
    return np.stack([np.interp(t, s, line[:, k]) for k in range(3)], 1), t, s[-1]


# ------------------------------------------------------------------ 1. light per face
def gen_light(c, r):
    D = planes(c, r)
    v = np.zeros(c.H * c.W, np.float32)
    n = 0
    for f in D.faces:
        draw = f.rng(r["seed"]).uniform(-1, 1)
        t = (draw + 1) / 2 if r["part"] == "random" else tones(f.n, r, draw * r["vary"])[r["part"]]
        v[D.at[f.k]] = t
        n += t > 0.5
    return _mask(v.reshape(c.H, c.W), D.sel(c, r["material"])), {"faces": len(D.faces), "in_this_tone": int(n)}


# ------------------------------------------------------------------ 3. painted facets and cracks
class Facets:
    """A face split into a few facets: evaluated at any point, so strokes and cracks agree on the borders."""

    def __init__(self, f, r, k):
        size = r["size"] * k
        rng = f.rng(r["facet_seed"])
        self.f, self.r, self.k = f, r, k
        n = int(np.clip(round(f.area / (size ** 2 * r["stretch"] * 0.55)), 1, int(r["most"]))) if f.area > 0.6 * size ** 2 else 1
        n = 1 if f.n[2] > 0.75 else n                     # a top stays one surface
        cand = self._q(f.scatter(rng, 400), 0.0)
        S = [cand[0]]
        for _ in range(n - 1):                            # spread out, but not on a grid
            far = cand[np.min([((cand - s) ** 2).sum(1) for s in S], 0).argmax()]
            S.append(far * 0.8 + cand[rng.integers(len(cand))] * 0.2)
        self.S, self.n = np.array(S), n
        t = rng.uniform(-1, 1, n)
        t -= t.mean()
        self.tone = t / max(np.abs(t).max(), 1e-6) if n > 1 else t * 0
        self.hue = rng.uniform(-1, 1, n)
        ty = rng.random((n, n))
        self.ty = np.maximum(ty, ty.T)                    # one draw per border

    def _q(self, X, warp=1.0):
        from .noise import fbm3
        f, k = self.f, self.k
        q = np.c_[X @ f.u, X @ f.v / self.r["stretch"]]
        if warp:
            s = int(self.r["facet_seed"])
            P = X.astype(np.float32)
            q = q + warp * 0.011 * k * np.stack([fbm3(P, 0.16 * k, 2, s + i) - 0.5 for i in (0, 1)], -1)
        return q

    def cell(self, X):
        if self.n == 1:
            return np.zeros(len(X), int)
        return ((self._q(X)[:, None] - self.S[None]) ** 2).sum(-1).argmin(1)

    def border(self, X):
        """(cell, next cell, metres to the border, direction toward it in u, v)"""
        D = np.linalg.norm(self._q(X)[:, None] - self.S[None], axis=-1)
        o = np.argsort(D, 1)
        a, b = o[:, 0], o[:, 1]
        i = np.arange(len(X))
        d = self.S[b] - self.S[a]
        sep = np.linalg.norm(d, axis=1) + 1e-9
        m = np.c_[d[:, 0], d[:, 1] / self.r["stretch"]] / sep[:, None]
        g = np.linalg.norm(m, axis=1) + 1e-9
        return a, b, (D[i, b] ** 2 - D[i, a] ** 2) / (2 * sep) / g, m / g[:, None]


def facet_recipe(c, material):
    """The facets layer of this material in the stack, so the strokes keep to the same borders."""
    from .generators import full
    for l in (c.stack or {}).get("layers", []):
        rc = (l.get("params") or {}).get("recipe") if l["type"] == "image" else None
        if rc and rc.get("gen") == "chisel_facets" and rc.get("material") == material and l.get("enabled", True):
            return full(rc)
    return None


def _lit(n, r):
    flat = np.hypot(n[0], n[1])
    return flat * _round_back(np.degrees(np.arctan2(n[1], n[0])) - float(r["azimuth"])) * 0.7 + 0.7 * n[2]


def _spread(D, r, v):
    """Push neighbouring faces of nearly the same tone apart, so each face still reads by itself."""
    off, sep = np.zeros(len(v)), float(r["separate"])
    if sep <= 0:
        return off
    L = light_vector(r)
    want = []
    for e in D.edges:
        a, b = D.faces[e.i].n, D.faces[e.j].n
        lit = (a - b) @ L if r["light"] != "mixed" else _lit(a, r) - _lit(b, r)
        s = np.sign(lit) if abs(lit) > 0.04 else 1 if D.faces[e.i].rng(7).random() < 0.5 else -1
        want.append((e.i, e.j, s, sep * (0.15 + 0.85 * _ss(e.turn, 8, 42))))       # faces that hardly bend stay close
    for _ in range(12):
        for i, j, s, gap in want:
            d = (v[i] + off[i]) - (v[j] + off[j])
            short = gap - abs(d)
            if short > 0:
                g = (s if abs(d) < 0.3 * gap else np.sign(d)) * short             # the smaller of the two moves more
                A, B = D.faces[i].area, D.faces[j].area
                off[i] = np.clip(off[i] + g * B / (A + B), -gap, gap)
                off[j] = np.clip(off[j] - g * A / (A + B), -gap, gap)
        off = np.clip(v + off, min(0.45, v.min()), max(1.0, v.max())) - v
    return off


def _taper(X, f, a, b, d, m, C, near):
    """0..1 along each border of a facet, growing from one end to the other."""
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    sign = np.where(a < b, 1.0, -1.0)                     # the same direction seen from both sides
    along = ((X @ f.u) * -m[:, 1] + (X @ f.v) * m[:, 0]) * sign
    pair = lo * C.n + hi
    out = np.zeros(len(X))
    for p in np.unique(pair[d < near]):
        on = pair == p
        e = along[on & (d < near)]
        t = (along[on] - e.min()) / max(np.ptp(e), 1e-6)
        out[on] = np.clip(t if p % 2 else 1 - t, 0, 1)
    return out


def _stamp_faces(c, D, r, sel):
    """The faces that get a crack picture: drawn by lot, large ones more often, none that is buried in another piece."""
    ao = D.F.ao().ravel() if c.B.has("ao") else np.ones(c.H * c.W)
    size, draw, total = r["stamp_size"] * D.k, [], 0.0
    for f in D.faces:
        at = D.at[f.k]
        at = at[sel.ravel()[at]]
        if not len(at) or abs(f.n[2]) > 0.8 or np.mean(ao[at] > 0.45) < 0.5:
            continue
        total += f.area
        if f.area > 0.35 * size ** 2:
            draw.append((f.rng(r["facet_seed"] + 2).random() ** (1 / f.area), f.k))
    return {i for _, i in sorted(draw)[::-1][:max(1, round(r["stamps"] * total / D.k ** 2))]}


def _stamp_cracks(f, X, r, k, px, L, ao):
    """One crack from a picture, running down the face, with light on the rim that faces the light."""
    from scipy.spatial import cKDTree
    out = np.ones((len(X), 3), np.float32)
    rng = f.rng(r["facet_seed"] + 3)
    S = f.scatter(rng, 60)
    if ao is not None:
        clear = ao[cKDTree(X).query(S)[1]] > 0.5
        S = S[clear] if clear.any() else S
    rim = f.rim()
    at = S[[int(np.argmax([_to_lines(q, rim) for q in S[:12]]))]] - 0.5 * r["stamp_size"] * k * f.v
    pics = pairs(r["stamp_tips"])
    dark = 1 - float(r["depth"]) * np.array([0.88, 0.94, 1.0])
    side = -np.sign(L @ f.u) or 1.0
    right = np.sign(np.cross(f.v, f.n) @ f.u)             # +1 where u runs to the right as you look at the face
    for p in at:
        size = r["stamp_size"] * k * rng.uniform(0.6, 1.25) / 2
        a, flip, (pic, shade) = np.radians(rng.normal(0, 16)), rng.choice([-1, 1]), pics[rng.integers(len(pics))]
        flip = flip if shade is None else right           # a shaded picture keeps its light on the side it was painted
        wide = size * pic.shape[1] / pic.shape[0]

        def at_(img, Y):
            d = Y - p
            x, y = d @ f.u, d @ f.v
            return _tip(img, (x * np.cos(a) - y * np.sin(a)) / wide * flip, (x * np.sin(a) + y * np.cos(a)) / size - 1, px / size)
        v = np.clip(1.4 * at_(pic, X), 0, 1)
        lip = np.clip(at_(pic, X + side * f.u * max(0.007 * k, 1.2 * px)) - v, 0, 1)
        col = dark if shade is None else 1 + (np.clip(2 * at_(shade, X), 0.2, 1.3)[:, None] * [1.0, 0.98, 0.95] - 1) * (0.5 + float(r["depth"]))
        out *= (1 + r["lip"] * lip[:, None]) * (1 + (col - 1) * v[:, None])
    return out


def _split_cracks(f, X, r, k, px, L):
    """Thin straight cracks that start at the rim of the face and run a little way in, with two or three bends, a dark line
    that runs out thin and light on one side of it."""
    out = np.ones((len(X), 3), np.float32)
    rng = f.rng(r["facet_seed"] + 4)
    rim = f.rim()
    if f.area < 0.25 * r["split_size"] ** 2 * k * k or not len(rim):
        return out, 0
    ln = np.linalg.norm(rim[:, 1] - rim[:, 0], axis=1)
    U = np.c_[X @ f.u, X @ f.v]
    Lp = np.array([L @ f.u, L @ f.v])
    done = 0
    for _ in range(min(int(rng.poisson(r["splits"] * f.area / k ** 2)), 12)):
        i = rng.choice(len(rim), p=ln / ln.sum())
        p0 = rim[i, 0] + (rim[i, 1] - rim[i, 0]) * rng.uniform(0.15, 0.85)
        q = np.array([p0 @ f.u, p0 @ f.v])
        t = np.array([(rim[i, 1] - rim[i, 0]) @ f.u, (rim[i, 1] - rim[i, 0]) @ f.v])
        t /= np.linalg.norm(t) + 1e-9
        mid = U.mean(0) - q
        inward = np.array([-t[1], t[0]])
        inward *= np.sign(inward @ mid) or 1
        down = np.array([0.0, 1.0 if mid[1] > 0 else -1.0])
        go = 0.55 * inward + (0.9 if abs(f.n[2]) < 0.75 else 0.0) * down + 0.25 * rng.normal(size=2)
        go /= np.linalg.norm(go)
        total = r["split_size"] * k * rng.uniform(0.35, 1.2)
        pts, a = [q], 0.0
        for part in rng.dirichlet([2.5, 2.0, 1.6]):
            a = rng.uniform(-1, 1) * 0.55 - 0.3 * a
            pts.append(pts[-1] + total * part * np.array([go[0] * np.cos(a) - go[1] * np.sin(a), go[0] * np.sin(a) + go[1] * np.cos(a)]))
        d, side, along, s0 = np.full(len(U), 9.0), np.zeros(len(U)), np.zeros(len(U)), 0.0
        for a_, b_ in zip(pts[:-1], pts[1:]):
            e = b_ - a_
            n_ = np.linalg.norm(e) + 1e-12
            x = np.clip((U - a_) @ e / n_ ** 2, 0, 1)
            to = U - a_ - x[:, None] * e
            dd = np.linalg.norm(to, axis=1)
            m = dd < d
            facing = np.array([-e[1], e[0]]) / n_
            d[m], along[m] = dd[m], np.minimum((s0 + x[m] * n_) / total, 1)
            side[m] = np.sign(to[m] @ facing) * (facing @ Lp)
            s0 += n_
        w = r["width"] * k * rng.uniform(0.7, 1.2) * (1 - along) ** 0.6 * 0.5
        ink = np.clip((w - d) / (1.2 * px) + 0.5, 0, 1) * np.minimum(1, 2 * w / px)
        lit = np.clip((w + 0.9 * r["bevel"] * k * (1 - along) - d) / (1.5 * px) + 0.5, 0, 1) * (1 - ink) * (along < 0.97)
        col = 1 + lit[:, None] * np.where(side < 0, r["lip"], -0.10)[:, None] * np.array([1.0, 0.95, 0.85])
        out *= col + (1 - float(r["depth"]) * np.array([0.88, 0.94, 1.0]) - col) * ink[:, None]
        done += 1
    return out, done


def gen_facets(c, r):
    from .noise import fbm3
    D = planes(c, r)
    k, px = D.k, D.px
    L = light_vector(r)
    X_all = D.F.LP.reshape(-1, 3)
    out = np.ones((c.H * c.W, 3), np.float32)
    sel = D.sel(c, r["material"])
    light = [brightness(tones(f.n, r)) for f in D.faces]
    off = _spread(D, r, np.array(light))
    cells = lines = stamped = 0
    stamp_on = _stamp_faces(c, D, r, sel) if r["show"] == "cracks" and r["stamps"] > 0 else ()
    for f in D.faces:
        at = D.at[f.k]
        at = at[sel.ravel()[at]]
        if not len(at):
            continue
        X = X_all[at]
        rng = f.rng(r["facet_seed"] + 1)
        C = Facets(f, r, k)
        cells += C.n
        if r["show"] == "tone":
            t = 1 + off[f.k] / light[f.k] + rng.uniform(-1, 1) * r["plane_value"]
            a = C.cell(X)
            w = (C.hue[a] * r["warm"] + rng.uniform(-1, 1) * 0.5 * r["warm"])[:, None]
            out[at] = (t * (1 + C.tone[a] * r["tone"]))[:, None] * (1 + w * np.array([1.0, 0.0, -1.3]))
            continue
        if f.k in stamp_on:
            out[at] = _stamp_cracks(f, X, r, k, px, L, D.F.ao().ravel()[at] if c.B.has("ao") else None)
            stamped += 1
        elif r["splits"] > 0:
            cut, n = _split_cracks(f, X, r, k, px, L)
            out[at] *= cut
            lines += n
        if C.n < 2:
            continue
        P = X.astype(np.float32)
        s = int(r["facet_seed"])
        a, b, d, m = C.border(X)
        Lp = np.array([L @ f.u, L @ f.v])
        q = np.linalg.norm(Lp)
        Lp = Lp / q if q > 0.15 else np.array([-0.5, -0.85])
        face = m @ Lp                                     # > 0: this rim looks toward the light
        ty = C.ty[a, b]
        crack = ty < r["cracks"] ** 0.5
        lines += len({(min(i, j), max(i, j)) for i, j in zip(a[crack & (d < 2 * px)], b[crack & (d < 2 * px)])})
        nz, fade = fbm3(P, 0.07 * k, 2, s + 5), fbm3(P, 0.22 * k, 1, s + 6)
        fade = np.maximum(fade, 0.30)                     # a crack is one line, thinner in places
        bw = r["bevel"] * k * (0.4 + 1.3 * fbm3(P, 0.10 * k, 2, s + 8)) * np.where(crack, 1.0, 0.55)
        lit = _ss(bw - d, -px, 1.2 * px) * _ss(face, 0.12, 0.55) * crack * (1 - 0.6 * _ss(f.n[2], 0.5, 0.9))
        dim = _ss(1.2 * bw - d, -0.004 * k, 0.006 * k) * _ss(-face, 0.05, 0.6) * crack
        col = (1 + lit[:, None] * r["lip"] * np.array([1.0, 0.95, 0.85])) * (1 - 0.10 * dim)[:, None]
        # part of the border opens into a dark wedge on the side turned from the light
        wg = r["wedge"] * k * _taper(X, f, a, b, d, m, C, 2 * px) * ((ty * 7.3) % 1 < 0.55) * crack
        open_ = np.clip((wg - d) / (1.3 * px) + 0.5, 0, 1) * (wg > 0.003 * k) * (face < 0.10)
        col = col + (np.array([0.76, 0.75, 0.74]) - col) * (0.85 * open_)[:, None]
        w = r["width"] * k * (0.35 + 1.1 * nz) * crack * _ss(fade, 0.18, 0.42)
        ink = np.clip((w / 2 - d) / (1.1 * px) + 0.5, 0, 1) * np.minimum(1, w / px)
        dark = 1 - float(r["depth"]) * np.array([0.88, 0.94, 1.0])
        out[at] *= col + (dark - col) * ink[:, None]
    img = np.clip(out / 2, 0, 1).reshape(c.H, c.W, 3)
    img[~sel] = 0.5
    return img, {"facets": cells, **({"cracks": lines, "stamped": stamped} if r["show"] == "cracks" else {})}


# ------------------------------------------------------------------ 2. strokes
#          name     share  ratio - 1 per channel
TINTS = ((0.24, (0.048, -0.011, -0.055)),                 # warm
         (0.27, (-0.066, -0.030, 0.048)),                 # grey
         (0.20, (0.082, 0.078, 0.073)),                   # light
         (0.20, (-0.100, -0.098, -0.090)),                # dark
         (0.09, (-0.036, -0.003, -0.040)))                # olive


def tips(prefix):
    """Alpha pictures whose name starts with the prefix, the person's own before the built-in ones of the same name."""
    from PIL import Image
    from .assets import alpha_dirs
    found = {}
    for d in alpha_dirs():
        if d.is_dir():
            for p in sorted(d.glob(f"{prefix}*.png")):
                found[p.stem] = p
    own = {n: p for n, p in found.items() if p.parent == alpha_dirs()[-1]}
    found = own if len(own) >= 3 else found               # a set of one's own replaces the built-in set
    if not found:
        raise HPError("unknown_alpha", f"no alpha picture starts with '{prefix}'")
    return [(n, np.asarray(Image.open(found[n]).convert("L"), np.float32) / 255) for n in sorted(found)]


def pairs(prefix):
    """Crack pictures as (shape, shade or None): a name ending in _shape goes with the one ending in _shade."""
    t = dict(tips(prefix))
    return [(v, t.get(n[:-6] + "_shade") if n.endswith("_shape") else None) for n, v in t.items() if not n.endswith("_shade")]


def _tip(img, x, y, texel=0.0, cache={}):
    """Sample a tip at x, y in -1..1. `texel`: size of a texel in the same unit, so thin lines do not break up when the
    picture is finer than the texture."""
    from scipy.ndimage import gaussian_filter, map_coordinates
    level = int(np.ceil(np.log2(max(texel * max(img.shape) / 2, 1.0)) * 2))
    if level:
        key = (id(img), level)
        if key not in cache:
            if len(cache) > 200:
                cache.clear()
            cache[key] = (img, gaussian_filter(img, 0.45 * 2 ** (level / 2), mode="constant"))
        img = cache[key][1]
    h, w = img.shape
    return map_coordinates(img, [(y + 1) / 2 * (h - 1), (x + 1) / 2 * (w - 1)], order=1, mode="constant", cval=0.0)


def _hues(c, r):
    if not r["colors"]:
        share = np.array([t[0] for t in TINTS])
        return share / share.sum(), np.array([t[1] for t in TINTS])
    from .generators import _hex
    base = _hex(c.palette(r["material"], "base") or "#808080")
    q = np.array([_hex(h) for h in r["colors"]]) / np.maximum(base, 0.02) - 1
    return np.full(len(q), 1 / len(q)), np.clip(q, -0.6, 0.6)


def gen_strokes(c, r):
    D = planes(c, r)
    k = D.k
    sel = D.sel(c, r["material"]).ravel()
    X_all = D.F.LP.reshape(-1, 3)
    brush = [b for _, b in tips(r["tips"])]
    share, hue = _hues(c, r)
    long = np.array([np.clip(np.sqrt(b.shape[0] / b.shape[1] / 3.2), 0.8, 1.6) for b in brush])      # a narrow tip makes a long stroke
    fr = facet_recipe(c, r["material"]) if r["facets"] else None
    out = np.ones((c.H * c.W, 3), np.float32)
    total = 0
    for f in D.faces:
        at = D.at[f.k]
        at = at[sel[at]]
        if not len(at):
            continue
        X = X_all[at]
        U, V = X @ f.u, X @ f.v
        o = np.argsort(V, kind="stable")
        at, U, V, X = at[o], U[o], V[o], X[o]
        C = Facets(f, fr, float(fr["size_scale"])) if fr else None
        cell = C.cell(X) if C else np.zeros(len(at), int)
        rng = f.rng(r["seed"])
        col = np.ones((len(at), 3), np.float32)
        for w0, op in ((1.5 * r["size"] * k, r["opacity"]), (0.8 * r["size"] * k, 0.8 * r["opacity"])):
            n = int(min(round(f.area / (w0 * w0 * r["ratio"] * 2.2) * r["cover"] * 1.2), 1500))
            if n < 1 and rng.random() < 0.6:
                n = 1
            if n < 1:
                continue
            S = f.scatter(rng, n)
            sc = C.cell(S) if C else np.zeros(n, int)
            su, sv = S @ f.u, S @ f.v
            pick = rng.choice(len(share), n, p=share)
            W = w0 * rng.uniform(0.55, 1.35, n)
            H = W * r["ratio"] * rng.uniform(0.7, 1.5, n)
            T = np.radians(rng.normal(0, r["turn"], n))
            flip = np.where(rng.random(n) < 0.5, -1.0, 1.0)
            tip = rng.integers(len(brush), size=n)
            H *= long[tip]
            al = op * rng.uniform(0.5, 1.0, n)
            am = r["amount"] * rng.uniform(0.7, 1.3, n) * (1 - 0.5 * _ss(f.n[2], 0.5, 0.85))
            for i in range(n):
                reach = H[i] + W[i]
                lo, hi = np.searchsorted(V, (sv[i] - reach, sv[i] + reach))
                du, dv = U[lo:hi] - su[i], V[lo:hi] - sv[i]
                x = (du * np.cos(T[i]) - dv * np.sin(T[i])) / W[i] * flip[i]
                y = (du * np.sin(T[i]) + dv * np.cos(T[i])) / H[i]
                q = np.flatnonzero((np.abs(x) < 1) & (np.abs(y) < 1) & (cell[lo:hi] == sc[i]))
                if not len(q):
                    continue
                a = _tip(brush[tip[i]], x[q], y[q], max(D.px / H[i], 0.05 * r["crisp"]))[:, None]
                a = np.clip((a - 0.42 * r["crisp"]) / (1 - 0.84 * r["crisp"]), 0, 1) * al[i]       # flat paint, clear edge
                q = q + lo
                col[q] += (1 + hue[pick[i]] * am[i] - col[q]) * a
                total += 1
        out[at] = col / np.maximum(col.mean(0), 1e-3) if r["colors"] is None else col      # hues turn round the colour below
    img = np.clip(out / 2, 0, 1).reshape(c.H, c.W, 3)
    img[~sel.reshape(c.H, c.W)] = 0.5
    return img, {"strokes": total, "tips": len(brush)}


def _named(name):
    from PIL import Image
    from .assets import alpha_dirs
    for d in reversed(alpha_dirs()):
        if (d / f"{name}.png").is_file() and "/" not in name and ".." not in name:
            return np.asarray(Image.open(d / f"{name}.png").convert("L"), np.float32) / 255
    raise HPError("unknown_alpha", f"no alpha '{name}' in the library")


def gen_stamp(c, r):
    """Broken rock from a picture that holds its own light and dark: 0.5 grey of the shade leaves the stone as it is."""
    from scipy.spatial import cKDTree
    D = planes(c, r)
    sheet = r["picture"].endswith("_xam")                 # a whole sheet round middle grey in one picture
    if sheet:
        shade = _named(r["picture"])
        shape = np.ones_like(shade)
    else:
        shape, shade = _named(f"{r['picture']}_shape"), _named(f"{r['picture']}_shade")
    sel = D.sel(c, r["material"]).ravel()
    X_all = D.F.LP.reshape(-1, 3)
    out = np.ones(c.H * c.W, np.float32)
    h, w = shape.shape
    done = 0
    ao = D.F.ao().ravel() if c.B.has("ao") else np.ones(c.H * c.W)
    seen = {f.k: int((ao[D.at[f.k]] > 0.45).sum()) for f in D.faces if abs(f.n[2]) < 0.8}       # not a face inside another piece
    for k_ in sorted(seen, key=lambda i: -seen[i])[:int(r["count"])]:
        f = D.faces[k_]
        at = D.at[k_]
        at = at[sel[at]]
        if not len(at):
            continue
        X = X_all[at]
        rng = f.rng(r["seed"])
        S = f.scatter(rng, 600)
        clear = ao[at][cKDTree(X).query(S)[1]] > 0.55
        S = S[clear] if clear.any() else S
        rim = f.rim()                                     # the spot with the most room round it
        p = S[np.array([_to_lines(q, rim) for q in S]).argmax()]
        half = r["size"] * D.k / 2
        if r["fit"]:
            half = min(half, 1.25 * max(_to_lines(q, rim) for q in S))
        else:                                             # another part of the picture on each face
            p = p + half * (rng.uniform(-.4, .4) * f.u + rng.uniform(-.4, .4) * f.v)
        a = np.radians(rng.uniform(-1, 1) * r["turn"])
        x, y = (X - p) @ f.u / half, (X - p) @ f.v / half
        x, y = x * np.cos(a) - y * np.sin(a), x * np.sin(a) + y * np.cos(a)
        x, y = x * max(h, w) / w * np.sign(np.cross(f.v, f.n) @ f.u), y * max(h, w) / h
        if sheet:                                         # u runs to the left as you look at the face: lay the sheet the way it is drawn
            x = -x                                        # (the older pictures lie mirrored and stay so, finished work would change)
        m = np.clip(_tip(shape, x, y, D.px / half), 0, 1)
        out[at] *= 1 + (np.clip(2 * _tip(shade, x, y, D.px / half), 0.15, 1.5) - 1) * m * float(r["amount"])
        done += 1
    img = np.repeat(np.clip(out / 2, 0, 1).reshape(c.H, c.W)[..., None], 3, -1)
    return img, {"stamped": done}


def _to_lines(q, E):
    """Distance from a point to the nearest of the segments E (k, 2, 3)."""
    d = E[:, 1] - E[:, 0]
    t = np.clip(((q - E[:, 0]) * d).sum(1) / np.maximum((d * d).sum(1), 1e-15), 0, 1)
    return np.linalg.norm(E[:, 0] + d * t[:, None] - q, axis=1).min()


# ------------------------------------------------------------------ 4. grooves
def _groove_points(c, D, r, sel):
    """Points along the grooves, with 0..1 how strongly each one shows and which way the groove runs."""
    from scipy.spatial import cKDTree
    from .standard import GENS as STD, gen_line
    k, px, F = D.k, D.px, D.F
    pts, wt = [], []
    tan = []
    for e in D.edges:
        deep = max(e.valley, 0.0 if e.convex or e.valley < 0 else e.turn)
        if deep < 0.6 * r["crease"]:
            continue
        for line in e.lines:
            line = _trim(line, 0.06 * k)
            p, _, length = _walk_samples(line, px)
            if length < 0.04 * k:                         # a nick in the mesh, not a groove
                continue
            pts.append(p)
            tan.append(_along(p))
            wt.append(np.full(len(p), _ss(deep, 0.6 * r["crease"], 1.6 * r["crease"])))
    part, _ = F.parts()
    for a, b in _contacts(c):                             # separate pieces pushed into each other meet in a line
        p, _, _ = _walk_samples(np.array([a, b]), px)
        pts.append(p)
        tan.append(_along(p))
        wt.append(np.ones(len(p)))
    if r["baked"] and c.B.has("ao"):                      # grooves that are only in the high poly
        from scipy.ndimage import distance_transform_edt, find_objects, label, maximum_filter
        q = {**STD["std_line"][1], "material": r["material"], "side": "dark", "width": r["width"], "glow": 0.0, "break": 0.0,
             "threshold": 0.55, "size_scale": r["size_scale"]}
        m = gen_line(c, q)[0][..., 0]
        on = (m > 0.45) & sel
        bits, _ = label(on, np.ones((3, 3)))              # crumbs are not grooves
        on &= np.array([False] + [np.hypot(a.stop - a.start, b.stop - b.start) * px > 0.20 * k for a, b in find_objects(bits)])[bits]
        half = distance_transform_edt(on)
        wide = maximum_filter(half, size=2 * int(np.ceil(half.max())) + 1 if on.any() else 1) * px > 1.6 * r["width"] * k + 2 * px
        on &= ~wide                                       # a wide dark place is a shadow, not a line
        new = F.LP[on].astype(float)
        for _ in range(3 if len(new) else 0):             # from a band of texels to its middle, without the texel steps
            ij = cKDTree(new).query_pairs(1.1 * r["width"] * k + 1.5 * px, output_type="ndarray")
            i, j = np.r_[ij[:, 0], ij[:, 1]], np.r_[ij[:, 1], ij[:, 0]]
            n = 1 + np.bincount(i, minlength=len(new))
            new = np.stack([(new[:, q] + np.bincount(i, new[j, q], len(new))) / n for q in range(3)], 1)
        if len(new):
            new = new[np.unique(np.round(new / (0.8 * px)).astype(np.int64), axis=0, return_index=True)[1]]
        if pts and len(new):                              # not a second line beside one the mesh already has
            far = cKDTree(np.concatenate(pts)).query(new, distance_upper_bound=6 * r["width"] * k + 2 * px, workers=-1)[0]
            new = new[~np.isfinite(far)]
        pts.append(new)
        if len(new):                                      # the ends run out thin
            n = np.array([len(q) for q in cKDTree(new).query_ball_point(new, 0.030 * k, workers=-1)])
            mid = np.array([np.median(n[q]) for q in cKDTree(new).query_ball_point(new, 0.09 * k, workers=-1)])
            wt.append(_ss(n / mid, 0.35, 0.95))
            q = new[cKDTree(new).query(new, k=min(40, len(new)), workers=-1)[1].reshape(len(new), -1)]
            q = q - q.mean(1, keepdims=True)
            tan.append(np.linalg.eigh(np.einsum("nki,nkj->nij", q, q))[1][:, :, 2])
        else:
            wt.append(np.zeros(0))
            tan.append(np.zeros((0, 3)))
    if not sum(len(p) for p in pts):
        return np.zeros((0, 3)), np.zeros(0), np.zeros((0, 3))
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    P = np.concatenate(pts)                               # a short line that touches no other is a speck, not a groove
    ij = cKDTree(P).query_pairs(max(2.5 * px, 0.012 * k), output_type="ndarray")
    n, lab = connected_components(coo_matrix((np.ones(len(ij), np.int8), (ij[:, 0], ij[:, 1])), (len(P), len(P))), directed=False)
    lo, hi = np.full((n, 3), np.inf), np.full((n, 3), -np.inf)
    np.minimum.at(lo, lab, P)
    np.maximum.at(hi, lab, P)
    keep = (np.linalg.norm(hi - lo, axis=1) > 0.13 * k)[lab]
    if not keep.any():
        return np.zeros((0, 3)), np.zeros(0), np.zeros((0, 3))
    return P[keep], np.concatenate(wt).astype(np.float32)[keep], np.concatenate(tan)[keep]


def _trim(line, short):
    """A line without the little hooks at its ends: pieces shorter than `short` behind a turn of more than 75 degrees."""
    for _ in range(2):
        d = np.diff(line, axis=0)
        ln = np.linalg.norm(d, axis=1)
        d = d / np.maximum(ln, 1e-12)[:, None]
        turns = np.flatnonzero((d[:-1] * d[1:]).sum(1) < 0.26) + 1
        total = ln.sum()
        for i in turns[::-1]:                             # the last cut first: it takes the whole hook at the far end
            if ln[i:].sum() < 2 * short and ln[i:].sum() < 0.5 * total and all(ln[a:b].sum() < short for a, b in _gaps(i, turns, len(ln))):
                line = line[:i + 1]
        line = line[::-1]
    return line


def _gaps(i, turns, n):
    at = [i, *[int(t) for t in turns if t > i], n]
    return list(zip(at[:-1], at[1:]))


def _along(p):
    d = np.gradient(p, axis=0)
    return d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-12)


def _contacts(c):
    """Segments in which the faces of separate pieces of the low poly cut through each other."""
    if getattr(c, "_contacts", None) is not None:
        return c._contacts
    from .standard import loose_parts
    me = c.mesh
    V, T = np.asarray(me["V"], float), me["tris"]
    lab = loose_parts(len(V), np.concatenate([T[:, [0, 1]], T[:, [1, 2]]]))[T[:, 0]]
    _, lab = np.unique(lab, return_inverse=True)
    X = V[T]
    lo, hi = X.min(1), X.max(1)
    n = np.cross(X[:, 1] - X[:, 0], X[:, 2] - X[:, 0])
    L = np.linalg.norm(n, axis=1)
    n = n / np.maximum(L, 1e-15)[:, None]
    out = []
    parts = [np.flatnonzero((lab == i) & (L > 1e-12)) for i in range(lab.max() + 1)]
    box = [(lo[p].min(0), hi[p].max(0)) if len(p) else (np.full(3, 9e9), np.full(3, -9e9)) for p in parts]
    for i, p in enumerate(parts if len(parts) < 600 else []):
        for j in range(i + 1, len(parts)):
            if (box[i][0] > box[j][1]).any() or (box[j][0] > box[i][1]).any():
                continue
            a = p[((lo[p] <= box[j][1]) & (hi[p] >= box[j][0])).all(1)]
            b = parts[j][((lo[parts[j]] <= box[i][1]) & (hi[parts[j]] >= box[i][0])).all(1)]
            for s in range(0, len(a), 256):
                u = a[s:s + 256]
                x, y = np.nonzero(((lo[u][:, None] <= hi[b][None]) & (hi[u][:, None] >= lo[b][None])).all(-1))
                if len(x):
                    out.append(_cut(X[u[x]], n[u[x]], X[b[y]], n[b[y]]))
    c._contacts = np.concatenate(out) if out else np.zeros((0, 2, 3))
    return c._contacts


def _cut(A, na, B, nb):
    """Where triangles A[i] and B[i] cut each other: (k, 2, 3) end points."""
    D = np.cross(na, nb)
    ln = np.linalg.norm(D, axis=1)
    ok = ln > 1e-4
    D = D / np.maximum(ln, 1e-12)[:, None]

    def span(T, n, o):
        """Interval of the line D covered by T, from its crossings with the plane through o with normal n."""
        h = np.einsum("ikj,ij->ik", T - o[:, None], n)
        lo_, hi_ = np.full(len(T), np.inf), np.full(len(T), -np.inf)
        pt = np.zeros((len(T), 3))
        for p, q in ((0, 1), (1, 2), (2, 0)):
            x = (h[:, p] > 0) != (h[:, q] > 0)
            t = np.where(x, h[:, p] / np.where(x, h[:, p] - h[:, q], 1), 0)[:, None]
            z = T[:, p] * (1 - t) + T[:, q] * t
            s = (z * D).sum(1)
            lo_, hi_ = np.where(x, np.minimum(lo_, s), lo_), np.where(x, np.maximum(hi_, s), hi_)
            pt[x] = z[x]
        return lo_, hi_, pt
    a0, a1, pt = span(A, nb, B[:, 0])
    b0, b1, _ = span(B, na, A[:, 0])
    s0, s1 = np.maximum(a0, b0), np.minimum(a1, b1)
    ok &= np.isfinite(s0) & np.isfinite(s1) & (s1 > s0 + 1e-6)
    base = (pt * D).sum(1)
    with np.errstate(invalid="ignore"):
        E = np.stack([pt + (s0 - base)[:, None] * D, pt + (s1 - base)[:, None] * D], 1)
    return E[ok]


def grooves(c, D, r, sel):
    """(metres to the nearest groove, its strength, unit vector toward it, 0..1 past its end) per texel of `sel`; kept for the three parts."""
    from scipy.spatial import cKDTree
    key = tuple((a, r[a]) for a in ("material", "crease", "baked", "width", *_PLANES, "size_scale"))
    kept = getattr(c, "_grooves", None)
    if kept is None or kept[0] != key:
        pts, wt, tan = _groove_points(c, D, r, sel)
        X = D.F.LP[sel]
        reach = 0.12 * D.k
        if len(pts):
            d, j = cKDTree(pts).query(X, distance_upper_bound=reach, workers=-1)
            hit = np.isfinite(d)
            j = np.where(hit, j, 0)
            to = np.where(hit[:, None], pts[j] - X, 0)
            n = D.F.LN[sel]
            to = to - (to * n).sum(1, keepdims=True) * n
            to /= np.maximum(np.linalg.norm(to, axis=1, keepdims=True), 1e-9)
            end = np.where(hit, _ss(np.abs((to * tan[j]).sum(1)), 0.45, 0.85) * _ss(d, 2 * D.px, 4 * D.px), 0)
            d, w = np.where(hit, d, 9.0), np.where(hit, wt[j], 0)
        else:
            d, w, to, end = np.full(len(X), 9.0), np.zeros(len(X)), np.zeros((len(X), 3)), np.zeros(len(X))
        kept = c._grooves = (key, (d, w, to, len(pts), end))
    return kept[1]


def full_grooves(r):
    return {**GENS["chisel_grooves"][1], **{a: r[a] for a in ("material", "size_scale", *_PLANES)}}


def gen_grooves(c, r):
    from .noise import fbm3
    D = planes(c, r)
    sel = D.sel(c, r["material"])
    out = np.zeros(sel.shape, np.float32)
    if not sel.any():
        return _mask(out, sel), {"points": 0}
    k, px = D.k, D.px
    d, w, to, n, end = grooves(c, D, r, sel)
    X = D.F.LP[sel].astype(np.float32)
    nz = fbm3(X, 0.12 * k, 2, int(r["seed"]))
    half = r["width"] * k * (0.55 + 0.8 * nz) * (0.15 + 0.85 * w) / 2
    L = light_vector(r)
    if r["part"] == "ink":
        v = np.clip((half - d) / (1.2 * px) + 0.5, 0, 1) * np.minimum(1, 2 * half / px) * _ss(w, 0.15, 0.5)
    elif r["part"] == "shadow":
        away = 0.70 + 0.30 * _ss(-(D.F.LN[sel] @ L), -0.5, 0.5)
        v = (1 - _ss(d / (r["shadow"] * k * (0.5 + nz)), 0, 1)) ** 1.3 * away * (0.3 + 0.7 * w)
        # painted: a flat band that widens and narrows, on the side turned from the light only
        b = r["shadow"] * k * _ss(fbm3(X, 0.16 * k, 2, int(r["seed"]) + 9), 0.22, 0.80) * (1 - _ss(to @ L, -0.15, 0.25))
        flat = np.clip((half + b - d) / (1.6 * px) + 0.5, 0, 1) * _ss(w, 0.2, 0.7) * (1 - end)
        v = (1 - r["crisp"]) * v + r["crisp"] * np.maximum(0.35 * v, 0.9 * flat)
    else:
        b = r["bevel"] * k * (0.3 + 1.2 * fbm3(X, 0.10 * k, 2, int(r["seed"]) + 3))
        v = np.clip((half + b - d) / (1.3 * px) + 0.5, 0, 1) * np.clip((d - half) / (1.3 * px) + 0.5, 0, 1)
        v = v * _ss(to @ L, 0.10, 0.50) * _ss(w, 0.3, 0.8) * (1 - end)
    if r["part"] != "ink" and c.B.has("ao"):              # deep inside a gap there is only the dark
        deep = 1 - _ss(D.F.ao()[sel], 0.22, 0.45)
        v = np.maximum(v, 0.9 * deep) if r["part"] == "shadow" else v * (1 - deep)
    out[sel] = v
    return _mask(out, sel), {"points": n}


# ------------------------------------------------------------------ 5. bevel light
def _steps(rng, length, k, uneven):
    """Width along an edge: it jumps where stone broke off, then narrows in a straight line to the next break."""
    at, up, down = [0.0], [], []
    while at[-1] < length:
        at.append(at[-1] + rng.uniform(0.03, 0.13) * k)
        w = rng.choice([0.35, 0.6, 0.9, 1.2, 1.7], p=[0.22, 0.26, 0.26, 0.17, 0.09])
        up.append(w)
        down.append(w * rng.uniform(0.35, 0.95))
    at, up, down = np.array(at), np.array(up), np.array(down)

    def width(s):
        i = np.clip(np.searchsorted(at, s, side="right") - 1, 0, len(up) - 1)
        t = np.clip((s - at[i]) / (at[i + 1] - at[i]), 0, 1)
        return 1 + uneven * (up[i] + (down[i] - up[i]) * t - 1)
    return width


def gen_strip(c, r):
    """Chipped edge from a picture with its own light and dark (0.5 grey leaves the stone as it is)."""
    name = STRIPS[r["level"]]
    shape, shade = _named(f"{name}_shape"), _named(f"{name}_shade")
    q = {**GENS["chisel_edges"][1], **{k: v for k, v in r.items() if k not in ("gen", "level", "size", "amount")}, "chips": 0}
    cover, info = gen_edges(c, q, (shape, r["size"]))
    lit, _ = gen_edges(c, q, (shape * shade, r["size"]))
    img = np.clip((1 + float(r["amount"]) * (2 * lit[..., :3] - cover[..., :3])) / 2, 0, 1)
    img[~_sel(c, r)] = 0.5
    return img, {"edges": info["edges"]}


def _sel(c, r):
    return planes(c, r).sel(c, r["material"])


def gen_edges(c, r, strip=None):
    from scipy.spatial import cKDTree
    D = planes(c, r)
    k, px = D.k, D.px
    sel = D.sel(c, r["material"]).ravel()
    X_all = D.F.LP.reshape(-1, 3)
    L = light_vector(r)
    val = np.zeros(c.H * c.W, np.float32)
    tone = [brightness(tones(f.n, r)) for f in D.faces]
    by = {}
    for e in D.edges:
        if e.convex and e.turn > r["turn"] and sum(len(x) for x in e.lines) > 1:
            by.setdefault(e.i, []).append((e, e.j))
            by.setdefault(e.j, []).append((e, e.i))
    chip = [t for _, t in tips(r["chip_tips"])] if r["chips"] > 0 else []
    corner = cKDTree(D.corners) if len(D.corners) else None
    chips = 0
    for f in D.faces:
        at = D.at[f.k]
        at = at[sel[at]]
        if f.k not in by or not len(at):
            continue
        X = X_all[at]
        pts, wid, force, run = [], [], [], []
        best = np.zeros(len(at), np.float32)
        U, V = X @ f.u, X @ f.v
        for e, other in by[f.k]:
            g = D.faces[other]
            b = f.n + g.n
            b = b / np.linalg.norm(b)
            mine = _ss(tone[f.k] - tone[other], -0.08, 0.05)               # the light lies on the brighter of the two
            s_ = _ss(b @ L, -0.25, 0.55) * (0.25 + 0.75 * mine) * _ss(e.turn, r["turn"], 2.6 * r["turn"])
            if s_ < 0.05:
                continue
            for n_line, line in enumerate(e.lines):
                p, s, length = _walk_samples(line, 0.6 * px)
                if length < 0.012 * k:
                    continue
                rng = np.random.default_rng([int(r["seed"]), *f.key, *g.key, n_line])
                w = r["width"] * k * _steps(rng, length, k, r["uneven"])(s) * (0.55 + 0.45 * mine)
                if corner is not None and length > 0.09 * k:
                    near = corner.query(p)[0]
                    w = w * (1 + r["corner"] * np.clip(1 - near / (0.030 * k), 0, 1))
                w = w * np.minimum(1, (0.35 + length / (0.10 * k)))         # short pieces of edge stay thin: no blobs
                pts.append(p)
                wid.append(w)
                force.append(np.full(len(p), s_))
                run.append(s + 100 * rng.random() * k)
                for _ in range(rng.poisson(r["chips"] * length * mine / k)) if chip and mine > 0.5 else ():
                    i_ = int(rng.integers(len(p)))
                    q = p[i_]
                    size = r["chip_size"] * k * rng.uniform(0.45, 1.0)
                    if min(s[i_], length - s[i_]) < 0.7 * size:        # at a corner it would read as a round blob
                        continue
                    i0 = int(np.clip(np.searchsorted(s, rng.uniform(0, length)), 1, len(p) - 1))
                    t = p[i0] - p[i0 - 1]
                    t = t / max(np.linalg.norm(t), 1e-9)
                    inward = np.cross(f.n, t)
                    mid = np.array([X[:, a].mean() for a in range(3)])
                    inward = inward * (np.sign(inward @ (mid - q)) or 1)
                    d = X - q
                    x, y = (d @ t) / size, (d @ inward) / size * 2 - 1       # the chip's flat side lies on the edge
                    hit = np.flatnonzero((np.abs(x) < 1) & (np.abs(y) < 1) & (np.abs(d @ f.n) < size))
                    if len(hit):
                        v = _tip(chip[rng.integers(len(chip))], x[hit], y[hit], px / size) * s_
                        best[hit] = np.maximum(best[hit], v)
                        chips += 1
        if pts:
            d, j = cKDTree(np.concatenate(pts)).query(X, distance_upper_bound=0.08 * k, workers=-1)
            hit = np.isfinite(d)
            w, s_ = np.concatenate(wid)[j[hit]], np.concatenate(force)[j[hit]]
            if strip is not None:
                from scipy.ndimage import map_coordinates
                h_, w_ = strip[0].shape
                rim = f.rim()                             # on a narrow face the strip stays narrow
                slim = 2 * f.area / max(np.linalg.norm(rim[:, 1] - rim[:, 0], axis=1).sum(), 1e-9) if len(rim) else 9.0
                wide = min(strip[1] * k, 0.4 * slim) * np.clip(w / (r["width"] * k), 0.6, 1.2)
                v = map_coordinates(strip[0], [d[hit] / wide * h_, (np.concatenate(run)[j[hit]] / (strip[1] * k) * h_) % w_],
                                    order=1, mode="grid-wrap") * (d[hit] < wide)
                best[hit] = np.maximum(best[hit], v * s_)
                val[at] = best
                continue
            best[hit] = np.maximum(best[hit], np.clip((w - d[hit]) / (1.3 * px) + 0.5, 0, 1) * np.minimum(1, w / px) * s_)
        val[at] = best
    v = val.reshape(c.H, c.W)
    d, w, *_ = grooves(c, D, {**full_grooves(r)}, sel.reshape(c.H, c.W))        # no light inside or along a groove
    v[sel.reshape(c.H, c.W)] *= np.maximum(_ss(d, 1.0 * r["width"] * k, 3.0 * r["width"] * k), 1 - _ss(w, 0.3, 0.6))
    if c.B.has("ao"):
        v = v * _ss(D.F.ao(), 0.15, 0.45)
    return _mask(v, sel.reshape(c.H, c.W)), {"edges": sum(len(x) for x in by.values()) // 2, "chips": chips}


def _patch_corners(c, D, r):
    """Corners of a stone where a wide light may sit: [(score, face, corner, [(line from the corner, width share)])]."""
    near = lambda p: tuple(np.round(p, 5))
    at = {near(q): q for q in D.corners}
    ends = {}
    for e in D.edges:
        for n, line in enumerate(e.lines):
            for l in (line, line[::-1]):
                if near(l[0]) in at:
                    ends.setdefault(near(l[0]), []).append((e, l, np.linalg.norm(np.diff(l, axis=0), axis=1).sum()))
    out = []
    for q, es in sorted(ends.items()):
        for k in sorted({x for e, *_ in es for x in (e.i, e.j)}):
            f = D.faces[k]
            if f.n[2] < 0.45:                                   # the patch lies on a top or a ledge, never on a wall
                continue
            mine = [(e, l, ln, D.faces[e.j if e.i == k else e.i]) for e, l, ln in es if k in (e.i, e.j)]
            if len(mine) != 2 or not all(e.convex and e.turn > r["turn"] and g.n[2] < f.n[2] - 0.2 for e, _, _, g in mine):
                continue
            dirs = [(_ahead(l, 0.06 * D.k) - l[0]) for _, l, *_ in mine]
            a = np.degrees(np.arccos(np.clip(dirs[0] @ dirs[1] / (np.linalg.norm(dirs[0]) * np.linalg.norm(dirs[1]) + 1e-12), -1, 1)))
            if not 35 < a < 152:                                # nearly straight: an edge, not a corner
                continue
            b = sum(d / (np.linalg.norm(d) + 1e-12) for d in dirs)
            if not _on_face(f, mine[0][1][0] + b / np.linalg.norm(b) * 0.01 * D.k):      # a notch: the face lies round it
                continue
            w = mine[0][3].n + mine[1][3].n
            w = np.array([w[0], w[1], 0.0]) / max(np.hypot(w[0], w[1]), 1e-9)
            lit = _ss(brightness(tones(w, r)), SHADE["shade"] + 0.02, SHADE["lit"] - 0.10)
            score = float(lit * _ss(a, 30, 70) * _ss(a, 155, 125)) if lit > 0 else 0.0
            if score > 0.12:
                out.append((score, k, np.array(q), mine, [(e, l, ln) for e, l, ln in es if k not in (e.i, e.j) and e.convex]))
    return out


def _on_face(f, p):
    """Whether a point just off the rim lies over the face (its triangles, seen along the normal)."""
    a, b, c = (f.tri[:, i] - p for i in range(3))
    s = np.stack([np.cross(a, b) @ f.n, np.cross(b, c) @ f.n, np.cross(c, a) @ f.n])
    return bool(((s >= 0).all(0) | (s <= 0).all(0)).any())


def _ahead(line, far):
    """The point `far` along a line, or its end."""
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
    far = min(far, s[-1])
    return np.array([np.interp(far, s, line[:, a]) for a in range(3)])


def gen_patches(c, r):
    """A wide light as it is painted on a stone: open at the corner toward the light, run out along the two edges."""
    from scipy.spatial import cKDTree
    D = planes(c, r)
    k, px = D.k, D.px
    sel = D.sel(c, r["material"]).ravel()
    X_all = D.F.LP.reshape(-1, 3)
    val = np.zeros(c.H * c.W, np.float32)
    per = {}
    for p in _patch_corners(c, D, r):
        per.setdefault(p[1], []).append(p)
    crisp, warm = float(r["crisp"]), r["gen"] == "chisel_patches_warm"
    n_patch = 0

    def lay(face, arms, force):
        """arms = [(line, width at the corner, length)]: the field is how far a texel lies inside the patch."""
        at = D.at[face.k]
        at = at[sel[at]]
        if not len(at):
            return
        reach = max(ln for _, _, ln in arms) + max(w for _, w, _ in arms)
        at = at[np.linalg.norm(X_all[at] - arms[0][0][0], axis=1) < 1.1 * reach]
        X = X_all[at]
        if not len(X):
            return
        inside, run = None, None
        for (line, w0, far), g in zip(arms, arms_rng):
            p, s, length = _walk_samples(line, max(0.8 * px, 0.002 * k))
            d, j = cKDTree(p).query(X, workers=-1)
            t = np.clip(s[j] / far, 0, 1)
            a, b = g.uniform(0, 6.28, 2)
            wave = 1 + 0.13 * np.sin(s[j] / (0.050 * k) + a) + 0.08 * np.sin(s[j] / (0.021 * k) + b)
            w = w0 * (1 - t) * wave
            h = w - d
            if inside is None:
                inside, run, wide = h, t, w
            else:                                                # the two arms flow together in the corner
                m = 0.55 * w0
                e = np.clip(0.5 + 0.5 * (h - inside) / m, 0, 1)
                inside = inside * (1 - e) + h * e + m * e * (1 - e)
                run, wide = run * (1 - e) + t * e, np.maximum(wide, w)
        soft = (0.03 + 1.1 * (1 - crisp) ** 1.5) * np.maximum(wide, 0.35 * arms[0][1]) + 1.5 * px      # never a hard cut
        v = np.clip(inside / soft, 0, 1)
        v = v * v * (3 - 2 * v) * (1 - 0.30 * run) * force * np.minimum(1, 5 * (1 - run))
        val[at] = np.maximum(val[at], v)

    for i, found in sorted(per.items()):
        f = D.faces[i]
        rng = np.random.default_rng([int(r["seed"]), *f.key])
        rim = f.rim()
        slim = 2 * f.area / max(np.linalg.norm(rim[:, 1] - rim[:, 0], axis=1).sum(), 1e-9) if len(rim) else 9.0
        taken = []
        for score, _, q, mine, upright in sorted(found, key=lambda p: (-p[0], *p[2])):
            if len(taken) >= int(r["count"]):
                break
            draw, big, side = rng.random(), rng.uniform(0.75, 1.15), rng.integers(2)
            if draw > r["share"] or any(np.linalg.norm(q - t) < 0.9 * r["length"] * k for t in taken):
                continue
            taken.append(q)
            size = min(r["size"] * k * big, 0.95 * slim)
            arms = []
            for n, (e, line, ln, g) in enumerate(mine):          # one arm runs further than the other
                far = min(r["length"] * k * big * (1.0 if n == side else 0.6), 0.96 * ln)
                arms.append((line, min(size, 0.5 * far), max(far, 1e-6)))
            arms_rng = [np.random.default_rng([int(r["seed"]), n, *f.key, *(int(x) for x in np.round(np.abs(q) * 1000))]) for n in range(2)]
            force = 0.55 + 0.45 * score
            lay(f, arms, force)
            n_patch += 1
            for e, line, ln in upright if r["side"] > 0 else ():
                a, b = D.faces[e.i], D.faces[e.j]
                wall = a if brightness(tones(a.n, r)) >= brightness(tones(b.n, r)) else b
                if e.turn > r["turn"] and _ahead(line, 0.05 * k)[2] < q[2] - 0.02 * k:
                    far = min(0.8 * r["length"] * k * big, 0.8 * ln)
                    lay(wall, [(line, min(r["side"] * size, 0.3 * far), max(far, 1e-6))], (1.25 if warm else 0.9) * force)
    v = val.reshape(c.H, c.W)
    s_ = sel.reshape(c.H, c.W)
    d, w, *_ = grooves(c, D, {**full_grooves(r)}, s_)            # a groove keeps its dark line
    v[s_] *= np.maximum(_ss(d, 0.004 * k, 0.016 * k), 1 - _ss(w, 0.3, 0.6))
    if c.B.has("ao"):
        v = v * _ss(D.F.ao(), 0.15, 0.45)
    if not warm:
        return _mask(np.clip(v * float(r["amount"]), 0, 1), s_), {"patches": n_patch}
    v = np.clip(v * float(r["amount"]) * s_, 0, 2)[..., None]
    up = _ss(np.array([f.n[2] for f in D.faces] + [0.0])[D.of], 0.2, 0.45)[..., None]        # a wall is warm by itself: only lighter there
    img = (1 + float(r["lift"]) * v) * (1 + float(r["warm"]) * v * up * np.array([0.6, -0.4, -1.1])) / 2
    img = np.clip(img, 0, 1)
    return img.astype(np.float32), {"patches": n_patch}


def _outside(fn):
    """The padding round the UV islands takes the nearest value. No evening out across seams: everything here comes from
    places on the model, so both sides of a seam already agree, and the borders between faces stay crisp."""
    def run(c, r):
        from scipy.ndimage import distance_transform_edt
        img, info = fn(c, r)
        F = _fields(c)
        if getattr(F, "_nearest", None) is None:
            F._nearest = distance_transform_edt(~F.ok, return_distances=False, return_indices=True)
        return img[tuple(F._nearest)], info
    return run


FN = {n: _outside(g) for n, g in (("chisel_light", gen_light), ("chisel_facets", gen_facets), ("chisel_strokes", gen_strokes),
                                 ("chisel_stamp", gen_stamp), ("chisel_grooves", gen_grooves), ("chisel_edges", gen_edges), ("chisel_strip", gen_strip), ("chisel_patches", gen_patches), ("chisel_patches_warm", gen_patches))}
