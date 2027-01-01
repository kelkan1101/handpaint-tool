"""Split the seven rock sheets F gave on 01/01/2027 into three library alphas each.

    python tools/import_rock_sheets.py <folder with the sheets> [--sheet out.png] [--out folder]

  _khe   the dark gaps, white on black: a brush tip for a dark stone colour
  _sang  the light lines, white on black: a brush tip for a light stone colour, thin
  _xam   the whole sheet round middle grey (128 = the stone stays as it is): a `picture` for the chisel_stamp layer.
         As a brush tip it would paint a grey square

The slow change of light across a sheet and the star of the image tool (near 903, 903) are taken out. The gaps run to the border of
the sheets, so the outermost pixels fade to nothing (to middle grey in _xam): no dab ends in a straight cut."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_grass_brushes import OUT, ss  # noqa: E402

CRACK, BEVEL = .06, .03                                   # share of the side that fades; bevelled sheets have their light close to the border
SHEETS = {                                                # file: name, label, fade
    "mang_lon_MAC_DINH": ("van_da_mang_lon", "Vân đá: mảng lớn", CRACK),
    "nut_cheo_lon": ("van_da_nut_cheo", "Vân đá: nứt chéo lớn", CRACK),
    "mat_da_vat_canh": ("van_da_mat_vat_canh", "Vân đá: mặt vát cạnh", BEVEL),
    "mang_nut_SCALE_LON_NHE": ("van_da_mang_nut", "Vân đá: mảng nứt (phóng lớn, dùng nhẹ)", CRACK),
    "nut_lon_DUNG_NHE": ("van_da_nut_day", "Vân đá: nứt dày (dùng nhẹ)", CRACK),
    "lop_da_1_bac_DUNG_IT": ("van_da_lop_1_bac", "Vân đá: lớp 1 bậc (dùng ít)", BEVEL),
    "lop_da_3_bac_DUNG_IT": ("van_da_lop_nhieu_bac", "Vân đá: lớp nhiều bậc (dùng ít)", BEVEL),
}
PARTS = {"khe": "khe tối", "sang": "nét sáng", "xam": "cả tấm, nền xám"}


def without_star(g):
    y, x = np.mgrid[:g.shape[0], :g.shape[1]]
    bad = (x - 903) ** 2 + (y - 903) ** 2 <= 34 ** 2
    near = g[tuple(nd.distance_transform_edt(bad, return_distances=False, return_indices=True))]
    return np.where(bad, nd.gaussian_filter(near, 9), g)


def ground(g):
    """The stone without its lines: a wide median, taken on a small copy, made smooth."""
    n = g.shape[0] // 8
    small = nd.median_filter(np.asarray(Image.fromarray(g.astype(np.float32)).resize((n, n), Image.BOX)), 31, mode="nearest")
    return nd.gaussian_filter(np.asarray(Image.fromarray(small).resize(g.shape[::-1], Image.BICUBIC)), 40)


def rim(n, share):
    e = ss(np.minimum(np.arange(n), np.arange(n)[::-1]) / n, 0, share)
    return np.minimum.outer(e, e)


def split(f, fade):
    g = np.asarray(Image.open(f).convert("L"), np.float32)
    if f.stem == "nut_lon_DUNG_NHE":                      # flat ground and no star on this one
        d = g - np.median(g)
    else:
        g = without_star(g)
        d = g - ground(g)

    def part(v, lo, top):
        return np.clip((v - lo) / max(np.percentile(v, top) - lo, 1), 0, 1) * 255

    r = rim(g.shape[0], fade)
    return {"khe": part(-d, 12, 99) * r, "sang": part(d, 10, 99.5) * r, "xam": 128 + d * r}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--sheet")
    ap.add_argument("--out", help="write the pictures here and leave the library alone")
    o = ap.parse_args()
    out = Path(o.out) if o.out else OUT
    out.mkdir(parents=True, exist_ok=True)
    f = out / "credits.json"
    cr = json.loads(f.read_text("utf-8")) if f.is_file() else {}
    t, im = 240, Image.new("L", (240 * len(SHEETS), 240 * len(PARTS)), 60)
    for i, (src, (name, label, fade)) in enumerate(SHEETS.items()):
        made = split(Path(o.folder) / f"{src}.png", fade)
        for j, (part, what) in enumerate(PARTS.items()):
            p = Image.fromarray(np.clip(made[part] + .5, 0, 255).astype(np.uint8))
            p.save(out / f"{name}_{part}.png", optimize=True)
            cr[f"{name}_{part}"] = {"author": "F (picture given 01/01/2027, cut by tools/import_rock_sheets.py)", "license": "owner",
                                    "source": "supplied", "url": "", "label": f"{label}, {what}"}
            im.paste(p.resize((t - 6, t - 6), Image.LANCZOS), (i * t, j * t))
        print(name)
    f.write_text(json.dumps(cr, indent=2, ensure_ascii=False), "utf-8")
    if o.sheet:
        im.save(o.sheet)


if __name__ == "__main__":
    sys.exit(main())
