"""Line art (ink) and regions, in UV space.

Two sources of ink:
  * edge strokes from the mesh (hard edges, material borders, open edges), stored
    as vectors in sets/<set>/lineart.json and drawn on every UV side of the edge;
  * pattern lines (stone courses, flagstones) computed per pixel from the baked
    position and normal, so they run on across UV seams.

Regions are the areas the ink encloses: one region per pattern cell (a stone)
on materials with a pattern, otherwise one region per face group (faces joined
across soft edges). Region ids are stable while the mesh and pattern settings
stay the same, so per-region colour overrides survive a rebuild.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np

from .project import HPError, now

LINEART_VERSION = 1
PATTERN_TYPES = {
    "none": {},
    # coursed stone blocks: rows of bricks with jittered joints
    "ashlar": {"row_h": 0.22, "brick_len": 0.42, "jitter": 0.35, "row_jitter": 0.0, "seed": 1,
               "caps": "flagstone", "warp": 0.025},
    # irregular paving stones (jittered Voronoi)
    "flagstone": {"cell": 0.3, "jitter": 0.85, "seed": 1, "sides": "ashlar", "warp": 0.08},
    # long boards on every face (wood); row_h is the board width, brick_len the board length
    "planks": {"row_h": 0.14, "brick_len": 1.1, "jitter": 0.6, "seed": 1, "warp": 0.0},
    # overlapping roof tiles or shingles in half-offset rows, on every face
    "shingles": {"row_h": 0.13, "brick_len": 0.2, "jitter": 0.08, "seed": 1, "warp": 0.01, "round": 0.45},
    # brick courses in half-offset rows, on every face
    "bricks": {"row_h": 0.09, "brick_len": 0.24, "jitter": 0.06, "seed": 1, "warp": 0.008},
    # square metal or wooden panels on a straight grid
    "panels": {"row_h": 0.45, "brick_len": 0.45, "jitter": 0.0, "seed": 1, "warp": 0.0},
    # small irregular clumps (leaves, grass tufts, pebbles), on every face
    "clumps": {"cell": 0.12, "jitter": 0.95, "seed": 1, "warp": 0.15},
    # round paving: rings of stones around a centre point (cx, cy in metres), one round stone
    # in the middle of radius r0; row_h is the ring width, brick_len the stone length along a ring;
    # "radii": [r1, r2, ...] sets each ring's outer edge instead (to match steps in the mesh)
    "rings": {"r0": 0.5, "row_h": 0.3, "brick_len": 0.4, "jitter": 0.3, "cx": 0.0, "cy": 0.0, "radii": None,
              "seed": 1, "warp": 0.02},
}
# how each pattern is drawn: (cell function, fixed settings). Ashlar-like rows take "stagger":
# None places each row at random, a number offsets every other row by that fraction of a brick.
PATTERN_KIND = {
    "ashlar": ("ashlar", {}),
    "flagstone": ("flagstone", {}),
    "planks": ("ashlar", {"caps": "same", "stagger": None}),
    "shingles": ("shingles", {"stagger": 0.5}),
    "bricks": ("ashlar", {"caps": "same", "stagger": 0.5}),
    "panels": ("ashlar", {"caps": "same", "stagger": 0.0}),
    "clumps": ("flagstone", {"sides": "flagstone"}),
    "rings": ("rings", {}),
}
DEFAULT_PATTERN = {"floor": "flagstone", "ground": "flagstone", "tile": "flagstone",
                   "wall": "ashlar", "stone": "ashlar", "brick": "ashlar"}


# ------------------------------------------------------------------ files
class LineArt:
    def __init__(self, project, set_name):
        self.p = project
        self.set = set_name
        self.path = project.root / "sets" / set_name / "lineart.json"
        self.regions_path = project.root / "sets" / set_name / "regions.json"
        self.fg_path = project.root / "cache" / set_name / "facegroup.npy"
        self.data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else None
        self.regions = (json.loads(self.regions_path.read_text(encoding="utf-8")) if self.regions_path.exists()
                        else None)

    def ensure(self):
        if self.data is None:
            raise HPError("no_lineart", f"set '{self.set}' has no line art yet; run hp lineart generate")

    def materials(self):
        for s in self.p.data["sets"]:
            if s["name"] == self.set:
                return s["materials"] or ["default"]
        return ["default"]

    def _write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    def save(self):
        self._write(self.path, self.data)

    def save_regions(self):
        self._write(self.regions_path, self.regions)

    def overrides(self) -> dict:
        """Per-region overrides keyed by the region ids of the current pattern. region_map sets
        self.resolved after following each override's anchor point; before that, the stored ones."""
        r = getattr(self, "resolved", None)
        return r if r is not None else (self.regions or {}).get("overrides", {})

    def generate(self, extracted: dict):
        """Store strokes from blender_ops.extract_lineart, keeping earlier per-stroke edits."""
        old = {s["id"]: s for s in (self.data or {}).get("strokes", [])}
        strokes = []
        for s in extracted["strokes"]:
            prev = old.get(s["id"], {})
            s["enabled"] = prev.get("enabled", True)
            s["width"] = prev.get("width", 1.0)
            strokes.append(s)
        self.data = {"schema_version": LINEART_VERSION, "generated": now(),
                     "angle_deg": extracted["angle_deg"], "strokes": strokes,
                     "groups": extracted["groups"],
                     "bbox_min": extracted["bbox_min"], "bbox_size": extracted["bbox_size"],
                     "hand": (self.data or {}).get("hand", [])}
        self.save()
        self.fg_path.parent.mkdir(parents=True, exist_ok=True)
        np.save(self.fg_path, extracted["facegroup"])
        if self.regions is None:
            pats = {}
            for m in self.materials():
                key = next((k for k in DEFAULT_PATTERN if k in m.lower()), None)
                t = DEFAULT_PATTERN.get(key, "none")
                pats[m] = {"type": t, **PATTERN_TYPES[t]}
            self.regions = {"schema_version": 1, "patterns": pats, "overrides": {}}
            self.save_regions()

    def _rebuild_facegroup(self):
        """The face-group map lives in cache/, which a copy or a zip may leave out.
        It depends only on the mesh and the crease angle, so rebuild it in place;
        the strokes and every edit in lineart.json stay as they are."""
        if self.data is None:
            raise HPError("no_lineart", "face groups missing; run hp lineart generate")
        size = self.p.data["bakes"].get(self.set, {}).get("size", self.p.data["texture_size"])
        try:
            from . import blender_ops
            ex = blender_ops.extract_lineart(self.p.mesh_path, size, self.data.get("angle_deg", 30.0))
        except HPError:
            raise
        except Exception as e:  # bpy missing or mesh unreadable
            raise HPError("no_lineart", f"face groups missing and could not be rebuilt ({e}); run hp lineart generate")
        self.fg_path.parent.mkdir(parents=True, exist_ok=True)
        np.save(self.fg_path, ex["facegroup"])

    def facegroup(self):
        if not self.fg_path.exists():
            self._rebuild_facegroup()
        fg = np.load(self.fg_path)
        # pixels exactly on a triangle seam can miss the raster; fill those one-pixel gaps
        for _ in range(2):
            hole = fg < 0
            l, r = np.roll(fg, 1, 1), np.roll(fg, -1, 1)
            u, d = np.roll(fg, 1, 0), np.roll(fg, -1, 0)
            fill_h = hole & (l >= 0) & (r >= 0)
            fill_v = hole & (u >= 0) & (d >= 0) & ~fill_h
            fg = np.where(fill_h, l, np.where(fill_v, u, fg))
        return fg

    def set_pattern(self, material, ptype, params):
        if self.regions is None:
            raise HPError("no_lineart", "run hp lineart generate first")
        if material not in self.regions["patterns"]:
            raise HPError("unknown_material", f"no material '{material}'",
                          known=list(self.regions["patterns"]))
        if ptype not in PATTERN_TYPES:
            raise HPError("unknown_pattern", f"unknown pattern '{ptype}'", known=list(PATTERN_TYPES))
        cur = self.regions["patterns"][material]
        new = {"type": ptype, **PATTERN_TYPES[ptype]}
        if cur.get("type") == ptype:
            new.update({k: v for k, v in cur.items() if k in new})
        bad = [k for k in (params or {}) if k not in new]
        if bad:
            raise HPError("unknown_param", f"{ptype} has no parameter(s) {bad}", known=list(new))
        new.update(params or {})
        self.regions["patterns"][material] = new
        self.save_regions()
        return new


