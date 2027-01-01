"""Cut the soft clumps for the rim of painted grass out of F's picture `mang_phu_rong_1.png` (white on black).

    python tools/import_grass_rim.py <folder with the picture> [--sheet out.png] [--out folder]

Seven clumps, each as `_shade` (light and dark inside, the border thins out: this is what melts grass into stone) and `_shape` (the same
clump, dense). Clumps 01 to 04 are the wide piece of the picture, 05 to 07 the small one; the later ones of each are pulled a little
out of shape, so a row does not repeat. Mirrored copies are not saved, the brush field `flip` makes them. These are the clumps of
the rim F approved on block M5 (01/01/2027), there called co_rong_* and co_nho_*."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_grass_brushes import OUT, disk, load, ss  # noqa: E402

CLOVER = [(238, 520, 488, 625), (560, 690, 515, 690), (640, 830, 560, 745)]      # drawn clover in the wide piece: x0, x1, y0, y1
RIM = 0.05                                                                       # share of the side that fades to nothing


def blur(a, s):
    return nd.gaussian_filter(np.asarray(a, np.float32), s, mode="mirror", truncate=4)


def clean(a, clover):
    """Grey levels without the clover drawings and calmer inside; the inside as a mask's depth in pixels."""
    m = nd.binary_fill_holes(nd.binary_closing(a > 60, iterations=5))
    d = nd.distance_transform_edt(m)
    if clover:
        c = blur(nd.grey_closing(a, footprint=disk(20)), 9)
        w = np.zeros_like(a)
        for x0, x1, y0, y1 in clover:
            w[y0:y1, x0:x1] = 1
        a = a + (c - a) * blur(w, 14) * ss(d, 2, 12) * ss(c - a, 6, 26) * .9
    f = blur(a * m, 13) / np.maximum(blur(m, 13), .05)
    k = ss(d, 10, 34) * .72
    return a * (1 - k) + f * k, d


def pieces(a, wide):
    t, d = clean(a, CLOVER if wide else ())
    lo, hi = np.percentile(t[d > 12], [3, 98])
    tone = np.where(d > 0, np.clip((t - lo) / (hi - lo), 0, 1), 0)
    inner = ss(d, 3, 22)
    shade = t / t.max() * (1 - inner) * .75 + (.12 + .88 * tone) * inner
    lab, _ = nd.label(nd.binary_opening(t > 60, iterations=9))                   # the clump itself, not the loose bits round it
    core = lab == np.bincount(lab.ravel())[1:].argmax() + 1
    touch, _ = nd.label(t > 50)
    near = nd.binary_dilation(core, iterations=26) & (touch == np.bincount(touch[core]).argmax())
    near = nd.binary_dilation(near, iterations=3)
    shape = blur(ss(t, 50, 120) * blur(near, 2) * (.42 + .58 * ss(d, 1, 30)), 2.2 if wide else 1.5)
    return shape, blur(shade * near, 3.2 if wide else 4)


def pull(a, k):
    """A soft pull out of shape, another one for each k."""
    if k == 0:
        return a
    r = np.random.default_rng(60 + k)
    h, w = a.shape

    def wave():
        v = nd.gaussian_filter(r.normal(size=(h, w)), w * .17)
        return v / np.abs(v).max()

    y, x = np.mgrid[:h, :w].astype(np.float32)
    sx, sy = r.uniform(.94, 1.1), r.uniform(.72, .95) if k % 2 else r.uniform(1., 1.12)
    px = (x - w / 2) * sx + w / 2 + w * .085 * wave()
    py = (y - h / 2) * sy + h / 2 + w * .085 * wave()
    return nd.map_coordinates(a, [py, px], order=1)


def square(a, side):
    """Centred in a square; the last pixels fade out, so no dab shows a straight border."""
    ys, xs = np.nonzero(a > 40 / 255)
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    half = max(np.ptp(xs), np.ptp(ys)) / 2 + 10
    step = 2 * half / side
    g = (np.arange(side) - side / 2) * step
    if step > 1:
        a = blur(a, max(.35 * step - .1, .01))
    v = nd.map_coordinates(a, np.meshgrid(g + cy, g + cx, indexing="ij"), order=1 if step > 1 else 3).clip(0, 1)
    e = np.minimum(np.arange(side), np.arange(side)[::-1]) / side
    e = ss(e, 0, RIM)
    return v * np.minimum.outer(e, e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--sheet")
    ap.add_argument("--out", help="write the pictures here and leave the library alone")
    o = ap.parse_args()
    a = load(Path(o.folder) / "mang_phu_rong_1.png")
    a = a * ss(a, 46, 92)                                                        # grey smudges round the pieces
    lab, n = nd.label(nd.maximum_filter(a > 60, 9))
    big = np.argsort(-nd.sum(a > 60, lab, range(1, n + 1)))[:2] + 1
    made = []
    for wide, i, turns, side in ((True, big[0], 4, 512), (False, big[1], 3, 256)):
        for k in range(turns):
            made.append([square(pull(v, k), side) for v in pieces(a * (lab == i), wide)])
    out = Path(o.out) if o.out else OUT
    out.mkdir(parents=True, exist_ok=True)
    f = out / "credits.json"
    cr = json.loads(f.read_text("utf-8")) if f.is_file() else {}
    for i, pair in enumerate(made, 1):
        for part, v, what in zip(("shape", "shade"), pair, ("đặc", "mỏng")):
            name = f"grass_rim_{i:02d}_{part}"
            Image.fromarray((v * 255 + .5).astype(np.uint8)).save(out / f"{name}.png", optimize=True)
            cr[name] = {"author": "F (picture given 01/01/2027, cut by tools/import_grass_rim.py)", "license": "owner",
                        "source": "supplied", "url": "", "label": f"Viền cỏ mềm {i}, {what}"}
        print(f"grass_rim_{i:02d}", f"{pair[0].shape[0]}px", *(f"{v.mean():.2f}" for v in pair))
    f.write_text(json.dumps(cr, indent=2, ensure_ascii=False), "utf-8")
    if o.sheet:
        t = 240
        im = Image.new("L", (t * len(made), t * 2), 40)
        for i, pair in enumerate(made):
            for j, v in enumerate(pair):
                im.paste(Image.fromarray((v * 255).astype(np.uint8)).resize((t - 6, t - 6), Image.LANCZOS), (i * t, j * t))
        im.save(o.sheet)


if __name__ == "__main__":
    sys.exit(main())
