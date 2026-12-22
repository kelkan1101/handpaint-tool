"""Pull a 7-role palette from a reference picture (hp palette extract).

Steps: drop the flat background (the colour along the picture border), group the remaining
pixels into colours with k-means in Lab, take the biggest colour family as the material and
order it from dark to light into the roles. Colours of another hue (moss on stone, say) come
back as accents, so they can go on a paint layer instead of into the material.
"""
from __future__ import annotations

import numpy as np

from .project import HPError

ROLES = ["base", "light", "shadow", "edge", "cavity", "ink", "wear"]


def _srgb_to_lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


_M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
_WHITE = np.array([0.95047, 1.0, 1.08883])


def rgb_to_lab(rgb):
    xyz = _srgb_to_lin(rgb) @ _M.T / _WHITE
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def lab_to_rgb(lab):
    fy = (lab[..., 0] + 16) / 116
    fx, fz = fy + lab[..., 1] / 500, fy - lab[..., 2] / 200
    f = np.stack([fx, fy, fz], -1)
    xyz = np.where(f ** 3 > 0.008856, f ** 3, (f - 16 / 116) / 7.787) * _WHITE
    return np.clip(_lin_to_srgb(xyz @ np.linalg.inv(_M).T), 0, 1)


def to_hex(rgb):
    r, g, b = (int(round(float(x) * 255)) for x in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _kmeans(x, k, iters=25, seed=0):
    rng = np.random.default_rng(seed)
    # k-means++ start
    c = [x[rng.integers(len(x))]]
    for _ in range(1, k):
        d = np.min(((x[:, None, :] - np.array(c)[None]) ** 2).sum(-1), 1)
        if d.sum() <= 1e-9:        # fewer distinct colours than k (flat painted pictures)
            break
        c.append(x[rng.choice(len(x), p=d / d.sum())])
    c = np.array(c)
    k = len(c)
    for _ in range(iters):
        lab = ((x[:, None, :] - c[None]) ** 2).sum(-1).argmin(1)
        new = np.array([x[lab == i].mean(0) if (lab == i).any() else c[i] for i in range(k)])
        if np.allclose(new, c, atol=1e-3):
            break
        c = new
    lab = ((x[:, None, :] - c[None]) ** 2).sum(-1).argmin(1)
    return c, np.bincount(lab, minlength=k)


def extract(path, k: int = 12, crop=None, max_px: int = 40000) -> dict:
    from PIL import Image

    try:
        im = Image.open(path).convert("RGB")
    except Exception as ex:  # noqa: BLE001
        raise HPError("bad_image", f"cannot read image: {ex}") from None
    if crop:
        x0, y0, x1, y1 = crop
        im = im.crop((x0, y0, x1, y1))
    a = np.asarray(im, np.float32) / 255.0
    H, W = a.shape[:2]
    lab = rgb_to_lab(a)
    # background: the colour along the border, if the border is mostly one colour
    border = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    bg = np.median(border, 0)
    spread = np.median(np.linalg.norm(border - bg, axis=-1))
    keep = np.ones((H, W), bool)
    bg_removed = False
    if spread < 8:
        # background-like: near the border colour, or as grey as it within a wide lightness band
        # (gradients, vignettes, a grey cast shadow); keep only what touches the border
        from scipy import ndimage

        chroma_px = np.hypot(lab[..., 1], lab[..., 2])
        bg_chroma = float(np.hypot(bg[1], bg[2]))
        like = (np.linalg.norm(lab - bg, axis=-1) < 14) | (
            (np.abs(chroma_px - bg_chroma) < 5) & (np.abs(lab[..., 0] - bg[0]) < 28))
        comp, n = ndimage.label(like)
        edge_ids = np.unique(np.concatenate([comp[0], comp[-1], comp[:, 0], comp[:, -1]]))
        edge_ids = edge_ids[edge_ids > 0]
        keep = ~np.isin(comp, edge_ids)
        bg_removed = True
    px = lab[keep]
    if len(px) < 200:
        raise HPError("bad_image", "too few pixels left after removing the background; pass --crop")
    if len(px) > max_px:
        px = px[np.random.default_rng(1).choice(len(px), max_px, replace=False)]
    cent, cnt = _kmeans(px, k)
    w = cnt / cnt.sum()
    L, A, B = cent[:, 0], cent[:, 1], cent[:, 2]
    chroma = np.hypot(A, B)
    hue = np.degrees(np.arctan2(B, A)) % 360
    ink_like = L < 22
    cand = np.where(~ink_like)[0]
    # biggest family: the heaviest colour plus everything near its hue or nearly grey
    main = cand[np.argmax(w[cand])]
    dh = np.abs((hue - hue[main] + 180) % 360 - 180)
    grey_main = chroma[main] < 8
    # small colours must sit close in hue (moss on sandstone is only ~20 degrees away)
    near = np.where(w < 0.08, 13, 35)
    fam = [i for i in cand if (dh[i] < near[i] and chroma[i] >= 5) or grey_main or i == main]
    acc = [i for i in cand if i not in fam and w[i] > 0.004 and chroma[i] >= 8]
    fam = sorted(fam, key=lambda i: L[i])
    fw = w[fam] / w[fam].sum()
    fl = L[fam]
    # weighted lightness quantiles of the family
    order = np.argsort(fl)
    cum = np.cumsum(fw[order])

    def at(q):
        return fam[order[min(np.searchsorted(cum, q), len(order) - 1)]]

    def mix(idx, q_lo, q_hi):
        sel = [i for i in fam if q_lo <= _rank(i) <= q_hi] or [idx]
        ww = w[sel]
        return (cent[sel] * ww[:, None]).sum(0) / ww.sum()

    rank = {fam[order[j]]: (cum[j] - fw[order[j]] / 2) for j in range(len(order))}
    _rank = rank.get
    # references are painted with light and shade already, so the material colour is the
    # lit side (upper middle); the shade layers in the stack make the dark sides again
    base = mix(main, 0.5, 0.8)
    light = mix(at(0.88), 0.82, 0.96)
    shadow = mix(at(0.28), 0.15, 0.42)
    top = cent[fam[order[-1]]].copy()
    edge = np.array([max(top[0], light[0] + 6), top[1] * 0.8, top[2] * 0.8])
    dark = cent[fam[order[0]]].copy()
    cavity = np.array([min(dark[0], shadow[0] - 12), dark[1], dark[2]])
    if ink_like.any() and w[ink_like].sum() > 0.003:
        ii = np.where(ink_like)[0]
        ink = (cent[ii] * w[ii, None]).sum(0) / w[ii].sum()
    else:
        ink = np.array([max(min(cavity[0] - 14, 20), 8), cavity[1] * 0.7, cavity[2] * 0.7])
    wear = base * 0.5 + light * 0.5
    wear[1:] *= 0.75
    # keep the roles in order from dark to light so the generators read them right
    light[0] = max(light[0], base[0] + 6)
    shadow[0] = min(shadow[0], base[0] - 10)
    cavity[0] = min(cavity[0], shadow[0] - 8)
    roles = {"base": base, "light": light, "shadow": shadow, "edge": edge, "cavity": cavity,
             "ink": ink, "wear": wear}
    pal = {r: to_hex(lab_to_rgb(v)) for r, v in roles.items()}
    accents = [{"color": to_hex(lab_to_rgb(cent[i])), "share": round(float(w[i]), 3),
                "hue_deg": round(float(hue[i]))} for i in sorted(acc, key=lambda i: -w[i])]
    clusters = [{"color": to_hex(lab_to_rgb(cent[i])), "share": round(float(w[i]), 3),
                 "lightness": round(float(L[i]), 1), "family": bool(i in fam)}
                for i in np.argsort(-w)]
    return {"palette": pal, "accents": accents, "clusters": clusters,
            "background_removed": bg_removed, "pixels_used": int(len(px)), "size": [W, H]}


def swatch(result, out_path, ref_path=None, crop=None):
    """Picture of the palette roles and accents, with the reference beside it if given."""
    from PIL import Image, ImageDraw

    sw, pad = 110, 12
    roles = ROLES
    acc = result["accents"][:4]
    h = 2 * (sw + 30) + pad
    ref = None
    if ref_path:
        ref = Image.open(ref_path).convert("RGB")
        if crop:
            ref = ref.crop(tuple(crop))
        ref = ref.resize((int(ref.width * h / ref.height), h))
    W = (ref.width + pad if ref else 0) + 4 * (sw + pad) + pad
    img = Image.new("RGB", (W, h), (52, 52, 52))
    x0 = 0
    if ref:
        img.paste(ref, (0, 0))
        x0 = ref.width + pad
    d = ImageDraw.Draw(img)
    items = [(r, result["palette"][r]) for r in roles] + [("accent", a["color"]) for a in acc]
    for n, (label, col) in enumerate(items[:8]):
        cx = x0 + pad + (n % 4) * (sw + pad)
        cy = pad // 2 + (n // 4) * (sw + 30)
        d.rectangle([cx, cy, cx + sw, cy + sw], fill=col)
        d.text((cx, cy + sw + 4), f"{label} {col}", fill=(235, 235, 235))
    img.save(out_path)
    return str(out_path)
