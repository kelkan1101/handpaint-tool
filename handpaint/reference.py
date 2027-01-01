"""Reference picture -> smart material (0.1.6): `hp ref analyze | draft | compare`.

The loop an agent (Claude through the MCP server or the CLI) runs:
  1. analyze   read a material picture: palette roles of the main material, how much its value and colour
               drift (large and fine), grain direction, and every accent colour group (rust, moss, dirt,
               dust, stain) with its share, patch size, specks and streaks. Writes a sheet picture.
  2. draft     put a first layer stack for one material of a baked project from that analysis: palette,
               colour drift, brush breakup, form light, cavity, edge highlight, and one weathering layer
               (generators rust / moss / dirt) per accent group. One undo step. --save-as keeps it as a
               smart material for other models.
  3. compare   evaluate the stack and measure the material's texels against the picture: palette
               lightness steps, colour, value spread, accent shares. Returns a score, per-metric numbers and
               hints that name the layer and parameter to change, plus a side-by-side picture.
The agent looks at both pictures, changes layers (layer_update), runs compare again, and saves the result
with `hp smart save-from` when it is right. Nothing here calls a model or needs an API key.

Sizes in the picture are turned into metres with `size_m`: how many metres the picture shows across
(default 1.0 for a material swatch or tile).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np

from .palette_extract import _kmeans, lab_to_rgb, rgb_to_lab, to_hex
from .project import HPError

ROLES = ["base", "light", "shadow", "edge", "cavity", "ink", "wear"]
MAX_SIDE = 512


# ------------------------------------------------------------------ helpers
def _load(path, crop=None):
    from PIL import Image

    try:
        im = Image.open(path)
    except Exception as ex:  # noqa: BLE001
        raise HPError("bad_image", f"cannot read image: {ex}") from None
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (128, 128, 128, 255))
        bg.alpha_composite(im)
        alpha = np.asarray(im, np.uint8)[..., 3] > 16
        im = bg.convert("RGB")
    else:
        im = im.convert("RGB")
        alpha = None
    if crop:
        x0, y0, x1, y1 = (int(v) for v in crop)
        im = im.crop((x0, y0, x1, y1))
        if alpha is not None:
            alpha = alpha[y0:y1, x0:x1]
    s = MAX_SIDE / max(im.size)
    if s < 1:
        im = im.resize((max(8, int(im.width * s)), max(8, int(im.height * s))), Image.LANCZOS)
        if alpha is not None:
            alpha = np.asarray(Image.fromarray(alpha.astype(np.uint8) * 255).resize(im.size), np.uint8) > 127
    return np.asarray(im, np.float32) / 255.0, alpha


def _keep(lab, alpha):
    """Pixels of the material: under the alpha, or not the flat background a swatch or ball sits on."""
    from scipy import ndimage as ndi

    H, W = lab.shape[:2]
    if alpha is not None:
        return alpha, False
    border = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    bg = np.median(border, 0)
    if np.median(np.linalg.norm(border - bg, axis=-1)) < 8:
        like = np.linalg.norm(lab - bg, axis=-1) < 12
        comp, _n = ndi.label(like)
        edge_ids = np.unique(np.concatenate([comp[0], comp[-1], comp[:, 0], comp[:, -1]]))
        bgm = np.isin(comp, edge_ids[edge_ids > 0])
        if 0.05 < bgm.mean() < 0.9:
            return ~bgm, True
    return np.ones((H, W), bool), False


def _hue(a, b):
    return float(np.degrees(np.arctan2(b, a)) % 360)


def _ac_ratio(m):
    """Autocorrelation half-length down / across: > 1 means shapes taller than wide (streaks)."""
    x = m.astype(np.float32) - m.mean()
    if x.std() < 1e-6:
        return 1.0
    f = np.fft.fft2(x)
    ac = np.real(np.fft.ifft2(np.abs(f) ** 2))
    ac /= ac[0, 0]
    H, W = m.shape

    def half(v):
        i = np.argmax(v < 0.5)
        return max(int(i), 1)
    return round(half(ac[: H // 2, 0]) / half(ac[0, : W // 2]), 2)


def _feature_frac(L):
    """Typical feature size of a lightness image, as a fraction of its width (spectral centroid)."""
    x = L - L.mean()
    P = np.abs(np.fft.rfft2(x)) ** 2
    H, W = L.shape
    fy = np.fft.fftfreq(H)[:, None]
    fx = np.fft.rfftfreq(W)[None, :]
    f = np.sqrt(fx ** 2 + fy ** 2)
    ok = f > 1.5 / max(H, W)
    if not ok.any() or P[ok].sum() <= 0:
        return 0.25
    fc = float((P[ok] * f[ok]).sum() / P[ok].sum())
    return float(np.clip(0.5 / max(fc, 1e-4) / W, 0.005, 1.0))


def _role_colors(lab_px):
    """7 palette roles from the main material's pixels (Lab), ordered dark to light."""
    L = lab_px[:, 0]
    o = np.argsort(L)
    n = len(o)

    def band(q0, q1):
        s = lab_px[o[int(q0 * (n - 1)): max(int(q1 * (n - 1)), int(q0 * (n - 1)) + 1)]]
        return s.mean(0)
    base = band(0.45, 0.75)
    light = band(0.80, 0.95)
    shadow = band(0.12, 0.35)
    edge = band(0.97, 1.0)
    cavity = band(0.0, 0.04)
    light[0] = max(light[0], base[0] + 6)
    shadow[0] = min(shadow[0], base[0] - 10)
    cavity[0] = min(cavity[0], shadow[0] - 8)
    edge[0] = max(edge[0], light[0] + 4)
    edge[1:] *= 0.8
    ink = np.array([max(min(cavity[0] - 14, 20), 8), cavity[1] * 0.7, cavity[2] * 0.7])
    wear = base * 0.5 + light * 0.5
    wear[1:] *= 0.75
    return {"base": base, "light": light, "shadow": shadow, "edge": edge, "cavity": cavity, "ink": ink,
            "wear": wear}


