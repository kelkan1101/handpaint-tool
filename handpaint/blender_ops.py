"""Everything that needs Blender (bpy 4.2 as a Python module).

Imported lazily by the CLI, because loading bpy takes a second or two.
All geometry is kept in Blender's Z-up object space with transforms applied.
"""
from __future__ import annotations

import math
import os
import tempfile
import time
from pathlib import Path

# bpy resolves paths against the cwd on some calls; the shared project folder
# can make getcwd() fail, so run Blender from a private temp dir.
_WORKDIR = tempfile.mkdtemp(prefix="hp-blender-")
os.chdir(_WORKDIR)

import bpy  # noqa: E402
import bmesh  # noqa: E402,F401
import numpy as np  # noqa: E402

from .runtime import install_clean_exit  # noqa: E402

install_clean_exit()   # in-process scripts: exit with their own code, not bpy's (see runtime.py)

from .project import HPError  # noqa: E402

LOWPOLY = "HP_Low"
HIGHPOLY = "HP_High"


# --------------------------------------------------------------------------- scene / io
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _import_file(path: Path):
    ext = path.suffix.lower()
    before = set(bpy.data.objects)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path), merge_vertices=True)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    else:
        raise HPError("bad_mesh_format", f"unsupported mesh format '{ext}' (use .glb, .gltf, .fbx or .obj)")
    return [o for o in bpy.data.objects if o not in before]


def import_as_single_mesh(path: Path, name: str, require_uv: bool = False):
    """Import a file, join all its meshes into one object, apply transforms.

    require_uv (the lowpoly): every object must carry a UV map; one without is named in the error instead of
    being joined with UVs at (0, 0). Objects without faces are left out and listed in hp_skipped. Objects whose
    first UV map has another name are renamed to the first object's, so join keeps them all in UV0."""
    if not path.exists():
        raise HPError("missing_file", f"{path} does not exist")
    new = _import_file(path)
    meshes = [o for o in new if o.type == "MESH"]
    others = [o.name for o in new if o.type != "MESH"]
    if not meshes:
        raise HPError("no_mesh", f"{path.name} contains no mesh object",
                      hint="export the mesh object itself (not only empties, curves or armatures)")
    empty = [o.name for o in meshes if len(o.data.polygons) == 0]
    meshes = [o for o in meshes if len(o.data.polygons) > 0]
    if not meshes:
        raise HPError("no_mesh", f"{path.name}: the mesh object(s) {empty} have no faces",
                      objects=empty, hint="check the export: the mesh came out empty")
    if require_uv:
        def _has_uv(o):
            # an OBJ importer gives every object a UV map once the file has any `vt`; an object whose faces
            # had none ends up with all its UVs on one point, which counts as no UV
            if not o.data.uv_layers:
                return False
            uv = np.array([d.uv[:] for d in o.data.uv_layers[0].data], dtype=np.float64)
            return uv.size > 0 and float(np.ptp(uv, axis=0).max()) > 1e-6
        no_uv = [o.name for o in meshes if not _has_uv(o)]
        if no_uv:
            raise HPError("no_uv", f"{path.name}: object(s) {no_uv} have no UV map; every object of the lowpoly needs "
                          "UV0 (non-overlapping, inside 0..1)", objects=no_uv,
                          hint="unwrap those objects, or export them separately, then run hp new again")
        uv_name = meshes[0].data.uv_layers[0].name
        for o in meshes[1:]:
            if o.data.uv_layers[0].name != uv_name:
                o.data.uv_layers[0].name = uv_name     # join merges UV maps by name
    for o in empty:
        ob = bpy.data.objects.get(o)
        if ob is not None:
            bpy.data.objects.remove(ob, do_unlink=True)
    # keep names, not references: join() removes the joined objects, and a stale reference
    # raises "StructRNA of type Object has been removed" (files with several objects)
    part_names = [o.name for o in meshes]
    # the largest object's size: bake radii follow one prop, not how far apart props sit in an atlas file
    from mathutils import Vector
    diags = []
    for o in meshes:
        pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        diags.append((hi - lo).length)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    # unparent (glTF importer may add empties) while keeping the world transform
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for nm in others:
        o = bpy.data.objects.get(nm)
        if o is not None and o != obj:
            bpy.data.objects.remove(o, do_unlink=True)
    obj["hp_parts"] = ",".join(part_names)
    obj["hp_skipped"] = ",".join(empty)
    obj["hp_part_diag"] = float(max(diags))
    obj.name = name
    obj.data.name = name
    _weld(obj)
    return obj


WELD_SHUFFLE_ABOVE = 100000     # vertices; a sorted mesh of this size still welds in about 2 s


def _weld(obj):
    """Exporters split vertices along hard edges; weld them back so the mesh is
    connected (bevel, curvature and the region map need neighbours) and turn the
    split into sharp edges so shading does not change.

    Merge by Distance builds a tree over the vertices, and that takes time by the square of their number when they
    come already sorted, as the glTF importer leaves them (850 000 vertices of a plank wall: minutes instead of half
    a second). So the vertices of a large mesh are shuffled first. Smaller ones, every game-ready low poly among
    them, keep their order, because line art names its strokes by edge number."""
    bpy.context.view_layer.objects.active = obj
    for o in bpy.context.view_layer.objects:
        o.select_set(o == obj)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    if len(obj.data.vertices) > WELD_SHUFFLE_ABOVE:
        bpy.ops.mesh.sort_elements(type="RANDOMIZE", elements={"VERT"}, seed=1)
    bpy.ops.mesh.remove_doubles(threshold=1e-5, use_sharp_edge_from_normals=True)
    bpy.ops.object.mode_set(mode="OBJECT")


def export_glb(obj, path: Path):
    for o in bpy.context.view_layer.objects:
        o.select_set(o == obj)
    bpy.context.view_layer.objects.active = obj
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True,
                              export_materials="EXPORT", export_yup=True)


def mesh_info(obj) -> dict:
    me = obj.data
    me.calc_loop_triangles()
    co = np.array([v.co for v in me.vertices])
    lo, hi = co.min(0), co.max(0)
    return {
        "faces": len(me.polygons),
        "triangles": len(me.loop_triangles),
        "vertices": len(me.vertices),
        "uv_layers": [uv.name for uv in me.uv_layers],
        "materials": [m.name if m else "" for m in me.materials],
        "bbox_min": [round(float(x), 4) for x in lo],
        "bbox_max": [round(float(x), 4) for x in hi],
        "size": [round(float(x), 4) for x in hi - lo],
        "parts": [x for x in str(obj.get("hp_parts", "")).split(",") if x],
        "skipped_empty_objects": [x for x in str(obj.get("hp_skipped", "")).split(",") if x],
        "largest_part_diagonal": round(float(obj.get("hp_part_diag", 0.0)), 4) or None,
    }


# --------------------------------------------------------------------------- check
def _uv_triangles(obj):
    me = obj.data
    if not me.uv_layers:
        raise HPError("no_uv", "the lowpoly has no UV map; unwrap it before importing")
    me.calc_loop_triangles()
    uv = np.array([d.uv[:] for d in me.uv_layers[0].data], dtype=np.float64)
    tl = np.array([t.loops[:] for t in me.loop_triangles], dtype=np.int64)
    tp = np.array([t.polygon_index for t in me.loop_triangles], dtype=np.int64)
    tv = np.array([t.vertices[:] for t in me.loop_triangles], dtype=np.int64)
    return uv, tl, tp, tv


