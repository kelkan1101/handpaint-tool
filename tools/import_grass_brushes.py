"""Turn the grass pictures F separated (white on black) into library alphas.

    python tools/import_grass_brushes.py <folder with the pictures> [--sheet out.png]

Each piece gives two files, like the cracks: `_shape` (the silhouette, solid inside, for laying a mass in one colour) and
`_shade` (how light each clump is inside the silhouette, for a lighter colour on top). Small drawings inside a patch, such as clover
leaves, are left out of `_shade`, so that a patch reads as a mass. The grey smudges round a patch and the small star of the
image tool stay out of every cut. The pictures are only read."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as nd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "alphas"
SOLID = 62                                                # grey level where grass begins; smudges lie below it

# picture -> pieces: (name, a pixel inside or near the piece, side of the saved square, Vietnamese label, options)
#   without  pixel of a loose bit to leave out          line   [(x, y), ...] parts a tuft from its neighbours
#   scatter  all pieces of the picture, each about equally light; the star and dots below this many pixels stay out
#   fill     holes up to this many pixels belong to the piece (900)
#   drawn    True: leaves and flowers stay in `_shade`  solid  (from, to) grey levels of the border
PICTURES = {
    "mang_phu_rong_1": [
        ("grass_cover_01", (520, 540), 1024, "Cỏ mảng phủ rộng", {}),
        ("grass_cover_02", (740, 260), 512, "Cỏ mảng phủ nhỏ", {"without": (655, 326)}),      # it would show up in every dab
        ("grass_sprig_01", (253, 678), 256, "Nhánh cỏ lẻ", {}),
    ],
    "cum_co_dai_2": [
        ("grass_long_01", (520, 540), 1024, "Cụm cỏ dài", {"drawn": True, "solid": (22, 66)}),
        ("grass_tuft_01", (300, 740), 384, "Bụi cỏ thấp", {"drawn": True, "solid": (40, 84), "line": [
            (180, 672), (190, 672), (222, 698), (250, 712), (262, 706), (245, 690), (228, 670), (232, 666), (258, 680),
            (272, 692), (262, 670), (238, 640), (243, 636), (266, 660), (283, 692), (288, 670), (296, 655), (300, 660),
            (296, 690), (300, 705), (310, 690), (331, 670), (333, 674), (316, 700), (312, 722), (325, 704), (345, 692),
            (360, 680), (388, 665), (390, 669), (372, 684), (352, 708), (348, 716), (370, 705), (374, 708), (366, 722),
            (380, 710), (383, 713), (374, 728), (402, 724), (404, 745), (375, 800), (185, 800), (190, 740), (215, 722),
            (200, 715), (184, 700)]}),
        ("grass_tuft_02", (570, 760), 512, "Bụi cỏ xoè", {"drawn": True, "solid": (30, 70), "line": [
            (392, 752), (408, 706), (440, 705), (462, 718), (490, 730), (480, 697), (500, 698), (474, 676), (490, 678),
            (495, 674), (518, 690), (500, 650), (473, 603), (478, 602), (498, 630), (520, 668), (530, 686), (527, 644),
            (531, 650), (541, 690), (552, 688), (572, 664), (560, 644), (531, 616), (535, 616), (560, 636), (573, 654),
            (582, 648), (592, 615), (605, 590), (610, 588), (604, 612), (592, 645), (583, 680), (588, 690), (592, 682),
            (606, 667), (604, 676), (597, 694), (612, 676), (632, 660), (640, 636), (662, 618), (662, 622), (652, 640),
            (640, 665), (630, 690), (622, 710), (640, 684), (660, 664), (690, 648), (716, 641), (712, 646), (690, 656),
            (668, 676), (650, 700), (645, 715), (658, 704), (652, 722), (668, 716), (688, 709), (686, 716), (700, 722),
            (745, 705), (748, 711), (728, 728), (762, 744), (764, 800), (710, 862), (440, 862), (404, 800)]}),
    ],
    "mang_co_ba_la_3": [("clover_patch_01", (520, 480), 1024, "Mảng cỏ ba lá", {"drawn": True, "solid": (34, 70)})],
    "bui_la_hoa_4": [("leaf_flower_01", (520, 560), 1024, "Bụi lá và hoa", {"drawn": True, "solid": (30, 68)})],
    "bui_co_don_5": [("grass_tuft_03", (500, 560), 640, "Bụi cỏ đơn", {"drawn": True, "solid": (16, 84)})],
    "bui_co_ba_la_6": [("grass_clover_01", (520, 560), 1024, "Bụi cỏ có ba lá", {"drawn": True, "solid": (20, 66)})],
    "rai_co_ba_la_7": [
        ("clover_scatter_01", (609, 527), 1024, "Rải cỏ ba lá", {"drawn": True, "solid": (26, 46), "scatter": 200}),
        ("clover_leaf_01", (386, 885), 256, "Lá cỏ ba lá 1", {"drawn": True, "solid": (30, 60)}),
        ("clover_leaf_02", (105, 561), 256, "Lá cỏ ba lá 2", {"drawn": True, "solid": (40, 90)}),
        ("clover_leaf_03", (786, 426), 256, "Lá cỏ bốn lá 1", {"drawn": True, "solid": (40, 90)}),
        ("clover_leaf_04", (520, 815), 256, "Lá cỏ bốn lá 2", {"drawn": True, "solid": (30, 60)}),
    ],
    "rai_la_nhon_8": [
        ("leaf_scatter_01", (508, 516), 1024, "Rải lá nhọn", {"drawn": True, "solid": (22, 48), "scatter": 200, "fill": 40}),
        ("leaf_point_01", (306, 793), 256, "Bụi lá nhọn 1", {"drawn": True, "solid": (26, 66), "fill": 40}),
        ("leaf_point_02", (282, 596), 256, "Bụi lá nhọn 2", {"drawn": True, "solid": (26, 66), "fill": 40}),
        ("leaf_point_03", (743, 818), 256, "Bụi lá nhọn 3", {"drawn": True, "solid": (26, 66), "fill": 40}),
        ("leaf_point_04", (213, 266), 256, "Bụi lá nhọn 4", {"drawn": True, "solid": (26, 66), "fill": 40}),
    ],
}


def ss(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def load(f):
    """Grey 0..255 on black. A transparent picture is laid on black first."""
    im = Image.open(f)
    if "A" in im.getbands() or "transparency" in im.info:
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, (0, 0, 0, 255)), im)
    a = np.asarray(im.convert("L"), np.float32)
    edge = np.r_[a[0], a[-1], a[:, 0], a[:, -1]]
    if np.median(edge) > 24:
        raise SystemExit(f"{Path(f).name}: the ground is not black (grey {np.median(edge):.0f})")
    return a


def labels(a, solid):
    """Separate pieces: what touches, or nearly touches, is one piece."""
    lab, _ = nd.label(nd.binary_dilation(a > solid, iterations=2))
    return lab * (a > solid)


def cut(a, at, side, opt):
    x, y = at
    if "without" in opt:
        lab, _ = nd.label(a > 40)
        a = np.where(nd.binary_dilation(lab == lab[opt["without"][::-1]], iterations=3) & (lab != lab[y, x]), 0, a)
    if "line" in opt:
        im = Image.new("L", a.shape[::-1], 0)
        ImageDraw.Draw(im).polygon(opt["line"], fill=255)
        a = a * (np.asarray(im.filter(ImageFilter.GaussianBlur(1.2)), np.float32) / 255)
    lab = labels(a, min(SOLID, sum(opt.get("solid", (62, 62))) / 2))
    if "scatter" in opt:
        lab, _ = nd.label(a > opt["solid"][0])
        size = np.bincount(lab.ravel())
        size[[0, lab[904, 904]]] = 0
        keep = (size >= opt["scatter"])[lab]
        top = nd.gaussian_filter(nd.maximum_filter(np.where(keep, a, 0), 31), 9)      # how light the leaves are round here
        a = a * nd.binary_dilation(keep, iterations=2) * np.clip(200 / np.maximum(top, 1), 1, 2.6)
        lab = keep.astype(int)
    d = (np.mgrid[:a.shape[0], :a.shape[1]] - np.array([y, x])[:, None, None]) ** 2
    k = lab.ravel()[np.where(lab > 0, d.sum(0), 1e12).argmin()]
    m = lab == k
    near = nd.binary_dilation(m, iterations=6 if opt.get("drawn") else 3) & ((lab == k) | (lab == 0))
    p = a * near
    ys, xs = np.nonzero(m)
    p = p[ys.min() - 3:ys.max() + 4, xs.min() - 3:xs.max() + 4]
    n = int(max(p.shape) * 1.05) + 2                      # a free rim, so no blade is cut by the square
    sq = np.zeros((n, n), np.float32)
    oy, ox = (n - p.shape[0]) // 2, (n - p.shape[1]) // 2
    sq[oy:oy + p.shape[0], ox:ox + p.shape[1]] = p
    return np.asarray(Image.fromarray(sq).resize((side, side), Image.LANCZOS)).clip(0, 255), side / n


def shape_shade(p, scale, opt):
    """Made after the picture has its final size, so the border is crisp also where it was enlarged."""
    shape = ss(p, *opt.get("solid", (44, 76)))
    core = nd.binary_fill_holes(shape > .5)
    lab, n = nd.label(core & (shape < .97))               # small dark holes inside the patch belong to it
    if n:
        size = np.bincount(lab.ravel())
        fill = np.isin(lab, np.flatnonzero(size < opt.get("fill", 900) * scale ** 2)) & (lab > 0)
        shape = np.maximum(shape, nd.gaussian_filter(nd.binary_dilation(fill).astype(np.float32), .6) * core)
    if opt.get("drawn"):                                  # an accent: leaves, flowers and single blades are the point of it
        lo, hi = np.percentile(p[shape > .9], [2, 99])
        return shape, np.clip((p - lo * .6) / (hi - lo * .6), 0, 1) * shape
    k = np.sqrt(scale) if scale > 1 else scale
    j = nd.distance_transform_edt(~(shape > .9), return_distances=False, return_indices=True)
    wide = p[tuple(j)]                                    # outside, the nearest grass goes on: the border keeps its own tone
    full = nd.grey_closing(wide, footprint=disk(max(3, round(10 * k))))
    full = nd.gaussian_filter(full, 4 * k)
    drawn = nd.gaussian_filter(ss(full - wide, 14, 34), 1.2 * k)        # thin dark things on lighter grass: leaves, gaps
    tone = wide * (1 - drawn) + full * drawn
    tone = nd.median_filter(tone, size=2 * max(1, round(2 * k)) + 1)
    lo, hi = np.percentile(tone[shape > .9], [1, 99])
    return shape, np.clip((tone - lo) / (hi - lo), 0, 1) * shape


def disk(r):
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


def save(name, a):
    Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8)).save(OUT / f"{name}.png", optimize=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--sheet")
    o = ap.parse_args()
    cr = json.loads((OUT / "credits.json").read_text("utf-8"))
    made = []
    for pic, pieces in PICTURES.items():
        a = load(Path(o.folder) / f"{pic}.png")
        for name, at, side, label, opt in pieces:
            p, scale = cut(a, at, side, opt)
            shape, shade = shape_shade(p, scale, opt)
            for part, v, what in (("shape", shape, "hình"), ("shade", shade, "độ sáng")):
                save(f"{name}_{part}", v)
                cr[f"{name}_{part}"] = {"author": "F (picture given 01/01/2027, cut by tools/import_grass_brushes.py)", "license": "owner",
                                        "source": "supplied", "url": "", "label": f"{label}, {what}"}
            made.append((name, shape, shade))
            print(name, f"{side}px", f"scale {scale:.2f}", f"cover {shape.mean():.2f}")
    (OUT / "credits.json").write_text(json.dumps(cr, indent=2, ensure_ascii=False), "utf-8")
    if o.sheet:
        t = 240
        im = Image.new("L", (t * len(made), t * 2), 40)
        for i, (_, *pair) in enumerate(made):
            for j, v in enumerate(pair):
                im.paste(Image.fromarray((v * 255).astype(np.uint8)).resize((t - 6, t - 6), Image.LANCZOS), (i * t, j * t))
        im.save(o.sheet)


if __name__ == "__main__":
    sys.exit(main())
