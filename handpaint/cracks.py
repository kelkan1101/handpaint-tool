"""The `crack_lines` layer: cracks kept as lines on the model, drawn with crack brushes.

A line: {"id": "c1", "points": [[x,y,z], ...] metres, first point = where the crack opens, "brush": name,
"width": metres (left out = the brush's width times the layer's size_scale), "strength": 0..1, "seed": n}. The brush (brushes/cracks.json, plus the
project's own brushes/cracks.json) says how width and darkness run along the line, how the line kinks and which
branches grow from it. The colour comes from the layers below, a darker core and a thin lighter lip, so one brush
fits every stone colour, and width_scale / layer opacity thin or fade all cracks at once.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .project import HPError

LINE_FIELDS = {"id", "points", "brush", "width", "strength", "seed"}
BRUSH_FIELDS = {"label", "width", "profile", "fade", "kink", "step", "branches"}
MAX_POINTS = 2000
# how strongly all cracks show: layer opacity and width_scale ("nhat" is what the user picked for 27 terrain blocks)
LEVELS = {"vua": {"opacity": 1.0, "width_scale": 1.0}, "nhat": {"opacity": 0.7, "width_scale": 0.5}}


def brushes(project_root=None) -> dict:
    out = {}
    files = [Path(__file__).resolve().parent.parent / "brushes" / "cracks.json"]
    if project_root:
        files.append(Path(project_root) / "brushes" / "cracks.json")
    for f in files:
        if not f.is_file():
            continue
        try:
            found = json.loads(f.read_text(encoding="utf-8")).get("brushes", {})
        except json.JSONDecodeError as e:
            raise HPError("bad_json", f"{f.name}: {e}") from None
        for name, b in found.items():
            b = {**{"label": name, "width": 0.02, "profile": [[0, 0.3], [0.1, 1], [1, 0.1]], "fade": 0.6, "kink": 0.15,
                    "step": 0.09, "branches": [0, 0, 0]}, **out.get(name, {}), **b}
            try:
                x = [float(p[0]) for p in b["profile"]]
                ok = (set(b) <= BRUSH_FIELDS and len(x) >= 2 and x == sorted(x) and x[0] == 0 and x[-1] == 1
                      and all(float(p[1]) >= 0 for p in b["profile"]) and 0 < float(b["width"]) <= 1
                      and 0.001 <= float(b["step"]) <= 10 and 0 <= float(b["fade"]) <= 1 and 0 <= float(b["kink"]) <= 1
                      and len(b["branches"]) == 3 and 0 <= int(b["branches"][0]) <= 6)
            except (TypeError, ValueError, IndexError, KeyError):
                ok = False
            if not ok:
                raise HPError("bad_brush", f"crack brush '{name}' in {f} is not valid", fields=sorted(BRUSH_FIELDS))
            out[name] = b
    return out


def validate(p, project_root=None):
    known = brushes(project_root)
    if not isinstance(p.get("lines"), list):
        raise HPError("bad_line", "crack_lines lines must be a list")
    ids = set()
    for i, l in enumerate(p["lines"]):
        if not isinstance(l, dict) or set(l) - LINE_FIELDS:
            raise HPError("bad_line", f"crack line {i} must be an object with fields {sorted(LINE_FIELDS)}")
        if l.get("brush", "nut_chinh") not in known:
            raise HPError("unknown_brush", f"no crack brush '{l.get('brush')}'", known=list(known))
        try:
            q = np.asarray(l.get("points"), float)
            ok = q.ndim == 2 and q.shape[1] == 3 and 2 <= len(q) <= MAX_POINTS and np.isfinite(q).all() and _len(q) > 1e-4
        except (TypeError, ValueError):
            ok = False
        if not ok:
            raise HPError("bad_line", f"crack line {i}: points must be 2 to {MAX_POINTS} [x, y, z] in metres")
        try:
            if l.get("width") is not None and not 0.0005 <= float(l["width"]) <= 1:
                raise ValueError
            if not 0 <= float(l.get("strength", 1)) <= 1:
                raise ValueError
            int(l.get("seed", 1))
        except (TypeError, ValueError):
            raise HPError("bad_line", f"crack line {i}: width is 0.0005 to 1 m, strength 0 to 1, seed a whole number") from None
        if l.get("id") in ids and l.get("id"):
            raise HPError("bad_line", f"two crack lines have the id '{l['id']}'")
        ids.add(l.get("id"))
    for k, lo, hi in (("width_scale", 0.05, 20), ("dark", 0, 1), ("lip", 0, 1), ("lip_side", -1, 1), ("wobble", 0, 2), ("size_scale", 0.001, 100)):
        if not lo <= float(p[k]) <= hi:
            raise HPError("bad_value", f"crack_lines {k} must be between {lo} and {hi}")
    if p.get("tint"):
        from .stack import parse_hex
        parse_hex(p["tint"])


def new_ids(lines, have):
    """Give each new line an id that no line of the layer has."""
    used = {l.get("id") for l in have}
    n = 1
    for l in lines:
        if not l.get("id") or l["id"] in used:
            while f"c{n}" in used:
                n += 1
            l["id"] = f"c{n}"
        used.add(l["id"])
    return lines


def _resample(pts, step):
    pts = np.asarray(pts, float)
    ln = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    n = max(2, int(round(ln[-1] / step)) + 1)
    t = np.linspace(0, ln[-1], n)
    return np.stack([np.interp(t, ln, pts[:, k]) for k in range(3)], 1), ln[-1]


def build(line, b, tree, SP, SN, wobble=1.0, k_size=1.0):
    """One stored line -> [(points, width per point, darkness per point)], branches included."""
    rng = np.random.default_rng(int(line.get("seed", 1)))
    w0 = float(line.get("width") or b["width"] * k_size)
    b = dict(b, step=b["step"] * k_size)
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
        fine, _ = _resample(p, 0.0025 * k_size)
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
        q = _walk(p[at], d, L * bl, max(L * bl / 5, 0.004 * k_size), tree, SP, SN)
        if len(q) < 3:
            continue
        q, _ = kinked(q)
        add(np.vstack([p[at], q[1:]]), w0 * bw * np.interp(at / len(p), *zip(*b["profile"])) * 1.2, k * 0.8)
    return out


def _walk(p, d, length, step, tree, SP, SN):
    """A path on the surface from p towards d, step by step, stopping where the face turns away sharply."""
    out, n = [p], SN[tree.query(p)[1]]
    for _ in range(max(1, int(round(length / step)))):
        d = d - n * (d @ n)
        d = d / max(np.linalg.norm(d), 1e-9)
        j = tree.query(out[-1] + d * step)[1]
        if SN[j] @ n < 0.7 or np.linalg.norm(SP[j] - out[-1]) < 0.4 * step:
            break
        out.append(SP[j])
        n = SN[j]
    return np.array(out)


def _smooth(p, sigma):
    from scipy.ndimage import gaussian_filter1d
    if len(p) < 5:
        return p
    q = gaussian_filter1d(p, sigma, axis=0, mode="nearest")
    q[0], q[-1] = p[0], p[-1]
    return q


def _len(p):
    return float(np.linalg.norm(np.diff(np.asarray(p, float), axis=0), axis=1).sum())


def fields(p, g):
    """Where the cracks are: core and lip coverage 0..1 at the pixels they touch."""
    from scipy.spatial import cKDTree
    from .noise import fbm3
    from .generators import _texel
    known = brushes(g.p.root)
    P, N, _ = g.surface()
    v = g.valid
    SP, SN = P[v], N[v]
    tree = cKDTree(SP)
    px = _texel(g)
    core, lip = np.zeros(len(SP), np.float32), np.zeros(len(SP), np.float32)
    ws, ks = float(p["width_scale"]), float(p.get("size_scale") or 1.0)
    for line in p["lines"]:
        for pts, w, dk in build(line, known[line.get("brush", "nut_chinh")], tree, SP, SN, float(p["wobble"]) * 2, ks):
            r = float(w.max()) * ws * 2.5 + 4 * px
            idx = np.unique(np.concatenate([np.asarray(i, int) for i in tree.query_ball_point(pts, r)]))
            Q = SP[idx]
            # a crack belongs to the surface it runs on: skip texels of a wall facing elsewhere that is only close by
            d, j = cKDTree(pts).query(Q)
            n_line = SN[tree.query(pts)[1]]
            ok = ((SN[idx] * n_line[j]).sum(1) > 0.25)
            wv = w[j] * ws * (0.75 + 0.5 * fbm3(Q, 0.12 * ks, 2, 9))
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
    lip = np.clip(lip - core, 0, 1)
    on = (core > 0) | (lip > 0)
    return {"where": np.flatnonzero(v.ravel())[on].astype(np.int32), "core": core[on], "lip": lip[on]}


def layer(p, get_gctx, project, set_name, bakes, below):
    """(rgb, alpha) of a crack_lines layer."""
    from .border import kept
    from .stack import parse_hex
    validate(p, project.root)
    H, W = below.shape[:2]
    out, al = below.copy().reshape(-1, 3), np.zeros(H * W, np.float32)
    if p["lines"]:
        known = brushes(project.root)
        key = [{k: p[k] for k in ("lines", "width_scale", "wobble", "lip_side", "size_scale")},
               {b: known[b] for b in sorted({l.get("brush", "nut_chinh") for l in p["lines"]})}]
        F = kept(project, set_name, bakes.dir, "crack", key, lambda: fields(p, get_gctx()))
        i, C, K = F["where"], F["core"][:, None], F["lip"][:, None]
        c = out[i]
        dark = c * (1 - float(p["dark"]))
        if p.get("tint"):
            dark = 0.6 * dark + 0.4 * np.array(parse_hex(p["tint"]), np.float32) * (1 - float(p["dark"]) * 0.5)
        light = np.clip(c * (1 + 0.55 * float(p["lip"])) + 0.03 * float(p["lip"]), 0, 1)
        c = c * (1 - K) + light * K
        out[i] = c * (1 - C) + dark * C
        al[i] = 1.0
    return out.reshape(H, W, 3).astype(np.float32), al.reshape(H, W)