def _islands(obj, uv):
    """Face islands in UV space: faces sharing a vertex at the same UV coordinate."""
    me = obj.data
    parent = list(range(len(me.polygons)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    seen = {}
    for p in me.polygons:
        for li in p.loop_indices:
            key = (me.loops[li].vertex_index, round(uv[li, 0], 5), round(uv[li, 1], 5))
            if key in seen:
                ra, rb = find(seen[key]), find(p.index)
                if ra != rb:
                    parent[ra] = rb
            else:
                seen[key] = p.index
    roots = {}
    face_island = np.array([roots.setdefault(find(i), len(roots)) for i in range(len(parent))])
    return face_island, len(roots)


def _raster(tri_uv, size):
    """Yield (ys, xs) pixel-centre indices covered by a UV triangle (strict inside)."""
    p = tri_uv * size
    x0, y0 = np.floor(p.min(0)).astype(int)
    x1, y1 = np.ceil(p.max(0)).astype(int)
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1, size), min(y1, size)
    if x1 <= x0 or y1 <= y0:
        return None
    xs, ys = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
    a, b, c = p
    den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
    if abs(den) < 1e-12:
        return None
    w0 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / den
    w1 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / den
    w2 = 1 - w0 - w1
    eps = 1e-7
    m = (w0 > eps) & (w1 > eps) & (w2 > eps)
    return (ys[m] - 0.5).astype(int), (xs[m] - 0.5).astype(int)


def check(obj, size: int, min_padding_px: int = 4) -> dict:
    from scipy import ndimage

    me = obj.data
    uv, tl, tp, tv = _uv_triangles(obj)
    face_island, n_islands = _islands(obj, uv)
    tri_uv = uv[tl]                                     # (T,3,2)
    co = np.array([v.co for v in me.vertices])
    tri_co = co[tv]

    # out of 0..1
    oob = int(np.sum((uv < -1e-6) | (uv > 1 + 1e-6)))
    # flipped (mirrored) triangles
    e1, e2 = tri_uv[:, 1] - tri_uv[:, 0], tri_uv[:, 2] - tri_uv[:, 0]
    signed = 0.5 * (e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])
    flipped = int(np.sum(signed < 0))
    zero_uv = int(np.sum(np.abs(signed) < 1e-10))
    area3d = 0.5 * np.linalg.norm(np.cross(tri_co[:, 1] - tri_co[:, 0], tri_co[:, 2] - tri_co[:, 0]), axis=1)
    ok = (area3d > 1e-10) & (np.abs(signed) > 1e-10)
    texel = np.sqrt(np.abs(signed[ok]) / area3d[ok]) * size      # px per metre
    density = {
        "px_per_m_median": round(float(np.median(texel)), 1) if ok.any() else 0,
        "spread": round(float(texel.max() / texel.min()), 2) if ok.any() else 0,
    }

    # raster coverage per island
    cover = np.zeros((size, size), np.int16)
    label = np.zeros((size, size), np.int32)           # island id + 1
    overlap_mask = np.zeros((size, size), bool)
    for t in range(len(tl)):
        r = _raster(tri_uv[t], size)
        if r is None:
            continue
        ys, xs = r
        isl = face_island[tp[t]] + 1
        prev = label[ys, xs]
        overlap_mask[ys, xs] |= (prev != 0) & (prev != isl)
        cover[ys, xs] += 1
        label[ys, xs] = isl
    overlap_mask |= cover > 1
    overlap_px = int(overlap_mask.sum())
    used = float((label > 0).mean())

    # padding: smallest pixel distance between two different islands
    min_pad, pair = None, None
    for i in range(1, n_islands + 1):
        m = label == i
        if not m.any():
            continue
        others = (label > 0) & ~m
        if not others.any():
            continue
        dist = ndimage.distance_transform_edt(~m)
        d = float(dist[others].min()) - 1.0
        if min_pad is None or d < min_pad:
            min_pad, pair = d, i
    # mesh topology
    bm = bmesh.new()
    bm.from_mesh(me)
    non_manifold = sum(1 for e in bm.edges if len(e.link_faces) > 2)
    boundary = sum(1 for e in bm.edges if len(e.link_faces) == 1)
    bm.free()

    problems = []
    if oob:
        problems.append(f"{oob} UV points outside 0..1")
    if overlap_px:
        problems.append(f"{overlap_px} px where UV islands overlap")
    if min_pad is not None and min_pad < min_padding_px:
        problems.append(f"islands only {min_pad:.1f} px apart (need {min_padding_px})")
    warnings = []
    if flipped:
        warnings.append(f"{flipped} mirrored UV triangles (fine unless you need a tangent normal map)")
    if non_manifold:
        warnings.append(f"{non_manifold} non-manifold edges (bake works; region fill may need gap_close)")
    if density["spread"] and density["spread"] > 1.5:
        warnings.append(f"texel density varies {density['spread']}x between faces")
    return {
        "ok": not problems,
        "problems": problems,
        "warnings": warnings,
        "texture_size": size,
        "uv_islands": n_islands,
        "uv_used": round(used, 3),
        "uv_overlap_px": overlap_px,
        "uv_out_of_bounds": oob,
        "uv_flipped_triangles": flipped,
        "uv_zero_area_triangles": zero_uv,
        "min_padding_px": None if min_pad is None else round(min_pad, 1),
        "texel_density": density,
        "non_manifold_edges": non_manifold,
        "open_edges": boundary,
        "_label": label,
    }


def save_uv_layout(obj, path: Path, size: int, label=None):
    """UV layout picture: islands filled in soft colours, triangle edges dark."""
    from PIL import Image, ImageDraw

    uv, tl, tp, tv = _uv_triangles(obj)
    img = Image.new("RGB", (size, size), (40, 40, 44))
    if label is not None:
        rng = np.random.default_rng(3)
        pal = (rng.uniform(0.35, 0.8, (int(label.max()) + 1, 3)) * 255).astype(np.uint8)
        pal[0] = (40, 40, 44)
        img = Image.fromarray(pal[label][::-1])       # row 0 = v=1 at the top
    d = ImageDraw.Draw(img)
    for t in tl:
        pts = [(float(uv[i, 0] * size), float((1 - uv[i, 1]) * size)) for i in t]
        d.polygon(pts, outline=(20, 20, 20))
    img.save(path)


# --------------------------------------------------------------------------- bake
def _setup_cycles(samples: int):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = False          # Cycles denoise breaks on this build (noted earlier)
    sc.cycles.use_adaptive_sampling = False
    sc.render.threads_mode = "FIXED"
    sc.render.threads = os.cpu_count() or 4
    if sc.world is None:
        sc.world = bpy.data.worlds.new("HP_World")
    sc.world.use_nodes = True
    bg = sc.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (1, 1, 1, 1)
        bg.inputs[1].default_value = 0.0
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"


def _store_hp_id(obj):
    me = obj.data
    if "hp_id" in me.attributes:
        me.attributes.remove(me.attributes["hp_id"])
    attr = me.attributes.new("hp_id", "FLOAT", "FACE")
    attr.data.foreach_set("value", [float(p.material_index) for p in me.polygons])


# Share of open directions around the true surface normal, every direction counting the same (`contact` adds a
# second, short-range pass that deepens the crevice itself). The AO node weighs directions towards the normal it is
# given, so a normal that leans out of a crevice (bevel node, rounded high poly) sees more sky and the crevice
# comes out lighter than the walls beside it.
_OPEN_OSL = """
float open_share(point p, vector n, float dist, int rays, float seed) {
    vector t = normalize(cross(fabs(n[0]) < 0.9 ? vector(1, 0, 0) : vector(0, 1, 0), n));
    vector b = cross(n, t);
    int hit = 0;
    for (int i = 0; i < rays; i++) {
        point c = point(u * 7919 + i * 13.37 + seed, v * 7907 + i * 3.1, i);
        float z = (i + noise("cell", c)) / rays;
        float r = sqrt(max(0, 1 - z * z)), a = M_2PI * noise("cell", c + point(17.3, 5.9, 0.5));
        if (trace(p + n * dist * 1e-4, r * cos(a) * t + r * sin(a) * b + z * n, "maxdist", dist)) hit += 1;
    }
    return 1 - (float)hit / rays;
}
shader hp_open(string kind = "ao", float dist = 0.3, float near = 0.03, float contact = 0, float gain = 1.6,
               int rays = 24, output color Out = 0) {
    vector n = normalize(N);
    if (kind == "ao") {
        float o = open_share(P, n, dist, rays, 0);
        if (contact > 0) o *= mix(1, min(1, open_share(P, n, near, rays, 101)), contact);
        Out = color(o);
    } else {                                        /* curvature: convex - concave around 0.5 */
        float convex = 1 - open_share(P, -n, near, rays, 0), concave = 1 - open_share(P, n, near, rays, 101);
        Out = color(clamp(0.5 + 0.5 * gain * (convex - concave), 0, 1));
    }
}
"""