# ------------------------------------------------------------------ hashing / noise
def _hash(*arrs, seed=0):
    """Integer hash of int arrays -> uint32."""
    h = np.uint32(2166136261 ^ (seed * 16777619 & 0xFFFFFFFF))
    h = np.full(np.broadcast(*arrs).shape, h, np.uint32) if arrs else h
    for a in arrs:
        a = np.asarray(a).astype(np.int64).astype(np.uint32)
        h = (h ^ a) * np.uint32(16777619)
        h ^= h >> np.uint32(13)
        h *= np.uint32(0x5bd1e995)
        h ^= h >> np.uint32(15)
    return h


def _rand01(*arrs, seed=0):
    return (_hash(*arrs, seed=seed) & np.uint32(0xFFFFFF)).astype(np.float32) / float(0xFFFFFF)


# ------------------------------------------------------------------ pattern field
def plane_coords(n, pos):
    """Dominant-axis projection. Returns axis (0 x, 1 y, 2 z) and (s, t) in metres,
    with t vertical on walls so stone courses stay level."""
    ax = np.abs(n).argmax(-1)
    x, y, z = pos[..., 0], pos[..., 1], pos[..., 2]
    s = np.where(ax == 0, y, x)
    t = np.where(ax == 2, y, z)
    return ax, s, t


