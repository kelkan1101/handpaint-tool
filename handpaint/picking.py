"""Screen picking: a pixel on a preview picture -> a point on the mesh, with no extra render.

Uses the camera matrices that blender_ops.camera_matrices returns (cached in
cache/cameras_<res>.json) and the baked position map: every texel is projected to the
screen and a z-buffer keeps the nearest one per pixel.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .project import HPError


def _names(project):
    from .refcam import load_all
    return list(load_all(project))


def camera_info(project, cameras, res: int, log=None) -> dict:
    """Matrices per camera, from the cache or from Blender once."""
    from .refcam import load as _saved
    own = {c: _saved(project, c) for c in cameras}
    own = {c: v for c, v in own.items() if v}
    if own:  # cameras solved from a reference picture; another res scales the pixels
        rest = [c for c in cameras if c not in own]
        return {**{c: dict(v, res=res) for c, v in own.items()}, **(camera_info(project, rest, res, log) if rest else {})}
    f = project.root / "cache" / f"cameras_{res}.json"
    have = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    missing = [c for c in cameras if c not in have]
    if missing:
        from . import blender_ops
        try:
            have.update(blender_ops.camera_matrices(project.mesh_path, missing, res))
        except ValueError as e:
            raise HPError("unknown_camera", str(e), known=list(blender_ops.CAMERAS) + _names(project)) from None
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(have, indent=1), encoding="utf-8")
    return {c: have[c] for c in cameras}


def project_points(P: np.ndarray, cam: dict):
    """World points (N,3) -> screen x, y (pixels, origin top left), depth (smaller = nearer)."""
    M = np.array(cam["matrix"], np.float64)
    h = np.concatenate([P.astype(np.float64), np.ones((len(P), 1))], 1) @ M.T
    w = h[:, 3:4]
    ndc = h[:, :3] / w
    res = cam["res"]
    sx = (ndc[:, 0] + 1) * 0.5 * res
    sy = (1 - ndc[:, 1]) * 0.5 * res
    return sx, sy, ndc[:, 2], w[:, 0]


def px_per_metre(cam: dict, w: float = 1.0) -> float:
    M = np.array(cam["matrix"], np.float64)
    return float(np.linalg.norm(M[0, :3]) * cam["res"] / 2 / max(w, 1e-6))


class ScreenMap:
    """For one camera: which texel is seen at each screen pixel."""

    def __init__(self, P_m: np.ndarray, valid: np.ndarray, cam: dict):
        self.cam = cam
        self.res = res = cam["res"]
        ys, xs = np.nonzero(valid)
        sx, sy, z, w = project_points(P_m[ys, xs], cam)
        ix, iy = np.floor(sx).astype(np.int64), np.floor(sy).astype(np.int64)
        ok = (ix >= 0) & (ix < res) & (iy >= 0) & (iy < res)
        pix = iy[ok] * res + ix[ok]
        order = np.lexsort((z[ok], pix))
        pix_s = pix[order]
        first = np.ones(len(pix_s), bool)
        first[1:] = pix_s[1:] != pix_s[:-1]
        sel = order[first]
        self.tex = np.full(res * res, -1, np.int64)
        tex_index = (ys[ok] * valid.shape[1] + xs[ok])
        self.tex[pix_s[first]] = tex_index[sel]
        self.w = np.zeros(res * res, np.float64)
        self.w[pix_s[first]] = w[ok][sel]
        self.size = valid.shape[1]

    def lookup(self, x: float, y: float, search: int = 4):
        """Texel (row, col) seen at screen pixel x, y, or None. Looks a few pixels around holes."""
        res = self.res
        cx, cy = int(np.floor(x)), int(np.floor(y))
        best = None
        for r in range(search + 1):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if max(abs(dx), abs(dy)) != r:
                        continue
                    px, py = cx + dx, cy + dy
                    if 0 <= px < res and 0 <= py < res:
                        t = self.tex[py * res + px]
                        if t >= 0:
                            d = dx * dx + dy * dy
                            if best is None or d < best[0]:
                                best = (d, t, self.w[py * res + px])
            if best is not None:
                break
        if best is None:
            return None
        t = int(best[1])
        return divmod(t, self.size), best[2]


def ray_points(project, materials, cam: dict, pixels, step_px=3.0):
    """Screen line -> pieces of line on the mesh, by exact rays (no leaks through narrow gaps, unlike the texel
    map). The line is followed every `step_px` and cut where it jumps to a surface further away.
    Returns (pieces [(n,3) metres], samples that missed the mesh)."""
    from .meshio import read_glb
    me = read_glb(project.mesh_path, materials)
    V, T = np.asarray(me["V"], float), me["tris"]
    A, E1, E2 = V[T[:, 0]], V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]
    diag = float(np.linalg.norm(V.max(0) - V.min(0)))
    px = [np.asarray(pixels[0], float)]
    for a, b in zip(np.asarray(pixels, float), np.asarray(pixels, float)[1:]):
        n = max(1, int(np.ceil(np.linalg.norm(b - a) / step_px)))
        px += [a + (b - a) * k / n for k in range(1, n + 1)]
    inv, res = np.linalg.inv(np.array(cam["matrix"], float)), cam["res"]
    pieces, cur, missed = [], [], 0
    for x, y in px:
        nx, ny = 2 * x / res - 1, 1 - 2 * y / res
        ends = np.array([[nx, ny, -1, 1], [nx, ny, 1, 1]]) @ inv.T
        o, f = ends[:, :3] / ends[:, 3:]
        d = f - o
        h = np.cross(d, E2)
        det = (E1 * h).sum(1)
        ok = np.abs(det) > 1e-14
        k = 1 / np.where(ok, det, 1)
        s = o - A
        u = (s * h).sum(1) * k
        q = np.cross(s, E1)
        v, t = (q @ d) * k, (E2 * q).sum(1) * k
        t = t[ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 0)]
        if not len(t):
            missed += 1
            continue
        p = o + d * t.min()
        if cur and np.linalg.norm(p - cur[-1]) > 0.06 * diag:
            pieces.append(cur)
            cur = []
        cur.append(p)
    pieces.append(cur)
    return [np.round(np.array(c), 5) for c in pieces if len(c) > 1], missed


def thin(points, off):
    """Drop points that lie within `off` of the line through the ones kept (Douglas-Peucker)."""
    P = np.asarray(points, float)
    keep = np.zeros(len(P), bool)
    keep[[0, -1]] = True
    todo = [(0, len(P) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        ab = P[b] - P[a]
        t = np.clip(((P[a + 1:b] - P[a]) @ ab) / max(ab @ ab, 1e-18), 0, 1)
        d = np.linalg.norm(P[a + 1:b] - P[a] - t[:, None] * ab, axis=1)
        i = int(d.argmax())
        if d[i] > off:
            m = a + 1 + i
            keep[m] = True
            todo += [(a, m), (m, b)]
    return P[keep]
