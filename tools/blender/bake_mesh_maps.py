"""Bake the mesh maps procedural masks need, from any UV-mapped mesh, headless.

Run:
  blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- \
      --mesh <file.blend|.glb|.gltf|.fbx|.obj> --out <dir> [--size 2048] [--object NAME] \
      [--curvature-distance 0.012] [--curvature-gain 3.0] [--ao-distance 0.25] [--ao-far M] [--cpu]
      [--attribute NAME ...] [--bbox scene|selected] [--no-material-id]
      [--material NAME ...] [--id-attribute NAME] [--only NAME ...] [--samples 96]

  --material TS_Body bakes every object that uses that material: one call per texture set
  of a game-ready asset split into several sets (all calls share one 3D frame).
  --id-attribute NAME: a color-id vertex color (one flat color per part: paint, rubber,
  chrome, lens...) splits material_id.png by color as well, so parts that share a texture
  set still get their own regions; material_ids.json then lists each id's "id_color".

Writes 16-bit PNG maps (8-bit position maps quantize tri-planar projections into blocks) into <dir> using the Y-up convention the masks expect:
  world_space_normals.png  0.5 + 0.5 * (Nx, Nz, -Ny)
  position.png             world position normalized to the bounding box (X, Z, 1 - Y). With
                           --bbox scene (default) the box holds every mesh in the file, so
                           several texture sets baked one by one (--object) share one frame:
                           "up" and "ground" mean the same on all of them.
  curvature.png            0.5 neutral, brighter convex edges, darker concave creases
  ambient_occlusion.png    1 open, 0 occluded
  ambient_occlusion_far.png  (--ao-far) the same out to about the object's size: dark inside vessels and lids
  <NAME>.png               each --attribute: a color attribute baked as is, e.g. a random
                           value per board or part ("part_id") so masks can vary per piece
  material_id.png          one flat id per (object, material slot[, id color]): red = id / 255
  material_ids.json        the ids with object and material names and the material's own
                           base color, metallic, roughness and alpha (for automatic
                           paint / rubber / glass / chrome separation, see tools/vtd_regions.py)
  bevel_normal.png         with --bevel-radius R: tangent normal map (OpenGL) of every hard
                           edge rounded by R meters, the bevels of a high-poly bake
  island.png               one id per UV island (red + 256 * green, / 255), read by the masks that need
                           edges and rims, by tools/vtd_reference.py ids and by tools/vtd_check.py. Not
                           padded: 0 in the gutter. Left out with a warning over 65535 islands
  coverage.png             always: 1 on the texels that lie on the mesh, 0 in the gutter. The other
                           maps are padded 16 texels into the gutter, so measure on these texels
                           only (vtd_reference.coverage)
  mesh_info.json           bounding box in meters ([x, up, depth]), texel density, objects, UV
                           coverage, and the islands whose UVs leave the 0-1 square
The mesh needs one non-overlapping UV layout (0-1). Several selected objects bake into
the same maps when they share that layout. Every map is baked without Blender's margin and
padded afterwards (vtd_maps.grow): Blender pads per object, so on a texture set shared by
several objects the padding of one object used to overwrite the islands of the others.
A new bake deletes the copies and helper maps an older one left behind (see DERIVED).
Maps baked before 22/12 on a single object have no padding: `vtd_reference.py pad` adds it.
"""

import argparse
import contextlib
import json
import sys
from pathlib import Path

import numpy as np

import bpy
import bmesh  # after bpy: the module finds it only then

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vtd_maps import grow, write_png16  # noqa: E402  (numpy only: this runs in Blender's Python)

# What other tools derive from a baked map and then read instead of it, or never write twice:
# baking the map again must delete them, or the old bake comes back.
DERIVED = {
    "curvature": ("curvature_mesh.png", "curvature_detail.png", "curvature_plain.png"),
    "ambient_occlusion": ("ambient_occlusion_mesh.png", "ambient_occlusion_plain.png"),
    "material_id": ("material_id_mesh.png", "material_ids_mesh.json"),
    "island": ("island_edge.png", "fold_edge.png", "grain_dir.png"),
    "world_space_normals": ("fold_edge.png", "grain_dir.png"),
    "position": ("grain_dir.png",),
}
THIN_WALL = 0.4  # a curvature map with more of its texels clipped than this shows walls, not edges


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--mesh", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--size", type=int, default=2048)
    parser.add_argument("--object", action="append", default=[])
    parser.add_argument("--material", action="append", default=[],
                        help="bake the objects that use this material, e.g. one texture set (repeatable)")
    parser.add_argument("--id-attribute", default=None,
                        help="color attribute that tells materials apart inside a mesh (a color-id "
                             "vertex color): every color becomes its own material id")
    parser.add_argument("--curvature-distance", type=float, default=0.012)
    parser.add_argument("--curvature-gain", type=float, default=3.0)
    parser.add_argument("--ao-distance", type=float, default=0.25)
    parser.add_argument("--ao-far", type=float, default=None,
                        help="also bake ambient_occlusion_far.png, occlusion out to this many meters "
                             "(about the object's size): dark on the inside of vessels, boxes and lids "
                             "(surfaces nobody polishes), light outside (rule 49)")
    parser.add_argument("--cpu", action="store_true")
    parser.add_argument("--attribute", action="append", default=[],
                        help="color attribute to bake into <name>.png (repeatable)")
    parser.add_argument("--bbox", choices=("scene", "selected"), default="scene",
                        help="box the position map is normalized to: every mesh in the file (default) "
                             "or only the baked objects")
    parser.add_argument("--no-material-id", action="store_true", help="skip material_id.png")
    parser.add_argument("--samples", type=int, default=96,
                        help="samples for curvature and occlusion (16-32 is plenty when a normal "
                             "map adds the fine detail, see vtd_reference.py detail-curvature)")
    parser.add_argument("--bevel-radius", type=float, default=None,
                        help="also bake bevel_normal.png: hard edges rounded by this many meters "
                             "(0.0005-0.001 for small props); vtd_prop uses it as the base normal")
    parser.add_argument("--island", action="store_true", help="bake island.png (one id per UV island): done anyway since 22/12, unless --only leaves it out")
    parser.add_argument("--only", action="append", default=[],
                        help="bake only these maps (world_space_normals, position, curvature, "
                             "ambient_occlusion, material_id, island, coverage, or an --attribute name)")
    return parser.parse_args(argv)


