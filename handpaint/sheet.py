"""Contact sheets: one PNG an agent (or a person) can look at to judge a bake."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BG = (30, 30, 34)
FG = (235, 232, 225)
DIM = (160, 158, 150)


def _font(size, bold=False):
    try:
        return ImageFont.truetype(FONT_B if bold else FONT, size)
    except OSError:
        return ImageFont.load_default()


def contact_sheet(title: str, rows: list[tuple[str, list[tuple[str, Path]]]], out: Path,
                  tile: int = 300, notes: list[str] | None = None) -> Path:
    """rows: [(row label, [(caption, image path), ...]), ...]"""
    pad, cap_h, row_h_label = 14, 26, 30
    cols = max(len(r[1]) for r in rows)
    notes = notes or []
    head_h = 56 + 22 * len(notes)
    W = pad + cols * (tile + pad)
    H = head_h + sum(row_h_label + tile + cap_h + pad for _ in rows)
    sheet = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(sheet)
    d.text((pad, 14), title, font=_font(24, True), fill=FG)
    for i, n in enumerate(notes):
        d.text((pad, 48 + 22 * i), n, font=_font(15), fill=DIM)
    y = head_h
    for label, items in rows:
        d.text((pad, y + 4), label, font=_font(17, True), fill=FG)
        y += row_h_label
        for c, (cap, path) in enumerate(items):
            x = pad + c * (tile + pad)
            im = Image.open(path)
            if im.mode not in ("RGB", "RGBA", "L"):
                im = im.convert("RGB")
            im = im.convert("RGB").resize((tile, tile), Image.LANCZOS)
            sheet.paste(im, (x, y))
            d.text((x, y + tile + 4), cap, font=_font(15), fill=DIM)
        y += tile + cap_h + pad
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out
