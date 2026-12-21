"""Bake the mesh maps procedural masks need, from any UV-mapped mesh, headless.

Run:
  blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- \
      --mesh <file.blend|.glb|.gltf|.fbx|.obj> --out <dir> [--size 2048] [--object NAME] \
      [--curvature-distance 0.012] [--curvature-gain 3.0] [--ao-distance 0.25] [--ao-far M] [--cpu]
      [--attribute NAME ...] [--bbox scene|selected] [--no-material-id]
      [--material NAME ...] [--id-attribute NAME] [--island] [--only NAME ...] [--samples 96]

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
  island.png               with --island: one id per UV island (red + 256 * green, / 255),
                           used by tools/vtd_reference.py ids to vote regions per island
  mesh_info.json           bounding box in meters ([x, up, depth]), texel density, objects
The mesh needs one non-overlapping UV layout (0-1). Several selected objects bake into
the same maps when they share that layout. Every map is baked without Blender's margin and
padded afterwards (see baked_pixels): Blender pads per object, so on a texture set shared by
several objects the padding of one object used to overwrite the islands of the others.
"""

import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

import bpy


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
    parser.add_argument("--island", action="store_true", help="also bake island.png (one id per UV island)")
    parser.add_argument("--only", action="append", default=[],
                        help="bake only these maps (world_space_normals, position, curvature, "
                             "ambient_occlusion, material_id, island, or an --attribute name)")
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
    img = bpy.data.images.new("material_id", size, size, alpha=True, float_buffer=True)
    img.generated_color = (0.0, 0.0, 0.0, 0.0)  # alpha 0 = not baked (see baked_pixels)
    img.colorspace_settings.name = "Non-Color"
    by_object = {}
    for entry in entries:
        by_object.setdefault(entry["object"], []).append(entry)
    for obj in objects:
        obj.data.materials.clear()
        for entry in by_object[obj.name]:
            value = entry["id"] / 255.0
            mat = emission_material(f"M_id_{entry['id']}", lambda nt, target, v=value: setattr(
                target, "default_value", (v, 0.0, 0.0, 1.0)))
            node = mat.node_tree.nodes.new("ShaderNodeTexImage")
            node.image = img
            mat.node_tree.nodes.active = node
            obj.data.materials.append(mat)
        obj.data.polygons.foreach_set("material_index", np.asarray(obj["vtd_face_entry"], np.int32))
        obj.data.update()
    bpy.ops.object.bake(type="EMIT", margin=0)
    write_png16(out_dir / "material_id.png", baked_pixels(img, size, nearest=True))
    log("material_id written")


def add_island_attribute(objects, name="vtd_island"):
    """Face-corner color attribute holding one id per UV island (faces joined by edges whose
    two sides share the same UVs), counted across all baked objects."""
    import bmesh
    next_id = 0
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

        for edge in bm.edges:
            if len(edge.link_faces) != 2:
                continue
            a, b = edge.link_faces
            ua = {l.vert.index: l[uv].uv.copy() for l in a.loops}
            ub = {l.vert.index: l[uv].uv.copy() for l in b.loops}
            if all((ua[v.index] - ub[v.index]).length < 1e-5 for v in edge.verts):
                parent[root(a.index)] = root(b.index)
        ids = {}
        face_id = []
        for face in bm.faces:
            r = root(face.index)
            if r not in ids:
                next_id += 1
                ids[r] = next_id
            face_id.append(ids[r])
        bm.free()
        mesh = obj.data
        attr = mesh.color_attributes.new(name, "FLOAT_COLOR", "CORNER")
        colors = np.zeros((len(mesh.loops), 4), np.float32)
        colors[:, 3] = 1.0
        for poly in mesh.polygons:
            i = face_id[poly.index]
            colors[poly.loop_start:poly.loop_start + poly.loop_total, 0] = (i % 256) / 255.0
            colors[poly.loop_start:poly.loop_start + poly.loop_total, 1] = (i // 256) / 255.0
        attr.data.foreach_set("color", colors.ravel())
    if next_id >= 65536:
        raise SystemExit("more than 65535 UV islands")
    log(f"{next_id} UV islands")
    return name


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


def saturated_share(path) -> float:
    """Share of a baked curvature map's texels clipped at full convexity."""
    img = bpy.data.images.load(str(path))
    px = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)
    bpy.data.images.remove(img)
    return float((px[:, 0] > 0.97).mean())


MARGIN_PX = 16


def baked_pixels(img, size: int, margin: int = MARGIN_PX, nearest: bool = False) -> np.ndarray:
    """Pixels of a bake made with margin=0, with our own margin added (rows top to bottom).

    Blender applies the bake margin per object: when several objects share one image (a
    texture set), each object's margin is painted over the islands of the objects baked
    before it, so on a tightly packed atlas whole islands end up holding another part's
    occlusion, curvature or position. Baking without margin and growing every island into the
    empty texels afterwards keeps each island's own values. nearest=True copies one neighbour
    instead of averaging (material ids must never blend)."""
    pixels = np.empty(size * size * 4, dtype=np.float32)
    img.pixels.foreach_get(pixels)
    pixels = pixels.reshape(size, size, 4)[::-1].copy()
    filled = pixels[:, :, 3] > 0.5
    rgb = pixels[:, :, :3]
    rgb[~filled] = 0.0
    shifts = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]
    for _ in range(margin):
        if filled.all():
            break
        total = np.zeros_like(rgb)
        count = np.zeros(filled.shape, np.float32)
        pick = np.zeros_like(rgb)
        picked = np.zeros(filled.shape, bool)
        for dy, dx in shifts:
            src_filled = np.roll(filled, (dy, dx), axis=(0, 1))
            src_rgb = np.roll(rgb, (dy, dx), axis=(0, 1))
            total += src_rgb * src_filled[..., None]
            count += src_filled
            take = src_filled & ~picked
            pick[take] = src_rgb[take]
            picked |= take
        grow = ~filled & (count > 0)
        rgb[grow] = pick[grow] if nearest else total[grow] / count[grow][:, None]
        filled = filled | grow
    return rgb


