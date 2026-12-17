"""Material sample block (step 6): a stepped block with one material, to show each library material.

Lowpoly, flat shaded, one UV set, exported as .glb. Run with the HandPaint Python:

    cd /tmp && /opt/hp-venv/bin/python <this file> <out.glb>
"""
import math
import sys

import bpy  # before bmesh
import bmesh

OUT = sys.argv[-1] if sys.argv[-1].endswith(".glb") else "sample_block.glb"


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
    mesh = bpy.data.meshes.new("SM_SampleBlock")
    obj = bpy.data.objects.new("SM_SampleBlock", mesh)
    bpy.context.scene.collection.objects.link(obj)
    mesh.materials.append(bpy.data.materials.new("M_Sample"))
    bm = bmesh.new()
    # lower block 1.0 x 1.0 x 0.55, upper block set back to make a step, a small cap on top
    add_box(bm, -0.5, -0.5, 0.0, 0.5, 0.5, 0.55, 0, skip_bottom=True)
    add_box(bm, -0.5, -0.05, 0.55, 0.5, 0.5, 1.05, 0, skip_bottom=True)
    add_box(bm, -0.3, 0.1, 1.05, 0.15, 0.4, 1.2, 0, skip_bottom=True)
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
