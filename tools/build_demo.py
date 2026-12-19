"""Build a static copy of the web editor with one project's data, for a page that runs with no server.

  /opt/hp-venv/bin/python tools/build_demo.py examples/stone_wall_block.hpp out_dir

Writes out_dir/index.html, out_dir/web/... (the editor) and out_dir/data/ (status, layers, textures).
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402


def glb_to_gltf(b: bytes) -> dict:
    """Binary glTF to JSON glTF with the buffer inline, since a page host may not serve .glb files."""
    import base64
    import struct
    _, _, length = struct.unpack_from("<4sII", b, 0)
    off, js, binc = 12, None, b""
    while off < length:
        clen, ctype = struct.unpack_from("<II", b, off)
        chunk = b[off + 8: off + 8 + clen]
        off += 8 + clen
        if ctype == 0x4E4F534A:
            js = json.loads(chunk)
        elif ctype == 0x004E4942:
            binc = chunk
    js["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(binc).decode()
    return js


def hp(*argv):
    r = subprocess.run(["bash", str(ROOT / "hp"), *argv], capture_output=True, text=True, cwd="/tmp", encoding="utf-8", errors="replace")
    out = json.loads(r.stdout)
    if not out.get("ok"):
        raise SystemExit(f"hp {argv[:2]} failed: {out}")
    return out


def main(src, out):
    src, out = Path(src).resolve(), Path(out).resolve()
    work = Path("/tmp/hp_demo_src.hpp")
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(src, work)
    if out.exists():
        shutil.rmtree(out)
    (out / "data" / "tex").mkdir(parents=True)
    web = ROOT / "handpaint" / "web"
    shutil.copytree(web, out / "web")
    (out / "web" / "index.html").unlink()
    lic = out / "web" / "vendor" / "THREE_LICENSE"
    if lic.exists():
        lic.rename(lic.with_suffix(".txt"))
    html = (web / "index.html").read_text(encoding="utf-8").replace("__HP_TOKEN__", "").replace("__HP_MODE__", "demo")
    (out / "index.html").write_text(html, encoding="utf-8")

    P = str(work)
    status = hp("status", P)
    set_name = status["sets"][0]["name"]
    layers = hp("layer", "list", P, "--set", set_name)["layers"]
    data = {
        "status": {k: v for k, v in status.items() if k not in ("project",)},
        "layers": layers,
        "palettes": hp("palette", "get", P, "--set", set_name)["palettes"],
        "history": hp("history", P, "--set", set_name)["history"],
        "style": hp("style", "get", P),
        "shader": hp("shader", "get", P),
        "patterns": hp("pattern", "get", P, "--set", set_name)["patterns"],
        "library": hp("material", "list")["materials"],
        "strokes": hp("lineart", "list", P, "--set", set_name)["strokes"],
        "mesh": "mesh.gltf.json",
        "textures": {},
    }
    for s in data["status"]["sets"]:
        s.pop("albedo", None)
        if s.get("last_edit"):
            s["last_edit"] = {k: s["last_edit"][k] for k in ("n", "op", "time")}
    data["library"] = [{k: e.get(k) for k in ("name", "group", "label", "description", "palette", "pattern")}
                       for e in data["library"]]
    glb = work / "mesh" / Path(json.loads((work / "project.json").read_text(encoding="utf-8"))["mesh"]["file"]).name
    (out / "data" / "mesh.gltf.json").write_text(json.dumps(glb_to_gltf(glb.read_bytes())), encoding="utf-8")

    channels = ["final", "regions", "ink"] + [f"bake:{m}" for m in status["sets"][0]["baked"]]
    channels += [f"solo:{l['id']}" for l in layers] + [f"upto:{l['id']}" for l in layers]
    for ch in channels:
        f = Path(hp("texture", P, "--set", set_name, "--channel", ch)["file"])
        name = ch.replace(":", "_") + ".png"
        im = Image.open(f)
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGB")
        if ch not in ("final", "regions", "ink"):
            im = im.convert("RGB").resize((512, 512), Image.LANCZOS)
        im.save(out / "data" / "tex" / name, optimize=True)
        data["textures"][ch] = f"tex/{name}"
        print("texture", ch, file=sys.stderr)

    # region list with the flat colour each region has in the regions picture
    import numpy as np
    from handpaint.cli import _regions
    from handpaint.lineart import LineArt, region_name
    from handpaint.project import Project

    p = Project.open(work)
    la = LineArt(p, set_name)
    bakes, reg, _ = _regions(p, la)
    rimg = np.asarray(Image.open(out / "data" / "tex" / "regions.png").convert("RGB"))
    if rimg.shape[:2] != reg.shape:
        raise SystemExit(f"regions picture {rimg.shape} does not match region map {reg.shape}")
    mats = la.materials()
    flat = reg.ravel()
    ok = np.flatnonzero(flat >= 0)
    ids, first = np.unique(flat[ok], return_index=True)
    regions = []
    seen = {}
    for rid, fi in zip(ids, first):
        pix = ok[fi]
        y, x = divmod(int(pix), reg.shape[1])
        col = "#%02x%02x%02x" % tuple(int(c) for c in rimg[y, x])
        mi = (int(rid) >> 56) & 0xFF
        seen[col] = seen.get(col, 0) + 1
        regions.append({"id": region_name(int(rid)), "material": mats[mi] if mi < len(mats) else "?", "color": col})
    clash = sum(v - 1 for v in seen.values() if v > 1)
    data["regions"] = regions
    (out / "data" / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out), "regions": len(regions), "colour_clashes": clash,
                      "textures": len(data["textures"])}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
