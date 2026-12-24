"""Read the project's lowpoly mesh (mesh/<name>.glb) without Blender.

Returns triangles in the same axes as the bakes (Blender object space, Z up, metres), the UV of each
triangle corner (glTF convention: v runs down the image, so row = v * H), the material slot of each
triangle, and the triangles' corners welded by position, so faces that meet at a UV seam still share
an edge (the generators group faces and find mesh edges from that).
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

from .project import HPError

_CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _accessor(gl, bins, i):
    acc = gl["accessors"][i]
    bv = gl["bufferViews"][acc["bufferView"]]
    buf = bins[bv.get("buffer", 0)]
    dt = np.dtype(_CT[acc["componentType"]])
    nc = _NC[acc["type"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride") or dt.itemsize * nc
    n = acc["count"]
    if stride == dt.itemsize * nc:
        a = np.frombuffer(buf, dt, n * nc, off).reshape(n, nc)
    else:
        a = np.stack([np.frombuffer(buf, dt, nc, off + k * stride) for k in range(n)])
    return a.astype(np.float64 if dt == np.float32 else np.int64)


def _node_matrix(nd):
    if "matrix" in nd:
        return np.array(nd["matrix"], np.float64).reshape(4, 4).T
    m = np.eye(4)
    t = nd.get("translation", [0, 0, 0])
    x, y, z, w = nd.get("rotation", [0, 0, 0, 1])
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    s = nd.get("scale", [1, 1, 1])
    m[:3, :3] = r * np.array(s)[None, :]
    m[:3, 3] = t
    return m


def read_glb(path, materials: list[str] | None = None, weld: float = 1e-5) -> dict:
    """tris (T,3) welded vertex ids, V (n,3) Z-up positions, uv (T,3,2), mat (T,) slot index."""
    path = Path(path)
    if not path.exists():
        raise HPError("no_mesh", f"mesh file {path} is missing")
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise HPError("bad_mesh_format", f"{path.name} is not a binary glTF")
    pos, chunks = 12, []
    while pos < len(data):
        n, kind = struct.unpack("<II", data[pos:pos + 8])
        chunks.append((kind, data[pos + 8:pos + 8 + n]))
        pos += 8 + n
    gl = json.loads(chunks[0][1].decode("utf-8"))
    bins = [c for k, c in chunks[1:] if k == 0x004E4942]
    mat_names = [m.get("name", f"mat{i}") for i, m in enumerate(gl.get("materials", []))]
    want = materials or mat_names

    Ps, UVs, Ms = [], [], []

    def walk(ni, parent):
        nd = gl["nodes"][ni]
        m = parent @ _node_matrix(nd)
        if "mesh" in nd:
            for prim in gl["meshes"][nd["mesh"]]["primitives"]:
                if prim.get("mode", 4) != 4:
                    continue
                p = _accessor(gl, bins, prim["attributes"]["POSITION"])
                p = (m @ np.c_[p, np.ones(len(p))].T).T[:, :3]
                uv = (_accessor(gl, bins, prim["attributes"]["TEXCOORD_0"])
                      if "TEXCOORD_0" in prim["attributes"] else np.zeros((len(p), 2)))
                idx = (_accessor(gl, bins, prim["indices"]).ravel() if "indices" in prim
                       else np.arange(len(p))).reshape(-1, 3)
                mi = prim.get("material")
                name = mat_names[mi] if mi is not None and mi < len(mat_names) else None
                slot = want.index(name) if name in want else (mi or 0)
                Ps.append(p[idx])
                UVs.append(uv[idx])
                Ms.append(np.full(len(idx), slot, np.int32))
        for c in nd.get("children", []):
            walk(c, m)

    scene = gl.get("scenes", [{}])[gl.get("scene", 0)] if gl.get("scenes") else {"nodes": list(range(len(gl["nodes"])))}
    for ni in scene.get("nodes", []):
        walk(ni, np.eye(4))
    if not Ps:
        raise HPError("no_mesh", f"{path.name} has no triangles")
    corners = np.concatenate(Ps)              # (T,3,3) glTF axes, Y up
    zup = np.stack([corners[..., 0], -corners[..., 2], corners[..., 1]], -1)
    key = np.round(zup.reshape(-1, 3) / weld).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    V = zup.reshape(-1, 3)[first]
    tris = inv.reshape(-1, 3)
    return {"V": V, "tris": tris, "uv": np.concatenate(UVs), "mat": np.concatenate(Ms),
            "materials": want}


def face_normals(V, tris):
    fn = np.cross(V[tris[:, 1]] - V[tris[:, 0]], V[tris[:, 2]] - V[tris[:, 0]])
    return fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)


def edge_faces(tris) -> dict:
    """(v0, v1) sorted -> list of triangle indices."""
    emap: dict = {}
    for i, f in enumerate(tris.tolist()):
        for k in range(3):
            a, b = f[k], f[(k + 1) % 3]
            emap.setdefault((a, b) if a < b else (b, a), []).append(i)
    return emap
