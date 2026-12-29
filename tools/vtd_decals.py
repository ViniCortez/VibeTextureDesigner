"""Decals projected onto the mesh in 3D: stickers, stencilled numbers, warning labels, logos.

A recipe layer with "decal" places an RGBA image on the surface through the baked position
and normal maps, so it lands on the right part however the UVs are cut, with no script of
your own. Wear layers above it (chips, dirt, dust) then age the decal with the paint.

  {"name": "warning_sticker", "decal": {
      "image": "decals/warning.png",       RGBA image, relative to the recipe
      "at": [0.42, 0.55, 0.0],             center, 0-1 of the bounding box [x, up, depth]
                                           (or "at_m": meters from the box's low corner)
      "normal": [0, 0, -1],                the direction the decal faces (out of the surface)
      "size_m": [0.6, 0.2],                width and height in meters (one number: width,
                                           height from the image's aspect)
      "up": [0, 1, 0],                     decal "up" (default world up), "rotate": degrees
      "around": [0.5, 0.5, 0],             optional: lettering on a circle round this point (0-1 of
                                           the box), as on a tire, lid or dial; "at" gives the
                                           radius, "turn" slides it along (degrees, clockwise)
      "wrap": [0.5, 0, 0.5],               optional: a label rolled round a can, a bottle or a jar whose
                                           axis goes through this point (0-1 of the box) along "up";
                                           "at" is its center, on the surface ("normal" is not needed)
      "ink": true,                         optional: printed on paper, so white is where none lies
      "depth_m": 0.1,                      how far in front of / behind the center plane it
                                           still projects (default half its smaller side)
      "angle": 60,                         faces turned further than this from "normal" get
                                           none (soft falloff), so it never smears onto sides
      "roughness": 0.35, "metallic": 0,    optional: the decal's own roughness / metallic
      "height": 0.002                      optional: added height (a thick sticker edge,
                                           molded letters), negative for engraved print
      "bevel_px": 4                        optional: the height ramps up over this many texels
  }, "opacity": 0.95}

Find "at" and "normal" by pointing at a texel of any texture of the set (e.g. the
basecolor opened in an image editor):

  python tools/vtd_decals.py locate <maps dir> <x px> <y px> [--image-size 2048]

The layer's own "mask" still applies (multiplied in), and the mask source
{"source": "decal", ...same keys...} gives the decal's coverage alone, e.g. to keep dirt
off a fresh sticker.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vtd_image import load_rgb, read_png16  # noqa: E402


def _unit(v) -> np.ndarray:
    v = np.asarray(v, np.float64)
    return v / max(np.linalg.norm(v), 1e-9)


def frame(normal, up=(0.0, 1.0, 0.0), rotate: float = 0.0):
    """Right, up and normal axes of a decal facing `normal` (x, up, depth frame)."""
    n = _unit(normal)
    u = np.asarray(up, np.float64)
    if abs(float(np.dot(_unit(u), n))) > 0.95:  # facing up or down: use depth as up
        u = np.array([0.0, 0.0, -1.0])
    u = _unit(u - n * np.dot(u, n))
    r = _unit(np.cross(u, n))
    if rotate:
        a = np.radians(float(rotate))
        r, u = r * np.cos(a) + u * np.sin(a), -r * np.sin(a) + u * np.cos(a)
    return r, u, n


def load_decal(path: Path) -> Image.Image:
    """The decal as an RGBA image. A 16-bit grey print is scaled to 8 bits here: Pillow's own
    conversion clips it to solid white."""
    if not path.is_file():
        raise SystemExit(f"decal image missing: {path}")
    grey = read_png16(path) if path.suffix.lower() == ".png" else None
    if grey is not None and grey.ndim == 2:
        return Image.fromarray(np.rint(grey * 255.0).astype(np.uint8)).convert("RGBA")
    return Image.open(path).convert("RGBA")


def _sample(image: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Bilinear lookup of an RGBA image, clamped at its border; u, v in 0-1 (v up).

    Colors are weighed by their alpha: the pixels around a letter are transparent black, and mixed
    in as they are they drew a dark fringe round every print (white on white dropped to 0.80)."""
    image = np.concatenate([image[..., :3] * image[..., 3:], image[..., 3:]], axis=2)
    h, w = image.shape[:2]
    x = np.clip(u * w - 0.5, 0, w - 1)
    y = np.clip((1.0 - v) * h - 0.5, 0, h - 1)
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
    tx, ty = (x - x0)[..., None], (y - y0)[..., None]
    top = image[y0, x0] * (1 - tx) + image[y0, x1] * tx
    bottom = image[y1, x0] * (1 - tx) + image[y1, x1] * tx
    out = top * (1 - ty) + bottom * ty
    return np.concatenate([out[..., :3] / np.maximum(out[..., 3:], 1e-4), out[..., 3:]], axis=-1)