def log(message):
    print(f"[bake_mesh_maps] {message}", flush=True)


def load_mesh(path: Path):
    suffix = path.suffix.lower()
    if suffix == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path))
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if suffix in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif suffix == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif suffix == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    else:
        raise SystemExit(f"Unsupported mesh format: {suffix}")


def configure_device(use_cpu: bool):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    if use_cpu:
        return
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        prefs.get_devices()
        devices = [d for d in prefs.devices if d.type == backend]
        if devices:
            for device in prefs.devices:
                device.use = device.type == backend
            scene.cycles.device = "GPU"
            log(f"baking on GPU ({backend})")
            return
    log("no GPU backend found; baking on CPU")


def emission_material(name, build):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(emit.outputs[0], out.inputs[0])
    build(nt, emit.inputs[0])
    return mat


def to_y_up(nt, socket, scale, offset, flip_last=True):
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(socket, sep.inputs[0])
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(sep.outputs[0], comb.inputs[0])
    nt.links.new(sep.outputs[2], comb.inputs[1])
    neg = nt.nodes.new("ShaderNodeMath")
    if flip_last:
        neg.operation = "MULTIPLY"
        neg.inputs[1].default_value = -1.0
    else:
        neg.operation = "SUBTRACT"  # 1 - y, keeps normalized coordinates in 0-1
        neg.inputs[0].default_value = 1.0
    if flip_last:
        nt.links.new(sep.outputs[1], neg.inputs[0])
    else:
        nt.links.new(sep.outputs[1], neg.inputs[1])
    nt.links.new(neg.outputs[0], comb.inputs[2])
    ma = nt.nodes.new("ShaderNodeVectorMath")
    ma.operation = "MULTIPLY_ADD"
    ma.inputs[1].default_value = (scale,) * 3
    ma.inputs[2].default_value = (offset,) * 3
    nt.links.new(comb.outputs[0], ma.inputs[0])
    return ma.outputs[0]


def build_normal(nt, target):
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    nt.links.new(to_y_up(nt, geo.outputs["Normal"], 0.5, 0.5), target)


def bevel_material(name, radius, samples=16):
    """A surface whose shading normal is Cycles' Bevel node: baked as a tangent normal map it
    rounds every hard edge of the low-poly by `radius` meters, the bevels a high-poly bake
    gives Poly Haven's assets (the rim of a raised letter, the edge of a panel or a lever)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfDiffuse")
    bevel = nt.nodes.new("ShaderNodeBevel")
    bevel.samples = samples
    bevel.inputs["Radius"].default_value = radius
    nt.links.new(bevel.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs[0], out.inputs[0])
    return mat


def position_builder(bbox_min, bbox_size):
    """World position normalized to a box: one frame for every object and texture set."""
    def build(nt, target):
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        sub = nt.nodes.new("ShaderNodeVectorMath")
        sub.operation = "SUBTRACT"
        sub.inputs[1].default_value = tuple(bbox_min)
        div = nt.nodes.new("ShaderNodeVectorMath")
        div.operation = "DIVIDE"
        div.inputs[1].default_value = tuple(max(v, 1e-6) for v in bbox_size)
        nt.links.new(geo.outputs["Position"], sub.inputs[0])
        nt.links.new(sub.outputs[0], div.inputs[0])
        nt.links.new(to_y_up(nt, div.outputs[0], 1.0, 0.0, flip_last=False), target)
    return build


def world_bbox(objects):
    lo = np.full(3, np.inf)
    hi = np.full(3, -np.inf)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in objects:
        mesh = obj.evaluated_get(depsgraph).to_mesh()
        co = np.empty(len(mesh.vertices) * 3, np.float64)
        mesh.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        matrix = np.array(obj.matrix_world)
        world = co @ matrix[:3, :3].T + matrix[:3, 3]
        if len(world):
            lo = np.minimum(lo, world.min(axis=0))
            hi = np.maximum(hi, world.max(axis=0))
        obj.evaluated_get(depsgraph).to_mesh_clear()
    return lo, hi - lo


def surface_and_uv_area(objects):
    """World surface area and 0-1 UV area of the objects (for the texel density)."""
    surface = uv_area = 0.0
    for obj in objects:
        mesh = obj.data
        mesh.calc_loop_triangles()
        tris = np.empty(len(mesh.loop_triangles) * 3, np.int64)
        mesh.loop_triangles.foreach_get("loops", tris)
        tris = tris.reshape(-1, 3)
        loops = np.empty(len(mesh.loops), np.int64)
        mesh.loops.foreach_get("vertex_index", loops)
        co = np.empty(len(mesh.vertices) * 3, np.float64)
        mesh.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3) @ np.array(obj.matrix_world)[:3, :3].T
        uv = np.empty(len(mesh.loops) * 2, np.float64)
        mesh.uv_layers.active.data.foreach_get("uv", uv)
        uv = uv.reshape(-1, 2)
        p = co[loops[tris]]
        surface += 0.5 * np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum()
        u = uv[tris]
        e1, e2 = u[:, 1] - u[:, 0], u[:, 2] - u[:, 0]
        uv_area += 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e2[:, 0] * e1[:, 1]).sum()
    return float(surface), float(uv_area)


def principled_values(material):
    """Base color, metallic, roughness and alpha of a material's Principled BSDF, if any."""
    if material is None or not material.node_tree:
        return {}
    for node in material.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            values = {}
            for key, socket in (("color", "Base Color"), ("metallic", "Metallic"),
                                ("roughness", "Roughness"), ("alpha", "Alpha"),
                                ("transmission", "Transmission Weight")):
                if socket in node.inputs:
                    value = node.inputs[socket].default_value
                    values[key] = [round(float(v), 4) for v in value[:3]] if key == "color" else round(float(value), 4)
            return values
    return {}