def write_png16(path: Path, pixels: np.ndarray) -> None:
    """Write an RGB 16-bit PNG from float pixels (rows top to bottom)."""
    data = (np.clip(pixels, 0.0, 1.0) * 65535.0 + 0.5).astype(">u2")
    height, width, _ = data.shape
    raw = b"".join(b"\x00" + row.tobytes() for row in data)

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 16, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def bake(objects, out_dir, size, name, bake_type, material=None, nearest=False):
    img = bpy.data.images.new(name, size, size, alpha=True, float_buffer=True)
    img.generated_color = (0.0, 0.0, 0.0, 0.0)  # alpha 0 = not baked (see baked_pixels)
    img.colorspace_settings.name = "Non-Color"
    mat = material or bpy.data.materials.new(f"M_bake_{name}")
    mat.use_nodes = True
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = img
    mat.node_tree.nodes.active = node
    for obj in objects:
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    bpy.ops.object.bake(type=bake_type, margin=0)
    pixels = baked_pixels(img, size, nearest=nearest)
    if bake_type == "NORMAL":
        # Texels the bake missed (a hole, an inward face) come out black: keep them flat.
        pixels[pixels.max(axis=-1) < 0.05] = (0.5, 0.5, 1.0)
        # A tangent normal facing away from the surface (z < 0.2) is a bevel ray that hit the
        # other side of thin sheet metal (the rack's 1 mm shelves) or overlapping UVs: flat.
        pixels[pixels[..., 2] < 0.6] = (0.5, 0.5, 1.0)
    write_png16(out_dir / f"{name}.png", pixels)
    log(f"{name} written")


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
    meters_per_px = float(np.sqrt(surface / max(uv_area, 1e-9))) / args.size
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
    scene.cycles.samples = 8
    if wanted("world_space_normals"):
        bake(objects, args.out, args.size, "world_space_normals", "EMIT", emission_material("M_wsn", build_normal))
    if wanted("position"):
        bake(objects, args.out, args.size, "position", "EMIT",
             emission_material("M_pos", position_builder(bbox_min, bbox_size)))
    scene.cycles.samples = args.samples
    if wanted("curvature"):
        distance = args.curvature_distance
        for attempt in range(3):
            bake(objects, args.out, args.size, "curvature", "EMIT",
                 emission_material(f"M_curv{attempt}", curvature_builder(distance, args.curvature_gain)))
            share = saturated_share(args.out / "curvature.png")
            if share < 0.4 or attempt == 2:
                break
            # Thin-walled meshes (sheet metal: a box, a fender, a tank shell) put the other side
            # of the wall inside the convex probe's reach, so every face reads as a sharp edge.
            # Probe shorter than the wall is thick.
            distance /= 15
            print(f"[bake_mesh_maps] curvature: {share:.0%} of the texels read as edges (thin walls?), "
                  f"baking again with --curvature-distance {distance:.5f}")
    if wanted("ambient_occlusion"):
        bake(objects, args.out, args.size, "ambient_occlusion", "AO")
    if args.ao_far and wanted("ambient_occlusion_far"):
        scene.world.light_settings.distance = args.ao_far
        bake(objects, args.out, args.size, "ambient_occlusion_far", "AO")
        scene.world.light_settings.distance = args.ao_distance
    if args.bevel_radius and wanted("bevel_normal"):
        scene.render.bake.normal_space = "TANGENT"
        scene.render.bake.normal_g = "POS_Y"  # OpenGL
        bake(objects, args.out, args.size, "bevel_normal", "NORMAL",
             bevel_material("M_bevel", args.bevel_radius))
    scene.cycles.samples = 1
    for name in args.attribute:
        if wanted(name):
            # Attributes are usually ids (part_id, island): the margin copies one neighbour, never an average.
            bake(objects, args.out, args.size, name, "EMIT",
                 emission_material(f"M_attr_{name}", attribute_builder(name)), nearest=True)
    if args.island and wanted("island"):
        bake(objects, args.out, args.size, "island", "EMIT",
             emission_material("M_island", attribute_builder(add_island_attribute(objects))), nearest=True)
    if not args.no_material_id and wanted("material_id"):
        bake_material_ids(objects, entries, args.out, args.size)
        (args.out / "material_ids.json").write_text(json.dumps(
            {"encoding": "material_id.png red = id / 255", "entries": entries}, indent=1), encoding="utf-8")
    info = {
        "frame": "x, up, depth (Blender X, Z, -Y)",
        "bbox_size_m": [round(float(v), 5) for v in (bbox_size[0], bbox_size[2], bbox_size[1])],
        "bbox_min_blender_m": [round(float(v), 5) for v in bbox_min],
        "bbox": args.bbox,
        "objects": [o.name for o in objects],
        "bake_size": args.size,
        "surface_m2": round(float(surface), 5),
        "uv_coverage": round(float(uv_area), 5),
        "meters_per_px": round(meters_per_px, 7),
    }
    (args.out / "mesh_info.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    log(f"done: {len(objects)} object(s), {args.size}px -> {args.out}; bbox {info['bbox_size_m']} m, "
        f"{meters_per_px * 1000:.2f} mm per texel")


main()
