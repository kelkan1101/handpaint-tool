"""Three test pieces with a real high poly (signed distance field) and a plain box low poly: wall, roof tiles,
wood planks. Bakes come from the field directly (ray to surface, normal, AO, curvature, part), so the trial does
not need Blender. Writes ordinary .hpp projects."""
import json, struct, sys, time
from pathlib import Path
import numpy as np
from scipy import ndimage as ndi
HERE = Path(__file__).resolve(); sys.path.insert(0, str(HERE.parents[2]))
from handpaint.noise import fbm3
from PIL import Image


def rot(axis, deg):
    a = np.radians(deg); c, s = np.cos(a), np.sin(a)
    return {"x": np.array([[1, 0, 0], [0, c, -s], [0, s, c]]), "y": np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]),
            "z": np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])}[axis]


def surface_nets(d, lo, h):
    """Closed triangle mesh of d = 0 (d is padded, so parts cut by the grid border get a cap)."""
    d = np.pad(d, 1, constant_values=0.02); lo = np.asarray(lo) - h
    ins = d < 0
    cnt = np.zeros(np.array(d.shape) - 1, np.int32); acc = np.zeros(cnt.shape + (3,), np.float64)
    base = np.stack(np.meshgrid(*[np.arange(n) for n in d.shape], indexing="ij"), -1).astype(np.float64)
    for ax in range(3):
        a = [slice(None)] * 3; b = [slice(None)] * 3; a[ax] = slice(0, -1); b[ax] = slice(1, None)
        da, db = d[tuple(a)], d[tuple(b)]; cr = (da < 0) != (db < 0)
        t = np.where(cr, da / np.where(cr, da - db, 1), 0)
        pt = base[tuple(a)].copy(); pt[..., ax] += t; pt[~cr] = 0
        o1, o2 = [i for i in range(3) if i != ax]
        for i in (0, 1):
            for j in (0, 1):
                s = [slice(None)] * 3; s[o1] = slice(i, d.shape[o1] - 1 + i); s[o2] = slice(j, d.shape[o2] - 1 + j)
                cnt += cr[tuple(s)]; acc += pt[tuple(s)]
    cell = cnt > 0; vid = np.full(cnt.shape, -1); vid[cell] = np.arange(cell.sum())
    V = acc[cell] / cnt[cell][:, None] * h + lo; Q = []
    for ax in range(3):
        u, v = (ax + 1) % 3, (ax + 2) % 3
        a = [slice(1, -1)] * 3; b = [slice(1, -1)] * 3; a[ax] = slice(0, -1); b[ax] = slice(1, None)
        A = ins[tuple(a)]; cr = np.argwhere(A != ins[tuple(b)]); flip = ~A[tuple(cr.T)]
        off = np.ones(3, int); off[ax] = 0; e = cr + off
        k = [e + np.array([-(i if x == u else 0) - (j if x == v else 0) for x in range(3)]) for i, j in ((1, 1), (0, 1), (0, 0), (1, 0))]
        q = np.stack([vid[tuple(x.T)] for x in k], -1); q[flip] = q[flip][:, ::-1]; Q.append(q)
    Q = np.concatenate(Q)
    return V, np.concatenate([Q[:, [0, 1, 2]], Q[:, [0, 2, 3]]])


