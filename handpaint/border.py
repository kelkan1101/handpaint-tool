"""The `material_blend` layer: a soft border between two materials.

It mixes the colours the layers below already have on the two sides, by the real distance over the model, and is
worked out again on every evaluate: change the moss colour and the border follows. Nothing is saved as a picture.
Which pixels lie near the border, how far they are and which pixels they borrow colour from depend only on the mesh
and the bakes, so that part is kept in cache/ and colour edits stay quick.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np

from .project import HPError

# sizes in metres are for a block about 5.7 m corner to corner (terrain block M07); a new layer scales them to its model
REF_DIAGONAL = 5.731
STYLES = ("brush", "fade", "steps")
NEIGHBOURS = 5
_KEPT: dict = {}


def _ss(x, e0, e1):
    t = np.clip((x - e0) / np.maximum(np.asarray(e1) - e0, 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


def _unit(n):
    return (n - n.mean()) / max(float(n.std()), 1e-4) if len(n) else n


def validate(p, materials):
    a, b = p.get("a"), p.get("b")
    if len(materials) < 2:
        raise HPError("one_material", "material_blend needs a set with two materials or more; this set has one")
    for k, v in (("a", a), ("b", b)):
        if v not in materials:
            raise HPError("unknown_material", f"material_blend {k}='{v}' is not a material of this set", known=materials)
    if a == b:
        raise HPError("bad_value", "material_blend a and b must be two different materials")
    if p.get("style") not in STYLES:
        raise HPError("bad_value", f"material_blend style must be one of {', '.join(STYLES)}", known=list(STYLES))
    for k, lo, hi in (("width_a", 0, 5), ("width_b", 0, 5), ("meet", 0, 1), ("strength", 0, 1), ("ragged", 0, 1),
                      ("spots", 0, 1), ("scale", 0.01, 10), ("size_scale", 0.001, 100), ("soft_px", 0, 40), ("steps", 1, 6)):
        if not lo <= float(p[k]) <= hi:
            raise HPError("bad_value", f"material_blend {k} must be between {lo} and {hi}")


def model_scale(project) -> float:
    m = project.data["mesh"]
    size = m.get("bbox_size") or m.get("size")
    d = float(np.linalg.norm(size)) if size else 0.0
    return min(100.0, max(0.001, float(f"{d / REF_DIAGONAL:.3g}"))) if d > 0 else 1.0


def auto_materials(p, materials):
    """a / b left empty: the first two materials, the one named like a plant or dirt cover as b."""
    if p.get("a") and p.get("b") or len(materials) < 2:
        return p
    cover = ("moss", "grass", "reu", "co_", "leaf", "snow", "dirt", "sand", "tuyet", "dat_")
    free = [m for m in materials if m not in (p.get("a"), p.get("b"))]
    if not p.get("b"):
        p["b"] = next((m for m in free if any(c in m.lower() for c in cover)), free[-1])
        free.remove(p["b"])
    if not p.get("a"):
        p["a"] = free[0]
    return p


# ------------------------------------------------------------------ distances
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


def surface_distance(Q, V, tris, reach):
    """Distance from points Q to a triangle mesh (exact to the triangles near each point); inf where over reach."""
    from scipy.spatial import cKDTree
    A, B, C = V[tris[:, 0]], V[tris[:, 1]], V[tris[:, 2]]
    side = np.maximum(np.linalg.norm(B - A, axis=1), np.linalg.norm(C - A, axis=1))
    step = max(reach * 0.2, float(side.max()) / 60)
    n = np.clip(np.ceil(side / step), 1, 60).astype(int)
    pts, own = [], []
    for m in np.unique(n):                      # sample every triangle on a grid finer than `step`
        i = np.where(n == m)[0]
        u, v = np.meshgrid(np.linspace(0, 1, m + 1), np.linspace(0, 1, m + 1))
        s = u + v <= 1 + 1e-9
        u, v = u[s][None, :, None], v[s][None, :, None]
        pts.append((A[i, None] + u * (B[i] - A[i])[:, None] + v * (C[i] - A[i])[:, None]).reshape(-1, 3))
        own.append(np.repeat(i, u.shape[1]))
    own = np.concatenate(own)
    tree = cKDTree(np.concatenate(pts))
    out = np.full(len(Q), np.inf)
    near = np.isfinite(tree.query(Q, distance_upper_bound=reach + step, workers=-1)[0])
    if near.any():
        q = Q[near]
        j = tree.query(q, k=min(6, len(own)), workers=-1)[1].reshape(len(q), -1)
        best = np.full(len(q), np.inf)
        for col in range(j.shape[1]):
            f = own[j[:, col]]
            best = np.minimum(best, _pt_tri(q, A[f], B[f], C[f]))
        out[near] = best
    out[out > reach] = np.inf
    return out


def _side(P, N, m, other, V, tris_other, reach):
    """Pixels of m within reach of the other material: where, how far, and which other pixels lie nearest."""
    from scipy.spatial import cKDTree
    where = np.flatnonzero(m)
    Q = P.reshape(-1, 3)[where]
    d = surface_distance(Q, V, tris_other, reach)
    keep = np.isfinite(d)
    where, Q, d = where[keep], Q[keep], d[keep]
    src = np.flatnonzero(other)
    k = min(NEIGHBOURS, len(src))
    dn, i = (cKDTree(P.reshape(-1, 3)[src]).query(Q, k=k, workers=-1) if len(Q)
             else (np.zeros((0, k)), np.zeros((0, k), int)))
    dn, i = dn.reshape(len(Q), -1), np.asarray(i).reshape(len(Q), -1)
    w = 1 / (dn + 0.01 * reach + 1e-6) ** 2
    return {"where": where.astype(np.int32), "d": d.astype(np.float32), "P": Q.astype(np.float32),
            "N": N.reshape(-1, 3)[where].astype(np.float16), "src": src[i].astype(np.int32),
            "w": (w / np.maximum(w.sum(1, keepdims=True), 1e-12)).astype(np.float16)}


def geometry_stamp(project, set_name, bakes_dir):
    """Changes when the mesh or a bake the geometry comes from changes."""
    files = [project.mesh_path] + [bakes_dir / f"{n}.png" for n in ("position", "normal_os", "id")]
    return [[f.name, f.stat().st_mtime_ns, f.stat().st_size] for f in files] + [set_name]


def kept(project, set_name, bakes_dir, what: str, key, make):
    """Arrays that depend on geometry only: from memory, else cache/<set>/<what>_<hash>.npz, else made now."""
    tag = hashlib.sha1(json.dumps([geometry_stamp(project, set_name, bakes_dir), key, 4], sort_keys=True,
                                  default=str).encode()).hexdigest()[:16]
    mem = (str(project.root), what, tag)
    if mem in _KEPT:
        return _KEPT[mem]
    f = project.root / "cache" / set_name / f"{what}_{tag}.npz"
    out = None
    if f.is_file():
        try:
            with np.load(f, allow_pickle=False) as z:
                out = {k: z[k] for k in z.files}
        except Exception:  # noqa: BLE001  (a half-written or damaged cache file is just made again)
            out = None
    if out is None:
        out = make()
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp.npz")
            np.savez(tmp, **out)
            tmp.replace(f)
            old = sorted(f.parent.glob(f"{what}_*.npz"), key=lambda x: x.stat().st_mtime_ns)
            for x in old[:-4]:                  # a few versions stay, so undo is quick too
                x.unlink(missing_ok=True)
        except OSError:
            pass                                # a read-only project still evaluates
    if len(_KEPT) > 8:
        _KEPT.clear()
    _KEPT[mem] = out
    return out


def border(gctx, a, b, reach_a, reach_b):
    P, N, _ = gctx.surface()
    me = gctx.mesh
    ma, mb = gctx.mask(a), gctx.mask(b)
    tris = lambda m: me["tris"][me["mat"] == gctx.materials.index(m)]  # noqa: E731
    if not ma.any() or not mb.any() or not len(tris(a)) or not len(tris(b)):
        raise HPError("no_faces", f"material '{a if not ma.any() else b}' has no pixels on this set")
    out = {}
    for tag, m, o, other, reach in (("a", ma, mb, b, reach_a), ("b", mb, ma, a, reach_b)):
        if reach > 0:
            out.update({f"{tag}_{k}": v for k, v in _side(P, N, m, o, me["V"], tris(other), reach).items()})
    return out


# ------------------------------------------------------------------ the layer
def _soft_at(below, mask, px, src):
    """The other side's colour without its fine grain, read at the pixels src (n, k)."""
    from scipy import ndimage as ndi
    flat = src.ravel()
    if px <= 0:
        return below.reshape(-1, 3)[flat].reshape(src.shape + (3,))
    ys, xs = np.unravel_index(flat, mask.shape)
    r = int(4 * px) + 2
    y0, y1, x0, x1 = max(ys.min() - r, 0), ys.max() + r, max(xs.min() - r, 0), xs.max() + r
    m = mask[y0:y1, x0:x1].astype(np.float32)
    w = np.maximum(ndi.gaussian_filter(m, px, truncate=3), 1e-4)
    out = np.stack([(ndi.gaussian_filter(below[y0:y1, x0:x1, k] * m, px, truncate=3) / w)[ys - y0, xs - x0]
                    for k in range(3)], -1)
    return out.reshape(src.shape + (3,))


