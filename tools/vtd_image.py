"""Shared image helpers: precise 16-bit map loading, wrap sampling, 3D noise, anti-tiling.

Everything works on float32 numpy arrays in 0-1. Noise is evaluated on the baked position
map, so it lives in object space: it never repeats and has no UV seams.
"""

from __future__ import annotations

import zlib
from pathlib import Path

import numpy as np
from PIL import Image

import vtd_fast


# ---------------------------------------------------------------- loading
def read_png16_rgb(path: Path) -> np.ndarray | None:
    """Full-precision read of unfiltered 16-bit RGB PNGs (as bake_mesh_maps writes them).

    PIL drops 16-bit RGB to 8 bits, which quantizes position-based projections."""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos, idat, header = 8, [], None
    while pos < len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        if tag == b"IHDR":
            header = body
        elif tag == b"IDAT":
            idat.append(body)
        pos += 12 + length
    width, height = int.from_bytes(header[0:4], "big"), int.from_bytes(header[4:8], "big")
    if header[8] != 16 or header[9] != 2 or header[12] != 0:
        return None
    raw = np.frombuffer(zlib.decompress(b"".join(idat)), dtype=np.uint8).reshape(height, 1 + width * 6)
    if np.any(raw[:, 0] != 0):
        return None  # filtered rows: fall back to PIL
    pixels = raw[:, 1:].copy().view(">u2").reshape(height, width, 3)
    return pixels.astype(np.float32) / 65535.0


def load_rgb(path: Path, size: int) -> np.ndarray:
    precise = read_png16_rgb(path)
    if precise is not None:
        if precise.shape[0] != size:
            precise = np.stack([np.asarray(Image.fromarray(precise[..., c]).resize((size, size), Image.BILINEAR))
                                for c in range(3)], axis=2)
        return precise.astype(np.float32)
    image = Image.open(path).convert("RGB")
    if image.size != (size, size):
        image = image.resize((size, size), Image.BILINEAR)
    return np.asarray(image, dtype=np.float32) / 255.0


# ---------------------------------------------------------------- sampling
def sample_wrap(image: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Bilinear lookup with wrap-around; x, y in pixels. Works for 2D and 3D arrays."""
    h, w = image.shape[:2]
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    tx, ty = (x - x0).astype(np.float32), (y - y0).astype(np.float32)
    if image.ndim == 3:
        tx, ty = tx[..., None], ty[..., None]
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


def fbm3(position: np.ndarray, scale, octaves: int = 5, gain: float = 0.5, seed: int = 0,
         valid: np.ndarray | None = None) -> np.ndarray:
    """Fractal noise over a position map (..., 3), stretched to 0-1 on the valid pixels.

    scale: float or [x, up, depth] cells across the object's bounding box (position map
    channel order). A large up value with small x/depth gives vertical streaks.
    """
    scale = np.broadcast_to(np.asarray(scale, np.float32), (3,))
    if vtd_fast.AVAILABLE:
        flat = np.ascontiguousarray(position.reshape(-1, 3), dtype=np.float32)
        total = vtd_fast.fbm3_raw(flat, np.ascontiguousarray(scale), FAST_ROTATIONS, int(octaves),
                                  float(gain), int(seed)).reshape(position.shape[:-1])
        ref = total[valid] if valid is not None and valid.any() else total
        low, high = np.percentile(ref, (1, 99))
        return np.clip((total - low) / max(high - low, 1e-5), 0.0, 1.0).astype(np.float32)
    p = position * scale
    total, amp, norm = 0.0, 1.0, 0.0
    for octave in range(int(octaves)):
        # A fixed rotation per octave hides the axis-aligned lattice of value noise.
        rotated = p @ OCTAVE_ROTATIONS[octave % len(OCTAVE_ROTATIONS)].T
        total = total + value_noise3(rotated + octave * 17.31, seed + octave * 101) * amp
        norm += amp
        amp *= gain
        p = p * 2.0
    total = total / norm
    ref = total[valid] if valid is not None and valid.any() else total
    low, high = np.percentile(ref, (1, 99))
    return np.clip((total - low) / max(high - low, 1e-5), 0.0, 1.0).astype(np.float32)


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
        if rotate:
            angle = _hash(ix, iy, np.full_like(ix, 2), seed) * 2 * np.pi
            c, s = np.cos(angle), np.sin(angle)
            sx, sy = px * c - py * s, px * s + py * c
        sample = sample_wrap(texture, (sx + ox) * w, (sy + oy) * h)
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