def _box(a: np.ndarray, r: int) -> np.ndarray:
    """Mean over a (2r+1)^2 window (summed-area table), edges clamped."""
    p = np.pad(a.astype(np.float64), r + 1, mode="edge")
    c = p.cumsum(0).cumsum(1)
    k = 2 * r + 1
    out = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return (out / (k * k))[: a.shape[0], : a.shape[1]].astype(np.float32)


def project(spec: dict, ctx) -> tuple[dict, np.ndarray]:
    """(maps, alpha) of a decal spec on the context's mesh maps."""
    position, valid = ctx.position()
    if not spec:  # a material whose print is optional ("$print"): nothing is printed
        blank = np.zeros(position.shape[:2], np.float32)
        return {"basecolor": np.zeros((*blank.shape, 3), np.float32)}, blank
    extent = np.asarray(ctx.extent, np.float64)
    meters = position.astype(np.float64) * extent
    normals = ctx.world_normals()
    if normals is None:
        raise SystemExit(f"decals need {ctx.maps / 'world_space_normals.png'} (bake_mesh_maps.py output)")
    if "image" not in spec or not ("at" in spec or "at_m" in spec):
        raise SystemExit("a decal needs an \"image\" and its place, \"at\" (0-1 of the bounds) or \"at_m\" (see tools/vtd_decals.py)")
    image = load_decal((ctx.base / spec["image"]).resolve())
    if spec.get("at_m") is not None:
        center = np.asarray(spec["at_m"], np.float64)
    else:
        center = np.asarray(spec["at"], np.float64) * extent
    size = spec.get("size_m", 0.3)
    if np.isscalar(size):
        size = [float(size), float(size) * image.size[1] / image.size[0]]
    width, height = (float(v) for v in size)
    right, up, n = frame(spec.get("normal", (0.0, 0.0, -1.0)), spec.get("up", (0.0, 1.0, 0.0)),
                         float(spec.get("rotate", 0.0)))
    depth = float(spec.get("depth_m", 0.5 * min(width, height)))
    rel = meters - center
    u = rel @ right / width + 0.5
    v = rel @ up / height + 0.5
    if spec.get("around") is not None:
        # Lettering that runs round a wheel, a lid or a dial: its baseline is a circle.
        hub = np.asarray(spec["around"], np.float64) * extent
        arm = center - hub
        radius = float(np.hypot(arm @ right, arm @ up))
        if radius < height:
            raise SystemExit("a decal \"around\" a point needs its place (\"at\") away from that point: the distance is the radius of the circle")
        out = meters - hub
        x, y = out @ right, out @ up
        turn = np.arctan2(x, y) - np.radians(float(spec.get("turn", 0.0))) - np.arctan2(arm @ right, arm @ up)
        turn = (turn + np.pi) % (2.0 * np.pi) - np.pi
        u = turn * radius / width + 0.5
        v = (np.hypot(x, y) - radius) / height + 0.5
    d, looks = rel @ n, normals @ n
    if spec.get("wrap") is not None:
        # A label rolled round a can, a bottle or a jar (rule 74): its width runs along the circle and its height along "up", the
        # axis. Projected flat it is squeezed at the sides and ends where the side turns away.
        axis = _unit(spec.get("up", (0.0, 1.0, 0.0)))
        hub = np.asarray(spec["wrap"], np.float64) * extent
        arm = center - hub
        arm = arm - (arm @ axis) * axis
        radius = float(np.linalg.norm(arm))
        if radius < 1e-4:
            raise SystemExit("a decal that is to \"wrap\" needs its place (\"at\") on the surface, away from the axis: the distance is the radius")
        front = arm / radius
        side = np.cross(axis, front)  # to the right for who looks at it from outside
        out = meters - hub
        away = out - (out @ axis)[..., None] * axis
        reach = np.linalg.norm(away, axis=-1)
        u, v = np.arctan2(away @ side, away @ front) * radius / width + 0.5, rel @ axis / height + 0.5
        d = reach - radius
        depth = float(spec.get("depth_m", 0.25 * radius))
        looks = (normals * away).sum(-1) / np.maximum(reach, 1e-9)
    inside = valid & (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1) & (np.abs(d) <= depth)
    cos_limit = np.cos(np.radians(float(spec.get("angle", 60.0))))
    facing = np.clip((looks - cos_limit) / 0.15, 0.0, 1.0)
    # Prefilter the image to about one texel per decal texel, so small decals do not alias.
    texel = ctx.texel_m() or 0.001
    target = max(8, int(np.ceil(width / texel)))
    if target < image.size[0]:
        image = image.resize((target, max(8, int(round(target * image.size[1] / image.size[0])))), Image.LANCZOS)
    pixels = np.asarray(image, np.float32) / 255.0
    rgba = np.zeros(position.shape[:2] + (4,), np.float32)
    rgba[inside] = _sample(pixels, u[inside], v[inside])
    if spec.get("ink"):
        # Printed on paper: white is where the paper stays bare, so what the paper soaks up shows there and not on the ink.
        ink = np.clip((1.0 - rgba[..., :3].min(-1)) * 1.6, 0.0, 1.0)
        rgba[..., :3] = np.clip(1.0 - (1.0 - rgba[..., :3]) / np.maximum(ink, 1e-3)[..., None], 0.0, 1.0)
        rgba[..., 3] *= ink
    alpha = (rgba[..., 3] * facing * inside).astype(np.float32)
    maps = {"basecolor": rgba[..., :3].copy()}
    shape = alpha.shape
    if "roughness" in spec:
        maps["roughness"] = np.full(shape, float(spec["roughness"]), np.float32)
    if "metallic" in spec:
        maps["metallic"] = np.full(shape, float(spec["metallic"]), np.float32)
    if "height" in spec:
        # Embossed (or with a negative height, engraved) print: the rise ramps up over
        # "bevel_px" texels inside the mark, like the molded letters of a Poly Haven bake,
        # instead of a one-texel cliff that the normal map turns into a hairline.
        bevel = float(spec.get("bevel_px", 0))
        ramp = alpha
        if bevel > 0:
            ramp = np.minimum(np.clip((_box(alpha, max(1, int(round(bevel)))) - 0.5) * 2.0, 0.0, 1.0), alpha)
        maps["height_add"] = (float(spec["height"]) * ramp / np.maximum(alpha, 1e-3)).astype(np.float32)
    return maps, alpha


