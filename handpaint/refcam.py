"""TRIAL (not on main): the camera of a reference picture, solved from point pairs, saved in the project as
cameras/<name>.json in the same form as the built-in preview cameras, so screen strokes can name it."""
from __future__ import annotations

import json

import numpy as np

from .project import HPError


def _project(q, X):
    yaw, pit, roll, lf, cx, cy, tx, ty, tz, ld = q
    e = np.array([np.cos(pit) * np.sin(yaw), -np.cos(pit) * np.cos(yaw), np.sin(pit)])
    x = np.cross([0, 0, 1.0], e)
    x /= np.linalg.norm(x)
    y = np.cross(e, x)
    c, s = np.cos(roll), np.sin(roll)
    R = np.stack([c * x + s * y, -s * x + c * y, e])
    t = np.array([tx, ty, tz])
    p = (X - t) @ R.T
    d = np.exp(ld) - p[:, 2]
    f = np.exp(lf)
    return np.c_[cx + f * p[:, 0] / d, cy - f * p[:, 1] / d], R, f, t + e * np.exp(ld)


def solve(pairs, size):
    """pairs: [[px, py, x, y, z], ...] (at least 6). size: picture width = height in pixels (padded square)."""
    from scipy.optimize import least_squares
    A = np.asarray(pairs, float)
    if len(A) < 6:
        raise HPError("few_points", "a reference camera needs at least 6 point pairs (8 or more is better)")
    uv, X = A[:, :2], A[:, 2:]
    mid, rad = X.mean(0), np.linalg.norm(X - X.mean(0), axis=1).max()
    span = np.linalg.norm(uv - uv.mean(0), axis=1).max()
    best = None
    for yaw in np.radians(np.arange(-180, 180, 30)):
        for pit in np.radians([12, 38, 65]):
            d0 = 6 * rad
            q0 = np.array([yaw, pit, 0, np.log(span / rad * d0), *uv.mean(0), *mid, np.log(d0)])
            fun = lambda q: np.r_[(_project(q, X)[0] - uv).ravel(), (q[6:9] - mid) / rad * 50,  # noqa: E731
                                  q[2] * 40, (q[9] - q0[9]) * 1.0]
            r = least_squares(fun, q0, loss="soft_l1", f_scale=2, max_nfev=60)
            if best is None or r.cost < best[0]:
                best = (r.cost, r.x)
    q = best[1]
    S, R, f, eye = _project(q, X)
    err = np.linalg.norm(S - uv, axis=1)
    return {"matrix": matrix(R, f, eye, q[4], q[5], size).tolist(), "res": int(size), "eye": eye.tolist(),
            "error_px": err.round(2).tolist(), "mean_error_px": round(float(err.mean()), 2)}


def matrix(R, f, eye, cx, cy, size):
    """4x4 so that picking.project_points gives the same pixels."""
    s = 2 / size
    V = np.eye(4)
    V[:3, :3], V[:3, 3] = R, -R @ eye
    n, fa = 0.01, 1000.0
    M = np.zeros((4, 4))
    M[0, 0], M[0, 2] = f * s, 1 - cx * s
    M[1, 1], M[1, 2] = f * s, cy * s - 1
    M[2, 2], M[2, 3] = -(fa + n) / (fa - n), -2 * fa * n / (fa - n)
    M[3, 2] = -1
    return M @ V


def save(project, name, cam):
    f = project.root / "cameras" / f"{name}.json"
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(cam, indent=1), encoding="utf-8")
    return f


def load(project, name):
    f = project.root / "cameras" / f"{name}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
