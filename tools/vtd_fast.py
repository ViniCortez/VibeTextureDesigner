"""Parallel kernels for the compositor's hot spots (3D value noise and box blur).

numba compiles them to multi-threaded machine code; results match the numpy versions in
vtd_image.py / layer_composite.py to float32 rounding. Without numba (pip install numba)
the callers fall back to numpy, which is the same math, only single-threaded and slower.
"""

from __future__ import annotations

import numpy as np

try:
    from numba import njit, prange
    AVAILABLE = True
except ImportError:  # pragma: no cover - optional dependency
    AVAILABLE = False

if AVAILABLE:
    @njit(inline="always")
    def _hash(ix, iy, iz, seed):
        h = (ix * np.int64(73856093)) ^ (iy * np.int64(19349663)) ^ (iz * np.int64(83492791)) \
            ^ (seed * np.int64(2654435761))
        h = (h ^ (h >> np.int64(13))) * np.int64(1274126177)
        h = h ^ (h >> np.int64(16))
        return np.float32(h & np.int64(0xFFFFFF)) / np.float32(0xFFFFFF)

    @njit(inline="always")
    def _fade(t):
        return t * t * t * (t * (t * np.float32(6.0) - np.float32(15.0)) + np.float32(10.0))

    @njit(parallel=True, cache=True)
    def fbm3_raw(points, scale, rotations, octaves, gain, seed):
        """Unnormalized fractal value noise for points (N, 3) float32."""
        n = points.shape[0]
        out = np.empty(n, np.float32)
        count = rotations.shape[0]
        for k in prange(n):
            px = points[k, 0] * scale[0]
            py = points[k, 1] * scale[1]
            pz = points[k, 2] * scale[2]
            total = np.float32(0.0)
            amp = 1.0
            norm = 0.0
            for octave in range(octaves):
                r = rotations[octave % count]
                shift = np.float32(octave * 17.31)
                qx = (px * r[0, 0] + py * r[0, 1] + pz * r[0, 2]) + shift
                qy = (px * r[1, 0] + py * r[1, 1] + pz * r[1, 2]) + shift
                qz = (px * r[2, 0] + py * r[2, 1] + pz * r[2, 2]) + shift
                ix, iy, iz = np.int64(np.floor(qx)), np.int64(np.floor(qy)), np.int64(np.floor(qz))
                fx, fy, fz = _fade(np.float32(qx - ix)), _fade(np.float32(qy - iy)), _fade(np.float32(qz - iz))
                s = np.int64(seed + octave * 101)
                value = np.float32(0.0)
                for dz in range(2):
                    wz = fz if dz else np.float32(1.0) - fz
                    for dy in range(2):
                        wy = fy if dy else np.float32(1.0) - fy
                        for dx in range(2):
                            wx = fx if dx else np.float32(1.0) - fx
                            value += _hash(ix + dx, iy + dy, iz + dz, s) * wx * wy * wz
                total += np.float32(value * amp)
                norm += amp
                amp *= gain
                px *= np.float32(2.0)
                py *= np.float32(2.0)
                pz *= np.float32(2.0)
            out[k] = np.float32(total / norm)
        return out

    @njit(parallel=True, cache=True)
    def _blur_rows(data, radius):
        h, w = data.shape
        out = np.empty_like(data)
        width = 2 * radius + 1
        for y in prange(h):
            acc = 0.0
            for i in range(-radius, radius + 1):
                acc += data[y, min(max(i, 0), w - 1)]
            for x in range(w):
                out[y, x] = np.float32(acc / width)
                acc += data[y, min(x + radius + 1, w - 1)] - data[y, max(x - radius, 0)]
        return out

    def box_blur(data: np.ndarray, radius: int) -> np.ndarray:
        """Edge-clamped box blur along both axes (matches layer_composite.box_blur)."""
        data = np.ascontiguousarray(data, dtype=np.float32)
        return _blur_cols(_blur_rows(data, int(radius)), int(radius))

    @njit(inline="always")
    def _fmix32(h):
        h = h ^ (h >> np.uint64(16))
        h = (h * np.uint64(0x85EBCA6B)) & np.uint64(0xFFFFFFFF)
        h = h ^ (h >> np.uint64(13))
        h = (h * np.uint64(0xC2B2AE35)) & np.uint64(0xFFFFFFFF)
        return h ^ (h >> np.uint64(16))

    @njit(parallel=True, cache=True)
    def grunge_noise3(points, seedmix):
        """vtd_grunge.noise3: smooth value noise in 0-1 for points (N, 3), uint32 hashing."""
        n = points.shape[0]
        out = np.empty(n, np.float32)
        mask = np.uint64(0xFFFFFFFF)
        a, b, c = np.uint64(0x8DA6B343), np.uint64(0xD8163841), np.uint64(0xCB1AB31F)
        sm = np.uint64(seedmix)
        inv = np.float32(1.0 / 16777216.0)
        for k in prange(n):
            fx, fy, fz = np.floor(points[k, 0]), np.floor(points[k, 1]), np.floor(points[k, 2])
            tx, ty, tz = points[k, 0] - fx, points[k, 1] - fy, points[k, 2] - fz
            tx = tx * tx * tx * (tx * (tx * np.float32(6.0) - np.float32(15.0)) + np.float32(10.0))
            ty = ty * ty * ty * (ty * (ty * np.float32(6.0) - np.float32(15.0)) + np.float32(10.0))
            tz = tz * tz * tz * (tz * (tz * np.float32(6.0) - np.float32(15.0)) + np.float32(10.0))
            ux = np.uint64(np.int64(np.int32(fx))) & mask
            uy = np.uint64(np.int64(np.int32(fy))) & mask
            uz = np.uint64(np.int64(np.int32(fz))) & mask
            mx0, mx1 = (ux * a) & mask, (((ux + np.uint64(1)) & mask) * a) & mask
            my0, my1 = (uy * b) & mask, (((uy + np.uint64(1)) & mask) * b) & mask
            mz0, mz1 = (uz * c) & mask, (((uz + np.uint64(1)) & mask) * c) & mask
            rows = np.empty(2, np.float32)
            for kz in range(2):
                mz = mz1 if kz else mz0
                r = np.empty(2, np.float32)
                for jy in range(2):
                    my = my1 if jy else my0
                    c0 = np.float32(_fmix32(mx0 ^ my ^ mz ^ sm) >> np.uint64(8)) * inv
                    c1 = np.float32(_fmix32(mx1 ^ my ^ mz ^ sm) >> np.uint64(8)) * inv
                    r[jy] = c0 + (c1 - c0) * tx
                rows[kz] = r[0] + (r[1] - r[0]) * ty
            out[k] = rows[0] + (rows[1] - rows[0]) * tz
        return out

    @njit(parallel=True, cache=True)
    def _blur_cols(data, radius):
        """Vertical pass in blocks of columns, walking rows in memory order."""
        h, w = data.shape
        out = np.empty_like(data)
        width = 2 * radius + 1
        block = 64
        for bi in prange((w + block - 1) // block):
            x0 = bi * block
            x1 = min(x0 + block, w)
            acc = np.zeros(x1 - x0, np.float64)
            for i in range(-radius, radius + 1):
                yy = min(max(i, 0), h - 1)
                for x in range(x0, x1):
                    acc[x - x0] += data[yy, x]
            for y in range(h):
                add = min(y + radius + 1, h - 1)
                sub = max(y - radius, 0)
                for x in range(x0, x1):
                    out[y, x] = np.float32(acc[x - x0] / width)
                    acc[x - x0] += data[add, x] - data[sub, x]
        return out

    @njit(parallel=True, cache=True)
    def blend2d(result, data, alpha):
        """result = result * (1 - alpha) + data * alpha, in place."""
        h, w = result.shape
        for y in prange(h):
            for x in range(w):
                a = alpha[y, x]
                result[y, x] = result[y, x] * (1.0 - a) + data[y, x] * a

    @njit(parallel=True, cache=True)
    def blend3d(result, data, alpha):
        h, w, c = result.shape
        for y in prange(h):
            for x in range(w):
                a = alpha[y, x]
                for k in range(c):
                    result[y, x, k] = result[y, x, k] * (1.0 - a) + data[y, x, k] * a

    @njit(parallel=True, cache=True)
    def scale_normal(n, strength):
        h, w, _ = n.shape
        out = np.empty((h, w, 3), np.float32)
        for y in prange(h):
            for x in range(w):
                nx = n[y, x, 0] * strength
                ny = n[y, x, 1] * strength
                nz = n[y, x, 2]
                inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
                out[y, x, 0] = nx * inv
                out[y, x, 1] = ny * inv
                out[y, x, 2] = nz * inv
        return out

    @njit(parallel=True, cache=True)
    def fmix32_array(h):
        """vtd_grunge._fmix on a flat uint32 array."""
        out = np.empty(h.shape[0], np.uint32)
        for k in prange(h.shape[0]):
            out[k] = np.uint32(_fmix32(np.uint64(h[k])))
        return out

    @njit(parallel=True, cache=True)
    def unit_from_hash(h, salt):
        """vtd_grunge._u on a flat uint32 array: fmix(h ^ salt) >> 8 scaled to [0, 1)."""
        out = np.empty(h.shape[0], np.float32)
        inv = np.float32(1.0 / 16777216.0)
        s = np.uint64(salt)
        for k in prange(h.shape[0]):
            out[k] = np.float32(_fmix32(np.uint64(h[k]) ^ s) >> np.uint64(8)) * inv
        return out