class Field:
    def __init__(self, lo, hi, h):
        self.h, self.lo = h, np.array(lo, float)
        self.n = np.ceil((np.array(hi) - lo) / h).astype(int) + 1
        self.d = np.full(self.n, 0.028, np.float32); self.meshes = []; self.part = np.full(self.n, -1, np.int16)
        self.np = 0

    def add(self, c, R, half, r=0.012, cuts=(), rough=0.0, seed=0, k=0.0, part=True, bend=None, scale=0.09):
        """Rounded box (centre c, axes = columns of R, half sizes) with cut planes [(local normal, offset)]."""
        c, half = np.array(c, float), np.array(half, float)
        ext = np.abs(R) @ half + 0.03
        a = np.maximum(np.floor((c - ext - self.lo) / self.h).astype(int), 0)
        b = np.minimum(np.ceil((c + ext - self.lo) / self.h).astype(int) + 1, self.n)
        s = tuple(slice(x, y) for x, y in zip(a, b))
        G = np.stack(np.meshgrid(*[self.lo[i] + self.h * np.arange(a[i], b[i]) for i in range(3)], indexing="ij"), -1)
        q = (G - c) @ R
        if bend is not None:
            q = bend(q)
        e = np.abs(q) - (half - r)
        d = np.linalg.norm(np.maximum(e, 0), axis=-1) + np.minimum(e.max(-1), 0) - r
        for nrm, off in cuts:
            nrm = np.array(nrm, float); nrm /= np.linalg.norm(nrm)
            t = q @ nrm - off
            kk = 0.008                       # smooth max: soft chipped edge
            hh = np.clip(0.5 + 0.5 * (d - t) / kk, 0, 1)
            d = t * (1 - hh) + d * hh + kk * hh * (1 - hh)
        d = d.astype(np.float32)
        if rough:
            m = np.abs(d) < 0.03
            P = G[m] + seed * 3.7
            d[m] += (fbm3(P.astype(np.float32), scale, 2, seed) - 0.5) * 2 * rough
        self.meshes.append(surface_nets(d, self.lo + self.h * a, self.h))
        old = self.d[s]
        pid = self.np if part else -1
        if part:
            self.np += 1
        win = d < old
        if k > 0:
            hh = np.clip(0.5 + 0.5 * (old - d) / k, 0, 1)
            self.d[s] = old * (1 - hh) + d * hh - k * hh * (1 - hh)
        else:
            self.d[s] = np.minimum(old, d)
        p = self.part[s]; p[win] = pid; self.part[s] = p

    def at(self, P, g=None, order=1):
        g = self.d if g is None else g
        return ndi.map_coordinates(g, ((P - self.lo) / self.h).T, order=order, mode="nearest")


def boxes_to_low(boxes, size=1024, pad=8):
    """boxes: (c, R, half, skip faces). Shelf-packed UVs, one density."""
    F = []
    for c, R, h, skip in boxes:
        for ax in range(3):
            for sg in (1, -1):
                name = ("+" if sg > 0 else "-") + "xyz"[ax]
                if name in skip:
                    continue
                u, v = [(1, 2), (0, 2), (0, 1)][ax]
                n = R[:, ax] * sg
                U, W = R[:, u].copy(), R[:, v].copy()
                if np.dot(np.cross(U, W), n) < 0:
                    U = -U
                o = np.array(c) + n * h[ax]
                q = [o - U * h[u] - W * h[v], o + U * h[u] - W * h[v], o + U * h[u] + W * h[v], o - U * h[u] + W * h[v]]
                F.append((np.array(q), 2 * h[u], 2 * h[v]))
    def pack(s):
        x = y = pad; row = 0; out = [None] * len(F)
        for i in sorted(range(len(F)), key=lambda i: -min(F[i][1:])):
            w, hh = F[i][1] * s, F[i][2] * s
            turn = hh > w
            if turn:
                w, hh = hh, w
            if w + 2 * pad > size:
                return None
            if x + w + pad > size:
                x = pad; y += row + pad; row = 0
            if y + hh + pad > size:
                return None
            out[i] = (x, y, w, hh, turn); x += w + pad; row = max(row, hh)
        return out
    lo, hi = 10.0, 4000.0
    for _ in range(40):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if pack(m) else (lo, m)
    P = pack(lo)
    V, T, UV = [], [], []
    for (q, _, _), (x, y, w, h, turn) in zip(F, P):
        uv = np.array([[x, y + h], [x + w, y + h], [x + w, y], [x, y]]) if not turn else \
            np.array([[x, y], [x, y + h], [x + w, y + h], [x + w, y]])
        b = len(V); V += list(q); UV += list(uv / size)
        T += [[b, b + 1, b + 2], [b, b + 2, b + 3]]
    return np.array(V), np.array(T), np.array(UV), lo