def _ashlar(s, t, p, seed):
    h, L, jit = p["row_h"], p["brick_len"], min(p["jitter"], 0.45)
    row = np.floor(t / h).astype(np.int64)
    stagger = p.get("stagger", None)
    if stagger is None:
        u = s + _rand01(row, seed=seed) * L
    else:
        u = s + (row % 2) * float(stagger) * L
    k0 = np.floor(u / L).astype(np.int64)
    jb = lambda k: (k * L + (_rand01(row, k, seed=seed + 7) - 0.5) * jit * L)
    left0, right0 = jb(k0), jb(k0 + 1)
    k = np.where(u < left0, k0 - 1, np.where(u >= right0, k0 + 1, k0))
    left, right = jb(k), jb(k + 1)
    d = np.minimum.reduce([t - row * h, (row + 1) * h - t, u - left, right - u])
    return _hash(row, k, seed=seed).astype(np.int64), np.maximum(d, 0)


def _shingles(s, t, p, seed):
    """Roof tiles in half-offset rows. Each tile's lower edge is a curve that hangs over the row
    below, so rows read as overlapping tiles rather than bricks. t runs up the slope."""
    h, L, jit = p["row_h"], p["brick_len"], min(p["jitter"], 0.45)
    bulge = float(p.get("round", 0.45)) * h

    def tile(row, u):
        k = np.floor(u / L).astype(np.int64)
        x = u / L - k                                   # 0..1 across the tile
        return k, x

    def bottom(row):
        u = s + (row % 2) * 0.5 * L
        k, x = tile(row, u)
        sag = bulge * (1.0 - (2.0 * x - 1.0) ** 2) ** 0.6
        sag = sag * (1.0 + (_rand01(row, k, seed=seed + 7) - 0.5) * jit * 2)
        return row * h - sag, k, x

    r0 = np.floor(t / h).astype(np.int64)
    b_next, _, _ = bottom(r0 + 1)
    row = np.where(t >= b_next, r0 + 1, r0)
    b, k, x = bottom(row)
    b_up, _, _ = bottom(row + 1)
    d = np.minimum.reduce([t - b, b_up - t, x * L, (1 - x) * L])
    return _hash(row, k, seed=seed).astype(np.int64), np.maximum(d, 0)


