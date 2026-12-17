"""3D value noise on baked positions, so patterns run on across UV seams."""
from __future__ import annotations

import numpy as np

_P1, _P2, _P3 = np.uint32(73856093), np.uint32(19349663), np.uint32(83492791)


def _lattice(ix, iy, iz, seed):
    h = (ix.astype(np.uint32) * _P1) ^ (iy.astype(np.uint32) * _P2) ^ (iz.astype(np.uint32) * _P3)
    h ^= np.uint32(seed * 2654435761 & 0xFFFFFFFF)
    h ^= h >> np.uint32(15)
    h *= np.uint32(0x2C1B3C6D)
    h ^= h >> np.uint32(12)
    h *= np.uint32(0x297A2D39)
    h ^= h >> np.uint32(15)
    return (h & np.uint32(0xFFFF)).astype(np.float32) / 65535.0


def value3(P, seed=0):
    """Value noise 0..1 for points P (N,3) in noise units."""
    f = np.floor(P)
    i = f.astype(np.int64)
    t = (P - f).astype(np.float32)
    u = t * t * (3 - 2 * t)
    out = np.zeros(len(P), np.float32)
    for dx in (0, 1):
        wx = u[:, 0] if dx else 1 - u[:, 0]
        for dy in (0, 1):
            wy = u[:, 1] if dy else 1 - u[:, 1]
            for dz in (0, 1):
                wz = u[:, 2] if dz else 1 - u[:, 2]
                out += wx * wy * wz * _lattice(i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz, seed)
    return out


def fbm3(P, scale, octaves=3, seed=0, gain=0.5, stretch=(1.0, 1.0, 1.0)):
    """Fractal value noise, roughly 0..1. scale is the feature size in metres."""
    Q = P / max(scale, 1e-4) / np.asarray(stretch, np.float32)
    tot, amp, norm = np.zeros(len(P), np.float32), 1.0, 0.0
    for o in range(int(octaves)):
        tot += amp * value3(Q * (2 ** o) + o * 17.13, seed + o * 101)
        norm += amp
        amp *= gain
    v = tot / norm
    # spread to roughly 0..1 (fBm piles up around 0.5)
    return np.clip((v - 0.5) * (1.6 + 0.3 * octaves) + 0.5, 0, 1)


_FIELDS: dict = {}  # positions digest -> {key: image}, shared by every evaluation in this process
_FIELDS_MAX = 4


class NoiseField:
    """Noise images over the UV layout, cached per (scale, octaves, seed, stretch).

    The cache is shared by every evaluation in the same process for the same baked
    positions, so the editor server and MCP compute each noise image once."""

    def __init__(self, positions_m, valid):
        import hashlib

        self.P = np.ascontiguousarray(positions_m[valid], np.float32)
        self.valid = valid
        self.shape = valid.shape
        h = hashlib.blake2b(self.P.tobytes(), digest_size=16)
        h.update(np.packbits(valid).tobytes())
        digest = h.hexdigest()
        if digest not in _FIELDS:
            if len(_FIELDS) >= _FIELDS_MAX:
                _FIELDS.pop(next(iter(_FIELDS)))
            _FIELDS[digest] = {}
        self._c = _FIELDS[digest]

    def get(self, scale, octaves=3, seed=0, stretch=(1.0, 1.0, 1.0), P=None):
        key = (round(float(scale), 5), int(octaves), int(seed), tuple(stretch), P is None)
        if P is None and key in self._c:
            return self._c[key]
        img = np.full(self.shape, 0.5, np.float32)
        img[self.valid] = fbm3(self.P if P is None else P, scale, octaves, seed, stretch=stretch)
        if P is None:
            img.setflags(write=False)
            self._c[key] = img
        return img
