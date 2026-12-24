"""Image layers that are made from the bakes and the mesh, so they can be made again on another model.

An image layer whose params hold a `recipe` is one of these:
    {"type": "image", "params": {"file": "images/gen/L7.png", "kind": "rgba",
                                 "recipe": {"gen": "cracks", "material": "M05_Rock", "near": "M05_Grass", ...}}}
`hp smart regen` (and `hp smart apply`, `hp layer add` with a recipe, `hp bake`) runs the generator on the
project's own bakes + mesh and writes the PNG. A smart material keeps the recipe, never the PNG.

The generators are the ones F's M05 terrain block was painted with (22/12): rock colour variation from a
rust texture, rock face patches, grass patches, grass hanging over the rock rim, cracks, cream edge
highlight on the mesh's convex edges, and the hand-drawn ink line. Material parameters name materials of
the texture set (smart materials rename them to the target's materials).
"""
from __future__ import annotations

import copy
from pathlib import Path

import numpy as np

from .project import HPError

# generator -> (layer kind, default params, material parameters, blurb)
GENERATORS = {
    "rust_variation": ("color", {
        "texture": "metal_plate", "tile": 5.0, "color_lo": "#8a7a5e", "color_hi": "#5a4c3a",
        "blur_small": 10.0, "blur_cluster": 28.0, "size_scale": 1.0},
        [], "large weathering patches: rust areas of a library texture, triplanar on the form, in two stone colours"),
    "face_patches": ("color", {
        "material": None, "group_deg": 22.0, "seed": 7, "face_value": 0.09, "face_warm": 0.03,
        "tier_value": 0.13, "tier_warm": 0.02, "scale": 0.55, "scale2": 0.30, "size_scale": 1.0},
        ["material"], "each rock face (mesh faces bending less than group_deg) its own value, plus 3 flat tiers; "
                      "grey 0.5 = no change, use blend soft_light"),
    "grass_patches": ("light", {
        "material": None, "near": None, "yellow": "#8f9d33", "neutral": None, "dark": "#5f7623",
        "dirt": "#7e6d45", "dirt2": "#6c5d3b", "patch_scale": 0.70, "dirt_rim": 0.06, "seed": 51, "size_scale": 1.0},
        ["material", "near"], "flat yellow / neutral / dark patches and bare dirt nibbling in from the rim "
                              "(kind light: colour ratio over the layers below; neutral null = palette base)"),
    "grass_overhang": ("rgba", {
        "material": None, "onto": None, "color": "#5f7623", "hang": 0.03, "hang_var": 0.10, "seed": 51, "size_scale": 1.0},
        ["material", "onto"], "grass spilling 3-13 cm over the top of the side faces, uneven length"),
    "cracks": ("rgba", {
        "material": None, "near": None, "count": 10, "seed": 5, "width_scale": 1.0, "width_min": 0.0,
        "color": "#4a3a2a", "length": [0.5, 1.1], "start_height": 0.45, "stop_height": 0.12,
        "spacing": 0.6, "height_ref": "bbox", "start_on": None, "size_scale": 1.0},
        ["material", "near"], "a few large cracks starting under the rim of `near`, running down the faces, "
                              "tapered, some with one branch; start_on \"edges\" starts each one on a level "
                              "mesh edge or split, wide there and thinning to a point"),
    "edge_highlight_mesh": ("rgba", {
        "material": None, "avoid": None, "color": "#e3d4a8", "angle": 50.0, "gap": 0.55, "size_scale": 1.0},
        ["material", "avoid"], "cream rim on convex bake curvature + the mesh's sharp convex edges, broken "
                               "into strokes, stronger on top edges, off the rim under `avoid`"),
    "edge_line": ("light", {
        "material": None, "angle": [10.0, 34.0], "width": 0.0042, "width_var": 0.5, "gain": 0.7, "tint": "#e2c492",
        "tint_amount": 0.5, "glow": 0.3, "corner": 0.35, "fade": 0.35, "crevice": [0.30, 0.62],
        "skip_ground": True, "seed": 61, "size_scale": 1.0},
        ["material"], "thin unbroken highlight on the mesh's sharp convex edges, lit from the colour under it "
                      "(kind light), with a soft glow from the bake curvature; brighter at corners, fades in "
                      "places, none in crevices or on the ground rim"),
    "edge_dash": ("light", {
        "material": None, "angle": [10.0, 34.0], "width": 0.022, "vary": 0.75, "vary_len": 0.22, "gaps": 0.35,
        "gap_len": 0.30, "taper": 0.14, "merge": 0.15, "dry": 0.45, "gain": 0.55, "tint": "#ead9b8", "tint_amount": 0.5, "glow": 0.0, "corner": 0.4,
        "crevice": [0.25, 0.55], "skip_ground": True, "seed": 61, "size_scale": 1.0},
        ["material"], "hand-painted highlight on the mesh's sharp convex edges: thick in places, thin in places, broken "
                      "into strokes with pointed ends; vary = how uneven, gaps = share of the edges left bare"),
    "brush_patches": ("rgba", {
        "material": None, "colors": ["#4d473c", "#bfb49b", "#93764c", "#6d6d66"], "size": 0.20, "size2": 0.12,
        "opacity": 0.23, "bare": 0.33, "warp": 0.03, "seed": 77, "size_scale": 1.0},
        ["material"], "large flat brush patches with clean rims, a little darker, lighter, warmer or greyer than "
                      "the stone, two sizes; `bare` = share of patches left unpainted"),
    "hand_line": ("rgba", {
        "material": None, "color": "#3a2f21", "angle": 35.0, "lip_layer": None, "size_scale": 1.0},
        ["material"], "hand ink only where it carries form: wall feet, about half the steep concave splits, "
                      "and the lower border of a grass overhang layer (lip_layer = its name)"),
}
# 0.1.6: weathering on the form (handpaint/weathering.py), one engine with three presets
from .weathering import ABOUT as _W_ABOUT, PRESETS as _W_PRESETS  # noqa: E402