def face_colors(mesh, name):
    """sRGB byte color of every face from a color attribute (first corner / vertex), or None."""
    attr = mesh.color_attributes.get(name) if name else None
    if attr is None:
        return None
    data = np.empty(len(attr.data) * 4, dtype=np.float32)
    attr.data.foreach_get("color_srgb", data)
    data = data.reshape(-1, 4)[:, :3]
    if attr.domain == "CORNER":
        first = np.empty(len(mesh.polygons), dtype=np.int64)
        mesh.polygons.foreach_get("loop_start", first)
    else:
        first = np.empty(len(mesh.loops), dtype=np.int64)
        mesh.loops.foreach_get("vertex_index", first)
        start = np.empty(len(mesh.polygons), dtype=np.int64)
        mesh.polygons.foreach_get("loop_start", start)
        first = first[start]
    return np.clip(np.round(data[first] * 255.0), 0, 255).astype(np.int64)


def material_slots(objects, id_attribute=None):
    """Material id entries and each face's entry, captured before the bakes replace the materials
    (clearing a mesh's materials resets its faces to slot 0). One entry per (object, slot), or
    per (object, slot, color) when the mesh has the --id-attribute color attribute."""
    entries = []
    for obj in objects:
        slot = np.empty(len(obj.data.polygons), dtype=np.int64)
        obj.data.polygons.foreach_get("material_index", slot)
        slots = obj.data.materials[:] or [None]
        slot = np.clip(slot, 0, len(slots) - 1)
        colors = face_colors(obj.data, id_attribute)
        keys = slot if colors is None else (slot << 24) | (colors[:, 0] << 16) | (colors[:, 1] << 8) | colors[:, 2]
        unique, local = np.unique(keys, return_inverse=True)
        obj["vtd_face_entry"] = local.astype(np.int32).tolist()
        for key in unique.tolist():
            material = slots[key >> 24 if colors is not None else key]
            entry = {"id": len(entries) + 1, "object": obj.name, "slot": int(key >> 24 if colors is not None else key),
                     "material": material.name if material else "", **principled_values(material)}
            if colors is not None:
                rgb = [(key >> 16) & 255, (key >> 8) & 255, key & 255]
                entry["id_color"] = "#%02x%02x%02x" % tuple(rgb)
                if "color" in entry:
                    entry["material_color"] = entry["color"]
                # The color id usually is the part's real color: use it for the class hints.
                entry["color"] = [round(((c / 255.0 + 0.055) / 1.055) ** 2.4 if c > 10 else c / 255.0 / 12.92, 4)
                                  for c in rgb]
            entries.append(entry)
    if len(entries) > 255:
        raise SystemExit(f"{len(entries)} material ids: material_id.png holds at most 255")
    return entries


def bake_material_ids(objects, entries, out_dir, size):
    img = empty_image("material_id", size)
    by_object = {}
    for entry in entries:
        by_object.setdefault(entry["object"], []).append(entry)
    for obj in objects:
        obj.data.materials.clear()
        for entry in by_object[obj.name]:
            value = entry["id"] / 255.0
            mat = emission_material(f"M_id_{entry['id']}", lambda nt, target, v=value: setattr(
                target, "default_value", (v, 0.0, 0.0, 1.0)))
            bake_into(mat, img)
            obj.data.materials.append(mat)
        obj.data.polygons.foreach_set("material_index", np.asarray(obj["vtd_face_entry"], np.int32))
        obj.data.update()
    return save_map(out_dir, "material_id", *run_bake(img, "EMIT"), nearest=True)


