"""Render look-dev previews of a textured asset in Cycles, headless.

Run:
  blender -b --factory-startup -P tools/blender/render_preview.py -- \
      --mesh <file.blend|.glb|.fbx|.obj> --textures <dir> --out <prefix> \
      [--ground <dir>] [--hdri <file.exr> | --hdri neutral] [--engine eevee|cycles] [--samples 256] [--resolution 1600] \
      [--views hero,top,detail] [--hdri-rotation 110] [--sun 3.0] \
      [--background 0.035 | --background hdri] [--turntable 36 --turntable-size 512] \
      [--orbit 35,145,215,325 --orbit-height 0.3] [--low-light hero,orbit_215]

The HDRI lights the asset; the camera sees a flat dark grey background unless
--background hdri is given. --turntable N also renders N light frames (16 samples,
denoised) of the asset turning once around its up axis into <prefix>_turntable/; turn them
into a GIF with tools/turntable_gif.py.

<dir> holds basecolor.png, roughness.png, metallic.png and normal.png (OpenGL) as written by
tools/layer_composite.py; every mesh object gets that material. For an asset with several
texture sets, <dir> can instead hold one folder per material name (<dir>/<material>/basecolor.png
...); each material slot then gets its own maps, and a material whose folder holds an
opacity.png, or whose name contains "glass", renders as tinted glass. --orbit renders extra
views from these azimuths in degrees (0 = +X, counter-clockwise from above) around the asset.
--low-light renders some of the views a second time as <prefix>_<view>_low.png, lit low from the
sides and behind: wrinkles, dents, grain and gloss marks that the other lights hide show there.
--ground takes a folder with *_basecolor/_roughness/_normal PNGs (e.g. a scanned ground material).
The default HDRI is the courtyard studio light bundled with Blender: warm, black plastic turns brown
in it. Judge colors with --hdri neutral. Cameras frame the asset bounds.
"""

import argparse
import math
import sys
from pathlib import Path

import numpy as np  # before bpy

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vtd_maps import find_map  # noqa: E402


# The lights of --low-light: (degrees around the object from the camera, energy), their height over the
# horizon and their width in degrees, and the strength of the sky under them.
LOW_LIGHTS, LOW_HEIGHT, LOW_WIDTH, LOW_SKY = ((110, 2.0), (-110, 2.0), (180, 1.2)), 18, 30, 0.15


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--mesh", type=Path, required=True)
    parser.add_argument("--textures", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ground", type=Path)
    parser.add_argument("--hdri", type=Path, help="an .exr, or 'neutral' for an even grey sky with no colour cast")
    parser.add_argument("--hdri-rotation", type=float, default=110.0)
    parser.add_argument("--sun", type=float, default=3.0)
    parser.add_argument("--hdri-strength", type=float, default=1.0,
                        help="HDRI light strength. Metals only reflect the environment, so with a dim HDRI and a "
                             "strong sun a fully metallic texture set renders near black next to painted ones")
    parser.add_argument("--compare", action="store_true",
                        help="lighting for comparing texture sets side by side: brighter HDRI, softer sun "
                             "(--hdri-strength 2.5 --sun 1.2) so metal and paint get comparable light")
    parser.add_argument("--samples", type=int, default=256)
    parser.add_argument("--engine", choices=("eevee", "cycles"), default="eevee",
                        help="eevee (default): real-time, seconds per image; cycles: path traced, slow")
    parser.add_argument("--resolution", type=int, default=1600)
    parser.add_argument("--views", default="hero,top,detail")
    parser.add_argument("--background", default="0.035", help="linear grey value seen by the camera, or 'hdri'")
    parser.add_argument("--turntable", type=int, default=0, help="number of turntable frames (0 = none)")
    parser.add_argument("--turntable-size", type=int, default=512)
    parser.add_argument("--turntable-samples", type=int, default=16)
    parser.add_argument("--orbit", default="", help="comma separated azimuths for orbit_<deg> views")
    parser.add_argument("--orbit-height", type=float, default=0.3, help="camera elevation as sin of the angle")
    parser.add_argument("--low-light", default="", metavar="VIEWS",
                        help="comma separated views to render once more as <view>_low, under lights that graze the object from the "
                             "sides and behind: relief and gloss show, colors hardly")
    parser.add_argument("--lens", type=float, default=60.0)
    parser.add_argument("--margin", type=float, default=1.15, help="camera distance over the bounding sphere fit (lower = closer)")
    parser.add_argument("--width", type=int, default=0, help="image width (default: square)")
    args = parser.parse_args(argv)
    if args.compare:
        if "--hdri-strength" not in argv:
            args.hdri_strength = 2.5
        if "--sun" not in argv:
            args.sun = 1.2
    return args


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


def pbr_material(name, maps, uv_scale=1.0, glass=False):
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
    if maps.get("roughness"):
        nt.links.new(tex(maps["roughness"]).outputs[0], bsdf.inputs["Roughness"])
    else:
        # Roughness map ignored as broken: a neutral satin value keeps the render readable.
        bsdf.inputs["Roughness"].default_value = 0.5
    if maps.get("metallic"):
        nt.links.new(tex(maps["metallic"]).outputs[0], bsdf.inputs["Metallic"])
    if maps.get("normal"):
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex(maps["normal"]).outputs[0], nmap.inputs["Color"])
        nt.links.new(nmap.outputs[0], bsdf.inputs["Normal"])
    if glass:
        # Thin tinted glass: mostly transmissive, dirt (opacity map or dark base colour) stays solid.
        bsdf.inputs["Transmission Weight"].default_value = 1.0
        bsdf.inputs["IOR"].default_value = 1.45
        if maps.get("opacity"):
            invert = nt.nodes.new("ShaderNodeMath")
            invert.operation = "SUBTRACT"
            invert.inputs[0].default_value = 1.0
            nt.links.new(tex(maps["opacity"]).outputs[0], invert.inputs[1])
            nt.links.new(invert.outputs[0], bsdf.inputs["Transmission Weight"])
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
    return mat