def _rings(s, t, p, seed):
    """Stones laid in rings around (cx, cy) on level faces. Every ring holds a whole number of
    stones, so the joints close up all the way round; each ring starts at its own angle."""
    r0, h, L = float(p["r0"]), float(p["row_h"]), float(p["brick_len"])
    jit = min(float(p.get("jitter", 0.3)), 0.45)
    x, y = s - float(p.get("cx", 0.0)), t - float(p.get("cy", 0.0))
    r = np.hypot(x, y)
    th = np.arctan2(y, x) + np.pi                               # 0..2pi
    radii = p.get("radii")                      # optional ring edges beyond r0, in metres
    if radii:
        edges = np.array([r0] + sorted(float(v) for v in radii), np.float64)
        row = np.searchsorted(edges, r, side="right").astype(np.int64) - 1
        last = len(edges) - 1
        beyond = row >= last                    # past the last edge: keep going at row_h
        extra = np.floor((r - edges[-1]) / h).astype(np.int64)
        row = np.where(beyond, last + extra, row)
        inner = np.where(beyond, edges[-1] + extra * h, edges[np.clip(row, 0, last)])
        outer = np.where(beyond, inner + h, edges[np.clip(row + 1, 0, last)])
    else:
        row = np.where(r < r0, -1, np.floor((r - r0) / h)).astype(np.int64)
        inner = r0 + row * h
        outer = inner + h
    rm = 0.5 * (inner + outer)
    n = np.maximum(3, np.round(2 * np.pi * np.maximum(rm, 1e-3) / L)).astype(np.int64)
    a = th / (2 * np.pi) * n + _rand01(row, seed=seed) * n
    k0 = np.floor(a).astype(np.int64)
    jb = lambda k: k + (_rand01(row, np.mod(k, n), seed=seed + 7) - 0.5) * jit
    left0, right0 = jb(k0), jb(k0 + 1)
    k = np.where(a < left0, k0 - 1, np.where(a >= right0, k0 + 1, k0))
    left, right = jb(k), jb(k + 1)
    arc = 2 * np.pi * rm / n
    d_arc = np.minimum(a - left, right - a) * arc
    d_rad = np.minimum(r - inner, outer - r)
    d = np.minimum(d_arc, d_rad)
    centre = row < 0
    d = np.where(centre, r0 - r, d)
    cid = np.where(centre, _hash(row, row, seed=seed), _hash(row, np.mod(k, n), seed=seed))
    return cid.astype(np.int64), np.maximum(d, 0)


def slope_coords(n, pos):
    """(s, t) on the face's own plane with t running straight up the slope (walls: straight up)."""
    up = np.array([0.0, 0.0, 1.0], np.float32)
    ndz = n[..., 2:3]
    us = up - n * ndz
    ln = np.linalg.norm(us, axis=-1, keepdims=True)
    flat = ln[..., 0] < 0.15                              # almost level: rows run along y
    us = np.where(ln > 1e-6, us / np.maximum(ln, 1e-6), 0)
    us[flat] = np.array([0.0, 1.0, 0.0], np.float32)
    side = np.cross(n, us)
    sl = np.linalg.norm(side, axis=-1, keepdims=True)
    side = side / np.maximum(sl, 1e-6)
    return (pos * side).sum(-1), (pos * us).sum(-1)


