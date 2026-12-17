"""Make the starter asset library: brush alphas and tiling PBR texture sets, all generated here.

Everything this script writes is original work made for HandPaint and released as CC0 (see
assets/credits.json). Run:  python tools/make_assets.py [--out assets] [--size 1024]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree

RNG = np.random.default_rng


# ------------------------------------------------------------------ periodic building blocks
def fbm(n, seed, octaves=5, base=4, gain=0.5, aniso=(1.0, 1.0)):
    """Tileable fractal noise, -1..1 roughly, by filtering white noise in frequency space."""
    rng = RNG(seed)
    fy = np.fft.fftfreq(n)[:, None] * n * aniso[0]
    fx = np.fft.fftfreq(n)[None, :] * n * aniso[1]
    r = np.sqrt(fx ** 2 + fy ** 2)
    out = np.zeros((n, n), np.float32)
    amp, f = 1.0, base
    for _ in range(octaves):
        w = rng.standard_normal((n, n))
        band = np.exp(-((r - f) ** 2) / (2 * (f * 0.5) ** 2))
        layer = np.real(np.fft.ifft2(np.fft.fft2(w) * band))
        out += amp * layer / (layer.std() + 1e-9)
        amp *= gain
        f *= 2
    return (out / np.abs(out).max()).astype(np.float32)


def voronoi(n, count, seed, jitter=1.0, stretch=(1.0, 1.0)):
    """Tileable cells: F1, F2 distances (in cell units) and the cell id per pixel."""
    rng = RNG(seed)
    pts = rng.random((count, 2))
    tree = cKDTree(pts * np.array(stretch), boxsize=np.array(stretch))
    yy, xx = (np.mgrid[0:n, 0:n] + 0.5) / n
    q = np.stack([yy.ravel() * stretch[0], xx.ravel() * stretch[1]], -1)
    d, i = tree.query(q, k=2)
    cell = 1.0 / np.sqrt(count)
    return (d[:, 0].reshape(n, n) / cell).astype(np.float32), (d[:, 1].reshape(n, n) / cell).astype(np.float32), \
        i[:, 0].reshape(n, n)


def norm01(a):
    a = a - a.min()
    return a / max(a.max(), 1e-9)


def normal_from_height(h, strength):
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
    k = strength * h.shape[0] / 256.0
    nrm = np.stack([-gx * k, gy * k, np.ones_like(h)], -1)  # OpenGL: green up
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    return nrm * 0.5 + 0.5


def ao_from_height(h, radius):
    blur = ndimage.gaussian_filter(h, radius, mode="wrap")
    return np.clip(1 - np.clip(blur - h, 0, None) * 4.0, 0, 1)


def ramp(t, stops):
    """Colour ramp: stops = [(pos, (r, g, b) 0..255), ...]."""
    pos = np.array([s[0] for s in stops])
    cols = np.array([s[1] for s in stops], np.float32) / 255.0
    out = np.empty(t.shape + (3,), np.float32)
    for c in range(3):
        out[..., c] = np.interp(t, pos, cols[:, c])
    return out


def per_cell(ids, seed, lo=-1, hi=1):
    vals = RNG(seed).uniform(lo, hi, ids.max() + 1)
    return vals[ids].astype(np.float32)


# ------------------------------------------------------------------ texture sets
def set_cobble(n):
    f1, f2, ids = voronoi(n, 42, 11)
    edge = f2 - f1
    stone = np.clip(edge / 0.35, 0, 1) ** 0.6
    h = stone * (0.75 + 0.25 * per_cell(ids, 12, 0, 1)) + 0.06 * fbm(n, 13)
    tone = norm01(per_cell(ids, 14) * 0.5 + 0.35 * fbm(n, 15, base=6))
    alb = ramp(tone, [(0, (96, 92, 92)), (0.5, (134, 128, 120)), (1, (170, 160, 146))])
    alb *= (0.55 + 0.45 * stone)[..., None]
    rough = 0.85 - 0.2 * stone
    return alb, h, rough, None, 3.0


def set_bricks(n):
    rows = 8
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n
    r = np.floor(y * rows)
    xs = (x * 4 + (r % 2) * 0.5) % 4
    col = np.floor(xs)
    fy = (y * rows) % 1
    fx = xs % 1
    mortar = np.minimum(np.minimum(fy, 1 - fy) / 0.08, np.minimum(fx, 1 - fx) * 4 / rows / 0.08 * rows / 4)
    brick = np.clip(mortar, 0, 1) ** 0.5
    ids = (r * 4 + col).astype(int)
    h = brick * 0.9 + 0.08 * fbm(n, 21, base=8) * brick
    tone = norm01(per_cell(ids, 22) * 0.6 + 0.4 * fbm(n, 23, base=5))
    alb = ramp(tone, [(0, (122, 58, 44)), (0.5, (158, 82, 58)), (1, (186, 112, 80))])
    mort = np.array([150, 142, 128], np.float32) / 255
    alb = alb * brick[..., None] + mort * (1 - brick[..., None])
    return alb, h, 0.8 + 0.1 * (1 - brick), None, 3.0


def set_planks(n):
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n
    boards = 5
    b = np.floor(x * boards)
    fx = (x * boards) % 1
    gap = np.clip(np.minimum(fx, 1 - fx) / 0.03, 0, 1)
    offs = RNG(31).random(boards)[b.astype(int)]
    seam = np.clip(np.abs(((y + offs) % 1) - 0.5) * 2 / 0.02 - 49 + 1, 0, 1)  # one end-joint per board
    seam = np.where(np.abs(((y + offs) % 1)) < 0.006, 0, 1).astype(np.float32)
    grain = fbm(n, 32, base=3, aniso=(0.12, 3.0))
    rings = np.sin((grain * 6 + x * boards * 2) * np.pi) * 0.5 + 0.5
    wood = gap * seam
    h = wood * (0.85 + 0.08 * rings) + 0.04 * fbm(n, 33, base=16, aniso=(0.2, 2))
    tone = norm01(0.6 * rings + 0.4 * per_cell(b.astype(int), 34))
    alb = ramp(tone, [(0, (92, 58, 34)), (0.5, (128, 84, 50)), (1, (164, 116, 72))])
    alb *= (0.35 + 0.65 * wood)[..., None]
    return alb, h, 0.75 + 0.1 * (1 - rings), None, 2.0


def set_shingles(n):
    rows = 6
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n
    r = np.floor(y * rows)
    xs = (x * 5 + (r % 2) * 0.5)
    fx = xs % 1
    fy = (y * rows) % 1
    # rounded bottom edge: tile ends where fy > curve
    curve = 0.82 + 0.15 * np.sqrt(np.clip(1 - (2 * fx - 1) ** 2, 0, 1))
    inside = (fy < curve).astype(np.float32)
    slope = fy / curve  # thicker toward the bottom edge
    ids = (r * 6 + np.floor(xs) % 5).astype(int)
    h = inside * (0.3 + 0.6 * slope) + 0.05 * fbm(n, 41, base=10)
    h = ndimage.gaussian_filter(h, 0.8, mode="wrap")
    tone = norm01(per_cell(ids, 42) * 0.6 + 0.3 * fbm(n, 43, base=6))
    alb = ramp(tone, [(0, (110, 50, 46)), (0.55, (150, 70, 58)), (1, (176, 96, 76))])
    alb *= (0.5 + 0.5 * inside * (0.6 + 0.4 * slope))[..., None]
    return alb, h, 0.8 * np.ones((n, n)), None, 3.0


def set_ground_moss(n):
    soil = fbm(n, 51, base=5)
    moss = np.clip((fbm(n, 52, base=3) + 0.15) * 2.2, 0, 1)
    pebbles_f1, pebbles_f2, pid = voronoi(n, 160, 53)
    peb = np.clip(1 - pebbles_f1 / 0.32, 0, 1) * (per_cell(pid, 54, 0, 1) > 0.6)
    h = 0.35 + 0.2 * soil + 0.25 * moss * (0.6 + 0.4 * fbm(n, 55, base=40)) + 0.35 * peb ** 0.5
    alb_soil = ramp(norm01(soil), [(0, (88, 66, 46)), (1, (128, 98, 66))])
    alb_moss = ramp(norm01(fbm(n, 56, base=12)), [(0, (62, 96, 40)), (1, (118, 150, 60))])
    alb_peb = ramp(norm01(per_cell(pid, 57)), [(0, (120, 116, 110)), (1, (164, 158, 148))])
    alb = alb_soil * (1 - moss[..., None]) + alb_moss * moss[..., None]
    alb = alb * (1 - peb[..., None]) + alb_peb * peb[..., None]
    return alb, h, 0.9 - 0.15 * peb, None, 2.5


def set_sand(n):
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n
    warp = fbm(n, 61, base=2) * 0.08
    ripple = np.sin((y + warp) * 2 * np.pi * 14) * 0.5 + 0.5
    h = 0.6 * ripple ** 1.5 + 0.15 * fbm(n, 62, base=24)
    alb = ramp(norm01(0.7 * ripple + 0.3 * fbm(n, 63, base=8)), [(0, (184, 156, 112)), (1, (222, 198, 150))])
    return alb, h, 0.95 * np.ones((n, n)), None, 1.5


def set_metal_plate(n):
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n
    plates = 2
    fx, fy = (x * plates) % 1, (y * plates) % 1
    seam = np.clip(np.minimum.reduce([fx, 1 - fx, fy, 1 - fy]) / 0.015, 0, 1)
    rv = np.zeros((n, n), np.float32)
    for cx in (0.06, 0.5, 0.94):
        for cy in (0.06, 0.94):
            for a, b in ((cx, cy), (cy, cx)):
                d = np.sqrt((fx - a) ** 2 + (fy - b) ** 2)
                rv = np.maximum(rv, np.clip(1 - d / 0.022, 0, 1) ** 0.5)
    rust = np.clip((fbm(n, 71, base=6) - 0.25) * 3, 0, 1) * (0.4 + 0.6 * (1 - seam))
    rust = np.clip(rust + np.clip((fbm(n, 72, base=20) - 0.5) * 3, 0, 1) * 0.5, 0, 1)
    h = 0.5 * seam + 0.35 * rv + 0.05 * fbm(n, 73, base=30) * rust
    steel = ramp(norm01(fbm(n, 74, base=4, aniso=(1, 0.2))), [(0, (110, 116, 122)), (1, (150, 156, 162))])
    rustc = ramp(norm01(fbm(n, 75, base=14)), [(0, (100, 52, 28)), (1, (160, 88, 44))])
    alb = steel * (1 - rust[..., None]) + rustc * rust[..., None]
    alb *= (0.6 + 0.4 * seam)[..., None]
    metal = np.clip((1 - rust) * seam, 0, 1)
    rough = 0.35 + 0.55 * rust
    return alb, h, rough, metal, 2.5


def set_plaster(n):
    f1, f2, ids = voronoi(n, 18, 81)
    crack = np.clip((f2 - f1) / 0.05, 0, 1)
    crack = np.minimum(crack, 1)
    crack = np.where(per_cell(ids, 82, 0, 1) > 0.45, crack, np.maximum(crack, 0.9))  # not every edge cracks
    bump = fbm(n, 83, base=10)
    h = 0.6 + 0.1 * bump - 0.5 * (1 - crack)
    alb = ramp(norm01(fbm(n, 84, base=4) + 0.3 * bump), [(0, (196, 184, 160)), (1, (230, 220, 198))])
    alb *= (0.55 + 0.45 * crack)[..., None]
    return alb, h, 0.9 * np.ones((n, n)), None, 2.0


TEXTURES = {
    "stone_cobble": (set_cobble, "Đá cuội lát", "rounded cobblestones"),
    "stone_bricks": (set_bricks, "Gạch đá", "running-bond bricks with mortar"),
    "wood_planks": (set_planks, "Ván gỗ", "wood boards with grain and joints"),
    "roof_shingles": (set_shingles, "Ngói vảy", "rounded roof shingles"),
    "ground_moss": (set_ground_moss, "Đất rêu sỏi", "soil with moss patches and pebbles"),
    "sand_ripples": (set_sand, "Cát gợn", "wind ripples in sand"),
    "metal_plate": (set_metal_plate, "Tấm kim loại gỉ", "riveted steel plates with rust"),
    "plaster_cracked": (set_plaster, "Vữa nứt", "cracked plaster wall"),
}


# ------------------------------------------------------------------ alphas
def _disk(n):
    y, x = (np.mgrid[0:n, 0:n] + 0.5) / n * 2 - 1
    return np.sqrt(x ** 2 + y ** 2), x, y


def _crack_paths(n, seed, branches, length, wobble, width):
    rng = RNG(seed)
    img = Image.new("L", (n, n), 0)
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)

    def walk(x, y, ang, steps, w):
        pts = [(x, y)]
        for _ in range(steps):
            ang += rng.normal(0, wobble)
            x += np.cos(ang) * n / 60
            y += np.sin(ang) * n / 60
            pts.append((x, y))
            if rng.random() < 0.08 and w > 1.5:
                walk(x, y, ang + rng.choice([-1, 1]) * rng.uniform(0.5, 1.1), steps // 2, w * 0.6)
        for i in range(len(pts) - 1):
            ww = max(1, int(w * (1 - i / len(pts)) + 1))
            d.line([pts[i], pts[i + 1]], fill=255, width=ww)

    for k in range(branches):
        walk(n / 2, n / 2, rng.uniform(0, 2 * np.pi), length, width)
    a = np.asarray(img, np.float32) / 255
    return ndimage.gaussian_filter(a, 0.8)


def alpha_set(n=512):
    r, x, y = _disk(n)
    edge = np.clip(1 - r, 0, 1)
    soft = np.clip(1 - r, 0, 1) ** 2
    out = {}
    out["crack_branch"] = _crack_paths(n, 1, 3, 26, 0.35, 7)
    out["crack_web"] = _crack_paths(n, 2, 6, 30, 0.45, 5) * edge
    # chipped edge: a ragged bite out of the top
    rag = 0.55 + 0.12 * fbm(n, 3, base=6)[0:1, :]
    out["chip_edge"] = (((y + 1) / 2) < rag).astype(np.float32) * np.clip((1 - np.abs(x)) * 3, 0, 1)
    f1, f2, ids = voronoi(n, 30, 4)
    chips = (per_cell(ids, 5, 0, 1) > 0.7) * np.clip((f2 - f1) / 0.15, 0, 1)
    out["chip_cluster"] = chips * np.clip((0.9 - r) * 4, 0, 1)
    clump = np.clip((fbm(n, 6, base=10) * 0.5 + 0.55 - r * 0.7) * 3, 0, 1)
    out["moss_clump"] = clump
    f1, _, ids = voronoi(n, 90, 7)
    out["moss_dots"] = np.clip(1 - f1 / (0.25 + 0.3 * per_cell(ids, 8, 0, 1)), 0, 1) * \
        (per_cell(ids, 9, 0, 1) > 0.35) * soft ** 0.3
    # scratches: thin parallel-ish lines
    sc = np.zeros((n, n), np.float32)
    rng = RNG(10)
    for _ in range(9):
        ang = rng.normal(0.4, 0.15)
        off = rng.uniform(-0.6, 0.6)
        dist = np.abs(np.cos(ang) * y - np.sin(ang) * x - off)
        ln = np.clip(1 - dist / rng.uniform(0.004, 0.012), 0, 1)
        span = np.clip(1 - np.abs(np.sin(ang) * y + np.cos(ang) * x - rng.uniform(-0.3, 0.3)) / rng.uniform(0.3, 0.7), 0, 1)
        sc = np.maximum(sc, ln * span)
    out["scratch_set"] = sc
    out["rust_spots"] = np.clip((fbm(n, 11, base=8) + 0.2 - r * 0.9) * 2.5, 0, 1) * \
        (0.7 + 0.3 * fbm(n, 12, base=40))
    f1, _, ids = voronoi(n, 70, 13)
    big = np.clip(1 - f1 / 0.35, 0, 1) * (per_cell(ids, 14, 0, 1) > 0.55)
    out["splatter"] = np.clip(big * 1.5, 0, 1) * np.clip((1 - r) * 2, 0, 1) + \
        np.clip(1 - r / 0.35, 0, 1) * (fbm(n, 15, base=6) > -0.3)
    out["stipple"] = (RNG(16).random((n, n)) > 0.985).astype(np.float32)
    out["stipple"] = ndimage.grey_dilation(out["stipple"], size=5) * soft ** 0.5
    bristle = fbm(n, 17, base=4, aniso=(0.05, 6))
    out["dry_brush"] = np.clip((bristle + 0.2) * 2.5, 0, 1) * np.clip((1 - np.abs(y)) * 2, 0, 1) * \
        np.clip((1 - np.abs(x)) * 6, 0, 1)
    # grass tuft: blades from the bottom
    g = np.zeros((n, n), np.float32)
    rng = RNG(18)
    yy = (y + 1) / 2
    for _ in range(14):
        base_x = rng.normal(0, 0.18)
        lean = rng.normal(0, 0.35)
        hgt = rng.uniform(0.45, 0.95)
        t = np.clip((1 - yy) / hgt, 0, 1)
        cx = base_x + lean * t ** 2
        wdt = 0.05 * (1 - t) + 0.004
        g = np.maximum(g, (np.abs(x - cx) < wdt) * (t < 1) * ((1 - yy) < hgt))
    out["grass_tuft"] = ndimage.gaussian_filter(g, 0.7)
    # leaf: almond with a midrib
    lx, ly = x / 0.45, y / 0.9
    leaf = (lx ** 2 + ly ** 2 < 1) & (np.abs(lx) < np.clip(1 - np.abs(ly), 0, 1) ** 0.6 * 1.05)
    out["leaf"] = leaf.astype(np.float32) * (1 - 0.6 * (np.abs(x) < 0.012))
    # wood knot: rings around a dark core
    ang = np.arctan2(y, x)
    rr = r * (1 + 0.15 * np.sin(ang * 3)) * np.array([1.0])
    out["wood_knot"] = (0.5 + 0.5 * np.sin(rr * 40)) * np.clip(1 - r * 1.1, 0, 1) + np.clip(1 - r / 0.12, 0, 1)
    f1, f2, ids = voronoi(n, 40, 19)
    out["pebbles"] = np.clip((f2 - f1) / 0.25, 0, 1) ** 0.7 * np.clip((0.95 - r) * 5, 0, 1)
    out["rock_rim"] = np.clip((np.abs(r - 0.7) < 0.12 + 0.05 * fbm(n, 20, base=8)) * 1.0, 0, 1) * \
        (0.6 + 0.4 * fbm(n, 21, base=20))
    return {k: norm01(np.clip(v, 0, None)).astype(np.float32) for k, v in out.items()}


ALPHA_LABELS = {
    "crack_branch": "Vết nứt nhánh", "crack_web": "Vết nứt mạng", "chip_edge": "Mẻ cạnh", "chip_cluster": "Mẻ cụm",
    "moss_clump": "Rêu đám", "moss_dots": "Rêu chấm", "scratch_set": "Vết xước", "rust_spots": "Đốm gỉ",
    "splatter": "Văng bẩn", "stipple": "Chấm li ti", "dry_brush": "Cọ khô", "grass_tuft": "Khóm cỏ",
    "leaf": "Lá", "wood_knot": "Mắt gỗ", "pebbles": "Sỏi", "rock_rim": "Viền đá",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "assets"))
    ap.add_argument("--size", type=int, default=1024)
    a = ap.parse_args()
    out = Path(a.out)
    credit = {"author": "HandPaint (generated by tools/make_assets.py)", "license": "CC0-1.0",
              "source": "procedural", "url": ""}
    ad = out / "alphas"
    ad.mkdir(parents=True, exist_ok=True)
    alphas = {}
    for name, a_ in alpha_set(512).items():
        Image.fromarray((a_ * 255).astype(np.uint8), "L").save(ad / f"{name}.png", optimize=True)
        alphas[name] = {**credit, "label": ALPHA_LABELS.get(name, name)}
    (ad / "credits.json").write_text(json.dumps(alphas, indent=2, ensure_ascii=False), "utf-8")
    td = out / "textures"
    td.mkdir(parents=True, exist_ok=True)
    texs = {}
    n = a.size
    for name, (fn, label, desc) in TEXTURES.items():
        alb, h, rough, metal, nstr = fn(n)
        h = norm01(h)
        d = td / name
        d.mkdir(exist_ok=True)
        g8 = lambda v: Image.fromarray((np.clip(v, 0, 1) * 255).astype(np.uint8))
        g8(alb).save(d / f"{name}_BaseColor.png", optimize=True)
        Image.fromarray((h * 65535).astype(np.uint16)).save(d / f"{name}_Height.png")
        g8(normal_from_height(h, nstr)).save(d / f"{name}_NormalGL.png", optimize=True)
        g8(ao_from_height(h, n / 128)).save(d / f"{name}_AO.png", optimize=True)
        g8(rough).save(d / f"{name}_Roughness.png", optimize=True)
        if metal is not None:
            g8(metal).save(d / f"{name}_Metallic.png", optimize=True)
        texs[name] = {**credit, "label": label, "description": desc, "tile_m": 1.0}
        print("texture", name)
    (td / "credits.json").write_text(json.dumps(texs, indent=2, ensure_ascii=False), "utf-8")
    print("alphas", len(alphas), "textures", len(texs))


if __name__ == "__main__":
    main()