def _open_material(kind, s):
    m = bpy.data.materials.new(f"HP_Open_{kind}")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(em.outputs[0], out.inputs[0])
    t = bpy.data.texts.new("hp_open.osl")
    t.write(_OPEN_OSL)
    n = nt.nodes.new("ShaderNodeScript")
    n.script = t
    if "Out" not in n.outputs:
        raise HPError("osl_failed", "Blender could not compile the AO shader")
    for k, v in (("kind", kind), ("dist", s["ao_distance"]), ("near", s["curv_distance"]),
                 ("contact", s.get("ao_contact", 0.0)), ("gain", s.get("curv_gain", 1.6))):
        n.inputs[k].default_value = v
    nt.links.new(n.outputs["Out"], em.inputs["Color"])
    return m


def _bake_material(kind: str, s: dict, bbox_min, bbox_size):
    """Emission material whose colour is the map `kind`."""
    if kind == "ao" and s.get("ao_mode") == "even" or kind == "curvature" and s.get("curv_mode") == "even":
        return _open_material(kind, s)
    m = bpy.data.materials.new(f"HP_Bake_{kind}")
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(em.outputs[0], out.inputs[0])
    N = nt.nodes.new
    L = nt.links.new

    def ao(distance, inside=False, local=True, samples=16, normal=None):
        a = N("ShaderNodeAmbientOcclusion")
        a.samples = min(samples, s.get("node_samples", 16))
        a.inside = inside
        a.only_local = local
        a.inputs["Distance"].default_value = distance
        if normal is not None:
            L(normal, a.inputs["Normal"])
        return a.outputs["AO"]

    def math(op, a, b=None, c=None, clamp=False):
        n = N("ShaderNodeMath")
        n.operation = op
        n.use_clamp = clamp
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                L(v, n.inputs[i])
        return n.outputs[0]

    def bevel_normal():
        b = N("ShaderNodeBevel")
        b.samples = 16
        b.inputs["Radius"].default_value = s["bevel_radius"]
        return b.outputs["Normal"]

    if kind == "ao":
        v = ao(s["ao_distance"], local=False, samples=32, normal=bevel_normal())
        L(v, em.inputs["Color"])
    elif kind == "thickness":
        thick = ao(s["ao_distance"] * 0.5, inside=True, samples=32)
        L(math("SUBTRACT", 1.0, thick, clamp=True), em.inputs["Color"])
    elif kind == "curvature":
        bn = bevel_normal()
        convex = math("SUBTRACT", 1.0, ao(s["curv_distance"], inside=True, samples=32))
        concave = math("SUBTRACT", 1.0, ao(s["curv_distance"], samples=32, normal=bn))
        diff = math("SUBTRACT", convex, concave)
        v = math("MULTIPLY_ADD", diff, 0.5 * s.get("curv_gain", 1.6), 0.5)
        L(math("MAXIMUM", math("MINIMUM", v, 1.0), 0.0), em.inputs["Color"])
    elif kind == "normal_os":
        vm = N("ShaderNodeVectorMath")
        vm.operation = "MULTIPLY_ADD"
        L(bevel_normal(), vm.inputs[0])
        vm.inputs[1].default_value = (0.5, 0.5, 0.5)
        vm.inputs[2].default_value = (0.5, 0.5, 0.5)
        L(vm.outputs[0], em.inputs["Color"])
    elif kind == "position":
        tc = N("ShaderNodeTexCoord")
        sub = N("ShaderNodeVectorMath")
        sub.operation = "SUBTRACT"
        L(tc.outputs["Object"], sub.inputs[0])
        sub.inputs[1].default_value = bbox_min
        div = N("ShaderNodeVectorMath")
        div.operation = "DIVIDE"
        L(sub.outputs[0], div.inputs[0])
        div.inputs[1].default_value = [max(x, 1e-6) for x in bbox_size]
        L(div.outputs[0], em.inputs["Color"])
    elif kind == "id":
        at = N("ShaderNodeAttribute")
        at.attribute_type = "GEOMETRY"
        at.attribute_name = "hp_id"
        hue = math("FRACT", math("MULTIPLY_ADD", at.outputs["Fac"], 0.61803, 0.08))
        cc = N("ShaderNodeCombineColor")
        cc.mode = "HSV"
        L(hue, cc.inputs[0])
        cc.inputs[1].default_value = 0.65
        cc.inputs[2].default_value = 0.9
        L(cc.outputs[0], em.inputs["Color"])
    else:
        raise HPError("unknown_map", f"no bake recipe for '{kind}'")
    return m