def coverage(spec: dict, maps: Path, size: int, base: Path) -> np.ndarray:
    """Where a decal lies on the mesh, 0-1, outside a recipe: a part that is a label takes its shape from the picture."""
    info_path = maps / "mesh_info.json"
    extent = json.loads(info_path.read_text())["bbox_size_m"] if info_path.is_file() else [1.0, 1.0, 1.0]
    position = load_rgb(maps / "position.png", size)
    valid = position.max(-1) > 0
    meters = position * np.asarray(extent, np.float32)
    pairs = valid[:, 1:] & valid[:, :-1]
    texel = float(np.median(np.linalg.norm(np.diff(meters, axis=1), axis=-1)[pairs])) if pairs.any() else 0.001
    ctx = SimpleNamespace(maps=maps, base=base, extent=extent, position=lambda: (position, valid), texel_m=lambda: texel,
                          world_normals=lambda: load_rgb(maps / "world_space_normals.png", size) * 2.0 - 1.0)
    return project(spec, ctx)[1]


def locate(maps: Path, x: float, y: float, image_size: int | None = None) -> dict:
    """3D position and normal of a texel, in the units a decal's "at" and "normal" take."""
    info_path = maps / "mesh_info.json"
    extent = json.loads(info_path.read_text())["bbox_size_m"] if info_path.is_file() else [1.0, 1.0, 1.0]
    position = load_rgb(maps / "position.png", Image.open(maps / "position.png").size[0])
    normals = load_rgb(maps / "world_space_normals.png", position.shape[0]) * 2.0 - 1.0
    scale = position.shape[0] / float(image_size or position.shape[0])
    px, py = int(x * scale), int(y * scale)
    p, n = position[py, px], normals[py, px]
    if p.sum() <= 1e-4:
        raise SystemExit(f"texel ({x}, {y}) is outside the UV islands")
    n = n / max(np.linalg.norm(n), 1e-9)
    return {"at": [round(float(v), 4) for v in p], "at_m": [round(float(v * e), 4) for v, e in zip(p, extent)],
            "normal": [round(float(v), 3) for v in n]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    loc = sub.add_parser("locate", help="print at / at_m / normal for a texel")
    loc.add_argument("maps", type=Path)
    loc.add_argument("x", type=float)
    loc.add_argument("y", type=float)
    loc.add_argument("--image-size", type=int, help="size of the image the pixel was read on")
    args = parser.parse_args()
    print(json.dumps(locate(args.maps, args.x, args.y, args.image_size)))


if __name__ == "__main__":
    main()