def face_islands(objects) -> list:
    """The UV island of every face, one array per object, numbered from 1 across all of them
    (faces are joined by edges whose two sides share the same UVs). An exported mesh often has its vertices split where
    nothing is cut, for its tangents or for a decimated skin: two free edges at the same place, with the same UVs and the
    same normals, are one edge. Two pieces that both hold over 1 % of the faces stay two: those were parted on purpose. The island then keeps the lowest number of its pieces, so the others keep theirs and a brief that names islands holds."""
    import bmesh
    next_id, out = 0, []
    for obj in objects:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.faces.ensure_lookup_table()
        uv = bm.loops.layers.uv.active
        parent = list(range(len(bm.faces)))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        free, split, turned = {}, [], np.zeros(len(obj.data.loops) * 3)
        obj.data.corner_normals.foreach_get("vector", turned)
        turned = turned.reshape(-1, 3)
        for edge in bm.edges:
            if len(edge.link_faces) == 1:
                face = edge.link_faces[0]
                ends = sorted((*(round(c, 6) for c in l.vert.co), *(round(c, 5) for c in l[uv].uv), *turned[l.index]) for l in face.loops if l.vert in edge.verts)
                same, lies = tuple(end[:5] for end in ends), np.array([end[5:] for end in ends])
                other = free.setdefault(same, (face.index, lies))
                if (lies * other[1]).sum(axis=1).min() > 0.995:
                    split.append((face.index, other[0]))
            if len(edge.link_faces) != 2:
                continue
            a, b = edge.link_faces
            ua = {l.vert.index: l[uv].uv.copy() for l in a.loops}
            ub = {l.vert.index: l[uv].uv.copy() for l in b.loops}
            if all((ua[v.index] - ub[v.index]).length < 1e-5 for v in edge.verts):
                parent[root(a.index)] = root(b.index)
        ids = {}
        faces = np.zeros(len(bm.faces), np.int64)
        for face in bm.faces:
            r = root(face.index)
            if r not in ids:
                next_id += 1
                ids[r] = next_id
            faces[face.index] = ids[r]
        parent, held = list(range(next_id + 1)), np.bincount(faces, minlength=next_id + 1)
        for a, b in split:
            if min(held[faces[a]], held[faces[b]]) < 0.01 * len(faces):
                low, high = sorted((root(int(faces[a])), root(int(faces[b]))))
                parent[high] = low
        faces = np.array([root(i) for i in range(next_id + 1)])[faces]
        bm.free()
        out.append(faces)
    log(f"{sum(len(np.unique(faces)) for faces in out)} UV islands")
    return out


def add_island_attribute(objects, islands, name="vtd_island"):
    """Face-corner color attribute holding the id of each face's UV island."""
    for obj, faces in zip(objects, islands):
        mesh = obj.data
        attr = mesh.color_attributes.new(name, "FLOAT_COLOR", "CORNER")
        total = np.empty(len(mesh.polygons), np.int64)
        mesh.polygons.foreach_get("loop_total", total)
        per_loop = np.repeat(faces, total)  # loops follow their faces
        colors = np.zeros((len(mesh.loops), 4), np.float32)
        colors[:, 0], colors[:, 1], colors[:, 3] = (per_loop % 256) / 255.0, (per_loop // 256) / 255.0, 1.0
        attr.data.foreach_set("color", colors.ravel())
    return name


def uv_outside(objects, islands) -> dict:
    """Faces whose UVs leave the 0-1 square: nothing is baked or painted for them on their own,
    they repeat whatever lies on the texels they wrap to. islands() gives the ids of their islands."""
    outside, count, area, total = [], 0, 0.0, 0.0
    for obj in objects:
        mesh = obj.data
        mesh.calc_loop_triangles()
        tris, face = np.empty(len(mesh.loop_triangles) * 3, np.int64), np.empty(len(mesh.loop_triangles), np.int64)
        mesh.loop_triangles.foreach_get("loops", tris)
        mesh.loop_triangles.foreach_get("polygon_index", face)
        uv = np.empty(len(mesh.loops) * 2, np.float64)
        mesh.uv_layers.active.data.foreach_get("uv", uv)
        u = uv.reshape(-1, 2)[tris.reshape(-1, 3)]
        e1, e2 = u[:, 1] - u[:, 0], u[:, 2] - u[:, 0]
        size = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e2[:, 0] * e1[:, 1])
        out = (u.min((1, 2)) < -1e-4) | (u.max((1, 2)) > 1 + 1e-4)
        outside.append(face[out])
        count, area, total = count + int(out.sum()), area + float(size[out].sum()), total + float(size.sum())
    if not count:
        return {}
    ids = sorted({int(i) for faces, picked in zip(islands(), outside) for i in faces[picked]})
    return {"islands": ids, "triangles": count, "share": round(area / max(total, 1e-12), 4)}


def attribute_builder(name):
    def build(nt, target):
        attr = nt.nodes.new("ShaderNodeAttribute")
        attr.attribute_name = name
        nt.links.new(attr.outputs["Color"], target)
    return build


def curvature_builder(distance, gain):
    def build(nt, target):
        convex = nt.nodes.new("ShaderNodeAmbientOcclusion")
        convex.inside = True
        convex.only_local = True
        convex.samples = 32
        convex.inputs["Distance"].default_value = distance
        concave = nt.nodes.new("ShaderNodeAmbientOcclusion")
        concave.only_local = True
        concave.samples = 32
        concave.inputs["Distance"].default_value = distance
        diff = nt.nodes.new("ShaderNodeMath")
        diff.operation = "SUBTRACT"
        nt.links.new(concave.outputs["AO"], diff.inputs[0])
        nt.links.new(convex.outputs["AO"], diff.inputs[1])
        out = nt.nodes.new("ShaderNodeMath")
        out.operation = "MULTIPLY_ADD"
        out.use_clamp = True
        out.inputs[1].default_value = gain
        out.inputs[2].default_value = 0.5
        nt.links.new(diff.outputs[0], out.inputs[0])
        nt.links.new(out.outputs[0], target)
    return build


def empty_image(name, size):
    """A bake target that is transparent where nothing gets baked."""
    img = bpy.data.images.new(name, size, size, alpha=True, float_buffer=True)
    img.generated_color = (0.0, 0.0, 0.0, 0.0)
    img.colorspace_settings.name = "Non-Color"
    return img


