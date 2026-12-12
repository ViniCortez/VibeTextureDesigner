"""Composite PBR material layers through masks into final texture maps.

A JSON recipe lists layers from bottom to top. Each layer is a library material, a set of
scanned/photo texture maps or a flat fill, optionally limited by a mask. Per layer, base
color, roughness, metallic, height and the material's own normal (microsurface) are
blended. The final normal combines the blended material normals with a normal derived from
the composite height (chips, layer edges) using reoriented normal mapping. An ORM texture
is packed with `vtd pbr pack-orm`.

Recipe keys:
  size, ambient_occlusion, height_normal_strength (default 6.0)
  bbox_size                   [x, up, depth] meters of the baked mesh bounds ("streaks" masks)
  maps                        mesh map folder (position, world_space_normals, ...); needed by
                              "noise" masks. Default: "maps" next to the recipe.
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
    normal_strength           scales the material normal (0 flattens it), default 1
    height_offset             added to the layer height (negative = chipped below paint)
    height_edge               "soft" (default): height blends through a softened mask, so a
                              dirt or stain edge never draws a ridge in the normal map;
                              "sharp" for real steps (paint chips, cuts, scratches)
    opacity                   0-1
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

Mask spec (every key optional except the source):
  "source": path | "map:<name>" | "noise" | "grunge" | "preset" | "streaks" | another spec
             ("mask" is accepted as an alias of "source"). "map:curvature" reads
             <maps>/curvature.png from the recipe's maps folder.
  grunge only: "name" (see `python tools/vtd_grunge.py`), "scale", "seed" and the grunge's
              own params. Evaluated in 3D meters on the position map: no tiling, no seams.
  preset only: "name" of library/masks/<name>.json and "params": {...}.
  noise only: "scale": float or [x, up, depth] cells across the object, "octaves" (5),
              "gain" (0.5), "seed". Evaluated in 3D on the position map: no tiling, no seams.
  "channel": "r"|"g"|"b"     e.g. "g" of world_space_normals = up-facing amount
  "warp": {"amount": a, "scale": s, "seed": n}   breaks the mask edge with 3D noise added
                             before the levels (a / 40 = value swing; 8-16 typical). It is
                             continuous across UV seams and only moves the soft edge.
  "wobble": 0.03             map:position only (default 0.03 = 3 % of the bounding box):
                             bends the position plane with 3D noise so region bands never
                             cut a straight line across tubes, rims and panels. 0 = off.
  "blur": px, "invert": bool, "levels": [low, high], "gamma": g,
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
Order: source, channel, ops, warp, blur, invert, levels, gamma, grow, edge_falloff, border.
Paths are relative to the recipe file.

Usage: python tools/layer_composite.py recipe.json --out <dir> [--vtd <vtd executable>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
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

LIBRARY = Path(__file__).resolve().parent.parent / "library"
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


def box_blur(data: np.ndarray, radius: int) -> np.ndarray:
    if radius < 1:
        return data
    if vtd_fast.AVAILABLE and data.ndim == 2:
        return vtd_fast.box_blur(data, radius)
    out = data
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (radius + 1, radius)
        padded = np.pad(out, pad, mode="edge")
        cumsum = np.cumsum(padded, axis=axis, dtype=np.float64)
        upper = np.take(cumsum, np.arange(2 * radius + 1, cumsum.shape[axis]), axis=axis)
        lower = np.take(cumsum, np.arange(0, cumsum.shape[axis] - 2 * radius - 1), axis=axis)
        out = ((upper - lower) / (2 * radius + 1)).astype(np.float32)
    return out


def soft_blur(mask: np.ndarray, pixels: int) -> np.ndarray:
    """Three box blurs approximate a Gaussian."""
    for _ in range(3):
        mask = box_blur(mask, max(1, int(pixels) // 3))
    return mask


def grow(mask: np.ndarray, pixels: int) -> np.ndarray:
    """Soft dilation: blur, then boost the falloff."""
    return np.clip(np.maximum(mask, soft_blur(mask, pixels) * 2.5), 0.0, 1.0)


def remap(mask: np.ndarray, invert: bool, levels) -> np.ndarray:
    if invert:
        mask = 1.0 - mask
    low, high = levels or (0.0, 1.0)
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
    t = base + np.array([0.0, 0.0, 1.0], np.float32)
    u = detail * np.array([-1.0, -1.0, 1.0], np.float32)
    r = t * np.sum(t * u, axis=2, keepdims=True) / t[..., 2:3] - u
    return r / np.linalg.norm(r, axis=2, keepdims=True)


# ---------------------------------------------------------------- masks
class MaskContext:
    def __init__(self, base: Path, maps: Path, size: int, work: Path, extent=(1.0, 1.0, 1.0)):
        self.base, self.maps, self.size, self.work = base, maps, size, work
        self.extent = [float(v) for v in extent]
        self._position = None
        self._valid = None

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
        coverage = soft_blur(weight, pixels)
        return np.where(coverage > 1e-3, total / np.maximum(coverage, 1e-3), mask).astype(np.float32)

    def noise(self, spec: dict) -> np.ndarray:
        params = {key: spec.get(key) for key in ("scale", "octaves", "gain", "seed")}
        position = self.maps / "position.png"
        stamp = [position.stat().st_mtime_ns, position.stat().st_size] if position.is_file() else None
        key = hashlib.sha1(json.dumps([params, self.size, str(self.maps), stamp]).encode()).hexdigest()[:12]
        cached = self.work / f"noise_{key}.npy"
        if cached.is_file():
            return np.load(cached)
        position, valid = self.position()
        data = fbm3(position, spec.get("scale", 4.0), int(spec.get("octaves", 5)),
                    float(spec.get("gain", 0.5)), int(spec.get("seed", 0)), valid)
        np.save(cached, data)
        return data

    def grunge(self, spec: dict) -> np.ndarray:
        """Procedural grunge from the library (tools/vtd_grunge.py), evaluated in meters."""
        params = {k: v for k, v in spec.items() if k not in POST_KEYS and k not in ("source", "mask")}
        position = self.maps / "position.png"
        stamp = [position.stat().st_mtime_ns, self.extent] if position.is_file() else None
        key = hashlib.sha1(json.dumps([params, self.size, str(self.maps), stamp], sort_keys=True).encode()).hexdigest()[:12]
        cached = self.work / f"grunge_{key}.npy"
        if cached.is_file():
            return np.load(cached)
        position, valid = self.position()
        meters = position * np.asarray(self.extent, np.float32)
        name = params.pop("name")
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
        erode = int(spec.get("erode", 2))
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
        spread = int(round(float(options.get("spread", 8)) * self.size / 2048))  # px of a 2048 map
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
        elif isinstance(source, str) and source.startswith("map:"):
            mask = resize(load(self.maps / f"{source[4:]}.png", False, spec.get("channel")), self.size)
            if source == "map:position" and spec.get("wobble", 0.03):
                # A position band is a flat plane in 3D and cuts a ruler-straight line across
                # tubes and panels. Bending the plane with 3D noise keeps every region mask
                # organic, continuous across UV seams, and never adds mask elsewhere.
                amount = float(spec.get("wobble", 0.03))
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
            mask = self.island_blur(mask, int(spec["blur"]))
        if spec.get("breakup"):
            mask = self.breakup(mask, spec["breakup"])
        mask = remap(mask, bool(spec.get("invert")), spec.get("levels"))
        if spec.get("gamma"):
            mask = np.power(mask, float(spec["gamma"]))
        if spec.get("grow"):
            mask = np.clip(np.maximum(mask, self.island_blur(mask, int(spec["grow"])) * 2.5), 0.0, 1.0)
        if spec.get("edge_falloff"):
            inside = mask
            mask = inside * np.clip((1.0 - self.island_blur(inside, int(spec["edge_falloff"]))) * 2.0, 0.0, 1.0)
        if spec.get("border"):
            band = self.island_blur(mask, int(spec["border"]))
            mask = np.clip(4.0 * band * (1.0 - band), 0.0, 1.0)
        return mask.astype(np.float32)


POST_KEYS = ("channel", "ops", "warp", "blur", "breakup", "invert", "levels", "gamma", "grow", "edge_falloff", "border")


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


def layer_mask(layer: dict, ctx: MaskContext) -> np.ndarray:
    alpha = np.full((ctx.size, ctx.size), float(layer.get("opacity", 1.0)), np.float32)
    if "mask" not in layer:
        return alpha
    mask = ctx.evaluate(legacy_spec(layer))
    for op in layer.get("mask_ops") or []:
        mask = combine(mask, ctx.evaluate(op_spec(op)), op.get("op", "multiply"))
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
    stamp = [ctx.extent] + [[f.name, f.stat().st_mtime_ns, f.stat().st_size] for f in sources]
    key = hashlib.sha1(json.dumps([layers, size, str(ctx.maps), stamp, CACHE_VERSION],
                                  sort_keys=True, default=str).encode()).hexdigest()[:12]
    cached = work / f"material_{layer['material']}_{key}.npz"
    if cached.is_file():
        with np.load(cached) as data:
            return {name: data[name].astype(np.float32) for name in data.files}
    maps, _ = composite_layers(layers, ctx, LIBRARY / "materials", work, size, None)
    # height stays float32: half precision steps would show in the normal derived from it
    np.savez(cached, **{name: np.asarray(value, np.float32 if name == "height" else np.float16)
                        for name, value in maps.items()})
    return maps


def composite_layers(layers: list, ctx: MaskContext, base: Path, work: Path, size: int, mask_dir) -> tuple[dict, list]:
    result = {
        "basecolor": np.full((size, size, 3), 0.5, np.float32),
        "roughness": np.full((size, size), 0.5, np.float32),
        "metallic": np.zeros((size, size), np.float32),
        "height": np.full((size, size), 0.5, np.float32),
        "normal": np.broadcast_to(np.array([0, 0, 1], np.float32), (size, size, 3)).copy(),
    }
    report = []
    for layer in layers:
        if "adjust" in layer:
            maps = adjust_maps(result, layer["adjust"])
        elif "material" in layer:
            maps = finish_texture_maps(layer, library_material(layer, ctx, work, size), ctx, size, None)
        elif "textures" in layer:
            maps = render_textures(layer, base, work, size, ctx)
        else:
            maps = fill_maps(layer.get("fill", {}), size)
        if "roughness_remap" in layer and "roughness" in maps:
            low, high = layer["roughness_remap"]
            maps["roughness"] = low + maps["roughness"] * (high - low)
        if "normal" in maps:
            maps["normal"] = scale_normal(maps["normal"], float(layer.get("normal_strength", 1.0)))
        if "height" not in maps:
            maps["height"] = result["height"].copy()
        maps["height"] = maps["height"] + float(layer.get("height_offset", 0.0))
        if layer.get("detail"):
            apply_detail(maps, layer["detail"], ctx)
        for warning in lint_spec(layer.get("mask"), layer["name"]):
            log(f"WARNING {warning}")
        alpha = layer_mask(layer, ctx)
        if mask_dir is not None:
            mask_dir.mkdir(parents=True, exist_ok=True)
            Image.fromarray((np.clip(alpha, 0, 1) * 255).astype(np.uint8)).save(mask_dir / f"{layer['name']}.png")
        # Height steps at a mask edge become a ridge line in the normal map. Unless the layer
        # asks for a crisp step (chips, scratches: "height_edge": "sharp"), its height is
        # blended through a softened copy of the mask.
        height_alpha = alpha
        if layer.get("height_edge", "soft") != "sharp":
            height_alpha = ctx.island_blur(alpha, max(2, size // 512))
        for channel, data in maps.items():
            a = height_alpha if channel == "height" else alpha
            if vtd_fast.AVAILABLE and result[channel].shape == np.shape(data) \
                    and result[channel].dtype == np.float32 and result[channel].flags.writeable:
                blend = vtd_fast.blend3d if data.ndim == 3 else vtd_fast.blend2d
                blend(result[channel], np.asarray(data), np.asarray(a, np.float32))
                continue
            a = a[..., None] if data.ndim == 3 else a
            result[channel] = result[channel] * (1 - a) + data * a
        report.append({"layer": layer["name"], "coverage": round(float(alpha.mean()), 4)})
        log(f"{layer['name']}: coverage {alpha.mean():.3f}")
    return result, report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("recipe", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--vtd", default=None)
    parser.add_argument("--save-masks", action="store_true", help="write each layer's final mask")
    args = parser.parse_args()

    args.vtd = args.vtd or default_vtd()
    recipe = json.loads(args.recipe.read_text(encoding="utf-8"))
    base = args.recipe.resolve().parent
    size = int(recipe.get("size", 2048))
    work = args.out / "work"
    work.mkdir(parents=True, exist_ok=True)
    ctx = MaskContext(base, (base / recipe.get("maps", "maps")).resolve(), size, work,
                      recipe.get("bbox_size", (1.0, 1.0, 1.0)))

    mask_dir = args.out / "masks" if args.save_masks else None
    result, report = composite_layers(recipe["layers"], ctx, base, work, size, mask_dir)

    out = args.out
    height = np.clip(result["height"], 0, 1)
    detail = normal_from_height(height, float(recipe.get("height_normal_strength", 6.0)) * size / 1024.0)
    normal = rnm(result["normal"] / np.linalg.norm(result["normal"], axis=2, keepdims=True), detail)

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
    print(json.dumps({"out": str(out), "size": size, "normal": "OpenGL", "layers": report}, indent=2))


if __name__ == "__main__":
    main()
