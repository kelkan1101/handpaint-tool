"""Second HandPaint test asset (step 5): a broken stone pillar on a paved plinth, with a fallen block.

Lowpoly, flat shaded, one UV set, exported as .glb. Run with the HandPaint Python:

    cd /tmp && /opt/hp-venv/bin/python <this file> <out.glb>
"""
import math
import sys

import bpy  # before bmesh
import bmesh

OUT = sys.argv[-1] if sys.argv[-1].endswith(".glb") else "ruin_pillar.glb"


def add_box(bm, x0, y0, z0, x1, y1, z1, mat, skip_bottom=False):
    v = [bm.verts.new(c) for c in [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]]
    quads = [(4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    if not skip_bottom:
        quads.append((3, 2, 1, 0))
    for q in quads:
        bm.faces.new([v[i] for i in q]).material_index = mat


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("SM_RuinPillar")
    obj = bpy.data.objects.new("SM_RuinPillar", mesh)
    bpy.context.scene.collection.objects.link(obj)
    for name in ("M_Floor", "M_Stone"):
        mesh.materials.append(bpy.data.materials.new(name))
    bm = bmesh.new()
    # paved plinth 1.6 x 1.6, two tiers
    add_box(bm, -0.8, -0.8, 0.0, 0.8, 0.8, 0.18, 0, skip_bottom=True)
    add_box(bm, -0.55, -0.55, 0.18, 0.55, 0.55, 0.3, 1, skip_bottom=True)
    # pillar shaft
    add_box(bm, -0.26, -0.26, 0.3, 0.26, 0.26, 1.45, 1, skip_bottom=True)
    # capital block, set off-centre as if it slipped
    add_box(bm, -0.36, -0.3, 1.45, 0.3, 0.36, 1.65, 1)
    # fallen block on the plinth floor, turned a little
    bm2 = bmesh.new()
    add_box(bm2, -0.18, -0.12, 0.0, 0.18, 0.12, 0.2, 1, skip_bottom=True)
    bmesh.ops.rotate(bm2, verts=bm2.verts, cent=(0, 0, 0),
                     matrix=__import__("mathutils").Matrix.Rotation(math.radians(23), 3, "Z"))
    bmesh.ops.translate(bm2, verts=bm2.verts, vec=(0.5, -0.58, 0.18))
    tmp = bpy.data.meshes.new("tmp")
    bm2.to_mesh(tmp)
    bm2.free()
    bm.from_mesh(tmp)
    bpy.data.meshes.remove(tmp)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    return obj


def unwrap(obj, tex=1024, pad_px=8):
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.0,
                             area_weight=0.0, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(rotate=True, margin_method="FRACTION", margin=pad_px / tex)
    bpy.ops.object.mode_set(mode="OBJECT")


obj = build()
for p in obj.data.polygons:
    p.use_smooth = False
unwrap(obj)
bpy.ops.object.select_all(action="SELECT")
bpy.ops.export_scene.gltf(filepath=OUT, export_format="GLB", use_selection=True,
                          export_materials="EXPORT", export_yup=True)
print(f"wrote {OUT}: {len(obj.data.polygons)} faces")