def write_glb(path, V, T, UV, mat):
    P = np.stack([V[:, 0], V[:, 2], -V[:, 1]], -1).astype("<f4")
    b = P.tobytes() + UV.astype("<f4").tobytes() + T.astype("<u4").ravel().tobytes()
    n, m = len(P) * 12, len(P) * 8
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "LOW"}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]}],
         "materials": [{"name": mat}], "buffers": [{"byteLength": len(b)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": n}, {"buffer": 0, "byteOffset": n, "byteLength": m},
                         {"buffer": 0, "byteOffset": n + m, "byteLength": T.size * 4}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3", "min": P.min(0).tolist(), "max": P.max(0).tolist()},
                       {"bufferView": 1, "componentType": 5126, "count": len(P), "type": "VEC2"},
                       {"bufferView": 2, "componentType": 5125, "count": T.size, "type": "SCALAR"}]}
    j = json.dumps(g).encode(); j += b" " * (-len(j) % 4)
    Path(path).write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(j) + 8 + len(b)) + struct.pack("<II", len(j), 0x4E4F534A) + j
                           + struct.pack("<II", len(b), 0x004E4942) + b)


def png16(path, a):
    import zlib
    a = np.round(np.clip(a, 0, 1) * 65535).astype(">u2")
    if a.ndim == 2:
        a = a[..., None]
    h, w, c = a.shape
    raw = np.concatenate([np.zeros((h, 1), np.uint8), a.reshape(h, -1).view(np.uint8).reshape(h, -1)], 1).tobytes()
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 2 if c == 3 else 0, 0, 0, 0))
                           + ch(b"IDAT", zlib.compress(raw, 6)) + ch(b"IEND", b""))


