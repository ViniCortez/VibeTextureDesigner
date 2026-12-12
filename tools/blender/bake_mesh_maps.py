"""Bake the mesh maps procedural masks need, from any UV-mapped mesh, headless.

Run:
  blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- \
      --mesh <file.blend|.glb|.gltf|.fbx|.obj> --out <dir> [--size 2048] [--object NAME] \
      [--curvature-distance 0.012] [--curvature-gain 3.0] [--ao-distance 0.25] [--cpu]
      [--attribute NAME ...]

Writes 16-bit PNG maps (8-bit position maps quantize tri-planar projections into blocks) into <dir> using the Y-up convention the masks expect:
  world_space_normals.png  0.5 + 0.5 * (Nx, Nz, -Ny)
  position.png             bounding-box normalized (X, Z, -Y)
  curvature.png            0.5 neutral, brighter convex edges, darker concave creases
  ambient_occlusion.png    1 open, 0 occluded
  <NAME>.png               each --attribute: a color attribute baked as is, e.g. a random
                           value per board or part ("part_id") so masks can vary per piece
The mesh needs one non-overlapping UV layout (0-1). Several selected objects bake into
the same maps when they share that layout.
"""

import argparse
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
    parser.add_argument("--curvature-distance", type=float, default=0.012)
    parser.add_argument("--curvature-gain", type=float, default=3.0)
    parser.add_argument("--ao-distance", type=float, default=0.25)
    parser.add_argument("--cpu", action="store_true")
    parser.add_argument("--attribute", action="append", default=[],
                        help="color attribute to bake into <name>.png (repeatable)")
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


def build_position(nt, target):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(to_y_up(nt, tc.outputs["Generated"], 1.0, 0.0, flip_last=False), target)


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


def bake(objects, out_dir, size, name, bake_type, material=None):
    img = bpy.data.images.new(name, size, size, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    mat = material or bpy.data.materials.new(f"M_bake_{name}")
    mat.use_nodes = True
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = img
    mat.node_tree.nodes.active = node
    for obj in objects:
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    bpy.ops.object.bake(type=bake_type, margin=16, margin_type="EXTEND")
    pixels = np.empty(size * size * 4, dtype=np.float32)
    img.pixels.foreach_get(pixels)
    write_png16(out_dir / f"{name}.png", pixels.reshape(size, size, 4)[::-1, :, :3])
    log(f"{name} written")


def main():
    args = parse_args()
    # Blender resolves relative image paths against the opened .blend, so pin both to absolute.
    args.out = args.out.resolve()
    args.mesh = args.mesh.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    load_mesh(args.mesh)
    scene = bpy.context.scene
    objects = [o for o in scene.objects if o.type == "MESH" and (not args.object or o.name in args.object)]
    if not objects:
        raise SystemExit("No mesh objects to bake")
    for obj in objects:
        if not obj.data.uv_layers:
            raise SystemExit(f"{obj.name} has no UV layer")
    configure_device(args.cpu)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]

    world = bpy.data.worlds.new("W_bake")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1)
    scene.world = world
    scene.world.light_settings.distance = args.ao_distance

    scene.cycles.samples = 8
    bake(objects, args.out, args.size, "world_space_normals", "EMIT", emission_material("M_wsn", build_normal))
    bake(objects, args.out, args.size, "position", "EMIT", emission_material("M_pos", build_position))
    scene.cycles.samples = 96
    bake(objects, args.out, args.size, "curvature", "EMIT",
         emission_material("M_curv", curvature_builder(args.curvature_distance, args.curvature_gain)))
    bake(objects, args.out, args.size, "ambient_occlusion", "AO")
    scene.cycles.samples = 1
    for name in args.attribute:
        bake(objects, args.out, args.size, name, "EMIT", emission_material(f"M_attr_{name}", attribute_builder(name)))
    log(f"done: {len(objects)} object(s), {args.size}px -> {args.out}")


main()
