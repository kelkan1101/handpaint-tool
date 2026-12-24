"""Copy the editor's web files into demo_site/ and write the demo index.html.

Usage: python tools/build_demo_page.py [poster_png_dir]
poster_png_dir holds poster_<asset>.png (from `hp preview ... --light game`); each becomes
<data dir>/poster.jpg, and the first asset's poster is also inlined in index.html so a picture
shows before any file loads.
"""
import base64, io, shutil, sys
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "handpaint" / "web"
SITE = ROOT / "demo_site"
ASSETS = [("stone_wall_block", "data"), ("ruin_pillar", "data_ruin_pillar"), ("sample_block", "data_sample_block")]


def jpeg(png: Path) -> bytes:
    im = Image.open(png).convert("RGB")
    bg = im.getpixel((im.width // 2, 4))
    ImageDraw.Draw(im).rectangle([0, 0, 90, 18], fill=bg)  # hide the camera label
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82, optimize=True, progressive=True)
    return buf.getvalue()


def main():
    posters = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    for f in ["app.js", "crack.js", "demo.js", "hp_material.js", "style.css"]:
        shutil.copy2(WEB / f, SITE / "web" / f)
    first = ""
    for i, (name, d) in enumerate(ASSETS):
        src = posters / f"poster_{name}.png" if posters else None
        if src and src.exists():
            data = jpeg(src)
            (SITE / d / "poster.jpg").write_bytes(data)
            if i == 0:
                first = "data:image/jpeg;base64," + base64.b64encode(data).decode()
        elif i == 0 and (SITE / d / "poster.jpg").exists():
            first = "data:image/jpeg;base64," + base64.b64encode((SITE / d / "poster.jpg").read_bytes()).decode()
    html = (WEB / "index.html").read_text(encoding="utf-8")
    old = 'window.HP = { token: "__HP_TOKEN__", mode: "__HP_MODE__" };'
    assert old in html
    html = html.replace(old, 'window.HP = { token: "", mode: "demo", poster: "%s" };' % first)
    (SITE / "index.html").write_text(html, encoding="utf-8")
    print("ok", len(html), "bytes")


if __name__ == "__main__":
    main()