def _flagstone(s, t, p, seed):
    c, jit = p["cell"], p["jitter"]
    gs, gt = s / c, t / c
    i0, j0 = np.floor(gs).astype(np.int64), np.floor(gt).astype(np.int64)
    best = [np.full(gs.shape, np.inf, np.float32) for _ in range(2)]
    pts = [[None, None], [None, None]]
    ids = np.zeros(gs.shape, np.int64)
    p1x = np.zeros(gs.shape, np.float32); p1y = np.zeros(gs.shape, np.float32)
    p2x = np.zeros(gs.shape, np.float32); p2y = np.zeros(gs.shape, np.float32)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            i, j = i0 + di, j0 + dj
            px = i + 0.5 + (_rand01(i, j, seed=seed) - 0.5) * jit
            py = j + 0.5 + (_rand01(i, j, seed=seed + 3) - 0.5) * jit
            d = (gs - px) ** 2 + (gt - py) ** 2
            closer = d < best[0]
            second = (~closer) & (d < best[1])
            # shift first -> second where closer
            best[1] = np.where(closer, best[0], np.where(second, d, best[1]))
            p2x = np.where(closer, p1x, np.where(second, px, p2x))
            p2y = np.where(closer, p1y, np.where(second, py, p2y))
            best[0] = np.where(closer, d, best[0])
            p1x = np.where(closer, px, p1x)
            p1y = np.where(closer, py, p1y)
            ids = np.where(closer, _hash(i, j, seed=seed).astype(np.int64), ids)
    sep = np.sqrt((p2x - p1x) ** 2 + (p2y - p1y) ** 2)
    edge = (best[1] - best[0]) / np.maximum(2 * sep, 1e-6)       # distance to bisector, grid units
    return ids, edge * c


def pattern_field(bakes, materials, patterns, bbox_min, bbox_size, cell_scale=1.0):
    """Per pixel: cell id (int64, -1 where no pattern) and distance to the nearest joint (metres)."""
    pos = bakes.raw("position")[..., :3] * np.array(bbox_size, np.float32) + np.array(bbox_min, np.float32)
    n = bakes.normal()
    mid = bakes.material_index()
    ax, s, t = plane_coords(n, pos)
    cell = np.full(mid.shape, -1, np.int64)
    dist = np.full(mid.shape, np.inf, np.float32)
    for mi, m in enumerate(materials):
        p = dict(patterns.get(m, {"type": "none"}))
        if p.get("type", "none") == "none":
            continue
        if cell_scale != 1.0:
            for k in ("cell", "brick_len", "row_h"):
                if k in p:
                    p[k] = p[k] * cell_scale
        sel = mid == mi
        if not sel.any():
            continue
        seed = int(p.get("seed", 1)) * 101 + mi
        pos_side = np.take_along_axis(n, ax[..., None], -1)[..., 0] > 0
        for a, side in ((0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1)):
            sa = sel & (ax == a) & (pos_side == bool(side))
            if not sa.any():
                continue
            code = 1 + a * 2 + side          # 1..6; 15 is kept for face groups
            if a == 2 and not side and not p.get("pattern_below", False):
                continue                     # faces looking down are never seen: one region each
            kind, fixed = PATTERN_KIND.get(p["type"], ("ashlar", {}))
            p = {**p, **fixed}
            ptype = kind
            if ptype == "ashlar" and a == 2 and p.get("caps") == "flagstone":
                ptype, pp = "flagstone", {"cell": p["brick_len"] * 0.9, "jitter": 0.8}
            elif ptype == "rings" and a != 2:
                ptype, pp = "ashlar", {"row_h": 1e3, "brick_len": p["brick_len"], "jitter": 0.4}
            elif ptype == "flagstone" and a != 2 and p.get("sides", "ashlar") != "flagstone":
                if p.get("sides", "ashlar") == "none":
                    continue
                ptype, pp = "ashlar", {"row_h": 1e3, "brick_len": p["cell"], "jitter": 0.4}
            else:
                pp = p
            if pp is p:
                pp = {**p, "jitter": p.get("jitter", 0.0)}
            fn = {"ashlar": _ashlar, "shingles": _shingles, "rings": _rings}.get(ptype, _flagstone)
            if ptype == "shingles":
                s2, t2 = slope_coords(n[sa], pos[sa])
                ss, tt = s2, t2
            else:
                ss, tt = s[sa], t[sa]
            warp = float(p.get("warp", 0))
            if warp > 0:
                L = float(p.get("cell", p.get("brick_len", 0.4)))
                ph = seed * 0.37
                ss, tt = (ss + warp * L * (np.sin(tt / L * 4.1 + ph) + 0.5 * np.sin(tt / L * 9.7 + ss / L * 3.3 + ph)),
                          tt + warp * L * (np.sin(ss / L * 3.7 + ph * 1.3) + 0.5 * np.sin(ss / L * 8.9 - tt / L * 2.9)))
            cid, d = fn(ss, tt, pp, seed + a * 17)
            cell[sa] = (np.int64(mi) << 56) | (np.int64(code) << 52) | (cid & ((1 << 52) - 1))
            dist[sa] = d
    return cell, dist