def bake_into(mat, img):
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = img
    mat.node_tree.nodes.active = node


def run_bake(img, bake_type):
    """(pixels, covered) of a bake, rows top to bottom: covered = the texels that lie on the mesh.

    Two of Blender's defaults are off. margin: it is painted per object, so on a texture set shared
    by several objects one object's margin covers the islands of the others; save_map pads instead.
    use_clear: before it bakes a single object it fills the image with opaque black, so every texel
    looked covered and nothing was ever padded."""
    bpy.ops.object.bake(type=bake_type, margin=0, use_clear=False)
    size = img.size[0]
    pixels = np.empty(size * size * 4, dtype=np.float32)
    img.pixels.foreach_get(pixels)
    bpy.data.images.remove(img)
    pixels = pixels.reshape(size, size, 4)[::-1]
    covered = pixels[:, :, 3] > 0.5
    return np.where(covered[..., None], pixels[:, :, :3], 0.0).astype(np.float32), covered


def save_map(out_dir, name, pixels, covered, nearest=False, pad=True, normal=False):
    if pad:
        pixels = grow(pixels, covered, nearest=nearest)
    if normal:
        # Texels the bake missed (a hole, an inward face) come out black: keep them flat.
        pixels[pixels.max(axis=-1) < 0.05] = (0.5, 0.5, 1.0)
        # A tangent normal facing away from the surface (z < 0.2) is a bevel ray that hit the
        # other side of thin sheet metal (the rack's 1 mm shelves) or overlapping UVs: flat.
        pixels[pixels[..., 2] < 0.6] = (0.5, 0.5, 1.0)
    write_png16(out_dir / f"{name}.png", pixels)
    write_png16(out_dir / "coverage.png", covered.astype(np.float32))
    for old in DERIVED.get(name, ()):
        (out_dir / old).unlink(missing_ok=True)
    log(f"{name} written")
    return covered


def bake(objects, size, name, bake_type, material=None):
    img = empty_image(name, size)
    mat = material or bpy.data.materials.new(f"M_bake_{name}")
    mat.use_nodes = True
    bake_into(mat, img)
    for obj in objects:
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    return run_bake(img, bake_type)


def clipped_share(pixels, covered) -> float:
    """Share of the mesh's texels (not of the image: loose UVs hide it) clipped at full convexity or concavity."""
    values = pixels[..., 0][covered]
    return float(((values > 0.97) | (values < 0.03)).mean()) if values.size else 0.0


def probe_distance(objects, size, distance, gain, tries=5) -> float | None:
    """The --curvature-distance that this mesh's walls allow. On thin-walled meshes (sheet metal: a
    box, a fender, a tank shell) the other side of the wall is inside the convex probe's reach, so
    every face reads as a sharp edge. Small quick bakes look for a distance shorter than the wall.
    With one try it only looks: None when the distance does not suit."""
    for attempt in range(tries):
        curvature = emission_material(f"M_probe{attempt}", curvature_builder(distance, gain))
        share = clipped_share(*bake(objects, min(size, 512), "curvature_probe", "EMIT", curvature))
        if share < THIN_WALL:
            break
        text = f"curvature: {share:.0%} of the mesh reads as a full edge or crease at {distance * 1000:.2f} mm"
        if tries == 1:
            log(f"{text} (thin walls?)")
            return None
        if attempt == tries - 1:
            log(f"WARNING {text}, whatever the distance (doubled faces?): the edge masks will be useless")
            break
        distance /= 4
        log(f"{text} (thin walls?), trying --curvature-distance {distance:.5f}")
    return distance


def skin_colors(points, normals, area, pairs, against) -> np.ndarray:
    """A number per face so that the two skins of a thin wall never share one.

    pairs: (a, b, length) of faces that share an edge; against: (a, b) of faces that lie back to back. Faces joined
    by a soft bend form a patch; a patch that meets itself behind the wall (a sheet rolled round its rim) is cut
    at softer and softer bends. Then the patches are numbered from the largest down, each like the neighbours it
    shares most border with, unless one of those lies behind it."""
    count = len(points)
    patch = np.zeros(count, np.int64)
    bend = (normals[pairs[:, 0].astype(int)] * normals[pairs[:, 1].astype(int)]).sum(1) if len(pairs) else np.zeros(0)
    joined = np.zeros(len(pairs), bool)
    broken = np.ones(count, bool)  # faces whose patch is not settled yet
    for limit in (0.5, 0.77, 0.9, 0.97, 0.995, 2.0):
        a, b = pairs[:, 0].astype(int), pairs[:, 1].astype(int)
        open_ = broken[a] & broken[b]
        joined[open_] = bend[open_] > limit
        root = list(range(count))

        def find(i):
            while root[i] != i:
                root[i] = root[root[i]]
                i = root[i]
            return i
        for x, y in zip(a[joined], b[joined]):
            root[find(int(x))] = find(int(y))
        patch = np.array([find(i) for i in range(count)])
        own = patch[against[:, 0]] == patch[against[:, 1]]
        broken = np.isin(patch, np.unique(patch[against[own, 0]]))
        if not own.any():
            break
    names, patch = np.unique(patch, return_inverse=True)
    size = np.bincount(patch, area)
    beside, behind = {}, {}
    for (x, y, length) in pairs:
        x, y = patch[int(x)], patch[int(y)]
        if x != y:
            for m, n in ((x, y), (y, x)):
                beside.setdefault(m, {})[n] = beside.setdefault(m, {}).get(n, 0.0) + length
    for x, y in against:
        x, y = patch[x], patch[y]
        behind.setdefault(x, set()).add(y)
        behind.setdefault(y, set()).add(x)
    color, waiting = np.full(len(names), -1, np.int64), set(range(len(names)))
    while waiting:  # the next one is what touches the numbered ones most, else the largest left
        pull = {m: sum(v for n, v in beside.get(m, {}).items() if color[n] >= 0) for m in waiting}
        m = max(waiting, key=lambda m: (pull[m], size[m], -m))
        votes = {}
        for n, length in beside.get(m, {}).items():
            if color[n] >= 0:
                votes[color[n]] = votes.get(color[n], 0.0) + length
        banned = {color[n] for n in behind.get(m, ())}
        free = [c for c in range(int(color.max()) + 2) if c not in banned]
        color[m] = max(free, key=lambda c: (votes.get(c, 0.0), -c))
        waiting.remove(m)
    return color[patch]


