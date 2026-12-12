"""Render look-dev previews of a textured asset in Cycles, headless.

Run:
  blender -b --factory-startup -P tools/blender/render_preview.py -- \
      --mesh <file.blend|.glb|.fbx|.obj> --textures <dir> --out <prefix> \
      [--ground <dir>] [--hdri <file.exr>] [--engine eevee|cycles] [--samples 256] [--resolution 1600] \
      [--views hero,top,detail] [--hdri-rotation 110] [--sun 3.0] \
      [--background 0.035 | --background hdri] [--turntable 36 --turntable-size 512]

The HDRI lights the asset; the camera sees a flat dark grey background unless
--background hdri is given. --turntable N also renders N light frames (16 samples,
denoised) of the asset turning once around its up axis into <prefix>_turntable/; turn them
into a GIF with tools/turntable_gif.py.

<dir> holds basecolor.png, roughness.png, metallic.png and normal.png (OpenGL) as written by
tools/layer_composite.py; every mesh object gets that material. --ground takes a folder with
*_basecolor/_roughness/_normal PNGs (e.g. a scanned ground material). The default
HDRI is the courtyard studio light bundled with Blender. Cameras frame the asset bounds.
"""

import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--mesh", type=Path, required=True)
    parser.add_argument("--textures", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ground", type=Path)
    parser.add_argument("--hdri", type=Path)
    parser.add_argument("--hdri-rotation", type=float, default=110.0)
    parser.add_argument("--sun", type=float, default=3.0)
    parser.add_argument("--samples", type=int, default=256)
    parser.add_argument("--engine", choices=("eevee", "cycles"), default="eevee",
                        help="eevee (default): real-time, seconds per image; cycles: path traced, slow")
    parser.add_argument("--resolution", type=int, default=1600)
    parser.add_argument("--views", default="hero,top,detail")
    parser.add_argument("--background", default="0.035", help="linear grey value seen by the camera, or 'hdri'")
    parser.add_argument("--turntable", type=int, default=0, help="number of turntable frames (0 = none)")
    parser.add_argument("--turntable-size", type=int, default=512)
    parser.add_argument("--turntable-samples", type=int, default=16)
    return parser.parse_args(argv)


def log(message):
    print(f"[render_preview] {message}", flush=True)


def load_scene(path: Path):
    suffix = path.suffix.lower()
    if suffix == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path))
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    {".glb": bpy.ops.import_scene.gltf, ".gltf": bpy.ops.import_scene.gltf,
     ".fbx": bpy.ops.import_scene.fbx, ".obj": bpy.ops.wm.obj_import}[suffix](filepath=str(path))


def pbr_material(name, maps, uv_scale=1.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    mapping = None
    if uv_scale != 1.0:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = (uv_scale, uv_scale, 1)
        nt.links.new(tc.outputs["UV"], mapping.inputs[0])

    def tex(path, color=False):
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str(path), check_existing=True)
        if not color:
            node.image.colorspace_settings.name = "Non-Color"
        if mapping:
            nt.links.new(mapping.outputs[0], node.inputs[0])
        return node

    nt.links.new(tex(maps["basecolor"], True).outputs[0], bsdf.inputs["Base Color"])
    nt.links.new(tex(maps["roughness"]).outputs[0], bsdf.inputs["Roughness"])
    if maps.get("metallic"):
        nt.links.new(tex(maps["metallic"]).outputs[0], bsdf.inputs["Metallic"])
    if maps.get("normal"):
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex(maps["normal"]).outputs[0], nmap.inputs["Color"])
        nt.links.new(nmap.outputs[0], bsdf.inputs["Normal"])
    return mat


def find(folder: Path, channel: str):
    exact = folder / f"{channel}.png"
    if exact.is_file():
        return exact
    found = sorted(folder.glob(f"*_{channel}.png"))
    return found[0] if found else None


def setup_gpu(scene):
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        prefs.get_devices()
        if any(d.type == backend for d in prefs.devices):
            for device in prefs.devices:
                device.use = device.type == backend
            scene.cycles.device = "GPU"
            log(f"rendering on GPU ({backend})")
            return
    log("rendering on CPU")


