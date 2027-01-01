"""Hand strokes: brushes on a `paint` layer, and carving (cutting alpha) on any layer.

A stroke is a dict, stored in a paint layer's params.strokes (or a layer's "carve" list), applied in order:
  {"space": "pos",  "points": [[x, y, z], ...], "radius": 0.04}      metres, object space, Z up
  {"space": "uv",   "points": [[u, v], ...],    "radius": 0.01}      UV units (0..1)
  {"space": "screen", "camera": "iso_game", "res": 512,
   "points": [[x, y], ...], "radius": 6}                              pixels on a preview picture
 plus
  "color": "#rrggbb"  or  "role": "light" (palette role of the material under the stroke)
  "opacity": 0..1 (default 1), "hardness": 0..1 (default 0.6), "erase": false,
  "jitter": 0..1 edge breakup (default 0.3)
 brush fields (a stroke with "tip" or "brush" is stamped as dabs along the line):
  "brush": preset name from brushes/presets.json (its values fill fields the stroke leaves out)
  "tip": alpha picture name (brushes/tips/<name>.png, white = paint), "spacing": 0.02..2 (dab
  step as a share of the brush width, default 0.25), "flow": 0..1 (each dab, default 1),
  "angle": degrees, "angle_jitter": 0..1, "size_jitter": 0..1, "scatter": 0..1,
  "follow": true (turn the tip with the stroke), "seed": int
  "tips": [names]: each dab takes one of these by lot, so a row of dabs does not repeat (a stroke's own "tip" wins over a
  preset's "tips"); "flip": true mirrors about half of the dabs left to right
  "lay": "wrap" (default, the tip bends with the surface) or "flat" (the picture lies whole on the face under the dab's centre:
  it runs on over a bevel without a break, ends where the surface turns away more than 65 degrees, and stands upright on a wall)
 carve strokes (layer "carve" list): "erase": true cuts the layer's alpha, "restore": true puts it back.

Screen strokes are turned into pos strokes when they are added (hp paint), so a stored
stroke never depends on a camera.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .project import HPError
from .stack import ROLES, parse_hex

SPACES = ("pos", "uv", "screen")
ROOT = Path(__file__).resolve().parent.parent
BRUSH_DIR = ROOT / "brushes"
STROKE_FIELDS = {"space", "points", "radius", "color", "role", "opacity", "hardness", "erase", "restore",
                 "jitter", "camera", "res", "note", "brush", "tip", "spacing", "flow", "angle",
                 "angle_jitter", "size_jitter", "scatter", "follow", "seed", "pressure", "mirror", "tips", "flip", "lay"}
BRUSH_FIELDS = ("tip", "hardness", "spacing", "flow", "opacity", "angle", "angle_jitter", "size_jitter",
                "scatter", "follow", "jitter", "tips", "flip", "lay")
MAX_DABS = 4000
MIRRORS = ("x", "y", "z")
LAYS = ("wrap", "flat")


# ------------------------------------------------------------------ brushes and tips
def tip_dirs(project_root=None):
    out = []
    if project_root is not None:
        out.append(Path(project_root) / "brushes" / "tips")
    out.append(BRUSH_DIR / "tips")
    try:  # the asset library's alphas work as brush tips too (a tip of the same name above wins)
        from .assets import alpha_dirs
        out.extend(reversed(alpha_dirs()))
    except Exception:  # noqa: BLE001
        pass
    return out


def tip_names(project_root=None):
    names = set()
    for d in tip_dirs(project_root):
        if d.is_dir():
            names.update(f.stem for f in d.glob("*.png"))
    return sorted(names)


def tip_path(name, project_root=None):
    for d in tip_dirs(project_root):
        f = d / f"{name}.png"
        if f.is_file():
            return f
    return None


@lru_cache(maxsize=64)
def _load_tip(path_str, mtime):
    from PIL import Image

    im = Image.open(path_str)
    if im.mode in ("RGBA", "LA"):
        a = np.asarray(im.convert("RGBA"), np.float32)[..., 3] / 255.0
        if a.min() > 0.99:  # opaque picture: use its brightness
            a = np.asarray(im.convert("L"), np.float32) / 255.0
    else:
        a = np.asarray(im.convert("L"), np.float32) / 255.0
    return a


def load_tip(name, project_root=None):
    f = tip_path(name, project_root)
    if f is None:
        raise HPError("unknown_tip", f"no brush tip '{name}'", known=tip_names(project_root))
    return _load_tip(str(f), f.stat().st_mtime)


def presets(project_root=None):
    out = {}
    for f in [BRUSH_DIR / "presets.json"] + ([Path(project_root) / "brushes" / "presets.json"] if project_root else []):
        if f.is_file():
            try:
                out.update(json.loads(f.read_text(encoding="utf-8")).get("brushes", {}))
            except json.JSONDecodeError as e:
                raise HPError("bad_json", f"{f.name}: {e}")
    return out


def resolve_brush(s: dict, project_root=None) -> dict:
    """The stroke with its preset's values filled in (stroke fields win)."""
    if not s.get("brush"):
        return s
    pre = presets(project_root).get(s["brush"])
    if pre is None:
        raise HPError("unknown_brush", f"no brush preset '{s['brush']}'", known=sorted(presets(project_root)))
    out = {k: v for k, v in pre.items() if k in BRUSH_FIELDS}
    if s.get("tip"):                                      # the stroke names one picture: only that one
        out.pop("tips", None)
    out.update(s)
    return out