def find_maps(folder: Path, channels: tuple) -> dict:
    """The file of each channel, by the names every tool shares (vtd_maps.NAMES)."""
    maps = {c: find_map(folder, c) for c in channels}
    # A roughness map white everywhere is a broken download (Poly Haven's ammo_box, its metallic map
    # too): it renders the asset as a black, fully metallic, fully matte box. A white metallic map alone
    # is an object all of metal, like a brass pot.
    if maps.get("roughness") and flat_white(maps["roughness"]):
        for channel in ("roughness", "metallic"):
            if maps.get(channel) and flat_white(maps[channel]):
                log(f"WARNING {maps[channel]}: flat white {channel} map ignored (broken or placeholder file)")
                maps[channel] = None
    return maps


def flat_white(path: Path) -> bool:
    img = bpy.data.images.load(str(path))
    img.colorspace_settings.name = "Non-Color"
    pixels = np.empty(img.size[0] * img.size[1] * 4, np.float32)
    img.pixels.foreach_get(pixels)
    bpy.data.images.remove(img)
    return float(pixels[0::4].min()) > 0.99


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


def low_light(scene, offset) -> list:
    """Three wide soft lights, low beside and behind the object as the camera sees it, the way a product
    photographer lights leather or metal: light that grazes a surface shows its relief and every change
    of gloss, which an even light hides. They turn with the camera, so every view, and both texture sets
    of a comparison, get the same light."""
    lights, height = [], math.radians(LOW_HEIGHT)
    for azimuth, energy in LOW_LIGHTS:
        around = math.atan2(offset.y, offset.x) + math.radians(azimuth)
        light = bpy.data.objects.new("LGT_Low", bpy.data.lights.new("LGT_Low", "SUN"))
        light.data.energy, light.data.angle = energy, math.radians(LOW_WIDTH)
        shines = -Vector((math.cos(height) * math.cos(around), math.cos(height) * math.sin(around), math.sin(height)))
        light.rotation_euler = shines.to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(light)
        lights.append(light)
    return lights