# ------------------------------------------------------------------ strokes
def raster_strokes(strokes, size, width_px, kinds=None, edges="all", taper_px=3.0):
    """Ink coverage (0..1) from edge strokes. width_px is the full width in 3D."""
    ink = np.zeros((size, size), np.float32)
    for s in strokes:
        if not s.get("enabled", True):
            continue
        if kinds and not any(k in kinds for k in s["kinds"]):
            continue
        if edges != "all" and s["kinds"] == ["hard_edge"]:
            if edges == "convex" and s["convex"] is False:
                continue
            if edges == "concave" and s["convex"] is True:
                continue
        w = width_px * float(s.get("width", 1.0))
        r = w / 2 + 1.0
        for side in s["sides"]:
            (u0, v0), (u1, v1) = side["uv"]
            a = np.array([u0 * size, (1 - v0) * size], np.float32)
            b = np.array([u1 * size, (1 - v1) * size], np.float32)
            x0 = int(max(np.floor(min(a[0], b[0]) - r), 0)); x1 = int(min(np.ceil(max(a[0], b[0]) + r), size))
            y0 = int(max(np.floor(min(a[1], b[1]) - r), 0)); y1 = int(min(np.ceil(max(a[1], b[1]) + r), size))
            if x1 <= x0 or y1 <= y0:
                continue
            xs, ys = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            ab = b - a
            L2 = float(ab @ ab)
            if L2 < 1e-9:
                continue
            tt = np.clip(((xs - a[0]) * ab[0] + (ys - a[1]) * ab[1]) / L2, 0, 1)
            d = np.hypot(xs - (a[0] + tt * ab[0]), ys - (a[1] + tt * ab[1]))
            L = np.sqrt(L2)
            along = np.minimum(tt, 1 - tt) * L
            wt = w * (0.55 + 0.45 * np.clip(along / max(taper_px, 1e-3), 0, 1))
            cov = np.clip(wt / 2 + 0.5 - d, 0, 1)
            ink[y0:y1, x0:x1] = np.maximum(ink[y0:y1, x0:x1], cov)
    return ink


# ------------------------------------------------------------------ regions
FG_TAG = np.int64(15) << 52


def region_map(bakes, la: LineArt, materials, bbox_min, bbox_size, cell_scale=1.0):
    """Region id per pixel (int64), -1 outside the UV islands."""
    fg = la.facegroup()
    if fg.shape[0] != bakes.size:
        from scipy import ndimage
        fg = ndimage.zoom(fg, bakes.size / fg.shape[0], order=0)
    cell, dist = pattern_field(bakes, materials, la.regions["patterns"], bbox_min, bbox_size, cell_scale)
    mid = bakes.material_index().astype(np.int64)
    reg = np.where(cell >= 0, cell, (mid << 56) | FG_TAG | np.maximum(fg, 0))
    reg = np.where(fg < 0, -1, reg)
    la.resolved = resolve_overrides(reg, la.regions.get("overrides", {}))
    merges = {int(k[1:], 16): int(v["merge_into"][1:], 16)
              for k, v in la.resolved.items() if v.get("merge_into")}
    for src, dst in merges.items():
        reg[reg == src] = dst
    return reg, dist


def _at_uv(reg, uv):
    if not uv:
        return None
    n_y, n_x = reg.shape
    y = int(np.clip((1 - float(uv[1])) * n_y, 0, n_y - 1))
    x = int(np.clip(float(uv[0]) * n_x, 0, n_x - 1))
    v = int(reg[y, x])
    return v if v >= 0 else None