# ------------------------------------------------------------------ validation
def validate_stroke(s: dict, carve=False, project_root=None):
    if not isinstance(s, dict):
        raise HPError("bad_stroke", "each stroke must be an object")
    unknown = set(s) - STROKE_FIELDS
    if unknown:
        raise HPError("bad_stroke", f"unknown stroke field(s) {sorted(unknown)}", known=sorted(STROKE_FIELDS))
    sp = s.get("space", "pos")
    if sp not in SPACES:
        raise HPError("bad_stroke", f"unknown stroke space '{sp}'", known=list(SPACES))
    pts = s.get("points")
    dim = {"pos": 3, "uv": 2, "screen": 2}[sp]
    if not isinstance(pts, list) or not pts or any(not isinstance(p, (list, tuple)) or len(p) != dim for p in pts):
        raise HPError("bad_stroke", f"a '{sp}' stroke needs points as a list of [{', '.join('xyz'[:dim]) if sp != 'uv' else 'u, v'}]")
    if not float(s.get("radius", 0)) > 0:
        raise HPError("bad_stroke", "radius must be above 0")
    if carve:
        if bool(s.get("erase")) == bool(s.get("restore")):
            raise HPError("bad_stroke", "a carve stroke needs erase: true (cut) or restore: true (put back)")
    elif s.get("restore"):
        raise HPError("bad_stroke", "restore is only for carve strokes; on a paint layer use erase")
    elif s.get("erase"):
        pass
    elif s.get("color"):
        parse_hex(s["color"])
    elif s.get("role"):
        if s["role"] not in ROLES:
            raise HPError("unknown_role", f"unknown palette role '{s['role']}'", known=ROLES)
    else:
        raise HPError("bad_stroke", "a stroke needs color, role or erase")
    for k in ("opacity", "hardness", "jitter", "flow", "angle_jitter", "size_jitter", "scatter"):
        if k in s and not 0 <= float(s[k]) <= 1:
            raise HPError("bad_value", f"stroke {k} must be between 0 and 1")
    if "spacing" in s and not 0.02 <= float(s["spacing"]) <= 2:
        raise HPError("bad_value", "stroke spacing must be between 0.02 and 2")
    if "pressure" in s:
        pr = s["pressure"]
        if not isinstance(pr, list) or len(pr) != len(pts) or any(not 0 <= float(v) <= 1 for v in pr):
            raise HPError("bad_value", "stroke pressure must be a list of numbers 0..1, one per point")
    if s.get("mirror"):
        if s["mirror"] not in MIRRORS:
            raise HPError("bad_value", f"unknown mirror axis '{s['mirror']}'", known=list(MIRRORS))
        if sp != "pos":
            raise HPError("bad_stroke", "mirror works only on 'pos' strokes")
    if s.get("brush"):
        resolve_brush(s, project_root)
    if s.get("lay", "wrap") not in LAYS:
        raise HPError("bad_value", f"unknown stroke lay '{s['lay']}'", known=list(LAYS))
    if "tips" in s:
        if not isinstance(s["tips"], list) or not s["tips"] or not all(isinstance(t, str) for t in s["tips"]):
            raise HPError("bad_value", "stroke tips must be a list of tip names")
        for t in s["tips"]:
            if tip_path(t, project_root) is None:
                raise HPError("unknown_tip", f"no brush tip '{t}'", known=tip_names(project_root))
    if s.get("tip") and tip_path(s["tip"], project_root) is None:
        raise HPError("unknown_tip", f"no brush tip '{s['tip']}'", known=tip_names(project_root))