def bake(name, F, boxes, mat, out, size=1024, cage=0.05, curv_m=0.010, ao_m=0.30):
    from handpaint.maps import id_colors
    from handpaint.project import Project
    t0 = time.time()
    V, T, UV, dens = boxes_to_low(boxes, size)
    root = Path(out) / f"{name}.hpp"
    import shutil
    shutil.rmtree(root, ignore_errors=True)
    p = Project.create(root, name, Path(name), size)
    write_glb(root / "mesh" / f"{name}.glb", V, T, UV, mat)
    n = np.cumsum([0] + [len(v) for v, _ in F.meshes])
    HV = np.concatenate([v + [0, 3.3e-5 * i, 0] for i, (v, _) in enumerate(F.meshes)])   # keeps touching pieces apart when the importer welds
    HT = np.concatenate([t + k for (_, t), k in zip(F.meshes, n)])
    write_glb(Path(out) / f"{name}_low.glb", V, T, UV, mat); write_glb(Path(out) / f"{name}_high.glb", HV, HT, np.zeros((len(HV), 2)), "M_High")
    print("high tris", len(HT))
    if "--mesh" in sys.argv:
        return
    # texel -> low position / normal
    P = np.zeros((size, size, 3)); N = np.zeros((size, size, 3)); ok = np.zeros((size, size), bool)
    for i in range(0, len(T), 2):
        q, uv = V[T[i][0]:T[i][0] + 4], UV[T[i][0]:T[i][0] + 4] * size
        x0, y0 = np.floor(uv.min(0)).astype(int); x1, y1 = np.ceil(uv.max(0)).astype(int)
        gx, gy = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
        E = np.stack([uv[1] - uv[0], uv[3] - uv[0]], -1)
        st = np.clip((np.stack([gx, gy], -1) - uv[0]) @ np.linalg.inv(E).T, 0, 1)
        P[y0:y1, x0:x1] = q[0] + st[..., :1] * (q[1] - q[0]) + st[..., 1:] * (q[3] - q[0])
        n = np.cross(q[1] - q[0], q[3] - q[0]); N[y0:y1, x0:x1] = n / np.linalg.norm(n); ok[y0:y1, x0:x1] = True
    X, D = P[ok], N[ok]
    r = X + D * cage; t = np.zeros(len(X)); hit = np.zeros(len(X), bool)
    for _ in range(160):
        d = F.at(r); hit |= d < F.h * 0.08
        st = np.where(hit, 0, np.maximum(d * 0.8, F.h * 0.1)); t += st; r = r - D * st[:, None]
        if (hit | (t > 2.4 * cage)).all():
            break
    miss = ~hit
    r[miss] = X[miss]
    sm = ndi.gaussian_filter(F.d, 1.0)
    gr = np.stack([F.at(r + e, sm) - F.at(r - e, sm) for e in np.eye(3) * F.h], -1)
    gr /= np.maximum(np.linalg.norm(gr, axis=1, keepdims=True), 1e-9)
    gr[miss] = D[miss]
    lap = ndi.gaussian_laplace(np.clip(F.d, -0.05, 0.05), curv_m / F.h) / F.h ** 2      # 2 x mean curvature at that scale
    cv = np.clip(0.5 + F.at(r, lap) * curv_m * 0.42, 0, 1)
    # AO: cones through the field, the way sdf ambient occlusion is done, over a hemisphere of directions
    rng = np.random.default_rng(1); K = 48
    g = (np.arange(K) + .5) / K; ph = np.arange(K) * 2.399963
    cz = np.sqrt(1 - g); L = np.stack([np.sqrt(g) * np.cos(ph), np.sqrt(g) * np.sin(ph), cz], -1)
    a = np.where(np.abs(gr[:, :1]) < .8, np.array([[1., 0, 0]]), np.array([[0, 1., 0]]))
    tx = np.cross(a, gr); tx /= np.linalg.norm(tx, axis=1, keepdims=True); ty = np.cross(gr, tx)
    ao = np.zeros(len(X))
    ds = np.geomspace(F.h * 1.5, ao_m, 9)
    for k in range(K):
        w = tx * L[k, 0] + ty * L[k, 1] + gr * L[k, 2]; vis = np.ones(len(X)); o = r + gr * F.h
        for s in ds:
            q = o + w * s; dd = F.at(q); dd = np.where(q[:, 2] < 0.0, np.minimum(dd, q[:, 2]), dd)
            vis = np.minimum(vis, np.clip(0.5 + dd / (0.28 * s), 0, 1))
        ao += vis
    ao /= K
    part = F.part[tuple(np.clip(np.round((r - gr * F.h * .5 - F.lo) / F.h).astype(int), 0, F.n - 1).T)]
    bmin, bs = V.min(0), np.ptp(V, 0)
    iy, ix = ndi.distance_transform_edt(~ok, return_distances=False, return_indices=True)
    near = ndi.binary_dilation(ok, iterations=8)
    def full(v, bg=0.0):
        a = np.zeros((size, size) + v.shape[1:]); a[ok] = v; a = a[iy, ix]; a[~near] = bg; return a
    b = root / "bakes" / "main"; b.mkdir(parents=True)
    sv8 = lambda f, a: Image.fromarray(np.round(np.clip(a, 0, 1) * 255).astype(np.uint8)).save(b / f)
    sv8("ao.png", full(ao)); png16(b / "curvature.png", np.repeat(full(cv, .5)[..., None], 3, -1))
    png16(b / "normal_os.png", full(gr * .5 + .5, .5)); png16(b / "position.png", full((r - bmin) / bs))
    sv8("id.png", full(np.repeat(id_colors(1), len(X), 0)))
    # relief = height of the high surface over the low face, metres, 0.5 = level with it
    rel = ((r - X) * D).sum(1)
    pal = np.random.default_rng(9).integers(30, 255, (F.np + 1, 3)); pal[-1] = 8; pal[:F.np, 0] = np.arange(F.np) % 251 + 4
    sv8("part.png", full(pal[part] / 255.))
    m = p.data["mesh"]
    m.update(triangles=len(T), faces=len(T), vertices=len(V), uv_layers=["UVMap"], materials=[mat], bbox_min=bmin.tolist(), bbox_max=V.max(0).tolist(),
             size=bs.tolist(), bbox_size=bs.tolist(), parts=["LOW"], highpoly_source="sdf")
    p.data["sets"] = [{"name": "main", "materials": [mat]}]
    p.data["bake"].update(bevel_radius=.01, ao_distance=ao_m, curv_distance=curv_m)
    p.save()
    print(name, "tris", len(T), "px/m", round(dens), "miss %.3f" % miss.mean(), "relief p2/p98 mm", np.round(np.percentile(rel, [2, 98]) * 1000, 1),
          "parts", F.np, "%.0fs" % (time.time() - t0), flush=True)