def part_skins(objects, reach) -> list:
    """The objects with the two skins of every wall thinner than `reach` taken apart, or [] when there are none.

    The curvature probe looks through the material, so on sheet metal it meets the far side of the wall and reads
    all of it as an edge. It only sees its own object: with each skin an object of its own, a flat sheet is flat
    again and its rims, folds and joints show at the full distance."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    made, found = [], False
    for obj in objects:
        mesh, place = obj.data, obj.matrix_world
        corners = [np.array([place @ mesh.vertices[v].co for v in p.vertices]) for p in mesh.polygons]
        points = np.array([c.mean(0) for c in corners])
        turn = place.to_3x3().inverted_safe().transposed()
        normals = np.array([(turn @ p.normal).normalized() for p in mesh.polygons])
        flat = np.concatenate(corners)
        starts = np.cumsum([0] + [len(c) for c in corners])
        solid = BVHTree.FromPolygons(flat.tolist(), [list(range(a, b)) for a, b in zip(starts, starts[1:])])
        against, lift = [], 1e-5 * float(np.ptp(flat, axis=0).max())
        for i, (point, normal) in enumerate(zip(points, normals)):
            hit = solid.ray_cast(Vector(point - lift * normal), Vector(-normal), reach)
            if hit[0] is not None and hit[2] != i and float(np.dot(normals[hit[2]], normal)) < -0.5:
                against.append((i, hit[2]))
        area = np.array([p.area for p in mesh.polygons])
        if not against or area[np.unique(np.array(against))].sum() < 0.2 * area.sum():
            made.append(obj)
            continue
        found = True
        _, weld = np.unique(np.round(flat / (4.0 * lift)).astype(np.int64), axis=0, return_inverse=True)
        weld, sides, pairs = weld.reshape(-1), {}, []
        for i, (a, b) in enumerate(zip(starts, starts[1:])):
            for k in range(a, b):
                n = a + (k - a + 1) % (b - a)
                edge = tuple(sorted((int(weld[k]), int(weld[n]))))
                pairs += [(i, j, float(np.linalg.norm(flat[k] - flat[n]))) for j in sides.setdefault(edge, [])]
                sides[edge].append(i)
        color = skin_colors(points, normals, area, np.array(pairs, float).reshape(-1, 3), np.array(against))
        for c in range(int(color.max()) + 1):
            copy = obj.copy()
            copy.data = mesh.copy()
            bpy.context.scene.collection.objects.link(copy)
            edit = bmesh.new()
            edit.from_mesh(copy.data)
            edit.faces.ensure_lookup_table()
            bmesh.ops.delete(edit, geom=[f for f in edit.faces if color[f.index] != c], context="FACES")
            edit.to_mesh(copy.data)
            edit.free()
            made.append(copy)
    return made if found else []


@contextlib.contextmanager
def only_selected(objects):
    """Bakes go to the selected objects: these, for the length of the block."""
    before, active = list(bpy.context.selected_objects), bpy.context.view_layer.objects.active
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    yield
    bpy.ops.object.select_all(action="DESELECT")
    for obj in before:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active


def world_triangles(obj):
    """(corners in the world, corners in UV, polygon) of an object's triangles: (N, 3, 3), (N, 3, 2), (N,)."""
    mesh = obj.data
    mesh.calc_loop_triangles()
    tris, face = np.empty(len(mesh.loop_triangles) * 3, np.int64), np.empty(len(mesh.loop_triangles), np.int64)
    mesh.loop_triangles.foreach_get("loops", tris)
    mesh.loop_triangles.foreach_get("polygon_index", face)
    loops = np.empty(len(mesh.loops), np.int64)
    mesh.loops.foreach_get("vertex_index", loops)
    co, uv = np.empty(len(mesh.vertices) * 3, np.float64), np.empty(len(mesh.loops) * 2, np.float64)
    mesh.vertices.foreach_get("co", co)
    mesh.uv_layers.active.data.foreach_get("uv", uv)
    matrix, tris = np.array(obj.matrix_world), tris.reshape(-1, 3)
    world = co.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
    return world[loops[tris]], uv.reshape(-1, 2)[tris], face