def _assign_only(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def _img_array(img):
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    return px.reshape(h, w, 4)[..., :3].copy()       # bottom row first, as Blender keeps it


def _probe_material(low_side, near=0.0):
    """Emission = object position + 100, + 1000 where the ray met the back of a face. 0 = the ray met nothing.
    With `near`: y alone + 1000 where less than 0.3 of the surroundings within that distance is open."""
    m = bpy.data.materials.new("HP_Probe")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    add = nt.nodes.new("ShaderNodeVectorMath")
    add.operation = "ADD"
    nt.links.new(tc.outputs["Object"], add.inputs[0])
    ge = nt.nodes.new("ShaderNodeNewGeometry")
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY_ADD"
    nt.links.new(ge.outputs["Backfacing"], mul.inputs[0])
    mul.inputs[1].default_value = 0.0 if low_side else 1000.0
    mul.inputs[2].default_value = 100.0
    if near:
        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = 32
        ao.inputs["Distance"].default_value = near
        shut = nt.nodes.new("ShaderNodeMath")
        shut.operation = "LESS_THAN"
        shut.inputs[1].default_value = 0.3
        nt.links.new(ao.outputs["AO"], shut.inputs[0])
        y = nt.nodes.new("ShaderNodeMath")
        y.operation = "MULTIPLY_ADD"
        y.inputs[1].default_value = 1000.0
        nt.links.new(shut.outputs[0], y.inputs[0])
        nt.links.new(mul.outputs[0], y.inputs[2])
        xyz = nt.nodes.new("ShaderNodeCombineXYZ")
        for i, n in enumerate((mul, y, mul)):
            nt.links.new(n.outputs[0], xyz.inputs[i])
        nt.links.new(xyz.outputs[0], add.inputs[1])
    else:
        nt.links.new(mul.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def _bake_into(low, high, mat_low, size, bake_type="EMIT", cage=None, reach=0.0, **kw):
    img = bpy.data.images.new("HP_tmp", size, size, alpha=False, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    tex = mat_low.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = img
    mat_low.node_tree.nodes.active = tex
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    low.select_set(True)
    bpy.context.view_layer.objects.active = low
    if high is not None:
        high.select_set(True)
        kw.update(use_selected_to_active=True, cage_extrusion=cage, max_ray_distance=reach)
    bpy.ops.object.bake(type=bake_type, margin=0, **kw)
    a = _img_array(img)
    bpy.data.images.remove(img)
    mat_low.node_tree.nodes.remove(tex)
    return a


def _nearest_inside(inside):
    from scipy import ndimage
    return ndimage.distance_transform_edt(~inside, return_distances=False, return_indices=True)


class _Projection:
    """Which ray start distance to use for each texel, so every texel reads the high surface next to it.

    One distance for the whole model cannot work: too short and the ray starts under the high poly's rounded
    crevice, too long and it starts inside the neighbouring stone. Both read another part of the model. So a few
    distances are probed with a cheap position bake, and each texel keeps the one that lands nearest."""

    def __init__(self, low, high, size, diag, base):
        from scipy import ndimage
        self.size = size
        _setup_cycles(1)
        pm = _probe_material(True)
        _assign_only(low, pm)
        ref = _bake_into(low, None, pm, size)
        self.inside = ref[..., 0] > 50
        # pieces laid over each other (roof tiles, planks): a short distance starts under the top piece and lands on
        # the covered one below it, which is nearer to the low poly but always black. Any open surface goes first.
        _assign_only(high, _probe_material(False, near=0.02 * diag))
        self.cages = sorted({round(base, 5), *(round(diag * f, 5) for f in (0.0015, 0.005, 0.015, 0.045))})
        err, shut = [], []
        for c in self.cages:
            h = _bake_into(low, high, pm, size, cage=c, reach=2 * c)
            k = (h[..., 0] < 500) & (h[..., 1] > 500)
            h[..., 1] -= 1000 * k
            lost = (h[..., 0] < 50) | (h[..., 0] > 500)
            shut.append(ndimage.binary_closing(k | lost, iterations=3))    # no lone texel left inside a covered area
            e = np.linalg.norm(h - ref, axis=-1)
            e[lost] = np.inf
            err.append(e)
        err = np.stack(err)
        base_i = self.cages.index(round(base, 5))
        err_base = err[base_i].copy()
        _assign_only(high, _probe_material(False))
        open_err = np.where(np.stack(shut), np.inf, err)
        far = open_err.min(0) > 0.04 * diag                 # no open surface close by: the covered one is right
        err = np.where(far, err, open_err)
        self.pick = err.argmin(0)
        self.miss = self.inside & ~np.isfinite(err.min(0))
        # the usual distance stays wherever it already reads the right surface: fewer extra bakes
        self.pick = np.where(err[base_i] <= err.min(0) + 0.003 * diag, base_i, self.pick)
        self.stats = {"distances": self.cages,
                      "misread_before": round(float((err_base[self.inside] > 0.04 * diag).mean()), 4),
                      "unresolved": round(float(self.miss[self.inside].mean()), 4)}
        # triangle of each texel, so a distance only bakes the faces that use it
        from PIL import Image, ImageDraw
        me = low.data
        me.calc_loop_triangles()
        im = Image.new("I", (size, size), 0)
        dr = ImageDraw.Draw(im)
        uv = me.uv_layers.active.data
        for t in me.loop_triangles:
            dr.polygon([(uv[i].uv[0] * size, uv[i].uv[1] * size) for i in t.loops], fill=t.polygon_index + 1)
        poly = np.asarray(im, np.int32) - 1
        self.parts = []
        for i, c in enumerate(self.cages):
            use = self.inside & ~self.miss & (self.pick == i)
            near = ndimage.binary_dilation(use, iterations=2)       # texels on an edge may belong to the next face
            faces = np.unique(poly[near & (poly >= 0)])
            if not len(faces):
                continue
            part = self._part(low, faces)
            _assign_only(part, pm)
            part.hide_render = False
            h = _bake_into(part, high, pm, size, cage=c, reach=2 * c)
            part.hide_render = True
            use &= (h[..., 0] > 50) & (h[..., 0] < 500) & (np.linalg.norm(h - ref, axis=-1) < 0.04 * diag)
            self.parts.append((c, use, part))
        done = np.zeros_like(self.inside)
        for _, use, _p in self.parts:
            done |= use
        self.miss = self.inside & ~done
        self.stats["unresolved"] = round(float(self.miss[self.inside].mean()), 4)
        self.fill = self._nearest(ref)

    @staticmethod
    def _part(low, faces):
        import bmesh
        o = low.copy()
        o.data = low.data.copy()
        bpy.context.collection.objects.link(o)
        bm = bmesh.new()
        bm.from_mesh(o.data)
        keep = set(int(f) for f in faces)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep], context="FACES_ONLY")
        bm.to_mesh(o.data)
        bm.free()
        o.hide_render = True
        return o

    def _nearest(self, ref):
        from scipy.spatial import cKDTree
        good = self.inside & ~self.miss
        if not self.miss.any() or not good.any():
            return None
        _, j = cKDTree(ref[good]).query(ref[self.miss])
        ys, xs = np.nonzero(good)
        return ys[j], xs[j]

    def bake(self, high, bake_type="EMIT", **kw):
        out = np.zeros((self.size, self.size, 3), np.float32)
        for c, use, part in self.parts:
            m = bpy.data.materials.new("HP_Part")
            m.use_nodes = True
            _assign_only(part, m)
            part.hide_render = False
            a = _bake_into(part, high, m, self.size, bake_type, cage=c, reach=2 * c, **kw)
            part.hide_render = True
            out[use] = a[use]
        if self.fill is not None:
            out[self.miss] = out[self.fill]
        iy, ix = _nearest_inside(self.inside)
        return out[iy, ix]


def _relief(img, size, low_path, out_dir, bbox_min, bbox_size):
    """Height of the high poly over the low one: from the position bake's float image, before it is cut to 0..1."""
    from .meshio import read_glb
    from .standard import write_relief
    px = np.empty(size * size * 4, np.float32)
    img.pixels.foreach_get(px)
    ph = px.reshape(size, size, 4)[::-1, :, :3] * np.array(bbox_size, np.float32) + np.array(bbox_min, np.float32)
    rng = write_relief(ph, read_glb(low_path), out_dir / "relief.png")
    return {"file": str(out_dir / "relief.png"), "bits": 16, "seconds": 0.0, "from_highpoly": True,
            "range_m": round(rng, 5)}


def bake_maps(low_path: Path, out_dir: Path, size: int, settings: dict, maps: list[str],
              high_path: Path | None = None, log=print) -> dict:
    """Bake `maps` for the lowpoly into out_dir/<map>.png. Returns timings."""
    reset_scene()
    low = import_as_single_mesh(low_path, LOWPOLY)
    _store_hp_id(low)
    high = import_as_single_mesh(high_path, HIGHPOLY) if high_path else None
    info = mesh_info(low)
    bbox_min, bbox_size = info["bbox_min"], [max(x, 1e-6) for x in info["size"]]
    sc = bpy.context.scene
    sc.render.bake.margin = settings["margin_px"]
    sc.render.bake.margin_type = "EXTEND"
    out_dir.mkdir(parents=True, exist_ok=True)
    done = {}
    proj = None
    even = settings.get("ao_mode") == "even" or settings.get("curv_mode") == "even"
    if high is not None and settings.get("projection") == "nearest":
        proj = _Projection(low, high, size, info["largest_part_diagonal"] if "largest_part_diagonal" in info
                           else float(np.linalg.norm(bbox_size)), settings.get("cage_extrusion", 0.02))
        low.hide_render = True
        log(f"projection: {proj.stats}")
    for kind in maps:
        t0 = time.time()
        bits = 16 if kind in ("curvature", "normal_os", "position", "normal_ts") else 8
        noisy = kind in ("ao", "curvature", "thickness", "normal_os")
        _setup_cycles(settings["samples"] if noisy else 4)
        sc.cycles.shading_system = even and kind in ("ao", "curvature")
        img = bpy.data.images.new(f"HP_{kind}", size, size, alpha=False, float_buffer=True)
        img.colorspace_settings.name = "Non-Color"
        use_high = high is not None and kind not in ("id",)
        if kind == "normal_ts" and high is None:
            log("skip normal_ts: needs a highpoly")
            continue
        target = low
        if kind != "normal_ts":
            mat = _bake_material(kind, settings, bbox_min, bbox_size)
            _assign_only(low, mat)
            if use_high:
                _assign_only(high, _bake_material(kind, settings, bbox_min, bbox_size))
                # target image lives on the lowpoly's material
        else:
            mat = bpy.data.materials.new("HP_Bake_nts")
            mat.use_nodes = True
            _assign_only(low, mat)
            _assign_only(high, bpy.data.materials.new("HP_High_nts"))
        if proj is not None and use_high:
            px = proj.bake(high, "NORMAL" if kind == "normal_ts" else "EMIT",
                           **({"normal_space": "TANGENT"} if kind == "normal_ts" else {}))
            if kind == "ao" and settings.get("ao_mode") == "even" and settings.get("ao_low_floor", True):
                # the low poly's own crevices as a lower bound: covers the few texels no ray distance reads right
                high.hide_render, low.hide_render = True, False
                m = _open_material("ao", settings)
                _assign_only(low, m)
                a = _bake_into(low, None, m, size)
                high.hide_render, low.hide_render = False, True
                t = np.clip((a - 0.5) / 0.35, 0, 1)
                a = a + (1 - a) * t * t * (3 - 2 * t)        # deep crevices only: flat facets of the low stay out
                px = np.where(proj.inside[..., None], np.minimum(px, a), px)
                iy, ix = _nearest_inside(proj.inside)
                px = px[iy, ix]
            img.pixels.foreach_set(np.concatenate([px, np.ones((size, size, 1), np.float32)], -1).ravel())
            path = out_dir / f"{kind}.png"
            _save_png(img, path, bits, smooth=settings.get("smooth_px", 1.2) if noisy else 0.0,
                      mask=_uv_mask(low, size) if noisy else None)
            if kind == "position":
                done["relief"] = _relief(img, size, low_path, out_dir, bbox_min, bbox_size)
            done[kind] = {"file": str(path), "bits": bits, "seconds": round(time.time() - t0, 1),
                          "from_highpoly": True, "projection": proj.stats}
            log(f"baked {kind} in {done[kind]['seconds']} s")
            continue
        low.hide_render = False
        tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = img
        mat.node_tree.nodes.active = tex
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        low.select_set(True)
        bpy.context.view_layer.objects.active = target
        bake_kw = dict(type="NORMAL" if kind == "normal_ts" else "EMIT", margin=settings["margin_px"])
        if use_high:
            high.select_set(True)
            bake_kw.update(use_selected_to_active=True, cage_extrusion=settings.get("cage_extrusion", 0.02))
        if kind == "normal_ts":
            bake_kw.update(normal_space="TANGENT")
        bpy.ops.object.bake(**bake_kw)
        path = out_dir / f"{kind}.png"
        _save_png(img, path, bits, smooth=settings.get("smooth_px", 1.2) if noisy else 0.0,
                  mask=_uv_mask(low, size) if noisy else None)
        if kind == "position" and use_high:
            done["relief"] = _relief(img, size, low_path, out_dir, bbox_min, bbox_size)
        done[kind] = {"file": str(path), "bits": bits, "seconds": round(time.time() - t0, 1),
                      "from_highpoly": bool(use_high)}
        log(f"baked {kind} in {done[kind]['seconds']} s")
    return done


_MASKS = {}


def _uv_mask(obj, size):
    """Pixels covered by UV triangles (image rows top-down), grown 2 px."""
    from scipy import ndimage

    key = (obj.name, size)
    if key not in _MASKS:
        uv, tl, tp, tv = _uv_triangles(obj)
        m = np.zeros((size, size), bool)
        for t in uv[tl]:
            r = _raster(t, size)
            if r is not None:
                m[r] = True
        _MASKS[key] = ndimage.binary_dilation(m[::-1], iterations=2)
    return _MASKS[key]


def _save_png(img, path: Path, bits: int, smooth: float = 0.0, mask=None):
    """Write a float bake image as a linear (non-colour) PNG.

    Noisy maps (AO-based) are smoothed with a Gaussian that only mixes pixels
    inside the UV islands, so the margin colour never bleeds in.
    """
    from PIL import Image
    from scipy import ndimage

    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)[::-1, :, :3]               # Blender stores bottom row first
    if smooth > 0 and mask is not None:
        mf = mask.astype(np.float32)
        wsum = ndimage.gaussian_filter(mf, smooth)
        out = np.empty_like(px)
        for c in range(3):
            out[..., c] = ndimage.gaussian_filter(px[..., c] * mf, smooth) / np.maximum(wsum, 1e-4)
        px = np.where(mask[..., None], out, px)
    px = np.clip(px, 0, 1)
    if bits == 16:
        arr = np.round(px * 65535).astype(np.uint16)
        # Pillow has no 16-bit RGB writer: split to I;16 isn't RGB; use numpy -> PNG via imageio-like encoder
        _write_png16(arr, path)
    else:
        Image.fromarray(np.round(px * 255).astype(np.uint8), "RGB").save(path)