def corner_cuts(rng, half, n, depth):
    out = []
    for _ in range(n):
        s = rng.choice([-1, 1], 3) * np.array([1, 1, 1.0])
        w = rng.uniform(.25, 1, 3); w[rng.integers(3)] *= rng.choice([.0, 1])
        nrm = s * w; nrm /= np.linalg.norm(nrm)
        out.append((nrm, float(np.abs(nrm) @ half - rng.uniform(.4, 1) * depth)))
    return out


I = np.eye(3)


def wall():
    F = Field((-.72, -.24, -.03), (.72, .24, 1.24), .004); rng = np.random.default_rng(4)
    F.add((0, 0, .51), I, (.655, .148, .515), r=.004, part=False, rough=.004, seed=5)          # mortar core
    hs = [.24, .20, .22, .18, .20]; z = 0
    for c, h in enumerate(hs):
        x = -.67 - (rng.uniform(.10, .2) if c % 2 else 0)
        while x < .67 - .02:
            w = rng.uniform(.22, .40); x1 = min(x + w, .67)
            if .67 - x1 < .13: x1 = .67
            a = max(x, -.67)
            if x1 - a > .05:
                g = .011; half = np.array([(x1 - a) / 2 - g / 2, .17 + rng.uniform(-.008, .012), h / 2 - g / 2])
                R = rot("y", rng.uniform(-1.3, 1.3)) @ rot("z", rng.uniform(-1.2, 1.2))
                F.add(((a + x1) / 2, rng.uniform(-.004, .004), z + h / 2), R, half, r=.014, cuts=corner_cuts(rng, half, 5, .034), rough=.0045, seed=c * 31 + int(x * 100) % 97)
            x = x1
        z += h
    x = -.70
    while x < .69:
        w = rng.uniform(.38, .52); x1 = min(x + w, .70)
        if .70 - x1 < .2: x1 = .70
        half = np.array([(x1 - x) / 2 - .005, .205, .062]); R = rot("y", rng.uniform(-1, 1))
        F.add(((x + x1) / 2, 0, z + .062), R, half, r=.016, cuts=corner_cuts(rng, half, 5, .035), rough=.004, seed=int(x * 90) % 89 + 200)
        x = x1
    return F, [((0, 0, z / 2), I, np.array([.67, .172, z / 2]), {"-z", "+z"}), ((0, 0, z + .062), I, np.array([.70, .205, .062]), set())], "M_Wall"


