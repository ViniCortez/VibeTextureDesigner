"""Example asset: a 55-gallon steel drum with rolled chimes, rolling hoops and two bungs.

Run: blender -b --factory-startup -P build_drum.py -- <out_dir>
Writes <out_dir>/drum.blend with one UV-mapped object (SM_OilDrum, material slot MAT_OilDrum).
Then bake mesh maps with tools/blender/bake_mesh_maps.py.
"""

import math
import sys
from pathlib import Path

import bmesh
import bpy

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
OUT = Path(argv[0]) if argv else Path("bake")
OUT.mkdir(parents=True, exist_ok=True)
SEGMENTS = 96

# (radius, height) profile from bottom center to top center, meters.
BOTTOM_CAP = [(0.0, 0.018), (0.255, 0.018)]
SIDE = [
    (0.262, 0.019), (0.269, 0.026), (0.273, 0.012), (0.276, 0.002), (0.284, 0.0),
    (0.291, 0.006), (0.293, 0.015), (0.291, 0.024), (0.287, 0.031), (0.286, 0.04),
    (0.286, 0.265), (0.289, 0.276), (0.295, 0.287), (0.297, 0.295), (0.295, 0.303),
    (0.289, 0.314), (0.286, 0.325), (0.286, 0.551), (0.289, 0.562), (0.295, 0.573),
    (0.297, 0.581), (0.295, 0.589), (0.289, 0.600), (0.286, 0.611), (0.286, 0.836),
    (0.287, 0.845), (0.291, 0.852), (0.293, 0.861), (0.291, 0.870), (0.284, 0.876),
    (0.276, 0.874), (0.273, 0.864), (0.269, 0.850), (0.262, 0.857),
]
TOP_CAP = [(0.255, 0.858), (0.0, 0.858)]


def build_drum():
    profile = BOTTOM_CAP + SIDE + TOP_CAP
    cap_bottom_end = len(BOTTOM_CAP) - 1
    cap_top_start = len(BOTTOM_CAP) + len(SIDE)
    side_first, side_last = cap_bottom_end, cap_top_start

    # Arc length along the side band (from last bottom-cap vertex to first top-cap vertex).
    arc = [0.0] * len(profile)
    for i in range(side_first + 1, side_last + 1):
        (r0, z0), (r1, z1) = profile[i - 1], profile[i]
        arc[i] = arc[i - 1] + math.hypot(r1 - r0, z1 - z0)
    side_length = arc[side_last]

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    rings = []
    for r, z in profile:
        if r == 0.0:
            rings.append([bm.verts.new((0.0, 0.0, z))])
            continue
        rings.append([
            bm.verts.new((r * math.cos(a), r * math.sin(a), z))
            for a in (2 * math.pi * j / SEGMENTS for j in range(SEGMENTS))
        ])

    circumference = 2 * math.pi * 0.286
    side_v = side_length / circumference  # keep texel density equal to U
    def cap_uv(x, y, center_u):
        # Planar cap islands above the side band, same texel density as the side.
        s = 1.0 / circumference
        return (center_u + x * s, side_v + 0.03 + 0.258 * s + y * s)

    for i in range(len(profile) - 1):
        a, b = rings[i], rings[i + 1]
        for j in range(SEGMENTS):
            jn = (j + 1) % SEGMENTS
            if len(a) == 1:
                verts = (a[0], b[jn], b[j])
            elif len(b) == 1:
                verts = (a[j], a[jn], b[0])
            else:
                verts = (a[j], a[jn], b[jn], b[j])
            face = bm.faces.new(verts)
            is_bottom = i < side_first
            is_top = i >= side_last
            for loop in face.loops:
                co = loop.vert.co
                if is_bottom or is_top:
                    center_u = 0.17 if is_bottom else 0.52
                    mirror = -1.0 if is_bottom else 1.0
                    loop[uv].uv = cap_uv(co.x * mirror, co.y, center_u)
                else:
                    ring = i if loop.vert in a else i + 1
                    col = j if loop.vert in (a[j], b[j]) else j + 1
                    loop[uv].uv = (col / SEGMENTS, arc[ring] / circumference)

    mesh = bpy.data.meshes.new("SM_OilDrum")
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("SM_OilDrum", mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(40))
    return obj, side_v


def build_bungs(drum_obj, side_v):
    """Two raised filler bungs on the lid, merged into the drum mesh with their own UV island."""
    circumference = 2 * math.pi * 0.286
    s = 1.0 / circumference
    bm = bmesh.new()
    bm.from_mesh(drum_obj.data)
    uv = bm.loops.layers.uv.active
    for k, (cx, cy, rad) in enumerate(((0.17, 0.0, 0.034), (-0.17, 0.05, 0.022))):
        prof = [(rad * 1.25, 0.858), (rad * 1.25, 0.866), (rad * 1.15, 0.872), (rad, 0.872),
                (rad, 0.878), (rad * 0.92, 0.883), (0.0, 0.883)]
        rings = []
        for r, z in prof:
            if r == 0.0:
                rings.append([bm.verts.new((cx, cy, z))])
            else:
                rings.append([bm.verts.new((cx + r * math.cos(a), cy + r * math.sin(a), z))
                              for a in (2 * math.pi * j / 32 for j in range(32))])
        u0 = 0.82 + 0.0 * k
        v0 = side_v + 0.05 + k * 0.12
        for i in range(len(prof) - 1):
            a, b = rings[i], rings[i + 1]
            for j in range(32):
                jn = (j + 1) % 32
                verts = (a[j], a[jn], b[0]) if len(b) == 1 else (a[j], a[jn], b[jn], b[j])
                face = bm.faces.new(verts)
                for loop in face.loops:
                    co = loop.vert.co
                    # Unfold the turned profile radially: distance along profile from the rim.
                    rr = math.hypot(co.x - cx, co.y - cy)
                    t = (rad * 1.25 - rr) + (co.z - 0.858)
                    ang = math.atan2(co.y - cy, co.x - cx)
                    rad_uv = (rad * 1.25 + 0.02 - t) * s * 1.2
                    loop[uv].uv = (u0 + rad_uv * math.cos(ang), v0 + rad_uv * math.sin(ang))
    bm.normal_update()
    bm.to_mesh(drum_obj.data)
    bm.free()


def pack_uvs(obj):
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(rotate=False, scale=True, margin=0.008, shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj, side_v = build_drum()
    build_bungs(obj, side_v)
    pack_uvs(obj)
    obj.data.materials.append(bpy.data.materials.new("MAT_OilDrum"))
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "drum.blend"))
    print(f"[build_drum] faces={len(obj.data.polygons)} -> {OUT / 'drum.blend'}")


main()
