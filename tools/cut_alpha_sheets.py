"""Cut the 45 alpha sheets F gave on 01/01/2027 into library alphas.

    python tools/cut_alpha_sheets.py <folder with the sheets>

Sheets: 1_* strokes, 2_* chips, 3_* angular cracks, 4_* colour patches, 5_* paper grain,
06 to 09 dry strokes, 11 to 13 broken rock, 14 to 17 cracks with branches, 18 to 21 watercolour washes, 22 to 25 more grain,
26 the large gash (used in place of 12), 27 to 33 shaded cracks on a transparent ground (10 is a painted rock,
kept as a reference only), co_hep_1 to co_hep_4 straight narrow strokes,
dai_canh_me_1 to dai_canh_me_4 strips of chipped edge,
nut_lon_DUNG_NHE a frame full of cracks that F wants used lightly only: one library file, no material uses it,
mang_lon_MAC_DINH and mang_nut_SCALE_LON_NHE cracked slabs, to be laid large and light, nut_cheo_lon one large diagonal crack. They are only read. The small
star near (904, 904) of each sheet stays out of every cut."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from make_chisel_alphas import OUT, noise, ss  # noqa: E402


def load(folder, k):
    return np.asarray(Image.open(next(Path(folder).glob(f"{int(k):d}_*.png" if int(k) < 6 else f"{k}_*.png"))).convert("L"), np.float32) / 255


def save(name, a, size=None):
    im = Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8))
    (im.resize(size, Image.LANCZOS) if size else im).save(OUT / f"{name}.png", optimize=True)


def pieces(a, lo=.06, least=400):
    """Boxes of the separate shapes, without the star."""
    lab, n = nd.label(a > lo)
    for i, s in enumerate(nd.find_objects(lab), 1):
        m = lab[s] == i
        cy, cx = (s[0].start + s[0].stop) / 2, (s[1].start + s[1].stop) / 2
        if m.sum() >= least and not (abs(cx - 904) < 24 and abs(cy - 904) < 24 and m.sum() < 3000):
            yield s, a[s] * m


def strokes(a):
    """Three strokes; each also gives its loaded upper part and its dry lower part. The soft side had parallel bands:
    bristle lines break it up instead."""
    a = a.copy()
    a[870:940, 870:940] = 0
    got = []
    for s, p in sorted(pieces(a, .10, 20000), key=lambda q: q[0][1].start):
        h, w = p.shape
        y, x = np.mgrid[:h, :w]
        lines = noise(x / w * 2, y / h * 2, .05, 2, len(got) + 3, 18)
        q = nd.gaussian_filter(p, 2.0)
        p = np.minimum(p, 1) * ss(q + .7 * (lines - .5), .42, .72)
        got.append(p)
    n = 0
    for p in got:
        h, w = p.shape
        fade = ss(np.linspace(0, 1, h), 0, 1)[:, None]
        lines = noise(*np.meshgrid(np.arange(w) / w * 2, np.arange(h) / h * .2), .06, 2, 11 + n, 20)
        up = p[:int(h * .66)]
        end = np.linspace(1, 0, len(up))[:, None]
        low = p[int(h * .34):]
        start = np.linspace(0, 1, len(low))[:, None]
        for q in (p, up * ss(end - .45 * lines[:len(up)], .0, .05), low * ss(start - .25 * lines[:len(low)], .0, .05)):
            n += 1
            save(f"gouache_{n:02d}", q, (320, int(320 * q.shape[0] / q.shape[1])))
    return n


def chips(a):
    """Nine pieces, turned so that the side which lies on the edge is flat and at the top."""
    n = 0
    for s, p in sorted(pieces(a), key=lambda q: -q[1].astype(bool).sum()):
        p = np.pad(p, 60)
        m = p > .06
        # the long top side: between the leftmost and the rightmost corner of the upper half
        ys, xs = np.nonzero(m)
        up = ys < ys.min() + .5 * np.ptp(ys)
        l, r = np.argmin(np.where(up, xs, 9999)), np.argmax(np.where(up, xs, -1))
        ang = np.degrees(np.arctan2(float(ys[r]) - ys[l], float(xs[r]) - xs[l]))
        q = nd.rotate(p, ang, reshape=True, order=1)
        ys, xs = np.nonzero(q > .06)
        wide = np.array([np.ptp(xs[ys == j]) if (ys == j).any() else 0 for j in range(q.shape[0])])
        top = int(np.argmax(wide > .90 * wide.max()))
        ys = ys[ys >= top]
        q = q[top:ys.max() + 1, xs.min():xs.max() + 1]
        n += 1
        save(f"chip_corner_{n:02d}", q, (256, 256))
    return n


CRACKS = {                                                # main lines in sheet pixels; the thin side branches stay out
    1: [[(168, 60), (190, 155), (230, 328), (201, 518), (332, 758), (348, 962)], [(201, 518), (91, 699)]],
    2: [[(619, 68), (562, 295), (700, 521), (661, 760)], [(700, 521), (932, 640)], [(562, 295), (480, 359), (475, 433)]],
    3: [[(230, 328), (201, 518), (332, 758), (348, 962)]],
    4: [[(619, 68), (562, 295), (700, 521), (932, 640)]],
}


def cracks(a):
    for n, lines in CRACKS.items():
        from PIL import ImageDraw
        im = Image.new("L", (1024, 1024), 0)
        d = ImageDraw.Draw(im)
        for line in lines:
            d.line(line, fill=255, width=30, joint="curve")
            for x, y in line:
                d.ellipse([x - 15, y - 15, x + 15, y + 15], fill=255)
        v = ss(a, .48, .62) * (np.asarray(im) > 0)
        lab, _ = nd.label(v > .2)                         # only what hangs together with the line
        size = np.bincount(lab.ravel())
        size[0] = 0
        v = v * (lab == size.argmax())
        ys, xs = np.nonzero(v > .2)
        side = int(max(np.ptp(ys), np.ptp(xs)) * 1.06) + 8
        out = np.zeros((side, side))
        y0, x0 = ys.min(), xs.min()
        b = v[y0:ys.max() + 1, x0:xs.max() + 1]
        oy, ox = 4, (side - b.shape[1]) // 2
        out[oy:oy + b.shape[0], ox:ox + b.shape[1]] = b
        save(f"crack_angular_{n:02d}", out, (512, 512))
    return len(CRACKS)


def seamless(a, over):
    """Lay the right side over the left and the bottom over the top along the path where they differ least."""
    for _ in range(2):
        a = a.T
        w = a.shape[1] - over
        L, R = a[:, :over], a[:, w:]
        e = nd.gaussian_filter((L - R) ** 2, 2)
        j0 = e[:12].mean(0).argmin() if _ else e[0].argmin()
        e[0] = e[-1] = np.where(np.arange(over) == j0, 0, 9e6)          # the path ends where it began: this seam repeats too
        cost = e.copy()
        for i in range(1, len(e)):
            p = np.pad(cost[i - 1], 1, constant_values=9e9)
            cost[i] += np.minimum(np.minimum(p[:-2], p[1:-1]), p[2:])
        path = np.zeros(len(e), int)
        path[-1] = cost[-1].argmin()
        for i in range(len(e) - 2, -1, -1):
            j = path[i + 1]
            lo = max(j - 1, 0)
            path[i] = lo + cost[i, lo:j + 2].argmin()
        t = ss(np.arange(over)[None] - path[:, None], -5, 5)
        a = np.concatenate([R * (1 - t) + L * t, a[:, over:w]], 1)
    return a


def tight(a, lo=.08, pad=6):
    ys, xs = np.nonzero(nd.gaussian_filter(a, 1.5) > lo)
    return a[max(ys.min() - pad, 0):ys.max() + pad, max(xs.min() - pad, 0):xs.max() + pad]


def no_star(a):
    a = a.copy()
    a[870:940, 870:940] = 0
    return a


def dry_strokes(src, n):
    """Four strokes with real bristles, turned so that they run down the picture."""
    from scipy.interpolate import CubicSpline
    a = no_star(load(src, "06"))                          # the curved one is unrolled along its middle
    P = np.array([(120, 775), (330, 715), (530, 600), (690, 420), (760, 290), (800, 130)], float)
    t = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
    c = CubicSpline(t, P)
    s_ = np.linspace(t[-1], 0, 900)
    q, d = c(s_), c(s_, 1)
    d /= np.hypot(*d.T)[:, None]
    w = np.linspace(-150, 150, 300)
    roll = nd.map_coordinates(a, [q[:, 1:] + d[:, :1] * w, q[:, :1] - d[:, 1:] * w], order=1)
    for p in (roll, load(src, "07"), nd.rotate(no_star(load(src, "08")), 62, order=1), nd.rotate(no_star(load(src, "09")), 4, order=1)):
        n += 1
        p = tight(no_star(p) if p.shape == (1024, 1024) else p)
        p = np.clip(p / np.percentile(p[p > .3], 90), 0, 1)
        save(f"gouache_{n:02d}", p, (320, int(320 * p.shape[0] / p.shape[1])))
    return n


def straight_strokes(src):
    """Four straight narrow strokes: long patches with a clear edge."""
    for n in range(1, 5):
        a = np.asarray(Image.open(Path(src) / f"co_hep_{n}.png").convert("L"), np.float32) / 255
        a[:, 700:] = 0                                    # the star stands right of the stroke
        p = tight(a)
        save(f"gouache_straight_{n:02d}", np.clip(p / np.percentile(p[p > .3], 70), 0, 1), (160, int(160 * p.shape[0] / p.shape[1])))
    return 4


def edge_strips(src):
    """Strips of chipped edge, flat side on top, closed sideways; crumbs that float below the edge stay out. Two files like the cracks: brightness alone would lose
    the dark undersides."""
    for n in range(1, 5):
        a = np.asarray(Image.open(Path(src) / f"dai_canh_me_{n}.png").convert("L"), np.float32) / 255
        rows = np.flatnonzero((a[:640] > 12 / 255).mean(1) > .5)
        a = a[rows[0]:640]
        lab, _ = nd.label(a > 12 / 255, np.ones((3, 3)))
        a = a * nd.binary_dilation(lab == np.argmax(np.bincount(lab.ravel())[1:]) + 1, iterations=1)
        a = a[:np.flatnonzero((a > 12 / 255).any(1))[-1] + 4]
        b, w = 48, a.shape[1]                             # the last columns fade into what comes before the first
        t = np.linspace(0, 1, b)
        join = a[:, w - b:] * (1 - t) + a[:, :b] * t
        a = np.c_[join, a[:, b:w - b]]
        save(f"edge_strip_{n:02d}_shape", ss(nd.gaussian_filter(a, (.6, .6), mode=("nearest", "wrap")), 8 / 255, 20 / 255))
        save(f"edge_strip_{n:02d}_shade", a)
    return 4


def frame_cracks(src):
    """The dark gaps alone: no white patches, no hair-thin branches."""
    a = np.asarray(Image.open(Path(src) / "nut_lon_DUNG_NHE.png").convert("L"), np.float32) / 255
    v = ss(np.median(a) - a, .14, .34)
    core = nd.binary_opening(v > .5, np.ones((3, 3)))
    lab, _ = nd.label(core)
    size = np.bincount(lab.ravel())
    core &= size[lab] > 1800
    save("crack_frame_light_use", v * nd.gaussian_filter(nd.binary_dilation(core, iterations=3).astype(np.float32), 1))
    return 1


def slabs(src):
    """Cracked slabs round middle grey, without the slow change of light across the picture and without the star; the frame
    fades out, so its border never shows."""
    for n, f in enumerate(("mang_lon_MAC_DINH", "mang_nut_SCALE_LON_NHE"), 1):
        a = np.asarray(Image.open(Path(src) / f"{f}.png").convert("L"), np.float32) / 255
        bad = np.zeros(a.shape, bool)
        bad[870:940, 870:940] = True
        a = a[tuple(nd.distance_transform_edt(bad, return_distances=False, return_indices=True))]
        a = np.where(nd.binary_dilation(bad, iterations=3), nd.gaussian_filter(a, 6), a)
        a = a - nd.gaussian_filter(a, 160, mode="reflect")
        lo, hi = np.percentile(a, [1, 99])
        a = a / max(-lo, hi)
        save(f"stamp_slab_{n:02d}_shade", .5 + np.where(a < -.4, -.4 + (a + .4) * .35, a) * .45)     # the widest gaps are held back
        x = np.linspace(-1, 1, a.shape[0])
        save(f"stamp_slab_{n:02d}_shape", 1 - ss(np.maximum(abs(x[:, None]), abs(x[None])), .88, 1.0))
    return 2


def diagonal(src):
    """One large crack on a flat grey ground: its dark gap, with the lit lip along the wide part."""
    a = np.asarray(Image.open(Path(src) / "nut_cheo_lon.png").convert("L"), np.float32) / 255
    a[870:940, 870:940] = np.median(a)
    gap = np.median(a) - nd.gaussian_filter(a, 1) > .11
    lab, _ = nd.label(gap, np.ones((3, 3)))
    gap = lab == np.argmax(np.bincount(lab.ravel())[1:]) + 1
    wide = nd.binary_dilation(nd.binary_opening(gap, iterations=5), iterations=20)     # the lit lip lies along the wide part
    near = nd.distance_transform_edt(~gap)
    shape = np.where(wide, ss(26 - near, 0, 10), ss(8 - near, 0, 5))
    shape = nd.gaussian_filter(shape.astype(np.float32), 1.5)
    ys, xs = np.nonzero(shape > .05)
    box = (slice(max(ys.min() - 6, 0), ys.max() + 6), slice(max(xs.min() - 6, 0), xs.max() + 6))
    save("stamp_diagonal_01_shape", shape[box])
    save("stamp_diagonal_01_shade", (.5 + (a - np.median(a)) * np.where(a > np.median(a), .6, .9))[box])      # the lip stays soft
    return 1


def two_part(name, a):
    """A shaded picture on black as two alphas: _shape, where it lies, and _shade, how light it is round a middle grey.
    As one mask its dark grooves would count as background."""
    free = nd.label(a * 255 <= 14)[0]
    shape = free != free[0, 0]
    lab, _ = nd.label(shape)
    size = np.bincount(lab.ravel())
    size[0] = 0
    shape = nd.binary_fill_holes((size >= 60)[lab])
    mid = np.median(a[shape])
    near = nd.distance_transform_edt(~shape, return_distances=False, return_indices=True)
    shade = np.clip(a / mid / 2, 0, 1)[tuple(near)]       # 0.5 grey = the stone as it is; carried past the outline
    ys, xs = np.nonzero(shape)
    c = slice(max(ys.min() - 6, 0), ys.max() + 6), slice(max(xs.min() - 6, 0), xs.max() + 6)
    save(name + "_shape", nd.gaussian_filter(shape.astype(float), .8)[c])
    save(name + "_shade", shade[c])


def main_branch(shape):
    """The shape with its side branches gone: the way from the top tip to the bottom tip that keeps to the wide parts."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    m = shape > .5
    d = nd.distance_transform_edt(m)
    ys, xs = np.nonzero(m)
    num = -np.ones(m.shape, int)
    num[ys, xs] = np.arange(len(ys))
    I, J, W = [], [], []
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        y, x = ys + dy, xs + dx
        ok = (y < m.shape[0]) & (x >= 0) & (x < m.shape[1])
        j = np.where(ok, num[np.minimum(y, m.shape[0] - 1), np.clip(x, 0, m.shape[1] - 1)], -1)
        k = np.flatnonzero(j >= 0)
        I.append(k)
        J.append(j[k])
        W.append(np.hypot(dy, dx) / (d[ys[k], xs[k]] + d[ys[j[k]], xs[j[k]]]) ** 1.5)
    g = coo_matrix((np.concatenate(W), (np.concatenate(I), np.concatenate(J))), (len(ys), len(ys)))
    _, prev = dijkstra(g, directed=False, indices=int(ys.argmin()), return_predecessors=True)
    at, path = int(ys.argmax()), []
    while at >= 0:
        path.append(at)
        at = prev[at]
    on = np.zeros(m.shape, bool)
    on[ys[path], xs[path]] = True
    far, (iy, ix) = nd.distance_transform_edt(~on, return_indices=True)
    r = nd.maximum_filter(d, 5)[iy, ix]
    return shape * ss(r + 1.6 - far, 0, 1.2)