# ------------------------------------------------------------------ capsule strokes (no tip)
def _seg_dist(Q: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    ab = b - a
    L = float(ab @ ab)
    if L < 1e-12:
        return np.linalg.norm(Q - a, axis=-1)
    t = np.clip(((Q - a) @ ab) / L, 0, 1)
    return np.linalg.norm(Q - (a + t[:, None] * ab), axis=-1)


def _uv_box(pts_px, rp, size):
    lo = np.floor(pts_px.min(0) - rp - 2).astype(int).clip(0, size - 1)
    hi = np.ceil(pts_px.max(0) + rp + 2).astype(int).clip(0, size - 1)
    yy, xx = np.mgrid[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1]
    return lo, hi, yy, xx


def _capsule_alpha(s, P_m, valid, size, noise):
    r = float(s["radius"])
    hard = float(s.get("hardness", 0.6))
    a = np.zeros((size, size), np.float32)
    if s.get("space", "pos") == "uv":
        pts = np.array(s["points"], np.float64) * size
        pts[:, 1] = size - pts[:, 1]
        rp = r * size
        lo, hi, yy, xx = _uv_box(pts, rp, size)
        Q = np.stack([xx + 0.5, yy + 0.5], -1).reshape(-1, 2)
        d = np.full(len(Q), np.inf)
        for i in range(max(1, len(pts) - 1)):
            d = np.minimum(d, _seg_dist(Q, pts[i], pts[min(i + 1, len(pts) - 1)]))
        d = (d / rp).reshape(yy.shape)
        sub = 1 - np.clip((d - hard) / max(1 - hard, 1e-3), 0, 1)
        a[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1] = sub * (d <= 1)
        a *= valid
    else:
        pts = np.array(s["points"], np.float64)
        lo, hi = pts.min(0) - r, pts.max(0) + r
        box = valid & np.all((P_m >= lo) & (P_m <= hi), axis=-1)
        ys, xs = np.nonzero(box)
        if len(ys):
            Q = P_m[ys, xs].astype(np.float64)
            d = np.full(len(Q), np.inf)
            for i in range(max(1, len(pts) - 1)):
                d = np.minimum(d, _seg_dist(Q, pts[i], pts[min(i + 1, len(pts) - 1)]))
            d = d / r
            if noise is not None and s.get("jitter", 0.3) > 0:
                d = d + (noise[ys, xs] - 0.5) * 2 * float(s.get("jitter", 0.3)) * 0.35
            v = 1 - np.clip((d - hard) / max(1 - hard, 1e-3), 0, 1)
            a[ys, xs] = v * (d <= 1)
    return a


# ------------------------------------------------------------------ stamped strokes (tip)
def _dabs(pts, step, rng, closed=False):
    """Centres and unit tangents every `step` along the polyline."""
    pts = np.asarray(pts, np.float64)
    if len(pts) == 1:
        return pts.copy(), None, np.zeros(1)
    seg = np.diff(pts, axis=0)
    ln = np.linalg.norm(seg, axis=1)
    total = float(ln.sum())
    if total < 1e-12:
        return pts[:1].copy(), None, np.zeros(1)
    n = int(min(MAX_DABS, max(1, np.floor(total / step) + 1)))
    ts = np.linspace(0, total, n) if n > 1 else np.array([0.0])
    cum = np.concatenate([[0], np.cumsum(ln)])
    idx = np.clip(np.searchsorted(cum, ts, side="right") - 1, 0, len(seg) - 1)
    f = (ts - cum[idx]) / np.maximum(ln[idx], 1e-12)
    c = pts[idx] + seg[idx] * f[:, None]
    tan = seg[idx] / np.maximum(ln[idx], 1e-12)[:, None]
    return c, tan, idx + f


def _sample_tip(tip, u, v):
    """Bilinear sample of a tip at u, v in -1..1 (outside = 0)."""
    h, w = tip.shape
    x = (u + 1) * 0.5 * (w - 1)
    y = (1 - (v + 1) * 0.5) * (h - 1)
    inside = (x >= 0) & (x <= w - 1) & (y >= 0) & (y <= h - 1)
    x = np.clip(x, 0, w - 1); y = np.clip(y, 0, h - 1)
    x0 = np.floor(x).astype(int); y0 = np.floor(y).astype(int)
    x1 = np.minimum(x0 + 1, w - 1); y1 = np.minimum(y0 + 1, h - 1)
    fx = x - x0; fy = y - y0
    val = (tip[y0, x0] * (1 - fx) * (1 - fy) + tip[y0, x1] * fx * (1 - fy)
           + tip[y1, x0] * (1 - fx) * fy + tip[y1, x1] * fx * fy)
    return val * inside


def _stamp_alpha(s, P_m, N, valid, size, project_root):
    tips = [load_tip(t, project_root) for t in (s.get("tips") or [s.get("tip") or "round"])]
    r = float(s["radius"])
    hard = float(s.get("hardness", 0.6))
    flow = float(s.get("flow", 1.0))
    spacing = float(s.get("spacing", 0.25))
    ang0 = np.radians(float(s.get("angle", 0.0)))
    aj, sj, sc = float(s.get("angle_jitter", 0)), float(s.get("size_jitter", 0)), float(s.get("scatter", 0))
    follow = bool(s.get("follow", False))
    rng = np.random.default_rng(int(s.get("seed", 7)))
    keep = np.ones((size, size), np.float32)  # product of (1 - dab)
    uvsp = s.get("space", "pos") == "uv"
    if uvsp:
        pts = np.array(s["points"], np.float64) * size
        pts[:, 1] = size - pts[:, 1]
        rr = r * size
    else:
        pts = np.array(s["points"], np.float64)
        rr = r
    centres, tans, at = _dabs(pts, max(spacing * 2 * rr, 1e-6), rng)
    nd = len(centres)
    if s.get("pressure"):  # pen pressure: per-point 0..1, interpolated along the stroke, scales flow
        pr = np.asarray(s["pressure"], np.float64)
        press = np.interp(at, np.arange(len(pr)), pr)
    else:
        press = np.ones(nd)
    sizes = rr * (1 - sj * 0.6 * rng.random(nd))
    angs = ang0 + aj * np.pi * (rng.random(nd) * 2 - 1)
    offs = (rng.random(nd) * 2 - 1) * sc * rr
    lot = np.random.default_rng([int(s.get("seed", 7)), 41])      # its own lot: strokes without tips or flip stay as they were
    which = lot.integers(0, len(tips), nd)
    for i in range(1, nd):                                # never the same picture twice in a row
        if len(tips) > 1 and which[i] == which[i - 1]:
            which[i] = (which[i] + 1) % len(tips)
    side = np.where(lot.random(nd) < 0.5, -1.0, 1.0) if s.get("flip") else np.ones(nd)
    # pixels the whole stroke can touch
    pad = rr * (1 + sc) * 1.5
    if uvsp:
        lo, hi, yy, xx = _uv_box(pts, pad, size)
        ys, xs = yy.ravel(), xx.ravel()
        Q = np.stack([xs + 0.5, ys + 0.5], -1).astype(np.float64)
        ok = valid[ys, xs]
        ys, xs, Q = ys[ok], xs[ok], Q[ok]
    else:
        lo, hi = pts.min(0) - pad, pts.max(0) + pad
        box = valid & np.all((P_m >= lo) & (P_m <= hi), axis=-1)
        ys, xs = np.nonzero(box)
        Q = P_m[ys, xs].astype(np.float64)
        Nq = N[ys, xs].astype(np.float64)
    if not len(ys):
        return np.zeros((size, size), np.float32)
    kq = np.ones(len(ys), np.float64)
    flat = s.get("lay") == "flat" and not uvsp
    for i in range(nd):
        c = centres[i]
        t = tans[i] if tans is not None else None
        rad = sizes[i]
        if uvsp:
            tt = t if (t is not None and follow) else np.array([1.0, 0.0])
            nn = np.array([-tt[1], tt[0]])
            cc = c + nn * offs[i]
            d = Q - cc
            near = np.abs(d).max(1) <= rad * 1.5
            if not near.any():
                continue
            dn = d[near]
            u = dn @ tt / rad
            v = -(dn @ nn) / rad  # image y is down
        else:
            near = np.abs(Q - c).max(1) <= rad * 1.5
            if not near.any():
                continue
            qn, n = Q[near], Nq[near]
            if flat:                                      # one frame for the whole dab, from the surface round its centre
                d2 = ((qn - c) ** 2).sum(1)
                mid = n[d2 <= max((0.25 * rad) ** 2, d2.min() * 1.0001)].mean(0)
                mid /= max(np.linalg.norm(mid), 1e-9)
                away = n @ mid < 0.42
                n = np.broadcast_to(mid, n.shape)
            ref = t if (t is not None and follow) else np.where(np.abs(n[:, 2:3]) < 0.9, [[0, 0, 1.0]], [[1.0, 0, 0]])
            if flat and not (t is not None and follow):   # upright on a wall, its foot down; seen from above on a top
                ref = np.array([-mid[1], mid[0], 0.0]) if abs(mid[2]) < 0.9 else np.array([1.0, 0, 0])
            ref = np.broadcast_to(ref, qn.shape)
            ua = ref - (ref * n).sum(1, keepdims=True) * n
            ua /= np.maximum(np.linalg.norm(ua, axis=1, keepdims=True), 1e-9)
            va = np.cross(n, ua)
            d = qn - c - va * offs[i]
            u = (d * ua).sum(1) / rad
            v = (d * va).sum(1) / rad
            depth = np.abs((d * n).sum(1)) / rad
            u = np.where(depth < 0.75, u, 9.0)
            if flat:
                u = np.where(away, 9.0, u)
        ca, sa = np.cos(angs[i]), np.sin(angs[i])
        ur, vr = u * ca + v * sa, -u * sa + v * ca
        val = _sample_tip(tips[which[i]], ur * side[i], vr)
        dist = np.sqrt(ur * ur + vr * vr)
        if hard < 0.999:  # hardness 1 keeps the tip's own shape (square corners)
            val = val * (1 - np.clip((dist - hard) / max(1 - hard, 1e-3), 0, 1))
        kq[near] *= 1 - np.clip(val * flow * press[i], 0, 1)
    keep[ys, xs] = kq
    return (1 - keep).astype(np.float32)


def stroke_alpha(s: dict, P_m: np.ndarray, valid: np.ndarray, size: int, noise=None, N=None,
                 project_root=None) -> np.ndarray:
    """Coverage 0..1 of one stroke on the texture."""
    s = resolve_brush(s, project_root)
    if s.get("mirror") and s.get("space", "pos") == "pos":
        ax = MIRRORS.index(s["mirror"])
        vals = P_m[valid]
        mid = (float(vals[:, ax].min()) + float(vals[:, ax].max())) / 2 if len(vals) else 0.0
        m = dict(s); m.pop("mirror")
        pts = np.array(s["points"], np.float64)
        pts[:, ax] = 2 * mid - pts[:, ax]
        m2 = dict(m, points=pts.tolist())
        a1 = stroke_alpha(m, P_m, valid, size, noise, N, project_root)
        a2 = stroke_alpha(m2, P_m, valid, size, noise, N, project_root)
        return 1 - (1 - a1) * (1 - a2)
    if (s.get("tip") or s.get("tips")) and (N is not None or s.get("space") == "uv"):
        a = _stamp_alpha(s, P_m, N, valid, size, project_root)
    else:
        a = _capsule_alpha(s, P_m, valid, size, noise)
    return a * float(s.get("opacity", 1.0))


def paint_layer(params: dict, P_m, valid, size, role_fn, noise=None, N=None, project_root=None):
    """(rgb, alpha) of a paint layer."""
    rgb = np.zeros((size, size, 3), np.float32)
    alpha = np.zeros((size, size), np.float32)
    for s in params.get("strokes", []):
        a = stroke_alpha(s, P_m, valid, size, noise, N, project_root)
        if s.get("erase"):
            alpha *= 1 - a
            continue
        c = np.array(parse_hex(s["color"]), np.float32) if s.get("color") else role_fn(s["role"])
        new_alpha = alpha + a * (1 - alpha)
        w = np.where(new_alpha > 1e-6, a / np.maximum(new_alpha, 1e-6), 0)[..., None]
        rgb = rgb * (1 - w) + c * w
        alpha = new_alpha
    return rgb, alpha


def carve_alpha(strokes, P_m, valid, size, noise=None, N=None, project_root=None):
    """0..1 multiplier for a layer's alpha: erase strokes cut it, restore strokes put it back."""
    keep = np.ones((size, size), np.float32)
    for s in strokes or []:
        a = stroke_alpha(s, P_m, valid, size, noise, N, project_root)
        if s.get("restore"):
            keep = keep + a * (1 - keep)
        else:
            keep = keep * (1 - a)
    return keep