def resolve_overrides(reg, overrides: dict) -> dict:
    """Region ids change when the stone size or pattern changes. Each override keeps an anchor point
    (UV of a pixel inside the stone it was made on); here it moves to the region now under that
    point, so a recoloured stone keeps its colour. Overrides with no anchor stay on their id."""
    if not overrides:
        return {}
    present = set(np.unique(reg[reg >= 0]).tolist())
    out, moved = {}, []
    for name, o in overrides.items():
        rid = int(name[1:], 16)
        at = _at_uv(reg, o.get("anchor_uv"))
        if at is None or at == rid:
            if rid in present or at is None:
                out[name] = dict(o)
            continue
        moved.append((region_name(at), o))
    for name, o in moved:  # a stone the artist set directly wins over one that moved onto it
        out.setdefault(name, dict(o))
    for name, o in list(out.items()):
        if o.get("merge_into"):
            to = _at_uv(reg, o.get("merge_anchor_uv"))
            if to is not None:
                o["merge_into"] = region_name(to)
            if o["merge_into"] == name:
                o.pop("merge_into")
    return out


def region_anchor(reg, dist, rid: int):
    """A UV point well inside a region: farthest from its joints, else nearest its middle."""
    ys, xs = np.nonzero(reg == rid)
    if len(ys) == 0:
        return None
    i = None
    if dist is not None:
        d = dist[ys, xs]
        if np.isfinite(d).any():
            i = int(np.nanargmax(np.where(np.isfinite(d), d, -1)))
    if i is None:
        cy, cx = ys.mean(), xs.mean()
        i = int(np.argmin((ys - cy) ** 2 + (xs - cx) ** 2))
    n_y, n_x = reg.shape
    return [round((xs[i] + 0.5) / n_x, 5), round(1 - (ys[i] + 0.5) / n_y, 5)]


def region_name(rid: int) -> str:
    return f"R{int(rid):x}"


def region_list(reg, bakes, materials, bbox_min, bbox_size, limit=None):
    pos = bakes.raw("position")[..., :3] * np.array(bbox_size, np.float32) + np.array(bbox_min, np.float32)
    flat = reg.ravel()
    ok = flat >= 0
    ids, inv, counts = np.unique(flat[ok], return_inverse=True, return_counts=True)
    P = pos.reshape(-1, 3)[ok]
    cen = np.zeros((len(ids), 3))
    for c in range(3):
        cen[:, c] = np.bincount(inv, P[:, c], minlength=len(ids)) / counts
    yx = np.argwhere(reg >= 0)
    uv = np.zeros((len(ids), 2))
    uv[:, 0] = np.bincount(inv, (yx[:, 1] + 0.5) / reg.shape[1], minlength=len(ids)) / counts
    uv[:, 1] = np.bincount(inv, 1 - (yx[:, 0] + 0.5) / reg.shape[0], minlength=len(ids)) / counts
    out = []
    order = np.argsort(-counts)
    for i in order[:limit] if limit else order:
        rid = int(ids[i])
        mi = (rid >> 56) & 0xFF
        kind = "face_group" if ((rid >> 52) & 0xF) == 15 else "pattern_cell"
        out.append({"id": region_name(rid), "material": materials[mi] if mi < len(materials) else "?",
                    "kind": kind, "area_px": int(counts[i]),
                    "center": [round(float(x), 3) for x in cen[i]],
                    "uv": [round(float(x), 4) for x in uv[i]]})
    return out


def region_colors_preview(reg):
    """Random flat colour per region, for an overlay picture."""
    ok = reg >= 0
    r = _rand01(reg & 0xFFFFFFFF, reg >> 32, seed=5)
    g = _rand01(reg & 0xFFFFFFFF, reg >> 32, seed=9)
    b = _rand01(reg & 0xFFFFFFFF, reg >> 32, seed=13)
    img = np.stack([0.25 + 0.7 * r, 0.25 + 0.7 * g, 0.25 + 0.7 * b], -1)
    img[~ok] = 0.12
    return img.astype(np.float32)
