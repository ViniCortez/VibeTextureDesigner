"""Compiled kernels for the compositor's hot spots (noise, cells, blur, blending, sampling) and the
one thread pool they run in.

numba compiles them to machine code. Every kernel has a numpy twin with the same math in the module
that calls it, so without numba (pip install numba) the picture is the same, only slower.

The kernels are serial and release the GIL; `run_ranges` splits the work over VTD's own threads.
numba's parallel mode is not used on purpose: its thread pool made a 60 x 60 blur take 169 ms on a
busy machine (0.1 ms serial), and its "workqueue" layer (the usual one on macOS) aborts the process
when two threads enter a parallel kernel at once, which the grunges do.

Threads: VTD_THREADS, else NUMBA_NUM_THREADS, else the number of cores (at most 8).
"""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

try:
    from numba import njit
    AVAILABLE = True
except ImportError:  # pragma: no cover - optional dependency
    AVAILABLE = False


# ---------------------------------------------------------------- threads
def _thread_count() -> int:
    for name in ("VTD_THREADS", "NUMBA_NUM_THREADS"):
        value = os.environ.get(name, "")
        if value.isdigit() and int(value) > 0:
            return min(int(value), 64)
    return max(1, min(8, os.cpu_count() or 1))


THREADS = _thread_count()
_WORKER = threading.local()
_POOL = None


def _pool() -> ThreadPoolExecutor:
    global _POOL
    if _POOL is None:
        _POOL = ThreadPoolExecutor(THREADS, thread_name_prefix="vtd",
                                   initializer=lambda: setattr(_WORKER, "inside", True))
    return _POOL


def run_all(jobs: list) -> list:
    """Runs functions without arguments in the pool and returns their results in order. Inline with
    one thread, or when already on a worker thread (work never nests, so it cannot deadlock)."""
    if THREADS == 1 or len(jobs) < 2 or getattr(_WORKER, "inside", False):
        return [job() for job in jobs]
    return list(_pool().map(lambda job: job(), jobs))