def _write_png16(arr, path: Path):
    """Minimal 16-bit RGB PNG writer (zlib)."""
    import struct
    import zlib

    h, w, _ = arr.shape
    raw = b"".join(b"\x00" + arr[y].astype(">u2").tobytes() for y in range(h))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    Path(path).write_bytes(png)


# --------------------------------------------------------------------------- preview render
CAMERAS = {
    # name: (rotation in degrees XYZ, orthographic)
    # Blender is Z-up; the camera sits at +X/-Y looking back towards the origin,
    # which is the usual "front-right, from above" view of an isometric game.
    "iso_game": ((60.0, 0.0, 45.0), True),
    "front": ((90.0, 0.0, 0.0), True),
    "three_quarter": ((65.0, 0.0, 30.0), False),
    "top": ((0.0, 0.0, 0.0), True),
    "back": ((60.0, 0.0, -135.0), True),
}
SAVED_CAMERAS: dict = {}  # name -> camera solved from a reference picture (refcam.py), filled by the caller


def render_maps_on_mesh(low_path: Path, bake_dir: Path, maps: list[str], out_dir: Path,
                        camera: str = "iso_game", res: int = 512, log=print) -> dict:
    """Render the mesh with each baked map shown as flat colour (no lighting)."""
    reset_scene()
    low = import_as_single_mesh(low_path, LOWPOLY)
    info = mesh_info(low)
    _setup_cycles(8)
    sc = bpy.context.scene
    sc.render.resolution_x = sc.render.resolution_y = res
    sc.render.film_transparent = False
    sc.world.node_tree.nodes["Background"].inputs[0].default_value = (0.16, 0.16, 0.18, 1)
    sc.world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    sc.view_settings.view_transform = "Standard"
    cam = _make_camera(info, camera)
    sc.camera = cam
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {}
    for kind in maps:
        p = bake_dir / f"{kind}.png"
        if not p.exists():
            continue
        m = bpy.data.materials.new(f"HP_View_{kind}")
        m.use_nodes = True
        nt = m.node_tree
        for n in list(nt.nodes):
            nt.nodes.remove(n)
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        em = nt.nodes.new("ShaderNodeEmission")
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(p))
        tex.image.colorspace_settings.name = "Non-Color"
        tex.interpolation = "Closest" if kind == "id" else "Linear"
        nt.links.new(tex.outputs[0], em.inputs[0])
        nt.links.new(em.outputs[0], out.inputs[0])
        _assign_only(low, m)
        path = out_dir / f"view_{camera}_{kind}.png"
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        result[kind] = str(path)
        log(f"rendered {path.name}")
    return result


