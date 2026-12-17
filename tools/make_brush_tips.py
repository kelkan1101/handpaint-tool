"""Write the built-in brush tips (white = paint) as 256 px greyscale PNGs into brushes/tips/.
Run once; the files ship with the tool. Users add their own PNGs to the same folder (or hp brush import)."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "brushes" / "tips")
OUT.mkdir(parents=True, exist_ok=True)
N = 256
y, x = (np.mgrid[0:N, 0:N] + 0.5) / N * 2 - 1
r = np.hypot(x, y)
rng = np.random.default_rng(7)


def save(name, a, circle=True):
    a = np.clip(a, 0, 1)
    if circle:
        a[r > 0.999] = 0
    Image.fromarray((a * 255 + 0.5).astype(np.uint8), "L").save(OUT / f"{name}.png")


def noise(sigma, seed):
    g = np.random.default_rng(seed).random((N, N))
    g = ndimage.gaussian_filter(g, sigma, mode="wrap")
    return (g - g.min()) / (g.max() - g.min())


save("round", np.clip((1 - r) / 0.08, 0, 1))
save("soft", np.clip(1 - r, 0, 1) ** 1.6)
# chalk / dry brush: round with grainy holes
save("chalk", np.clip((1 - r) / 0.25, 0, 1) * (noise(1.2, 1) > 0.42) * (0.6 + 0.4 * noise(4, 2)))
# flat bristle: horizontal streaks inside an ellipse
streak = ndimage.gaussian_filter(rng.random((N, 1)).repeat(N, 1), (1.0, 0)) 
streak = (streak - streak.min()) / (streak.max() - streak.min())
ell = np.hypot(x * 0.75, y * 1.25)
save("bristle", np.clip((1 - ell) / 0.15, 0, 1) * (0.25 + 0.75 * (streak > 0.45)))
# cracks: one jagged line from left to right (so a stroke with follow chains them) with short branches
c = np.zeros((N, N), np.float32)


def _line(pts, w0, w1):
    for k in range(len(pts) - 1):
        (ax, ay), (bx, by) = pts[k], pts[k + 1]
        w = w0 + (w1 - w0) * k / max(len(pts) - 2, 1)
        L = max(np.hypot(bx - ax, by - ay), 1e-6)
        t = np.clip(((xs - ax) * (bx - ax) + (ys - ay) * (by - ay)) / L ** 2, 0, 1)
        d = np.hypot(xs - (ax + t * (bx - ax)), ys - (ay + t * (by - ay)))
        np.maximum(c, np.clip(w - d + 0.5, 0, 1), out=c)


ys, xs = np.mgrid[0:N, 0:N] + 0.5
main = [(2.0, N / 2)]
yv = N / 2
for k in range(1, 15):
    yv = np.clip(yv + rng.normal(0, 7), N * 0.38, N * 0.62)
    main.append((2 + k * (N - 4) / 14, yv))
main[-1] = (N - 2.0, N / 2)
_line(main, 2.6, 2.6)
for k in rng.choice(range(2, 13), 4, replace=False):
    bx, by = main[k]
    ang = rng.choice([-1, 1]) * rng.uniform(0.5, 1.1) + rng.uniform(-0.3, 0.3)
    pts = [(bx, by)]
    for _ in range(rng.integers(3, 6)):
        ang += rng.normal(0, 0.3)
        bx, by = bx + np.cos(ang) * 11, by + np.sin(ang) * 11
        pts.append((bx, by))
    _line(pts, 1.8, 0.7)
c = ndimage.gaussian_filter(c, 0.5)
c = np.clip(c * 1.3, 0, 1)
save("crack", c * np.clip((1 - np.abs(y)) / 0.15, 0, 1), circle=False)
# chip: irregular blob with a hard broken edge
blob = noise(10, 3) * 0.55 + (1 - r) * 0.8
save("chip", np.clip((blob - 0.62) / 0.04, 0, 1))
# dots: scattered round specks
d = np.zeros((N, N), np.float32)
for _ in range(38):
    cx, cy = rng.uniform(-0.8, 0.8, 2)
    rr = rng.uniform(0.03, 0.09)
    if np.hypot(cx, cy) + rr > 0.95:
        continue
    d = np.maximum(d, np.clip((rr - np.hypot(x - cx, y - cy)) / 0.015, 0, 1))
save("dots", d)
# grain: fine noise for texture breakup
save("grain", (noise(0.9, 4) > 0.55) * np.clip((1 - r) / 0.4, 0, 1) ** 0.7)
# scratch: a few long thin strokes
s = np.zeros((N, N), np.float32)
for _ in range(6):
    a0 = rng.uniform(-0.4, 0.4)
    off = rng.uniform(-0.5, 0.5)
    dd = np.abs((y - off) * np.cos(a0) - x * np.sin(a0))
    s = np.maximum(s, np.clip((0.012 - dd) / 0.008, 0, 1) * (np.abs(x) < rng.uniform(0.4, 0.9)))
save("scratch", s * (0.5 + 0.5 * noise(3, 5)))
# moss / leaf clump: soft cloudy shape
save("moss", np.clip((noise(5, 6) * 0.6 + (1 - r) * 0.7 - 0.55) / 0.12, 0, 1) * (0.7 + 0.3 * noise(1.5, 8)))
print(sorted(p.name for p in OUT.glob("*.png")))
# square: flat square tip for blocky hand-painted strokes (added after the others so their noise stays the same)
sq = np.maximum(np.abs(x), np.abs(y))
save("square", np.clip((0.92 - sq) / 0.05, 0, 1) * (0.85 + 0.15 * noise(2, 9)), circle=False)