def openness(points, normals, solid, rays=16) -> np.ndarray:
    """How much of the sky over each face is free: 1 outside, little inside a vessel."""
    from mathutils import Vector
    turn, up = np.arange(rays) * 2.399963, 1.0 - (np.arange(rays) + 0.5) / rays * 0.9
    ball = np.stack([np.cos(turn) * np.sqrt(1 - up * up), np.sin(turn) * np.sqrt(1 - up * up), up], 1)
    side = np.where(np.abs(normals[:, 2:]) < 0.9, [[0.0, 0.0, 1.0]], [[1.0, 0.0, 0.0]])
    e1 = np.cross(side, normals)
    e1 /= np.maximum(np.linalg.norm(e1, axis=1, keepdims=True), 1e-12)
    e2, lift = np.cross(normals, e1), 1e-4 * float(np.ptp(points, axis=0).max())
    free = np.zeros(len(points))
    for x, y, z in ball:
        ways = x * e1 + y * e2 + z * normals
        free += [solid.ray_cast(Vector(p), Vector(d))[0] is None for p, d in zip(points + lift * normals, ways)]
    return free / rays


def stacked(objects, grid=1024) -> tuple:
    """Faces that share their texels with others: the two skins of a sheet, mirrored halves, repeated parts.

    Left alone, each texel gets whichever face the baker met last, so the normals and the occlusion of the inside
    and the outside of one wall alternate in blocks. The face that sees the most sky keeps its texels.
    Returns ([polygons that lose, per object], share of the UV area that is painted more than once)."""
    from mathutils.bvhtree import BVHTree
    parts = [world_triangles(obj) for obj in objects]
    world, uv = np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts])
    e1, e2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    area = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e2[:, 0] * e1[:, 1])
    owner = np.full((grid, grid), -1, np.int64)

    def cells(i):
        """The grid cells whose centers lie in a triangle; its middle one when it is smaller than a cell."""
        t = uv[i] * grid - 0.5
        lo, hi = np.maximum(np.ceil(t.min(0)), 0).astype(int), np.minimum(np.floor(t.max(0)), grid - 1).astype(int)
        if area[i] * grid * grid > 0.2 and (hi >= lo).all():
            x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
            a, b = t[1] - t[0], t[2] - t[0]
            det = a[0] * b[1] - b[0] * a[1]
            u = ((x - t[0, 0]) * b[1] - (y - t[0, 1]) * b[0]) / det
            v = ((y - t[0, 1]) * a[0] - (x - t[0, 0]) * a[1]) / det
            inside = (u >= 0) & (v >= 0) & (u + v <= 1)
            if inside.any():
                return y[inside], x[inside]
        mid = np.clip(np.rint(t.mean(0)), 0, grid - 1).astype(int)
        return mid[1:2], mid[0:1]

    loose = (uv.min((1, 2)) < -1e-4) | (uv.max((1, 2)) > 1 + 1e-4)  # they wrap: see uv_outside()
    for i in np.flatnonzero(~loose):
        owner[cells(i)] = i
    painted = float((owner >= 0).mean())
    twice = float(area[~loose].sum()) / max(painted, 1e-9) - 1.0
    nothing = [np.zeros(0, np.int64) for _ in objects]
    if twice < 0.1:
        return nothing, 0.0
    normals = np.cross(world[:, 1] - world[:, 0], world[:, 2] - world[:, 0])
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-20)
    solid = BVHTree.FromPolygons(world.reshape(-1, 3).tolist(), np.arange(len(world) * 3).reshape(-1, 3).tolist())
    # A whole island goes together, so a skin is not cut where one facet of the other sees a little more
    ids = np.concatenate([faces[p[2]] for faces, p in zip(face_islands(objects), parts)])
    weight = np.linalg.norm(np.cross(world[:, 1] - world[:, 0], world[:, 2] - world[:, 0]), axis=1) + 1e-20
    sky = openness(world.mean(1), normals, solid)
    sky = (np.bincount(ids, sky * weight) / np.maximum(np.bincount(ids, weight), 1e-20))[ids]
    for i in sorted(np.flatnonzero(~loose), key=lambda i: (sky[i], -i)):
        owner[cells(i)] = i
    lost = np.zeros(len(world), bool)
    for i in np.flatnonzero(~loose):
        mine = owner[cells(i)]
        lost[i] = (mine != i).mean() > 0.5 and np.median(ids[mine]) != ids[i]
    ends = np.cumsum([0] + [len(p[2]) for p in parts])
    return [np.unique(p[2][lost[a:b]]) for p, a, b in zip(parts, ends, ends[1:])], round(twice, 4)


def set_aside(objects, faces) -> None:
    """Move the UVs of some faces off the square: they get no texels, and the rays of the bake still meet them."""
    for obj, picked in zip(objects, faces):
        layer = obj.data.uv_layers.active.data
        for i in picked:
            for loop in obj.data.polygons[int(i)].loop_indices:
                layer[loop].uv[0] += 16.0