def roof():
    """A lean-to panel, 6 rows of tongue tiles on a slope of 38 degrees."""
    S = rot("x", 38.0); F = Field((-.68, -.66, -.02), (.68, .66, 1.12), .004); rng = np.random.default_rng(8)
    o = np.array([0, 0, .52]); L = lambda u, v, w: o + S @ np.array([u, v, w])
    F.add(L(0, 0, -.035), S, (.60, .60, .03), r=.006, part=False)
    boxes = []; rows = 6; run = 1.18 / rows
    for r_ in range(rows):
        v0 = -.60 + r_ * run                      # lower edge of the row
        n = 7; wv = 1.2 / n; off = (r_ % 2) * wv / 2
        tilt = S @ rot("x", -5.0)                 # each row lifts at its lower edge
        for c in range(-1, n + 1):
            u = -.6 + (c + .5) * wv + off
            a, b = max(u - wv / 2, -.605), min(u + wv / 2, .605)
            if b - a < .03: continue
            half = np.array([(b - a) / 2 - .004, .145 + rng.uniform(-.004, .010), .0165])
            R = tilt @ rot("z", rng.uniform(-1.8, 1.8)) @ rot("y", rng.uniform(-1.5, 1.5))
            cuts = [((sx * .8, -1, 0), .8 / 1.28 * half[0] + half[1] / 1.28 - .030) for sx in (-1, 1)] + corner_cuts(rng, half, 1, .014)
            wd = (b - a)
            def bend(q, wd=wd):                   # shallow barrel across the tile
                q = q.copy(); q[..., 2] += .55 * q[..., 0] ** 2 / wd - .010; return q
            F.add(L((a + b) / 2, v0 + .128, .012 + .010), R, half, r=.009, cuts=cuts, rough=.0022, seed=r_ * 17 + c, bend=bend, scale=.05)
        boxes.append((L(0, v0 + .128 - .02, .016), tilt, np.array([.605, .128, .020]), {"-z", "+y"} if r_ < rows - 1 else {"-z"}))
    F.add(L(0, .62, .03), S, (.64, .055, .05), r=.03, rough=.004, seed=3, cuts=[])
    boxes.append((L(0, .62, .03), S, np.array([.64, .055, .05]), {"-z"}))
    return F, boxes, "M_Roof"


def wood():
    """A plank panel: seven upright boards, two cross boards and a brace."""
    F = Field((-.66, -.13, -.03), (.66, .13, 1.16), .0035); rng = np.random.default_rng(12); boxes = []
    x = -.60; ws = np.array([.17, .15, .19, .165, .18, .16, .185]); ws *= 1.2 / ws.sum()
    for i, w in enumerate(ws):
        h = 1.02 + rng.uniform(-.05, .06); half = np.array([w / 2 - .0045, .026, h / 2]); c = (x + w / 2, rng.uniform(-.004, .004), h / 2)
        R = rot("y", rng.uniform(-.5, .5))
        cut = [((rng.choice([-1, 1]) * .5, 0, 1), h / 2 * .894 + .447 * half[0] - rng.uniform(.012, .04))] + corner_cuts(rng, half, 2, .015)
        F.add(c, R, half, r=.009, cuts=cut, rough=.0022, seed=i + 3, scale=.12)
        boxes.append((c, I, half + [.0005, .001, 0], {"-z"})); x += w
    for j, (z, tl) in enumerate(((.22, .6), (.80, -.8))):
        half = np.array([.625, .020, .062]); R = rot("y", tl)
        F.add((0, -.047, z), R, half, r=.010, cuts=corner_cuts(rng, half, 4, .022), rough=.002, seed=20 + j, scale=.12); boxes.append(((0, -.047, z), R, half, {"+y"}))
    half = np.array([.60, .018, .055]); R = rot("y", -27.0)
    F.add((0, -.083, .51), R, half, r=.010, cuts=corner_cuts(rng, half, 3, .02), rough=.002, seed=33, scale=.12); boxes.append(((0, -.083, .51), R, half, {"+y"}))
    return F, boxes, "M_Wood"


if __name__ == "__main__":
    out = sys.argv[1]
    for n in [a for a in sys.argv[2:] if a[0] != "-"] or ["wall", "roof", "wood"]:
        F, bx, mat = globals()[n]()
        bake(n, F, bx, mat, out, cage={"wall": .04, "roof": .05, "wood": .02}[n])
