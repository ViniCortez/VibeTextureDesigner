"""Shared image helpers: full-precision PNG reading and writing, resizing that respects UV islands
and tiling, wrap sampling, 3D noise, anti-tiling.

Everything works on float32 numpy arrays in 0-1. Noise is evaluated on the baked position
map, so it lives in object space: it never repeats and has no UV seams.
"""

from __future__ import annotations

import json
import re
import struct
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

import vtd_fast


# ---------------------------------------------------------------- loading and saving
def file_name(layer: str) -> str:
    """The name of a layer as a file name: a decal is called after its text, and "165/80 R13" would be a folder."""
    return re.sub(r'[/\\:*?"<>|]', "-", layer)


def mesh_info(maps: Path) -> dict:
    """What the bake wrote about the mesh (size in meters, meters per texel), {} when it wrote nothing."""
    path = maps / "mesh_info.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def read_png16(path: Path) -> np.ndarray | None:
    """A 16-bit PNG at full precision: (h, w) for grey, (h, w, 3) for RGB (alpha is dropped).
    None for anything else.

    Pillow keeps only the high byte of 16-bit RGB (position-based projections come out in steps)
    and turns 16-bit grey into solid white when it is converted to RGB."""
    path = Path(path)
    with open(path, "rb") as file:
        head = file.read(33)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR" or head[24] != 16:
        return None
    kind = head[25]
    if kind == 0:
        return np.asarray(Image.open(path)).astype(np.float32) / 65535.0
    if kind not in (2, 6):
        return None
    if kind == 2 and head[28] == 0:
        rows = _plain_rows(path)
        if rows is not None:
            return rows
    # Filtered rows (Poly Haven, Substance, Photoshop): Pillow undoes the filters in C, once for
    # the high bytes and once for the low ones.
    high = np.asarray(Image.open(path)).astype(np.float32)[..., :3]
    image = Image.open(path)
    image.tile = [_low_bytes(tile) for tile in image.tile]
    low = np.asarray(image).astype(np.float32)[..., :3]
    return (high * 256.0 + low) / 65535.0


def _low_bytes(tile):
    """The same PNG tile read as little-endian, so that Pillow hands out the low byte."""
    args = tile[3] if isinstance(tile[3], str) else tile[3][0]
    args = args.replace(";16B", ";16L")
    return tile._replace(args=args) if hasattr(tile, "_replace") else (*tile[:3], args)


def _plain_rows(path: Path) -> np.ndarray | None:
    """Fast read of unfiltered 16-bit RGB, as bake_mesh_maps.py and write_png16 store it."""
    data = path.read_bytes()
    pos, idat = 8, []
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        if data[pos + 4:pos + 8] == b"IDAT":
            idat.append(data[pos + 8:pos + 8 + length])
        pos += 12 + length
    width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    raw = np.frombuffer(zlib.decompress(b"".join(idat)), dtype=np.uint8).reshape(height, 1 + width * 6)
    if raw[:, 0].any():
        return None
    return raw[:, 1:].copy().view(">u2").reshape(height, width, 3).astype(np.float32) / 65535.0


def read_png16_rgb(path: Path) -> np.ndarray | None:
    """read_png16 for the callers that want RGB only (None for grey and 8-bit files)."""
    data = read_png16(path)
    return data if data is not None and data.ndim == 3 else None


PNG_LEVEL = 4  # half the time of zlib's own 6 for 2 to 4 % more bytes


def write_png16(path: Path, pixels: np.ndarray) -> None:
    """16-bit RGB PNG with unfiltered rows, the layout the bake writes and every VTD tool reads
    at full precision."""
    data = np.ascontiguousarray((np.clip(pixels, 0.0, 1.0) * 65535.0 + 0.5).astype(">u2"))
    height, width, _ = data.shape
    rows = np.zeros((height, 1 + width * 6), np.uint8)
    rows[:, 1:] = data.view(np.uint8).reshape(height, width * 6)

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 16, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(rows.tobytes(), PNG_LEVEL)) + chunk(b"IEND", b""))


