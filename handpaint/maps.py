"""Load baked maps as float arrays (rows top-down, values 0..1)."""
from __future__ import annotations

import colorsys
import struct
import zlib
from pathlib import Path

import numpy as np


_PNG_MEMO: dict = {}
_PNG_MEMO_MAX = 48


def read_png(path: Path) -> np.ndarray:
    """(H, W, C) float32 in 0..1. Reads 16-bit PNGs at full precision.

    In a long-lived process (the editor server, MCP) the decoded image is kept and
    reused until the file changes, so a bake is decoded once, not on every edit."""
    path = Path(path)
    try:
        st = path.stat()
        key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        key = None
    if key is not None and key in _PNG_MEMO:
        return _PNG_MEMO[key]
    a = _read_png_uncached(path)
    if key is not None:
        a.setflags(write=False)
        if len(_PNG_MEMO) >= _PNG_MEMO_MAX:
            _PNG_MEMO.pop(next(iter(_PNG_MEMO)))
        _PNG_MEMO[key] = a
    return a


def _read_png_uncached(path: Path) -> np.ndarray:
    data = Path(path).read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        ihdr = data[16:29]
        w, h, depth, ctype = struct.unpack(">IIBB", ihdr[:10])
        if depth == 16 and ctype in (0, 2):
            return _read_png16(data, w, h, 3 if ctype == 2 else 1)
    from PIL import Image

    im = Image.open(path)
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    a = np.asarray(im, dtype=np.float32) / 255.0
    return a[..., None] if a.ndim == 2 else a


def _read_png16(data: bytes, w: int, h: int, ch: int) -> np.ndarray:
    pos, idat = 8, b""
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        if tag == b"IDAT":
            idat += data[pos + 8:pos + 8 + n]
        pos += 12 + n
    raw = np.frombuffer(zlib.decompress(idat), np.uint8)
    stride = w * ch * 2
    rows = raw.reshape(h, stride + 1)
    bpp = ch * 2
    out = np.empty((h, stride), np.uint8)
    prev = np.zeros(stride, np.uint8)
    for y in range(h):
        f, line = rows[y, 0], rows[y, 1:].astype(np.int32)
        if f == 0:
            cur = line
        elif f == 2:
            cur = (line + prev) & 255
        else:  # sub / average / paeth: decode byte by byte (rare for our own files)
            cur = np.zeros(stride, np.int32)
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = int(prev[i])
                c = int(prev[i - bpp]) if i >= bpp else 0
                if f == 1:
                    pr = a
                elif f == 3:
                    pr = (a + b) // 2
                else:
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                cur[i] = (line[i] + pr) & 255
        out[y] = cur
        prev = out[y]
    v = out.view(">u2").reshape(h, w, ch).astype(np.float32) / 65535.0
    return v


def id_colors(n: int) -> np.ndarray:
    """The colours `hp bake` writes for material slots 0..n-1 (must match blender_ops)."""
    cols = []
    for i in range(n):
        hue = (i * 0.61803 + 0.08) % 1.0
        cols.append(colorsys.hsv_to_rgb(hue, 0.65, 0.9))
    return np.array(cols, np.float32)


def decode_id(id_rgb: np.ndarray, n: int) -> np.ndarray:
    """Material slot index per pixel (nearest of the known id colours)."""
    cols = id_colors(max(n, 1))
    d = ((id_rgb[..., None, :3] - cols[None, None]) ** 2).sum(-1)
    return d.argmin(-1).astype(np.int16)


class Bakes:
    """Lazy access to one texture set's baked maps, with derived masks."""

    def __init__(self, bake_dir: Path, materials: list[str]):
        self.dir = Path(bake_dir)
        self.materials = materials
        self._c = {}

    def raw(self, name):
        if name not in self._c:
            p = self.dir / f"{name}.png"
            if not p.exists():
                raise FileNotFoundError(name)
            self._c[name] = read_png(p)
        return self._c[name]

    def has(self, name):
        return (self.dir / f"{name}.png").exists()

    @property
    def size(self):
        return self.raw("ao").shape[0] if self.has("ao") else self.raw("normal_os").shape[0]

    # scalar maps -------------------------------------------------------
    def scalar(self, name):
        key = f"s:{name}"
        if key in self._c:
            return self._c[key]
        if name == "ao":
            v = self.raw("ao")[..., 0]
        elif name == "thickness":
            v = self.raw("thickness")[..., 0]
        elif name == "curvature":
            v = self.raw("curvature")[..., 0]
        elif name == "convex":
            v = np.clip((self.raw("curvature")[..., 0] - 0.5) * 2, 0, 1)
        elif name == "concave":
            v = np.clip((0.5 - self.raw("curvature")[..., 0]) * 2, 0, 1)
        elif name in ("height", "pos_z"):
            v = self.raw("position")[..., 2]
        elif name in ("pos_x", "pos_y"):
            v = self.raw("position")[..., 0 if name == "pos_x" else 1]
        elif name in ("up", "normal_z"):
            v = np.clip(self.normal()[..., 2], 0, 1)
        elif name.startswith("pbr_"):
            from .pbr import scalar as pbr_scalar

            v = pbr_scalar(self.dir.parent.parent / "sets" / self.dir.name, name)
            if v.shape[0] != self.size:
                from PIL import Image
                v = np.asarray(Image.fromarray(np.asarray(v, np.float32), "F").resize((self.size, self.size), Image.BILINEAR))
        else:
            raise KeyError(name)
        self._c[key] = v.astype(np.float32)
        return self._c[key]

    def normal(self):
        if "n" not in self._c:
            n = self.raw("normal_os")[..., :3] * 2 - 1
            n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-6)
            self._c["n"] = n.astype(np.float32)
        return self._c["n"]

    def material_index(self):
        if "mid" not in self._c:
            self._c["mid"] = decode_id(self.raw("id"), len(self.materials))
        return self._c["mid"]