for _g, _p in _W_PRESETS.items():
    GENERATORS[_g] = ("rgba", _p, ["material"], _W_ABOUT[_g])
from .standard import FN as _STD_FN, GENS as _STD  # noqa: E402

GENERATORS.update(_STD)
MATERIAL_KEYS = {g: v[2] for g, v in GENERATORS.items()}


def describe() -> list[dict]:
    return [{"gen": g, "kind": v[0], "params": v[1], "material_params": v[2], "about": v[3]}
            for g, v in GENERATORS.items()]


def full(recipe: dict) -> dict:
    g = recipe.get("gen")
    if g not in GENERATORS:
        raise HPError("unknown_generator", f"unknown generator '{g}'", known=list(GENERATORS))
    return {"gen": g, **copy.deepcopy(GENERATORS[g][1]), **{k: v for k, v in recipe.items() if k != "gen"}}


def validate(recipe, materials):
    if not isinstance(recipe, dict):
        raise HPError("bad_recipe", "recipe must be a JSON object with 'gen'")
    r = full(recipe)
    bad = [k for k in recipe if k != "gen" and k not in GENERATORS[r["gen"]][1]]
    if bad:
        raise HPError("unknown_param", f"generator {r['gen']} has no parameter(s) {bad}",
                      known=list(GENERATORS[r["gen"]][1]))
    for k in MATERIAL_KEYS[r["gen"]]:
        v = r.get(k)
        if v is None and k == "material":
            raise HPError("bad_recipe", f"generator {r['gen']} needs '{k}' (a material of the set)", known=materials)
        if v is not None and v not in materials:
            raise HPError("unknown_material", f"recipe {k}='{v}' is not a material of this set", known=materials)
    for k, v in r.items():
        for x in v if isinstance(v, list) else [v]:
            if isinstance(x, str) and x.startswith("#"):
                _hex(x)
    if r["gen"] == "cracks" and r["start_on"] not in (None, "edges"):
        raise HPError("bad_recipe", "cracks start_on is null or \"edges\"")