def main():
    args = parse_args()
    # Blender resolves relative image paths against the opened .blend, so pin both to absolute.
    args.out = args.out.resolve()
    args.mesh = args.mesh.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    load_mesh(args.mesh)
    scene = bpy.context.scene
    objects = [o for o in scene.objects if o.type == "MESH" and (not args.object or o.name in args.object)
               and (not args.material or any(m and m.name in args.material for m in o.data.materials))]
    if not objects:
        raise SystemExit("No mesh objects to bake")
    for obj in objects:
        if not obj.data.uv_layers:
            raise SystemExit(f"{obj.name} has no UV layer")
    configure_device(args.cpu)
    frame_objects = objects if args.bbox == "selected" else \
        [o for o in scene.objects if o.type == "MESH"]
    bbox_min, bbox_size = world_bbox(frame_objects)
    entries = material_slots(objects, args.id_attribute)
    surface, uv_area = surface_and_uv_area(objects)
    numbered = []

    def islands():
        if not numbered:
            numbered.extend(face_islands(objects))
        return numbered

    outside = uv_outside(objects, islands)
    if outside:
        log(f"WARNING: the UVs of {outside['triangles']} triangles ({outside['share']:.1%} of the UV area) leave the "
            f"0-1 square, on island(s) {', '.join(map(str, outside['islands'][:20]))}. They get no texels of their "
            f"own: they repeat what lies where they wrap to, so do not name these islands in a brief")
    meters_per_px = float(np.sqrt(surface / max(uv_area, 1e-9))) / args.size
    hidden, twice = stacked(objects)
    count = sum(map(len, hidden))
    if count:
        log(f"{twice:.0%} more surface than texels: {count} faces lie on the texels of others (the two skins of a sheet, "
            f"mirrored halves). The maps are baked from the side that sees more sky, and the other one shows the same texels")
        islands()
        set_aside(objects, hidden)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]

    world = bpy.data.worlds.new("W_bake")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1)
    scene.world = world
    scene.world.light_settings.distance = args.ao_distance

    wanted = lambda name: not args.only or name in args.only
    covered = None

    def save(name, *baked, **options):
        nonlocal covered
        covered = save_map(args.out, name, *baked, **options)

    scene.cycles.samples = 8
    if wanted("world_space_normals"):
        save("world_space_normals", *bake(objects, args.size, "world_space_normals", "EMIT",
                                          emission_material("M_wsn", build_normal)))
    if wanted("position"):
        save("position", *bake(objects, args.size, "position", "EMIT",
                               emission_material("M_pos", position_builder(bbox_min, bbox_size))))
    scene.cycles.samples = args.samples
    if wanted("curvature"):
        scene.cycles.samples = min(args.samples, 8)
        distance = probe_distance(objects, args.size, args.curvature_distance, args.curvature_gain, tries=1)
        skins = part_skins(objects, args.curvature_distance) if distance is None else []
        if skins:
            log(f"the skins of the thin walls were taken apart for the curvature: {len(objects)} object(s) -> {len(skins)}")
        with only_selected(skins or objects):
            distance = distance or probe_distance(skins or objects, args.size, args.curvature_distance, args.curvature_gain)
            scene.cycles.samples = args.samples
            save("curvature", *bake(skins or objects, args.size, "curvature", "EMIT",
                                    emission_material("M_curv", curvature_builder(distance, args.curvature_gain))))
        for obj in skins:
            if obj not in objects:
                bpy.data.objects.remove(obj)
    if wanted("ambient_occlusion"):
        save("ambient_occlusion", *bake(objects, args.size, "ambient_occlusion", "AO"))
    if args.ao_far and wanted("ambient_occlusion_far"):
        scene.world.light_settings.distance = args.ao_far
        save("ambient_occlusion_far", *bake(objects, args.size, "ambient_occlusion_far", "AO"))
        scene.world.light_settings.distance = args.ao_distance
    if args.bevel_radius and wanted("bevel_normal"):
        scene.render.bake.normal_space = "TANGENT"
        scene.render.bake.normal_g = "POS_Y"  # OpenGL
        save("bevel_normal", *bake(objects, args.size, "bevel_normal", "NORMAL",
                                   bevel_material("M_bevel", args.bevel_radius)), normal=True)
    scene.cycles.samples = 1
    for name in args.attribute:
        if wanted(name):
            # Attributes are usually ids (part_id): the padding copies one neighbour, never an average.
            save(name, *bake(objects, args.size, name, "EMIT",
                             emission_material(f"M_attr_{name}", attribute_builder(name))), nearest=True)
    if wanted("island") and max(int(faces.max(initial=0)) for faces in islands()) > 65535:
        problem = "more than 65535 UV islands: island.png cannot number them"
        if args.island or args.only:
            raise SystemExit(problem)
        log(f"WARNING: {problem}, so it is left out. Do the UVs split every face?")
    elif wanted("island"):
        attribute = add_island_attribute(objects, islands())
        save("island", *bake(objects, args.size, "island", "EMIT",
                             emission_material("M_island", attribute_builder(attribute))), pad=False)
    if not args.no_material_id and wanted("material_id"):
        covered = bake_material_ids(objects, entries, args.out, args.size)
        (args.out / "material_ids.json").write_text(json.dumps(
            {"encoding": "material_id.png red = id / 255", "entries": entries}, indent=1), encoding="utf-8")
    if covered is None and wanted("coverage"):  # --only coverage: seconds, for maps baked without it
        covered = bake(objects, args.size, "coverage", "EMIT", emission_material("M_coverage", build_normal))[1]
        write_png16(args.out / "coverage.png", covered.astype(np.float32))
        log("coverage written")
    info = {
        "frame": "x, up, depth (Blender X, Z, -Y)",
        "bbox_size_m": [round(float(v), 5) for v in (bbox_size[0], bbox_size[2], bbox_size[1])],
        "bbox_min_blender_m": [round(float(v), 5) for v in bbox_min],
        "bbox": args.bbox,
        "objects": [o.name for o in objects],
        "bake_size": args.size,
        "surface_m2": round(float(surface), 5),
        "uv_coverage": round(float(uv_area / (1.0 + twice) if covered is None else covered.mean()), 5),
        **({"uv_outside": outside} if outside else {}),
        **({"uv_stacked": {"faces": count, "share": twice}} if count else {}),
        "meters_per_px": round(meters_per_px, 7),
    }
    (args.out / "mesh_info.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    log(f"done: {len(objects)} object(s), {args.size}px -> {args.out}; bbox {info['bbox_size_m']} m, "
        f"{meters_per_px * 1000:.2f} mm per texel")


main()