def _kind(lab, main_lab):
    L, a, b = (float(v) for v in lab)
    C = float(np.hypot(a, b))
    h = _hue(a, b)
    Lm = float(main_lab[0])
    Cm = float(np.hypot(main_lab[1], main_lab[2]))
    # rust: orange-brown; on grey metal even a dull brown reads as rust
    if 22 <= h <= 78 and L <= 72 and (C >= 16 or (Cm < 8 and C >= 7)):
        return "rust"
    if 88 <= h <= 170 and C >= 10:
        return "moss"
    if L > Lm + 8 and C < 14:
        return "dust"
    if 35 <= h <= 100 and L < Lm:
        return "dirt"
    return "stain"


# ------------------------------------------------------------------ analyze
def analyze(path, crop=None, size_m: float = 1.0, k: int = 10, sheet_out=None) -> dict:
    from scipy import ndimage as ndi

    rgb, alpha = _load(path, crop)
    H, W = rgb.shape[:2]
    lab = rgb_to_lab(rgb)
    keep, bg_removed = _keep(lab, alpha)
    px = lab[keep]
    if len(px) < 400:
        raise HPError("bad_image", "too few pixels in the picture (or under its alpha); pass a bigger crop")
    rng = np.random.default_rng(3)
    samp = px[rng.choice(len(px), min(len(px), 30000), replace=False)]
    cent, _ = _kmeans(samp, k)
    k = len(cent)
    lbl = np.full((H, W), -1, np.int32)
    lbl[keep] = ((px[:, None, :] - cent[None]) ** 2).sum(-1).argmin(1)
    cnt = np.bincount(lbl[keep], minlength=k).astype(np.float64)
    w = cnt / cnt.sum()
    ab = cent[:, 1:]
    ink_like = cent[:, 0] < 20
    cand = [i for i in range(k) if not ink_like[i]] or list(range(k))
    main = max(cand, key=lambda i: w[i])
    # family: clusters whose colour (a, b) sits near the main colour; lightness may differ a lot
    fam = [i for i in cand if np.linalg.norm(ab[i] - ab[main]) < 12 + 0.25 * np.hypot(*ab[main])]
    fam_mask = np.isin(lbl, fam)
    roles = _role_colors(lab[fam_mask])
    main_lab = roles["base"]

    # accent groups: pixels whose colour (a, b) stands out from the main material, clustered on their own
    # (a k-means over the whole picture blends a few rust spots into the grey metal around them)
    fam_ab = lab[fam_mask][:, 1:]
    mu = np.median(fam_ab, 0)
    dist = np.linalg.norm(lab[..., 1:] - mu, axis=-1)
    spread = float(np.percentile(np.linalg.norm(fam_ab - mu, axis=-1), 90))
    out_mask = keep & (dist > max(9.0, 1.8 * spread)) & (lab[..., 0] >= 20)
    groups_px = []
    if out_mask.mean() >= 0.004:
        opx = lab[out_mask]
        kk = int(min(4, max(1, len(opx) // 400)))
        oc, ocnt = _kmeans(opx[rng.choice(len(opx), min(len(opx), 20000), replace=False)], kk)
        kk = len(oc)
        olbl = ((opx[:, None, :] - oc[None]) ** 2).sum(-1).argmin(1)
        merged = []
        for i in np.argsort(-np.bincount(olbl, minlength=kk)):
            for g in merged:
                if np.linalg.norm(oc[i, 1:] - oc[g[0], 1:]) < 14:
                    g.append(int(i))
                    break
            else:
                merged.append([int(i)])
        idx = np.zeros((H, W), np.int32) - 1
        idx[out_mask] = olbl
        for g in merged:
            m = np.isin(idx, g) & out_mask
            if m[keep].mean() >= 0.003:
                groups_px.append(m)
    accents = []
    for m in groups_px:
        share = float(m[keep].mean())
        gl = lab[m]
        dg = dist[m]
        strong = gl[dg >= np.median(dg)]          # the clear middle of the spots, not their blended rims
        mean = strong.mean(0)
        main_c = float(np.hypot(main_lab[1], main_lab[2]))
        dh = abs((_hue(mean[1], mean[2]) - _hue(main_lab[1], main_lab[2]) + 180) % 360 - 180)
        if main_c >= 8 and dh < 15:
            continue    # same hue, only lighter or more saturated: light and shade of the main material
        Ls = np.sort(strong[:, 0])
        dark = strong[strong[:, 0] <= Ls[int(0.2 * (len(Ls) - 1))]].mean(0)
        bright = gl[gl[:, 0] >= np.percentile(gl[:, 0], 80)].mean(0)
        mo = ndi.binary_opening(m, iterations=1)
        comp, n = ndi.label(mo)
        sizes = ndi.sum(mo, comp, range(1, n + 1)) if n else np.zeros(0)
        tiny = int((sizes < max(6, 2e-4 * H * W)).sum()) if n else 0
        big = sizes[sizes >= max(6, 2e-4 * H * W)]
        patch_frac = float(np.sqrt((big ** 2).sum() / max(big.sum(), 1)) / W) if len(big) else 0.02
        kind = _kind(mean, main_lab)
        accents.append({
            "kind": kind, "share": round(share, 4),
            "color": to_hex(lab_to_rgb(mean)), "color_core": to_hex(lab_to_rgb(dark)),
            "color_halo": to_hex(lab_to_rgb(bright)),
            "hue_deg": round(_hue(mean[1], mean[2])), "chroma": round(float(np.hypot(mean[1], mean[2])), 1),
            "lightness": round(float(mean[0]), 1),
            "patches": int(len(big)), "specks": tiny,
            "speck_ratio": round(tiny / max(n, 1), 2),
            "patch_m": round(patch_frac * size_m, 3),
            "streak_ratio": _ac_ratio(m),
            "_mask": m,
        })

    # value drift of the main material: large (blurred) and fine (detail)
    Lf = np.where(fam_mask, lab[..., 0], float(main_lab[0]))
    large = ndi.gaussian_filter(Lf, max(W / 24, 2))
    fine = Lf - ndi.gaussian_filter(Lf, 2.0)
    C = np.hypot(lab[..., 1], lab[..., 2])
    gy, gx = np.gradient(ndi.gaussian_filter(Lf, 1.5))
    jxx, jyy = float((gx ** 2)[fam_mask].mean()), float((gy ** 2)[fam_mask].mean())
    coh = abs(jxx - jyy) / max(jxx + jyy, 1e-6)
    grain = "none" if coh < 0.25 else ("vertical" if jxx > jyy else "horizontal")
    ink_share = float((lab[..., 0] < 20)[keep].mean())
    out = {
        "ok": True, "image": str(path), "size": [W, H], "size_m": size_m, "background_removed": bg_removed,
        "palette": {r: to_hex(lab_to_rgb(v)) for r, v in roles.items()},
        "main_share": round(float(fam_mask[keep].mean()), 3),
        "value": {"lightness": round(float(main_lab[0]), 1),
                  "spread_large": round(float(large[fam_mask].std()), 2),
                  "spread_fine": round(float(fine[fam_mask].std()), 2),
                  "chroma_spread": round(float(C[fam_mask].std()), 2),
                  "feature_large_m": round(_feature_frac(large) * size_m, 3),
                  "feature_fine_m": round(_feature_frac(fine) * size_m, 3)},
        "grain": grain, "grain_strength": round(coh, 2),
        "ink_share": round(ink_share, 3),
        "accents": [{k2: v for k2, v in a.items() if not k2.startswith("_")} for a in accents],
        "clusters": [{"color": to_hex(lab_to_rgb(cent[i])), "share": round(float(w[i]), 3),
                      "main": i in fam} for i in np.argsort(-w)],
    }
    sug = []
    if ink_share > 0.01:
        sug.append(f"dark ink lines cover {ink_share:.0%} of the picture: run lineart_generate and add a lineart "
                   "layer; if they draw stones or planks, set a joint pattern first (pattern_set flagstone / ashlar)")
    if grain != "none":
        sug.append(f"{grain} grain: brush_breakup direction is set from it; for wood or bark add a pbr_import of a "
                   "matching FieldKit texture (hp01_wood_*) with projection triplanar under the light layers")
    if not accents:
        sug.append("no accent colour found: the picture is one material; wear, rust or moss come only if you add "
                   "them (generators rust / moss / dirt)")
    sug.append("look at the reference and the compare picture yourself: shapes (cracks, joints, strokes) are not "
               "measured, only colours, value spread and accent shares")
    out["suggestions"] = sug
    if sheet_out:
        out["sheet"] = str(_sheet(rgb, out, accents, Path(sheet_out)))
    return out


def _sheet(rgb, res, accents, path: Path):
    from PIL import Image, ImageDraw

    T = 256
    ref = Image.fromarray((rgb * 255).astype(np.uint8)).resize((T, T))
    n = len(accents)
    Wd = T * (2 + max(n, 0))
    im = Image.new("RGB", (Wd, T + 40), (40, 40, 40))
    im.paste(ref, (0, 0))
    d = ImageDraw.Draw(im)
    d.text((4, T + 4), "reference", fill=(230, 230, 230))
    # palette roles
    x0 = T
    for i, r in enumerate(ROLES):
        c = res["palette"][r]
        d.rectangle([x0, i * T // 7, x0 + T, (i + 1) * T // 7], fill=c)
        d.text((x0 + 6, i * T // 7 + 6), f"{r} {c}", fill=(255, 255, 255) if r in ("shadow", "cavity", "ink") else (0, 0, 0))
    d.text((x0 + 4, T + 4), f"main {res['main_share']:.0%}  grain {res['grain']}", fill=(230, 230, 230))
    for j, a in enumerate(accents):
        m = Image.fromarray((a["_mask"] * 255).astype(np.uint8)).resize((T, T))
        tile = Image.new("RGB", (T, T), (20, 20, 20))
        tile.paste(Image.new("RGB", (T, T), a["color"]), (0, 0), m)
        im.paste(tile, (T * (2 + j), 0))
        d.text((T * (2 + j) + 4, T + 4), f"{a['kind']} {a['share']:.0%} patch {a['patch_m']}m streak {a['streak_ratio']}",
               fill=(230, 230, 230))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


# ------------------------------------------------------------------ draft
def _clamp(v, lo, hi):
    return float(min(max(v, lo), hi))


def draft_layers(an: dict, material: str, max_accents: int = 3) -> tuple[dict, list[dict]]:
    """Palette + layer specs (type, name, params, blend, opacity, mask) for one material from an analysis."""
    v = an["value"]
    m = {"material": material}
    vertical = an.get("grain") == "vertical"
    layers = [
        {"type": "base_palette", "name": "ref base"},
        {"type": "color_variation", "name": "ref colour drift",
         "params": {"scale": _clamp(v["feature_large_m"], 0.08, 2.0),
                    "value_amount": _clamp(v["spread_large"] / 100 * 1.6, 0.02, 0.2),
                    "sat_amount": _clamp(v["chroma_spread"] / 60, 0.03, 0.25), "hue_amount": 0.008}},
        {"type": "brush_breakup", "name": "ref fine detail",
         "params": {"scale": _clamp(v["feature_fine_m"], 0.008, 0.12),
                    "amount": _clamp(v["spread_fine"] / 100 * 1.4, 0.02, 0.14),
                    "direction": "vertical" if vertical else "horizontal",
                    "length": 8.0 if an.get("grain") != "none" else 3.0}},
        {"type": "form_light", "name": "ref form light",
         "params": {"light_dir": [-0.2, -0.3, 1.0], "shadow_amount": 0.6, "light_amount": 0.5}},
        {"type": "cavity", "name": "ref cavity", "opacity": 0.6},
        {"type": "edge_highlight", "name": "ref edge", "opacity": 0.5},
    ]
    for a in [a for a in an["accents"] if a["share"] >= 0.01][:max_accents]:
        gen = {"rust": "rust", "moss": "moss", "dirt": "dirt", "dust": "dirt", "stain": "dirt"}[a["kind"]]
        rec = {"gen": gen, "material": material,
               "coverage": _clamp(a["share"] * (1.8 if gen == "rust" else 1.3), 0.02, 0.7),
               "patch": _clamp(a["patch_m"], 0.05, 1.5), "color": a["color"],
               "color_core": a["color_core"], "color_halo": a["color_halo"]}
        if gen == "rust":
            rec["streaks"] = _clamp((a["streak_ratio"] - 1.0) * 1.5, 0.0, 0.9)
            rec["speckles"] = _clamp(a["speck_ratio"] * 1.2, 0.0, 0.9)
        if a["kind"] == "dust":
            rec.update({"cavity": 0.2, "bottom": 0.2, "top": 0.6, "streaks": 0.0})
        if a["kind"] == "stain":
            rec.update({"shape_texture": None, "streaks": 0.0})
        layers.append({"type": "image", "name": f"ref {a['kind']} {a['color']}",
                       "params": {"kind": "rgba", "recipe": rec}})
    for l in layers:
        l["mask"] = copy.deepcopy(m)
    return dict(an["palette"]), layers


def draft(project, set_name: str, material: str, image=None, analysis=None, crop=None, size_m=1.0,
          replace=False, max_accents=3, save_as=None, label=None, force=False, fit_steps=2) -> dict:
    from .generators import regen
    from .stack import Stack

    project.require_draft()
    an = analysis or analyze(image, crop=crop, size_m=size_m)
    st = Stack(project, set_name)
    mats = st.materials()
    if material not in mats:
        raise HPError("unknown_material", f"'{material}' is not a material of set '{set_name}'", known=mats)
    if st.data is None:
        st.init("empty")
    prev = copy.deepcopy(st.data)
    pal, specs = draft_layers(an, material, max_accents=max_accents)
    if replace:
        st.data["layers"] = [l for l in st.data["layers"] if (l.get("mask") or {}).get("material") != material]
    st.data.setdefault("palettes", {})[material] = pal
    ids = []
    for s in specs:
        lay = st._new_layer(s["type"], name=s["name"], params=s.get("params"), opacity=s.get("opacity"),
                            mask=s["mask"])
        ids.append(lay["id"] if isinstance(lay, dict) else st.data["layers"][-1]["id"])
    for l in st.data["layers"]:
        if l["id"] in ids and l["type"] == "image" and not l["params"].get("file"):
            l["params"]["file"] = f"images/gen/{l['id']}.png"
    h0 = _hist_numbers(st)
    st._save(f"reference draft ({material})", prev)
    gen_ids = [l["id"] for l in st.data["layers"] if l["id"] in ids and l["type"] == "image"]
    generated = regen(project, set_name, gen_ids) if gen_ids else []
    fit = None
    if fit_steps:
        fit = _fit_palette(project, set_name, material, an, image, crop, fit_steps)
    _squash_history(Stack(project, set_name), h0, prev, f"reference draft ({material})")
    out = {"ok": True, "set": set_name, "material": material, "palette": pal, "layers": ids,
           "generated": generated, "fit": fit, "analysis": {k: v for k, v in an.items() if k not in ("clusters",)}}
    if save_as:
        from . import smart
        out["smart"] = smart.save_from(project, set_name, save_as, label=label,
                                       description=f"from reference {Path(str(an.get('image', ''))).name}",
                                       force=force)
    return out


def _hist_numbers(st):
    return {int(f.stem) for f in st.hist_dir.glob("*.json") if f.stem.isdigit()} if st.hist_dir.is_dir() else set()


def _squash_history(st, before: set, prev, op):
    """Make the draft and its palette fit one undo step: keep the last new history entry, pointed at the stack
    as it was before the draft."""
    new = sorted(_hist_numbers(st) - before)
    if len(new) < 2:
        return
    last = st.hist_dir / f"{new[-1]:04d}.json"
    e = json.loads(last.read_text(encoding="utf-8"))
    e["op"], e["before"] = op, prev
    for n in new[:-1]:
        (st.hist_dir / f"{n:04d}.json").unlink()
    last.write_text(json.dumps(e, ensure_ascii=False) + "\n", encoding="utf-8")


def _texels(project, set_name, material, st):
    from .cli import _evaluate
    from .maps import Bakes
    from PIL import Image

    mats = st.materials()
    alb, _ = _evaluate(project, st)
    B = Bakes(project.bake_dir(set_name), mats)
    sel = (B.material_index() == mats.index(material)) & (B.raw("id")[..., :3].sum(-1) > 0.02)
    tex = np.asarray(Image.open(alb).convert("RGB"), np.float32) / 255
    return rgb_to_lab(tex[sel]), alb


def _fit_palette(project, set_name, material, an, image, crop, steps):
    """Move the material's palette so the evaluated texture matches the picture's middle tone, colour strength
    and contrast (the light, shade and cavity layers darken and lighten it, so the raw picture colours land off).
    The picture's lightness steps are the target; accent layers keep their colours. One undo step."""
    from .palette_extract import _srgb_to_lin  # noqa: F401  (keeps the colour helpers in one place)
    from .stack import Stack

    rrgb, ralpha = _load(image, crop) if image else (None, None)
    if rrgb is None:
        return None
    rl = rgb_to_lab(rrgb)
    rk, _ = _keep(rl, ralpha)
    rlab = rl[rk]
    acc_cols = [rgb_to_lab(np.array([[_h(a["color"])]]))[0, 0] for a in an["accents"]]
    if acc_cols:   # the main material only: drop picture pixels nearest an accent colour
        ref_main = rgb_to_lab(np.array([[_h(an["palette"]["base"])]]))[0, 0]
        cols = np.array([ref_main] + acc_cols)
        rlab = rlab[((rlab[:, None, :] - cols[None]) ** 2).sum(-1).argmin(1) == 0]
    st = Stack(project, set_name)
    prev = copy.deepcopy(st.data)
    log = []
    for _ in range(int(steps)):
        tlab, _alb = _texels(project, set_name, material, st)
        if acc_cols:
            tm = rgb_to_lab(np.array([[_h(st.data["palettes"][material]["base"])]]))[0, 0]
            cols = np.array([tm] + acc_cols)
            tlab = tlab[((tlab[:, None, :] - cols[None]) ** 2).sum(-1).argmin(1) == 0]
        dmid = float(np.median(tlab[:, 0]) - np.median(rlab[:, 0]))
        cr = float(np.hypot(rlab[:, 1], rlab[:, 2]).mean()) / max(float(np.hypot(tlab[:, 1], tlab[:, 2]).mean()), 1)
        sr = float(np.percentile(rlab[:, 0], 90) - np.percentile(rlab[:, 0], 10))
        stt = float(np.percentile(tlab[:, 0], 90) - np.percentile(tlab[:, 0], 10))
        kr = float(np.clip(sr / max(stt, 1.0), 0.7, 1.5)) ** 0.7
        pal = st.data["palettes"][material]
        bl = rgb_to_lab(np.array([[_h(pal["base"])]]))[0, 0][0]
        for role in ("base", "light", "shadow", "edge", "cavity", "wear", "ink"):
            c = rgb_to_lab(np.array([[_h(pal[role])]]))[0, 0]
            c[0] = bl + (c[0] - bl) * kr - dmid * 0.9
            c[1:] *= float(np.clip(cr, 0.6, 1.6)) ** 0.8
            c[0] = float(np.clip(c[0], 3, 98))
            pal[role] = to_hex(lab_to_rgb(c))
        log.append({"mid_L_diff": round(dmid, 1), "chroma_ratio": round(cr, 2), "contrast_ratio": round(kr, 2)})
    st._save(f"reference fit palette ({material})", prev)
    return {"steps": log, "palette": dict(st.data["palettes"][material])}


# ------------------------------------------------------------------ compare
def _quant_colors(lab_px, qs=(0.1, 0.3, 0.5, 0.7, 0.9)):
    o = np.argsort(lab_px[:, 0])
    n = len(o)
    res = []
    for q in qs:
        lo, hi = int(max(q - 0.08, 0) * (n - 1)), int(min(q + 0.08, 1) * (n - 1))
        res.append(lab_px[o[lo:hi + 1]].mean(0))
    return np.array(res)


_LUM = np.array([0.299, 0.587, 0.114])


def _steps4(v):
    """Four tones of a set of luminances, light to dark (1D k-means)."""
    c = np.quantile(v, [0.95, 0.65, 0.35, 0.08])
    v = np.sort(v)
    for _ in range(40):
        cut = np.searchsorted(v, (c[:-1] + c[1:])[::-1] / 2)
        new = np.array([x.mean() if len(x) else c[3 - i] for i, x in enumerate(np.split(v, cut))])[::-1]
        if np.allclose(new, c, atol=1e-5):
            break
        c = new
    return c


def _line_width(L, ok, height, edge):
    """Mean width of the thin dark lines, as a share of the object's height in pixels; None when there are none."""
    from scipy import ndimage as ndi
    s = max(0.012 * height, 1.5)
    w = ndi.gaussian_filter(ok.astype(np.float32), s)
    around = ndi.gaussian_filter(L * ok, s) / np.maximum(w, 1e-3)
    line = ok & (L < 0.84 * around) & (ndi.distance_transform_edt(np.pad(ok, 1))[1:-1, 1:-1] > edge)
    d = ndi.distance_transform_edt(line)
    mid = line & (d >= ndi.maximum_filter(d, 3) - 1e-3) & (d < 0.02 * height)
    if mid.sum() < 30:
        return None
    return float((2 * d[mid] - 1).mean() / height)


def _tone_metrics(rrgb, rkeep, tex, sel, project, B):
    """Light steps and line width of the picture against the texels seen from the four sides."""
    from scipy import ndimage as ndi
    Lr = rrgb @ _LUM
    lab = rgb_to_lab(rrgb)
    hue = np.arctan2(lab[..., 2], lab[..., 1])
    main = np.median(hue[rkeep])
    keep = rkeep & ((np.abs(np.angle(np.exp(1j * (hue - main)))) < 0.7) | (np.hypot(lab[..., 1], lab[..., 2]) < 6))      # not the grass
    ys = np.nonzero(rkeep)[0]
    hr = float(ys.max() - ys.min() + 1)
    flat = keep & (ndi.gaussian_gradient_magnitude(Lr, 1.5) < 0.02) & (ndi.distance_transform_edt(rkeep) > 0.01 * hr)
    N, Lt = B.normal(), tex @ _LUM
    ao = B.scalar("ao") if B.has("ao") else np.ones_like(Lt)
    seen = sel & (N[..., 2] > -0.3) & (ao > 0.3)
    if flat.sum() < 200 or seen.sum() < 200:
        return None
    a, b = _steps4(Lr[flat][:: max(1, flat.sum() // 200000)]), _steps4(Lt[seen][:: max(1, seen.sum() // 200000)])
    size = project.data["mesh"].get("size") or project.data["mesh"].get("bbox_size")
    P = B.raw("position")[..., :3] * np.array(size, np.float32)
    d = np.linalg.norm(P[:, 1:] - P[:, :-1], axis=-1)[sel[:, 1:] & sel[:, :-1]]
    ht = float(size[2]) / max(float(np.median(d)), 1e-6)   # the object's height in texels
    wr, wt = _line_width(Lr, keep, hr, 0.02 * hr), _line_width(Lt, sel, ht, 3)
    pc = lambda w: None if w is None else round(100 * w, 2)  # noqa: E731
    return {"tone_steps": {"ref": [round(float(x / a[0]), 3) for x in a], "texture": [round(float(x / b[0]), 3) for x in b]},
            "top_tone": {"ref": round(float(a[0]), 3), "texture": round(float(b[0]), 3)},
            "line_width_pct_of_height": {"ref": pc(wr), "texture": pc(wt)}}


def _tone_hints(m, layers):
    gens = {(l["params"].get("recipe") or {}).get("gen"): l["id"] for l in layers if l["type"] == "image"}
    out = []
    a, b = m["tone_steps"]["ref"], m["tone_steps"]["texture"]
    for i, n in ((1, "second"), (2, "third"), (3, "darkest")):
        if abs(b[i] - a[i]) > 0.05:
            role = {1: "base", 2: "shadow", 3: "cavity"}[i]
            how = f"palette {role}" if "chisel_light" in gens else "palette shadow / form_light shadow_amount"
            out.append(f"the {n} light step is {b[i]:.2f} of the top against {a[i]:.2f} in the picture: "
                       f"{'darken' if b[i] > a[i] else 'lighten'} {how}")
    wr, wt = m["line_width_pct_of_height"]["ref"], m["line_width_pct_of_height"]["texture"]
    if wr and wt and not 0.67 < wt / wr < 1.5:
        at = next((f"layer {gens[g]} recipe width" for g in ("chisel_grooves", "chisel_facets", "std_line") if g in gens), "the line layers' width")
        out.append(f"dark lines are {wt:.2f}% of the height against {wr:.2f}% in the picture: {'lower' if wt > wr else 'raise'} {at}")
    return out


def compare(project, set_name: str, material: str, image, crop=None, size_m=1.0, out_png=None,
            evaluate=True) -> dict:
    from PIL import Image
    from .maps import Bakes
    from .stack import Stack

    an = analyze(image, crop=crop, size_m=size_m)
    st = Stack(project, set_name)
    st.ensure()
    mats = st.materials()
    if material not in mats:
        raise HPError("unknown_material", f"'{material}' is not a material of set '{set_name}'", known=mats)
    alb = project.root / "cache" / set_name / "albedo.png"
    if evaluate or not alb.is_file():
        from .cli import _evaluate
        alb, _ = _evaluate(project, st)
    B = Bakes(project.bake_dir(set_name), mats)
    sel = (B.material_index() == mats.index(material)) & (B.raw("id")[..., :3].sum(-1) > 0.02)
    tex = np.asarray(Image.open(alb).convert("RGB"), np.float32) / 255
    if tex.shape[:2] != sel.shape:
        tex = np.asarray(Image.open(alb).convert("RGB").resize(sel.shape[::-1]), np.float32) / 255
    tlab = rgb_to_lab(tex[sel])
    rrgb, ralpha = _load(image, crop)
    rlab_img = rgb_to_lab(rrgb)
    rkeep, _bg = _keep(rlab_img, ralpha)
    rlab = rlab_img[rkeep]

    qr, qt = _quant_colors(rlab), _quant_colors(tlab)
    dE = np.linalg.norm(qr - qt, axis=1)
    dL = qt[:, 0] - qr[:, 0]
    metrics = {
        "palette_dE": [round(float(x), 1) for x in dE],
        "lightness_diff": [round(float(x), 1) for x in dL],
        "value_spread": {"ref": round(float(rlab[:, 0].std()), 1), "texture": round(float(tlab[:, 0].std()), 1)},
        "chroma": {"ref": round(float(np.hypot(rlab[:, 1], rlab[:, 2]).mean()), 1),
                   "texture": round(float(np.hypot(tlab[:, 1], tlab[:, 2]).mean()), 1)},
    }
    hints = []
    if abs(dL[2]) > 4:
        hints.append(f"middle tone is {'lighter' if dL[2] > 0 else 'darker'} than the picture by {abs(dL[2]):.0f} L: "
                     "move palette base (palette_tint) or lower/raise form_light light_amount / shadow_amount")
    if dL[0] - dL[4] > 6:
        hints.append("not enough contrast (darks too light or lights too dark): raise palette light / lower palette "
                     "shadow, or raise form_light shadow_amount")
    elif dL[4] - dL[0] > 6:
        hints.append("too much contrast: lower cavity opacity or form_light shadow_amount")
    sr, stx = metrics["value_spread"]["ref"], metrics["value_spread"]["texture"]
    if stx < sr * 0.7:
        hints.append("texture is flatter than the picture: raise color_variation value_amount or brush_breakup amount")
    elif stx > sr * 1.4:
        hints.append("texture is noisier than the picture: lower color_variation value_amount / brush_breakup amount")
    cr, ct = metrics["chroma"]["ref"], metrics["chroma"]["texture"]
    if abs(ct - cr) > 5:
        hints.append(f"colour is {'stronger' if ct > cr else 'greyer'} than the picture: adjust palette saturation "
                     "or color_variation sat_amount")
    tone = _tone_metrics(rrgb, rkeep, tex, sel, project, B)
    if tone:
        metrics.update(tone)
        hints += _tone_hints(tone, st.data["layers"])
    # accents: share of texels nearest each accent colour (vs the main palette steps)
    acc_out = []
    stack_layers = st.data["layers"]
    if an["accents"]:
        refs = np.concatenate([qr, np.array([rgb_to_lab(np.array([[_h(a["color"])]]))[0, 0]
                                             for a in an["accents"]])])
        nearest = ((tlab[:, None, :] - refs[None]) ** 2).sum(-1).argmin(1)
        for j, a in enumerate(an["accents"]):
            share_t = float((nearest == len(qr) + j).mean())
            row = {"kind": a["kind"], "color": a["color"], "ref_share": a["share"], "texture_share": round(share_t, 4)}
            lay = next((l for l in stack_layers if l["type"] == "image"
                        and (l["params"].get("recipe") or {}).get("material") == material
                        and (l["params"].get("recipe") or {}).get("color") == a["color"]), None)
            if lay:
                row["layer"] = lay["id"]
            if a["share"] >= 0.01:
                ratio = share_t / max(a["share"], 1e-4)
                if ratio < 0.6 or ratio > 1.6:
                    where = f"layer {lay['id']} recipe coverage" if lay else "a weathering layer (rust / moss / dirt)"
                    hints.append(f"{a['kind']} {a['color']}: {share_t:.1%} of the texture against {a['share']:.1%} "
                                 f"in the picture: {'raise' if ratio < 1 else 'lower'} {where}")
            acc_out.append(row)
    metrics["accents"] = acc_out
    pen = float(np.mean(dE)) * 1.2 + abs(stx - sr) * 0.8 + abs(ct - cr) * 0.6
    pen += sum(abs(r["texture_share"] - r["ref_share"]) * 60 for r in acc_out)
    score = int(round(max(0.0, 100.0 - pen)))
    out = {"ok": True, "set": set_name, "material": material, "score": score, "metrics": metrics,
           "hints": hints or ["close to the picture; look at the side-by-side to judge shapes"],
           "albedo": str(alb)}
    if out_png:
        out["image"] = str(_compare_sheet(rrgb, tex, sel, qr, qt, Path(out_png), score))
    return out


def _h(c):
    s = c.lstrip("#")
    return np.array([int(s[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255


def _compare_sheet(rrgb, tex, sel, qr, qt, path: Path, score):
    from PIL import Image, ImageDraw

    T = 320
    ref = Image.fromarray((rrgb * 255).astype(np.uint8)).resize((T, T))
    ys, xs = np.where(sel)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    crop = tex[y0:y1, x0:x1].copy()
    crop[~sel[y0:y1, x0:x1]] = 0.25
    tx = Image.fromarray((crop * 255).astype(np.uint8))
    tx.thumbnail((T, T))
    im = Image.new("RGB", (T * 2 + 140, T + 24), (40, 40, 40))
    im.paste(ref, (0, 0))
    im.paste(tx, (T + (T - tx.width) // 2, (T - tx.height) // 2))
    d = ImageDraw.Draw(im)
    for i in range(len(qr)):
        h = T // len(qr)
        d.rectangle([2 * T + 10, i * h, 2 * T + 70, (i + 1) * h - 2], fill=to_hex(lab_to_rgb(qr[i])))
        d.rectangle([2 * T + 72, i * h, 2 * T + 132, (i + 1) * h - 2], fill=to_hex(lab_to_rgb(qt[i])))
    d.text((4, T + 6), "reference", fill=(230, 230, 230))
    d.text((T + 4, T + 6), "texture (UV, this material)", fill=(230, 230, 230))
    d.text((2 * T + 10, T + 6), f"ref|tex  score {score}", fill=(230, 230, 230))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)