def run_ranges(n: int, fn, smallest: int = 1 << 16) -> None:
    """fn(lo, hi) over 0..n in about four pieces per thread, none under `smallest` items."""
    pieces = min(4 * THREADS, max(1, n // smallest)) if THREADS > 1 else 1
    edges = np.linspace(0, n, pieces + 1).astype(int)
    run_all([lambda a=int(a), b=int(b): fn(a, b) for a, b in zip(edges[:-1], edges[1:])])


# Gradient noise bent to the value noise's distribution (largest quantile error 0.002), so a mask
# keeps its coverage when a recipe switches "noise_style". Shared with the numpy twin.
GRADIENT_CLAMP = 0.8
GRADIENT_BEND = (0.7641, -0.0293, -0.3361)
GRADIENT_SD = 0.2698  # standard deviation of the raw gradient noise

if AVAILABLE:
    _F = np.float32
    _U = np.uint32
    _INV24 = np.float32(1.0 / 16777216.0)
    _B1, _B3, _B5 = (np.float32(v) for v in GRADIENT_BEND)
    _CLAMP = np.float32(GRADIENT_CLAMP)

    _I = np.int32
    BLOCK = 512  # points per pass: plain loops over short arrays, which the compiler turns into SIMD code

    @njit(inline="always")
    def _fade(t):
        return t * t * t * (t * (t * _F(6.0) - _F(15.0)) + _F(10.0))

    @njit(inline="always")
    def _place(points, start, n, scale, r, shift, x, y, z):
        """x, y, z = the points start..start+n scaled, turned by r and shifted."""
        for i in range(n):
            a, b, c = points[start + i, 0] * scale[0], points[start + i, 1] * scale[1], points[start + i, 2] * scale[2]
            x[i] = a * r[0, 0] + b * r[0, 1] + c * r[0, 2] + shift
            y[i] = a * r[1, 0] + b * r[1, 1] + c * r[1, 2] + shift
            z[i] = a * r[2, 0] + b * r[2, 1] + c * r[2, 2] + shift

    # ------------------------------------------------------------ "noise" source, classic style
    @njit(inline="always")
    def _hash(h, seed):
        h = h ^ seed
        h = (h ^ (h >> np.int64(13))) * np.int64(1274126177)
        h = h ^ (h >> np.int64(16))
        return _F(_I(h & np.int64(0xFFFFFF))) / _F(0xFFFFFF)

    @njit(nogil=True, cache=True)
    def _classic_block(x, y, z, out, n, seed, amp):
        """out += value noise * amp, for vtd_image.fbm3."""
        s = np.int64(seed) * np.int64(2654435761)
        one, unit = np.int64(1), _F(1.0)
        for i in range(n):
            flx, fly, flz = np.floor(x[i]), np.floor(y[i]), np.floor(z[i])
            tx, ty, tz = _fade(x[i] - flx), _fade(y[i] - fly), _fade(z[i] - flz)
            ix, iy, iz = np.int64(_I(flx)), np.int64(_I(fly)), np.int64(_I(flz))
            x0, x1 = ix * np.int64(73856093), (ix + one) * np.int64(73856093)
            y0, y1 = iy * np.int64(19349663), (iy + one) * np.int64(19349663)
            z0, z1 = iz * np.int64(83492791), (iz + one) * np.int64(83492791)
            ox, oy, oz = unit - tx, unit - ty, unit - tz
            value = _F(0.0)
            value += _hash(x0 ^ y0 ^ z0, s) * ox * oy * oz
            value += _hash(x1 ^ y0 ^ z0, s) * tx * oy * oz
            value += _hash(x0 ^ y1 ^ z0, s) * ox * ty * oz
            value += _hash(x1 ^ y1 ^ z0, s) * tx * ty * oz
            value += _hash(x0 ^ y0 ^ z1, s) * ox * oy * tz
            value += _hash(x1 ^ y0 ^ z1, s) * tx * oy * tz
            value += _hash(x0 ^ y1 ^ z1, s) * ox * ty * tz
            value += _hash(x1 ^ y1 ^ z1, s) * tx * ty * tz
            out[i] += _F(value * amp)

    @njit(nogil=True, cache=True)
    def _fbm3_range(points, out, lo, hi, scale, rotations, octaves, gain, seed):
        count = rotations.shape[0]
        w = np.empty((4, BLOCK), np.float32)
        x, y, z, total = w[0], w[1], w[2], w[3]
        cells = np.empty(3, np.float32)
        for start in range(lo, hi, BLOCK):
            n = min(BLOCK, hi - start)
            total[:n] = _F(0.0)
            cells[:] = scale
            amp, norm = 1.0, 0.0
            for octave in range(octaves):
                _place(points, start, n, cells, rotations[octave % count], _F(octave * 17.31), x, y, z)
                _classic_block(x, y, z, total, n, seed + octave * 101, amp)
                norm += amp
                amp *= gain
                cells *= _F(2.0)
            for i in range(n):
                out[start + i] = _F(total[i] / norm)

    def fbm3_raw(points, scale, rotations, octaves, gain, seed):
        """Unnormalized fractal value noise for points (N, 3) float32 (vtd_image.fbm3)."""
        out = np.empty(points.shape[0], np.float32)
        run_ranges(len(out), lambda lo, hi: _fbm3_range(points, out, lo, hi, scale, rotations, octaves, float(gain), int(seed)))
        return out

    # ------------------------------------------------------------ grunge noise
    @njit(inline="always")
    def _fmix(h):
        h = h ^ (h >> _U(16))
        h = _U(h * _U(0x85EBCA6B))
        h = h ^ (h >> _U(13))
        h = _U(h * _U(0xC2B2AE35))
        return h ^ (h >> _U(16))

    @njit(inline="always")
    def _unit(h):
        return _F(_I(h >> _U(8))) * _INV24

    @njit(inline="always")
    def _gradient(h, x, y, z):
        """Dot product with one of the 12 edge directions, chosen by the low 4 bits of h."""
        h = h & _U(15)
        u = x if h < _U(8) else y
        v = y if h < _U(4) else (x if (h == _U(12)) | (h == _U(14)) else z)
        return (-u if (h & _U(1)) != _U(0) else u) + (-v if (h & _U(2)) != _U(0) else v)

    @njit(inline="always")
    def _corners(flx, fly, flz, sm):
        """Hashes of the 8 lattice corners of a cell (x fastest, z slowest)."""
        ux, uy, uz, one = _U(_I(flx)), _U(_I(fly)), _U(_I(flz)), _U(1)
        x0, x1 = _U(ux * _U(0x8DA6B343)), _U(_U(ux + one) * _U(0x8DA6B343))
        y0, y1 = _U(uy * _U(0xD8163841)), _U(_U(uy + one) * _U(0xD8163841))
        z0, z1 = _U(uz * _U(0xCB1AB31F)) ^ sm, _U(_U(uz + one) * _U(0xCB1AB31F)) ^ sm
        return (_fmix(x0 ^ y0 ^ z0), _fmix(x1 ^ y0 ^ z0), _fmix(x0 ^ y1 ^ z0), _fmix(x1 ^ y1 ^ z0),
                _fmix(x0 ^ y0 ^ z1), _fmix(x1 ^ y0 ^ z1), _fmix(x0 ^ y1 ^ z1), _fmix(x1 ^ y1 ^ z1))

    @njit(inline="always")
    def _mix8(a, b, c, d, e, f, g, h, tx, ty, tz):
        r0, r1, r2, r3 = a + (b - a) * tx, c + (d - c) * tx, e + (f - e) * tx, g + (h - g) * tx
        p, q = r0 + (r1 - r0) * ty, r2 + (r3 - r2) * ty
        return p + (q - p) * tz

    @njit(inline="always")
    def _mix_gradients(h, bits, rx, ry, rz, tx, ty, tz):
        sx, sy, sz = rx - _F(1.0), ry - _F(1.0), rz - _F(1.0)
        return _mix8(_gradient(h[0] >> bits, rx, ry, rz), _gradient(h[1] >> bits, sx, ry, rz),
                     _gradient(h[2] >> bits, rx, sy, rz), _gradient(h[3] >> bits, sx, sy, rz),
                     _gradient(h[4] >> bits, rx, ry, sz), _gradient(h[5] >> bits, sx, ry, sz),
                     _gradient(h[6] >> bits, rx, sy, sz), _gradient(h[7] >> bits, sx, sy, sz), tx, ty, tz)

    @njit(nogil=True, cache=True)
    def _value_block(x, y, z, out, n, sm, amp):
        """out += amp * smooth value noise in 0-1 (vtd_grunge.noise3, classic style)."""
        for i in range(n):
            flx, fly, flz = np.floor(x[i]), np.floor(y[i]), np.floor(z[i])
            h = _corners(flx, fly, flz, sm)
            out[i] += _mix8(_unit(h[0]), _unit(h[1]), _unit(h[2]), _unit(h[3]), _unit(h[4]), _unit(h[5]), _unit(h[6]),
                            _unit(h[7]), _fade(x[i] - flx), _fade(y[i] - fly), _fade(z[i] - flz)) * amp

    @njit(nogil=True, cache=True)
    def _gradient_block(x, y, z, out, n, sm, amp):
        """out += amp * gradient noise bent to the value noise's distribution (natural style)."""
        for i in range(n):
            flx, fly, flz = np.floor(x[i]), np.floor(y[i]), np.floor(z[i])
            rx, ry, rz = x[i] - flx, y[i] - fly, z[i] - flz
            g = _mix_gradients(_corners(flx, fly, flz, sm), _U(28), rx, ry, rz, _fade(rx), _fade(ry), _fade(rz))
            g = _CLAMP if g > _CLAMP else g
            g = -_CLAMP if g < -_CLAMP else g
            g2 = g * g
            out[i] += (_F(0.5) + g * (_B1 + g2 * (_B3 + g2 * _B5))) * amp

    @njit(nogil=True, cache=True)
    def _grunge_fbm_range(points, out, lo, hi, freq, rotations, seedmixes, amps, lacunarity, norm, gradient):
        count, octaves = rotations.shape[0], seedmixes.shape[0]
        w = np.empty((7, BLOCK), np.float32)
        a, b, c, x, y, z, total = w[0], w[1], w[2], w[3], w[4], w[5], w[6]
        for start in range(lo, hi, BLOCK):
            n = min(BLOCK, hi - start)
            for i in range(n):
                a[i], b[i], c[i] = points[start + i, 0] * freq[0], points[start + i, 1] * freq[1], points[start + i, 2] * freq[2]
                total[i] = _F(0.0)
            for o in range(octaves):
                if amps[o] != _F(0.0):
                    r = rotations[o % count]
                    shift = _F(o * 17.31)
                    for i in range(n):
                        x[i] = a[i] * r[0, 0] + b[i] * r[0, 1] + c[i] * r[0, 2] + shift
                        y[i] = a[i] * r[1, 0] + b[i] * r[1, 1] + c[i] * r[1, 2] + shift
                        z[i] = a[i] * r[2, 0] + b[i] * r[2, 1] + c[i] * r[2, 2] + shift
                    if gradient:
                        _gradient_block(x, y, z, total, n, seedmixes[o], amps[o])
                    else:
                        _value_block(x, y, z, total, n, seedmixes[o], amps[o])
                for i in range(n):
                    a[i] *= lacunarity
                    b[i] *= lacunarity
                    c[i] *= lacunarity
            for i in range(n):
                out[start + i] = total[i] / norm

    def grunge_fbm(points, freq, rotations, seedmixes, amps, lacunarity, norm, gradient=False):
        """vtd_grunge.weighted_fbm: amps[o] weighs octave o (0 skips it)."""
        out = np.empty(points.shape[0], np.float32)
        run_ranges(len(out), lambda lo, hi: _grunge_fbm_range(
            points, out, lo, hi, freq, rotations, seedmixes, amps, np.float32(lacunarity), np.float32(norm),
            bool(gradient)))
        return out

    @njit(nogil=True, cache=True)
    def _noise3_range(points, out, lo, hi, sm, gradient):
        w = np.empty((3, BLOCK), np.float32)
        x, y, z = w[0], w[1], w[2]
        for start in range(lo, hi, BLOCK):
            n = min(BLOCK, hi - start)
            for i in range(n):
                x[i], y[i], z[i], out[start + i] = points[start + i, 0], points[start + i, 1], points[start + i, 2], _F(0.0)
            if gradient:
                _gradient_block(x, y, z, out[start:start + n], n, sm, _F(1.0))
            else:
                _value_block(x, y, z, out[start:start + n], n, sm, _F(1.0))

    def grunge_noise3(points, seedmix, gradient=False):
        """vtd_grunge.noise3."""
        out = np.empty(points.shape[0], np.float32)
        run_ranges(len(out), lambda lo, hi: _noise3_range(points, out, lo, hi, np.uint32(seedmix), bool(gradient)))
        return out

    # ------------------------------------------------------------ spectrum detail
    @njit(nogil=True, cache=True)
    def _gradient5_block(x, y, z, a, b, c, d, e, n, sm):
        """Five independent raw gradient noises from the hash bits of one lattice."""
        for i in range(n):
            flx, fly, flz = np.floor(x[i]), np.floor(y[i]), np.floor(z[i])
            rx, ry, rz = x[i] - flx, y[i] - fly, z[i] - flz
            tx, ty, tz = _fade(rx), _fade(ry), _fade(rz)
            h = _corners(flx, fly, flz, sm)
            a[i] = _mix_gradients(h, _U(28), rx, ry, rz, tx, ty, tz)
            b[i] = _mix_gradients(h, _U(24), rx, ry, rz, tx, ty, tz)
            c[i] = _mix_gradients(h, _U(20), rx, ry, rz, tx, ty, tz)
            d[i] = _mix_gradients(h, _U(16), rx, ry, rz, tx, ty, tz)
            e[i] = _mix_gradients(h, _U(12), rx, ry, rz, tx, ty, tz)

    @njit(nogil=True, cache=True)
    def _gradient_last_block(x, y, z, e, n, sm):
        """The fifth noise of _gradient5_block alone."""
        for i in range(n):
            flx, fly, flz = np.floor(x[i]), np.floor(y[i]), np.floor(z[i])
            rx, ry, rz = x[i] - flx, y[i] - fly, z[i] - flz
            e[i] = _mix_gradients(_corners(flx, fly, flz, sm), _U(12), rx, ry, rz, _fade(rx), _fade(ry), _fade(rz))

    @njit(nogil=True, cache=True)
    def _spectrum_range(points, out, strength, lo, hi, cells, rotations, shifts, seedmixes, weights, swell, level, decay):
        channels, fields, octaves = weights.shape
        w = np.empty((10, BLOCK), np.float32)
        x, y, z, e, run, power = w[0], w[1], w[2], w[7], w[8], w[9]
        scale = np.empty(3, np.float32)
        for start in range(lo, hi, BLOCK):
            n = min(BLOCK, hi - start)
            run[:n] = _F(0.0)
            for o in range(octaves - 1, -1, -1):
                scale[:] = _F(1.0) / cells[o]
                _place(points, start, n, scale, rotations[o], shifts[o], x, y, z)
                used = False
                for c in range(channels):
                    for f in range(fields):
                        used |= weights[c, f, o] != _F(0.0)
                if used:
                    _gradient5_block(x, y, z, w[3], w[4], w[5], w[6], e, n, seedmixes[o])
                else:
                    _gradient_last_block(x, y, z, e, n, seedmixes[o])
                if used:
                    for i in range(n):
                        v = run[i] * swell[o] + _F(1.0)
                        v = v * v
                        v = v * v
                        power[i] = v * v * level[o]
                    for c in range(channels):
                        for f in range(fields):
                            m = weights[c, f, o]
                            if m != _F(0.0):
                                for i in range(n):
                                    out[c, start + i] += m * (w[3 + f, i] * power[i])
                for i in range(n):
                    run[i] = run[i] * decay + e[i]
            for i in range(n):
                v = run[i] * swell[octaves] + _F(1.0)
                v = v * v
                v = v * v
                strength[start + i] = v * v * level[octaves]

    def spectrum(points, cells, rotations, shifts, seedmixes, weights, swell, level, decay):
        """vtd_spectrum.octave_sums: ((channels, N), strength of the next finer octave). Up to four fields
        that share one hash, so color, gloss and relief share or split their marks at little more than
        the cost of one noise; the fifth, summed from the largest octave down, says where they are strong."""
        out = np.zeros((weights.shape[0], points.shape[0]), np.float32)
        strength = np.empty(points.shape[0], np.float32)
        run_ranges(points.shape[0], lambda lo, hi: _spectrum_range(points, out, strength, lo, hi, cells, rotations, shifts,
                                                                   seedmixes, weights, swell, level, np.float32(decay)))
        return out, strength

    # ------------------------------------------------------------ hashes of features
    @njit(nogil=True, cache=True)
    def _fmix_all(h, out):
        for k in range(h.shape[0]):
            out[k] = _fmix(h[k])

    @njit(nogil=True, cache=True)
    def _unit_all(h, out, salt):
        for k in range(h.shape[0]):
            out[k] = _unit(_fmix(h[k] ^ salt))

    def fmix32_array(h):
        """vtd_grunge._fmix on a flat uint32 array."""
        out = np.empty(h.shape[0], np.uint32)
        _fmix_all(h, out)
        return out

    def unit_from_hash(h, salt):
        """vtd_grunge._u on a flat uint32 array: fmix(h ^ salt) >> 8 scaled to [0, 1)."""
        out = np.empty(h.shape[0], np.float32)
        _unit_all(h, out, np.uint32(salt))
        return out

    @njit(nogil=True, cache=True)
    def corner_hash(ux, uy, uz, dx, dy, dz, seedmix, out):
        """Hash of the lattice cell (dx, dy, dz) away from each point's own (vtd_grunge._features)."""
        ax, ay, az = _U(dx), _U(dy), _U(dz)
        for i in range(ux.shape[0]):
            h = _fmix(_U(_U(ux[i] + ax) * _U(0x8DA6B343)) ^ _U(_U(uy[i] + ay) * _U(0xD8163841))
                      ^ _U(_U(uz[i] + az) * _U(0xCB1AB31F)) ^ seedmix)
            out[i] = h ^ (h >> _U(15))

    @njit(nogil=True, cache=True)
    def _feature_block(h0, rx, ry, rz, px, py, pz, salt, threshold, cell, reach2, n, h, x, y, z, seen):
        for i in range(n):
            a = _U(h0[i] * salt)
            a = a ^ (a >> _U(13))
            g = _fmix(a ^ _U(0x68E31DA4))
            u = _F((_F(rx[i] + px) + np.float64(_I(g & _U(1023))) / 1024.0) * cell[0])
            v = _F((_F(ry[i] + py) + np.float64(_I((g >> _U(10)) & _U(1023))) / 1024.0) * cell[1])
            w = _F((_F(rz[i] + pz) + np.float64(_I((g >> _U(20)) & _U(1023))) / 1024.0) * cell[2])
            h[i], x[i], y[i], z[i] = a, u, v, w
            seen[i] = ((a >> _U(20)) < threshold) & (u * u + v * v + w * w < reach2)

    @njit(nogil=True, cache=True)
    def pick_features(h0, rx, ry, rz, dx, dy, dz, salt, threshold, cell, reach2, index, ex, ey, ez, picked):
        """The points that see the feature `salt` of that cell within the reach: fills index, the vectors
        to it and its hash, and returns how many there are."""
        found, total = 0, h0.shape[0]
        px, py, pz = _F(dx), _F(dy), _F(dz)
        w, h, seen = np.empty((3, BLOCK), np.float32), np.empty(BLOCK, np.uint32), np.empty(BLOCK, np.int32)
        x, y, z = w[0], w[1], w[2]
        for start in range(0, total, BLOCK):
            n = min(BLOCK, total - start)
            end = start + n
            _feature_block(h0[start:end], rx[start:end], ry[start:end], rz[start:end], px, py, pz, salt, threshold, cell,
                           reach2, n, h, x, y, z, seen)
            for i in range(n):  # written always, kept when seen: no branch to mispredict
                index[found], ex[found], ey[found], ez[found], picked[found] = start + i, x[i], y[i], z[i], h[i]
                found += seen[i]
        return found

    # ------------------------------------------------------------ cells
    @njit(nogil=True, cache=True)
    def _nearest_sites(rx, ry, rz, ux, uy, uz, b1, b2, h1, h2, x1, y1, z1, x2, y2, z2, n, dx, dy, dz, sm, base, step):
        """Keeps the two nearest sites after looking at the cell (dx, dy, dz) away."""
        ax, ay, az = _U(dx), _U(dy), _U(dz)
        px, py, pz = _F(dx), _F(dy), _F(dz)
        for i in range(n):
            h = _fmix(_U(_U(ux[i] + ax) * _U(0x8DA6B343)) ^ _U(_U(uy[i] + ay) * _U(0xD8163841))
                      ^ _U(_U(uz[i] + az) * _U(0xCB1AB31F)) ^ sm)
            sx = rx[i] + px + _F(_I(h & _U(1023))) * step + base
            sy = ry[i] + py + _F(_I((h >> _U(10)) & _U(1023))) * step + base
            sz = rz[i] + pz + _F(_I((h >> _U(20)) & _U(1023))) * step + base
            d = sx * sx + sy * sy + sz * sz
            first, second = d < b1[i], d < b2[i]
            ox, oy, oz, od, oh = x1[i], y1[i], z1[i], b1[i], h1[i]
            x2[i] = ox if first else (sx if second else x2[i])
            y2[i] = oy if first else (sy if second else y2[i])
            z2[i] = oz if first else (sz if second else z2[i])
            h2[i] = oh if first else (h if second else h2[i])
            b2[i] = od if first else (d if second else b2[i])
            x1[i], y1[i], z1[i] = sx if first else ox, sy if first else oy, sz if first else oz
            h1[i], b1[i] = h if first else oh, d if first else od

    @njit(nogil=True, cache=True)
    def _voronoi_range(points, lo, hi, inv_cell, r, sm, jitter, d1, d2, wall, ids, walls, side):
        """Two nearest jittered sites over the 27 cells around each point (vtd_grunge.voronoi3)."""
        base, step = _F(0.5) * (_F(1.0) - jitter), jitter / _F(1024.0)
        w, u = np.empty((11, BLOCK), np.float32), np.empty((5, BLOCK), np.uint32)
        for start in range(lo, hi, BLOCK):
            n = min(BLOCK, hi - start)
            for i in range(n):
                a, b, c = points[start + i, 0], points[start + i, 1], points[start + i, 2]
                x = (a * r[0, 0] + b * r[0, 1] + c * r[0, 2]) * inv_cell
                y = (a * r[1, 0] + b * r[1, 1] + c * r[1, 2]) * inv_cell
                z = (a * r[2, 0] + b * r[2, 1] + c * r[2, 2]) * inv_cell
                fx, fy, fz = np.floor(x), np.floor(y), np.floor(z)
                w[0, i], w[1, i], w[2, i] = fx - x, fy - y, fz - z
                u[0, i], u[1, i], u[2, i], u[3, i], u[4, i] = _U(_I(fx)), _U(_I(fy)), _U(_I(fz)), _U(0), _U(0)
            w[3:5] = _F(1e9)
            w[5:] = _F(0.0)
            for dx in range(-1, 2):
                for dy in range(-1, 2):
                    for dz in range(-1, 2):
                        _nearest_sites(w[0], w[1], w[2], u[0], u[1], u[2], w[3], w[4], u[3], u[4], w[5], w[6], w[7],
                                       w[8], w[9], w[10], n, dx, dy, dz, sm, base, step)
            for i in range(n):
                k = start + i
                d1[k], d2[k] = w[3, i], w[4, i]
                wall[k, 0], wall[k, 1], wall[k, 2] = w[8, i] - w[5, i], w[9, i] - w[6, i], w[10, i] - w[7, i]
                ids[k], walls[k] = u[3, i], _fmix(_U(u[3, i] + u[4, i]))
                side[k] = _F(1.0) if u[3, i] < u[4, i] else _F(-1.0)

    def voronoi(points, inv_cell, rotation, seedmix, jitter):
        """(f1^2, f2^2, site2 - site1 in the lattice's frame, site id, wall id, side), in cells."""
        n = points.shape[0]
        d1, d2, side = np.empty(n, np.float32), np.empty(n, np.float32), np.empty(n, np.float32)
        wall, ids, walls = np.empty((n, 3), np.float32), np.empty(n, np.uint32), np.empty(n, np.uint32)
        run_ranges(n, lambda lo, hi: _voronoi_range(points, lo, hi, np.float32(inv_cell), rotation, np.uint32(seedmix),
                                                    np.float32(jitter), d1, d2, wall, ids, walls, side))
        return d1, d2, wall, ids, walls, side

    @njit(nogil=True, cache=True)
    def _three_nearest(rx, ry, rz, m, ux, uy, uz, b, h1, h2, sx, sy, sz, n, dx, dy, dz, sm, base, step):
        """Keeps the three nearest sites after looking at the cell (dx, dy, dz) away."""
        ax, ay, az, px, py, pz = _U(dx), _U(dy), _U(dz), _F(dx), _F(dy), _F(dz)
        b1, b2, b3, x1, x2, x3, y1, y2, y3, z1, z2, z3 = b[0], b[1], b[2], sx[0], sx[1], sx[2], sy[0], sy[1], sy[2], sz[0], sz[1], sz[2]
        xx, yy, zz, xy, xz, yz = m[0], m[1], m[2], m[3], m[4], m[5]
        for i in range(n):
            h = _fmix(_U(_U(ux[i] + ax) * _U(0x8DA6B343)) ^ _U(_U(uy[i] + ay) * _U(0xD8163841))
                      ^ _U(_U(uz[i] + az) * _U(0xCB1AB31F)) ^ sm)
            x = rx[i] + px + _F(_I(h & _U(1023))) * step + base
            y = ry[i] + py + _F(_I((h >> _U(10)) & _U(1023))) * step + base
            z = rz[i] + pz + _F(_I((h >> _U(20)) & _U(1023))) * step + base
            d = x * (xx[i] * x + xy[i] * y + xz[i] * z) + y * (yy[i] * y + yz[i] * z) + z * (zz[i] * z)
            first, second, third = d < b1[i], d < b2[i], d < b3[i]
            b3[i], x3[i] = b2[i] if second else (d if third else b3[i]), x2[i] if second else (x if third else x3[i])
            y3[i], z3[i] = y2[i] if second else (y if third else y3[i]), z2[i] if second else (z if third else z3[i])
            b2[i], x2[i] = b1[i] if first else (d if second else b2[i]), x1[i] if first else (x if second else x2[i])
            y2[i], z2[i] = y1[i] if first else (y if second else y2[i]), z1[i] if first else (z if second else z2[i])
            h2[i] = h1[i] if first else (h if second else h2[i])
            b1[i], x1[i], y1[i], z1[i], h1[i] = (d if first else b1[i], x if first else x1[i], y if first else y1[i],
                                                 z if first else z1[i], h if first else h1[i])

    @njit(nogil=True, cache=True)
    def _surface_cells_range(points, normals, metric, lo, hi, inv_cell, r, sm, jitter, order, near, far, wall, ids, walls, site, beside):
        """The three nearest sites of every point, by its own way to measure distances (vtd_grunge.surface_cells)."""
        base, step, tiny, half = _F(0.5) * (_F(1.0) - jitter), jitter / _F(1024.0), _F(1e-6), _F(0.5)
        w, u, m = np.empty((3, BLOCK), np.float32), np.empty((5, BLOCK), np.uint32), np.empty((6, BLOCK), np.float32)
        b, sx, sy, sz = (np.empty((3, BLOCK), np.float32), np.empty((3, BLOCK), np.float32), np.empty((3, BLOCK), np.float32),
                         np.empty((3, BLOCK), np.float32))
        for start in range(lo, hi, BLOCK):
            n = min(BLOCK, hi - start)
            for i in range(n):
                p, q, s = points[start + i, 0], points[start + i, 1], points[start + i, 2]
                x = (p * r[0, 0] + q * r[0, 1] + s * r[0, 2]) * inv_cell
                y = (p * r[1, 0] + q * r[1, 1] + s * r[1, 2]) * inv_cell
                z = (p * r[2, 0] + q * r[2, 1] + s * r[2, 2]) * inv_cell
                fx, fy, fz = np.floor(x), np.floor(y), np.floor(z)
                w[0, i], w[1, i], w[2, i] = fx - x, fy - y, fz - z
                u[0, i], u[1, i], u[2, i], u[3, i], u[4, i] = _U(_I(fx)), _U(_I(fy)), _U(_I(fz)), _U(0), _U(0)
                for c in range(6):  # the cross terms count twice
                    m[c, i] = metric[start + i, c] if c < 3 else metric[start + i, c] + metric[start + i, c]
            b[:], sx[:], sy[:], sz[:] = _F(1e9), _F(0.0), _F(0.0), _F(0.0)
            for k in range(order.shape[0]):
                _three_nearest(w[0], w[1], w[2], m, u[0], u[1], u[2], b, u[3], u[4], sx, sy, sz, n,
                               order[k, 0], order[k, 1], order[k, 2], sm, base, step)
            for i in range(n):
                k = start + i
                nx, ny, nz = normals[k, 0], normals[k, 1], normals[k, 2]
                for other in (1, 2):
                    x, y, z = sx[other, i] - sx[0, i], sy[other, i] - sy[0, i], sz[other, i] - sz[0, i]
                    # how fast the two distances part along the surface
                    gx = metric[k, 0] * x + metric[k, 3] * y + metric[k, 4] * z
                    gy = metric[k, 3] * x + metric[k, 1] * y + metric[k, 5] * z
                    gz = metric[k, 4] * x + metric[k, 5] * y + metric[k, 2] * z
                    off = gx * nx + gy * ny + gz * nz
                    gx, gy, gz = gx - off * nx, gy - off * ny, gz - off * nz
                    length = np.sqrt(gx * gx + gy * gy + gz * gz) + tiny
                    away = half * (b[other, i] - b[0, i]) / length
                    if other == 1 or away < near[k]:
                        far[k] = near[k]
                        near[k], wall[k, 0], wall[k, 1], wall[k, 2] = away, gx / length, gy / length, gz / length
                        beside[k, 0], beside[k, 1], beside[k, 2] = sx[other, i], sy[other, i], sz[other, i]
                    else:
                        far[k] = away
                site[k, 0], site[k, 1], site[k, 2] = sx[0, i], sy[0, i], sz[0, i]
                ids[k], walls[k] = u[3, i], _fmix(_U(u[3, i] + u[4, i]))

    def surface_cells(points, normals, metric, inv_cell, rotation, seedmix, jitter, order):
        """(distance along the surface to the nearest wall and to the next, wall normal, site id, wall id, way to the own
        site and to the one behind the wall), in cells and in the lattice's frame, as normals and metric
        (xx, yy, zz, xy, xz, yz) are."""
        n = points.shape[0]
        near, far, ids, walls = np.empty(n, np.float32), np.empty(n, np.float32), np.empty(n, np.uint32), np.empty(n, np.uint32)
        wall, site, beside = np.empty((n, 3), np.float32), np.empty((n, 3), np.float32), np.empty((n, 3), np.float32)
        run_ranges(n, lambda lo, hi: _surface_cells_range(points, normals, metric, lo, hi, np.float32(inv_cell), rotation, np.uint32(seedmix),
                                                          np.float32(jitter), order, near, far, wall, ids, walls, site, beside))
        return near, far, wall, ids, walls, site, beside

    # ------------------------------------------------------------ blur
    @njit(nogil=True, cache=True)
    def _blur_rows(data, out, lo, hi, radius, edge):
        """Running mean along rows, edge-clamped. edge: weight (0-1) of one more texel on each
        side, so the width of a blur is not limited to whole texels."""
        w = data.shape[1]
        width = 2 * radius + 1 + 2.0 * edge
        for y in range(lo, hi):
            acc = 0.0
            for i in range(-radius, radius + 1):
                acc += data[y, min(max(i, 0), w - 1)]
            for x in range(w):
                far = np.float64(data[y, min(x + radius + 1, w - 1)])
                total = acc
                if edge > 0.0:
                    total += edge * (far + np.float64(data[y, max(x - radius - 1, 0)]))
                out[y, x] = np.float32(total / width)
                acc += far - np.float64(data[y, max(x - radius, 0)])

    @njit(nogil=True, cache=True)
    def _blur_cols(data, out, x0, x1, radius, edge):
        """The same down the columns x0..x1, walking rows in memory order."""
        h = data.shape[0]
        width = 2 * radius + 1 + 2.0 * edge
        acc = np.zeros(x1 - x0, np.float64)
        for i in range(-radius, radius + 1):
            row = min(max(i, 0), h - 1)
            for x in range(x0, x1):
                acc[x - x0] += data[row, x]
        for y in range(h):
            far, near, old = min(y + radius + 1, h - 1), max(y - radius - 1, 0), max(y - radius, 0)
            for x in range(x0, x1):
                total = acc[x - x0]
                if edge > 0.0:
                    total += edge * (np.float64(data[far, x]) + np.float64(data[near, x]))
                out[y, x] = np.float32(total / width)
                acc[x - x0] += np.float64(data[far, x]) - np.float64(data[old, x])

    def box_blur(data: np.ndarray, radius: int, edge: float = 0.0) -> np.ndarray:
        """Edge-clamped box blur along both axes (layer_composite.box_blur)."""
        data = np.ascontiguousarray(data, dtype=np.float32)
        h, w = data.shape
        rows, out = np.empty_like(data), np.empty_like(data)
        run_ranges(h, lambda lo, hi: _blur_rows(data, rows, lo, hi, int(radius), float(edge)), max(1, (1 << 18) // w))

        def columns(lo, hi):  # in blocks of 64 columns, so a block's rows stay in cache
            for b in range(lo, hi):
                _blur_cols(rows, out, b * 64, min(b * 64 + 64, w), int(radius), float(edge))
        run_ranges((w + 63) // 64, columns, max(1, (1 << 18) // (64 * h)))
        return out

    def box_blur3(data: np.ndarray, radius: int) -> np.ndarray:
        """Edge-clamped box blur of a volume along its three axes (vtd_form)."""
        a, b, c = data.shape
        first = np.ascontiguousarray(data, dtype=np.float32)
        rows, slabs, out = np.empty_like(first), np.empty_like(first), np.empty_like(first)
        run_ranges(a * b, lambda lo, hi: _blur_rows(first.reshape(a * b, c), rows.reshape(a * b, c), lo, hi, int(radius), 0.0), max(1, (1 << 18) // c))

        def middle(lo, hi):
            for k in range(lo, hi):
                _blur_cols(rows[k], slabs[k], 0, c, int(radius), 0.0)
        run_ranges(a, middle, max(1, (1 << 18) // (b * c)))

        def outer(lo, hi):
            for k in range(lo, hi):
                _blur_cols(slabs.reshape(a, b * c), out.reshape(a, b * c), k * c, (k + 1) * c, int(radius), 0.0)
        run_ranges(b, outer, max(1, (1 << 18) // (a * c)))
        return out

    @njit(nogil=True, cache=True)
    def _blur_runs(data, out, first, last, lo, hi, radius, edge):
        """Row blur that only averages the texels of the same run (first..last of each texel):
        a UV island never takes a value from its neighbour. first < 0: leave the texel alone."""
        w = data.shape[1]
        for y in range(lo, hi):
            x = 0
            while x < w:
                if first[y, x] < 0:
                    out[y, x] = data[y, x]
                    x += 1
                    continue
                a, b = np.int64(first[y, x]), np.int64(last[y, x])
                acc, count = 0.0, 0
                for i in range(a, min(a + radius, b) + 1):
                    acc += np.float64(data[y, i])
                    count += 1
                for i in range(a, b + 1):
                    total, weight = acc, np.float64(count)
                    if edge > 0.0:
                        if i + radius + 1 <= b:
                            total += edge * np.float64(data[y, i + radius + 1])
                            weight += edge
                        if i - radius - 1 >= a:
                            total += edge * np.float64(data[y, i - radius - 1])
                            weight += edge
                    out[y, i] = np.float32(total / weight)
                    if i + radius + 1 <= b:
                        acc += np.float64(data[y, i + radius + 1])
                        count += 1
                    if i - radius >= a:
                        acc -= np.float64(data[y, i - radius])
                        count -= 1
                x = b + 1

    @njit(nogil=True, cache=True)
    def _blur_runs_down(data, out, first, last, x0, x1, radius, edge):
        """The same down the columns x0..x1; first and last are rows here."""
        h = data.shape[0]
        acc = np.zeros(x1 - x0, np.float64)
        count = np.zeros(x1 - x0, np.int64)
        for y in range(h):
            for x in range(x0, x1):
                i = x - x0
                a, b = np.int64(first[y, x]), np.int64(last[y, x])
                if a < 0:
                    out[y, x] = data[y, x]
                    continue
                if y == a:
                    acc[i], count[i] = 0.0, 0
                    for k in range(a, min(a + radius, b) + 1):
                        acc[i] += np.float64(data[k, x])
                        count[i] += 1
                total, weight = acc[i], np.float64(count[i])
                if edge > 0.0:
                    if y + radius + 1 <= b:
                        total += edge * np.float64(data[y + radius + 1, x])
                        weight += edge
                    if y - radius - 1 >= a:
                        total += edge * np.float64(data[y - radius - 1, x])
                        weight += edge
                out[y, x] = np.float32(total / weight)
                if y + radius + 1 <= b:
                    acc[i] += np.float64(data[y + radius + 1, x])
                    count[i] += 1
                if y - radius >= a:
                    acc[i] -= np.float64(data[y - radius, x])
                    count[i] -= 1

    def blur_runs(data, first, last, top, bottom, radius, edge):
        """Box blur along rows (runs first..last) and then columns (runs top..bottom)."""
        h, w = data.shape
        rows, out = np.empty_like(data), np.empty_like(data)
        run_ranges(h, lambda lo, hi: _blur_runs(data, rows, first, last, lo, hi, int(radius), float(edge)),
                   max(1, (1 << 18) // w))

        def columns(lo, hi):
            for b in range(lo, hi):
                _blur_runs_down(rows, out, top, bottom, b * 64, min(b * 64 + 64, w), int(radius), float(edge))
        run_ranges((w + 63) // 64, columns, max(1, (1 << 18) // (64 * h)))
        return out

    # ------------------------------------------------------------ line test and growth (crease masks)
    @njit(nogil=True, cache=True)
    def line_sums(field, dy, dx, steps):
        """field[y - k dy, x - k dx] summed over k = 1..steps, 0 outside the image: a running sum
        along the direction instead of `steps` shifted copies of the whole map."""
        h, w = field.shape
        out = np.zeros((h, w), np.float64)
        for j in range(h):
            y = j if dy >= 0 else h - 1 - j
            py, qy = y - dy, y - (steps + 1) * dy
            for i in range(w):
                x = i if dx >= 0 else w - 1 - i
                px, qx = x - dx, x - (steps + 1) * dx
                total = 0.0
                if 0 <= py < h and 0 <= px < w:
                    total = out[py, px] + np.float64(field[py, px])
                    if 0 <= qy < h and 0 <= qx < w:
                        total -= np.float64(field[qy, qx])
                out[y, x] = total
        return out

    @njit(nogil=True, cache=True)
    def grow_within(line, limit, steps):
        """`steps` rounds of "take the largest of the four neighbours, never more than limit"."""
        h, w = line.shape
        grown = line.copy()
        for _ in range(steps):
            changed = False
            wider = grown.copy()
            for y in range(h):
                for x in range(w):
                    here, cap = grown[y, x], limit[y, x]
                    if cap <= here:
                        continue
                    best = here
                    if y > 0:
                        best = max(best, grown[y - 1, x])
                    if y < h - 1:
                        best = max(best, grown[y + 1, x])
                    if x > 0:
                        best = max(best, grown[y, x - 1])
                    if x < w - 1:
                        best = max(best, grown[y, x + 1])
                    best = min(best, cap)
                    if best > here:
                        wider[y, x] = best
                        changed = True
            grown = wider
            if not changed:
                break
        return grown

    # ------------------------------------------------------------ levels
    @njit(nogil=True, cache=True)
    def _levels(mask, labels, out, lo, hi, invert, falling, half, center):
        h, w = mask.shape
        one, zero, half_, quarter, share = _F(1.0), _F(0.0), _F(0.5), _F(0.25), _F(0.75)
        smallest = _F(max(half, 5e-6))
        for y in range(lo, hi):
            up, down = y - 1 if y > 0 else h - 1, y + 1 if y < h - 1 else 0
            for x in range(w):
                left, right = x - 1 if x > 0 else w - 1, x + 1 if x < w - 1 else 0
                a, b, c, d, m = mask[y, left], mask[y, right], mask[up, x], mask[down, x], mask[y, x]
                if invert:
                    a, b, c, d, m = one - a, one - b, one - c, one - d, one - m
                if falling:
                    a, b, c, d, m = one - a, one - b, one - c, one - d, one - m
                own = labels[y, x]
                inside = own > 0
                gx = abs(b - a) * half_ if inside and labels[y, right] == own and labels[y, left] == own else zero
                gy = abs(d - c) * half_ if inside and labels[down, x] == own and labels[up, x] == own else zero
                width = max(smallest, min(max(gx, gy), quarter) * share)
                value = (m - center) / (_F(2.0) * width) + half_
                out[y, x] = min(max(value, zero), one)

    def levels(mask, labels, invert, falling, half, center):
        """MaskContext.levels in one pass over the map."""
        mask = np.ascontiguousarray(mask, np.float32)
        labels = np.ones(mask.shape, np.int32) if labels is None else np.ascontiguousarray(labels, np.int32)
        out = np.empty(mask.shape, np.float32)
        run_ranges(mask.shape[0], lambda lo, hi: _levels(mask, labels, out, lo, hi, bool(invert), bool(falling), float(half),
                                                         np.float32(center)), max(1, (1 << 18) // mask.shape[1]))
        return out

    # ------------------------------------------------------------ blending
    @njit(nogil=True, cache=True)
    def _blend2(result, data, alpha, lo, hi):
        for y in range(lo, hi):
            for x in range(result.shape[1]):
                a = alpha[y, x]
                result[y, x] = result[y, x] * (1.0 - a) + data[y, x] * a

    @njit(nogil=True, cache=True)
    def _blend3(result, data, alpha, lo, hi):
        for y in range(lo, hi):
            for x in range(result.shape[1]):
                a = alpha[y, x]
                for k in range(result.shape[2]):
                    result[y, x, k] = result[y, x, k] * (1.0 - a) + data[y, x, k] * a

    def blend2d(result, data, alpha):
        """result = result * (1 - alpha) + data * alpha, in place."""
        run_ranges(result.shape[0], lambda lo, hi: _blend2(result, data, alpha, lo, hi),
                   max(1, (1 << 18) // result.shape[1]))

    def blend3d(result, data, alpha):
        run_ranges(result.shape[0], lambda lo, hi: _blend3(result, data, alpha, lo, hi),
                   max(1, (1 << 17) // result.shape[1]))

    @njit(nogil=True, cache=True)
    def _scale_normal(n, out, strength, lo, hi):
        for y in range(lo, hi):
            for x in range(n.shape[1]):
                nx = n[y, x, 0] * strength
                ny = n[y, x, 1] * strength
                nz = n[y, x, 2]
                inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
                out[y, x, 0] = nx * inv
                out[y, x, 1] = ny * inv
                out[y, x, 2] = nz * inv

    def scale_normal(n, strength):
        out = np.empty(n.shape, np.float32)
        run_ranges(n.shape[0], lambda lo, hi: _scale_normal(n, out, np.float32(strength), lo, hi),
                   max(1, (1 << 17) // n.shape[1]))
        return out

    # ------------------------------------------------------------ sampling
    @njit(inline="always")
    def _cubic(t):
        """Catmull-Rom weights of the four texels around a point t (0-1) past the second one."""
        t2 = t * t
        t3 = t2 * t
        return (_F(-0.5) * t3 + t2 - _F(0.5) * t, _F(1.5) * t3 - _F(2.5) * t2 + _F(1.0),
                _F(-1.5) * t3 + _F(2.0) * t2 + _F(0.5) * t, _F(0.5) * t3 - _F(0.5) * t2)

    @njit(nogil=True, cache=True)
    def _sample_cubic(image, x, y, out, lo, hi):
        h, w, channels = image.shape
        for k in range(lo, hi):
            fx, fy = np.floor(x[k]), np.floor(y[k])
            wx, wy = _cubic(_F(x[k] - fx)), _cubic(_F(y[k] - fy))
            ix, iy = np.int64(fx), np.int64(fy)
            cols = ((ix - 1) % w, ix % w, (ix + 1) % w, (ix + 2) % w)
            rows = ((iy - 1) % h, iy % h, (iy + 1) % h, (iy + 2) % h)
            for c in range(channels):
                total = _F(0.0)
                for j in range(4):
                    row = rows[j]
                    total += (image[row, cols[0], c] * wx[0] + image[row, cols[1], c] * wx[1]
                              + image[row, cols[2], c] * wx[2] + image[row, cols[3], c] * wx[3]) * wy[j]
                out[k, c] = total

    def sample_cubic(image, x, y):
        """vtd_image.sample_wrap(cubic=True): image (h, w, c), x and y flat; returns (n, c)."""
        out = np.empty((x.shape[0], image.shape[2]), np.float32)
        run_ranges(x.shape[0], lambda lo, hi: _sample_cubic(image, x, y, out, lo, hi))
        return out
