"""Build the wooden crate in Blender, without Sculta, and export it as crate.glb.

Run: blender -b --factory-startup -P examples/wooden_crate/build_crate.py -- <out.glb>

Same parts, sizes and names as crate.sculta (planks, battens, lid, cleats, steel corner
brackets, nail heads), so prep_crate.py and recipe.json work on it unchanged:
object names starting with "br" are steel brackets, "nails" are nail heads, the rest is wood.
Z up, floor at z=0, meters.
"""

import sys

import bmesh
import bpy

L, W, H = 0.60, 0.45, 0.42
t, bt, bw = 0.018, 0.02, 0.07
g, bev = 0.005, 0.003
ph = (H - 2 * g) / 3


def finish(obj, bevel_width, segments=2):
    mod = obj.modifiers.new("bevel", "BEVEL")
    mod.width = bevel_width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.harden_normals = False
    return obj


def box(name, sx, sy, sz, x, y, z):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x = v.co.x * sx + x
        v.co.y = v.co.y * sy + y
        v.co.z = v.co.z * sz + z
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return finish(obj, bev)


def plank(name, sx, sy, sz, x, y, z):
    return box(name, sx, sy, sz, x, y, z)


def extrude2d(name, pts, z0, z1, bevel_width):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bottom = [bm.verts.new((px, py, z0)) for px, py in pts]
    top = [bm.verts.new((px, py, z1)) for px, py in pts]
    n = len(pts)
    bm.faces.new(bottom[::-1])
    bm.faces.new(top)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((bottom[i], bottom[j], top[j], top[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return finish(obj, bevel_width)


def nails(name, positions, axis):
    """One object with a short 10-sided cylinder (radius 4.5 mm, 4 mm long) per position."""
    nr, depth = 0.0045, 0.004
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    for (x, y, z) in positions:
        geom = bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=nr, radius2=nr, depth=depth)
        verts = geom["verts"]
        for v in verts:
            cx, cy, cz = v.co
            if axis == "y":  # cylinder axis along y
                cx, cy, cz = cx, cz, -cy
            v.co = (cx + x, cy + y, cz + z)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return finish(obj, 0.001, segments=1)


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    # side panel planks, three per side
    for side, sy in (("front", -1), ("back", 1)):
        for i in range(3):
            plank(f"pl_{side}{i}", L, t, ph, 0, sy * (W / 2 - t / 2), ph * (i + 0.5) + i * g)
    for side, sx in (("left", -1), ("right", 1)):
        for i in range(3):
            plank(f"pl_{side}{i}", t, W - 2 * t - 0.002, ph, sx * (L / 2 - t / 2), 0, ph * (i + 0.5) + i * g)
    # outer battens on the long sides
    yb = W / 2 + bt / 2 + 0.0005
    for tag, sy in (("f", -1), ("b", 1)):
        plank(f"post_{tag}l", bw, bt, H, -(L / 2 - bw / 2), sy * yb, H / 2)
        plank(f"post_{tag}r", bw, bt, H, L / 2 - bw / 2, sy * yb, H / 2)
        plank(f"rail_{tag}t", L - 2 * bw - 0.002, bt, bw, 0, sy * yb, H - bw / 2)
        plank(f"rail_{tag}b", L - 2 * bw - 0.002, bt, bw, 0, sy * yb, bw / 2)
    # short sides: posts inside the long-side battens, a top rail
    xb = L / 2 + bt / 2 + 0.0005
    for tag, sx in (("l", -1), ("r", 1)):
        plank(f"post_{tag}l", bt, bw, H, sx * xb, -(W / 2 - bw / 2), H / 2)
        plank(f"post_{tag}r", bt, bw, H, sx * xb, W / 2 - bw / 2, H / 2)
        plank(f"rail_{tag}t", bt, W - 2 * bw - 0.002, bw, sx * xb, 0, H - bw / 2)
    # lid: four planks along X, two cleats across
    lw = (W + 2 * bt - 3 * g) / 4
    for i in range(4):
        plank(f"lid{i}", L + 2 * bt, lw, t, 0, -(W / 2 + bt) + lw * (i + 0.5) + i * g, H + t / 2 + 0.0005)
    plank("cleat_l", bw, W + 2 * bt, bt, -(L / 2 - bw), 0, H + t + bt / 2 + 0.001)
    plank("cleat_r", bw, W + 2 * bt, bt, L / 2 - bw, 0, H + t + bt / 2 + 0.001)
    # steel corner brackets (L plates, 3 mm), top and bottom of each vertical corner
    bs, pt = 0.09, 0.003
    xo, yo = L / 2 + bt + 0.0013, W / 2 + bt + 0.0013
    k = 0
    for z in (bs / 2 + 0.004, H - bs / 2 - 0.004):
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            pts = [(sx * (xo - bs + pt), sy * yo), (sx * (xo - bs + pt), sy * (yo + pt)),
                   (sx * (xo + pt), sy * (yo + pt)), (sx * (xo + pt), sy * (yo - bs + pt)),
                   (sx * xo, sy * (yo - bs + pt)), (sx * xo, sy * yo)]
            extrude2d(f"br{k}", pts, z - bs / 2, z + bs / 2, 0.0008)
            k += 1
    # nail heads on the long-side battens and the lid cleats
    side = [(-0.265, 0.12), (-0.265, 0.21), (-0.265, 0.30), (0.265, 0.12), (0.265, 0.21), (0.265, 0.30),
            (-0.15, 0.035), (-0.15, 0.385), (0.0, 0.035), (0.0, 0.385), (0.15, 0.035), (0.15, 0.385)]
    nails("nails_front", [(x, -0.247, z) for x, z in side], "y")
    nails("nails_back", [(x, 0.247, z) for x, z in side], "y")
    nails("nails_lid", [(x, y, 0.4605) for x in (-0.23, 0.23) for y in (-0.18, -0.06, 0.06, 0.18)], "z")


def main():
    out = sys.argv[sys.argv.index("--") + 1]
    build()
    bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_apply=True, use_selection=False)
    count = len([o for o in bpy.context.scene.objects if o.type == "MESH"])
    print(f"[build_crate] {count} parts -> {out}")


main()
