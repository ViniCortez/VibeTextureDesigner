"""Procedural excavator-like test machine (~9 m) with paint, steel tracks, rubber hoses,
chrome piston rods, glass windows and red tail lamps. Made for testing; no third-party assets."""
import bpy, sys, math
from mathutils import Vector
bpy.ops.wm.read_factory_settings(use_empty=True)
MATS = {}
def mat(name, color, metallic=0.0, rough=0.5, alpha=1.0):
    if name in MATS: return MATS[name]
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*color, 1); b.inputs["Metallic"].default_value = metallic
    b.inputs["Roughness"].default_value = rough; b.inputs["Alpha"].default_value = alpha
    MATS[name] = m; return m
PAINT = lambda: mat("M_Paint_Yellow", (0.85, 0.55, 0.02), 0, 0.4)
def finish(o, m, bevel=0.03, segments=2):
    if bevel:
        mod = o.modifiers.new("bevel", "BEVEL"); mod.width = bevel; mod.segments = segments; mod.limit_method = "ANGLE"
        bpy.context.view_layer.objects.active = o; bpy.ops.object.modifier_apply(modifier=mod.name)
    o.data.materials.append(m)
    return o
def box(name, size, loc, m, rot=(0, 0, 0), bevel=0.03):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot); o = bpy.context.object; o.name = name
    o.scale = size; bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(o, m, bevel)
def cyl(name, r, depth, loc, rot, m, verts=24, bevel=0.01):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=depth, location=loc, rotation=rot); o = bpy.context.object; o.name = name
    return finish(o, m, bevel, 1)
def between(name, a, b, r, m, verts=20):
    a, b = Vector(a), Vector(b); d = b - a
    rot = d.to_track_quat("Z", "Y").to_euler()
    return cyl(name, r, d.length, (a + b) / 2, rot, m, verts)
def hose(name, points, r=0.045):
    cu = bpy.data.curves.new(name, "CURVE"); cu.dimensions = "3D"; cu.bevel_depth = r; cu.bevel_resolution = 3; cu.use_fill_caps = True
    sp = cu.splines.new("BEZIER"); sp.bezier_points.add(len(points) - 1)
    for p, c in zip(sp.bezier_points, points): p.co = c; p.handle_left_type = p.handle_right_type = "AUTO"
    o = bpy.data.objects.new(name, cu); bpy.context.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o; o.select_set(True); bpy.ops.object.convert(target="MESH"); o.select_set(False)
    o.data.materials.append(mat("M_Hydraulic_Hose", (0.02, 0.02, 0.02), 0, 0.8))
    return o
TRACK = mat("M_Track_Steel", (0.12, 0.11, 0.1), 0.0, 0.7)
# undercarriage: tracks on the ground (z = 0)
for side, y in (("L", 1.15), ("R", -1.15)):
    box(f"Track_{side}", (4.6, 0.65, 0.95), (0, y, 0.475), TRACK, bevel=0.32)
    for i in range(14):
        box(f"TrackShoe_{side}_{i}", (0.12, 0.7, 0.06), (-2.05 + i * 0.315, y, 0.96), TRACK, bevel=0.015)
box("Undercarriage", (3.2, 1.7, 0.55), (0, 0, 0.75), PAINT(), bevel=0.06)
cyl("Swing_Ring", 1.05, 0.25, (0, 0, 1.1), (0, 0, 0), TRACK, 48, 0.02)
# upper structure
box("UpperBody", (3.3, 2.7, 1.0), (-0.35, 0, 1.75), PAINT(), bevel=0.08)
box("Counterweight", (0.9, 2.7, 1.1), (-2.2, 0, 1.75), PAINT(), bevel=0.25)
box("EngineHood", (2.0, 1.4, 0.35), (-1.0, -0.55, 2.4), PAINT(), bevel=0.06)
box("Exhaust", (0.12, 0.12, 0.6), (-1.3, -0.9, 2.85), mat("M_Exhaust_Steel", (0.3, 0.29, 0.28), 1.0, 0.5), bevel=0.01)
# cabin with glass
box("Cabin", (1.25, 1.05, 1.55), (0.75, 0.75, 3.0), PAINT(), bevel=0.06)
GLASS = mat("M_Cabin_Glass", (0.1, 0.12, 0.12), 0.0, 0.05, 0.3)
box("Window_Front", (0.02, 0.85, 1.05), (1.385, 0.75, 3.15), GLASS, bevel=0.005)
box("Window_Side", (1.0, 0.02, 1.0), (0.75, 0.205, 3.15), GLASS, bevel=0.005)
box("Window_Side2", (1.0, 0.02, 1.0), (0.75, 1.295, 3.15), GLASS, bevel=0.005)
# tail lamps on the counterweight
for y in (0.95, -0.95):
    box(f"TailLamp_{'L' if y > 0 else 'R'}", (0.06, 0.28, 0.16), (-2.66, y, 2.0), mat("M_Lamp_Red", (0.7, 0.03, 0.03), 0, 0.1), bevel=0.01)
# boom and arm
b0, b1, b2 = Vector((0.9, -0.35, 2.2)), Vector((3.6, -0.35, 5.0)), Vector((5.9, -0.35, 1.6))
def beam(name, a, b, w, h):
    d = b - a; ang = math.atan2(d.z, d.x)
    return box(name, (d.length + 0.3, w, h), (a + b) / 2, PAINT(), rot=(0, -ang, 0), bevel=0.05)
beam("Boom", b0, b1, 0.5, 0.6)
beam("Arm", b1, b2, 0.4, 0.45)
box("Bucket", (1.0, 1.1, 0.9), (6.1, -0.35, 1.0), PAINT(), rot=(0, 0.5, 0), bevel=0.06)
for i in range(4):
    box(f"BucketTooth_{i}", (0.25, 0.1, 0.08), (6.55, -0.75 + i * 0.27, 0.55), mat("M_Teeth_Steel", (0.35, 0.34, 0.33), 1.0, 0.45), rot=(0, 0.5, 0), bevel=0.01)
# hydraulic cylinders: painted barrel + chrome rod
CHROME = mat("M_Piston_Chrome", (0.9, 0.9, 0.9), 1.0, 0.08)
def ram(name, a, b, split=0.55):
    a, b = Vector(a), Vector(b); m = a.lerp(b, split)
    between(f"{name}_Barrel", a, m, 0.11, PAINT())
    between(f"{name}_Rod", m, b, 0.055, CHROME)
ram("BoomRam", (1.5, -0.35, 1.7), (2.6, -0.35, 3.9))
ram("ArmRam", (3.0, -0.35, 4.6), (4.6, -0.35, 4.6))
# hoses along the boom
hose("Hose_Boom_A", [(1.2, -0.68, 2.3), (2.3, -0.7, 3.6), (3.5, -0.68, 5.05), (4.6, -0.6, 3.4)])
hose("Hose_Boom_B", [(1.2, -0.02, 2.3), (2.3, 0.0, 3.6), (3.5, -0.02, 5.05), (4.6, -0.1, 3.4)])
for o in [o for o in bpy.context.scene.objects if o.type == "MESH"]:
    bpy.ops.object.select_all(action="DESELECT"); o.select_set(True); bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT"); bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.01); bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
print("objects", len(bpy.context.scene.objects))
