"""Turn the Forma crate export into one UV-mapped mesh ready for baking.

Run: blender -b --factory-startup -P examples/wooden_crate/prep_crate.py -- <crate.glb> <out.blend>

- Merges the duplicate vertices glTF import creates at hard edges.
- Stores a random value per part in the "part_id" color attribute (boards, brackets and
  nails keep their own value), so masks can vary board by board.
- Stores a random value per UV island in "face_id", so scanned plank strips can be
  centred on every island.
- Stores the part kind in "part_kind": R=1 wood, G=1 steel bracket, B=1 nail head.
- UVs: every face is projected on its own axis plane, with U along the part's long axis,
  so wood grain runs along each board; packed without rotation at uniform texel density.
- Joins everything into SM_WoodenCrate with one material slot.
"""

import random
import sys

import bmesh
import bpy

def grain_uvs(obj):
    """Axis-plane projection per face; U follows the part's longest dimension."""
    mesh = obj.data
    dims = obj.dimensions
    long_axis = max(range(3), key=lambda i: dims[i])
    bm = bmesh.new()
    bm.from_mesh(mesh)
    uv = bm.loops.layers.uv.verify()
    for face in bm.faces:
        normal_axis = max(range(3), key=lambda i: abs(face.normal[i]))
        rest = [i for i in range(3) if i != normal_axis]
        u_axis = long_axis if long_axis in rest else rest[0]
        v_axis = [i for i in rest if i != u_axis][0]
        for loop in face.loops:
            co = obj.matrix_world @ loop.vert.co
            loop[uv].uv = (co[u_axis], co[v_axis])
    bm.to_mesh(mesh)
    bm.free()


def island_ids(obj, rng):
    """Random value per UV island in the "face_id" attribute (faces joined by edges whose
    UVs match on both sides belong to the same island)."""
    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    uv = bm.loops.layers.uv.verify()
    bm.faces.ensure_lookup_table()
    parent = list(range(len(bm.faces)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for edge in bm.edges:
        faces = edge.link_faces
        if len(faces) != 2:
            continue
        def uvs(face):
            return {loop.vert.index: tuple(round(c, 6) for c in loop[uv].uv) for loop in face.loops}
        a, b = uvs(faces[0]), uvs(faces[1])
        if all(a[v.index] == b[v.index] for v in edge.verts):
            parent[find(faces[0].index)] = find(faces[1].index)
    values = {}
    layer = bm.loops.layers.float_color.new("face_id")
    for face in bm.faces:
        value = values.setdefault(find(face.index), rng.random())
        for loop in face.loops:
            loop[layer] = (value, value, value, 1.0)
    bm.to_mesh(mesh)
    bm.free()


argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[0], argv[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
rng = random.Random(7)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
for obj in meshes:
    # glTF import shares one mesh between identical parts: give every part its own copy,
    # or their per-part and per-island ids would be written into the same data.
    obj.data = obj.data.copy()
    mesh = obj.data
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=1e-4)
    bpy.ops.object.mode_set(mode="OBJECT")
    value = rng.random()
    name = obj.name.lower()
    kind = (0.0, 1.0, 0.0) if name.startswith("br") else (0.0, 0.0, 1.0) if name.startswith("nails") else (1.0, 0.0, 0.0)
    for attr_name, color in (("part_id", (value, value, value, 1.0)), ("part_kind", (*kind, 1.0))):
        attr = mesh.color_attributes.new(attr_name, "FLOAT_COLOR", "POINT")
        for item in attr.data:
            item.color = color
    for poly in mesh.polygons:
        poly.use_smooth = False
    grain_uvs(obj)
    island_ids(obj, rng)
    mesh.materials.clear()

bpy.ops.object.select_all(action="DESELECT")
for obj in meshes:
    obj.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.join()
crate = bpy.context.view_layer.objects.active
crate.name = crate.data.name = "SM_WoodenCrate"
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
material = bpy.data.materials.new("MAT_WoodenCrate")
crate.data.materials.append(material)
for poly in crate.data.polygons:
    poly.material_index = 0
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.select_all(action="SELECT")
bpy.ops.uv.pack_islands(margin=0.004, rotate=False, scale=True)
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.wm.save_as_mainfile(filepath=out)
print(f"[prep_crate] {crate.name}: {len(crate.data.polygons)} faces -> {out}")
