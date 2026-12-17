"""Build the first HandPaint test asset: a stone wall corner on a flagstone floor slab.

Lowpoly only, flat shaded, one UV set, exported as .glb (the same kind of input
an artist would hand to `hp new`). Run with the HandPaint Python (bpy 4.2):

    cd /tmp && /opt/hp-venv/bin/python <this file> <out.glb>
"""
import math
import random
import sys

import bpy  # must come before bmesh when bpy runs as a module
import bmesh

OUT = sys.argv[-1] if sys.argv[-1].endswith(".glb") else "stone_wall_block.glb"
random.seed(7)

FLOOR = 2.0        # floor slab size (m)
FLOOR_H = 0.22     # slab thickness
WALL_T = 0.34      # wall thickness
WALL_H = 1.05      # max wall height above the slab


def add_box(bm, x0, y0, z0, x1, y1, z1, mat):
    v = [bm.verts.new(c) for c in [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]]
    faces = []
    for q in [(4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (3, 2, 1, 0)]:
        f = bm.faces.new([v[i] for i in q])
        f.material_index = mat
        faces.append(f)
    return faces


def stepped_wall(bm, length, steps, mat, place):
    """Wall = stepped side profile (broken ruin top) extruded through WALL_T.

    Local u runs along the wall in [0, length], v is height above the slab,
    w in [0, WALL_T] is thickness. `place(u, v, w)` maps to world coords.
    """
    seg = length / len(steps)
    prof = [(0.0, 0.0), (length, 0.0)]
    for i, st in reversed(list(enumerate(steps))):
        z = WALL_H * st + random.uniform(-0.025, 0.025)
        prof += [((i + 1) * seg, z), (i * seg, z)]
    a = [bm.verts.new(place(u, v, 0.0)) for u, v in prof]
    b = [bm.verts.new(place(u, v, WALL_T)) for u, v in prof]
    n = len(prof)
    faces = [bm.faces.new(a), bm.faces.new(list(reversed(b)))]
    for i in range(1, n):          # i == 0 is the bottom edge resting on the slab: no face
        j = (i + 1) % n
        faces.append(bm.faces.new([a[j], a[i], b[i], b[j]]))
    for f in faces:
        f.material_index = mat
    return faces


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("SM_StoneWallBlock")
    obj = bpy.data.objects.new("SM_StoneWallBlock", mesh)
    bpy.context.scene.collection.objects.link(obj)
    for name in ("M_Floor", "M_Wall"):
        mesh.materials.append(bpy.data.materials.new(name))

    bm = bmesh.new()
    h = FLOOR / 2
    add_box(bm, -h, -h, 0.0, h, h, FLOOR_H, 0)
    # back wall: full width along +X, outer face on y = +h
    back = stepped_wall(bm, FLOOR, [1.0, 0.93, 0.78, 0.55], 1,
                        lambda u, v, w: (-h + u, h - WALL_T + w, FLOOR_H + v))
    # left wall: along -Y from the back wall's inner face to the front edge
    left = stepped_wall(bm, FLOOR - WALL_T, [0.88, 0.7, 0.52, 0.34], 1,
                        lambda u, v, w: (-h + w, h - WALL_T - u, FLOOR_H + v))
    bmesh.ops.recalc_face_normals(bm, faces=back)
    bmesh.ops.recalc_face_normals(bm, faces=left)
    # the left wall's end face pressed against the back wall is never seen: remove it
    hidden = [f for f in left if abs(f.calc_center_median().y - (h - WALL_T)) < 1e-4
              and abs(f.normal.y) > 0.99]
    bmesh.ops.delete(bm, geom=hidden, context="FACES")
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bm.to_mesh(mesh)
    bm.free()
    return obj, len(hidden)


def unwrap(obj, tex=1024, pad_px=8):
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.0,
                             area_weight=0.0, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(rotate=True, margin_method="FRACTION", margin=pad_px / tex)
    bpy.ops.object.mode_set(mode="OBJECT")


def main():
    obj, removed = build()
    for p in obj.data.polygons:
        p.use_smooth = False
    unwrap(obj)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(filepath=OUT, export_format="GLB", use_selection=True,
                              export_materials="EXPORT", export_yup=True)
    print(f"wrote {OUT}: {len(obj.data.polygons)} faces, removed {removed} hidden faces")


main()