def _hex(h):
    s = str(h).lstrip("#")
    if len(s) != 6:
        raise HPError("bad_color", f"colour '{h}' must be #rrggbb")
    return np.array([int(s[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255


def _ss(x, e0, e1):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


class Ctx:
    """The bakes and mesh of one texture set, in metres."""

    def __init__(self, project, set_name, stack_data=None):
        from .maps import Bakes
        from .stack import Stack

        self.p = project
        self.set = set_name
        st = Stack(project, set_name)
        self.materials = st.materials()
        self.stack = stack_data if stack_data is not None else st.data
        self.B = Bakes(project.bake_dir(set_name), self.materials)
        for need in ("position", "normal_os", "id"):
            if not self.B.has(need):
                raise HPError("no_bakes", f"map '{need}' is not baked for set '{set_name}'; run hp bake first")
        mesh = project.data["mesh"]
        bmin = mesh.get("bbox_min")
        bsize = mesh.get("bbox_size") or mesh.get("size")
        if bmin is None or bsize is None:
            raise HPError("no_bbox", "project.json mesh has no bbox_min / bbox_size; import the mesh again")
        self.bmin = np.array(bmin, np.float32)
        self.P = self.B.raw("position")[..., :3] * np.array(bsize, np.float32) + self.bmin
        self.N = self.B.normal()
        self.valid = self.B.raw("id")[..., :3].sum(-1) > 0.02
        self.mid = self.B.material_index()
        self.H, self.W = self.valid.shape
        self._mesh = None
        self._surf = None

    def mask(self, name):
        if name is None:
            return np.zeros_like(self.valid)
        return self.valid & (self.mid == self.materials.index(name))

    def nz(self, scale, octaves, seed):
        from .noise import fbm3
        r = np.full(self.valid.shape, 0.5, np.float32)
        r[self.valid] = fbm3(self.P[self.valid], scale, octaves, seed)
        return r

    @property
    def mesh(self):
        if self._mesh is None:
            from .meshio import read_glb
            self._mesh = read_glb(self.p.mesh_path, self.materials)
        return self._mesh

    def surface(self):
        """Positions and normals with bake misses repaired: where a high-poly bake ray went past its surface
        and hit another part (far off the low mesh's face, or facing away from it), the low mesh's own
        position and normal are used."""
        if self._surf is None:
            from PIL import Image, ImageDraw
            from .meshio import face_normals
            me = self.mesh
            V, tris, uv = me["V"], me["tris"], me["uv"]
            im = Image.new("I", (self.W, self.H), 0)
            dr = ImageDraw.Draw(im)
            T = uv * np.array([self.W, self.H], np.float64)
            for i in range(len(tris)):
                dr.polygon([(float(x), float(y)) for x, y in T[i]], fill=i + 1)
            G = np.asarray(im, np.int32) - 1
            ok = self.valid & (G >= 0)
            g = G[ok]
            N = face_normals(V, tris)[g]
            P = self.P[ok]
            far = np.abs(((P - V[tris[g, 0]]) * N).sum(-1)) > 0.012 * float(np.linalg.norm(V.max(0) - V.min(0)))
            bad = far | ((N * self.N[ok]).sum(-1) < 0.5)
            yx = np.argwhere(ok)[bad]
            g = g[bad]
            q = yx[:, ::-1] + 0.5
            a, b, c = T[g, 0], T[g, 1], T[g, 2]
            cross = lambda u, v: u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]  # noqa: E731
            area = cross(b - a, c - a)
            area = np.where(np.abs(area) < 1e-9, 1e-9, area)
            w1 = np.clip(cross(q - a, c - a) / area, 0, 1)
            w2 = np.clip(cross(b - a, q - a) / area, 0, 1)
            Pm = V[tris[g, 0]] * (1 - w1 - w2)[:, None] + V[tris[g, 1]] * w1[:, None] + V[tris[g, 2]] * w2[:, None]
            Ps, Ns = self.P.copy(), self.N.copy()
            Ps[tuple(yx.T)] = Pm
            Ns[tuple(yx.T)] = N[bad]
            # texels outside every face are bake padding: they take the nearest real texel's values
            pad = self.valid & (G < 0)
            if ok.any() and pad.any():
                from scipy import ndimage as ndi
                iy, ix = ndi.distance_transform_edt(~ok, return_distances=False, return_indices=True)
                Ps[pad] = Ps[iy[pad], ix[pad]]
                Ns[pad] = Ns[iy[pad], ix[pad]]
            self._surf = (Ps, Ns, int(bad.sum()))
        return self._surf

    def repaired(self):
        """The same context reading surface() instead of the raw position and normal bakes."""
        c = copy.copy(self)
        c.P, c.N, _ = self.surface()
        return c

    def palette(self, material, role):
        return (self.stack or {}).get("palettes", {}).get(material, {}).get(role)

    def image_file(self, layer_name):
        """The PNG of another image layer of the stack, by name or id (for hand_line's grass lip)."""
        for l in (self.stack or {}).get("layers", []):
            if (l["name"] == layer_name or l["id"] == layer_name) and l["type"] == "image":
                f = self.p.root / "sets" / self.set / l["params"].get("file", "")
                return f if f.is_file() else None
        return None


def _sample(rng, n, k):
    return rng.choice(n, min(n, k), replace=False)


# ------------------------------------------------------------------ generators
def gen_rust_variation(c: Ctx, r):
    from PIL import Image
    from scipy import ndimage as ndi
    from .assets import texture_files

    files = texture_files(r["texture"])
    src = files.get("albedo") or files.get("basecolor")
    if src is None:
        raise HPError("bad_recipe", f"texture '{r['texture']}' has no base colour map")
    t = np.asarray(Image.open(src).convert("RGB"), np.float32) / 255
    rustm = np.clip((t[..., 0] - t[..., 2] - 0.0) / 0.12, 0, 1)
    small = ndi.gaussian_filter(rustm, r["blur_small"], mode="wrap")
    clus = ndi.gaussian_filter(rustm, r["blur_cluster"], mode="wrap")
    m = 0.35 * small / max(small.max(), 1e-6) + 0.65 * clus / max(clus.max(), 1e-6)
    m = np.clip((m - np.percentile(m, 35)) / (np.percentile(m, 92) - np.percentile(m, 35)), 0, 1)
    m = m * m * (3 - 2 * m)
    T = m.shape[0]

    def sample(u, v):
        x = (u % 1.0) * T
        y = (v % 1.0) * T
        return ndi.map_coordinates(m, [y.ravel(), x.ravel()], order=1, mode="grid-wrap").reshape(u.shape)

    P, N = c.P, c.N
    w = np.abs(N) ** 4
    w /= np.maximum(w.sum(-1, keepdims=True), 1e-6)
    s = 1.0 / (r["tile"] * r["size_scale"])
    px = sample(P[..., 1] * s + 0.13, P[..., 2] * s + 0.41)
    py = sample(P[..., 0] * s + 0.57, P[..., 2] * s + 0.29)
    pz = sample(P[..., 0] * s + 0.71, P[..., 1] * s + 0.05)
    r4 = px * w[..., 0] + py * w[..., 1] + pz * w[..., 2]
    lo, hi = _hex(r["color_lo"]), _hex(r["color_hi"])
    col = lo[None, None] * (1 - r4[..., None]) + hi[None, None] * r4[..., None]
    col[~c.valid] = 0.5
    return col, {"coverage": round(float(r4[c.valid].mean()), 3)}


def gen_face_patches(c: Ctx, r):
    from PIL import Image, ImageDraw
    from scipy import ndimage as ndi
    from .meshio import edge_faces, face_normals

    me = c.mesh
    V, tris, uv = me["V"], me["tris"], me["uv"]
    slot = c.materials.index(r["material"])
    rock = c.mask(r["material"])
    fmat = me["mat"] == slot
    fn = face_normals(V, tris)
    nf = len(tris)
    par = list(range(nf))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    cosg = np.cos(np.radians(r["group_deg"]))
    for fs in edge_faces(tris).values():
        for i in fs:
            for j in fs:
                if i < j and fmat[i] and fmat[j] and fn[i] @ fn[j] > cosg:
                    par[find(i)] = find(j)
    # number the face groups by where they are, so the result does not depend on the file's face order
    roots = {}
    cent = V[tris].mean(1)
    for i in np.where(fmat)[0]:
        roots.setdefault(find(i), []).append(i)
    order = sorted(roots, key=lambda k: tuple(np.round(cent[roots[k]].mean(0), 3)))
    gid = {k: n for n, k in enumerate(order)}
    img = Image.new("I", (c.W, c.H), -1)
    dr = ImageDraw.Draw(img)
    for i in np.where(fmat)[0]:
        pts = [(float(uv[i, k, 0]) * c.W, float(uv[i, k, 1]) * c.H) for k in range(3)]
        dr.polygon(pts, fill=gid[find(i)] + 1)
    G = np.asarray(img, np.int32) - 1
    if (G < 0).all():
        raise HPError("no_faces", f"no faces of material '{r['material']}' in the mesh")
    miss = G < 0
    _, (iy, ix) = ndi.distance_transform_edt(miss, return_indices=True)
    G = G[iy, ix]
    rng = np.random.default_rng(int(r["seed"]))
    ng = len(order)
    g_val = rng.uniform(-1, 1, ng) * r["face_value"]
    g_warm = rng.uniform(-0.4, 1, ng) * r["face_warm"]
    g_seed = rng.integers(0, 1000, ng)
    seed = int(r["seed"])
    k = r["size_scale"]
    n1 = c.nz(r["scale"] * k, 3, seed + 3)
    n2 = c.nz(r["scale2"] * k, 2, seed + 11)
    gs = g_seed[G].astype(np.float32)
    pf = np.clip(0.65 * n1 + 0.35 * n2 + (gs / 1000.0 - 0.5) * 0.35, 0, 1)

    def step(x, e, w=0.035):
        return np.clip((x - e + w) / (2 * w), 0, 1)

    q = step(pf, 0.42) * 0.5 + step(pf, 0.62) * 0.5 - 0.5
    dv = g_val[G] + q * r["tier_value"]
    dw = g_warm[G] + q * r["tier_warm"]
    if rock.any():
        dv = dv - dv[rock].mean()
        dw = dw - dw[rock].mean() * 0.5
    col = np.stack([0.5 + dv + dw, 0.5 + dv, 0.5 + dv - dw * 1.4], -1)
    col[~rock] = 0.5
    return col, {"faces": int(fmat.sum()), "face_groups": ng}


def _grass_fields(c: Ctx, r, grass_name, rock_name):
    from scipy.spatial import cKDTree
    grass, rock = c.mask(grass_name), c.mask(rock_name)
    P = c.P
    gi, ri = np.argwhere(grass), np.argwhere(rock)
    if not len(gi):
        raise HPError("no_faces", f"no pixels of material '{grass_name}'")
    rs = np.random.default_rng(3)
    gsub = P[tuple(gi[_sample(rs, len(gi), 60000)].T)]
    d_rock = np.full((c.H, c.W), 9.0, np.float32)
    d_grass = np.full((c.H, c.W), 9.0, np.float32)
    dz = np.zeros((c.H, c.W), np.float32)
    if len(ri):
        rsub = P[tuple(ri[_sample(rs, len(ri), 60000)].T)]
        d_rock[grass] = cKDTree(rsub).query(P[grass])[0]
        dg, ig = cKDTree(gsub).query(P[rock])
        d_grass[rock] = dg
        dz[rock] = gsub[ig][:, 2] - P[rock][:, 2]
    return grass, rock, d_rock, d_grass, dz


def gen_grass_patches(c: Ctx, r):
    grass, rock, d_rock, _, _ = _grass_fields(c, r, r["material"], r["near"])
    s, k = int(r["seed"]), r["size_scale"]
    n1, n2, nd, nr = (c.nz(r["patch_scale"] * k, 3, s), c.nz(0.35 * k, 2, s + 1), c.nz(0.22 * k, 2, s + 2),
                      c.nz(0.08 * k, 2, s + 3))
    base_hex = c.palette(r["material"], "base") or "#728628"
    base = _hex(base_hex)
    neu = _hex(r["neutral"] or base_hex)
    yel, dark = _hex(r["yellow"]), _hex(r["dark"])
    pf = 0.7 * n1 + 0.3 * n2
    col = np.empty((c.H, c.W, 3), np.float32)
    col[:] = neu
    col = col * (1 - _ss(pf, 0.55, 0.62)[..., None]) + yel * _ss(pf, 0.55, 0.62)[..., None]
    col = col * (1 - _ss(pf, 0.38, 0.31)[..., None]) + dark * _ss(pf, 0.38, 0.31)[..., None]
    clear = _ss(nd, 0.88, 0.94) * _ss(n1, 0.35, 0.5)
    rim = (_ss((r["dirt_rim"] + 0.08 * (nr - 0.5) * 2) * k - d_rock, 0.0, 0.02 * k) * _ss(nd, 0.5, 0.65)
           if r["near"] else 0 * nd)
    dm = np.clip(np.maximum(clear, rim), 0, 1)
    d1, d2 = _hex(r["dirt"]), _hex(r["dirt2"])
    dcol = d1 * (1 - _ss(n2, 0.4, 0.6)[..., None]) + d2 * _ss(n2, 0.4, 0.6)[..., None]
    col = col * (1 - dm[..., None]) + dcol * dm[..., None]
    ratio = np.clip(col / np.maximum(base, 1e-3) / 2.0, 0, 1)
    ratio[~grass] = 0.5
    return ratio, {"dirt_cover": round(float(dm[grass].mean()), 3)}


def gen_grass_overhang(c: Ctx, r):
    grass, rock, _, d_grass, dz = _grass_fields(c, r, r["material"], r["onto"])
    s, k = int(r["seed"]), r["size_scale"]
    nr = c.nz(0.08 * k, 2, s + 3)
    ao = c.B.scalar("ao") if c.B.has("ao") else np.ones((c.H, c.W), np.float32)
    hang = (r["hang"] + r["hang_var"] * _ss(c.nz(0.18 * k, 2, s + 10), 0.35, 0.8) + 0.04 * (nr - 0.5)) * k
    side = np.abs(c.N[..., 2]) < 0.75
    a = _ss(hang - d_grass, 0.0, 0.02 * k) * (dz > -0.01 * k) * side * rock
    ecol = _hex(r["color"])[None, None] * (0.75 + 0.35 * ao[..., None])
    rgba = np.concatenate([np.clip(ecol, 0, 1), a[..., None]], -1)
    rgba[~c.valid] = 0
    return rgba, {"edge_px": int((a > 0.5).sum())}


def gen_cracks(c: Ctx, r):
    from scipy.spatial import cKDTree
    from .noise import fbm3

    rock, grass = c.mask(r["material"]), c.mask(r["near"])
    P, N = c.P, c.N
    z0 = float(c.bmin[2]) if r.get("height_ref", "bbox") == "bbox" else 0.0
    z0 = 0.0 if abs(z0) < 1e-3 else z0  # a model standing on the ground: same as absolute heights
    k = r["size_scale"]
    rng = np.random.default_rng(int(r["seed"]))
    RP, RN = P[rock], N[rock]
    img = np.zeros((c.H, c.W, 4), np.float32)
    if len(RP) < 10:
        return img, {"cracks": 0}
    tree = cKDTree(RP)
    if grass.any():
        gp = P[grass][rng.choice(int(grass.sum()), min(int(grass.sum()), 40000), replace=False)]
        dgr = cKDTree(gp).query(RP)[0]
    else:
        dgr = np.zeros(len(RP))
    ok = (np.abs(RN[:, 2]) < 0.35) & (dgr < 0.16 * k) & (RP[:, 2] - z0 > r["start_height"] * k)
    on_edges = r.get("start_on") == "edges"
    if on_edges:
        # level edges and splits only: a crack running down from an upright edge would just follow it
        pts = []
        for a, b in _mesh_edges(c, 24.0, concave=False) + _mesh_edges(c, 24.0, concave=True):
            L = np.linalg.norm(b - a)
            if L > 1e-6 and abs(b[2] - a[2]) / L < 0.6:
                pts.append(a + np.linspace(0, 1, max(2, int(L / (0.02 * k))))[:, None] * (b - a))
        ok &= cKDTree(np.concatenate(pts)).query(RP)[0] < 0.03 * k if pts else False
    cand = np.where(ok)[0]
    starts = []
    for _ in range(4000 if len(cand) else 0):
        if len(starts) >= r["count"]:
            break
        i = rng.choice(cand)
        if all(np.linalg.norm(RP[i] - RP[j]) > r["spacing"] * k for j in starts):
            starts.append(i)

    def walk(p0, n0, length, step=0.025 * k, wander=0.55, seed=0):
        rr = np.random.default_rng(seed)
        pts = [p0]
        p = p0.copy()
        side = np.cross(n0, [0, 0, 1.0])
        side /= max(np.linalg.norm(side), 1e-6)
        d = np.array([0, 0, -1.0]) + side * rr.uniform(-0.5, 0.5)
        for _ in range(int(length / step)):
            d = d / np.linalg.norm(d)
            d = d + side * rr.normal(0, wander) * 0.35 + np.array([0, 0, -0.15])
            q = p + step * d / np.linalg.norm(d)
            dist, j = tree.query(q)
            if dist > 0.05 * k or RP[j][2] - z0 < r["stop_height"] * k or abs(RN[j][2]) > 0.6:
                break
            p = RP[j]
            pts.append(p)
        return np.array(pts)

    seed = int(r["seed"])
    lo, hi = r["length"][0] * k, r["length"][1] * k
    paths = []
    for n, i in enumerate(starts):
        L = rng.uniform(lo, hi)
        pts = walk(RP[i], RN[i], L, seed=seed * 100 + n)
        if len(pts) < 6:
            continue
        w0 = rng.uniform(0.011, 0.018) * r["width_scale"] * k
        paths.append((pts, w0))
        if rng.random() < 0.5 and len(pts) > 12:
            b = rng.integers(len(pts) // 3, 2 * len(pts) // 3)
            bp = walk(pts[b], RN[tree.query(pts[b])[1]], L * 0.35, wander=0.9, seed=seed * 100 + n + 50)
            if len(bp) > 4:
                paths.append((bp, w0 * 0.6))
    alpha = np.zeros(len(RP), np.float32)
    wob = fbm3(RP, 0.05 * k, 2, 77)
    for pts, w0 in paths:
        t = np.linspace(0, 1, len(pts))
        prof = (np.clip(1 - t, 0, 1) ** 0.62 + 0.10 if on_edges
                else np.sin(np.pi * np.clip(t * 0.92 + 0.04, 0, 1)) ** 0.6)
        width = w0 * prof * (0.7 + 0.6 * fbm3(pts, 0.08 * k, 2, 9))
        pt = cKDTree(pts)
        near = tree.query_ball_point(pts, r=0.05 * k)
        idx = np.unique(np.concatenate([np.array(n, int) for n in near if len(n)]))
        dd, jj = pt.query(RP[idx])
        wv = width[jj] * (0.85 + 0.3 * wob[idx])
        if r["width_min"] > 0:
            wv = np.maximum(wv, r["width_min"] * np.sin(np.pi * np.clip(jj / max(len(pts) - 1, 1), 0, 1)) ** 0.3)
        al = np.clip((wv - dd) / (0.12 * wv + 0.0008) + 0.5, 0, 1)
        alpha[idx] = np.maximum(alpha[idx], al)
    img[rock, :3] = _hex(r["color"])
    img[rock, 3] = alpha
    return img, {"cracks": len(starts), "paths": len(paths)}


def _mesh_edges(c: Ctx, angle, concave, with_angle=False):
    """End points of the mesh's sharp edges: convex (concave=False) or concave ones (and their bend in degrees)."""
    from .meshio import edge_faces, face_normals
    me = c.mesh
    V, tris = me["V"], me["tris"]
    fn = face_normals(V, tris)
    fc = V[tris].mean(1)
    cosa = np.cos(np.radians(angle))
    out = []
    for (v0, v1), fs in edge_faces(tris).items():
        if len(fs) != 2:
            continue
        i, j = fs
        if fn[i] @ fn[j] > cosa:
            continue
        conv = (fc[j] - fc[i]) @ fn[i]
        if (not concave and conv > -1e-4) or (concave and conv < 1e-4):
            continue
        out.append((V[v0], V[v1]) + ((float(np.degrees(np.arccos(np.clip(fn[i] @ fn[j], -1, 1)))),) if with_angle else ()))
    return out


def gen_edge_highlight_mesh(c: Ctx, r):
    from scipy.spatial import cKDTree
    rock = c.mask(r["material"])
    cv = c.B.scalar("convex")
    k = r["size_scale"]
    th = 0.33 + 0.17 * c.nz(0.12 * k, 2, 81)
    al_bake = _ss(cv, th, th + 0.05)
    pts = []
    for a, b in _mesh_edges(c, r["angle"], concave=False):
        L = np.linalg.norm(b - a)
        n = max(2, int(L / (0.008 * k)))
        t = np.linspace(0, 1, n)[:, None]
        pts.append(a * (1 - t) + b * t)
    al_edge = np.zeros(rock.shape, np.float32)
    if pts and rock.any():
        de = np.full(rock.shape, 9.0, np.float32)
        de[rock] = cKDTree(np.concatenate(pts)).query(c.P[rock])[0]
        w = (0.006 + 0.018 * c.nz(0.15 * k, 2, 83)) * k
        al_edge = _ss(w - de, 0.0, 0.006 * k)
    al = np.maximum(al_bake, al_edge)
    gap = c.nz(0.20 * k, 2, 82)
    al *= 1 - _ss(gap, 1 - r["gap"] - 0.04, 1 - r["gap"] + 0.04)
    up = np.clip(c.N[..., 2] * 0.5 + 0.5, 0, 1)
    al *= 0.55 + 0.45 * _ss(up, 0.35, 0.8)
    if r["avoid"]:
        grass = c.mask(r["avoid"])
        if grass.any() and rock.any():
            gp = c.P[grass][np.random.default_rng(1).choice(int(grass.sum()), min(int(grass.sum()), 40000), replace=False)]
            dg = np.full(rock.shape, 9.0, np.float32)
            dg[rock] = cKDTree(gp).query(c.P[rock])[0]
            al *= _ss(dg, 0.06 * k, 0.12 * k)
    al *= rock
    img = np.zeros(rock.shape + (4,), np.float32)
    img[..., :3] = _hex(r["color"])
    img[..., 3] = al
    return img, {"edge_px": int((al > 0.5).sum()), "mesh_edges": len(pts)}


def _texel(c: Ctx):
    """Metres per texel (median), for anti-aliased lines."""
    v = c.valid[:, 1:] & c.valid[:, :-1]
    d = np.linalg.norm(c.P[:, 1:] - c.P[:, :-1], axis=-1)[v]
    return float(np.median(d)) if len(d) else 0.001


def gen_edge_line(c: Ctx, r):
    from scipy.spatial import cKDTree
    c = c.repaired()
    sel = c.mask(r["material"])
    k = r["size_scale"]
    seed = int(r["seed"])
    V = c.mesh["V"]
    zlo, zhi = float(V[:, 2].min()), float(V[:, 2].max())
    ground = zlo + 0.01 * (zhi - zlo)
    a0, a1 = r["angle"]
    segs, ends, force = [], [], []       # force: soft bends get a fainter line than sharp ones
    for a, b, bend in _mesh_edges(c, a0, concave=False, with_angle=True):
        if r["skip_ground"] and a[2] < ground and b[2] < ground:
            continue
        L = np.linalg.norm(b - a)
        segs.append(a + np.linspace(0, 1, max(2, int(L / (0.002 * k)) + 1))[:, None] * (b - a))
        force.append(np.full(len(segs[-1]), _ss(bend, a0, a1), np.float32))
        if bend > 0.5 * (a0 + a1):
            ends += [a, b]
    core = np.zeros(sel.shape, np.float32)
    if segs and sel.any():
        P = c.P[sel]
        d, near_i = cKDTree(np.concatenate(segs)).query(P, workers=-1)
        fc = np.concatenate(force)[near_i]
        n1 = c.nz(0.05 * k, 2, seed)[sel]
        n2 = c.nz(0.014 * k, 2, seed + 2)[sel]
        w = r["width"] * 0.5 * k * (1 + r["width_var"] * ((0.65 * n1 + 0.35 * n2) * 2 - 1))
        # corners: vertices where three or more sharp edges meet get a wider, brighter dab
        q, cnt = np.unique(np.round(np.array(ends).reshape(-1, 3), 5), axis=0, return_counts=True)
        q = q[cnt >= 3]
        near = (1 - _ss(cKDTree(q).query(P, workers=-1)[0], 0.0, 0.016 * k)) if len(q) else np.zeros(len(P))
        w = w * (1 + 0.9 * r["corner"] * near)
        px = _texel(c)
        a = np.clip((w * (0.6 + 0.4 * fc) - d) / (1.2 * px) + 0.5, 0, 1) * fc
        a *= (1 - r["fade"] * (1 - _ss(n1, 0.30, 0.50))) * (1 - r["corner"] * 0.6 * (1 - near))
        core[sel] = a
    glow = _ss(c.B.scalar("convex"), 0.05, 0.40) * sel if c.B.has("curvature") else 0 * core
    if r["skip_ground"]:
        glow = glow * _ss(c.P[..., 2], ground, ground + 0.03 * k)
    if c.B.has("ao"):
        vis = _ss(c.B.scalar("ao"), *r["crevice"])
        core, glow = core * vis, glow * vis
    warm = _hex(r["tint"])
    warm = 1 - r["tint_amount"] + r["tint_amount"] * warm / warm.mean()
    lift = np.maximum(core, r["glow"] * glow)[..., None] * r["gain"] * warm
    # kind light: the PNG holds ratio / 2, 0.5 grey leaves the paint as it is
    img = np.clip((1 + lift) / 2, 0, 1)
    img[~sel] = 0.5
    return img, {"edge_px": int((core > 0.4).sum()), "mesh_edges": len(segs)}


def gen_edge_dash(c: Ctx, r):
    """Width and breaks are read at the nearest point of the edge, so both sides of a line change together and a
    stroke ends in a point instead of fading out as a grey smear."""
    from scipy.spatial import cKDTree
    from .meshio import edge_faces, face_normals
    from .noise import fbm3
    c = c.repaired()
    sel = c.mask(r["material"])
    k, seed = r["size_scale"], int(r["seed"])
    me = c.mesh
    V, tris = np.asarray(me["V"], float), me["tris"]
    own = np.asarray(me["mat"]) == c.materials.index(r["material"])     # the cover's own edges draw nothing here
    fn, zlo, zhi = face_normals(V, tris), V[:, 2].min(), V[:, 2].max()
    ground = zlo + 0.01 * (zhi - zlo)
    a0, a1 = r["angle"]
    segs, force, ends, tan, high = [], [], [], [], []
    for (i, j), fs in edge_faces(tris).items():
        fs = [f for f in fs if own[f]]
        if len(fs) != 2:
            continue
        bend = np.degrees(np.arccos(np.clip(fn[fs[0]] @ fn[fs[1]], -1, 1)))
        a, b = V[i], V[j]
        far = V[[v for v in tris[fs[1]] if v not in (i, j)][0]]
        if bend < a0 or (far - a) @ fn[fs[0]] > 0 or r["skip_ground"] and max(a[2], b[2]) < ground:
            continue
        n = max(2, int(np.linalg.norm(b - a) / (0.003 * k)) + 1)
        segs.append(a + np.linspace(0, 1, n)[:, None] * (b - a))
        force.append(np.full(n, _ss(bend, a0, a1), np.float32))
        tan.append(np.repeat(((b - a) / max(np.linalg.norm(b - a), 1e-9))[None], n, 0))
        high.append(np.full(n, fn[fs[0]][2] + fn[fs[1]][2] + 1e-4 * len(segs)))
        if bend > 0.5 * (a0 + a1):
            ends += [a, b]
    core = np.zeros(sel.shape, np.float32)
    share = 0.0
    if segs and sel.any():
        E, fc = np.concatenate(segs).astype(np.float32), np.concatenate(force)
        if r["merge"] > 0:                          # the two edges of a narrow bevel are one line: keep the upper one
            T, h = np.concatenate(tan), np.concatenate(high)
            i, j = cKDTree(E).query_pairs(r["merge"] * k, output_type="ndarray").T
            o = E[j] - E[i]
            pair = (np.abs((T[i] * T[j]).sum(1)) > 0.9) & (np.abs((o * T[i]).sum(1)) < 0.35 * np.linalg.norm(o, axis=1))
            i, j = i[pair & (h[i] != h[j])], j[pair & (h[i] != h[j])]
            lower = np.zeros(len(E), bool)
            lower[np.where(h[i] < h[j], i, j)] = True
            E, fc = E[~lower], fc[~lower]
        rank = lambda x: np.argsort(np.argsort(x)).astype(np.float32) / max(len(x) - 1, 1)  # noqa: E731  (even 0..1)
        nw = rank(fbm3(E, r["vary_len"] * k, 2, seed))
        ng = rank(fbm3(E, r["gap_len"] * k, 2, seed + 7) + 0.25 * fbm3(E, 0.3 * r["gap_len"] * k, 1, seed + 9))
        open_ = np.clip((ng - r["gaps"]) / max(r["taper"], 1e-3), 0, 1) if r["gaps"] > 0 else np.ones(len(E))
        w = 0.5 * r["width"] * k * (1 - r["vary"] + r["vary"] * (0.15 + 2.1 * nw ** 1.8)) * open_ ** 0.7 * (0.55 + 0.45 * fc)
        q, cnt = np.unique(np.round(np.array(ends).reshape(-1, 3), 5), axis=0, return_counts=True)
        q = q[cnt >= 3]
        if len(q):                                  # corners where three edges meet get a dab
            w = w * (1 + r["corner"] * (1 - _ss(cKDTree(q).query(E)[0], 0.0, 3 * r["width"] * k)))
        share = float((open_ > 0.05).mean())
        d, near = cKDTree(E).query(c.P[sel], workers=-1)
        px = _texel(c)
        ww = w[near]
        thin = np.clip(2 * ww / px, 0, 1)           # thinner than a texel: fainter, not wider
        dry = 1 - r["dry"] * _ss(fbm3(c.P[sel], 0.022 * k, 2, seed + 11), 0.52, 0.72)     # bristle marks in the stroke
        core[sel] = (np.clip((np.maximum(ww, 0.5 * px) - d) / (1.3 * px) + 0.5, 0, 1) * thin * dry
                     * (0.62 + 0.38 * nw[near]))
    glow = _ss(c.B.scalar("convex"), 0.05, 0.40) * sel if r["glow"] > 0 and c.B.has("curvature") else 0 * core
    if c.B.has("ao"):
        vis = _ss(c.B.scalar("ao"), *r["crevice"])
        core, glow = core * vis, glow * vis
    warm = _hex(r["tint"])
    warm = 1 - r["tint_amount"] + r["tint_amount"] * warm / warm.mean()
    img = np.clip((1 + np.maximum(core, r["glow"] * glow)[..., None] * r["gain"] * warm) / 2, 0, 1)
    img[~sel] = 0.5
    return img, {"edge_px": int((core > 0.4).sum()), "drawn_share": round(share, 2)}


def gen_brush_patches(c: Ctx, r):
    from scipy.spatial import cKDTree
    from .noise import fbm3
    c = c.repaired()
    sel = c.mask(r["material"])
    img = np.zeros(sel.shape + (4,), np.float32)
    if not sel.any() or not r["colors"]:
        return img, {"coverage": 0.0}
    k = r["size_scale"]
    seed = int(r["seed"])
    rng = np.random.default_rng(seed)
    Q = c.P[sel].astype(np.float32)
    lo, hi = Q.min(0) - 0.05 * k, Q.max(0) + 0.05 * k
    wv = np.stack([fbm3(Q, 0.11 * k, 1, seed + 13 + i) - 0.5 for i in range(3)], -1)
    pal = np.stack([_hex(h) for h in r["colors"]])
    col = np.zeros((len(Q), 3), np.float32)
    al = np.zeros(len(Q), np.float32)
    for size, op in ((r["size"] * k, r["opacity"]), (r["size2"] * k, r["opacity"] * 0.55)):
        if size <= 0:
            continue
        n = int(min(np.prod((hi - lo) / size) * 1.6 + 8, 20000))
        S = rng.uniform(lo, hi, (n, 3))
        d, j = cKDTree(S).query(Q * [1, 1, 0.85] + wv * r["warp"] * k * 2.2 * size / max(r["size"] * k, 1e-6),
                                k=2, workers=-1)
        kind = rng.integers(0, len(pal), n)
        painted = rng.random(n) >= r["bare"]
        var = 0.8 + 0.4 * rng.random(n)
        g = j[:, 0]
        rim = _ss(d[:, 1] - d[:, 0], 0.0005 * k, 0.0045 * k)
        a = op * painted[g] * var[g] * (0.55 + 0.45 * rim)
        na = a + al * (1 - a)
        col = (pal[kind[g]] * a[:, None] + col * (al * (1 - a))[:, None]) / np.maximum(na, 1e-4)[:, None]
        al = na
    img[sel, :3] = col
    img[sel, 3] = al
    return img, {"coverage": round(float((al > 0.05).mean()), 3)}


def gen_hand_line(c: Ctx, r):
    from PIL import Image
    from scipy.spatial import cKDTree
    rock = c.mask(r["material"])
    valid = c.valid
    k = r["size_scale"]
    base_pts, split_pts = [], []
    for a, b in _mesh_edges(c, r["angle"], concave=True):
        d = b - a
        L = np.linalg.norm(d)
        n = max(2, int(L / (0.006 * k)))
        seg = a + np.linspace(0, 1, n)[:, None] * d
        (base_pts if abs(d[2]) / L < 0.55 else split_pts).append(seg)
    Pv = c.P[valid]
    lb = ls = np.zeros(valid.shape, np.float32)
    if base_pts:
        db = np.full(valid.shape, 9.0, np.float32)
        db[valid] = cKDTree(np.concatenate(base_pts)).query(Pv)[0]
        wb = (0.004 + 0.009 * c.nz(0.18 * k, 2, 91)) * k
        lb = _ss(wb - db, 0.0, 0.004 * k) * (1 - _ss(c.nz(0.30 * k, 2, 93), 0.66, 0.72))
    if split_pts:
        dsp = np.full(valid.shape, 9.0, np.float32)
        dsp[valid] = cKDTree(np.concatenate(split_pts)).query(Pv)[0]
        ws = (0.003 + 0.006 * c.nz(0.15 * k, 2, 92)) * k
        ls = _ss(ws - dsp, 0.0, 0.003 * k) * (1 - _ss(c.nz(0.22 * k, 2, 94), 0.50, 0.56)) * rock
    lg = np.zeros(valid.shape, np.float32)
    lip = c.image_file(r["lip_layer"]) if r["lip_layer"] else None
    if lip is not None:
        im = Image.open(lip).convert("RGBA")
        if im.size != (c.W, c.H):
            im = im.resize((c.W, c.H), Image.LANCZOS)
        ga = np.asarray(im, np.float32)[..., 3] / 255
        lg = _ss(ga, 0.03, 0.18) * (1 - _ss(ga, 0.30, 0.55)) * rock
        lg *= 1 - _ss(c.nz(0.25 * k, 2, 95), 0.58, 0.64)
    al = np.clip(np.maximum.reduce([lb, ls, lg * 0.85]), 0, 1) * valid
    img = np.zeros(valid.shape + (4,), np.float32)
    img[..., :3] = _hex(r["color"])
    img[..., 3] = al
    return img, {"line_px": int((al > 0.5).sum()), "lip": bool(lip)}


_FN = {"rust_variation": gen_rust_variation, "face_patches": gen_face_patches,
       "grass_patches": gen_grass_patches, "grass_overhang": gen_grass_overhang, "cracks": gen_cracks,
       "edge_highlight_mesh": gen_edge_highlight_mesh, "edge_line": gen_edge_line, "edge_dash": gen_edge_dash,
       "brush_patches": gen_brush_patches, "hand_line": gen_hand_line}
_FN.update(_STD_FN)
for _g in _W_PRESETS:
    from .weathering import gen_weathering as _gw  # noqa: E402
    _FN[_g] = _gw


def run(ctx: Ctx, recipe: dict, out: Path) -> dict:
    """Run one recipe and write its PNG (RGB for color / light kinds, RGBA for rgba)."""
    from PIL import Image
    r = full(recipe)
    arr, info = _FN[r["gen"]](ctx, r)
    out.parent.mkdir(parents=True, exist_ok=True)
    a8 = (np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8)
    Image.fromarray(a8, "RGBA" if a8.shape[-1] == 4 else "RGB").save(out)
    return {"gen": r["gen"], **info}


def regen(project, set_name, only=None) -> list[dict]:
    """Make every recipe image of a set again from its current bakes and mesh (in stack order, so a
    hand_line reads the grass overhang made just before it). Files are rewritten in place."""
    from .stack import Stack
    st = Stack(project, set_name)
    st.ensure()
    layers = [l for l in st.data["layers"] if l["type"] == "image" and l["params"].get("recipe")]
    if only:
        layers = [l for l in layers if l["id"] in only or l["name"] in only]
    if not layers:
        return []
    prev = copy.deepcopy(st.data)
    ctx = Ctx(project, set_name, st.data)
    done = []
    changed = False
    for l in layers:
        if not l["params"].get("file"):
            l["params"]["file"] = f"images/gen/{l['id']}.png"
            changed = True
        out = project.root / "sets" / set_name / l["params"]["file"]
        info = run(ctx, l["params"]["recipe"], out)
        done.append({"layer": l["id"], "name": l["name"], "file": l["params"]["file"], **info})
    if changed:
        st._save("smart regen: image files", prev)
    return done