def layer(p, get_gctx, project, set_name, bakes, materials, below):
    """(rgb, alpha) of a material_blend layer."""
    from .noise import fbm3
    from .weathering import _alpha_image, triplanar
    validate(p, materials)
    k, seed, rag = float(p["size_scale"]), int(p["seed"]), float(p["ragged"])
    wa, wb = float(p["width_a"]) * k, float(p["width_b"]) * k
    ra, rb = (4 * wa if p["spots"] > 0 else 2 * wa), 2 * wb
    G = kept(project, set_name, bakes.dir, "border", [p["a"], p["b"], round(ra, 5), round(rb, 5), NEIGHBOURS],
             lambda: border(get_gctx(), p["a"], p["b"], ra, rb))
    H, W = below.shape[:2]
    rgb, al = below.copy(), np.zeros(H * W, np.float32)
    valid = bakes.raw("id")[..., :3].sum(-1) > 0.02
    mid = bakes.material_index()
    side = {"a": valid & (mid == materials.index(p["a"])), "b": valid & (mid == materials.index(p["b"]))}
    flat = rgb.reshape(-1, 3)
    # right at the contact both sides show the same mix, `meet` parts b, so no cut is left between them
    for tag, other, width, top in (("a", "b", wa, float(p["meet"])), ("b", "a", wb, 1 - float(p["meet"]))):
        if width <= 0 or f"{tag}_where" not in G or not len(G[f"{tag}_where"]):
            continue
        where, d, Q, N = (G[f"{tag}_{x}"] for x in ("where", "d", "P", "N"))
        N = N.astype(np.float32)
        flat[where] = (_soft_at(below, side[other], float(p["soft_px"]), G[f"{tag}_src"]) * G[f"{tag}_w"][..., None]).sum(1)
        if p["style"] == "fade":
            a = (1 - _ss(d, 0.0, width)) * top
        else:
            n = _unit(fbm3(Q, float(p["scale"]) * k * (1 if tag == "a" else 0.43), 3, seed + (0 if tag == "a" else 3)))
            w = np.clip(width * (1 + 0.8 * rag * n), 0.3 * width, 1.9 * width)
            a = 1 - _ss(d, 0.0, w)
            if tag == "a" and rag > 0:
                t = _unit(triplanar(_alpha_image("hp01_mask_moss"), Q, N, 0.9 * k))
                a = np.clip(a + 0.9 * rag * np.clip(t, -1.2, 1.2) * a * (1 - a), 0, 1)
            if p["style"] == "steps":
                q = max(1, int(p["steps"]))
                f = np.floor(a * q)
                a = np.clip((f + _ss(a * q - f, 0.42, 0.58)) / q, 0, 1)
            a = a * top
            if tag == "a" and p["spots"] > 0:
                s = _unit(fbm3(Q, 0.42 * k, 3, seed + 26))
                s = _ss(s, 1.45, 2.1) * (1 - _ss(d, 1.3 * width, 3.7 * width)) * float(p["spots"])
                a = np.maximum(a, s)
        al[where] = a * float(p["strength"])
    return flat.reshape(H, W, 3).astype(np.float32), al.reshape(H, W)