def _make_camera(info, name):
    from mathutils import Matrix, Vector

    if name in SAVED_CAMERAS:
        c = SAVED_CAMERAS[name]
        cam_data = bpy.data.cameras.new("HP_Cam")
        cam = bpy.data.objects.new("HP_Cam", cam_data)
        bpy.context.scene.collection.objects.link(cam)
        cam.matrix_world = Matrix.Translation(c["eye"]) @ Matrix(c["rot"]).transposed().to_4x4()
        cam_data.sensor_width = 36
        cam_data.lens = 36 * c["f"] / c["res"]
        cam_data.shift_x = 0.5 - c["centre"][0] / c["res"]
        cam_data.shift_y = c["centre"][1] / c["res"] - 0.5
        far = max((Vector(p) - cam.matrix_world.translation).length for p in (info["bbox_min"], info["bbox_max"]))
        cam_data.clip_start, cam_data.clip_end = far / 1000, far * 20
        return cam
    rot, ortho = CAMERAS[name]
    cam_data = bpy.data.cameras.new("HP_Cam")
    cam = bpy.data.objects.new("HP_Cam", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    cam.rotation_euler = [math.radians(a) for a in rot]
    lo, hi = Vector(info["bbox_min"]), Vector(info["bbox_max"])
    center = (lo + hi) / 2
    radius = (hi - lo).length / 2
    fwd = cam.rotation_euler.to_matrix() @ Vector((0, 0, -1))
    if ortho:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = radius * 2.15
        cam.location = center - fwd * radius * 4
    else:
        cam_data.lens = 50
        cam.location = center - fwd * radius * 3.6
    cam_data.clip_end = radius * 20
    return cam


def render_textures(low_path: Path, images: dict, out_dir: Path, cameras=("iso_game",),
                    res: int = 512, lighting: str = "flat", log=print) -> dict:
    """Render the mesh once per (image, camera).

    images: {label: png path} holding sRGB colour textures (albedo previews).
    lighting: "flat" shows the texture as is (the look is painted in);
              "game" adds one sun with cast shadows and a soft sky, close to the game shader.
    """
    reset_scene()
    low = import_as_single_mesh(low_path, LOWPOLY)
    info = mesh_info(low)
    _setup_cycles(8 if lighting == "flat" else 24)
    sc = bpy.context.scene
    sc.render.resolution_x = sc.render.resolution_y = res
    bg = sc.world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.16, 0.16, 0.18, 1) if lighting == "flat" else (0.55, 0.6, 0.7, 1)
    bg.inputs[1].default_value = 1.0 if lighting == "flat" else 0.45
    if lighting == "game":
        sun = bpy.data.objects.new("HP_Sun", bpy.data.lights.new("HP_Sun", "SUN"))
        sun.data.energy = 2.2
        sun.data.angle = math.radians(6)
        sun.rotation_euler = (math.radians(50), 0, math.radians(-30))
        sc.collection.objects.link(sun)
        # a ground plane so the object casts a contact shadow
        bpy.ops.mesh.primitive_plane_add(size=max(info["size"]) * 6, location=(0, 0, info["bbox_min"][2] - 0.001))
        ground = bpy.context.active_object
        gm = bpy.data.materials.new("HP_Ground")
        gm.use_nodes = True
        gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.32, 0.3, 0.27, 1)
        gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
        ground.data.materials.append(gm)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {}
    for cam_name in cameras:
        cam = _make_camera(info, cam_name)
        sc.camera = cam
        for label, p in images.items():
            m = bpy.data.materials.new(f"HP_View_{label}")
            m.use_nodes = True
            nt = m.node_tree
            for n in list(nt.nodes):
                nt.nodes.remove(n)
            out = nt.nodes.new("ShaderNodeOutputMaterial")
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(str(p), check_existing=False)
            tex.image.colorspace_settings.name = "sRGB"
            if lighting == "flat":
                sh = nt.nodes.new("ShaderNodeEmission")
            else:
                sh = nt.nodes.new("ShaderNodeBsdfDiffuse")
            nt.links.new(tex.outputs[0], sh.inputs[0])
            nt.links.new(sh.outputs[0], out.inputs[0])
            _assign_only(low, m)
            path = out_dir / f"view_{cam_name}_{lighting}_{label}.png"
            sc.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            result.setdefault(cam_name, {})[label] = str(path)
            log(f"rendered {path.name}")
    return result


# --------------------------------------------------------------------------- line art source
def extract_lineart(low_path: Path, size: int, angle_deg: float = 30.0) -> dict:
    """Edge strokes for line art, and a face-group raster for regions.

    A stroke is one mesh edge that is a hard edge (dihedral angle above
    angle_deg), a material border, or an open edge. For every face that uses the
    edge it stores the edge's two UV points on that face ("sides"), so the ink is
    drawn on both sides of a UV seam and meets up in 3D.

    Face groups are faces joined across soft edges of the same material; each
    pixel gets its group index (-1 outside the UV islands).
    """
    import bmesh as _bm

    reset_scene()
    low = import_as_single_mesh(low_path, LOWPOLY)
    me = low.data
    bm = _bm.new()
    bm.from_mesh(me)
    uvl = bm.loops.layers.uv.active
    if uvl is None:
        raise HPError("no_uv", "mesh has no UV map")
    lim = math.radians(angle_deg)
    strokes = []
    hard = set()
    for e in bm.edges:
        faces = list(e.link_faces)
        kinds = []
        convex = None
        if len(faces) == 1:
            kinds.append("open_edge")
        elif len(faces) >= 2:
            ang = e.calc_face_angle(0.0)
            if ang > lim:
                kinds.append("hard_edge")
                convex = e.calc_face_angle_signed(0.0) > 0
            if len({f.material_index for f in faces}) > 1:
                kinds.append("material_border")
        if not kinds:
            continue
        hard.add(e.index)
        v0, v1 = e.verts
        sides = []
        for f in faces:
            uv0 = uv1 = None
            for lp in f.loops:
                if lp.vert == v0:
                    uv0 = list(lp[uvl].uv)
                elif lp.vert == v1:
                    uv1 = list(lp[uvl].uv)
            if uv0 is not None and uv1 is not None:
                sides.append({"face": f.index, "material": f.material_index,
                              "uv": [[round(uv0[0], 6), round(uv0[1], 6)], [round(uv1[0], 6), round(uv1[1], 6)]]})
        strokes.append({
            "id": f"E{e.index}",
            "kinds": kinds,
            "convex": convex,
            "pos": [[round(c, 5) for c in v0.co], [round(c, 5) for c in v1.co]],
            "length": round(e.calc_length(), 5),
            "sides": sides,
        })
    # face groups: flood fill across edges that are not line edges
    group = [-1] * len(bm.faces)
    g = 0
    bm.faces.ensure_lookup_table()
    for f in bm.faces:
        if group[f.index] >= 0:
            continue
        stack = [f]
        group[f.index] = g
        while stack:
            cur = stack.pop()
            for e in cur.edges:
                if e.index in hard:
                    continue
                for nf in e.link_faces:
                    if group[nf.index] < 0 and nf.material_index == cur.material_index:
                        group[nf.index] = g
                        stack.append(nf)
        g += 1
    groups = [{"group": i, "material": None, "faces": []} for i in range(g)]
    for f in bm.faces:
        groups[group[f.index]]["faces"].append(f.index)
        groups[group[f.index]]["material"] = f.material_index
    bm.free()
    # raster face groups in UV space (rows top-down)
    uv, tl, tp, tv = _uv_triangles(low)
    fg = np.full((size, size), -1, np.int32)
    for t in range(len(tl)):
        r = _raster(uv[tl[t]], size)
        if r is not None:
            fg[r] = group[tp[t]]
    info = mesh_info(low)
    return {"strokes": strokes, "groups": groups, "facegroup": fg[::-1].copy(),
            "bbox_min": info["bbox_min"], "bbox_size": [max(x, 1e-6) for x in info["size"]],
            "angle_deg": angle_deg, "materials": [m.name if m else "" for m in me.materials]}


# --------------------------------------------------------------------------- step 5: screen picking
def camera_matrices(low_path: Path, cameras=("iso_game",), res: int = 512) -> dict:
    """World (= object, Z up) to clip-space matrix per camera, same framing as render_textures.

    Lets the CLI turn a pixel on a preview into a point on the mesh without rendering again.
    """
    reset_scene()
    low = import_as_single_mesh(low_path, LOWPOLY)
    info = mesh_info(low)
    sc = bpy.context.scene
    sc.render.resolution_x = sc.render.resolution_y = res
    out = {}
    dg = bpy.context.evaluated_depsgraph_get()
    for name in cameras:
        if name not in CAMERAS:
            raise ValueError(f"unknown camera '{name}'")
        cam = _make_camera(info, name)
        dg.update()
        proj = cam.calc_matrix_camera(dg, x=res, y=res)
        view = cam.matrix_world.inverted()
        mw = low.matrix_world
        m = proj @ view @ mw
        out[name] = {"matrix": [list(r) for r in m], "res": res,
                     "ortho": cam.data.type == "ORTHO",
                     "location": list(cam.location)}
    return out


