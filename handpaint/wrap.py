"""Does a texture set tile across its border? Decides the wrap mode the Unity import gets, per axis.

Repeat on an axis when either is true, Clamp otherwise:
1. the UVs of the set go outside 0..1 on that axis (the mesh itself asks for a repeat);
2. faces reach both borders of the texture at the same rows, and the picture goes on across the border on most of
   those rows. That is a sheet of strips (wood, plaster, roof) that other meshes repeat along.
Pieces in an ordinary atlas keep a margin to the border, so 2 never sees them, and Clamp keeps mipmaps from
mixing the opposite edge in.
"""
from __future__ import annotations

import numpy as np

OUTSIDE = 0.01       # UVs a little over the border come from sloppy unwraps, not from tiling
BORDER = 0.0005      # a face reaches the border: half a texel at 1024
SHARE = 0.6          # part of the rows that must go on across the border
STEP, FLOOR = 1.5, 6  # the step over the border may be 1.5 times the largest step next to it, or 6 of 255


def _rows_at(uv: np.ndarray, axis: int, at: float, n: int) -> np.ndarray:
    """Rows (along the other axis) where a triangle edge lies on the border `at`."""
    hit = np.zeros(n, bool)
    on = np.abs(uv[..., axis] - at) <= BORDER
    for a, b in ((0, 1), (1, 2), (2, 0)):
        for lo, hi in np.sort(uv[on[:, a] & on[:, b]][:, [a, b], 1 - axis], axis=1):
            hit[max(0, int(np.floor(lo * n + 0.5))):max(0, int(np.floor(hi * n + 0.5)))] = True
    return hit


def _goes_on(img: np.ndarray, axis: int) -> np.ndarray:
    """Per row: is the step from the last pixel to the first like the steps next to it?"""
    a = (img if axis == 0 else img.transpose(1, 0, 2)).astype(np.int16)
    over = np.abs(a[:, 0] - a[:, -1]).max(1)
    near = np.maximum(np.abs(np.diff(a[:, :9], axis=1)).max((1, 2)), np.abs(np.diff(a[:, -9:], axis=1)).max((1, 2)))
    return over <= np.maximum(FLOOR, STEP * near)


def modes(uv: np.ndarray, img: np.ndarray) -> list[str]:
    """[wrap along U, wrap along V] as "repeat" or "clamp". uv: (T,3,2) of one set, glTF (V down, like image rows);
    img: (H,W,3) uint8."""
    out = []
    for axis in (0, 1):
        t = uv[..., axis]
        tiles = len(t) > 0 and (t.min() < -OUTSIDE or t.max() > 1 + OUTSIDE)
        if not tiles and len(t):
            n = img.shape[axis]        # rows along the other axis
            rows = _rows_at(uv, axis, 0.0, n) & _rows_at(uv, axis, 1.0, n)
            tiles = bool(rows.any()) and _goes_on(img, axis)[rows].mean() >= SHARE
        out.append("repeat" if tiles else "clamp")
    return out


def of_project(p, albedos: dict) -> dict:
    """{set: [U, V]} for the albedos an export writes."""
    from PIL import Image

    from .meshio import read_glb

    m = read_glb(p.mesh_path)
    out = {}
    for name, (src, mats) in albedos.items():
        ids = [i for i, x in enumerate(m["materials"]) if x in mats]
        uv = m["uv"][np.isin(m["mat"], ids)] if ids else m["uv"]
        with Image.open(src) as im:
            out[name] = modes(uv, np.asarray(im.convert("RGB")))
    return out
