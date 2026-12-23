"""Composite PBR material layers through masks into final texture maps.

A JSON recipe lists layers from bottom to top. Each layer is a library material, a set of
scanned/photo texture maps or a flat fill, optionally limited by a mask. Per layer, base
color, roughness, metallic, height and the material's own normal (microsurface) are
blended. The final normal combines the blended material normals with a normal derived from
the composite height (chips, layer edges) using reoriented normal mapping. An ORM texture
is packed with `vtd pbr pack-orm`.

Recipe keys:
  size, ambient_occlusion, height_normal_strength (default 6.0)
  base_normal                 the mesh's own tangent normal map (OpenGL; "base_normal_directx":
                              true for DirectX), e.g. baked from a high-poly: kept under every
                              layer, so retexturing a game-ready asset keeps its bolts and vents
  bbox_size                   [x, up, depth] meters of the baked mesh bounds. Optional when the
                              maps folder has mesh_info.json (bake_mesh_maps.py writes it).
  maps                        mesh map folder (position, world_space_normals, ...); needed by
                              "noise" masks. Default: "maps" next to the recipe.
  wear                        global wear intensity: "none" | "light" (default) | "medium" |
                              "heavy", or a number 0-1, or per effect {"default": "light",
                              "rust": "medium", "dirt": "heavy"}. "medium" leaves every mask as
                              authored (how recipes looked before this key existed); "light"
                              keeps only the strongest, most plausible wear. Layers are tagged
                              with an effect (chips, wear, rust, dirt, dust, fade, scratches,
                              stains) by their "effect" key or by the preset their mask uses;
                              a layer with "intensity": false is never scaled.
  microsurface                true (default): each top-level layer gets the relief that
                              library/microsurface.json gives its material or wear effect
                              (scratches, dirt, dust, stains, fade, polished wear: none, so they
                              are roughness and color only; paint 0.25, plastic 0.15, machined
                              steel 0.15, rust 0.6...). false keeps every layer's relief as
                              drawn; {"materials": {"plastic": 0.4}, "effects": {"chips": 1}}
                              overrides entries.
  physical_scale              true (default): presets and noise keep their real size in meters
                              on any object. A preset tuned on a 1.6 m prop gets the same
                              centimeter-sized patches on a 9 m machine instead of patches 6x
                              bigger, and pixel radii follow the texel size, so 1K and 2K maps
                              look alike. Objects up to 1.6 m with 2.5 mm texels are unchanged.
                              Noise detail finer than two texels is dropped (no speckle).
  material_classes            {"M_Hose_01": "rubber", "*Hoses*#3c3f42": "rubber", "#dadddf":
                              "chrome", ...}: patterns (later ones win) over the material, the
                              object and, with a color-id bake, the id color; overrides the automatic material
                              classes (from material_id.png and material_ids.json, written by
                              bake_mesh_maps.py; see tools/vtd_regions.py for the classes)
  material_rules              per class and effect, overrides library/material_rules.json:
                              {"rubber": {"rust": 0, "dirt": 1}}. 0 = never, 1 = full, a
                              fraction, or "runoff" (only as residue next to a class that has
                              it, e.g. rust dust on a hose resting on rusty steel). {} disables
                              every rule. "metallic": false keeps a class non-metallic.
  ground_m                    height of the ground in meters from the bottom of the bounds
                              (default 0: the lowest point). Used by the "height" mask source.
  antialias                   true (default): mask "levels" never cut harder than the texel size,
                              so low resolution masks get smooth instead of stair-stepped edges.
  layers[]:
    name                      unique label
    material | textures | fill
                              material: id of a procedural material in library/materials/
                              (`"params": {...}` overrides its params; tint, saturation,
                              brightness, part_variation also apply)
                              textures: "scan:<id>" (library/scans.json, cached download;
                              "scan_res" picks 1k/2k/4k) or a folder of scanned/photo maps
                              named basecolor, roughness,
                              normal (OpenGL), height, ao (.png/.jpg), e.g. fetch_material.py output
                              fill: {"basecolor": [r,g,b], "roughness": x, "metallic": x, "height": x}
    uv_rotate                 textures: 0/90/180/270, turns the texture (and its normals) on the
                              UVs, e.g. so wood grain runs along U
    part_offset               textures: name of a per-part id map in the maps folder (bake with
                              --attribute part_id); every part reads the texture at its own random
                              offset, so no two boards share the same grain
    part_variation            {"map": "part_id", "brightness": 0.12, "saturation": 0.1,
                              "roughness": 0.05}: per-part random shifts (real boards never match)
    height_from_color         textures without height: build height from the color's detail
    strips                    textures of side-by-side planks (grain along the texture's V):
                              every board of the mesh gets one whole scanned plank, never a
                              gap or end joint across it. {"count": planks across the texture,
                              "first": U of the first gap (0-1), "texture_meters": width of the
                              texture, "uv_meters": meters per 0-1 UV, "face_map": per-face id
                              map, "part_map": per-part id map, "joint_threshold": 0.03,
                              "grain": "v" (default) or "u" when the planks run along the
                              texture's U, "edges": [plank gaps along the other axis, 0-1,
                              may pass 1 for a plank that wraps] instead of count/first,
                              "along_range": [lo, hi] usable stretch along the grain, in
                              the texture's own U or V, instead of joint detection}.
                              The mesh UVs must run along each board's grain (U = length).
    tile                      int or [u, v] repeats of the material over 0-1 UV
    detile                    true or {"seed": n, "rotate": bool, "cell": repeats}: stochastic
                              hex tiling, removes visible repetition of tiled materials. Use
                              rotate only for materials without direction (no brushing/grain).
    roughness_remap           [min, max]: rescales the material roughness into a physical range
    normal_strength           scales the layer's normal and height relief (0 = roughness and color only);
                              "relief" is the same key. Unset, library/microsurface.json decides
                              for top-level layers: wear effects such as scratches, dirt and stains
                              get none, smooth materials (paint, plastic, machined metal) a little
    height_offset             added to the layer height (negative = chipped below paint)
    height_edge               "soft" (default): height blends through a softened mask, so a
                              dirt or stain edge never draws a ridge in the normal map;
                              "sharp" for real steps (paint chips, cuts, scratches)
    opacity                   0-1
    only | except             material selection: a class ("rubber"), a material name pattern
                              ("M_Hose*"), a list, or {"class": [...], "name": [...]}. The layer
                              is hard clipped to (or kept off) those materials, so a lamp's
                              paint never leaks past the lamp's own mesh.
    effect                    wear category of the layer (see "wear"); "base" for a layer that
                              is a material, not wear. Presets set it automatically.
    rules                     false: ignore the per-material rules for this layer
    intensity                 false: ignore the global wear intensity for this layer
    decal                     instead of material/textures/fill: an RGBA image projected in 3D
                              (see tools/vtd_decals.py for the keys). Wear above ages it.
    halo                      {"fringe_mm", "fringe", "granular", "width_mm", "adjust", "noise",
                              "lip_mm", "lip"}: soft transition around a hard-edged layer
                              (paint chips): the chip material crumbles out in grains, the
                              paint near it turns darker, greyer and rougher, and its edge
                              gets a small step. See apply_halo. Measured on Poly Haven maps.
    mask                      a mask spec (below), or a path with the legacy keys mask_invert,
                              mask_levels, mask_blur, mask_channel
    mask_ops                  [{"op": "multiply"|..., ...spec}] applied after the mask spec
    adjust                    {"saturation": -0.5, "brightness": 0.08, "contrast", "hue",
                              "tint": [r, g, b], "roughness": 0.15, "metallic"}: instead of
                              painting a colour, shifts what is already there inside the mask
                              (UV fading, chalking, yellowing, greying wood, darkening grime)
    detail                    {"source": "grunge", "name": "dust", ..., "color": 0.3,
                              "roughness": 0.1, "height": 0.02}: fine structure inside the
                              layer (grain of dirt, dust clumps, grime). Use it on every dirt,
                              dust and grime fill: a flat fill reads as blur up close.
                              A list of such dicts applies each in turn (color from a soft
                              mottle, roughness and height from per-texel grain).
    soften                    dirt, dust and stain layers ("effect" dirt, dust, stains, or their
                              presets) get a soft edge with detail by default (MaskContext.soften,
                              width 48 px of a 2048 map): real dirt fades out over a few
                              centimeters and keeps its grain in the fade (rule 37). A dict
                              {"width", "detail", "scale", "keep", "seed"} tunes it, false turns
                              it off; "edge": "crisp" keeps a hard outline (splash dots, chalk
                              marks, drips with a dried rim). Top-level "dirt_soften" sets the
                              default for a whole recipe (false = off).
    blend                     how the layer lands on each channel (Painter's per-channel blend
                              modes). A mode for every channel ("multiply"), or a dict per
                              channel {"basecolor": "multiply", "roughness": "add", "height":
                              "add", "metallic": "none"}. Modes: normal (default, mix by the
                              mask), multiply, screen, overlay, soft_light, add, subtract
                              (add/subtract work around 0.5 for roughness, height and color:
                              a value of 0.5 changes nothing), darken, lighten, replace (the
                              layer's value wherever the mask is above 0) and none (the
                              channel is left alone; "channels": [...] keeps only the listed
                              channels, the others get none).
    height_blend              {"contrast": 0.7, "offset": 0.0} or {"level": 0.45, ...}: the
                              mask only keeps the texels where the layer stands above what is
                              below it (Designer's Height Blend). With "level" the layer is a
                              flat surface at that height (mud or water filling the low parts,
                              between treads and in dents); otherwise its own height is
                              compared with the stack's. contrast 0 = a soft 0.1 ramp, 1 = a
                              hard cut; offset raises the layer. Set "invert" to keep the
                              opposite side (dust sitting on the high parts).
    crisp                     0-1 (per layer, or top-level "crisp" for every layer of a recipe
                              built by vtd_prop.py; default 0): breaks every soft transition
                              of the mask with crisp noise (crisp_transition), so a gradient
                              never reads as blur. Layers inside library materials use
                              MATERIAL_CRISP. Grunges can follow the wood grain with
                              "direction": "grain" (maps/grain_dir.png from vtd_prop.py).

Mask spec (every key optional except the source):
  "source": path | "map:<name>" | "noise" | "grunge" | "preset" | "streaks" | "crease" | "layer:<name>"
             | "stack:<channel>" | another spec
             ("mask" is accepted as an alias of "source"). "map:curvature" reads
             <maps>/curvature.png from the recipe's maps folder.
  grunge only: "name" (see `python tools/vtd_grunge.py`), "scale", "seed" and the grunge's
              own params. Evaluated in 3D meters on the position map: no tiling, no seams.
  preset only: "name" of library/masks/<name>.json and "params": {...}.
  noise only: "scale": float or [x, up, depth] cells across the object (in physical mode:
              across a 1.6 m object, so features keep their size in meters), or "size_m":
              feature size in meters; "octaves" (5), "gain" (0.5), "seed". Evaluated in 3D
              on the position map: no tiling, no seams.
  "height" source: 1 near the ground, fading upward. "range_m": [full, zero] meters above
              the ground, or "full"/"zero" as fractions of the object's height with
              "max_m" capping them in meters (ground dirt reaches ~1 m on a tall machine).
              "per": "part" (material regions) or "island" measures the band inside each part
              instead of the whole object: stains running down a pot's body from its rim
              (rule 50) take {"source": "height", "per": "part", "full": 0.15, "zero": 0.8,
              "invert": true}.
  "crease" source: thin lines along the creases of the relief (the foot of a stamped panel,
              both feet of a groove, a fold), found in the curvature map by a line test
              that drops dents and paint texture. "side": step (default: both sides of a
              stamped step, where dirt gathers) | concave (only the foot) | convex (the
              ridge, where paint wears) | both; "width" px of the soft
              line (6); "scale" (16), "length" (64), "texture" (2.0), "threshold". Use it
              for cavity dirt and crease wear instead of a blurred curvature or AO band
              (rule 38).
  "material" source: 1 on the selected materials ("select": same as a layer's "only").
  "decal" source: the coverage of a decal spec (e.g. to keep dirt off a fresh sticker).
  "layer:<name>" source (an anchor): the final mask of an earlier layer of the same stack,
              after its intensity, material rules and crisp edge, so dirt can gather in the
              chips that were actually painted, rust can grow out of them and a stain can
              stop where a sticker is. "layer:<name>" must name a layer above this one.
  "stack:<channel>" source: the stack as it stands before this layer: "stack:height" (the
              height so far, 0-1), "stack:roughness", "stack:metallic", "stack:luminance"
              (basecolor brightness). E.g. dust on the high points of the chipped paint
              ({"source": "stack:height", "levels": [0.5, 0.6]}).
  "channel": "r"|"g"|"b"     e.g. "g" of world_space_normals = up-facing amount
  "warp": {"amount": a, "scale": s, "seed": n}   breaks the mask edge with 3D noise added
                             before the levels (a / 40 = value swing; 8-16 typical). It is
                             continuous across UV seams and only moves the soft edge.
  "wobble": 0.03             map:position only (default 0.03 = 3 % of the bounding box):
                             bends the position plane with 3D noise so region bands never
                             cut a straight line across tubes, rims and panels. 0 = off.
  "blur": px, "invert": bool, "levels": [low, high] ([high, low] reversed = a falling ramp), "gamma": g,
  "grow": px                 spreads the mask out (rust creeping from chips)
  "breakup": {"amount": 0.35, "spread": 16, "scale": 20, "detail": 0.6, "seed": 0}
                             runs before the levels (spread in px of a 2048 map, scaled with size): spreads the mask into a gradient
                             around itself and shifts it with large + fine 3D noise, so wear
                             and dirt spread into the surface in places, retreat in others
                             and get a jagged border. Use it for every wear, chip and dirt
                             mask built from curvature or AO; a grunge multiplied on top
                             only cuts pieces out of a strip that still follows the edge.
  "edge_falloff": px         1 at the inside edge of the mask, fading to 0 px inward: dirt
                             and rust that collect where a flat panel meets a wall or a
                             fitting (drum lid against its rim, floor against walls)
  "border": px               keeps only a soft band along the mask's edge: tide lines of
                             dried puddles, rings of stains
  "soften": {"width": 24, "detail": 0.6, "scale": 30, "keep": 1.0, "seed": 0}
                             runs last (width in px of a 2048 map): a soft fade around the mask
                             with grain inside the fade, never a plain blur. The fade is
                             centred on the old edge, thin lines keep their strength ("keep"),
                             and the inside keeps its own texture. Dirt layers get it by default.
  "ops": [{"op": ..., ...spec}]  combine fields BEFORE this spec's levels, e.g. noise
                             averaged with an edge_falloff so puddles form near the rim
  "source": "streaks": run-off below emitters (rust from nails and brackets, dirt from
              ledges), in 3D on the position map so "down" is the real down on every face.
              "from": spec of the emitter pixels (e.g. nail heads), "length", "width" (meters,
              the streak widens with distance), "depth" (max distance from the emitter's surface,
              meters), "falloff" (gamma along the length, 1.5), "grid" (emitter merge step, m),
              "erode" (px removed from the emitter mask border, default 2).
              Needs the recipe's "bbox_size": [x, up, depth] meters of the baked mesh.
Ops: multiply, max, min, subtract, add, screen, average.
Order: source, channel, ops, warp, blur, invert, levels, gamma, grow, edge_falloff, border, soften.
Paths are relative to the recipe file.

Usage: python tools/layer_composite.py recipe.json --out <dir> [--vtd <vtd executable>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vtd_common import default_vtd  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_fast  # noqa: E402
import vtd_scans  # noqa: E402
import vtd_regions  # noqa: E402
import vtd_decals  # noqa: E402

LIBRARY = Path(__file__).resolve().parent.parent / "library"
MATERIAL_CRISP = 0.5  # grain on the soft mask edges inside library materials (crisp_transition)
from vtd_image import fbm3, hex_detile, load_rgb, sample_wrap, uv_grid  # noqa: E402

CACHE_VERSION = 1  # raise when compositing code changes what a cached material looks like
CHANNELS = ("basecolor", "roughness", "metallic", "height", "normal")


def log(message: str) -> None:
    print(f"[layer_composite] {message}", file=sys.stderr)


def run(command: list[str]) -> str:
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"{' '.join(command[:3])} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


# ---------------------------------------------------------------- image helpers
def load(path: Path, color: bool, channel: str | None = None) -> np.ndarray:
    if channel:  # full 16-bit precision for baked maps (position thresholds need it)
        image = Image.open(path)
        return load_rgb(path, image.size[0])[..., "rgb".index(channel)]
    image = Image.open(path)
    if color:
        if image.mode.startswith("I;16") or image.mode == "I":
            gray = np.asarray(image, dtype=np.float32) / 65535.0
            return np.repeat(gray[..., None], 3, axis=2)
        return np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
    if image.mode.startswith("I;16") or image.mode == "I":
        return np.asarray(image, dtype=np.float32) / 65535.0
    return np.asarray(image.convert("L"), dtype=np.float32) / 255.0


def resize(data: np.ndarray, size: int) -> np.ndarray:
    if data.shape[0] == size and data.shape[1] == size:
        return data
    if data.ndim == 3:
        return np.stack([resize(data[..., c], size) for c in range(data.shape[2])], axis=2)
    return np.asarray(Image.fromarray(data.astype(np.float32)).resize((size, size), Image.BILINEAR),
                      dtype=np.float32)


def tile(data: np.ndarray, repeat, size: int) -> np.ndarray:
    rx, ry = (repeat, repeat) if isinstance(repeat, (int, float)) else repeat
    rx, ry = max(1, int(rx)), max(1, int(ry))
    reps = (ry, rx, 1) if data.ndim == 3 else (ry, rx)
    return resize(np.tile(data, reps), size)


def _box_blur_axis(data: np.ndarray, radius: int, axis: int) -> np.ndarray:
    """Edge-clamped running mean along one axis (cumulative sums, sliced views)."""
    pad = [(0, 0), (0, 0)]
    pad[axis] = (radius + 1, radius)
    cumsum = np.cumsum(np.pad(data, pad, mode="edge"), axis=axis, dtype=np.float64)
    width = 2 * radius + 1
    if axis == 0:
        upper, lower = cumsum[width:], cumsum[:-width]
    else:
        upper, lower = cumsum[:, width:], cumsum[:, :-width]
    return ((upper - lower) / width).astype(np.float32)


_BLUR_THREADS = max(1, min(8, os.cpu_count() or 1))


def box_blur(data: np.ndarray, radius: int) -> np.ndarray:
    if radius < 1:
        return data
    if vtd_fast.AVAILABLE and data.ndim == 2:
        return vtd_fast.box_blur(data, radius)
    if data.ndim != 2 or data.shape[0] < 256 or _BLUR_THREADS == 1:
        out = data
        for axis in (0, 1):
            out = _box_blur_axis(out, radius, axis)
        return out
    # Without numba: each pass splits the other axis into bands that run in threads
    # (numpy's cumsum releases the GIL), so all cores work on large maps.
    from concurrent.futures import ThreadPoolExecutor
    out = np.asarray(data, np.float32)
    with ThreadPoolExecutor(_BLUR_THREADS) as pool:
        for axis in (0, 1):
            other = out.shape[1 - axis]
            bands = [(a, min(a + other // _BLUR_THREADS + 1, other)) for a in range(0, other, other // _BLUR_THREADS + 1)]
            src = out
            if axis == 0:
                parts = pool.map(lambda b: _box_blur_axis(src[:, b[0]:b[1]], radius, 0), bands)
                out = np.concatenate(list(parts), axis=1)
            else:
                parts = pool.map(lambda b: _box_blur_axis(src[b[0]:b[1]], radius, 1), bands)
                out = np.concatenate(list(parts), axis=0)
    return out


def soft_blur(mask: np.ndarray, pixels: int) -> np.ndarray:
    """Three box blurs approximate a Gaussian."""
    for _ in range(3):
        mask = box_blur(mask, max(1, int(pixels) // 3))
    return mask


def local_max(mask: np.ndarray, pixels: int) -> np.ndarray:
    """Smooth local maximum over about `pixels`: block max, one block of dilation, blur."""
    block = max(1, int(pixels))
    h, w = mask.shape
    hp, wp = -(-h // block) * block, -(-w // block) * block
    padded = np.pad(mask, ((0, hp - h), (0, wp - w)), mode="edge")
    pooled = padded.reshape(hp // block, block, wp // block, block).max(axis=(1, 3))
    grown = pooled.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            grown = np.maximum(grown, np.roll(np.roll(pooled, dy, 0), dx, 1))
    up = np.repeat(np.repeat(grown, block, 0), block, 1)[:h, :w]
    return np.maximum(soft_blur(up, block), mask).astype(np.float32)


def grow(mask: np.ndarray, pixels: int) -> np.ndarray:
    """Soft dilation: blur, then boost the falloff."""
    return np.clip(np.maximum(mask, soft_blur(mask, pixels) * 2.5), 0.0, 1.0)


def remap(mask: np.ndarray, invert: bool, levels) -> np.ndarray:
    if invert:
        mask = 1.0 - mask
    low, high = levels or (0.0, 1.0)
    if high < low:  # reversed levels [0.6, 0.4]: a falling ramp (1 below 0.4, 0 above 0.6)
        return np.clip((low - mask) / max(low - high, 1e-5), 0.0, 1.0)
    return np.clip((mask - low) / max(high - low, 1e-5), 0.0, 1.0)


# ---------------------------------------------------------------- normals
def decode_normal(rgb: np.ndarray) -> np.ndarray:
    n = rgb * 2.0 - 1.0
    return n / np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-6)


def encode_normal(n: np.ndarray) -> np.ndarray:
    n = n / np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-6)
    return np.clip(n * 0.5 + 0.5, 0.0, 1.0)


def normal_from_height(height: np.ndarray, strength: float) -> np.ndarray:
    """OpenGL tangent-space normal (green up), wrapping at the borders."""
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    n = np.stack([-dx, dy, np.ones_like(height)], axis=2)
    return n / np.linalg.norm(n, axis=2, keepdims=True)


def to_opengl(normal: np.ndarray, height: np.ndarray | None, name: str) -> np.ndarray:
    """Flip green when the material normal is DirectX, detected against its own height."""
    if height is None:
        return normal
    reference = normal_from_height(height, 1.0)
    correlation = float(np.mean(reference[..., 1] * normal[..., 1]))
    if correlation < 0:
        log(f"{name}: material normal looks DirectX; flipping green")
        normal = normal.copy()
        normal[..., 1] *= -1.0
    return normal


def scale_normal(n: np.ndarray, strength: float) -> np.ndarray:
    if vtd_fast.AVAILABLE and n.ndim == 3:
        return vtd_fast.scale_normal(n, np.float32(strength))
    scaled = n.copy()
    scaled[..., :2] *= strength
    return scaled / np.linalg.norm(scaled, axis=2, keepdims=True)


def rnm(base: np.ndarray, detail: np.ndarray) -> np.ndarray:
    """Reoriented normal mapping: detail applied on top of base."""
    # A base normal facing away from the surface (z <= 0, a bad bake texel) would divide by 0.
    base = np.concatenate([base[..., :2], np.maximum(base[..., 2:3], 0.05)], axis=2)
    base = base / np.linalg.norm(base, axis=2, keepdims=True)
    t = base + np.array([0.0, 0.0, 1.0], np.float32)
    u = detail * np.array([-1.0, -1.0, 1.0], np.float32)
    r = t * np.sum(t * u, axis=2, keepdims=True) / t[..., 2:3] - u
    return r / np.linalg.norm(r, axis=2, keepdims=True)


# ---------------------------------------------------------------- masks
# Mask presets and library materials were tuned on props up to about this size (the
# examples: 0.45-1.6 m). Larger objects get their noise and pixel radii converted so that
# features keep their real size instead of growing with the object.
REFERENCE_SIZE_M = 1.6
# Pixel radii (blur, grow, spread, ...) were tuned at about this texel size on a 2048 map.
REFERENCE_TEXEL_M = 0.0025


class MaskContext:
    def __init__(self, base: Path, maps: Path, size: int, work: Path, extent=(1.0, 1.0, 1.0),
                 physical: bool = False, px_scale: float = 1.0, ground_m: float = 0.0,
                 regions=None, antialias: bool = True):
        self.base, self.maps, self.size, self.work = base, maps, size, work
        self.extent = [float(v) for v in extent]
        self.physical = bool(physical)
        self.px_scale = float(px_scale)  # < 1 when previewing a recipe at a smaller size
        self.ground_m = float(ground_m)
        self.regions = regions
        self.antialias = antialias
        # Noise "scale" is cells across the bounding box: on a 9 m machine scale 6 made 1.5 m
        # blotches (and stretched them, 9 m x 3 m). Physical mode multiplies the cells per
        # axis so a cell keeps the size it has on a REFERENCE_SIZE_M prop.
        self.noise_gain = np.maximum(1.0, np.asarray(self.extent) / REFERENCE_SIZE_M) if self.physical \
            else np.ones(3)
        self._position = None
        self._valid = None
        self._coverage = {}
        self._px_factor = None

    # ------------------------------------------------------------ scale
    def texel_m(self) -> float:
        """Median 3D distance between neighbouring texels of the same island (meters)."""
        if getattr(self, "_texel", None) is None:
            self._texel = self._measure_texel()
        return self._texel

    def _measure_texel(self) -> float:
        position, valid = self.position()
        meters = position * np.asarray(self.extent, np.float32)
        d = []
        for axis in (0, 1):
            a = np.take(meters, range(0, self.size - 1), axis=axis)
            b = np.take(meters, range(1, self.size), axis=axis)
            both = np.take(valid, range(0, self.size - 1), axis=axis) & np.take(valid, range(1, self.size), axis=axis)
            d.append(np.linalg.norm(a - b, axis=2)[both])
        d = np.concatenate(d)
        d = d[d > 0]
        return float(np.median(d)) if d.size else 0.0

    def px_factor(self) -> float:
        """Multiplier for pixel radii: the preview scale, times (physical mode) the ratio of the
        reference texel size to this map's, so a blur covers the same centimeters."""
        if self._px_factor is None:
            factor = self.px_scale
            if self.physical and (self.maps / "position.png").is_file():
                texel = self.texel_m() * self.size / 2048.0  # texel size of the same mesh at 2048
                if texel > REFERENCE_TEXEL_M:
                    factor *= REFERENCE_TEXEL_M / texel
                    log(f"physical scale: {texel * 1000:.1f} mm per texel (at 2048): pixel radii x {factor:.2f}")
            self._px_factor = factor
        return self._px_factor

    def px(self, value) -> int:
        """A pixel radius from a recipe, converted to this map (see px_factor)."""
        value = float(value or 0)
        return 0 if value <= 0 else max(1, int(round(value * self.px_factor())))

    def noise_scale(self, spec: dict) -> list:
        """Cells across the bounding box for a noise spec: "scale" (cells, converted in
        physical mode) or "size_m" (feature size in meters, per axis or one number)."""
        if spec.get("size_m") is not None:
            size_m = np.broadcast_to(np.asarray(spec["size_m"], np.float64), (3,))
            return [float(v) for v in np.asarray(self.extent) / np.maximum(size_m, 1e-4)]
        scale = np.broadcast_to(np.asarray(spec.get("scale", 4.0), np.float64), (3,))
        return [float(v) for v in scale * self.noise_gain]

    def position(self) -> tuple[np.ndarray, np.ndarray]:
        if self._position is None:
            path = self.maps / "position.png"
            if not path.is_file():
                raise FileNotFoundError(f"noise masks need {path} (bake_mesh_maps.py output)")
            self._position = load_rgb(path, self.size)
            self._valid = self._position.sum(axis=2) > 1e-4
        return self._position, self._valid

    def island_blur(self, mask: np.ndarray, pixels: int) -> np.ndarray:
        """Blur that only averages texels inside UV islands.

        A plain UV-space blur mixes in the empty space around each island, so every mask
        fades (or, inverted, rises) towards the island border and shows a hard line at the
        UV seam. Normalizing by the blurred coverage keeps both sides of a seam equal.
        """
        _, valid = self.position()
        weight = valid.astype(np.float32)
        total = soft_blur(mask * weight, pixels)
        coverage = self._coverage.get(int(pixels))
        if coverage is None:  # the same for every mask blurred by this radius
            coverage = self._coverage[int(pixels)] = soft_blur(weight, pixels)
        return np.where(coverage > 1e-3, total / np.maximum(coverage, 1e-3), mask).astype(np.float32)

    def noise(self, spec: dict) -> np.ndarray:
        params = {key: spec.get(key) for key in ("octaves", "gain", "seed")}
        params["scale"] = self.noise_scale(spec)
        resolved = self.resolvable_octaves(spec, params["scale"])
        if resolved != int(spec.get("octaves", 5)):
            params["resolved_octaves"] = resolved
        if params["scale"] == [float(v) for v in np.broadcast_to(np.asarray(spec.get("scale", 4.0), np.float64), (3,))] \
                and spec.get("size_m") is None:
            params["scale"] = spec.get("scale")  # unchanged: keep the cache key of earlier runs
        position = self.maps / "position.png"
        stamp = [position.stat().st_mtime_ns, position.stat().st_size] if position.is_file() else None
        key = hashlib.sha1(json.dumps([params, self.size, str(self.maps), stamp]).encode()).hexdigest()[:12]
        cached = self.work / f"noise_{key}.npy"
        if cached.is_file():
            return np.load(cached)
        position, valid = self.position()
        octaves = self.resolvable_octaves(spec, params["scale"])
        if octaves == 0:
            data = np.where(valid, 0.5, 0.0).astype(np.float32)  # finer than a texel: its average
        else:
            data = fbm3(position, params["scale"] if params["scale"] is not None else 4.0, octaves,
                        float(spec.get("gain", 0.5)), int(spec.get("seed", 0)), valid)
        np.save(cached, data)
        return data

    def resolvable_octaves(self, spec: dict, scale) -> int:
        """Octaves of a noise that the texture can show. When physical scale makes the noise
        finer than about four texels (a 1.6 m prop's micro grain on a 9 m machine at 1K), those
        octaves only add salt-and-pepper aliasing or blobs a texel or two wide that read as
        pixelated paint up close, so they are dropped; with none left the noise is replaced by
        its average. Off for objects at or under the reference size, so
        small props keep their look exactly."""
        octaves = int(spec.get("octaves", 5))
        if not self.physical or (float(np.max(self.noise_gain)) <= 1.0 and spec.get("size_m") is None):
            return octaves
        texel = self.texel_m()
        if texel <= 0.0:
            return octaves
        cells = np.broadcast_to(np.asarray(scale if scale is not None else 4.0, np.float64), (3,))
        finest_cell = float(np.min(np.asarray(self.extent, np.float64) / np.maximum(cells, 1e-6)))
        keep = 0
        while keep < octaves and finest_cell / (2.0 ** keep) >= 4.0 * texel:
            keep += 1
        return keep

    def grunge(self, spec: dict) -> np.ndarray:
        """Procedural grunge from the library (tools/vtd_grunge.py), evaluated in meters."""
        params = {k: v for k, v in spec.items() if k not in POST_KEYS and k not in ("source", "mask")}
        position = self.maps / "position.png"
        stamp = [position.stat().st_mtime_ns, self.extent] if position.is_file() else None
        if params.get("direction") == "grain" and (self.maps / "grain_dir.png").is_file():
            stamp = [stamp, (self.maps / "grain_dir.png").stat().st_mtime_ns]
        key = hashlib.sha1(json.dumps([params, self.size, str(self.maps), stamp], sort_keys=True).encode()).hexdigest()[:12]
        cached = self.work / f"grunge_{key}.npy"
        if cached.is_file():
            return np.load(cached)
        position, valid = self.position()
        meters = position * np.asarray(self.extent, np.float32)
        name = params.pop("name")
        if params.get("direction") == "grain":
            # Per-texel wood grain (vtd_prop.grain_dir_map): boards peel and wear along it.
            grain_file = self.maps / "grain_dir.png"
            if not grain_file.is_file():
                raise SystemExit(f"direction 'grain' needs {grain_file} (vtd_prop.py build writes it)")
            params["grain"] = resize(load(grain_file, True), self.size)[..., :3] * 2.0 - 1.0
        data = np.clip(vtd_grunge.generate(name, meters, valid, params), 0.0, 1.0).astype(np.float32)
        data[~valid] = 0.0
        np.save(cached, data)
        return data

    def streaks(self, spec: dict) -> np.ndarray:
        params = {k: spec.get(k) for k in ("from", "length", "width", "depth", "falloff", "grid", "erode")}
        position_file = self.maps / "position.png"
        stamp = [position_file.stat().st_mtime_ns, self.extent]
        # "v2": the cache version; raise it when the run-off code changes.
        key = hashlib.sha1(json.dumps([params, self.size, str(self.maps), stamp, "v3"]).encode()).hexdigest()[:12]
        cached = self.work / f"streaks_{key}.npy"
        if cached.is_file():
            return np.load(cached)
        position, valid = self.position()
        meters = position * np.asarray(self.extent, np.float32)
        # Erode the emitters: texels on island borders mix neighbouring parts' values and
        # would create emitters where there are none.
        emit = (self.evaluate(spec["from"]) > 0.95).astype(np.float32)
        erode = self.px(spec.get("erode", 2))
        if erode:
            emit = 1.0 - grow(1.0 - emit, erode)
        emit = (emit > 0.5) & valid
        # Above 2048 px the run-off is computed on every n-th texel and scaled up: it is a
        # soft mask, and the per-emitter search grows with the texel count.
        step = max(1, int(np.ceil(self.size / 2048)))
        emit, valid, meters = emit[::step, ::step], valid[::step, ::step], meters[::step, ::step]
        side = valid.shape[0]
        grid = float(spec.get("grid", 0.006))
        points = np.unique(np.round(meters[emit] / grid), axis=0) * grid
        length = float(spec.get("length", 0.12))
        width = float(spec.get("width", 0.006))
        depth = float(spec.get("depth", 0.01))
        falloff = float(spec.get("falloff", 1.5))
        flat = np.flatnonzero(valid.ravel())
        coords = meters.reshape(-1, 3)[flat]
        order = np.argsort(coords[:, 0])
        flat, coords = flat[order], coords[order]
        out = np.zeros(side * side, np.float32)
        reach = 3.0 * width * 2.0
        for point in points:
            lo, hi = np.searchsorted(coords[:, 0], [point[0] - reach, point[0] + reach])
            c = coords[lo:hi]
            down = point[1] - c[:, 1]
            # Horizontal distance in both x and z: with x alone, a face that faces +-x has
            # one x everywhere and the run-off fills it as a wide block with a straight top.
            across = np.hypot(c[:, 0] - point[0], c[:, 2] - point[2])
            near = (across < max(reach, depth)) & (down > -width) & (down < length)
            if not near.any():
                continue
            across, down, idx = across[near], down[near], flat[lo:hi][near]
            along = np.clip(down / length, 0.0, 1.0)
            spread = width * (1.0 + along)
            value = np.exp(-(across / spread) ** 2) * (1.0 - along) ** falloff
            np.maximum.at(out, idx, value.astype(np.float32))
        log(f"streaks: {len(points)} emitter points")
        out = out.reshape(side, side)
        if step > 1:
            out = np.repeat(np.repeat(out, step, axis=0), step, axis=1)[:self.size, :self.size]
            out = resize(out, self.size) if out.shape[0] != self.size else out
            # A coarse texel on a UV island border also covers texels of the neighbouring
            # island, which sits somewhere else on the mesh: keep a value only where the
            # coarse texel lies at the same 3D spot, or blocks with straight edges appear.
            full = self.position()[0] * np.asarray(self.extent, np.float32)
            coarse = np.repeat(np.repeat(full[::step, ::step], step, axis=0), step, axis=1)[:self.size, :self.size]
            out *= np.linalg.norm(full - coarse, axis=2) < max(2.0 * width, 0.005)
        np.save(cached, out)
        return out

    def breakup(self, mask: np.ndarray, options) -> np.ndarray:
        """Real wear and dirt do not stop at a line that follows the edge: they spread into the
        surface in some places and retreat in others, with a jagged border. Spread the mask
        into a gradient around itself, then shift it with large plus fine 3D noise before the
        levels, so the threshold (not a multiply on top) breaks the shape. The noise acts only
        near the mask ("reach"), so no specks appear far from it."""
        options = options if isinstance(options, dict) else {}
        amount = float(options.get("amount", 0.35))
        spread = int(round(float(options.get("spread", 8)) * self.size / 2048 * self.px_factor() / self.px_scale))  # px of a 2048 map
        scale = float(options.get("scale", 20))
        seed = int(options.get("seed", 0))
        mask = np.clip(mask, 0.0, 1.0)
        if spread:
            mask = np.maximum(mask, np.clip(self.island_blur(mask, spread) * 1.6, 0.0, 1.0))
        reach = np.clip(self.island_blur(mask, max(spread, 1) * 2) * 3.0, 0.0, 1.0)
        big = self.noise({"scale": scale, "octaves": 4, "gain": 0.5, "seed": seed + 101})
        fine = self.noise({"scale": scale * 6, "octaves": 3, "gain": 0.55, "seed": seed + 102})
        shift = (big - 0.5) + (fine - 0.5) * float(options.get("detail", 0.6))
        shift = np.clip(shift / (shift.std() * 1.5 + 1e-6), -1.0, 1.0)
        return np.clip(mask + shift * amount * reach, 0.0, 1.0)

    def soften(self, mask: np.ndarray, options) -> np.ndarray:
        """Vini (round 1 of the Poly Haven training): dirt masks were too hard, but softer must
        not mean blurred, and a blur needs its detail brought back. Measured on the Poly Haven
        rubber boots, mud fades out over ~35 texels of a 2K map with clumps and grain inside
        the fade, where the VTD mask stopped within 4 texels.

        The mask is blurred around its edge (the fade is centred on the old outline, so the
        coverage stays about the same), thin features are lifted back to their old strength
        ("keep": a thin crevice line widens instead of fading away), the fade is broken up by
        large and fine 3D noise (clumps and grain, so it never reads as an airbrush), and
        deep inside the mask its own texture returns."""
        options = options if isinstance(options, dict) else {"width": options}
        width = max(1, int(round(float(options.get("width", 24)) * self.size / 2048 * self.px_factor() / self.px_scale)))
        detail = float(options.get("detail", 0.6))
        scale = float(options.get("scale", 30))
        keep = float(options.get("keep", 1.0))
        seed = int(options.get("seed", 0))
        mask = np.clip(mask, 0.0, 1.0).astype(np.float32)
        if float(mask.max(initial=0.0)) <= 0:
            return mask
        soft = self.island_blur(mask, width)
        if keep > 0:
            peak_mask, peak_soft = local_max(mask, width), local_max(soft, width)
            gain = peak_mask / np.maximum(peak_soft, 1e-3)
            soft = np.minimum(soft * (1.0 + keep * (gain - 1.0)), peak_mask)
        big = self.noise({"scale": scale, "octaves": 3, "gain": 0.5, "seed": seed + 301})
        fine = self.noise({"scale": scale * 6, "octaves": 3, "gain": 0.6, "seed": seed + 302})
        grain = (big - 0.5) * 0.7 + (fine - 0.5)
        grain = np.clip(grain / (grain.std() * 1.5 + 1e-6), -1.0, 1.0)
        # Swing of min(soft, 1 - soft): relative in the faint tail (clumps that fade out), small
        # near the core (no holes inside the dirt), never clipped, so the coverage stays the same.
        out = np.clip(soft + grain * detail * 1.6 * np.minimum(soft, 1.0 - soft), 0.0, 1.0)
        inner = np.clip((soft - 0.75) * 4.0, 0.0, 1.0)
        return (out * (1.0 - inner) + mask * inner).astype(np.float32)

    def island_ids(self):
        """Per-texel UV island id from maps/island.png (None when the bake has no such map)."""
        if not hasattr(self, "_island_ids"):
            path = self.maps / "island.png"
            if path.is_file():
                image = Image.open(path).convert("RGB")
                if image.size != (self.size, self.size):
                    image = image.resize((self.size, self.size), Image.NEAREST)  # ids must not blend
                rgb = np.asarray(image).astype(np.int32)
                self._island_ids = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
            else:
                self._island_ids = None
        return self._island_ids

    def island_mean(self, data: np.ndarray, pixels: int) -> np.ndarray:
        """Local mean that never mixes two UV islands, even ones that touch in UV space
        (island_blur only keeps the empty space out). Falls back to island_blur."""
        ids = self.island_ids()
        if ids is None:
            return self.island_blur(data, pixels)
        _, valid = self.position()
        out = np.zeros_like(data, dtype=np.float32)
        pad = 2 * int(pixels) + 2
        # One pass over the image for every island's bounding box: comparing the whole id map
        # once per island took 40+ minutes on the gaming console's 6402 islands (19/12).
        islands, inverse = np.unique(np.where(valid, ids, -1), return_inverse=True)
        labels = inverse.reshape(ids.shape)
        h, w = ids.shape
        order = np.argsort(labels.ravel(), kind="stable")
        starts = np.searchsorted(labels.ravel()[order], np.arange(len(islands)))
        ys, xs = np.divmod(order, w)
        y_min, y_max = np.minimum.reduceat(ys, starts), np.maximum.reduceat(ys, starts)
        x_min, x_max = np.minimum.reduceat(xs, starts), np.maximum.reduceat(xs, starts)
        for index, island in enumerate(islands):
            if island == -1:
                continue
            y0, y1 = max(int(y_min[index]) - pad, 0), min(int(y_max[index]) + pad + 1, h)
            x0, x1 = max(int(x_min[index]) - pad, 0), min(int(x_max[index]) + pad + 1, w)
            sel = labels[y0:y1, x0:x1] == index
            weight = sel.astype(np.float32)
            mean = soft_blur(data[y0:y1, x0:x1] * weight, pixels) / np.maximum(soft_blur(weight, pixels), 1e-3)
            out[y0:y1, x0:x1] = np.where(weight > 0, mean, out[y0:y1, x0:x1])
        return out

    def crease(self, spec: dict) -> np.ndarray:
        """Thin lines along the creases of the relief: the foot of a stamped panel, the
        corner where a groove floor meets its wall, the fold of a bent sheet.

        Vini (jerrycan, 18/12): cavity dirt filled the whole groove channel in broad
        blotches, while on the Poly Haven original the dirt is a thin soft line that traces
        each crease (both feet of a groove, the outline of the stamped square), much
        fainter. A cavity mask from blurred curvature or AO cannot draw that: the groove
        floor is as "concave" as the crease once blurred. This source finds the crease
        lines themselves:
          1. high-pass of the curvature map inside each UV island ("scale" px): the crease
             is much darker (concave) or brighter (convex) than its surroundings;
          2. line test: along the best of 16 directions both halves of a "length" px segment
             must carry the response (min of the two halves), minus the mean over all
             directions, so a crease line survives while dents, rust pits and paint
             texture (short, every direction) do not;
          3. textured areas are damped by how much they answer in every direction ("texture", 2.0);
          4. the line is widened to "width" px with a soft falloff that keeps its peak.
        Keys: "from" (map name, default curvature), "side" step (default: a ridge or foot
        line with a concave foot beside it, where dirt gathers) | concave | convex | both,
        "scale" (16), "length" (64), "texture" (2.0), "pre_blur" (2), "width" (6),
        "threshold" [low, high] in curvature units (default [0.016, 0.034]).
        Radii are px of a 2048 map (scaled like every other radius)."""
        params = {key: spec.get(key) for key in ("from", "side", "scale", "length", "texture",
                                                 "pre_blur", "width", "threshold")}
        source = self.maps / f"{params['from'] or 'curvature'}.png"
        if not source.is_file():
            raise SystemExit(f"crease masks need {source} (bake_mesh_maps.py output)")
        stamp = [source.stat().st_mtime_ns, source.stat().st_size, self.size, self.px_factor(), 2]  # 2: detector version
        key = hashlib.sha1(json.dumps([params, stamp, str(self.maps)]).encode()).hexdigest()[:12]
        cached = self.work / f"crease_{key}.npy"
        if cached.is_file():
            return np.load(cached)
        scale = lambda value: max(1, int(round(float(value) * self.size / 2048 * self.px_factor() / self.px_scale)))
        curvature = resize(load(source, False), self.size).astype(np.float32)
        _, valid = self.position()
        radius = scale(params["scale"] or 16)
        smooth = soft_blur(curvature, scale(params["pre_blur"] or 2)) if (params["pre_blur"] or 2) > 0 else curvature
        local = self.island_mean(curvature, radius)
        side = params["side"] or "step"
        if side == "concave":
            response = local - smooth
        elif side == "convex":
            response = smooth - local
        elif side in ("both", "step"):
            response = np.abs(local - smooth)
        else:
            raise SystemExit(f"crease side {side!r}: use step, concave, convex or both")
        response = np.clip(response, 0.0, None) * valid
        half = max(2, scale(params["length"] or 64) // 2)
        # 16 directions (every ~11 degrees) and a response widened by one texel, so a line at
        # any angle (the diagonal arms of a stamped X) stays inside one of the test segments.
        directions = ((1, 0), (0, 1), (1, 1), (1, -1), (2, 1), (1, 2), (2, -1), (1, -2),
                      (3, 1), (1, 3), (3, -1), (1, -3), (3, 2), (2, 3), (3, -2), (2, -3))
        tolerant = response
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            tolerant = np.maximum(tolerant, np.roll(response, (dy, dx), (0, 1)))
        per_direction = []
        for dy, dx in directions:
            reach = max(abs(dy), abs(dx))
            steps = max(1, half // reach)
            forward = np.zeros_like(response)
            backward = np.zeros_like(response)
            for k in range(1, steps + 1):
                forward += np.roll(tolerant, (k * dy, k * dx), (0, 1))
                backward += np.roll(tolerant, (-k * dy, -k * dx), (0, 1))
            per_direction.append(np.minimum(forward, backward) / steps)
        per_direction = np.stack(per_direction)
        spread = per_direction.mean(0)
        line = np.clip(per_direction.max(0) - spread, 0.0, None)
        texture = float(params["texture"] if params["texture"] is not None else 2.0)
        if texture:
            # Grain and dents answer in every direction, so their mean over the directions is
            # as high as their response; a lone crease answers in a few directions only. The
            # local density of that mean damps textured areas without dimming the crease.
            line = np.clip(line - texture * self.island_mean(spread, max(2, radius * 3 // 2)), 0.0, None)
        low, high = params["threshold"] or (0.016, 0.034)
        line = np.clip((line - float(low)) / max(float(high) - float(low), 1e-5), 0.0, 1.0) * valid
        # Hysteresis: the line test drops the corners of a stamped square (no straight segment
        # runs through them); the plain response closes them, but only next to a found line.
        # Geodesic growth: the found line spreads one texel at a time, only through texels
        # where the plain response is strong, so it follows the crease round the corner and
        # never jumps to the separate dents nearby.
        raw = np.clip((response - 0.03) / 0.05, 0.0, 1.0) * 0.85
        grown = line
        for _ in range(half):
            wider = grown
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                wider = np.maximum(wider, np.roll(grown, (dy, dx), (0, 1)))
            grown = np.maximum(line, np.minimum(wider, raw))
        line = grown
        if side == "step":
            # A step (stamped panel, groove wall) bakes as a convex ridge beside a concave foot,
            # and the bake often resolves only one of the two on a given side; the dirt sits on
            # the step between them. A lone convex line (a rounded outer edge, a bevel) has no
            # foot next to it and is where paint wears, not where dirt gathers: drop it.
            foot = np.clip((local - smooth - 0.012) / 0.02, 0.0, 1.0) * valid
            line = line * np.clip(local_max(foot, max(2, radius // 2)) * 1.5, 0.0, 1.0)
        width = scale(params["width"] if params["width"] is not None else 6)
        if width > 1:
            peak = local_max(line, width * 2)
            wide = self.island_blur(line, width)
            line = np.minimum(wide * peak / np.maximum(local_max(wide, width * 2), 1e-3), peak) * valid
        line = line.astype(np.float32)
        cached.parent.mkdir(parents=True, exist_ok=True)
        np.save(cached, line)
        return line

    def stack_channel(self, name: str) -> np.ndarray:
        stack = getattr(self, "stack", None)
        if stack is None:
            raise SystemExit(f"mask source 'stack:{name}' only works inside a layer stack")
        if name == "luminance":
            color = stack["basecolor"]
            return np.clip(color @ np.asarray([0.2126, 0.7152, 0.0722], np.float32), 0.0, 1.0).astype(np.float32)
        if name not in ("height", "roughness", "metallic"):
            raise SystemExit(f"mask source 'stack:{name}': use height, roughness, metallic or luminance")
        return np.clip(stack[name], 0.0, 1.0).astype(np.float32).copy()

    def height(self, spec: dict) -> np.ndarray:
        """1 at the ground, fading to 0 higher up, in meters above the ground.

        {"source": "height", "range_m": [full, zero]}: 1 up to `full` meters, 0 from `zero`.
        {"source": "height", "full": 0.45, "zero": 1.0, "max_m": 1.0}: the same as fractions
        of the object's height, with `zero` capped at max_m meters (so a 3 m machine gets a
        splash band of at most a meter, while small props keep the fraction).
        The ground sits at the bottom of the bounding box unless the recipe sets "ground_m"
        (meters above the box bottom). The band is bent by 3D noise like map:position."""
        position, valid = self.position()
        g = position[..., 1]
        per = spec.get("per")
        if per in ("part", "island"):
            return self.part_height(spec, g, valid, per)
        wobble = spec.get("wobble", 0.03)
        if wobble:
            bend = (self.noise({"scale": 5, "octaves": 4, "gain": 0.55, "seed": 92}) - 0.5) * 2.0
            g = g + bend * float(wobble) / float(self.noise_gain[1])
        top = self.extent[1]
        h = g * top - self.ground_m
        if spec.get("range_m") is not None:
            full, zero = (float(v) for v in spec["range_m"])
        else:
            full, zero = float(spec.get("full", 0.45)) * top, float(spec.get("zero", 1.0)) * top
            if spec.get("max_m") is not None and zero > float(spec["max_m"]):
                ratio = float(spec["max_m"]) / zero
                full, zero = full * ratio, zero * ratio
        return np.clip((zero - h) / max(zero - full, 1e-5), 0.0, 1.0).astype(np.float32)

    def part_height(self, spec: dict, g: np.ndarray, valid: np.ndarray, per: str) -> np.ndarray:
        """{"source": "height", "per": "part" | "island", "full": 0.2, "zero": 0.9}: the height
        band measured inside each part (material region) or UV island instead of the whole
        object: 1 up to `full` of the part's own height, 0 from `zero`, bent by the same 3D
        noise. Wear that comes from above (seepage stains running down a pot's body from its
        rim and handles, Poly Haven ceramic_pot: body L* 62 and calm low, 46 and stained high)
        is placed per part; the object's height put the whole neck and lid in the stained top
        band. Without regions or islands it falls back to the object's height."""
        labels = None
        if per == "part" and self.regions is not None and self.regions.available:
            labels = self.regions.ids
        if labels is None:
            labels = self.island_ids()
        if labels is None:
            return self.height({k: v for k, v in spec.items() if k != "per"})
        wobble = spec.get("wobble", 0.03)
        if wobble:
            bend = (self.noise({"scale": 5, "octaves": 4, "gain": 0.55, "seed": 92}) - 0.5) * 2.0
        out = np.zeros(g.shape, np.float32)
        full, zero = float(spec.get("full", 0.45)), float(spec.get("zero", 1.0))
        for label in np.unique(labels[valid]):
            sel = valid & (labels == label)
            lo, hi = np.percentile(g[sel], [1.0, 99.0])
            span = max(float(hi - lo), 1e-5)
            h = (g[sel] - lo) / span
            if wobble:
                h = h + bend[sel] * float(wobble) * 0.3 / span
            out[sel] = np.clip((zero - h) / max(zero - full, 1e-5), 0.0, 1.0)
        return out

    def levels(self, mask: np.ndarray, invert: bool, levels) -> np.ndarray:
        """remap() with anti-aliasing: where the field changes faster per texel than the levels
        range, the range is widened to about 1.5 texels, so tight levels (hard chips, puddle
        outlines) get a smooth one-texel edge instead of jagged stair steps at 1K-2K."""
        if not levels or not self.antialias:
            return remap(mask, invert, levels)
        if invert:
            mask = 1.0 - mask
        low, high = float(levels[0]), float(levels[1])
        if high < low:  # reversed levels are a falling ramp: flip once more and mirror the range
            mask, low, high = 1.0 - mask, 1.0 - low, 1.0 - high
            levels = (low, high)
        half = (high - low) / 2.0
        gx = np.abs(np.roll(mask, -1, 1) - np.roll(mask, 1, 1)) * 0.5
        gy = np.abs(np.roll(mask, -1, 0) - np.roll(mask, 1, 0)) * 0.5
        if (self.maps / "position.png").is_file():
            _, valid = self.position()  # no widening across island borders (other parts)
            gx = np.where(valid & np.roll(valid, -1, 1) & np.roll(valid, 1, 1), gx, 0.0)
            gy = np.where(valid & np.roll(valid, -1, 0) & np.roll(valid, 1, 0), gy, 0.0)
        widen = np.minimum(np.maximum(gx, gy), 0.25) * 0.75
        if not (widen > half).any():
            return remap(mask, False, levels)
        width = np.maximum(half, widen)
        center = (low + high) / 2.0
        return np.clip((mask - center) / (2.0 * width) + 0.5, 0.0, 1.0).astype(np.float32)

    def evaluate(self, spec) -> np.ndarray:
        if isinstance(spec, str):
            spec = {"source": spec}
        source = spec.get("source", spec.get("mask"))
        if isinstance(source, dict):
            mask = self.evaluate(source)
        elif source == "noise":
            mask = self.noise(spec)
        elif source == "streaks":
            mask = self.streaks(spec)
        elif source == "grunge":
            mask = self.grunge(spec)
        elif source == "preset":
            mask = self.evaluate(load_preset(spec))
        elif source == "height":
            mask = self.height(spec)
        elif source == "crease":
            mask = self.crease(spec)
        elif source == "material":
            if self.regions is None:
                raise SystemExit("material masks need material_id.png (bake_mesh_maps.py)")
            mask = self.regions.select(spec.get("select", {k: spec[k] for k in ("class", "name") if k in spec}))
        elif source == "decal":
            mask = vtd_decals.project(spec, self)[1]
        elif isinstance(source, str) and source.startswith("layer:"):
            anchors = getattr(self, "anchors", {})
            if source[6:] not in anchors:
                raise SystemExit(f"mask source {source!r}: no layer of that name above this one "
                                 f"(layers so far: {', '.join(anchors) or 'none'})")
            mask = anchors[source[6:]].copy()
        elif isinstance(source, str) and source.startswith("stack:"):
            mask = self.stack_channel(source[6:])
        elif isinstance(source, str) and source.startswith("map:"):
            mask = resize(load(self.maps / f"{source[4:]}.png", False, spec.get("channel")), self.size)
            if source == "map:position" and spec.get("wobble", 0.03):
                # A position band is a flat plane in 3D and cuts a ruler-straight line across
                # tubes and panels. Bending the plane with 3D noise keeps every region mask
                # organic, continuous across UV seams, and never adds mask elsewhere.
                amount = float(spec.get("wobble", 0.03))
                axis = max(0, "rgb".find(spec.get("channel") or "r"))
                amount /= float(self.noise_gain[axis])  # physical mode: the bend keeps its size in meters
                seed = 91 + "rgb".find(spec.get("channel") or "r")
                bend = (self.noise({"scale": 5, "octaves": 4, "gain": 0.55, "seed": seed}) - 0.5) * 2.0
                mask = mask + bend * amount
        else:
            mask = resize(load((self.base / source).resolve(), False, spec.get("channel")), self.size)
        for op in spec.get("ops") or []:
            mask = combine(mask, self.evaluate(op_spec(op)), op.get("op", "multiply"))
        if spec.get("warp"):
            # Breaks the mask edge with 3D noise added before the levels. A UV-space
            # displacement would sample other islands and cut the mask at every UV seam.
            # Only the soft edge moves (4 m (1 - m) is 0 inside and outside the mask), so
            # warp never creates mask where there was none.
            warp = spec["warp"]
            strength = float(warp.get("amount", 8)) / 40.0
            wobble = self.noise({"scale": warp.get("scale", 6), "octaves": 3, "seed": int(warp.get("seed", 7))})
            edge = 4.0 * np.clip(mask, 0, 1) * (1.0 - np.clip(mask, 0, 1))
            mask = mask + (wobble - 0.5) * 2.0 * strength * edge
        if spec.get("blur"):
            mask = self.island_blur(mask, self.px(spec["blur"]))
        if spec.get("breakup"):
            mask = self.breakup(mask, spec["breakup"])
        mask = self.levels(mask, bool(spec.get("invert")), spec.get("levels"))
        if spec.get("gamma"):
            mask = np.power(mask, float(spec["gamma"]))
        if spec.get("grow"):
            mask = np.clip(np.maximum(mask, self.island_blur(mask, self.px(spec["grow"])) * 2.5), 0.0, 1.0)
        if spec.get("edge_falloff"):
            inside = mask
            mask = inside * np.clip((1.0 - self.island_blur(inside, self.px(spec["edge_falloff"]))) * 2.0, 0.0, 1.0)
        if spec.get("border"):
            band = self.island_blur(mask, self.px(spec["border"]))
            mask = np.clip(4.0 * band * (1.0 - band), 0.0, 1.0)
        if spec.get("soften"):
            mask = self.soften(mask, spec["soften"])
        return mask.astype(np.float32)


POST_KEYS = ("channel", "ops", "warp", "blur", "breakup", "invert", "levels", "gamma", "grow", "edge_falloff", "border", "soften")


def lint_spec(spec, layer_name: str, warp_above: bool = False) -> list:
    """Finds mask mistakes: narrow map:position bands without warp (straight cuts), an inverted
    position with low levels (selects almost everything) and an invert that also flips the ops."""
    found = []
    if not isinstance(spec, dict):
        return found
    warped = warp_above or float((spec.get("warp") or {}).get("amount", 0)) >= 8
    source = spec.get("source", spec.get("mask"))
    levels = spec.get("levels")
    # An explicit "wobble": 0 marks an intended hard cut, such as the boundary between two parts.
    if source == "map:position" and levels and abs(levels[1] - levels[0]) < 0.1 and not warped \
            and "wobble" not in spec:
        found.append(f"{layer_name}: map:position band {levels} has no warp: it will cut a straight line")
    # "grow" runs after "levels", so it refills the gaps "breakup" just opened.
    if spec.get("breakup") and spec.get("grow"):
        found.append(f"{layer_name}: \"grow\" next to \"breakup\" closes the breaks again; "
                     "move grow into a nested source so breakup and levels come last")
    # "invert" runs before "levels": invert + levels [0.04, 0.1] keeps every value above 0.1
    # after the flip (g < 0.9), not the bottom 10 %.
    if source == "map:position" and spec.get("channel") == "g" and spec.get("invert") and levels \
            and max(levels) <= 0.15:
        found.append(f"{layer_name}: map:position \"invert\" runs before \"levels\" {levels}: this keeps "
                     f"{spec.get('channel', 'r')} < {1 - min(levels):.2f}; for the low end use "
                     f"levels [{1 - max(levels):.2f}, {1 - min(levels):.2f}]")
    if spec.get("invert") and spec.get("ops") and not isinstance(source, dict):
        found.append(f"{layer_name}: \"invert\" next to \"ops\" inverts the combined mask, not only "
                     f"{source}; nest the source ({{\"source\": {{..., \"invert\": true}}, \"ops\": [...]}})")
    if isinstance(source, dict):
        found += lint_spec(source, layer_name, warped)
    for op in spec.get("ops") or []:
        found += lint_spec(op, layer_name, warped)
    return found


def op_spec(op: dict) -> dict:
    return {key: value for key, value in op.items() if key != "op"}


def substitute(value, params: dict):
    """Replace "$name" strings anywhere in a library JSON value by params[name]."""
    if isinstance(value, str) and value.startswith("$") and value[1:] in params:
        return params[value[1:]]
    if isinstance(value, dict):
        return {k: substitute(v, params) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, params) for v in value]
    return value


def library_entry(kind: str, name: str, overrides: dict | None) -> tuple[dict, dict]:
    path = LIBRARY / kind / f"{name}.json"
    if not path.is_file():
        known = sorted(p.stem for p in (LIBRARY / kind).glob("*.json"))
        raise SystemExit(f"Unknown {kind[:-1]} {name!r}; library has: {', '.join(known)}")
    entry = json.loads(path.read_text(encoding="utf-8"))
    params = {key: info["default"] for key, info in entry.get("params", {}).items()}
    unknown = set(overrides or {}) - set(params)
    if unknown:
        raise SystemExit(f"{kind[:-1]} {name!r} has no params {sorted(unknown)}; known: {sorted(params)}")
    params.update(overrides or {})
    return entry, params


def load_preset(spec: dict) -> dict:
    """A mask preset from library/masks/<name>.json, with its params filled in. Keys of the
    calling spec other than source/name/params (levels, invert, ops...) still apply on top."""
    entry, params = library_entry("masks", spec["name"], spec.get("params"))
    return substitute(entry["spec"], params)


def combine(mask: np.ndarray, other: np.ndarray, kind: str) -> np.ndarray:
    if kind == "multiply":
        mask = mask * other
    elif kind == "max":
        mask = np.maximum(mask, other)
    elif kind == "min":
        mask = np.minimum(mask, other)
    elif kind == "subtract":
        mask = mask - other
    elif kind == "add":
        mask = mask + other
    elif kind == "screen":
        mask = 1.0 - (1.0 - mask) * (1.0 - other)
    elif kind == "average":
        mask = (mask + other) * 0.5
    else:
        raise ValueError(f"Unknown mask op {kind!r}")
    return np.clip(mask, 0.0, 1.0)


def legacy_spec(layer: dict) -> dict:
    mask = layer["mask"]
    if isinstance(mask, dict):
        return mask
    return {"source": mask, "invert": layer.get("mask_invert", False), "levels": layer.get("mask_levels"),
            "blur": layer.get("mask_blur"), "channel": layer.get("mask_channel")}


SOFT_EFFECTS = ("dirt", "dust", "stains")
DIRT_SOFTEN = {"width": 48, "detail": 0.6}
SOFT_CRISP = 0.3  # share of the recipe's crisp left on softened dirt layers


def has_soften(spec) -> bool:
    if isinstance(spec, dict):
        return "soften" in spec or any(has_soften(v) for v in (spec.get("source"), *(spec.get("ops") or [])))
    return False


def dirt_soften(layer: dict, default) -> dict | None:
    """The soften options for a layer: dirt, dust and stains get a soft, grainy edge unless
    the layer keeps a crisp outline ("edge": "crisp"), sets "soften": false, or its mask
    already softens itself."""
    if layer.get("edge") == "crisp" or "mask" not in layer or vtd_regions.layer_effect(layer) not in SOFT_EFFECTS:
        return None
    if has_soften(layer.get("mask")):
        return None
    own = layer.get("soften", default)
    if own is False or own is None:
        return None
    options = dict(DIRT_SOFTEN)
    if isinstance(own, dict):
        options.update(own)
    return options


def layer_mask(layer: dict, ctx: MaskContext, soften_default=True) -> np.ndarray:
    alpha = np.full((ctx.size, ctx.size), float(layer.get("opacity", 1.0)), np.float32)
    if "mask" not in layer:
        return alpha
    mask = ctx.evaluate(legacy_spec(layer))
    for op in layer.get("mask_ops") or []:
        mask = combine(mask, ctx.evaluate(op_spec(op)), op.get("op", "multiply"))
    options = dirt_soften(layer, soften_default)
    if options:
        mask = ctx.soften(mask, options)
    return alpha * mask


# ---------------------------------------------------------------- layers
def load_texture_set(folder: Path) -> dict:
    found = {}
    for channel in ("basecolor", "roughness", "normal", "height", "ao", "metallic"):
        files = [f for f in sorted(folder.glob(f"{channel}.*")) if f.suffix.lower() in (".png", ".jpg", ".jpeg")]
        if files:
            found[channel] = load(files[0], channel in ("basecolor", "normal"))
    if "basecolor" not in found:
        raise FileNotFoundError(f"{folder}: no basecolor.* image")
    return found


def rotate_vectors(normal: np.ndarray, degrees: int) -> np.ndarray:
    k = (int(degrees) // 90) % 4
    out = normal.copy()
    for _ in range(k):  # texture turned by 90 degrees on the UVs: turn its tangent xy too
        out[..., 0], out[..., 1] = -out[..., 1].copy(), out[..., 0].copy()
    return out


def part_ids(ctx: MaskContext, name: str) -> np.ndarray:
    path = ctx.maps / f"{name}.png"
    if not path.is_file():
        raise FileNotFoundError(f"{path}: bake it with bake_mesh_maps.py --attribute {name}")
    return load_rgb(path, ctx.size)[..., 0]


def hash01(values: np.ndarray, salt: float) -> np.ndarray:
    return np.modf(np.sin(values * 12.9898 + salt * 78.233) * 43758.5453)[0] % 1.0


def strip_joints(luminance: np.ndarray, edges: list[int], threshold: float) -> list[list[int]]:
    """Rows of dark end joints inside every plank strip (texture grain along rows)."""
    h = luminance.shape[0]
    joints = []
    for a, b in zip(edges[:-1], edges[1:]):
        inner = luminance[:, [x % luminance.shape[1] for x in range(a + 3, b - 2)]]
        row = inner.mean(axis=1)
        padded = np.r_[row[-15:], row, row[:15]]
        base_line = np.convolve(padded, np.ones(31) / 31, "same")[15:-15]
        dark = base_line - row
        joints.append([i for i in range(h) if dark[i] > threshold and dark[i] == dark[max(0, i - 8):i + 9].max()])
    return joints


def longest_run(joints: list[int], h: int) -> tuple[int, int]:
    """Start row and length of the longest stretch without joints (the texture wraps)."""
    if not joints:
        return 0, h
    cuts = sorted(joints)
    best = (cuts[-1], cuts[0] + h - cuts[-1])
    for a, b in zip(cuts[:-1], cuts[1:]):
        if b - a > best[1]:
            best = (a, b - a)
    return best


def sample_strips(layer: dict, raw: dict, folder: Path, size: int, ctx: MaskContext) -> dict:
    opts = layer["strips"]
    count = int(opts.get("count", 1))
    first = float(opts.get("first", 0.0))
    tex_m = float(opts["texture_meters"])
    uv_m = float(opts["uv_meters"])
    full = load_texture_set(folder)
    tex = int(np.ceil(tex_m * size / uv_m))  # one texel per output pixel
    data = {c: (decode_normal(resize(full[c], tex)) if c == "normal" else resize(d, tex))
            for c, d in full.items() if c != "ao"}
    if "normal" in data:
        data["normal"] = to_opengl(data["normal"], data.get("height"), layer["name"])
    color = full["basecolor"]
    if opts.get("grain", "v") == "u":  # planks run along the texture's U: turn it a quarter
        data = {c: (rotate_vectors(np.rot90(d).copy(), 90) if c == "normal" else np.rot90(d).copy())
                for c, d in data.items()}
        color = np.rot90(color).copy()
    luminance = resize(color, 1024).mean(axis=2)
    bounds = [float(e) for e in opts["edges"]] if "edges" in opts else [first + i / count for i in range(count + 1)]
    count = len(bounds) - 1
    edges = [int(round(e * 1024)) for e in bounds]
    if "along_range" in opts:  # usable stretch along the grain (skips posts or borders)
        lo, hi = (float(x) for x in opts["along_range"])
        if opts.get("grain", "v") == "u":
            lo, hi = 1.0 - hi, 1.0 - lo
        runs = [(lo * 1024, (hi - lo) * 1024)] * count
    else:
        joints = strip_joints(luminance, edges, float(opts.get("joint_threshold", 0.03)))
        runs = [longest_run(j, 1024) for j in joints]
    log(f"{layer['name']}: strip runs (rows of 1024) {[r[1] for r in runs]}")

    def ids_of(name):
        values = part_ids(ctx, name)
        return np.round(values * 65535).astype(np.int64)

    faces = ids_of(opts.get("face_map", "face_id")).ravel()
    parts = part_ids(ctx, opts.get("part_map", "part_id"))
    _, valid = ctx.position()
    v_img, u = np.meshgrid((np.arange(size) + 0.5) / size, (np.arange(size) + 0.5) / size, indexing="ij")
    u, v_img = u.ravel(), v_img.ravel()
    keys, inverse = np.unique(faces, return_inverse=True)
    weight = valid.ravel().astype(np.float64)
    counts = np.bincount(inverse, weights=weight, minlength=len(keys))
    v_mean = np.bincount(inverse, weights=v_img * weight, minlength=len(keys)) / np.maximum(counts, 1)
    u_min = np.full(len(keys), np.inf)
    np.minimum.at(u_min, inverse[weight > 0], u[weight > 0])
    u_min[~np.isfinite(u_min)] = 0.0
    along_m = (u - u_min[inverse]) * uv_m
    across_m = (v_img - v_mean[inverse]) * uv_m
    pick = hash01(parts.ravel(), 7.0)
    strip = np.minimum((pick * count).astype(np.int64), count - 1)
    centers = np.array([(a + b) / 2 for a, b in zip(bounds[:-1], bounds[1:])])
    run_start = np.array([r[0] / 1024.0 for r in runs])
    run_len = np.array([r[1] / 1024.0 for r in runs])
    board = 0.7 / tex_m  # longest board, in texture units
    slack = np.maximum(run_len - board, 0.0)
    start = run_start[strip] + hash01(parts.ravel(), 8.0) * slack[strip] + 0.01
    tx = (centers[strip] + across_m / tex_m) * tex
    ty = (start + along_m / tex_m) * tex
    maps = {}
    for channel, image in data.items():
        sampled = sample_wrap(image, tx, ty).astype(np.float32)
        maps[channel] = sampled.reshape((size, size) + image.shape[2:])
    if "normal" in maps:
        n = maps["normal"]
        n = np.stack([-n[..., 1], -n[..., 0], n[..., 2]], axis=2)  # texture V runs along mesh U
        maps["normal"] = n / (np.linalg.norm(n, axis=2, keepdims=True) + 1e-8)
    if "metallic" not in maps:
        maps["metallic"] = np.zeros((size, size), np.float32)
    return maps


def render_textures(layer: dict, base: Path, work: Path, size: int, ctx: MaskContext) -> dict:
    source = layer["textures"]
    if source.startswith("scan:"):
        folder = vtd_scans.ensure(source[5:], layer.get("scan_res"))
    else:
        folder = (base / source).resolve()
    raw = load_texture_set(folder)
    tex = raw["basecolor"].shape[0]
    repeat = layer.get("tile", 1)
    reps = max(repeat) if isinstance(repeat, (list, tuple)) else repeat
    target = max(64, min(tex, int(np.ceil(size / max(float(reps), 1e-3)))))
    if "normal" in raw:
        raw["normal"] = to_opengl(decode_normal(raw["normal"]), raw.get("height"), layer["name"])
    elif "height" in raw or layer.get("height_from_color"):
        height = raw.get("height")
        if height is None:
            lum = raw["basecolor"].mean(axis=2)
            height = np.clip(0.5 + (lum - soft_blur(lum, max(4, tex // 64))) * 2.0, 0, 1)
            raw["height"] = height
        raw["normal"] = normal_from_height(height, float(layer.get("height_normal", 4.0)) * tex / 1024.0)
    raw.pop("ao", None)
    # Prefilter to about one texel per output pixel so sampling does not alias.
    raw = {c: (decode_normal(resize(encode_normal(d), target)) if c == "normal" else resize(d, target))
           for c, d in raw.items()}
    if layer.get("strips"):
        maps = sample_strips(layer, raw, folder, size, ctx)
        return finish_texture_maps(layer, maps, ctx, size, None)
    rotate = int(layer.get("uv_rotate", 0))
    offset = None
    ids = None
    if layer.get("part_offset"):
        ids = part_ids(ctx, layer["part_offset"])
        offset = (hash01(ids, 1.0) * 17.0, hash01(ids, 2.0) * 17.0)
    px, py = uv_grid(size, repeat, rotate, offset)
    detile = layer.get("detile")
    maps = {}
    for channel, data in raw.items():
        if detile:
            options = detile if isinstance(detile, dict) else {}
            maps[channel] = hex_detile(data, repeat, size, seed=int(options.get("seed", 0)),
                                       cell=float(options.get("cell", 1.0)), vector=channel == "normal",
                                       coords=(px, py))
        else:
            sampled = sample_wrap(data, px * target, py * target)
            if channel == "normal":
                sampled /= np.linalg.norm(sampled, axis=2, keepdims=True) + 1e-8
            maps[channel] = sampled.astype(np.float32)
    if "normal" in maps and rotate:
        maps["normal"] = rotate_vectors(maps["normal"], rotate)
    return finish_texture_maps(layer, maps, ctx, size, ids)


def finish_texture_maps(layer: dict, maps: dict, ctx: MaskContext, size: int, ids) -> dict:
    variation = layer.get("part_variation")
    if variation:
        ids = part_ids(ctx, variation.get("map", "part_id")) if ids is None or variation.get("map") else ids
        shift = lambda salt: hash01(ids, salt) * 2.0 - 1.0
        color = maps["basecolor"]
        color = color * (1.0 + float(variation.get("brightness", 0.0)) * shift(3.0))[..., None]
        gray = color.mean(axis=2, keepdims=True)
        color = gray + (color - gray) * (1.0 + float(variation.get("saturation", 0.0)) * shift(4.0))[..., None]
        maps["basecolor"] = np.clip(color, 0, 1)
        if "roughness" in maps:
            maps["roughness"] = np.clip(maps["roughness"] + float(variation.get("roughness", 0.0)) * shift(5.0), 0, 1)
    if "tint" in layer:
        maps["basecolor"] = np.clip(maps["basecolor"] * np.asarray(layer["tint"], np.float32), 0, 1)
    if "saturation" in layer:
        gray = maps["basecolor"].mean(axis=2, keepdims=True)
        maps["basecolor"] = np.clip(gray + (maps["basecolor"] - gray) * float(layer["saturation"]), 0, 1)
    if "brightness" in layer:
        maps["basecolor"] = np.clip(maps["basecolor"] * float(layer["brightness"]), 0, 1)
    if "metallic" not in maps:
        maps["metallic"] = np.zeros((size, size), np.float32)
    return maps


def fill_maps(fill: dict, size: int) -> dict:
    maps = {}
    for channel in ("basecolor", "roughness", "metallic", "height"):
        if channel in fill:
            shape = (size, size, 3) if channel == "basecolor" else (size, size)
            maps[channel] = np.broadcast_to(np.asarray(fill[channel], np.float32), shape).copy()
    maps["normal"] = np.broadcast_to(np.array([0, 0, 1], np.float32), (size, size, 3)).copy()
    return maps



def mm_px(ctx: MaskContext, mm: float) -> int:
    """Pixels on this map for a width in millimeters (from the baked texel size)."""
    texel = ctx.texel_m() if (ctx.maps / "position.png").is_file() else 0.0
    if texel <= 0:
        return ctx.px(mm)  # no position map: treat as px of a 2048 map
    return max(1, int(round(float(mm) / 1000.0 / texel)))


def apply_halo(result: dict, maps: dict, alpha: np.ndarray, keep, halo: dict, ctx: MaskContext,
               name: str) -> None:
    """Soft transition around a hard-edged layer (paint chips), measured on Poly Haven maps.

    Around a chip the paint does not stop at a line: it thins out, so the metal shows through
    a few millimeters past the chip (metallic and color fade out, not cut), and the paint near
    it is darker, greyer and often rougher (old, broken paint film) for 5 to 15 mm. Its edge
    is a small step in the normal map. halo = {
      "fringe_mm": 3, "fringe": 0.35       chip material bleeding out, fading to 0 (thin paint)
      "granular": true                      ...as crumbling grains of metal, not a blurred ring
      "width_mm": 10, "adjust": {...}       paint change near chips (adjust_maps keys)
      "strength": 1, "noise": 0.5, "noise_mm": 8, "seed": n   irregular, not an even ring
      "gain": 6                             how far the blurred chip mask counts as "near"
      "lip_mm": 1, "lip": 0.004             height raised just outside the chip (paint edge)
    }"""
    outside = 1.0 - np.clip(alpha, 0, 1)
    if keep is not None:
        outside = outside * keep
    amount = float(halo.get("noise", 0.5))
    if amount > 0:
        n = ctx.noise({"size_m": float(halo.get("noise_mm", 8)) / 1000.0, "octaves": 4, "gain": 0.55,
                       "seed": int(halo.get("seed", 31))})
        n = np.clip((n - 0.5) * 2.2 + 0.5, 0, 1)
        outside = outside * np.clip(1.0 - amount + amount * 2.0 * n, 0, 1.6)

    def ring(mm: float, gamma: float = 1.0) -> np.ndarray:
        spread = ctx.island_blur(alpha, mm_px(ctx, mm))
        return np.clip(spread * float(halo.get("gain", 6.0)), 0, 1) ** gamma * outside

    log_parts = []
    if halo.get("adjust"):
        a = np.clip(ring(float(halo.get("width_mm", 10)), 1.0) * float(halo.get("strength", 1.0)), 0, 1)
        changed = adjust_maps(result, halo["adjust"])
        for channel, data in changed.items():
            if channel in ("height", "normal"):
                continue
            w = a[..., None] if data.ndim == 3 else a
            result[channel] = result[channel] + (data - result[channel]) * w
        log_parts.append(f"halo {a.mean():.3f}")
    if halo.get("fringe"):
        spread = ctx.island_blur(alpha, mm_px(ctx, float(halo.get("fringe_mm", 3))))
        if halo.get("granular", True):
            # Paint crumbles into grains near a chip instead of fading like a blur: grains of
            # metal show through, more of them the closer to the chip (Poly Haven welding cart).
            seed = int(halo.get("seed", 31))
            n = ctx.noise({"size_m": 0.0025, "octaves": 2, "gain": 0.7, "seed": seed + 6})
            n = (n - n[n > 0].mean()) / max(float(n[n > 0].std()), 1e-3)  # zero mean, unit spread
            a = np.clip((spread * 2.5 - 0.55 + n * 0.25) * 4.0, 0, 1) * outside
        else:
            a = np.clip(spread * float(halo.get("gain", 6.0)), 0, 1) * outside
        a = np.clip(a * float(halo["fringe"]), 0, 1)
        for channel in ("basecolor", "roughness", "metallic"):
            if channel in maps:
                data = np.asarray(maps[channel], np.float32)
                w = a[..., None] if data.ndim == 3 else a
                result[channel] = result[channel] + (data - result[channel]) * w
        log_parts.append(f"fringe {a.mean():.3f}")
    if halo.get("lip"):
        lip = ring(float(halo.get("lip_mm", 1.0)), 1.0)
        result["height"] = result["height"] + lip * float(halo["lip"])
        log_parts.append("lip")
    log(f"{name}: " + ", ".join(log_parts))


def adjust_maps(result: dict, adjust: dict) -> dict:
    """Relative change of what is already painted: ageing that shifts colour instead of covering it.

    adjust = {"saturation": -0.5 (fade) .. +, "brightness": +0.1, "contrast": -0.2,
              "hue": degrees, "tint": [r, g, b] (multiplied in, e.g. yellowing),
              "roughness": +0.15 (chalky) or -0.2 (polished), "metallic": delta}
    """
    color = result["basecolor"].copy()
    if "hue" in adjust:
        angle = np.radians(float(adjust["hue"]))
        cos, sin = np.cos(angle), np.sin(angle)
        k = 1.0 / 3.0
        sq = np.sqrt(k)
        m = np.array([[cos + (1 - cos) * k, k * (1 - cos) - sq * sin, k * (1 - cos) + sq * sin],
                      [k * (1 - cos) + sq * sin, cos + k * (1 - cos), k * (1 - cos) - sq * sin],
                      [k * (1 - cos) - sq * sin, k * (1 - cos) + sq * sin, cos + k * (1 - cos)]], np.float32)
        color = color @ m.T
    if "saturation" in adjust:
        gray = (color @ np.array([0.2126, 0.7152, 0.0722], np.float32))[..., None]
        color = gray + (color - gray) * (1.0 + float(adjust["saturation"]))
    if "contrast" in adjust:
        mean = color.mean(axis=(0, 1), keepdims=True)
        color = mean + (color - mean) * (1.0 + float(adjust["contrast"]))
    if "tint" in adjust:
        color = color * np.asarray(adjust["tint"], np.float32)
    if "brightness" in adjust:
        color = color + float(adjust["brightness"])
    maps = {"basecolor": np.clip(color, 0, 1), "height": result["height"].copy(), "normal": result["normal"].copy()}
    if "roughness" in adjust:
        maps["roughness"] = np.clip(result["roughness"] + float(adjust["roughness"]), 0, 1)
    if "metallic" in adjust:
        maps["metallic"] = np.clip(result["metallic"] + float(adjust["metallic"]), 0, 1)
    return maps


def crisp_field(ctx: MaskContext) -> np.ndarray:
    """Fine signed field in -1..1: a quarter per-texel grain, the rest 1.5 mm noise (cached)."""
    cached = getattr(ctx, "_crisp_field", None)
    if cached is not None:
        return cached
    size = ctx.size
    white = np.random.default_rng(1234).random((size, size), dtype=np.float32) * 2.0 - 1.0
    fine = ctx.noise({"size_m": 0.0015, "octaves": 2, "gain": 0.5, "seed": 991})
    fine = (fine - float(fine.mean())) / max(float(fine.std()), 1e-6) * 0.5
    field = np.clip(0.25 * white + 0.75 * fine, -1.0, 1.0).astype(np.float32)
    ctx._crisp_field = field
    return field


def crisp_transition(alpha: np.ndarray, amount: float, ctx: MaskContext) -> np.ndarray:
    """Turns a soft (blurred) mask edge into a grainy gradient. Only the ramp changes
    (weight 4a(1-a): 0 where the mask is 0 or 1), so the average coverage stays the same but
    no smooth airbrushed band is left in the color or roughness. Vini's rule: blur can make
    the gradient, but something crisp must sit on top of it."""
    if amount <= 0 or float(alpha.max(initial=0.0)) <= 0:
        return alpha
    ramp = 4.0 * alpha * (1.0 - alpha)
    return np.clip(alpha + amount * ramp * crisp_field(ctx), 0.0, 1.0).astype(np.float32)


def apply_detail(maps: dict, detail: dict, ctx: MaskContext) -> None:
    """Breaks a flat fill with fine structure: grain inside dirt, dust, grime and paint.

    detail = {"source": mask spec (usually a fine grunge such as dust, speckle or pitting),
              "color": brightness swing (0.3 = +-30 %), "roughness": swing, "height": swing}.
    The source is centred on its own mean, so the layer keeps its average colour.
    """
    spec = {k: v for k, v in detail.items() if k not in ("color", "roughness", "height")}
    field = ctx.evaluate(op_spec(spec))
    field = np.clip((field - float(field.mean())) * 2.0, -1.0, 1.0)
    if "basecolor" in maps and detail.get("color"):
        maps["basecolor"] = np.clip(maps["basecolor"] * (1.0 + float(detail["color"]) * field[..., None]), 0, 1)
    if "roughness" in maps and detail.get("roughness"):
        maps["roughness"] = np.clip(maps["roughness"] + float(detail["roughness"]) * field, 0, 1)
    if detail.get("height"):
        maps["height"] = maps["height"] + float(detail["height"]) * field


def library_material(layer: dict, ctx: MaskContext, work: Path, size: int) -> dict:
    """A material from library/materials/<name>.json: its own layer stack, composited to maps."""
    entry, params = library_entry("materials", layer["material"], layer.get("params"))
    layers = substitute(entry["layers"], params)
    # A material depends only on its layers and the baked maps, not on the layer's mask:
    # cache it (float16) so iterating on masks does not rebuild every material.
    # The key covers everything a material reads: baked maps, mask presets and the code.
    sources = sorted(ctx.maps.glob("*.png")) + sorted((LIBRARY / "masks").glob("*.json")) \
        + sorted(Path(__file__).resolve().parent.glob("*.py"))
    stamp = [ctx.extent, ctx.physical, ctx.px_factor() if ctx.physical or ctx.px_scale != 1 else 1.0] \
        + [[f.name, f.stat().st_mtime_ns, f.stat().st_size] for f in sources]
    key = hashlib.sha1(json.dumps([layers, size, str(ctx.maps), stamp, CACHE_VERSION],
                                  sort_keys=True, default=str).encode()).hexdigest()[:12]
    cached = work / f"material_{layer['material']}_{key}.npz"
    # Dots and short marks the material draws crisp on purpose (its "edge": "crisp" layers: the
    # brass flecks and scratches) are saved beside it, so vtd_check's hard-edge check (25) judges
    # them as marks, not as a hard dirt outline (rule 48: a material's flecks counted as 3 % of
    # the brass pot's lid).
    marks_file = work / f"material_{layer['material']}_{key}_marks.png"
    crisp = [sub["name"] for sub in layers if sub.get("edge") == "crisp"]
    if crisp:
        layer["_marks_file"] = str(marks_file)
    if cached.is_file() and (not crisp or marks_file.is_file()):
        with np.load(cached) as data:
            return {name: data[name].astype(np.float32) for name in data.files}
    sub_masks = work / f"material_{layer['material']}_{key}_masks" if crisp else None
    maps, _ = composite_layers(layers, ctx, LIBRARY / "materials", work, size, sub_masks)  # no story rules inside a material
    if crisp:
        marks = np.zeros((size, size), np.float32)
        for name in crisp:
            if (sub_masks / f"{name}.png").is_file():
                marks = np.maximum(marks, np.asarray(Image.open(sub_masks / f"{name}.png"), np.float32) / 255.0)
        Image.fromarray((np.clip(marks, 0, 1) * 255).astype(np.uint8)).save(marks_file)
    # height stays float32: half precision steps would show in the normal derived from it
    np.savez(cached, **{name: np.asarray(value, np.float32 if name == "height" else np.float16)
                        for name, value in maps.items()})
    return maps


def load_microsurface(setting) -> dict | None:
    """Relief per library material and per wear effect (library/microsurface.json), with a
    recipe's "microsurface" overrides. False turns the defaults off."""
    if setting is False:
        return None
    table = json.loads((LIBRARY / "microsurface.json").read_text(encoding="utf-8"))
    out = {"materials": {k: float(v["relief"]) for k, v in table["materials"].items()},
           "effects": {k: float(v["relief"]) for k, v in table["effects"].items()}}
    if isinstance(setting, dict):
        for group in ("materials", "effects"):
            out[group].update({k: float(v) for k, v in setting.get(group, {}).items()})
    return out


class Story:
    """Recipe-level wear settings for the top-level layer stack (not library materials).

    wear: "light" (default), "medium", "heavy", "none", a number 0-1, or a dict
          {"default": "light", "rust": "medium", ...} per effect. "medium" leaves masks as
          they are, which is how recipes written before this option looked.
    """

    def __init__(self, recipe: dict, regions):
        wear = recipe.get("wear", "light")
        if not isinstance(wear, dict):
            wear = {"default": wear}
        self.levels = {key: vtd_regions.intensity_value(value) for key, value in wear.items()}
        self.regions = regions
        self.micro = load_microsurface(recipe.get("microsurface", True))
        # "crisp": grain added to every soft wear-mask transition (crisp_transition). 0 = off.
        self.crisp = float(recipe.get("crisp", 0.0))

    def relief(self, layer: dict) -> float | None:
        """Default relief of a layer from library/microsurface.json (None = leave it as drawn)."""
        if self.micro is None or "fill" in layer or "adjust" in layer or "decal" in layer:
            return None
        effect = vtd_regions.layer_effect(layer)
        if effect not in ("base", "decal"):
            return self.micro["effects"].get(effect)
        if "material" in layer:
            return self.micro["materials"].get(layer["material"])
        return None  # scans are measured surfaces: their relief is real

    def level(self, effect: str) -> float:
        return self.levels.get(effect, self.levels.get("default", 0.25))


def selection(layer: dict, regions, size: int):
    """Hard clip of a layer to material regions ("only") or away from them ("except")."""
    keep = None
    if "only" in layer or "except" in layer:
        if regions is None or not regions.available:
            log(f"WARNING {layer['name']}: \"only\"/\"except\" need material_id.png (re-bake); ignored")
            return None
        if "only" in layer:
            keep = regions.select(layer["only"]).copy()
        if "except" in layer:
            out = 1.0 - regions.select(layer["except"])
            keep = out if keep is None else keep * out
    return keep


def rest_mask(spec: dict, ctx: "MaskContext") -> np.ndarray:
    """Where the eye rests: calm zones that keep the big color and tone but lose most of the
    fine detail (grain, pits, scratches, small grime). Artists keep detail at focal points
    (edges, cavities, contact zones) and leave open areas quiet; a texture with the same noise
    everywhere reads as generated (Vini, 16/12; Ayi Sanchez's hierarchy and "zones of
    intensity"). A low-frequency world-space noise picks about `share` of the surface,
    preferring island interiors away from folds and cavities."""
    position, valid = ctx.position()
    longest = float(max(ctx.extent))
    size_m = float(spec.get("size_m", max(0.06, 0.3 * longest)))
    noise = ctx.noise({"size_m": size_m, "octaves": 3, "gain": 0.45, "seed": int(spec.get("seed", 911))})
    # A second, smaller scale so small parts (a valve, brass fittings, a thin frame) also get
    # calm and busy zones instead of falling wholly inside one big zone (16/12).
    small = ctx.noise({"size_m": max(0.02, size_m / 4), "octaves": 2, "gain": 0.5,
                       "seed": int(spec.get("seed", 911)) + 1})
    noise = 0.8 * noise + 0.2 * small
    calm = np.ones(noise.shape, np.float32)
    edge_file = ctx.maps / "island_edge.png"
    if spec.get("interior", True) and edge_file.is_file():
        border = resize(load(edge_file, False, "r"), ctx.size)
        calm *= np.clip(1.0 - border * 1.2, 0, 1)
    curv_file = ctx.maps / "curvature.png"
    if spec.get("flat", True) and curv_file.is_file():
        curv = ctx.island_blur(np.abs(resize(load(curv_file, False, "r"), ctx.size) - 0.5), ctx.px(4))
        calm *= np.clip(1.0 - (curv - 0.03) / 0.09, 0, 1)
    score = noise * (0.5 + 0.5 * calm)
    share = float(spec.get("share", 0.35))
    values = score[valid]
    if values.size == 0:
        return np.zeros_like(score)
    hi = float(np.quantile(values, 1.0 - share * 0.6))
    lo = float(np.quantile(values, 1.0 - share * 1.4))
    rest = np.clip((score - lo) / max(hi - lo, 1e-4), 0, 1)
    rest = rest * rest * (3 - 2 * rest)
    return np.where(valid, rest, 0).astype(np.float32)


def apply_rest(result: dict, spec: dict, ctx: "MaskContext", keep: np.ndarray | None = None) -> np.ndarray:
    """Calm the fine detail inside the rest zones: each channel moves towards its own local
    average (island-aware), at two radii: texel noise (grain, pits, thin scratches) and small
    blotches. Big tones, part colors, metallic and decals placed later stay as they are."""
    rest = rest_mask(spec, ctx)
    if keep is not None:  # printed text, logos, chips and rust stay crisp wherever they sit
        rest = rest * (1.0 - np.clip(soft_blur(keep, ctx.px(4)) * 3.0, 0, 1))
    amount = float(spec.get("amount", 0.75))
    mid = float(spec.get("mid", 0.4))
    r1, r2 = ctx.px(spec.get("fine_px", 3)), ctx.px(spec.get("mid_px", 14))
    weight1, weight2 = rest * amount, rest * mid
    for channel in ("basecolor", "roughness", "height"):
        data = result[channel]
        planes = [data[..., i] for i in range(data.shape[2])] if data.ndim == 3 else [data]
        out = []
        for plane in planes:
            low1 = ctx.island_blur(plane, r1)
            low2 = ctx.island_blur(plane, r2)
            plane = plane + (low1 - plane) * weight1
            plane = plane + (low2 - plane) * weight2
            out.append(plane.astype(np.float32))
        result[channel] = np.stack(out, axis=2) if data.ndim == 3 else out[0]
    return rest


def composite_layers(layers: list, ctx: MaskContext, base: Path, work: Path, size: int, mask_dir,
                     story: Story | None = None, on_layer=None, until: str | None = None) -> tuple[dict, list]:
    result = {
        "basecolor": np.full((size, size, 3), 0.5, np.float32),
        "roughness": np.full((size, size), 0.5, np.float32),
        "metallic": np.zeros((size, size), np.float32),
        "height": np.full((size, size), 0.5, np.float32),
        "normal": np.broadcast_to(np.array([0, 0, 1], np.float32), (size, size, 3)).copy(),
    }
    report = []
    regions = story.regions if story else None
    decal_union = None
    saved_stack, saved_anchors = getattr(ctx, "stack", None), getattr(ctx, "anchors", None)
    ctx.stack, ctx.anchors = result, {}  # "stack:<channel>" and "layer:<name>" mask sources
    try:
        report = _composite(layers, ctx, base, work, size, mask_dir, story, on_layer, until, result, report,
                            regions, decal_union)
    finally:
        ctx.stack, ctx.anchors = saved_stack, saved_anchors
    if regions is not None:
        nonmetal = regions.nonmetal()
        if nonmetal is not None:  # rubber, glass, plastic... are never metal, whatever a layer painted
            result["metallic"] *= 1.0 - nonmetal
    return result, report


def _composite(layers, ctx, base, work, size, mask_dir, story, on_layer, until, result, report, regions,
               decal_union) -> list:
    for layer in layers:
        decal_alpha = None
        if "rest" in layer:
            rest = apply_rest(result, layer["rest"], ctx, decal_union)
            if mask_dir is not None:
                mask_dir.mkdir(parents=True, exist_ok=True)
                Image.fromarray((np.clip(rest, 0, 1) * 255).astype(np.uint8)).save(mask_dir / f"{layer['name']}.png")
            report.append({"layer": layer["name"], "effect": "rest", "coverage": round(float(rest.mean()), 4)})
            log(f"{layer['name']}: rest zones {rest.mean():.3f}")
            ctx.anchors[layer["name"]] = np.asarray(rest, np.float32)
            continue
        if "adjust" in layer:
            maps = adjust_maps(result, layer["adjust"])
        elif "decal" in layer:
            maps, decal_alpha = vtd_decals.project(layer["decal"], ctx)
        elif "material" in layer:
            maps = finish_texture_maps(layer, library_material(layer, ctx, work, size), ctx, size, None)
        elif "textures" in layer:
            maps = render_textures(layer, base, work, size, ctx)
        else:
            maps = fill_maps(layer.get("fill", {}), size)
        if "roughness_remap" in layer and "roughness" in maps:
            low, high = layer["roughness_remap"]
            maps["roughness"] = low + maps["roughness"] * (high - low)
        # Relief: how much of the layer's own normal and height detail reaches the result.
        # "normal_strength" (or "relief") wins; otherwise the microsurface table decides, so
        # scratches, dirt and films stay out of the normal map and smooth materials stay smooth.
        relief = layer.get("normal_strength", layer.get("relief"))
        if relief is None and story is not None:
            relief = story.relief(layer)
        if relief is not None:
            relief = float(relief)
            entry_relief = relief
            if relief <= 0.0:
                maps.pop("normal", None)
                if "height" in maps:
                    maps["height"] = result["height"].copy()
            else:
                if "normal" in maps and "fill" not in layer:
                    maps["normal"] = scale_normal(maps["normal"], relief)
                if "height" in maps:
                    # The height turns into normal detail at the end, so it is scaled too:
                    # otherwise a flattened paint still comes out hammered from its height map.
                    mean = float(np.mean(maps["height"]))
                    maps["height"] = mean + (maps["height"] - mean) * relief
        else:
            entry_relief = None
        own_height = "height" in maps and not (relief is not None and relief <= 0.0)
        if "height" not in maps:
            maps["height"] = result["height"].copy() + np.asarray(maps.pop("height_add", 0.0), np.float32)
        maps["height"] = maps["height"] + float(layer.get("height_offset", 0.0))
        if layer.get("detail"):
            for detail in (layer["detail"] if isinstance(layer["detail"], list) else [layer["detail"]]):
                apply_detail(maps, detail, ctx)
        for warning in lint_spec(layer.get("mask"), layer["name"]):
            log(f"WARNING {warning}")
        alpha = layer_mask(layer, ctx, getattr(ctx, "dirt_soften", True) if story is not None else False)
        if decal_alpha is not None:
            alpha = alpha * decal_alpha
            decal_union = alpha if decal_union is None else np.maximum(decal_union, alpha)
        entry = {"layer": layer["name"]}
        if entry_relief is not None:
            entry["relief"] = entry_relief
        stain = None
        if story is not None:
            effect = vtd_regions.layer_effect(layer)
            entry["effect"] = effect
            if effect not in ("base", "decal") and layer.get("intensity", True):
                opacity = float(layer.get("opacity", 1.0))
                level = story.level(effect)
                if opacity > 0 and abs(level - 0.5) > 1e-6:
                    seed = sum(map(ord, effect)) * 7  # one dropout pattern per effect: rust and chips co-occur
                    alpha = vtd_regions.apply_intensity(
                        alpha / opacity, level, lambda m, px: ctx.island_blur(m, ctx.px(px)),
                        lambda: ctx.noise({"size_m": 0.5, "octaves": 3, "gain": 0.5, "seed": 700 + seed})) * opacity
            keep = selection(layer, regions, size)
            if keep is not None:
                alpha = alpha * keep
            allow = regions.allow(effect) if regions is not None and layer.get("rules", True) else None
            if allow is not None:
                full, runoff_to = allow
                alpha_full = alpha * full
                if runoff_to.any():
                    # Rust and the like reach rubber, glass, plastic... only as dust or a stain that
                    # ran off the neighbouring metal: color and roughness, never metal or relief.
                    position, valid = ctx.position()
                    meters = position * np.asarray(ctx.extent, np.float32)
                    if keep is not None:
                        runoff_to = runoff_to * keep
                    near = vtd_regions.runoff(alpha_full, runoff_to, meters, valid)
                    stain = np.maximum(alpha_full, near * 0.55 * alpha.max(initial=0.0)).astype(np.float32)
                alpha = alpha_full.astype(np.float32)
        if layer.get("height_blend"):
            alpha = alpha * height_blend(maps["height"], result["height"], layer["height_blend"])
        # Inside a library material (story None) every layer above the first gets the same grain
        # on its soft edges: gloss and dull patches, tone blotches and orange peel were smooth
        # clouds, which read as blur on every painted part.
        if story is not None:
            crisp = layer.get("crisp", story.crisp)
            if "crisp" not in layer and (dirt_soften(layer, getattr(ctx, "dirt_soften", True)) or has_soften(layer.get("mask"))):
                # soften already puts clumps and grain in the fade: the full crisp dither on top
                # turned it into salt and pepper (boots, training round 1).
                crisp *= SOFT_CRISP
            soft_layer = vtd_regions.layer_effect(layer) not in ("base", "decal")
        else:
            crisp = layer.get("crisp", MATERIAL_CRISP)
            soft_layer = layer is not layers[0] and "decal" not in layer
        if crisp and soft_layer:
            alpha = crisp_transition(alpha, float(crisp), ctx)
            if stain is not None:
                stain = np.maximum(alpha, crisp_transition(stain, float(crisp), ctx))
        if layer.get("height_edge") == "sharp" or (story is not None and vtd_regions.layer_effect(layer) in ("chips", "rust")):
            # Chips and rust keep their torn, crisp outline inside rest zones: rest calms noise, never damage.
            decal_union = alpha if decal_union is None else np.maximum(decal_union, alpha)
        ctx.anchors[layer["name"]] = alpha
        if mask_dir is not None:
            mask_dir.mkdir(parents=True, exist_ok=True)
            shown = alpha if stain is None else stain
            Image.fromarray((np.clip(shown, 0, 1) * 255).astype(np.uint8)).save(mask_dir / f"{layer['name']}.png")
            if layer.get("_marks_file") and Path(layer["_marks_file"]).is_file():
                marks = np.asarray(Image.open(layer["_marks_file"]), np.float32) / 255.0
                if marks.shape == shown.shape:
                    Image.fromarray((np.clip(marks * shown, 0, 1) * 255).astype(np.uint8)).save(
                        mask_dir / f"{layer['name']}.marks.png")
        # Height steps at a mask edge become a ridge line in the normal map. Unless the layer
        # asks for a crisp step (chips, scratches: "height_edge": "sharp"), its height is
        # blended through a softened copy of the mask.
        height_alpha = alpha
        if layer.get("height_edge", "soft") != "sharp":
            height_alpha = ctx.island_blur(alpha, max(2, size // 512))
        modes = blend_modes(layer)
        for channel, data in maps.items():
            a = height_alpha if channel == "height" else alpha
            if stain is not None and channel in ("basecolor", "roughness"):
                a = stain
            mode = modes.get(channel, "normal")
            if channel == "height" and not own_height:
                mode = "normal" if mode != "none" else mode  # no height of its own: keep the stack's
            if mode == "none":
                continue
            if mode != "normal":
                data = blend_value(result[channel], np.asarray(data, np.float32), mode, channel)
                if mode == "replace":
                    a = (a > 1e-3).astype(np.float32)
            if vtd_fast.AVAILABLE and result[channel].shape == np.shape(data) \
                    and result[channel].dtype == np.float32 and result[channel].flags.writeable:
                blend = vtd_fast.blend3d if data.ndim == 3 else vtd_fast.blend2d
                blend(result[channel], np.asarray(data), np.asarray(a, np.float32))
                continue
            a = a[..., None] if data.ndim == 3 else a
            if result[channel].dtype == np.float32 and result[channel].flags.writeable \
                    and result[channel].shape == np.shape(data):
                result[channel] += (data - result[channel]) * a  # in place: no full-size temporaries
            else:
                result[channel] = result[channel] * (1 - a) + data * a
        if layer.get("halo") and float(alpha.max(initial=0.0)) > 0:
            apply_halo(result, maps, alpha, keep if story is not None else None, layer["halo"], ctx, layer["name"])
        entry["coverage"] = round(float(alpha.mean()), 4)
        if stain is not None:
            entry["runoff_coverage"] = round(float((stain - alpha).mean()), 4)
        report.append(entry)
        log(f"{layer['name']}: coverage {alpha.mean():.3f}" + (f" ({entry['effect']})" if "effect" in entry else ""))
        if on_layer is not None:
            on_layer(layer, alpha if stain is None else stain, result, entry)
        if until is not None and layer["name"] == until:
            break
    return report


BLEND_MODES = ("normal", "multiply", "screen", "overlay", "soft_light", "add", "subtract", "darken",
               "lighten", "replace", "none")
CHANNELS = ("basecolor", "roughness", "metallic", "height", "normal")


def blend_modes(layer: dict) -> dict:
    """{channel: mode} for a layer's "blend" and "channels" keys (unset channels: normal)."""
    blend = layer.get("blend", {})
    modes = {c: blend for c in CHANNELS} if isinstance(blend, str) else dict(blend)
    if "channels" in layer:
        for channel in CHANNELS:
            if channel not in layer["channels"]:
                modes[channel] = "none"
    for channel, mode in modes.items():
        if channel not in CHANNELS:
            raise SystemExit(f"layer {layer.get('name')}: blend names an unknown channel {channel!r}")
        if mode not in BLEND_MODES:
            raise SystemExit(f"layer {layer.get('name')}: unknown blend mode {mode!r} ({', '.join(BLEND_MODES)})")
        if channel == "normal" and mode not in ("normal", "none", "replace"):
            # normals are directions, not values: detail on top goes through height or RNM
            raise SystemExit(f"layer {layer.get('name')}: the normal channel takes normal, replace or none")
    return modes


def blend_value(below: np.ndarray, top: np.ndarray, mode: str, channel: str) -> np.ndarray:
    """What the layer would put on the channel at full mask, for a blend mode. The mask then
    mixes it in as usual, so every mode fades with the mask and the layer opacity."""
    if mode == "replace":
        return top
    if mode == "multiply":
        out = below * top
    elif mode == "screen":
        out = 1.0 - (1.0 - below) * (1.0 - top)
    elif mode == "overlay":
        out = np.where(below < 0.5, 2.0 * below * top, 1.0 - 2.0 * (1.0 - below) * (1.0 - top))
    elif mode == "soft_light":
        out = (1.0 - 2.0 * top) * below * below + 2.0 * top * below
    elif mode == "add":
        out = below + (top - 0.5)
    elif mode == "subtract":
        out = below - (top - 0.5)
    elif mode == "darken":
        out = np.minimum(below, top)
    elif mode == "lighten":
        out = np.maximum(below, top)
    else:
        raise ValueError(mode)
    low = 0.0 if channel != "height" else -np.inf  # height may leave 0-1 until it is normalized
    return np.clip(out, low, 1.0 if channel != "height" else np.inf).astype(np.float32)


def height_blend(top: np.ndarray, below: np.ndarray, options) -> np.ndarray:
    """0-1: where the layer's surface stands above the stack's (Designer's Height Blend).
    With "level", the layer is a flat surface at that height: mud or water filling the low
    parts. contrast 0 gives a soft ramp 0.1 high, 1 a hard cut."""
    options = options if isinstance(options, dict) else {}
    contrast = float(np.clip(options.get("contrast", 0.7), 0.0, 1.0))
    width = 0.1 * (1.0 - contrast) + 1e-3
    surface = float(options["level"]) if "level" in options else top
    diff = surface + float(options.get("offset", 0.0)) - below
    if options.get("invert"):
        diff = -diff
    return np.clip(diff / width + 0.5, 0.0, 1.0).astype(np.float32)


def mesh_info(maps: Path) -> dict:
    path = maps / "mesh_info.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def build_context(recipe: dict, base: Path, work: Path, size: int, px_scale: float = 1.0):
    """MaskContext, material regions and story settings for a recipe."""
    maps = (base / recipe.get("maps", "maps")).resolve()
    info = mesh_info(maps)
    extent = recipe.get("bbox_size") or info.get("bbox_size_m") or (1.0, 1.0, 1.0)
    physical = recipe.get("physical_scale", True)
    regions = vtd_regions.Regions(maps, size, recipe.get("material_classes"), recipe.get("material_rules"))
    ctx = MaskContext(base, maps, size, work, extent, physical=physical, px_scale=px_scale,
                      ground_m=float(recipe.get("ground_m", 0.0)), regions=regions if regions.available else None,
                      antialias=recipe.get("antialias", True))
    ctx.dirt_soften = recipe.get("dirt_soften", True)
    if regions.available:
        for row in regions.report():
            log(f"material {row['id']}: {row['material'] or row['object']}"
                f"{'/' + row['object'] if row.get('id_color') else ''}{row.get('id_color', '')} -> {row['class']} ({row['why']}), "
                f"{row['share'] * 100:.1f} % of the texels")
    return ctx, Story(recipe, ctx.regions)


def preview_sheet(frames: list, out: Path, thumb: int = 256) -> Path:
    """One row per layer: its mask, the basecolor so far and the roughness so far."""
    from PIL import ImageDraw
    label_h = 18
    sheet = Image.new("RGB", (thumb * 3, (thumb + label_h) * len(frames)), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    for row, (title, mask, color, rough) in enumerate(frames):
        y = row * (thumb + label_h)
        draw.text((4, y + 3), title, fill=(230, 230, 230))
        for col, image in enumerate((mask, color, rough)):
            sheet.paste(image.resize((thumb, thumb), Image.BILINEAR), (col * thumb, y + label_h))
    path = out / "preview_sheet.png"
    sheet.save(path)
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("recipe", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--vtd", default=None)
    parser.add_argument("--save-masks", action="store_true", help="write each layer's final mask")
    parser.add_argument("--preview", type=int, metavar="SIZE",
                        help="fast look at a smaller size (e.g. 512): writes preview_sheet.png with every "
                             "layer's mask and the result after it; pixel radii are scaled to match")
    parser.add_argument("--until", metavar="LAYER", help="stop after this layer (with --preview: iterate on one layer)")
    parser.add_argument("--size", type=int, help="override the recipe size")
    args = parser.parse_args()

    recipe = json.loads(args.recipe.read_text(encoding="utf-8"))
    base = args.recipe.resolve().parent
    recipe_size = int(recipe.get("size", 2048))
    size = int(args.preview or args.size or recipe_size)
    work = args.out / "work"
    work.mkdir(parents=True, exist_ok=True)
    if not vtd_fast.AVAILABLE:
        log("numba is not installed: compositing runs on numpy (all cores, but several times slower); "
            "pip install numba")
    ctx, story = build_context(recipe, base, work, size, px_scale=size / recipe_size)
    log(f"object {ctx.extent} m, wear {recipe.get('wear', 'light')}, physical scale "
        f"{'on' if ctx.physical else 'off'}")

    mask_dir = args.out / "masks" if args.save_masks else None
    frames = []

    def keep_frame(layer, alpha, result, entry):
        if args.preview:
            def gray(a):
                return Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).convert("RGB")
            frames.append((f"{layer['name']}  [{entry.get('effect', '')}]  coverage {entry['coverage'] * 100:.1f} %",
                           gray(alpha), Image.fromarray((np.clip(result["basecolor"], 0, 1) * 255).astype(np.uint8)),
                           gray(result["roughness"])))

    result, report = composite_layers(recipe["layers"], ctx, base, work, size, mask_dir, story,
                                      on_layer=keep_frame, until=args.until)
    regions = ctx.regions.report() if ctx.regions is not None else []
    if args.preview:
        out = args.out
        Image.fromarray((np.clip(result["basecolor"], 0, 1) * 255).astype(np.uint8)).save(out / "basecolor.png")
        sheet = preview_sheet(frames, out)
        print(json.dumps({"out": str(out), "size": size, "preview": str(sheet), "layers": report,
                          "materials": regions}, indent=2))
        return
    args.vtd = args.vtd or default_vtd()

    out = args.out
    height = np.clip(result["height"], 0, 1)
    detail = normal_from_height(height, float(recipe.get("height_normal_strength", 6.0)) * size / 1024.0)
    normal = rnm(result["normal"] / np.linalg.norm(result["normal"], axis=2, keepdims=True), detail)
    if recipe.get("base_normal"):
        # The mesh's own normal map (baked from a high-poly: bolts, vents, embossed letters)
        # under everything the layers add.
        base_path = (base / recipe["base_normal"]).resolve()
        base_n = load_rgb(base_path, Image.open(base_path).size[0])  # 16-bit bakes keep their precision
        base_n = decode_normal(resize(base_n, size))
        if recipe.get("base_normal_directx"):
            base_n[..., 1] = -base_n[..., 1]
        normal = rnm(base_n / np.linalg.norm(base_n, axis=2, keepdims=True), normal)

    Image.fromarray((np.clip(result["basecolor"], 0, 1) * 255).astype(np.uint8)).save(out / "basecolor.png")
    for channel in ("roughness", "metallic"):
        Image.fromarray((np.clip(result[channel], 0, 1) * 255).astype(np.uint8)).save(out / f"{channel}.png")
    Image.fromarray((height * 65535).astype(np.uint16)).save(out / "height.png")
    Image.fromarray((encode_normal(normal) * 255).astype(np.uint8)).save(out / "normal.png")

    orm_cmd = [args.vtd, "pbr", "pack-orm", "--roughness", str(out / "roughness.png"),
               "--metallic", str(out / "metallic.png"), "--output", str(out / "orm.png")]
    if recipe.get("ambient_occlusion"):
        ao = resize(load((base / recipe["ambient_occlusion"]).resolve(), False, "r"), size)
        Image.fromarray((np.clip(ao, 0, 1) * 255).astype(np.uint8)).save(work / "orm_ao.png")
        orm_cmd += ["--ao", str(work / "orm_ao.png")]
    run(orm_cmd)
    print(json.dumps({"out": str(out), "size": size, "normal": "OpenGL", "layers": report,
                      "materials": regions}, indent=2))


if __name__ == "__main__":
    main()