# ------------------------------------------------------------------ export for Unity
def export_fbx(mesh_path: Path, out_path: Path, name: str) -> dict:
    """The project mesh as an FBX that Unity imports at scale 1 with no extra rotation.
    Material slot names are kept, so Unity can remap them to the HandPaint materials."""
    reset_scene()
    obj = import_as_single_mesh(mesh_path, name)
    for o in bpy.context.view_layer.objects:
        o.select_set(o == obj)
    bpy.context.view_layer.objects.active = obj
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.fbx(filepath=str(out_path), use_selection=True, object_types={"MESH"},
                             apply_scale_options="FBX_SCALE_ALL", axis_forward="-Z", axis_up="Y",
                             bake_space_transform=True, mesh_smooth_type="FACE", use_mesh_modifiers=True,
                             add_leaf_bones=False, bake_anim=False, path_mode="STRIP", embed_textures=False)
    return {"file": str(out_path), "materials": [m.name if m else "" for m in obj.data.materials],
            "vertices": len(obj.data.vertices), "faces": len(obj.data.polygons)}


# ------------------------------------------------------------------ game shader stand-in
SUN_ROT_DEG = (50.0, 0.0, 225.0)  # light from behind-left of the iso camera, like the editor


def _hex_lin(h: str):
    h = h.lstrip("#")
    c = np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _emission_mat(name, build):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    build(nt, em)
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def _read_png(path, bits16=False):
    from PIL import Image
    im = Image.open(path)
    a = np.asarray(im).astype(np.float64)
    return a / (65535.0 if a.max() > 255 else 255.0)


def _hp_hash(p):
    p = np.modf(p * 0.3183099 + 0.1)[0]
    p = np.where(p < 0, p + 1, p) * 17.0
    v = p[..., 0] * p[..., 1] * p[..., 2] * (p[..., 0] + p[..., 1] + p[..., 2])
    return v - np.floor(v)


def _hp_noise(x):
    i = np.floor(x); f = x - i; f = f * f * (3 - 2 * f)
    def h(a, b, c):
        return _hp_hash(i + np.array([a, b, c], np.float64))
    fx, fy, fz = f[..., 0], f[..., 1], f[..., 2]
    lerp = lambda a, b, t: a + (b - a) * t  # noqa: E731
    return lerp(lerp(lerp(h(0, 0, 0), h(1, 0, 0), fx), lerp(h(0, 1, 0), h(1, 1, 0), fx), fy),
                lerp(lerp(h(0, 0, 1), h(1, 0, 1), fx), lerp(h(0, 1, 1), h(1, 1, 1), fx), fy), fz)


def outline_factor(p, jitter, scale):
    """Width multiplier of the hand-drawn outline; same maths as hpOutlineFactor in hp_material.js."""
    if jitter <= 0:
        return np.ones(p.shape[:-1])
    q = p / max(scale, 1e-3)
    n = 0.65 * _hp_noise(q) + 0.35 * _hp_noise(q * 2.7 + np.array([13.1, 7.7, 3.3]))
    n = np.clip((n * 2 - 1) * 1.6, -1, 1)
    return np.maximum(0.08, 1 + jitter * 0.92 * n)


