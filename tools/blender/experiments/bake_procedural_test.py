"""Experiment: author a procedural node-tree material and bake it to maps on the mesh UVs.

Run:
  blender -b --factory-startup -P tools/blender/experiments/bake_procedural_test.py -- \
      --mesh output/crate/crate.blend --out output/library_test/blender_bake [--size 512] [--samples 4]

Material "rusted metal": a ridged multifractal noise drives rust coverage, Voronoi F1
adds pitting, a Voronoi distance-to-edge adds crack-like seams, and a small Bump from noise
supplies height. Basecolor and roughness are baked with EMIT passes (one per channel).
Procedural coordinates use Object space, so the pattern is continuous across UV islands.
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np

import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--mesh", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--size", type=int, default=512)
    p.add_argument("--samples", type=int, default=4)
    return p.parse_args(argv)


def log(msg):
    print(f"[bake_procedural_test] {msg}", flush=True)


def new(nt, kind, **props):
    node = nt.nodes.new(kind)
    for key, value in props.items():
        setattr(node, key, value)
    return node


def link(nt, a, b):
    nt.links.new(a, b)


def ramp(nt, source, stops):
    node = new(nt, "ShaderNodeValToRGB")
    node.color_ramp.elements[0].position = stops[0][0]
    node.color_ramp.elements[0].color = stops[0][1]
    node.color_ramp.elements[1].position = stops[-1][0]
    node.color_ramp.elements[1].color = stops[-1][1]
    for pos, col in stops[1:-1]:
        el = node.color_ramp.elements.new(pos)
        el.color = col
    link(nt, source, node.inputs["Fac"])
    return node


def build_masks(nt):
    """Return (rust, pits, base_variation) float sockets plus the bump height socket."""
    coord = new(nt, "ShaderNodeTexCoord")
    mapping = new(nt, "ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (6.0, 6.0, 6.0)
    link(nt, coord.outputs["Object"], mapping.inputs["Vector"])

    ridged = new(nt, "ShaderNodeTexNoise", noise_dimensions="3D", noise_type="RIDGED_MULTIFRACTAL",
                 normalize=True)
    ridged.inputs["Scale"].default_value = 1.2
    ridged.inputs["Detail"].default_value = 6.0
    ridged.inputs["Roughness"].default_value = 0.6
    ridged.inputs["Lacunarity"].default_value = 2.2
    ridged.inputs["Offset"].default_value = 0.8
    ridged.inputs["Gain"].default_value = 1.5
    ridged.inputs["Distortion"].default_value = 0.4
    link(nt, mapping.outputs[0], ridged.inputs["Vector"])

    soft = new(nt, "ShaderNodeTexNoise", noise_dimensions="3D", noise_type="FBM", normalize=True)
    soft.inputs["Scale"].default_value = 0.8
    soft.inputs["Detail"].default_value = 5.0
    link(nt, mapping.outputs[0], soft.inputs["Vector"])

    # Coverage = soft cloud pushed by ridged structure, remapped with smoothstep.
    add = new(nt, "ShaderNodeMath", operation="ADD")
    link(nt, soft.outputs["Fac"], add.inputs[0])
    link(nt, ridged.outputs["Fac"], add.inputs[1])
    cover = new(nt, "ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    cover.inputs["From Min"].default_value = 0.85
    cover.inputs["From Max"].default_value = 1.25
    link(nt, add.outputs[0], cover.inputs["Value"])

    # Pitting: small voronoi cells, bright near cell centers.
    vor = new(nt, "ShaderNodeTexVoronoi", voronoi_dimensions="3D", feature="F1")
    vor.inputs["Scale"].default_value = 40.0
    link(nt, mapping.outputs[0], vor.inputs["Vector"])
    pits = new(nt, "ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    pits.inputs["From Min"].default_value = 0.35
    pits.inputs["From Max"].default_value = 0.05
    link(nt, vor.outputs["Distance"], pits.inputs["Value"])

    # Crack-like seams from distance to edge.
    edge = new(nt, "ShaderNodeTexVoronoi", voronoi_dimensions="3D", feature="DISTANCE_TO_EDGE")
    edge.inputs["Scale"].default_value = 5.0
    link(nt, mapping.outputs[0], edge.inputs["Vector"])
    cracks = new(nt, "ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    cracks.inputs["From Min"].default_value = 0.05
    cracks.inputs["From Max"].default_value = 0.0
    link(nt, edge.outputs["Distance"], cracks.inputs["Value"])

    # Rust amount: coverage, plus pits eat into clean areas, cracks add dark lines.
    rust = new(nt, "ShaderNodeMath", operation="ADD", use_clamp=True)
    pit_scaled = new(nt, "ShaderNodeMath", operation="MULTIPLY")
    pit_scaled.inputs[1].default_value = 0.35
    link(nt, pits.outputs[0], pit_scaled.inputs[0])
    link(nt, cover.outputs[0], rust.inputs[0])
    link(nt, pit_scaled.outputs[0], rust.inputs[1])
    return rust.outputs[0], cracks.outputs[0], soft.outputs["Fac"], mapping


def make_material(name, channel, size):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    rust, cracks, soft, mapping = build_masks(nt)

    if channel == "basecolor":
        metal = (0.56, 0.57, 0.58, 1.0)
        rust_dark = (0.12, 0.035, 0.012, 1.0)
        rust_mid = (0.38, 0.14, 0.04, 1.0)
        rust_col = ramp(nt, soft, [(0.3, rust_dark), (0.55, rust_mid), (0.8, (0.55, 0.25, 0.08, 1.0))])
        mix = new(nt, "ShaderNodeMix", data_type="RGBA")
        mix.inputs["A"].default_value = metal
        link(nt, rust_col.outputs["Color"], mix.inputs["B"])
        link(nt, rust, mix.inputs["Factor"])
        dark = new(nt, "ShaderNodeMix", data_type="RGBA")
        dark.inputs["B"].default_value = (0.02, 0.012, 0.008, 1.0)
        link(nt, mix.outputs["Result"], dark.inputs["A"])
        scale = new(nt, "ShaderNodeMath", operation="MULTIPLY")
        scale.inputs[1].default_value = 0.8
        link(nt, cracks, scale.inputs[0])
        link(nt, scale.outputs[0], dark.inputs["Factor"])
        result = dark.outputs["Result"]
    else:  # roughness: clean metal 0.35, rust 0.9
        mix = new(nt, "ShaderNodeMix", data_type="FLOAT")
        mix.inputs["A"].default_value = 0.35
        mix.inputs["B"].default_value = 0.9
        link(nt, rust, mix.inputs["Factor"])
        result = mix.outputs["Result"]

    emit = new(nt, "ShaderNodeEmission")
    out = new(nt, "ShaderNodeOutputMaterial")
    link(nt, result, emit.inputs["Color"])
    link(nt, emit.outputs[0], out.inputs["Surface"])
    return mat


def make_bump_height_material(size):
    """Height from noise through the Bump node chain is a shading effect; bake normal instead."""
    mat = bpy.data.materials.new("M_bump")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    coord = new(nt, "ShaderNodeTexCoord")
    mapping = new(nt, "ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (6.0, 6.0, 6.0)
    link(nt, coord.outputs["Object"], mapping.inputs["Vector"])
    noise = new(nt, "ShaderNodeTexNoise", noise_dimensions="3D", noise_type="FBM", normalize=True)
    noise.inputs["Scale"].default_value = 18.0
    noise.inputs["Detail"].default_value = 8.0
    link(nt, mapping.outputs[0], noise.inputs["Vector"])
    bump = new(nt, "ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.8
    bump.inputs["Distance"].default_value = 0.02
    link(nt, noise.outputs["Fac"], bump.inputs["Height"])
    bsdf = new(nt, "ShaderNodeBsdfPrincipled")
    link(nt, bump.outputs["Normal"], bsdf.inputs["Normal"])
    out = new(nt, "ShaderNodeOutputMaterial")
    link(nt, bsdf.outputs[0], out.inputs["Surface"])
    return mat


def bake(objects, size, name, bake_type, material, extra=None):
    img = bpy.data.images.new(name, size, size, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    node = material.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = img
    material.node_tree.nodes.active = node
    for obj in objects:
        obj.data.materials.clear()
        obj.data.materials.append(material)
    t0 = time.perf_counter()
    kwargs = dict(type=bake_type, margin=16, margin_type="EXTEND")
    if extra:
        kwargs.update(extra)
    bpy.ops.object.bake(**kwargs)
    dt = time.perf_counter() - t0
    log(f"{name}: bake {dt:.2f}s")
    px = np.empty(size * size * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    return px.reshape(size, size, 4)[::-1, :, :3].copy(), dt


def srgb_encode(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def save8(path, rgb):
    """Write an 8-bit PNG through a Blender image (display values, no color management)."""
    h, w, _ = rgb.shape
    img = bpy.data.images.new("out", w, h, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    rgba = np.concatenate([np.clip(rgb, 0, 1), np.ones((h, w, 1), np.float32)], axis=2)[::-1]
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()


def main():
    args = parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    t_start = time.perf_counter()
    bpy.ops.wm.open_mainfile(filepath=str(args.mesh.resolve()))
    scene = bpy.context.scene
    objects = [o for o in scene.objects if o.type == "MESH"]
    log(f"{len(objects)} mesh objects, size {args.size}")
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = args.samples
    scene.cycles.use_denoising = False
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]

    timings = {}
    base, timings["basecolor"] = bake(objects, args.size, "basecolor", "EMIT",
                                      make_material("M_rust_base", "basecolor", args.size))
    rough, timings["roughness"] = bake(objects, args.size, "roughness", "EMIT",
                                       make_material("M_rust_rough", "roughness", args.size))
    normal, timings["normal"] = bake(objects, args.size, "normal", "NORMAL",
                                     make_bump_height_material(args.size),
                                     extra={"normal_space": "TANGENT"})
    save8(args.out / "basecolor.png", srgb_encode(base))
    save8(args.out / "roughness.png", np.repeat(rough[:, :, :1], 3, axis=2))
    save8(args.out / "normal.png", normal)
    total = time.perf_counter() - t_start
    log(f"timings {timings}; total incl. load {total:.2f}s")


main()