def main():
    args = parse_args()
    for name in ("mesh", "textures", "out", "ground", "hdri"):
        value = getattr(args, name)
        if value is not None and str(value) != "neutral":
            setattr(args, name, value.resolve())
    load_scene(args.mesh)
    scene = bpy.context.scene
    meshes = [o for o in scene.objects if o.type == "MESH"]
    if not meshes:
        raise SystemExit("No mesh objects found")

    channels = ("basecolor", "roughness", "metallic", "normal", "opacity")
    per_material = {m.name: args.textures / m.name for m in bpy.data.materials
                    if (args.textures / m.name).is_dir() and find_map(args.textures / m.name, "basecolor")}
    if per_material:
        built = {}
        for name, folder in per_material.items():
            maps = find_maps(folder, channels)
            glass = bool(maps["opacity"]) or "glass" in name.lower()
            built[name] = pbr_material(f"MAT_{name}", maps, glass=glass)
            log(f"{name}: maps from {folder}{' (glass)' if glass else ''}")
        for obj in meshes:
            for slot in obj.material_slots:
                if slot.material and slot.material.name in built:
                    slot.material = built[slot.material.name]
        missing = {s.material.name for o in meshes for s in o.material_slots
                   if s.material and not s.material.name.startswith("MAT_")}
        if missing:
            log(f"no maps for: {', '.join(sorted(missing))}")
    else:
        maps = find_maps(args.textures, channels)
        if not maps["basecolor"]:
            raise SystemExit(f"basecolor map missing in {args.textures}")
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
        gmaps = find_maps(args.ground, ("basecolor", "roughness", "normal"))
        ground.data.materials.append(pbr_material("MAT_Ground", gmaps, uv_scale=radius * 24))

    hdri = args.hdri or Path(bpy.utils.system_resource("DATAFILES", path="studiolights/world")) / "courtyard.exr"
    world = bpy.data.worlds.new("W_Preview")
    world.use_nodes = True
    nt = world.node_tree
    background = nt.nodes["Background"]
    if str(hdri) == "neutral":
        # Even grey sky: no colour cast. The courtyard HDRI turned the rack's olive frame gold
        # and its steel shelves blue (15/12); judge colours against a photo under this light.
        background.inputs[0].default_value = (0.6, 0.6, 0.6, 1.0)
    else:
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(str(hdri))
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Rotation"].default_value = (0, 0, math.radians(args.hdri_rotation))
        nt.links.new(tc.outputs["Generated"], mapping.inputs[0])
        nt.links.new(mapping.outputs[0], env.inputs[0])
        nt.links.new(env.outputs[0], background.inputs[0])
    background.inputs["Strength"].default_value = args.hdri_strength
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

    sun = bpy.data.objects.new("LGT_Sun", bpy.data.lights.new("LGT_Sun", "SUN"))
    sun.data.energy = args.sun
    sun.data.angle = math.radians(3)
    sun.rotation_euler = (math.radians(50), 0, math.radians(35))
    scene.collection.objects.link(sun)

    cam = bpy.data.objects.new("CAM_Preview", bpy.data.cameras.new("CAM_Preview"))
    cam.data.lens = args.lens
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
    scene.render.resolution_x = args.width or args.resolution
    scene.render.resolution_y = args.resolution
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"

    # Fit the bounding sphere in the narrower side of the frame.
    sensor_half = math.atan(18.0 / args.lens * min(1.0, args.resolution / (args.width or args.resolution)))
    distance = radius / math.tan(sensor_half) * args.margin
    views = {
        "hero": (Vector((0.62, -0.7, 0.32)).normalized() * distance, center),
        "top": (Vector((0.3, -0.42, 0.86)).normalized() * distance * 0.85, center + Vector((0, 0, extent.z * 0.35))),
        "detail": (Vector((0.75, -0.66, 0.1)).normalized() * distance * 0.33, center - Vector((0, 0, extent.z * 0.1))),
    }
    for azimuth in [float(a) for a in args.orbit.split(",") if a.strip()]:
        a, h = math.radians(azimuth), args.orbit_height
        flat = math.sqrt(max(0.0, 1 - h * h))
        views[f"orbit_{azimuth:g}"] = (Vector((flat * math.cos(a), flat * math.sin(a), h)) * distance, center)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    names = [v.strip() for v in args.views.split(",") if v.strip()]
    names += [n for n in views if n.startswith("orbit_")]
    low = [v.strip() for v in args.low_light.split(",") if v.strip()]
    if unknown := [n for n in names + low if n not in views]:
        raise SystemExit(f"no view named {', '.join(unknown)} (there are {', '.join(views)})")
    for name, ending in [(n, "") for n in names] + [(n, "_low") for n in low]:
        offset, target = views[name]
        cam.location = target + offset
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        lights = low_light(scene, offset) if ending else []
        sun.hide_render = bool(lights)
        background.inputs["Strength"].default_value = LOW_SKY if lights else args.hdri_strength
        scene.render.filepath = f"{args.out}_{name}{ending}.png"
        bpy.ops.render.render(write_still=True)
        log(f"{name}{ending} -> {scene.render.filepath}")
        for light in lights:
            bpy.data.objects.remove(light)
    sun.hide_render, background.inputs["Strength"].default_value = False, args.hdri_strength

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
