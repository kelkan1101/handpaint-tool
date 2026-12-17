"""Asset library: brush alphas and tiling PBR texture sets.

Two places are read, the tool's own starter set and the person's own additions:
  <tool>/assets/alphas/*.png            + credits.json   (made by tools/make_assets.py, CC0)
  <tool>/assets/textures/<name>/*.png   + credits.json
  <library>/assets/alphas, <library>/assets/textures      (hp assets add; library = hp library folder)

Every item carries where it came from and its licence in credits.json. `hp assets add` only copies
pictures: each one is opened and saved again as a plain PNG, so nothing else from a download (scripts,
metadata, other files in a zip) reaches the library.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from .project import HPError

TOOL_ASSETS = Path(__file__).resolve().parent.parent / "assets"
KINDS = ("alpha", "texture")
OPEN_LICENSES = {"CC0-1.0", "CC0", "CC-BY-4.0", "CC-BY", "PUBLIC-DOMAIN", "MIT", "OWN"}
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,47}$")


def user_assets() -> Path:
    from .library import lib_dir
    return lib_dir() / "assets"


def _dirs(kind: str) -> list[Path]:
    sub = "alphas" if kind == "alpha" else "textures"
    return [TOOL_ASSETS / sub, user_assets() / sub]


def _credits(d: Path) -> dict:
    f = d / "credits.json"
    if f.exists():
        try:
            return json.loads(f.read_text("utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def alpha_dirs() -> list[Path]:
    return _dirs("alpha")


def list_alphas() -> list[dict]:
    rows = {}
    for d in _dirs("alpha"):
        if not d.is_dir():
            continue
        cr = _credits(d)
        for f in sorted(d.glob("*.png")):
            rows[f.stem] = {"name": f.stem, "file": str(f), "builtin": d.is_relative_to(TOOL_ASSETS),
                            **{k: v for k, v in cr.get(f.stem, {}).items()}}
    return list(rows.values())


def texture_dir(name: str) -> Path:
    for d in reversed(_dirs("texture")):
        t = d / name
        if t.is_dir():
            return t
    raise HPError("unknown_texture", f"no texture set '{name}' in the library",
                  known=[r["name"] for r in list_textures()])


def texture_files(name: str) -> dict:
    from .pbr import scan_dir
    return scan_dir(texture_dir(name))


def list_textures() -> list[dict]:
    from .pbr import scan_dir
    rows = {}
    for d in _dirs("texture"):
        if not d.is_dir():
            continue
        cr = _credits(d)
        for t in sorted(p for p in d.iterdir() if p.is_dir()):
            maps = scan_dir(t)
            if not maps:
                continue
            rows[t.name] = {"name": t.name, "dir": str(t), "maps": sorted(maps),
                            "builtin": d.is_relative_to(TOOL_ASSETS), **cr.get(t.name, {})}
    return list(rows.values())


# ------------------------------------------------------------------ adding downloads
def _safe_extract(zip_path: Path, into: Path) -> Path:
    """Extract only picture files, flattened, with plain names. Nothing is run or kept but pictures."""
    from .pbr import IMAGE_EXT
    with zipfile.ZipFile(zip_path) as z:
        total = 0
        for info in z.infolist():
            if info.is_dir():
                continue
            name = Path(info.filename).name
            if Path(name).suffix.lower() not in IMAGE_EXT or name.startswith("."):
                continue
            total += info.file_size
            if total > 1_500_000_000:
                raise HPError("too_large", "the zip holds more than 1.5 GB of pictures")
            safe = re.sub(r"[^A-Za-z0-9_.\-]", "_", name)[:120]
            with z.open(info) as src, open(into / safe, "wb") as dst:
                shutil.copyfileobj(src, dst)
    return into


def _clean_png(src: Path, dst: Path, mode: str, max_size: int):
    """Open a picture and save it again as a plain PNG (drops metadata and anything else in the file)."""
    from PIL import Image
    from .pbr import _grey

    Image.MAX_IMAGE_PIXELS = 16384 * 16384
    try:
        im = Image.open(src)
        im.load()
    except Exception as e:  # noqa: BLE001
        raise HPError("bad_image", f"cannot read {src.name} as a picture: {e}")
    if mode == "L16":
        a = _grey(im)
        if max(a.shape) > max_size:
            s = max_size / max(a.shape)
            a = np.asarray(Image.fromarray(a.astype(np.float32), "F").resize(
                (round(a.shape[1] * s), round(a.shape[0] * s)), Image.BILINEAR))
        Image.fromarray(np.round(np.clip(a, 0, 1) * 65535).astype(np.uint16)).save(dst)
        return
    im = im.convert(mode)
    if max(im.size) > max_size:
        s = max_size / max(im.size)
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    im.save(dst, optimize=True)


def add(path: str, kind: str, name: str | None, license: str, source: str = "", url: str = "",
        author: str = "", label: str = "", max_size: int = 2048, force: bool = False) -> dict:
    """Add a downloaded alpha picture, or a PBR texture set (folder, zip or single maps), to the library."""
    from .pbr import IMAGE_EXT, scan_dir

    if kind not in KINDS:
        raise HPError("bad_kind", f"kind is one of {', '.join(KINDS)}")
    lic = (license or "").strip()
    if not lic:
        raise HPError("no_license", "say the licence (e.g. CC0-1.0); the library keeps it next to each item")
    src = Path(path)
    if not src.exists():
        raise HPError("no_file", f"{src} not found")
    name = (name or re.sub(r"(_\d+k)?(-png|-jpg)?$", "", src.stem.lower())).lower()
    name = re.sub(r"[^a-z0-9_\-]", "_", name).strip("_-")[:48]
    if not NAME_RE.match(name or ""):
        raise HPError("bad_name", "give --name: letters, digits, _ or -")
    out_dir = user_assets() / ("alphas" if kind == "alpha" else "textures")
    out_dir.mkdir(parents=True, exist_ok=True)
    credit = {"license": lic, "source": source, "url": url, "author": author, "label": label or name}
    note = "" if lic.upper().replace(" ", "-") in OPEN_LICENSES else \
        "this licence is not one the tool knows; check it allows use in your game before shipping"
    with tempfile.TemporaryDirectory(prefix="hp_asset_") as tmp:
        tmp = Path(tmp)
        if src.is_file() and src.suffix.lower() == ".zip":
            src = _safe_extract(src, tmp)
        if kind == "alpha":
            pics = [src] if src.is_file() else sorted(p for p in src.iterdir()
                                                       if p.suffix.lower() in IMAGE_EXT)
            if not pics:
                raise HPError("no_pictures", "no picture found to add")
            added = []
            for i, pic in enumerate(pics):
                nm = name if len(pics) == 1 else f"{name}_{i + 1:02d}"
                dst = out_dir / f"{nm}.png"
                if dst.exists() and not force:
                    raise HPError("exists", f"the library already has alpha '{nm}'; pass --force to replace it")
                _clean_png(pic, dst, "L", min(max_size, 1024))
                added.append(nm)
            cr = _credits(out_dir)
            for nm in added:
                cr[nm] = {**credit, "file_from": pics[added.index(nm)].name}
            (out_dir / "credits.json").write_text(json.dumps(cr, indent=2, ensure_ascii=False), "utf-8")
            return {"ok": True, "kind": kind, "added": added, "dir": str(out_dir), "note": note}
        files = scan_dir(src) if src.is_dir() else {}
        if not files:
            raise HPError("no_pbr_maps", "no PBR maps found (names like *_Color, *_AO, *_Displacement, "
                          "*_NormalGL, *_Roughness)")
        t = out_dir / name
        if t.exists():
            if not force:
                raise HPError("exists", f"the library already has texture '{name}'; pass --force to replace it")
            shutil.rmtree(t)
        t.mkdir(parents=True)
        from .pbr import normal_format_of
        for role, f in files.items():
            suffix = {"albedo": "BaseColor", "ao": "AO", "height": "Height", "roughness": "Roughness",
                      "metallic": "Metallic"}.get(role)
            if role == "normal":
                suffix = "NormalDX" if normal_format_of(f.name) == "dx" else "NormalGL"
            mode = "RGB" if role in ("albedo", "normal") else "L16" if role == "height" else "L"
            _clean_png(f, t / f"{name}_{suffix}.png", mode, max_size)
        cr = _credits(out_dir)
        cr[name] = {**credit, "tile_m": 1.0}
        (out_dir / "credits.json").write_text(json.dumps(cr, indent=2, ensure_ascii=False), "utf-8")
        return {"ok": True, "kind": kind, "added": [name], "maps": sorted(files), "dir": str(t), "note": note}


# ------------------------------------------------------------------ preview sheet
def sheet(out: Path, tile=180) -> dict:
    from PIL import Image, ImageDraw

    al, tx = list_alphas(), list_textures()
    cols = 8
    rows_a = (len(al) + cols - 1) // cols
    rows_t = (len(tx) + cols - 1) // cols
    lab = 30
    W = cols * tile
    H = 40 + rows_a * (tile + lab) + 40 + rows_t * (tile + lab)
    im = Image.new("RGB", (W, H), (34, 34, 38))
    d = ImageDraw.Draw(im)
    d.text((8, 12), f"Alphas ({len(al)})", fill=(240, 240, 240))
    y0 = 40
    for i, a in enumerate(al):
        x, y = (i % cols) * tile, y0 + (i // cols) * (tile + lab)
        im.paste(Image.open(a["file"]).convert("RGB").resize((tile - 8, tile - 8)), (x + 4, y + 4))
        d.text((x + 6, y + tile - 2), a["name"][:24], fill=(230, 230, 230))
        d.text((x + 6, y + tile + 12), str(a.get("license", "?"))[:24], fill=(150, 150, 150))
    y0 += rows_a * (tile + lab)
    d.text((8, y0 + 12), f"Textures ({len(tx)})", fill=(240, 240, 240))
    y0 += 40
    from .pbr import scan_dir
    for i, t in enumerate(tx):
        x, y = (i % cols) * tile, y0 + (i // cols) * (tile + lab)
        f = scan_dir(Path(t["dir"])).get("albedo")
        if f:
            im.paste(Image.open(f).convert("RGB").resize((tile - 8, tile - 8)), (x + 4, y + 4))
        d.text((x + 6, y + tile - 2), t["name"][:24], fill=(230, 230, 230))
        d.text((x + 6, y + tile + 12), str(t.get("license", "?"))[:24], fill=(150, 150, 150))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    return {"ok": True, "file": str(out), "alphas": len(al), "textures": len(tx)}