def render_game_view(low_path: Path, albedo_png: Path, out_dir: Path, settings: dict,
                     cameras=("iso_game",), res: int = 768, ground_hex="#c9b48e", sun_rot=None, log=print,
                     cel=None) -> dict:
    """Picture of what the HandPaint game shader shows (same maths as hp_material.js and the Unity
    shader): painted albedo, cast shadows tinted towards shadow_tint only on faces turned to the sun,
    and the silhouette outline. Made from a few Cycles renders combined in numpy."""
    from PIL import Image
    from mathutils import Euler, Vector
    from scipy import ndimage

    reset_scene()
    low = import_as_single_mesh(low_path, LOWPOLY)
    info = mesh_info(low)
    _setup_cycles(16)
    sc = bpy.context.scene
    sc.render.resolution_x = sc.render.resolution_y = res
    sc.render.film_transparent = False
    sc.render.image_settings.file_format = "PNG"
    bg = sc.world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0, 0, 0, 1)
    bg.inputs[1].default_value = 0.0
    sun = bpy.data.objects.new("HP_Sun", bpy.data.lights.new("HP_Sun", "SUN"))
    sun.data.energy = 3.0
    soft = float(settings.get("shadow_softness", 0.35))
    sun.data.angle = math.radians(1 + soft * 10)
    sun.rotation_euler = [math.radians(a) for a in (sun_rot or SUN_ROT_DEG)]
    sc.collection.objects.link(sun)
    L = (Euler(sun.rotation_euler).to_matrix() @ Vector((0, 0, 1))).normalized()
    bpy.ops.mesh.primitive_plane_add(size=max(info["size"]) * 8, location=(0, 0, info["bbox_min"][2] - 0.002))
    ground = bpy.context.active_object
    ground.name = "HP_Ground"
    radius = (Vector(info["bbox_max"]) - Vector(info["bbox_min"])).length / 2

    def albedo_mat(nt, em):
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(albedo_png), check_existing=False)
        tex.image.colorspace_settings.name = "sRGB"
        nt.links.new(tex.outputs[0], em.inputs[0])

    def flat(rgb):
        def b(nt, em):
            em.inputs[0].default_value = (*rgb, 1)
        return b

    def ndotl(nt, em):
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        dot = nt.nodes.new("ShaderNodeVectorMath"); dot.operation = "DOT_PRODUCT"
        dot.inputs[1].default_value = tuple(L)
        mx = nt.nodes.new("ShaderNodeMath"); mx.operation = "MAXIMUM"; mx.inputs[1].default_value = 0.0
        nt.links.new(geo.outputs["Normal"], dot.inputs[0])
        nt.links.new(dot.outputs["Value"], mx.inputs[0])
        nt.links.new(mx.outputs[0], em.inputs[0])

    def depth(nt, em):
        cd = nt.nodes.new("ShaderNodeCameraData")
        dv = nt.nodes.new("ShaderNodeMath"); dv.operation = "DIVIDE"; dv.inputs[1].default_value = radius * 12
        nt.links.new(cd.outputs["View Z Depth"], dv.inputs[0])
        nt.links.new(dv.outputs[0], em.inputs[0])

    lo_v, span_v = Vector(info["bbox_min"]), Vector(info["bbox_max"]) - Vector(info["bbox_min"])
    span_v = Vector([max(x, 1e-4) for x in span_v])

    def position(nt, em):
        # object-space position scaled to 0..1 over the bounding box (for the hand-drawn outline)
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sub = nt.nodes.new("ShaderNodeVectorMath"); sub.operation = "SUBTRACT"; sub.inputs[1].default_value = tuple(lo_v)
        dv = nt.nodes.new("ShaderNodeVectorMath"); dv.operation = "DIVIDE"; dv.inputs[1].default_value = tuple(span_v)
        nt.links.new(tc.outputs["Object"], sub.inputs[0])
        nt.links.new(sub.outputs[0], dv.inputs[0])
        nt.links.new(dv.outputs[0], em.inputs[0])

    white = bpy.data.materials.new("HP_White")
    white.use_nodes = True
    white.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (1, 1, 1, 1)
    white.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
    gl = _hex_lin(ground_hex)
    M = {
        "albedo": (_emission_mat("A", albedo_mat), _emission_mat("G", flat(tuple(gl)))),
        "mask": (_emission_mat("MW", flat((1, 1, 1))), _emission_mat("MK", flat((0, 0, 0)))),
        "ndotl": (_emission_mat("N", ndotl), _emission_mat("N2", ndotl)),
        "depth": (_emission_mat("D", depth), _emission_mat("D2", depth)),
        "lit": (white, white),
    }
    if cel:
        # cel mode: which material each pixel shows (UV image of material numbers, read without
        # blending) and the signed light angle, so the light steps can be worked out per pixel
        def mid_mat(nt, em):
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(str(cel["mid_png"]), check_existing=False)
            tex.image.colorspace_settings.name = "Non-Color"
            tex.interpolation = "Closest"
            nt.links.new(tex.outputs[0], em.inputs[0])

        def ndl(nt, em):
            geo = nt.nodes.new("ShaderNodeNewGeometry")
            dot = nt.nodes.new("ShaderNodeVectorMath"); dot.operation = "DOT_PRODUCT"
            dot.inputs[1].default_value = tuple(L)
            ma = nt.nodes.new("ShaderNodeMath"); ma.operation = "MULTIPLY_ADD"
            ma.inputs[1].default_value = 0.5; ma.inputs[2].default_value = 0.5
            nt.links.new(geo.outputs["Normal"], dot.inputs[0])
            nt.links.new(dot.outputs["Value"], ma.inputs[0])
            nt.links.new(ma.outputs[0], em.inputs[0])

        M["mid"] = (_emission_mat("MID", mid_mat), _emission_mat("MID2", flat((0, 0, 0))))
        M["ndl"] = (_emission_mat("NDL", ndl), _emission_mat("NDL2", ndl))
    jitter = float(settings.get("outline_jitter", 0.0) or 0.0)
    if jitter > 0:
        M["pos"] = (_emission_mat("PO", position), _emission_mat("PO2", flat((0, 0, 0))))
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {}
    for cam_name in cameras:
        sc.camera = _make_camera(info, cam_name)
        P = {}
        for key, (mo, mg) in M.items():
            _assign_only(low, mo)
            _assign_only(ground, mg)
            sc.view_settings.view_transform = "Standard" if key == "albedo" else "Raw"
            sc.render.image_settings.color_depth = "8" if key == "albedo" else "16"
            runs = [("", True)] if key != "lit" else [("", True), ("_noshadow", False)]
            for suffix, cast in runs:
                low.visible_shadow = cast
                f = out_dir / f"gv_{cam_name}_{key}{suffix}.png"
                sc.render.filepath = str(f)
                bpy.ops.render.render(write_still=True)
                P[key + suffix] = _read_png(f)[..., :3]
            low.visible_shadow = True
        alb = P["albedo"]
        alb_lin = np.where(alb <= 0.04045, alb / 12.92, ((alb + 0.055) / 1.055) ** 2.4)
        d1, d0 = P["lit"].mean(-1), P["lit_noshadow"].mean(-1)
        ratio = np.where(d0 > 0.01, np.clip(d1 / np.maximum(d0, 1e-6), 0, 1), 1.0)
        nl = P["ndotl"].mean(-1)
        facing = np.clip(nl / 0.2, 0, 1); facing = facing * facing * (3 - 2 * facing)
        lit = 1 + (ratio - 1) * facing
        s = settings
        col = alb_lin * float(s.get("exposure", 1.0)) * _hex_lin(s.get("ambient_tint", "#ffffff"))
        if cel:
            # same maths as hp_material.js: wrapped light angle, cast shadow, steps, palette ratios
            from .shader import cel_ratio_srgb, cel_steps

            mats = cel["mats"]
            n = len(mats)
            idx = np.clip(np.floor(P["mid"][..., 0] * n), 0, n - 1).astype(int)
            pick = lambda key: np.asarray([m[key] for m in mats], np.float32)[idx]
            lam = P["ndl"].mean(-1) * 2 - 1
            wrap = pick("wrap")
            sl = np.clip((lam + wrap) / (1 + wrap), 0, 1)
            sl = np.minimum(sl, ratio)
            sl = cel_steps(sl, pick("bands"), pick("softness"))
            r = {"shadow_ratio": pick("shadow_ratio"), "light_ratio": pick("light_ratio"),
                 "shadow_amount": pick("shadow_amount"), "light_amount": pick("light_amount")}
            rr = np.maximum(cel_ratio_srgb(sl, r), 0) ** 2.2
            col = np.where(obj_mask := (P["mask"].mean(-1) > 0.5)[..., None], np.clip(col * rr, 0, 1), col)
            # ground keeps the tinted cast shadow
            tint = _hex_lin(s.get("shadow_tint", "#6a5878"))
            k = ((1 - lit) * float(s.get("shadow_strength", 0.55)))[..., None]
            col = np.where(obj_mask, col, col * (1 + (tint - 1) * k))
        else:
            tint = _hex_lin(s.get("shadow_tint", "#6a5878"))
            k = ((1 - lit) * float(s.get("shadow_strength", 0.55)))[..., None]
            col = col * (1 + (tint - 1) * k)
        # silhouette outline: a pixel gets ink when a nearer part of the object is within the width
        w = float(s.get("outline_width_px", 2.0)) * res / 1080.0
        op = float(s.get("outline_opacity", 1.0))
        if w > 0.05 and op > 0:
            obj = P["mask"].mean(-1) > 0.5
            dep = P["depth"].mean(-1)
            src = np.where(obj, dep, 9.0)

            def ink_at(width):
                r = max(1, int(round(width)))
                yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
                fp = (xx * xx + yy * yy) <= (width + 0.5) ** 2
                return ndimage.minimum_filter(src, footprint=fp) < dep - 0.02

            if jitter > 0 and "pos" in P:
                # hand-drawn outline: width factor from the same 3D noise as the game shaders, taken on
                # the object, smoothed a little along the shape, then read at the nearest object pixel
                bpos = P["pos"] * np.array(span_v) + np.array(lo_v)
                gl = np.stack([bpos[..., 0], bpos[..., 2], -bpos[..., 1]], -1)  # glTF axes, as in three.js
                fo = outline_factor(gl, jitter, float(settings.get("outline_jitter_scale", 0.3)))
                sg = max(1.5, w * 1.2)
                objf = obj.astype(np.float64)
                fs = ndimage.gaussian_filter(fo * objf, sg) / np.maximum(ndimage.gaussian_filter(objf, sg), 1e-6)
                d, (iy, ix) = ndimage.distance_transform_edt(~obj, return_indices=True)
                want = w * fs[iy, ix]
                # outside the shape: soft edge from the distance to the shape
                alpha = np.where(obj, 0.0, np.clip(want + 0.5 - d, 0.0, 1.0))
                # inside the shape (a nearer part in front of a farther one): width bands
                widths = w * np.linspace(0.08, 1.9, 10)
                inner = np.zeros(obj.shape, bool)
                for k, wk in enumerate(widths):
                    lo_b = (widths[k - 1] + wk) / 2 if k else 0.0
                    hi_b = (wk + widths[k + 1]) / 2 if k + 1 < len(widths) else 1e9
                    sel = obj & (want > lo_b) & (want <= hi_b)
                    if sel.any():
                        inner |= sel & ink_at(wk)
                ink = np.maximum(alpha, inner.astype(np.float64))
            else:
                ink = ink_at(w).astype(np.float64)
            oc = _hex_lin(s.get("outline_color", "#2b1a10"))
            a = (ink * op)[..., None]
            col = col * (1 - a) + oc * a
        srgb = np.where(col <= 0.0031308, col * 12.92, 1.055 * np.clip(col, 0, None) ** (1 / 2.4) - 0.055)
        img = Image.fromarray((np.clip(srgb, 0, 1) * 255 + 0.5).astype(np.uint8))
        path = out_dir / f"view_{cam_name}_game.png"
        img.save(path)
        for f in out_dir.glob(f"gv_{cam_name}_*.png"):
            f.unlink()
        result[cam_name] = str(path)
        log(f"rendered {path.name}")
    return result