def to_8bit(data: np.ndarray) -> np.ndarray:
    """0-1 to 0-255, rounded: plain truncation darkened every map by half a level."""
    return (np.clip(data, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


def read_float(path: Path, color: bool) -> np.ndarray:
    """An image file as float 0-1, (h, w, 3) or (h, w), 16-bit files at full precision."""
    data = read_png16(path) if Path(path).suffix.lower() == ".png" else None
    if data is None:
        image = Image.open(path)
        if image.mode.startswith("I") or image.mode == "F":  # 16-bit TIFF and the like
            data = np.asarray(image, dtype=np.float32) / (1.0 if image.mode == "F" else 65535.0)
        else:
            data = np.asarray(image.convert("RGB" if color else "L"), dtype=np.float32) / 255.0
    if color and data.ndim == 2:
        return np.repeat(data[..., None], 3, axis=2)
    if not color and data.ndim == 3:
        return data @ np.array([0.299, 0.587, 0.114], np.float32)  # Pillow's own grey
    return data


def load_rgb(path: Path, size: int) -> np.ndarray:
    """A color image as (size, size, 3) floats. Baked maps of a mesh go through
    MaskContext.baked instead, which never mixes two UV islands."""
    return resize_plain(read_float(path, True), size)


# ---------------------------------------------------------------- resizing
def _planes(data: np.ndarray, fn) -> np.ndarray:
    if data.ndim == 2:
        return fn(data)
    return np.stack([fn(data[..., c]) for c in range(data.shape[2])], axis=2)


def resize_plain(data: np.ndarray, size: int) -> np.ndarray:
    """Bilinear resize to size x size."""
    if data.shape[:2] == (size, size):
        return data
    return _planes(data, lambda a: np.asarray(Image.fromarray(a.astype(np.float32)).resize(
        (size, size), Image.BILINEAR), dtype=np.float32))


def resize_tileable(data: np.ndarray, height: int, width: int) -> np.ndarray:
    """Shrinks a tiling texture and keeps its finest detail: a Lanczos filter (the bilinear one
    averages about four texels into two) over a wrapped copy (filtering each border from one side
    only drew a faint line at every repeat). An axis that would grow keeps its size."""
    h, w = data.shape[:2]
    height, width = min(height, h), min(width, w)
    if (height, width) == (h, w):
        return data
    pad_y, pad_x = (int(np.ceil(3.0 * a / b)) + 1 for a, b in ((h, height), (w, width)))  # Lanczos reaches 3 texels

    def one(plane):
        wrapped = Image.fromarray(np.pad(plane.astype(np.float32), ((pad_y, pad_y), (pad_x, pad_x)), mode="wrap"))
        small = wrapped.resize((width, height), Image.LANCZOS, box=(pad_x, pad_y, pad_x + w, pad_y + h))
        return np.clip(np.asarray(small, dtype=np.float32), 0.0, 1.0)
    return _planes(data, one)


def pick_index(source: int, size: int) -> np.ndarray:
    """Nearest source row (or column) for every row of a `size` map: ids are picked, never mixed."""
    return np.minimum(((np.arange(size) + 0.5) * source / size).astype(np.int64), source - 1)


def resize_within(data: np.ndarray, labels: np.ndarray, size: int, own: np.ndarray | None = None) -> np.ndarray:
    """Resizes a baked map to size x size without mixing UV islands: an output texel averages only
    the source texels that carry the label found at its centre (or its label in `own`, the labels at
    the new size). Uncovered texels (label 0) get 0.

    A plain resize of the position map averages a border texel with the empty space or with the
    island next to it, which sits somewhere else on the mesh: on the ottoman 10 % of the covered
    texels of a 512 preview landed in the wrong place in 3D."""
    n = labels.shape[0]
    if n == size:
        return data * (labels > 0)[..., None] if data.ndim == 3 else data * (labels > 0)
    pick = pick_index(n, size)
    own = labels[pick][:, pick] if own is None else own
    scale = n / size
    if scale > 1.0:  # area under the output texel
        low = np.arange(size) * scale
        first = np.floor(low).astype(np.int64)
        taps = [(first + k, np.clip(np.minimum(low + scale, first + k + 1) - np.maximum(low, first + k), 0.0, None))
                for k in range(int(np.ceil(scale)) + 1)]
    else:  # bilinear
        centre = (np.arange(size) + 0.5) * scale - 0.5
        first = np.floor(centre).astype(np.int64)
        taps = [(first + k, 1.0 - np.abs(first + k - centre)) for k in (0, 1)]
    taps = [(np.clip(i, 0, n - 1), w.astype(np.float32)) for i, w in taps if w.any()]
    total = np.zeros((size, size) + data.shape[2:], np.float32)
    weight = np.zeros((size, size), np.float32)
    for rows, wy in taps:
        for cols, wx in taps:
            w = np.outer(wy, wx) * (labels[rows][:, cols] == own)
            weight += w
            total += data[rows][:, cols] * (w[..., None] if data.ndim == 3 else w)
    alone = (own > 0) & (weight <= 1e-6)  # no source texel of its island around it: the nearest one
    if alone.any():
        weight[alone], total[alone] = 1.0, data[pick][:, pick][alone]
    weight = np.where(own > 0, weight, np.inf)
    return (total / (weight[..., None] if data.ndim == 3 else weight)).astype(np.float32)


# ---------------------------------------------------------------- sampling
def _cubic_weights(t: np.ndarray) -> list:
    t2 = t * t
    t3 = t2 * t
    return [-0.5 * t3 + t2 - 0.5 * t, 1.5 * t3 - 2.5 * t2 + 1.0, -1.5 * t3 + 2.0 * t2 + 0.5 * t, 0.5 * t3 - 0.5 * t2]


def sample_wrap(image: np.ndarray, x: np.ndarray, y: np.ndarray, cubic: bool = False) -> np.ndarray:
    """Lookup with wrap-around; x, y in pixels, whole numbers at texel centres. Works for 2D and
    3D arrays. Bilinear, or with cubic=True Catmull-Rom, which keeps the finest detail of a scan
    when the lookup falls between texels (bilinear averages half of it away)."""
    h, w = image.shape[:2]
    if cubic and vtd_fast.AVAILABLE:
        planes = np.ascontiguousarray(image if image.ndim == 3 else image[..., None], np.float32)
        out = vtd_fast.sample_cubic(planes, np.ascontiguousarray(x, np.float64).ravel(), np.ascontiguousarray(y, np.float64).ravel())
        return out.reshape(np.shape(x) + image.shape[2:])
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    tx, ty = (x - x0).astype(np.float32), (y - y0).astype(np.float32)
    if image.ndim == 3:
        tx, ty = tx[..., None], ty[..., None]
    if cubic:
        out = 0.0
        wx = _cubic_weights(tx)
        for j, wy in enumerate(_cubic_weights(ty)):
            rows = (y0 + j - 1) % h
            out = out + wy * sum(image[rows, (x0 + i - 1) % w] * wx[i] for i in range(4))
        return out.astype(np.float32)
    x0 %= w
    y0 %= h
    x1, y1 = (x0 + 1) % w, (y0 + 1) % h
    top = image[y0, x0] * (1 - tx) + image[y0, x1] * tx
    bottom = image[y1, x0] * (1 - tx) + image[y1, x1] * tx
    return top * (1 - ty) + bottom * ty


# ---------------------------------------------------------------- noise
def _hash(ix: np.ndarray, iy: np.ndarray, iz: np.ndarray, seed: int) -> np.ndarray:
    h = (ix * 73856093) ^ (iy * 19349663) ^ (iz * 83492791) ^ (seed * 2654435761)
    h = (h ^ (h >> 13)) * 1274126177
    h = h ^ (h >> 16)
    return (h & 0xFFFFFF).astype(np.float32) / float(0xFFFFFF)


def value_noise3(p: np.ndarray, seed: int) -> np.ndarray:
    """Smooth value noise in 0-1 for points p (..., 3)."""
    i = np.floor(p).astype(np.int64)
    f = (p - i).astype(np.float32)
    f = f * f * f * (f * (f * 6 - 15) + 10)
    out = 0.0
    for dz in (0, 1):
        wz = f[..., 2] if dz else 1 - f[..., 2]
        for dy in (0, 1):
            wy = f[..., 1] if dy else 1 - f[..., 1]
            for dx in (0, 1):
                wx = f[..., 0] if dx else 1 - f[..., 0]
                out = out + _hash(i[..., 0] + dx, i[..., 1] + dy, i[..., 2] + dz, seed) * wx * wy * wz
    return out


def _rotation(ax: float, ay: float, az: float) -> np.ndarray:
    cx, sx, cy, sy, cz, sz = np.cos(ax), np.sin(ax), np.cos(ay), np.sin(ay), np.cos(az), np.sin(az)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return (rz @ ry @ rx).astype(np.float32)


OCTAVE_ROTATIONS = [_rotation(0.0, 0.0, 0.0), _rotation(0.6, 0.3, 0.9), _rotation(1.1, 0.8, 0.2),
                    _rotation(0.4, 1.3, 0.7), _rotation(0.9, 0.5, 1.4), _rotation(1.4, 1.0, 0.5)]
FAST_ROTATIONS = np.ascontiguousarray(np.stack(OCTAVE_ROTATIONS), dtype=np.float32)
# The classic list leaves the first octave on the object's own axes: on a box its cells print
# straight, square edges. The "natural" noise style turns every octave.
NATURAL_ROTATIONS = np.ascontiguousarray(np.stack([_rotation(0.5, 0.65, 0.35)] + OCTAVE_ROTATIONS[1:]), dtype=np.float32)


def _fbm3_points(points: np.ndarray, scale: np.ndarray, octaves: int, gain: float, seed: int) -> np.ndarray:
    """Unnormalized fractal value noise for points (N, 3); the same math as value_noise3,
    with the lattice hash split per axis so the eight corners share most of the work."""
    p = points * scale
    total, amp, norm = 0.0, 1.0, 0.0
    for octave in range(int(octaves)):
        rotated = p @ OCTAVE_ROTATIONS[octave % len(OCTAVE_ROTATIONS)].T + octave * 17.31
        i = np.floor(rotated).astype(np.int64)
        f = (rotated - i).astype(np.float32)
        f = f * f * f * (f * (f * 6 - 15) + 10)
        s = (seed + octave * 101) * 2654435761
        hx = (i[:, 0] * 73856093, (i[:, 0] + 1) * 73856093)
        hy = (i[:, 1] * 19349663, (i[:, 1] + 1) * 19349663)
        hz = (i[:, 2] * 83492791, (i[:, 2] + 1) * 83492791)
        value = 0.0
        for dz in (0, 1):
            wz = f[:, 2] if dz else 1 - f[:, 2]
            for dy in (0, 1):
                wy = f[:, 1] if dy else 1 - f[:, 1]
                hyz = hy[dy] ^ hz[dz] ^ s
                for dx in (0, 1):
                    wx = f[:, 0] if dx else 1 - f[:, 0]
                    h = hx[dx] ^ hyz
                    h = (h ^ (h >> 13)) * 1274126177
                    h = h ^ (h >> 16)
                    corner = (h & 0xFFFFFF).astype(np.float32) / float(0xFFFFFF)
                    value = value + corner * wx * wy * wz
        total = total + value * amp
        norm += amp
        amp *= gain
        p = p * 2.0
    return (total / norm).astype(np.float32)


def parallel_points(fn, points: np.ndarray, *args) -> np.ndarray:
    """Runs fn(points_chunk, *args) -> (n,) over chunks of points in VTD's threads. numpy releases
    the GIL in its array loops, so chunks run in parallel; small chunks also stay in cache."""
    out = np.empty(points.shape[0], np.float32)
    vtd_fast.run_ranges(points.shape[0], lambda lo, hi: out.__setitem__(slice(lo, hi), fn(points[lo:hi], *args)))
    return out


def _fbm3_raw(points: np.ndarray, scale, octaves: int, gain: float, seed: int) -> np.ndarray:
    points = np.ascontiguousarray(points, np.float32)
    scale = np.ascontiguousarray(np.broadcast_to(np.asarray(scale, np.float32), (3,)))
    if vtd_fast.AVAILABLE:
        return vtd_fast.fbm3_raw(points, scale, FAST_ROTATIONS, int(octaves), float(gain), int(seed))
    return parallel_points(_fbm3_points, points, scale, octaves, gain, seed)


def _stretch(values: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """values with the 1 and 99 % points of the reference at 0 and 1."""
    low, high = np.percentile(reference, (1, 99)) if reference.size else (0.0, 1.0)
    return np.clip((values - low) / max(high - low, 1e-5), 0.0, 1.0).astype(np.float32)


def fbm3_values(points: np.ndarray, scale, octaves: int = 5, gain: float = 0.5, seed: int = 0) -> np.ndarray:
    """fbm3() for a list of points (N, 3) of the box: the covered texels of a map."""
    values = _fbm3_raw(points, scale, octaves, gain, seed)
    return _stretch(values, values)


def fbm3(position: np.ndarray, scale, octaves: int = 5, gain: float = 0.5, seed: int = 0,
         valid: np.ndarray | None = None) -> np.ndarray:
    """Fractal noise over a position map (..., 3), stretched to 0-1 on the valid pixels.

    scale: float or [x, up, depth] cells across the object's bounding box (position map
    channel order). A large up value with small x/depth gives vertical streaks.
    """
    flat = np.asarray(position, np.float32).reshape(-1, 3)
    keep = valid.reshape(-1) if valid is not None else np.ones(flat.shape[0], bool)
    # Only texels covered by the mesh are evaluated; the empty ones sit at the origin.
    total = np.empty(flat.shape[0], np.float32)
    total[keep] = _fbm3_raw(flat[keep], scale, octaves, gain, seed)
    if not keep.all():
        total[~keep] = _fbm3_raw(np.zeros((1, 3), np.float32), scale, octaves, gain, seed)[0]
    return _stretch(total, total[keep] if keep.any() else total).reshape(position.shape[:-1])


# ---------------------------------------------------------------- anti-tiling
def uv_grid(size: int, repeat=1, rotate_deg: int = 0, offset=None):
    """Lookup positions (px, py) in texture repeats for a size x size map (row-down).

    rotate_deg turns the texture on the surface by 0/90/180/270 degrees (wood grain
    direction); offset is a per-pixel (du, dv) pair in repeats, e.g. from a part-id map.
    """
    rx, ry = (repeat, repeat) if np.isscalar(repeat) else repeat
    v, u = np.meshgrid((np.arange(size) + 0.5) / size, (np.arange(size) + 0.5) / size, indexing="ij")
    k = (int(rotate_deg) // 90) % 4
    for _ in range(k):
        u, v = v, 1.0 - u
    px, py = u * float(rx), v * float(ry)
    if offset is not None:
        px, py = px + offset[0], py + offset[1]
    return px.astype(np.float32), py.astype(np.float32)


def hex_detile(texture: np.ndarray, repeat, size: int, seed: int = 0, rotate: bool = False,
               cell: float = 1.0, power: float = 4.0, vector: bool = False,
               coords: tuple[np.ndarray, np.ndarray] | None = None) -> np.ndarray:
    """Tile `texture` `repeat` times over a size x size image without visible repetition.

    Stochastic hex tiling: every cell of a triangle grid reads the texture at its own random
    offset (and rotation, when the material has no direction), and the three cells around a
    pixel are blended with sharpened barycentric weights. The blend keeps the texture's
    variance so it does not wash out. `cell` is the grid cell size in texture repeats.
    vector=True: `texture` holds decoded unit normals (h, w, 3); they are rotated with their
    cell and averaged, then renormalized.
    coords: optional (px, py) lookup positions in texture repeats (row-down), replacing the
    plain `repeat` grid, e.g. rotated or offset per part.
    """
    h, w = texture.shape[:2]
    if coords is None:
        px, py = uv_grid(size, repeat)
    else:
        px, py = coords
    gx = (px - py / np.sqrt(3.0)) / cell
    gy = (py * 2.0 / np.sqrt(3.0)) / cell
    bx, by = np.floor(gx), np.floor(gy)
    fx, fy = gx - bx, gy - by
    upper = fx + fy > 1.0
    corners = [
        (np.where(upper, 1, 0), np.where(upper, 1, 0), np.where(upper, fx + fy - 1, 1 - fx - fy)),
        (np.ones_like(bx), np.zeros_like(bx), np.where(upper, 1 - fy, fx)),
        (np.zeros_like(bx), np.ones_like(bx), np.where(upper, 1 - fx, fy)),
    ]
    mean = texture.reshape(-1, *texture.shape[2:]).mean(axis=0)
    acc, wsum, w2sum = 0.0, 0.0, 0.0
    for cx, cy, weight in corners:
        ix, iy = (bx + cx).astype(np.int64), (by + cy).astype(np.int64)
        ox, oy = _hash(ix, iy, np.zeros_like(ix), seed), _hash(ix, iy, np.ones_like(ix), seed)
        sx, sy = px, py
        if not rotate:  # whole texels: a fraction would blur every cell by a different amount
            ox, oy = np.round(ox * w) / w, np.round(oy * h) / h
        if rotate:
            angle = _hash(ix, iy, np.full_like(ix, 2), seed) * 2 * np.pi
            c, s = np.cos(angle), np.sin(angle)
            sx, sy = px * c - py * s, px * s + py * c
        sample = sample_wrap(texture, (sx + ox) * w - 0.5, (sy + oy) * h - 0.5, cubic=True)
        if vector and rotate:
            # Lookup rotated by +angle in row-down image space shows the texture rotated by
            # +angle in the normal map's green-up frame, so the vectors turn the same way.
            nx, ny = sample[..., 0] * c - sample[..., 1] * s, sample[..., 0] * s + sample[..., 1] * c
            sample = np.stack([nx, ny, sample[..., 2]], axis=2)
        wt = np.power(np.clip(weight, 0, 1), power).astype(np.float32)
        if texture.ndim == 3:
            wt = wt[..., None]
        if vector:
            acc = acc + sample * wt
        else:
            acc = acc + (sample - mean) * wt
        wsum = wsum + wt
        w2sum = w2sum + wt * wt
    if vector:
        out = acc / np.maximum(wsum, 1e-8)
        return (out / np.maximum(np.linalg.norm(out, axis=2, keepdims=True), 1e-6)).astype(np.float32)
    return (mean + acc / np.sqrt(np.maximum(w2sum, 1e-8))).astype(np.float32)
