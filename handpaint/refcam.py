"""The camera of a reference picture, solved from point pairs (a pixel on the picture, the same spot on the model).

Kept in the project as cameras/<name>.json next to a copy of the picture. It works like a built-in preview camera:
screen strokes, cracks, inspect and preview can name it, with pixels measured on the picture itself.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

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
    if A.ndim != 2 or A.shape[1] != 5 or not np.isfinite(A).all():
        raise HPError("bad_pairs", "each pair is [px, py, x, y, z]: a pixel on the picture and a point in metres")
    if len(A) < 6:
        raise HPError("few_points", "a reference camera needs at least 6 point pairs (8 or more is better)")
    uv, X = A[:, :2], A[:, 2:]
    if np.linalg.svd(X - X.mean(0), compute_uv=False)[2] < 1e-3 * np.ptp(X, axis=0).max():
        raise HPError("flat_points", "all points lie on one flat face; add some at another depth")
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
    return {"matrix": matrix(R, f, eye, q[4], q[5], size).tolist(), "res": int(size), "eye": eye.tolist(), "rot": R.tolist(), "f": float(f), "centre": [float(q[4]), float(q[5])],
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


def _dir(project):
    return project.root / "cameras"


def check_name(name, builtin=()):
    if not re.fullmatch(r"[a-z0-9_]{1,40}", name or ""):
        raise HPError("bad_name", "camera names use a-z, 0-9 and _ (up to 40)")
    if name in builtin:
        raise HPError("bad_name", f"'{name}' is a built-in camera; pick another name")


def save(project, name, cam, image: Path | None = None):
    d = _dir(project)
    d.mkdir(exist_ok=True)
    if image is not None:
        dst = d / f"{name}{image.suffix.lower()}"
        if image.resolve() != dst.resolve():
            for old in d.glob(f"{name}.*"):
                if old.suffix != ".json":
                    old.unlink()
            shutil.copyfile(image, dst)
        cam["image"] = f"cameras/{dst.name}"
    f = d / f"{name}.json"
    f.write_text(json.dumps(cam, indent=1), encoding="utf-8")
    return f


def load(project, name):
    f = _dir(project) / f"{name}.json"
    if not re.fullmatch(r"[a-z0-9_]{1,40}", name or "") or not f.is_file():
        return None
    return json.loads(f.read_text(encoding="utf-8"))


def load_all(project) -> dict:
    return {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted(_dir(project).glob("*.json"))}


def remove(project, name):
    if load(project, name) is None:
        raise HPError("unknown_camera", f"no saved camera '{name}'", known=list(load_all(project)))
    for f in _dir(project).glob(f"{name}.*"):
        f.unlink()
