"""Where generated cracks go, so that it does not depend on the texture size.

Cracks start and run on what the bakes show (rims, flat faces, AO), and their places are drawn by lot among the texels.
Another texture size has other texels, so the same stone got its cracks elsewhere. Now they are always placed on a bake
of LAYOUT texels: the bake itself when it has that size, else a second small one kept in bakes/<set>/layout. The same
model baked with the same settings gives the same file every time, so 512, 2K and 4K get exactly the cracks of 1K.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

LAYOUT = 1024
MAPS = ["ao", "normal_os", "position", "id"]


def file_key(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16] if path and Path(path).is_file() else None


def layout(c):
    """The context to place cracks with: `c` itself, or the same texture set read from the LAYOUT bake."""
    from .generators import Ctx
    p = c.p
    rec = p.data.get("bakes", {}).get(c.set, {})
    if c.H == LAYOUT or any((rec.get("maps", {}).get(m) or {}).get("imported_from") for m in MAPS):
        return c                                         # maps from another program: there is nothing to bake them from
    s = {**p.data["bake"], **{k: v for k, v in (rec.get("settings_used") or {}).items() if v is not None}}
    key = {"mesh": file_key(p.mesh_path), "high": file_key(p.highpoly_path), "settings": {k: v for k, v in s.items() if k != "maps"}}
    d = Path(p.bake_dir(c.set)) / "layout"
    f = d / "layout.json"
    if not f.is_file() or json.loads(f.read_text(encoding="utf-8")) != key:
        try:
            from . import blender_ops
        except ImportError as e:
            print(f"[hp] cracks are placed for this texture size only, Blender is not here: {e}", file=sys.stderr)
            return c
        from .standard import write_parts
        print(f"[hp] baking a {LAYOUT} px layout to place the cracks", file=sys.stderr)
        d.mkdir(parents=True, exist_ok=True)
        f.unlink(missing_ok=True)
        done = blender_ops.bake_maps(p.mesh_path, d, LAYOUT, s, MAPS, high_path=p.highpoly_path, log=lambda *a: None)
        if "relief" in done:
            write_parts(p, c.set, d=d)
        f.write_text(json.dumps(key) + "\n", encoding="utf-8")
    return Ctx(p, c.set, c.stack, bakes=d)