def shaded_cracks(src):
    """Cracks with their own shading: crack_main_* have the main branch only, crack_full_* all of them. 29 and 32, and 30 and
    31, are nearly the same picture: one of each is used."""
    n = 0
    for k in ("27", "28", "29", "31", "33"):
        im = np.asarray(Image.open(next(Path(src).glob(f"{k}_*.png"))).convert("RGBA"), np.float32) / 255
        al, L = im[..., 3].copy(), im[..., :3] @ [.299, .587, .114]
        star = np.zeros(al.shape, bool)
        star[862:946, 862:946] = True
        al[star] = ss(al[star], .72, .95)                 # the star is half transparent, the crack is not
        lab, _ = nd.label(nd.binary_dilation(al > .3, iterations=5))
        for i, c in sorted(enumerate(nd.find_objects(lab), 1), key=lambda q: (q[1][0].start // 300, q[1][1].start)):
            a = al[c] * (lab[c] == i)
            if (a > .5).sum() < 2000:
                continue
            n += 1
            near = nd.distance_transform_edt(a < .8, return_distances=False, return_indices=True)
            shade = np.clip(L[c] / (110 / 255) / 2, 0, 1)[tuple(near)]
            for name, v in (("full", a), ("main", main_branch(a))):
                ys, xs = np.nonzero(v > .05)
                b = slice(max(ys.min() - 3, 0), ys.max() + 4), slice(max(xs.min() - 3, 0), xs.max() + 4)
                save(f"crack_{name}_{n:02d}_shape", v[b])
                save(f"crack_{name}_{n:02d}_shade", shade[b])
    return n


def library_only(src):
    """Kept in the library to choose from; the chiselled rock material does not use them."""
    for name, k in (("gash_01", "26"), ("break_01", "11"), ("rubble_01", "13")):
        two_part(f"stamp_{name}", no_star(load(src, k)))
    n = 0
    for _, p in sorted(pieces(load(src, "13"), .12, 700), key=lambda q: -q[1].astype(bool).sum()):
        if n < 12 and p.astype(bool).sum() < 30000:       # not the heap in the middle
            n += 1
            save(f"rock_chip_{n:02d}", np.pad(p, 4))
    for i, k in enumerate(("14", "15", "16"), 1):
        v = ss(no_star(load(src, k)), .30, .52)           # the glow round the lines goes
        save(f"crack_branching_{i:02d}", tight(v))
    save("crack_net", seamless(ss(load(src, "17")[:860, :860], .14, .42), 120), (768, 768))
    for i, k in enumerate(("18", "19", "20", "21"), 1):
        p = seamless(load(src, k)[:860, :860], 160)
        p = p - nd.gaussian_filter(p, 120, mode="wrap") * .8
        lo, hi = np.percentile(p, [1, 99.5])
        save(f"wash_{i:02d}", ((p - lo) / (hi - lo)).clip(0, 1) ** .8, (768, 768))
    return n


def patches(a):
    p = seamless(a[:860, :860], 200)
    p = p - nd.gaussian_filter(p, 150, mode="wrap") * .8       # the large light and dark areas would show as repeats
    lo, hi = np.percentile(p, [1, 99])
    save("paint_patches", (p - lo) / (hi - lo), (1024, 1024))


def grain(a, name="paper_grain", tile=None, large=10):
    """Specks on black become light and dark round a middle grey, so they leave the colour below as it is on average."""
    g = a[:tile, :tile] if tile else seamless(a[:860, :860], 60)
    g = np.sqrt(np.clip(g, 0, 1))
    g = nd.gaussian_filter(g, .6, mode="wrap") - nd.gaussian_filter(g, large, mode="wrap")
    save(name, .5 + np.clip(g / g.std() * .17, -.5, .5))


if __name__ == "__main__":
    for p in OUT.glob("*.png"):
        if p.stem.startswith(("gouache_", "chip_corner_", "crack_angular_", "rock_", "stamp_", "edge_strip_", "crack_main_", "crack_full_")):
            p.unlink()
    src = sys.argv[1]
    print(dry_strokes(src, strokes(load(src, 1))), chips(load(src, 2)), cracks(load(src, 3)), library_only(src), shaded_cracks(src), straight_strokes(src), edge_strips(src), frame_cracks(src), slabs(src), diagonal(src))
    patches(load(src, 4))
    grain(load(src, 5))
    grain(load(src, "22"), "paper_fibre")
    fine = load(src, "23")
    print("23 repeats every 512:", round(float(np.corrcoef(fine[:512, :512].ravel(), fine[:512, 512:].ravel())[0, 1]), 3))
    grain(fine, "grain_fine", tile=512)
    grain(load(src, "24"), "grain_clustered", large=24)
    grain(load(src, "25"), "grain_cloudy", large=60)
    f = OUT / "credits.json"
    cr = json.loads(f.read_text(encoding="utf-8"))
    names = {"gouache_straight_": "Nét cọ thẳng, hẹp", "gouache_": "Nét cọ màu bột", "chip_corner_": "Mẻ góc", "edge_strip_": "Dải cạnh đá mẻ", "crack_angular_": "Vết nứt gãy khúc",
             "paint_patches": "Mảng màu cọ dọc", "paper_grain": "Hạt giấy", "paper_fibre": "Giấy có sợi",
             "grain_fine": "Hạt mịn", "grain_clustered": "Hạt cụm", "grain_cloudy": "Hạt loang mây", "stamp_gash_": "Vết nứt lớn", "stamp_break_": "Mảng đá vỡ",
             "stamp_rubble_": "Đống đá vụn", "stamp_diagonal_": "Vết nứt chéo lớn", "stamp_slab_": "Mảng đá nứt, phóng lớn, dùng nhẹ", "rock_chip_": "Đá vụn", "crack_main_": "Vết nứt khối, nhánh chính", "crack_full_": "Vết nứt khối, đủ nhánh",
             "crack_branching_": "Vết nứt phân nhánh",
             "crack_net": "Vết nứt lưới", "crack_frame_light_use": "Nứt lớn cả khung, chỉ dùng nhẹ", "wash_": "Loang màu nước"}
    cr = {k: v for k, v in cr.items() if not k.startswith(tuple(names))}
    for p in sorted(OUT.glob("*.png")):
        for k, label in names.items():
            if p.stem.startswith(k):
                n = p.stem[len(k):]
                cr[p.stem] = {"author": "F (sheet given 01/01/2027, cut by tools/cut_alpha_sheets.py)", "license": "owner",
                              "source": "supplied", "url": "", "label": (label + " " + n.replace("_shape", ", hình").replace("_shade", ", sáng tối").lstrip("0")) if n else label}
                break
    f.write_text(json.dumps(cr, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