def main():
    args = parse_args()
    for name in ("mesh", "textures", "out", "ground", "hdri"):
        value = getattr(args, name)
        if value is not None:
            setattr(args, name, value.resolve())
    load_scene(args.mesh)
    scene = bpy.context.scene
    meshes = [o for o in scene.objects if o.type == "MESH"]
    if not meshes:
        raise SystemExit("No mesh objects found")

    maps = {c: find(args.textures, c) for c in ("basecolor", "roughness", "metallic", "normal")}
    if not maps["basecolor"] or not maps["roughness"]:
        raise SystemExit(f"basecolor/roughness maps missing in {args.textures}")
    material = pbr_material("MAT_Preview", maps)
    for obj in meshes:
        obj.data.materials.clear()
        obj.data.materials.append(material)

    corners = [obj.matrix_world @ Vector(c) for obj in meshes for c in obj.bound_box]
    low = Vector((min(c.x for c in corners), min(c.y for c in corners), min(c.z for c in corners)))
    high = Vector((max(c.x for c in corners), max(c.y for c in corners), max(c.z for c in corners)))
    center, extent = (low + high) / 2, (high - low)
    radius = max(extent.length / 2, 0.01)

    if args.ground:
        bpy.ops.mesh.primitive_plane_add(size=radius * 60, location=(center.x, center.y, low.z))
        ground = bpy.context.active_object
        gmaps = {c: find(args.ground, c) for c in ("basecolor", "roughness", "normal")}
        ground.data.materials.append(pbr_material("MAT_Ground", gmaps, uv_scale=radius * 24))

    hdri = args.hdri or Path(bpy.utils.system_resource("DATAFILES", path="studiolights/world")) / "courtyard.exr"
    world = bpy.data.worlds.new("W_Preview")
    world.use_nodes = True
    nt = world.node_tree
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(str(hdri))
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Rotation"].default_value = (0, 0, math.radians(args.hdri_rotation))
    nt.links.new(tc.outputs["Generated"], mapping.inputs[0])
    nt.links.new(mapping.outputs[0], env.inputs[0])
    background = nt.nodes["Background"]
    nt.links.new(env.outputs[0], background.inputs[0])
    if args.background != "hdri":  # camera rays see flat grey, everything else the HDRI
        grey = float(args.background)
        flat = nt.nodes.new("ShaderNodeBackground")
        flat.inputs[0].default_value = (grey, grey, grey, 1.0)
        path = nt.nodes.new("ShaderNodeLightPath")
        mix = nt.nodes.new("ShaderNodeMixShader")
        out = nt.nodes["World Output"]
        nt.links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
        nt.links.new(background.outputs[0], mix.inputs[1])
        nt.links.new(flat.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
    scene.world = world

    if args.sun > 0:
        sun = bpy.data.objects.new("LGT_Sun", bpy.data.lights.new("LGT_Sun", "SUN"))
        sun.data.energy = args.sun
        sun.data.angle = math.radians(3)
        sun.rotation_euler = (math.radians(50), 0, math.radians(35))
        scene.collection.objects.link(sun)

    cam = bpy.data.objects.new("CAM_Preview", bpy.data.cameras.new("CAM_Preview"))
    cam.data.lens = 60
    scene.collection.objects.link(cam)
    scene.camera = cam
    if args.engine == "eevee":
        engines = [item.identifier for item in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
        scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
        eevee = scene.eevee
        eevee.taa_render_samples = min(args.samples, 64)
        for attr, value in (("use_raytracing", True), ("use_shadows", True), ("use_gtao", True)):
            if hasattr(eevee, attr):
                setattr(eevee, attr, value)
        log(f"rendering with {scene.render.engine}")
    else:
        setup_gpu(scene)
        scene.cycles.samples = args.samples
        scene.cycles.use_denoising = True
    scene.render.resolution_x = scene.render.resolution_y = args.resolution
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"

    distance = radius / math.tan(math.radians(17)) * 1.15
    views = {
        "hero": (Vector((0.62, -0.7, 0.32)).normalized() * distance, center),
        "top": (Vector((0.3, -0.42, 0.86)).normalized() * distance * 0.85, center + Vector((0, 0, extent.z * 0.35))),
        "detail": (Vector((0.75, -0.66, 0.1)).normalized() * distance * 0.33, center - Vector((0, 0, extent.z * 0.1))),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    for name in [v.strip() for v in args.views.split(",") if v.strip()]:
        offset, target = views[name]
        cam.location = target + offset
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = f"{args.out}_{name}.png"
        bpy.ops.render.render(write_still=True)
        log(f"{name} -> {scene.render.filepath}")

    if args.turntable > 0:
        pivot = bpy.data.objects.new("EMPTY_Turntable", None)
        pivot.location = center
        scene.collection.objects.link(pivot)
        # The pivot's world matrix must be current before parenting, or every mesh
        # shifts by the pivot's offset.
        bpy.context.view_layer.update()
        for obj in meshes:
            if obj.parent is None:
                world_matrix = obj.matrix_world.copy()
                obj.parent = pivot
                obj.matrix_world = world_matrix
        offset, target = views["hero"]
        cam.location = target + offset * 1.05
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        if args.engine == "cycles":
            scene.cycles.samples = args.turntable_samples
            scene.cycles.max_bounces = 4
        else:
            scene.eevee.taa_render_samples = max(8, args.turntable_samples)
        scene.render.resolution_x = scene.render.resolution_y = args.turntable_size
        frames = Path(f"{args.out}_turntable")
        frames.mkdir(parents=True, exist_ok=True)
        for i in range(args.turntable):
            pivot.rotation_euler = (0, 0, 2 * math.pi * i / args.turntable)
            bpy.context.view_layer.update()
            scene.render.filepath = str(frames / f"frame_{i:03d}.png")
            bpy.ops.render.render(write_still=True)
        log(f"turntable: {args.turntable} frames -> {frames}")


main()
