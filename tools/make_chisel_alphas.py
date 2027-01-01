"""Alphas for the chiselled rock material, made by formula (CC0): gouache strokes, chipped corners, angular cracks, paint
patches and paper grain. Put your own pictures in the library under the same first word (`hp assets add`, names gouache_...,
chip_corner_...): three or more of them replace the built-in set."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from handpaint.noise import fbm3  # noqa: E402

OUT = ROOT / "assets" / "alphas"


def ss(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def grid(w, h):
    y, x = np.mgrid[:h, :w]
    return (x + .5) / w * 2 - 1, (y + .5) / h * 2 - 1


def noise(x, y, scale, octaves, seed, stretch=1.0):
    P = np.c_[x.ravel(), y.ravel() / stretch, np.full(x.size, seed * 3.7)].astype(np.float32)
    return fbm3(P, scale, octaves, seed).reshape(x.shape)


def save(name, a, size=None):
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    (im.resize(size, Image.LANCZOS) if size else im).save(OUT / f"{name}.png", optimize=True)


def stroke(i):
    """One flat gouache stroke, loaded at the top: one edge crisp, the other dry, bristle lines toward the ragged end."""
    r = np.random.default_rng(100 + i)
    x, y = grid(384, 768)
    bend = 0.10 * r.uniform(-1, 1)
    x = x - bend * (y ** 2 - 0.3) + 0.10 * (noise(x * 0, y, 0.55, 2, 40 + i) - 0.5)
    half = r.uniform(.62, .82) * (1 - r.uniform(.10, .45) * ss(y, -.2, 1)) * (1 - .5 * ss(-y, .55, 1.05))
    lines = noise(x, y, .075, 2, 60 + i, 14)
    fine = noise(x, y, .028, 1, 80 + i, 22)
    top = ss(1 + y + .16 * (noise(x, y * 0, .22, 2, 20 + i) - .5) * 2, .06, .12)
    end = ss(1 - y - .55 * ss(lines, .35, .95) * r.uniform(.5, 1) - .10 * fine, .03, .09)
    crisp = ss(half - x, -.012, .018)
    dry = ss(half + x + .30 * (lines - .55), -.02, .16)
    body = 1 - .55 * ss(fine * .6 + lines * .4, .58, .80) * ss(y, -.45, .75)
    save(f"gouache_{i + 1:02d}", crisp * dry * top * end * body)


def chip(i):
    """A flake off an edge: its flat side is the top of the picture, the break narrows downwards, in two or three planes."""
    r = np.random.default_rng(300 + i)
    n = 512
    im = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(im)
    k = int(r.integers(1, 3))
    low = sorted(r.uniform(.25, .80, k) * n)
    pts = [(r.uniform(.02, .12) * n, 0), (r.uniform(.88, .98) * n, 0)]
    pts += [(x, r.uniform(.55, .96) * n) for x in low[::-1]]
    c = (r.uniform(.40, .60) * n, r.uniform(.18, .36) * n)
    tone = [255, *r.permutation([205, 160, 120, 180])]
    for a, (p, q) in enumerate(zip(pts, pts[1:] + pts[:1])):
        d.polygon([p, q, c], fill=int(tone[a % len(tone)]))
    save(f"chip_corner_{i + 1:02d}", np.asarray(im, np.float32) / 255, (256, 256))


def crack(i):
    r = np.random.default_rng(500 + i)
    n = 1024
    im = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(im)

    def run(p, a, length, w, depth=0):
        pts, ws = [p], [w]
        for s in range(int(r.integers(3, 6))):
            a = a + r.choice([-1, 1]) * r.uniform(.25, .75)
            a = a + (np.pi / 2 - a) * .35
            p = (p[0] + np.cos(a) * length * r.uniform(.6, 1.3), p[1] + np.sin(a) * length * r.uniform(.6, 1.3))
            pts.append(p)
            ws.append(w * (1 - (s + 1) / 6) * r.choice([.35, .8, 1.15]))
            if depth == 0 and r.random() < .35:
                run(p, a + r.choice([-1, 1]) * .9, length * .5, ws[-1] * .7, 1)
        ws[-1] = 1.5
        for (x0, y0), (x1, y1), a0, a1 in zip(pts, pts[1:], ws, ws[1:]):
            t = np.array([y0 - y1, x1 - x0]) / max(np.hypot(x1 - x0, y1 - y0), 1e-6) / 2
            d.polygon([(x0 + t[0] * a0, y0 + t[1] * a0), (x1 + t[0] * a1, y1 + t[1] * a1),
                       (x1 - t[0] * a1, y1 - t[1] * a1), (x0 - t[0] * a0, y0 - t[1] * a0)], fill=255)
            d.ellipse([x1 - a1 / 2, y1 - a1 / 2, x1 + a1 / 2, y1 + a1 / 2], fill=255)
    run((n * r.uniform(.35, .65), n * .04), np.pi / 2, n * .20, r.uniform(26, 44))
    save(f"crack_angular_{i + 1:02d}", np.asarray(im, np.float32) / 255, (512, 512))


def tile_noise(n, cells, octaves, seed, stretch=1):
    """Value noise that repeats every picture."""
    from scipy.ndimage import map_coordinates
    r, out, amp, tot = np.random.default_rng(seed), np.zeros((n, n)), 1.0, 0
    y, x = np.mgrid[:n, :n] / n
    for o in range(octaves):
        g = r.random((max(cells * 2 ** o // stretch, 1), cells * 2 ** o))
        out += amp * map_coordinates(g, [y.ravel() * g.shape[0], x.ravel() * g.shape[1]], order=3, mode="grid-wrap").reshape(n, n)
        tot += amp
        amp *= .5
    return out / tot


def patches():
    from scipy.spatial import cKDTree
    n = 1024
    r = np.random.default_rng(9)
    y, x = np.mgrid[:n, :n] / n
    x = x + .07 * (tile_noise(n, 6, 2, 1) - .5)
    y = y + .07 * (tile_noise(n, 6, 2, 2) - .5)
    S = r.random((34, 2))
    v = r.permutation(np.linspace(0, 1, 34))
    S9 = np.concatenate([S + [i, j] for i in (-1, 0, 1) for j in (-1, 0, 1)]) * [1, .55]
    d, j = cKDTree(S9).query(np.stack([x, y * .55], -1).reshape(-1, 2), k=2)
    e = ss(d[:, 1] - d[:, 0], 0, .018).reshape(n, n)
    a = np.tile(v, 9)[j[:, 0]].reshape(n, n)
    save("paint_patches", .5 + (a - .5) * .8 * e + .14 * (tile_noise(n, 64, 2, 5, 8) - .5))


def grain():
    save("paper_grain", .5 + .9 * (tile_noise(512, 128, 2, 31) - .5) + .35 * (tile_noise(512, 32, 2, 32) - .5))


if __name__ == "__main__":
    for i in range(10):
        stroke(i)
    for i in range(8):
        chip(i)
    for i in range(6):
        crack(i)
    patches()
    grain()
    f = OUT / "credits.json"
    cr = json.loads(f.read_text(encoding="utf-8"))
    names = {"gouache_": "Nét cọ màu bột", "chip_corner_": "Mẻ góc", "crack_angular_": "Vết nứt gãy khúc",
             "paint_patches": "Mảng màu cọ dọc", "paper_grain": "Hạt giấy"}
    for p in sorted(OUT.glob("*.png")):
        for k, label in names.items():
            if p.stem.startswith(k):
                n = p.stem[len(k):]
                cr[p.stem] = {"author": "HandPaint (generated by tools/make_chisel_alphas.py)", "license": "CC0-1.0",
                              "source": "procedural", "url": "", "label": f"{label} {int(n)}" if n else label}
    f.write_text(json.dumps(cr, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
