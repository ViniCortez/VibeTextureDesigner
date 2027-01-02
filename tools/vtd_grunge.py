"""Procedural grunge library: tileless 3D grunge fields evaluated on a mesh's position map.

Every grunge is a function `fn(meters, valid, rng, scale=1.0, **params) -> float32 (H, W)` in 0-1:
  meters  (H, W, 3) surface position in meters, channels [x, up, depth]
  valid   (H, W) bool, texels covered by the mesh (others come back as 0)
  rng     numpy Generator seeded from the "seed" param
Common params: "scale" (multiplies every feature size, default 1.0) and "seed" (default 0).
Fields are computed in 3D from the position map, so they never tile and never break at UV
seams. Stroke-like grunges (scratches, fibers, smudges, splatter, cracks, leaks) also use the
surface normal (baked, or estimated from the position map), so their lines lie on the surface.

Use from a recipe mask: {"source": "grunge", "name": "spots", "scale": 1.5, "seed": 3}.
`python tools/vtd_grunge.py` prints the library with parameters.

Two noise styles (recipe key "noise_style"): "classic" is value noise whose first octave sits on
the object's axes, as every recipe before the key had it. "natural" is gradient noise with every
octave turned, bent to the classic values' distribution, so thresholds keep their coverage:
no square blotches; cells (leather, cracks) on a turned lattice with sites anywhere in their
cell, and spots, flecks and splashes with irregular outlines instead of discs.

Reusable public helpers (on flat point arrays (N, 3) in meters):
  noise3, fbm, ridged, warp, voronoi3, smoothstep, smootherstep
"""

from __future__ import annotations

import sys
from functools import lru_cache
from math import erf, sqrt
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_fast  # noqa: E402
from vtd_image import FAST_ROTATIONS, NATURAL_ROTATIONS, fbm3  # noqa: E402

REGISTRY: dict = {}
_CHUNK = 1 << 16
_M32 = 0xFFFFFFFF
_INV24 = np.float32(1.0 / 16777216.0)
_F32 = np.float32
# What generate() tells the helpers for the length of one call: the noise style and the baked
# normals. A module value, not a parameter, because every grunge calls noise3 and fbm freely.
_NOW = {"natural": False, "normals": None, "lattice": None, "labels": None}


def natural() -> bool:
    return _NOW["natural"]


def grunge(name: str, doc: str):
    def register(fn):
        REGISTRY[name] = (fn, doc)
        return fn
    return register


# ---------------------------------------------------------------- hashing
def _fmix(h):
    if vtd_fast.AVAILABLE and isinstance(h, np.ndarray) and h.dtype == np.uint32 and h.size > 4096:
        return vtd_fast.fmix32_array(np.ascontiguousarray(h).ravel()).reshape(h.shape)
    h = h ^ (h >> 16)
    h = h * 0x85EBCA6B
    h = h ^ (h >> 13)
    h = h * 0xC2B2AE35
    return h ^ (h >> 16)


def _seedmix(seed: int) -> int:
    return ((int(seed) + 1) * 0x9E3779B1) & _M32


def _u(h, salt: int):
    """Per-feature random number in [0, 1) from a feature hash and a salt."""
    mix = (salt * 0x7FEB352D + 0x1234567) & _M32
    if vtd_fast.AVAILABLE and isinstance(h, np.ndarray) and h.dtype == np.uint32 and h.size > 4096:
        return vtd_fast.unit_from_hash(np.ascontiguousarray(h).ravel(), mix).reshape(h.shape)
    g = _fmix(h ^ mix)
    return (g >> 8).astype(np.float32) * _INV24


def _idx_u32(i):
    return i.astype(np.int32).astype(np.uint32)


# ---------------------------------------------------------------- public helpers
def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smootherstep(a, b, x):
    t = np.clip((x - a) / (b - a + 1e-12), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _edge_dot(h, x, y, z):
    """Dot product of (x, y, z) with one of the 12 edge directions, chosen by 4 hash bits."""
    h = h & 15
    u = np.where(h < 8, x, y)
    v = np.where(h < 4, y, np.where((h == 12) | (h == 14), x, z))
    return np.where(h & 1, -u, u) + np.where(h & 2, -v, v)


def noise3(p: np.ndarray, seed: int = 0) -> np.ndarray:
    """Smooth noise in 0-1 for points p (N, 3); one lattice cell per unit. Value noise, or in the
    natural style gradient noise with the same distribution of values."""
    p = np.asarray(p, np.float32)
    gradient = natural()
    if vtd_fast.AVAILABLE and p.ndim == 2:
        return vtd_fast.grunge_noise3(np.ascontiguousarray(p), _seedmix(seed), gradient)
    fl = np.floor(p)
    f = p - fl
    t = f * f * f * (f * (f * 6.0 - 15.0) + 10.0)
    iu = _idx_u32(fl)
    sm = _seedmix(seed)
    a, b, c = 0x8DA6B343, 0xD8163841, 0xCB1AB31F
    mx = (iu[:, 0] * a, (iu[:, 0] + 1) * a)
    my = (iu[:, 1] * b, (iu[:, 1] + 1) * b)
    mz = (iu[:, 2] * c, (iu[:, 2] + 1) * c)

    def corner(i, j, k):
        h = _fmix(mx[i] ^ my[j] ^ mz[k] ^ sm)
        if gradient:
            return _edge_dot(h >> 28, f[:, 0] - _F32(i), f[:, 1] - _F32(j), f[:, 2] - _F32(k))
        return (h >> 8).astype(np.float32) * _INV24

    tx, ty, tz = t[:, 0], t[:, 1], t[:, 2]
    out = []
    for k in (0, 1):
        row = []
        for j in (0, 1):
            c0, c1 = corner(0, j, k), corner(1, j, k)
            row.append(c0 + (c1 - c0) * tx)
        out.append(row[0] + (row[1] - row[0]) * ty)
    n = out[0] + (out[1] - out[0]) * tz
    if not gradient:
        return n
    g = np.clip(n, -vtd_fast.GRADIENT_CLAMP, vtd_fast.GRADIENT_CLAMP)
    b1, b3, b5 = (_F32(v) for v in vtd_fast.GRADIENT_BEND)
    g2 = g * g
    return _F32(0.5) + g * (b1 + g2 * (b3 + g2 * b5))


def _rotations() -> np.ndarray:
    return NATURAL_ROTATIONS if natural() else FAST_ROTATIONS


def _octave_point(q, o, rotations=None):
    """Points turned and shifted for octave o, so the lattices of two octaves never line up."""
    rotations = _rotations() if rotations is None else rotations
    r = rotations[o % len(rotations)]
    x, y, z = q[:, 0], q[:, 1], q[:, 2]
    shift = _F32(o * 17.31)
    return np.stack([x * r[i, 0] + y * r[i, 1] + z * r[i, 2] + shift for i in range(3)], axis=1)


def fbm(p: np.ndarray, freq, octaves: int = 5, seed: int = 0, gain: float = 0.5,
        lacunarity: float = 2.03) -> np.ndarray:
    """Fractal noise, roughly 0-1 around 0.5. freq: cells per meter (float or per-axis)."""
    amps = [float(gain) ** o for o in range(int(octaves))]
    return weighted_fbm(p, freq, amps, seed, lacunarity)


def weighted_fbm(p: np.ndarray, freq, amps, seed: int = 0, lacunarity: float = 2.0) -> np.ndarray:
    """fbm with a weight of its own for every octave (0 skips the octave)."""
    p = np.asarray(p, np.float32)
    freq = np.ascontiguousarray(np.broadcast_to(np.asarray(freq, np.float32), (3,)))
    norm = float(sum(amps))
    if vtd_fast.AVAILABLE:
        mixes = np.array([_seedmix(seed + o * 101) for o in range(len(amps))], np.uint32)
        return vtd_fast.grunge_fbm(np.ascontiguousarray(p), freq, _rotations(), mixes,
                                   np.asarray(amps, np.float32), lacunarity, norm, natural())
    q = p * freq
    total = np.zeros(len(p), np.float32)
    for o, amp in enumerate(amps):
        if amp:
            total = total + noise3(_octave_point(q, o), seed + o * 101) * _F32(amp)
        q = q * _F32(lacunarity)
    return total / _F32(norm)


OCTAVE_SD = 0.2003  # spread of one octave of noise, the same in both styles


def styled(style: str, fn, *args):
    """fn(*args) with the helpers in the given noise style."""
    before = _NOW["natural"]
    _NOW["natural"] = style == "natural"
    try:
        return fn(*args)
    finally:
        _NOW["natural"] = before


@lru_cache(maxsize=64)
def classic_quantiles(octaves: int, gain: float) -> np.ndarray:
    """The classic noise source's values at 257 even steps of the surface they cover. Every mask in
    the library was tuned against these values."""
    points = np.random.default_rng(7).random((1, 120000, 3)).astype(np.float32) * _F32(997.0)
    return np.quantile(fbm3(points, 1.0, octaves, gain, 0), np.linspace(0.0, 1.0, 257)).astype(np.float32)


def match_distribution(field: np.ndarray, target: np.ndarray) -> np.ndarray:
    """field (n,) with its values moved to the target quantiles, their order kept: the same levels
    then cover the same share of any object, whatever the noise under them."""
    have = np.quantile(field[::max(1, len(field) // 200000)], np.linspace(0.0, 1.0, len(target)))
    have = np.maximum.accumulate(have + np.arange(len(have)) * 1e-9)
    return np.interp(field, have, target).astype(np.float32)


_NORMAL_STEPS = np.linspace(-4.0, 4.0, 161)
_NORMAL_SHARES = np.array([0.5 * (1.0 + erf(z / sqrt(2.0))) for z in _NORMAL_STEPS])


def standard_normal(field: np.ndarray) -> np.ndarray:
    """field (n,) with its values moved, in order, to a normal distribution of spread 1: a threshold
    then has a known share whatever the noise, far out in the tail too."""
    have = np.quantile(field[::max(1, len(field) // 400000)], _NORMAL_SHARES)
    have = np.maximum.accumulate(have + np.arange(len(have)) * 1e-9)
    return np.interp(field, have, _NORMAL_STEPS).astype(np.float32)


def share_below(z: np.ndarray) -> np.ndarray:
    """0-1: the share of a standard normal field that lies below each value."""
    return np.interp(z, _NORMAL_STEPS, _NORMAL_SHARES).astype(np.float32)


def ridged(p: np.ndarray, freq, octaves: int = 5, seed: int = 0, gain: float = 2.0,
           lacunarity: float = 2.03, sharpness: float = 2.0) -> np.ndarray:
    """Ridged multifractal in 0-1: bright thin ridges, each octave weighted by the previous."""
    q = np.asarray(p, np.float32) * np.asarray(freq, np.float32)
    tot, amp, norm, weight = 0.0, 1.0, 0.0, 1.0
    for o in range(int(octaves)):
        n = noise3(_octave_point(q, o), seed + o * 131)
        sig = 1.0 - np.abs(2.0 * n - 1.0)
        sig = sig ** sharpness
        tot = tot + sig * amp * weight
        norm += amp
        weight = np.clip(sig * gain, 0.0, 1.0)
        amp *= 0.5
        q = q * lacunarity
    return (tot / norm).astype(np.float32)


def warp(p: np.ndarray, amount: float, freq, seed: int = 0, octaves: int = 2) -> np.ndarray:
    """Domain warp: p displaced by up to ~amount meters along a 3-channel noise field."""
    p = np.asarray(p, np.float32)
    off = np.stack([fbm(p + _F32(37.7 * c), freq, octaves, seed + 11 * c) for c in range(3)], axis=-1)
    return p + (off - 0.5) * _F32(2.0 * amount)


def _site(iu, rel, ox, oy, oz, sm):
    """Jittered site (cell units, relative to the query point) of the cell at offset (ox, oy, oz)."""
    ix = iu[:, 0] + np.asarray(ox & _M32).astype(np.uint32)
    iy = iu[:, 1] + np.asarray(oy & _M32).astype(np.uint32)
    iz = iu[:, 2] + np.asarray(oz & _M32).astype(np.uint32)
    h = _fmix((ix * 0x8DA6B343) ^ (iy * 0xD8163841) ^ (iz * 0xCB1AB31F) ^ sm)
    j = np.stack([(h & 1023), (h >> 10) & 1023, (h >> 20) & 1023], -1).astype(np.float32)
    off = np.stack([np.broadcast_to(ox, h.shape), np.broadcast_to(oy, h.shape), np.broadcast_to(oz, h.shape)], -1)
    return rel + off.astype(np.float32) + j * _F32(0.6 / 1024) + _F32(0.2), h


def voronoi3(p: np.ndarray, cell: float, seed: int = 0) -> dict:
    """3D cellular noise, one jittered site per cell of size `cell` (meters).

    Classic style: only the 8 cells nearest each point are searched (sites are kept in the middle
    60% of their cell so this is right for ~98% of F2 values and virtually all F1 values); the
    cells line up with the object's axes and leather comes out like bricks. Natural style: the
    lattice is turned and a site may sit anywhere in its cell (27 cells searched), so the cells
    differ in size and shape.
    Returns f1, f2 (distances to the nearest two sites, meters), edge (exact distance to the
    wall between them, meters), wall_dir (unit normal of that wall, (N, 3)), wall_id and
    site_id (uint32 hashes; wall_id is symmetric for the two sites) and side (+-1, flips
    across the wall so `side * edge` is a signed distance that is continuous over the wall).
    """
    if natural():
        return _voronoi_natural(np.asarray(p, np.float32), float(cell), seed)
    p = np.asarray(p, np.float32)
    q = p / _F32(cell)
    i0 = np.floor(q)
    iu = _idx_u32(i0)
    rel = i0 - q
    sm = _seedmix(seed)
    n = len(p)
    sgn = np.where(-rel > 0.5, 1, -1).astype(np.int64)  # frac > 0.5 -> look at the next cell
    sx, sy, sz = sgn[:, 0], sgn[:, 1], sgn[:, 2]
    d1 = np.full(n, 1e9, np.float32)
    d2 = np.full(n, 1e9, np.float32)
    o1 = np.zeros(n, np.int8)
    o2 = np.zeros(n, np.int8)
    for code in range(8):
        a, b, c = code & 1, (code >> 1) & 1, (code >> 2) & 1
        s, _ = _site(iu, rel, a * sx, b * sy, c * sz, sm)
        d = (s * s).sum(-1)
        lt1 = d < d1
        lt2 = d < d2
        o2 = np.where(lt1, o1, np.where(lt2, np.int8(code), o2))
        d2 = np.where(lt1, d1, np.where(lt2, d, d2))
        o1 = np.where(lt1, np.int8(code), o1)
        d1 = np.where(lt1, d, d1)

    def pick(o):
        return _site(iu, rel, (o & 1) * sx, ((o >> 1) & 1) * sy, ((o >> 2) & 1) * sz, sm)
    s1, h1 = pick(o1.astype(np.int64))
    s2, h2 = pick(o2.astype(np.int64))
    m = s2 - s1
    length = np.sqrt((m * m).sum(-1)) + _F32(1e-6)
    edge = (d2 - d1) / (2.0 * length)
    return {
        "f1": np.sqrt(d1) * _F32(cell), "f2": np.sqrt(d2) * _F32(cell), "edge": edge * _F32(cell),
        "wall_dir": m / length[:, None], "wall_id": _fmix(h1 + h2), "site_id": h1,
        "side": np.where(h1 < h2, _F32(1.0), _F32(-1.0)),
    }


def _voronoi_natural(p: np.ndarray, cell: float, seed: int, jitter: float = 1.0) -> dict:
    rotation, sm = NATURAL_ROTATIONS[0], _seedmix(seed)
    if vtd_fast.AVAILABLE:
        d1, d2, wall, ids, walls, side = vtd_fast.voronoi(np.ascontiguousarray(p), 1.0 / cell, rotation, sm, jitter)
    else:
        q = _octave_point(p, 0) * _F32(1.0 / cell)
        fl = np.floor(q)
        iu, rel = _idx_u32(fl), fl - q
        n = len(p)
        d1, d2 = np.full(n, 1e9, np.float32), np.full(n, 1e9, np.float32)
        h1, h2 = np.zeros(n, np.uint32), np.zeros(n, np.uint32)
        s1, s2 = np.zeros((n, 3), np.float32), np.zeros((n, 3), np.float32)
        base, step = _F32(0.5) * (_F32(1.0) - _F32(jitter)), _F32(jitter) / _F32(1024.0)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    off = np.array([dx, dy, dz])
                    i = iu + (off & _M32).astype(np.uint32)
                    h = _fmix((i[:, 0] * 0x8DA6B343) ^ (i[:, 1] * 0xD8163841) ^ (i[:, 2] * 0xCB1AB31F) ^ sm)
                    s = np.stack([rel[:, c] + _F32(off[c]) + ((h >> (10 * c)) & 1023).astype(np.float32) * step + base
                                  for c in range(3)], axis=1)
                    d = (s * s).sum(-1)
                    first, second = d < d1, (d >= d1) & (d < d2)
                    s2 = np.where(first[:, None], s1, np.where(second[:, None], s, s2))
                    h2 = np.where(first, h1, np.where(second, h, h2))
                    d2 = np.where(first, d1, np.where(second, d, d2))
                    s1, h1, d1 = np.where(first[:, None], s, s1), np.where(first, h, h1), np.where(first, d, d1)
        wall, ids, walls = s2 - s1, h1, _fmix(h1 + h2)
        side = np.where(h1 < h2, _F32(1.0), _F32(-1.0))
    length = np.sqrt((wall * wall).sum(-1)) + _F32(1e-6)
    return {
        "f1": np.sqrt(d1) * _F32(cell), "f2": np.sqrt(d2) * _F32(cell),
        "edge": (d2 - d1) / (2.0 * length) * _F32(cell),
        "wall_dir": (wall / length[:, None]) @ rotation,  # back from the turned lattice to the object
        "wall_id": walls, "site_id": ids, "side": side,
    }


# The cells around a point, from the nearest out: two on every side, since a wall pressed into the
# surface can belong to sites further away than the next cell.
_AROUND = np.array(sorted(((x, y, z) for x in range(-2, 3) for y in range(-2, 3) for z in range(-2, 3)),
                          key=lambda d: (d[0] ** 2 + d[1] ** 2 + d[2] ** 2, d)), np.int32)


def surface_cells(p: np.ndarray, normals: np.ndarray, cell: float, seed: int = 0, jitter: float = 0.9, flat: float = 2.0,
                  pulls=(), stretch: float = 1.0) -> dict:
    """Cells of a net that lies in the surface: leather grain, scales, crazing.

    A cut through voronoi3 has walls that graze the surface and smear over it, and slivers of cells that
    sit just above it. Here every point measures distances its own way: off the surface they count
    `flat` times as much, so the sites near the surface share it out in convex cells of about one
    size (cell x cell), and along the vectors of `pulls` (unit tangents (N, 3), or shorter for a weaker pull)
    `stretch` times less, so the cells are that much longer there. The direction may turn from point to point:
    the sites stay where they are, and nothing shifts with the distance to the origin.

    Returns near and far (meters along the surface to the nearest wall and to the next), wall_dir
    (its unit normal in the surface, (N, 3)), site_id, wall_id, and the way from the point to its own site and to the
    one behind the wall (site and beside, meters, (N, 3))."""
    rotation, sm, inv = NATURAL_ROTATIONS[0], _seedmix(seed), _F32(1.0 / cell)
    p = np.ascontiguousarray(p, np.float32)
    turned = lambda v: np.stack([v[:, 0] * r[0] + v[:, 1] * r[1] + v[:, 2] * r[2] for r in rotation], axis=1)  # noqa: E731
    n = turned(np.asarray(normals, np.float32))
    metric = np.zeros((len(p), 6), np.float32)
    metric[:, :3] = 1.0
    for v, weight in ((n, flat * flat - 1.0), *((turned(np.asarray(e, np.float32)), 1.0 / stretch ** 2 - 1.0) for e in pulls)):
        for c, (i, j) in enumerate(((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2))):
            metric[:, c] += _F32(weight) * v[:, i] * v[:, j]
    if vtd_fast.AVAILABLE:
        near, far, wall, ids, walls, site, beside = vtd_fast.surface_cells(p, n, metric, inv, rotation, sm, jitter, _AROUND)
    else:
        q, count = turned(p) * inv, len(p)
        fl = np.floor(q)
        iu, rel = _idx_u32(fl), fl - q
        base, step = _F32(0.5) * (_F32(1.0) - _F32(jitter)), _F32(jitter) / _F32(1024.0)
        xx, yy, zz, xy, xz, yz = metric.T
        d = np.full((3, count), 1e9, np.float32)
        h, s = np.zeros((3, count), np.uint32), np.zeros((3, 3, count), np.float32)
        for corner in _AROUND:
            i = iu + (corner.astype(np.int64) & _M32).astype(np.uint32)
            new = _fmix((i[:, 0] * 0x8DA6B343) ^ (i[:, 1] * 0xD8163841) ^ (i[:, 2] * 0xCB1AB31F) ^ np.uint32(sm))
            x, y, z = (rel[:, c] + _F32(corner[c]) + ((new >> (10 * c)) & 1023).astype(np.float32) * step + base for c in range(3))
            dist = x * (xx * x + (xy + xy) * y + (xz + xz) * z) + y * (yy * y + (yz + yz) * z) + z * (zz * z)
            first, second, third = dist < d[0], dist < d[1], dist < d[2]
            for data, value in ((d, dist), (h, new), *((s[:, c], v) for c, v in enumerate((x, y, z)))):
                data[2] = np.where(second, data[1], np.where(third, value, data[2]))
                data[1] = np.where(first, data[0], np.where(second, value, data[1]))
                data[0] = np.where(first, value, data[0])

        def parting(other):
            x, y, z = s[other] - s[0]
            g = [xx * x + xy * y + xz * z, xy * x + yy * y + yz * z, xz * x + yz * y + zz * z]
            off = g[0] * n[:, 0] + g[1] * n[:, 1] + g[2] * n[:, 2]
            g = [v - off * n[:, c] for c, v in enumerate(g)]
            return g, np.sqrt(g[0] * g[0] + g[1] * g[1] + g[2] * g[2]) + _F32(1e-6)
        (g, length), (g3, length3) = parting(1), parting(2)
        near, far = _F32(0.5) * (d[1] - d[0]) / length, _F32(0.5) * (d[2] - d[0]) / length3
        other = far < near  # the second site can stand further behind its wall than the third
        wall = np.stack([np.where(other, b / length3, a / length) for a, b in zip(g, g3)], axis=1)
        near, far, ids, walls = np.where(other, far, near), np.where(other, near, far), h[0], _fmix(h[0] + h[1])
        site, beside = s[0].T, np.where(other, s[2], s[1]).T
    turned_back = lambda v: np.stack([v[:, 0] * rotation[0, c] + v[:, 1] * rotation[1, c] + v[:, 2] * rotation[2, c] for c in range(3)], axis=1)  # noqa: E731
    return {"near": near * _F32(cell), "far": far * _F32(cell), "wall_dir": turned_back(wall), "site_id": ids, "wall_id": walls,
            "site": turned_back(site) * _F32(cell), "beside": turned_back(beside) * _F32(cell)}


# ---------------------------------------------------------------- feature scattering
def _features(p, cell, seed, count, prob, reach=None, keep=None, shift=(0.5, 0.5, 0.5)):
    """Scatter jittered feature points on a 3D lattice and yield the ones near each point.

    A point can be influenced only by features within half a cell of it, so the 8 lattice
    cells around it are enough (cell >= 2 * reach). Yields (idx, dx, dy, dz, h): indices of
    the points that see a feature, the vectors from point to feature, and a per-feature
    hash for `_u`; valid until the next one is asked for. `keep(dx, dy, dz)` replaces the default
    ball test of radius `reach`.
    """
    cell = np.broadcast_to(np.asarray(cell, np.float32), (3,)).copy()
    q = p / cell
    i0 = np.floor(q - np.asarray(shift, np.float32))
    iu = _idx_u32(i0)
    rel = i0 - q
    iux, iuy, iuz = (np.ascontiguousarray(iu[:, c]) for c in range(3))
    rx, ry, rz = (np.ascontiguousarray(rel[:, c]) for c in range(3))
    reach2 = _F32(np.inf) if keep is not None else _F32(reach * reach)
    threshold = np.uint32(np.clip(prob, 0.0, 1.0) * 4096)
    n = len(p)
    if vtd_fast.AVAILABLE:
        h0, picked, index = np.empty(n, np.uint32), np.empty(n + 1, np.uint32), np.empty(n + 1, np.int64)
        ex, ey, ez = (np.empty(n + 1, np.float32) for _ in range(3))
    for dz in (0, 1):
        for dy in (0, 1):
            for dx in (0, 1):
                if vtd_fast.AVAILABLE:
                    vtd_fast.corner_hash(iux, iuy, iuz, dx, dy, dz, np.uint32(_seedmix(seed)), h0)
                else:
                    h0 = _fmix(((iux + np.uint32(dx)) * 0x8DA6B343) ^ ((iuy + np.uint32(dy)) * 0xD8163841)
                               ^ ((iuz + np.uint32(dz)) * 0xCB1AB31F) ^ _seedmix(seed))
                    h0 = h0 ^ (h0 >> 15)
                for k in range(count):
                    salt = ((0x9E3779B1 + 0x632BE5AB * k) & _M32) | 1
                    if vtd_fast.AVAILABLE:
                        m = vtd_fast.pick_features(h0, rx, ry, rz, dx, dy, dz, np.uint32(salt), threshold, cell, reach2,
                                                   index, ex, ey, ez, picked)
                        found = index[:m], ex[:m], ey[:m], ez[:m], picked[:m]
                    else:
                        found = _pick(h0, (rx, ry, rz), (dx, dy, dz), salt, threshold, cell, reach2)
                    if keep is not None and len(found[0]):
                        inside = keep(*found[1:4])
                        found = tuple(a[inside] for a in found)
                    if len(found[0]):
                        yield found


def _pick(h0, rel, corner, salt, threshold, cell, reach2):
    """numpy twin of vtd_fast.pick_features."""
    h = h0 * salt
    h = h ^ (h >> 13)
    index = np.flatnonzero((h >> 20) < threshold)
    h = h[index]
    g = _fmix(h ^ 0x68E31DA4)
    vectors = [(((rel[c][index] + _F32(corner[c])).astype(np.float64) + ((g >> (10 * c)) & 1023) / 1024.0)
                * float(cell[c])).astype(np.float32)
               for c in range(3)]
    near = np.flatnonzero(sum(v * v for v in vectors) < reach2)
    return (index[near], *(v[near] for v in vectors), h[near])


# ---------------------------------------------------------------- surface context
def mean_texel(meters: np.ndarray, valid: np.ndarray) -> float:
    """Mean distance between neighbouring covered texels in meters, without the jumps between islands."""
    vals = []
    for axis in (0, 1):
        m = meters[::4] if axis == 1 else meters[:, ::4]
        v = valid[::4] if axis == 1 else valid[:, ::4]
        a = np.take(m, range(1, m.shape[axis]), axis=axis)
        b = np.take(m, range(0, m.shape[axis] - 1), axis=axis)
        ok = np.take(v, range(1, m.shape[axis]), axis=axis) & np.take(v, range(0, m.shape[axis] - 1), axis=axis)
        d = np.sqrt(((a - b) ** 2).sum(-1))[ok]
        if d.size:
            vals.append(d)
    d = np.concatenate(vals) if vals else np.array([0.001], np.float32)
    top = np.percentile(d, 90)
    d = d[d <= 3.0 * max(top, 1e-9)]
    return float(max(d.mean() if d.size else 0.001, 1e-5))


class _Ctx:
    """Flat view of the covered texels plus lazily computed texel size and surface normals."""

    def __init__(self, meters, valid, grain=None):
        self.shape = valid.shape
        self.grain = None if grain is None else np.ascontiguousarray(
            np.asarray(grain, np.float32).reshape(-1, 3)[np.flatnonzero(valid.reshape(-1))])
        self.meters = meters
        self.valid = valid
        self.idx = np.flatnonzero(valid.reshape(-1))
        self.n = self.idx.size
        self.pts = np.ascontiguousarray(meters.reshape(-1, 3)[self.idx], dtype=np.float32)
        self._texel = None
        self._normals = None

    @property
    def texel(self) -> float:
        """Typical distance between neighbouring covered texels, meters."""
        if self._texel is None:
            self._texel = mean_texel(self.meters, self.valid)
        return self._texel

    @property
    def lattice(self) -> float:
        """The texel size that the places and sizes of small marks may depend on: that of a 2048 map of the
        object, whatever the size of this one, so the same flecks sit in the same places at 1K, 2K and 4K."""
        return _NOW["lattice"] or self.texel

    @property
    def normals(self) -> np.ndarray:
        """Unit surface normals (N, 3), pointing out of the surface: the baked ones when the maps
        have them. The estimate from the position map can only guess which side is out ("away from
        the object's centre"): it was wrong on 48 % of the brass pot, so dust settled under its rim."""
        if self._normals is None:
            baked = _NOW["normals"]
            if baked is not None and baked.shape[:2] == self.shape:
                self._normals = np.ascontiguousarray(baked.reshape(-1, 3)[self.idx], np.float32)
                return self._normals
            n = _estimate_normals(self.meters, self.valid, self.texel).reshape(-1, 3)[self.idx]
            if self.n:
                center = 0.5 * (self.pts.min(0) + self.pts.max(0))
                dot = (n * (self.pts - center)).sum(-1)
                flip = np.where(np.abs(dot) < 2e-3, n[:, 1] < 0, dot < 0)
                n = np.where(flip[:, None], -n, n)
            self._normals = n.astype(np.float32)
        return self._normals

    def frame(self, direction):
        """(normal, e1, e2): e1 is the reference stroke direction on the surface, e2 = n x e1."""
        n = self.normals
        if direction == "grain" and self.grain is not None:
            g = self.grain - n * (self.grain * n).sum(-1, keepdims=True)
            ln = np.sqrt((g * g).sum(-1, keepdims=True))
            e1 = np.where(ln > 0.2, g / np.maximum(ln, 1e-8), _reference_tangent(n, "random")).astype(np.float32)
            return n, e1, np.cross(n, e1).astype(np.float32)
        if direction in ("around", "down"):
            # level on the walls; on top in rings round the middle, which is the same thing at the edges
            level = np.stack([n[:, 2], np.zeros(self.n, np.float32), -n[:, 0]], axis=1)
            out = self.pts - (0.5 * (self.pts.min(0) + self.pts.max(0)) if self.n else _F32(0.0))
            ring = _normalize(np.stack([out[:, 2], np.zeros(self.n, np.float32), -out[:, 0]], axis=1) * np.where(n[:, 1:2] < 0, -1, 1))
            e1 = level + ring * (1.0 - smoothstep(0.2, 0.7, np.sqrt((level * level).sum(-1, keepdims=True))))
            e1 = _normalize(e1 - n * (e1 * n).sum(-1, keepdims=True)).astype(np.float32)
            e2 = np.cross(n, e1).astype(np.float32)
            return (n, e1, e2) if direction == "around" else (n, e2, -e1)
        e1 = _reference_tangent(n, direction)
        return n, e1, np.cross(n, e1).astype(np.float32)

    def map(self, fn, *aux):
        """Evaluate fn on chunks of points in VTD's threads (vtd_fast.run_all) and concatenate."""
        parts = vtd_fast.run_all([
            lambda s=s: np.asarray(fn(self.pts[s:s + _CHUNK], *[a[s:s + _CHUNK] for a in aux]), np.float32)
            for s in range(0, self.n, _CHUNK)])
        return np.concatenate(parts, axis=-1) if parts else np.zeros(0, np.float32)

    def image(self, values) -> np.ndarray:
        out = np.zeros(self.shape[0] * self.shape[1], np.float32)
        out[self.idx] = np.clip(values, 0.0, 1.0)
        return out.reshape(self.shape)


def _estimate_normals(m, valid, texel):
    h = m.shape[0]
    edges = np.linspace(0, h, max(1, h // 128) + 1).astype(int)
    margin = 8

    def run(lo, hi):
        a = max(lo - margin, 0)
        return _normals_band(m[a:hi + margin], valid[a:hi + margin], texel)[lo - a:hi - a]
    return np.concatenate(vtd_fast.run_all([lambda a=a, b=b: run(a, b) for a, b in zip(edges[:-1], edges[1:])]), axis=0)


def _normals_band(m, valid, texel):
    h, w, _ = m.shape
    pad = 3
    mp = np.pad(m, ((pad, pad), (pad, pad), (0, 0)), mode="edge")
    vp = np.pad(valid, pad, constant_values=False)
    lim2 = (4.0 * texel) ** 2

    def diff(axis, k):
        sa = (slice(pad + k, h + pad + k), slice(pad, w + pad)) if axis == 0 else (slice(pad, h + pad), slice(pad + k, w + pad + k))
        sb = (slice(pad - k, h + pad - k), slice(pad, w + pad)) if axis == 0 else (slice(pad, h + pad), slice(pad - k, w + pad - k))
        a, b = mp[sa], mp[sb]
        vec = (a - b) / (2.0 * k)
        ok = vp[sa] & vp[sb] & valid & ((vec * vec).sum(-1) < lim2)
        return vec, ok

    grads = []
    for axis in (0, 1):
        best = np.zeros_like(m)
        have = np.zeros(valid.shape, bool)
        for k in (3, 1):
            if have[valid].all():
                break
            vec, ok = diff(axis, k)
            take = ok & ~have
            best = np.where(take[..., None], vec, best)
            have |= take
        grads.append((best, have))
    (du, hu), (dv, hv) = grads
    n = np.cross(du, dv)
    ln = np.sqrt((n * n).sum(-1))
    good = hu & hv & (ln > 0.15 * texel * texel) & valid
    n = n / np.maximum(ln, 1e-12)[..., None]
    for _ in range(6 if not good[valid].all() else 0):
        for shift, axis in ((1, 0), (-1, 0), (1, 1), (-1, 1)):
            ng = np.roll(good, shift, axis)
            nn = np.roll(n, shift, axis)
            take = ~good & ng
            n = np.where(take[..., None], nn, n)
            good = good | take
    n = np.where(good[..., None], n, np.array([0.0, 1.0, 0.0], np.float32))
    return n.astype(np.float32)


def _normalize(v):
    return v / np.maximum(np.sqrt((v * v).sum(-1, keepdims=True)), 1e-8)


def _reference_tangent(n, direction):
    """Per-point stroke direction on the surface. Numeric direction: degrees around the up axis."""
    up = np.array([0.0, 1.0, 0.0], np.float32)
    if isinstance(direction, str):  # "random", or "grain" without a grain map
        a = np.cross(up, n)
        b = np.cross(np.array([1.0, 0.0, 0.0], np.float32), n)
        la = np.sqrt((a * a).sum(-1, keepdims=True))
        return _normalize(np.where(la > 0.25, a, b)).astype(np.float32)
    th = np.deg2rad(float(direction))
    d = np.array([np.cos(th), 0.0, np.sin(th)], np.float32)
    dt = d - n * (n @ d)[:, None]
    ut = up - n * n[:, 1:2]
    l_d = np.sqrt((dt * dt).sum(-1, keepdims=True))
    w = smoothstep(0.15, 0.4, l_d)
    mix = w * dt / np.maximum(l_d, 1e-6) + (1.0 - w) * ut / np.maximum(np.sqrt((ut * ut).sum(-1, keepdims=True)), 1e-6)
    return _normalize(mix).astype(np.float32)


def _is_random(direction) -> bool:
    return isinstance(direction, str) and direction not in ("grain", "around", "down")


def _seed(rng) -> int:
    return int(rng.integers(1 << 30))


def _quantile(x, q):
    step = max(1, x.shape[-1] // 300000)
    return np.quantile(x[..., ::step], q)


def _thin_fade(real_half_width, half_min, texel):
    """Brightness factor for a stroke drawn wider than it is (clamped to ~1.5 texels).

    On a coarse map (a big object at 1K, texels of a centimeter or more) a 1 mm scratch drawn
    1.5 texels wide would cover the surface many times over and read as white salt-and-pepper.
    Dimming it by how much it was widened keeps its average coverage right. Maps with texels
    of 2.5 mm or less (props at 2K) are left exactly as before."""
    coarse = np.clip((texel - 0.0025) / 0.005, 0.0, 1.0)
    if coarse <= 0.0:
        return 1.0
    return 1.0 - coarse * (1.0 - np.clip(real_half_width / half_min, 0.0, 1.0))


def _stroke_xy(dx, dy, dz, e1, e2, ang):
    """Coordinates (along, across) of the point relative to a stroke centered on the feature."""
    x1 = -(dx * e1[:, 0] + dy * e1[:, 1] + dz * e1[:, 2])
    x2 = -(dx * e2[:, 0] + dy * e2[:, 1] + dz * e2[:, 2])
    ca, sa = np.cos(ang), np.sin(ang)
    return x1 * ca + x2 * sa, -x1 * sa + x2 * ca


def _stroke_angle(h, direction, spread):
    if _is_random(direction):
        return _u(h, 7) * np.float32(np.pi)
    return (_u(h, 7) - 0.5) * np.float32(np.deg2rad(spread) * 2.0)


def _stroke_field(ctx, seed, cell, reach, count, prob, direction, spread, shape_fn):
    """Accumulate stroke features. shape_fn(s, b, h, dist, texel) -> value per feature."""
    n, e1, e2 = ctx.frame(direction)

    def fn(p, n_, e1_, e2_):
        acc = np.zeros(len(p), np.float32)
        for idx, dx, dy, dz, h in _features(p, cell, seed, count, prob, reach=reach):
            ang = _stroke_angle(h, direction, spread)
            s, b = _stroke_xy(dx, dy, dz, e1_[idx], e2_[idx], ang)
            dist = np.sqrt(dx * dx + dy * dy + dz * dz)
            val = shape_fn(s, b, h, dist, idx, p)
            acc[idx] = np.maximum(acc[idx], val)
        return acc
    return ctx.map(fn, n, e1, e2)


def _irregular(value) -> float:
    """How far a mark is from a disc (0-1): the grunge's own "irregular", else 0.8 in the natural style."""
    return float(np.clip(0.8 if value is None and natural() else value or 0.0, 0.0, 1.0))


def _outline(p, frame, idx, dx, dy, dz, h, r, amount, reach, seed):
    """Distance from each point to its feature, in radii of an outline of the feature's own.

    A drop, a chip or a fleck is never a disc: it is drawn out up to 2.5 times in some direction along the
    surface, and bays and tongues of its own size break its border."""
    n, e1, e2 = (a[idx] for a in frame)
    out = dx * n[:, 0] + dy * n[:, 1] + dz * n[:, 2]
    x = dx * e1[:, 0] + dy * e1[:, 1] + dz * e1[:, 2]
    y = dx * e2[:, 0] + dy * e2[:, 1] + dz * e2[:, 2]
    turn, long = _u(h, 21) * _F32(np.pi), np.sqrt(1.0 + 1.5 * amount * _u(h, 22))
    cos, sin = np.cos(turn), np.sin(turn)
    distance = np.sqrt(((x * cos + y * sin) / long) ** 2 + ((y * cos - x * sin) * long) ** 2 + out * out)
    r = np.minimum(r, reach / (1.55 * long))  # nothing is cut off at the end of its reach
    own = np.stack([_u(h, 23), _u(h, 24), _u(h, 25)], axis=1) * _F32(97.0)
    q = p[idx] / r[:, None] + own
    bays = 0.55 * noise3(q * _F32(1.1), seed + 41) + 0.30 * noise3(q * _F32(2.7) + _F32(3.1), seed + 42) \
        + 0.15 * noise3(q * _F32(6.1) + _F32(7.7), seed + 43) - 0.5
    return distance / (r * np.maximum(1.0 + 2.2 * amount * bays, 0.2))


def colonies(p: np.ndarray, size: float, seed: int = 0) -> np.ndarray:
    """(2, N) meters: how far inside a round mark that grew outward from a point each place lies (negative between
    the marks), and how far from the line where it met its neighbor. Rust, mold and lichen grow so.

    A few old marks reach `size` across, many young ones are far smaller. Cut lower and every mark grows by the same
    width until they meet; a band above the cut has one width everywhere, like the bright rim of a rust spot, and
    the second value keeps the rims as a net where nothing is left between the marks."""
    p = np.asarray(p, np.float32)
    # their borders are not drawn with a compass: a slow bend and a small one
    q = warp(warp(p, 0.09 * size, 1.0 / (0.45 * size), seed + 61), 0.035 * size, 1.0 / (0.11 * size), seed + 67)
    young = _voronoi_natural(q, 0.4 * size, seed + 71)
    first, second = -young["f1"], -young["f2"]
    for k, (cell, count, chance, big, power) in enumerate(((2.0, 4, 0.5, 0.5, 1.3), (1.1, 3, 0.5, 0.26, 1.4))):
        cell, big = cell * size, big * size
        for idx, dx, dy, dz, h in _features(q, cell, seed + 73 + k, count, chance, reach=0.5 * cell):
            deep, held = big * _u(h, 5) ** _F32(power) - np.sqrt(dx * dx + dy * dy + dz * dz), first[idx]
            first[idx], second[idx] = np.maximum(held, deep), np.maximum(second[idx], np.minimum(held, deep))
    return np.stack([first, 0.5 * (first - second)])


# ---------------------------------------------------------------- spots
@grunge("spots", "round soft spots of mixed sizes (1-5 cm)")
def spots(meters, valid, rng, scale=1.0, density=0.35, softness=0.35, size=1.0, irregular=None, **_):
    """Round soft-edged spots of mixed sizes, 1-5 cm across, with wobbly outlines.

    density   0-1 spot count: 0.15 = a few scattered spots, 0.35 = default (~12% covered),
              0.8 = heavily spotted (~35%).
    softness  0-1 edge softness (0.1 crisp, 0.8 fuzzy halo).
    size      extra multiplier on the spot radius (on top of scale).
    irregular 0-1: 0 = nearly round (default, 0.8 in the natural style), 1 = torn, drawn-out outlines.
    Output: 0 outside spots, 0.55-1 inside (per-spot intensity), soft rims.
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    s = scale * size
    rmax = max(0.025 * s, 2.5 * ctx.lattice)
    rmin = min(max(0.005 * s, 1.5 * ctx.lattice), 0.6 * rmax)
    ragged = _irregular(irregular)
    reach, count = (1.65 * rmax, 6) if ragged else (1.3 * rmax, 3)  # as many per area, in larger cells
    prob = float(np.clip(density * 1.2, 0.0, 1.0))

    def fn(p, *frame):
        wob = (fbm(p, 1.0 / (1.4 * rmax), 3, seed + 3) - 0.5) * 3.0
        wob = np.clip(wob, -1.0, 1.0)
        acc = np.zeros(len(p), np.float32)
        for idx, dx, dy, dz, h in _features(p, 2.0 * reach, seed, count, prob, reach=reach):
            r = rmin + (rmax - rmin) * _u(h, 5) ** 2
            if ragged:
                t = _outline(p, frame, idx, dx, dy, dz, h, r, ragged, reach, seed)
            else:
                t = np.sqrt(dx * dx + dy * dy + dz * dz) / (r * (1.0 + 0.3 * wob[idx]))
            prof = 1.0 - smoothstep(1.0 - 0.9 * softness, 1.0, t)
            amp = 0.55 + 0.45 * _u(h, 6)
            acc[idx] = np.maximum(acc[idx], prof * amp)
        return acc * (0.82 + 0.36 * fbm(p, 1.0 / (0.6 * rmax), 2, seed + 9))
    return ctx.image(ctx.map(fn, *(ctx.frame("random") if ragged else ())))


# ---------------------------------------------------------------- speckle
@grunge("speckle", "fine dense dots")
def speckle(meters, valid, rng, scale=1.0, density=0.5, clustering=0.5, contrast=0.7, irregular=None, **_):
    """Fine dense flecks, 0.5-2 mm, crisp jagged edges, clustered in patches.

    density     0-1: 0.2 = sparse flecks, 0.5 = default (~10% covered), 0.9 = peppered.
    clustering  0-1: 0 uniform, 1 dots only in patches.
    contrast    0-1 spread of per-dot brightness (0 = all full strength).
    irregular   0-1: how far from round the flecks are (default 0, 0.8 in the natural style).
    Dot size never drops below ~1.2 texels of a 2048 map, so dots survive at low resolution.
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    rmax = max(0.0012 * scale, 2.0 * ctx.lattice)
    rmin = min(max(0.0005 * scale, 1.0 * ctx.lattice), 0.6 * rmax)
    reach = 1.5 * rmax
    prob = float(np.clip(density * 1.3, 0.0, 1.0))
    aa = ctx.texel * 0.8
    ragged = _irregular(irregular)

    def fn(p, *frame):
        acc = np.zeros(len(p), np.float32)
        gate_all = smoothstep(0.3, 0.7, fbm(p, 1.0 / (0.12 * scale), 3, seed + 5))
        # Real flecks are never discs: a noise at the fleck's own scale makes the outline
        # jagged and the shape uneven.
        jag_all = 0.55 + 0.9 * fbm(p, 1.0 / (0.0009 * scale), 2, seed + 7)
        for idx, dx, dy, dz, h in _features(p, 2.0 * reach, seed, 3, prob, reach=reach):
            gate = gate_all[idx]
            ok = _u(h, 4) < (1.0 - clustering) + clustering * gate * 1.4
            if not ok.any():
                continue
            idx, dx, dy, dz, h = idx[ok], dx[ok], dy[ok], dz[ok], h[ok]
            r = rmin + (rmax - rmin) * _u(h, 5) ** 2.2
            if ragged:
                d = _outline(p, frame, idx, dx, dy, dz, h, r, ragged, reach, seed) * r
            else:
                d = np.sqrt(dx * dx + dy * dy + dz * dz) / jag_all[idx]
            cov = np.clip((r - d) / aa + 0.5, 0.0, 1.0)
            amp = 1.0 - contrast * 0.7 * _u(h, 6)
            acc[idx] = np.maximum(acc[idx], cov * amp)
        return acc
    return ctx.image(ctx.map(fn, *(ctx.frame("random") if ragged else ())))


# ---------------------------------------------------------------- pitting
@grunge("pitting", "small pits, corrosion or concrete pores")
def pitting(meters, valid, rng, scale=1.0, density=0.6, clustering=0.8, size=1.0, **_):
    """Small bowl-shaped pits, 1-6 mm, clustered in corroded zones, bigger inside clusters.

    density     0-1: 0.2 = a few pores, 0.5 = default, 0.9 = heavily pitted skin.
    clustering  0-1: 0 even pores (concrete), 1 pits only in patches (corrosion).
    size        extra multiplier on pit radius.
    Output is the pit depth: 1 at a pit's center, falling to 0 at the rim (smooth bowl).
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    s = scale * size
    rmax = max(0.004 * s, 2.5 * ctx.lattice)
    rmin = min(max(0.0008 * s, 1.1 * ctx.lattice), 0.6 * rmax)
    reach = 1.25 * rmax
    prob = float(np.clip(density * 1.6, 0.0, 1.0))

    def fn(p):
        wob = np.clip((fbm(p, 1.0 / (2.0 * rmax), 2, seed + 3) - 0.5) * 3.0, -1.0, 1.0)
        acc = np.zeros(len(p), np.float32)
        g_all = fbm(p, 1.0 / (0.18 * scale), 3, seed + 5)
        for idx, dx, dy, dz, h in _features(p, 2.0 * reach, seed, 4, prob, reach=reach):
            g = g_all[idx]
            gate = smoothstep(0.44, 0.58, g)
            ok = _u(h, 4) < (1.0 - clustering) + clustering * gate
            if not ok.any():
                continue
            idx, dx, dy, dz, h, g = idx[ok], dx[ok], dy[ok], dz[ok], h[ok], g[ok]
            r = rmin * (rmax / rmin) ** (_u(h, 5) ** 2.0 * (0.5 + g))
            r = np.minimum(r, rmax)
            t = np.sqrt(dx * dx + dy * dy + dz * dz) / (r * (1.0 + 0.25 * wob[idx]))
            bowl = np.clip(1.0 - t * t, 0.0, 1.0) ** 1.2
            acc[idx] = np.maximum(acc[idx], bowl * (0.7 + 0.3 * _u(h, 6)))
        return acc
    return ctx.image(ctx.map(fn))


# ---------------------------------------------------------------- blotches
def _coverage(v, density, softness):
    density = float(np.clip(density, 0.01, 0.99))
    thr = _quantile(v, 1.0 - density)
    spread = _quantile(v, 0.9) - _quantile(v, 0.1)
    s = max(softness, 0.01) * spread
    return smoothstep(thr - s, thr + s, v)


@grunge("blotches", "large soft irregular patches")
def blotches(meters, valid, rng, scale=1.0, density=0.4, softness=0.25, breakup=0.5, **_):
    """Large irregular patches, 10-30 cm across, warped outlines and uneven inner tone.

    density   0-1 fraction of surface inside patches: 0.15 = a few islands, 0.4 = default,
              0.7 = mostly covered with gaps.
    softness  0-1 edge softness (0.1 sharp stain edge, 0.6 diffuse cloud).
    breakup   0-1 amount of fine, ragged edge detail.
    Output: 0 outside, 0.6-1 inside (inner tone varies), soft transition at the edges.
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    cell = 0.3 * scale

    def fn(p):
        pw = warp(p, 0.05 * scale, 1.0 / (0.3 * scale), seed + 1, 1)
        base = fbm(pw, 1.0 / cell, 4, seed, 0.5)
        detail = fbm(pw, 1.0 / (0.04 * scale), 4, seed + 7, 0.55)
        inner = fbm(p, 1.0 / (0.09 * scale), 4, seed + 13)
        return np.stack([base + breakup * 0.25 * (detail - 0.5), inner])
    v, inner = ctx.map(fn)
    cov = _coverage(v, density, softness)
    lo, hi = _quantile(inner, 0.03), _quantile(inner, 0.97)
    tone = np.clip((inner - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
    return ctx.image(cov * (0.6 + 0.4 * tone))


# ---------------------------------------------------------------- mottle
@grunge("mottle", "multi-scale mottled variation")
def mottle(meters, valid, rng, scale=1.0, contrast=1.0, grain=0.3, veins=0.25, **_):
    """Continuous multi-scale tonal variation (no hard edges), good for color modulation.

    contrast  tone spread: 0.6 = subtle, 1.0 = default, 1.6 = strong with flattened extremes.
    grain     0-1 amount of fine 1-3 cm detail.
    veins     0-1 amount of ridged, vein-like streaks mixed in.
    Output uses the full 0-1 range with a bell-shaped distribution centered near 0.5.
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)

    def fn(p):
        pw = warp(p, 0.1 * scale, 1.0 / (0.4 * scale), seed + 1, 2)
        cloud = fbm(pw, 1.0 / (0.25 * scale), 5, seed, 0.55)
        ridge = ridged(pw, 1.0 / (0.18 * scale), 4, seed + 3)
        fine = fbm(p, 1.0 / (0.025 * scale), 4, seed + 5, 0.55)
        return (1.0 - 0.5 * veins) * (cloud + grain * 0.5 * (fine - 0.5)) + veins * 0.5 * ridge
    v = ctx.map(fn)
    x = (v - _quantile(v, 0.02)) / max(_quantile(v, 0.98) - _quantile(v, 0.02), 1e-6)
    x = np.clip(x, 0.0, 1.0)
    return ctx.image(np.clip(0.5 + (x - 0.5) * contrast, 0.0, 1.0))


# ---------------------------------------------------------------- pebble (leather grain)
def _pulled(ctx, direction) -> list:
    """How a hide is pulled over the object, as tangents (N, 3) for surface_cells: level round its walls
    and along its longer side on top, each fading into the other on the slope between (shorter vectors)."""
    n = ctx.normals
    if direction != "across":
        return [ctx.frame(direction)[1]]
    level = np.stack([n[:, 2], np.zeros(ctx.n, np.float32), -n[:, 0]], axis=1)
    steep = smoothstep(0.25, 0.75, np.sqrt((level * level).sum(-1, keepdims=True)))
    span = np.ptp(ctx.pts, axis=0) if ctx.n else np.ones(3)
    over = np.zeros((ctx.n, 3), np.float32)
    over[:, 0 if span[0] >= span[2] else 2] = 1.0
    over = _normalize(over - n * (over * n).sum(-1, keepdims=True))
    return [_normalize(level) * np.sqrt(steep), over * np.sqrt(1.0 - steep)]


@grunge("pebble", "leather grain: a connected net of fine crevices round rounded, uneven cells")
def pebble(meters, valid, rng, scale=1.0, size=0.004, width=0.2, irregular=0.4, fine=0.0,
           stretch=1.8, broken=0.3, direction="across", output="crevice", grain=None, **_):
    """Grain of finished leather: small domed cells with rounded corners, and between them a net of narrow crevices
    that never breaks into pieces. Measured on Poly Haven's Ottoman_01 (texels of 0.9 mm): cells of about 7 x 3.5 mm,
    crevices 1 mm wide over a fifth of the surface; the walls along the pull of the hide are thin and faint, the ones across
    it wide and strong, opened further in chains of several cells; no cell has a flat top.

    size       typical cell in meters, the root of its area (fine hide 0.002-0.003, upholstery 0.004-0.006, pebbled bags
               0.006-0.01; times scale). Never under 5 texels of a 2048 map: smaller cells cannot be drawn,
               and a hide without its net reads as plastic.
    width      width of a crevice as a share of the cell (0.2; 0.12 fine, 0.35 open), never under a texel.
    irregular  0-1: how much the walls bend and the cells differ in size (0 = an even net, like a print).
    fine       0-1: strength of a second, shallow net of cells half the size inside the large ones.
    stretch    cells this many times longer along the pull (1.8; 1 = even, up to 3).
    broken     0-1: how unequal the crevices are along their length (0.3). 1 leaves faint stretches, still joined.
    direction  the pull: "across" (level round the walls, along the longer side on top), "grain" (along the long side
               of every panel, maps/grain_dir.png from vtd_prop.py: straps, belts) or degrees round the up axis.
    output     "crevice" (1 in the crevice, 0 on the cells: color and gloss), "cells" (0 in the crevice, 1 on
               the crown: sheen) or "relief" (the surface itself, for a "detail" with "depth_mm": 1 gives
               crevices a twentieth of the cell deep, whatever its size).
    """
    ctx = _Ctx(meters, valid, grain)
    seed = _seed(rng)
    typical = max(float(size) * float(scale), 5.0 * ctx.lattice)
    cell = typical * float(stretch) ** (-1.0 / 6.0)  # longer cells are fewer: this keeps their area
    depth = min(cell / 0.01, 1.0)
    real = 0.6 * float(width) * cell  # half width at 1/e
    thin = 0.6 * ctx.texel
    pulls = _pulled(ctx, direction)
    relief = output == "relief"

    def net(p, n, e, c, half, number):
        # large waves crowd the cells here and spread them there, small ones bend their walls; both along the surface
        wave = [_F32(1.9 * irregular * c) * (noise3(p * _F32(1.0 / (9.0 * c)) + _F32(11.7 * k), number + 31 + k) - _F32(0.5))
                + _F32(0.8 * irregular * c) * (noise3(p * _F32(1.0 / (0.7 * c)) + _F32(5.3 * k), number + 41 + k) - _F32(0.5))
                for k in range(3)]
        wave = np.stack(wave, axis=1)
        v = surface_cells(p + wave - n * (wave * n).sum(-1, keepdims=True), n, c, number, pulls=e, stretch=stretch)
        # a joint of three crevices is wider than they are: that rounds the corners of the cells
        near = np.maximum(v["near"], _F32(1e-7))
        d = near * (_F32(1.0) + (near / np.maximum(v["far"], _F32(1e-7))) ** 3) ** _F32(-1.0 / 3.0)
        across = sum((v["wall_dir"] * tangent).sum(-1) ** 2 for tangent in e)  # 1 for a wall straight across the pull
        chain = p * np.array([1.0, 0.4, 1.0], np.float32)
        chain = _F32(0.65) * noise3(chain * _F32(1.0 / (2.2 * c)), number + 9) + _F32(0.35) * noise3(chain * _F32(1.0 / (0.9 * c)), number + 10)
        chain = smoothstep(0.45, 0.75, chain) * (0.2 + 0.8 * across)
        kept = (0.6 + 0.4 * _u(v["wall_id"], 5)) * (0.35 + 0.65 * smoothstep(0.2, 0.6, noise3(p * _F32(1.0 / (1.5 * c)), number + 12)))
        lean = 0.2 if relief else 0.4  # the faint walls show in the light more than in the color
        strength = (1.0 - broken * (1.0 - kept)) * (1.0 - lean + lean * across) * (1.0 + 0.7 * chain)
        wide = np.maximum(half * (1.0 + 0.9 * chain + 0.4 * across), thin)
        if relief:  # a pore where crevices meet
            strength = strength * (1.0 + 0.8 * np.exp(-(v["far"] / (1.3 * max(half, thin))) ** 2))
        return d, wide, strength * min(half / thin, 1.0), v["site_id"]

    def fn(p, n, *e):
        d, wide, strength, site = net(p, n, e, cell, real, seed)
        if output == "cells":
            t = 1.0 - np.clip(d / (0.3 * cell), 0.0, 1.0)
            return np.sqrt(np.clip(1.0 - t * t, 0.0, 1.0))
        second = 0.0
        if fine > 0:
            d2, wide2, strength2, _site = net(p, n, e, 0.52 * cell, 0.5 * real, seed + 77)
            second = fine * np.exp(-(d2 / wide2) ** 2) * strength2
        if relief:
            t = 1.0 - np.clip(d * _F32(2.0 * stretch ** 0.5 / cell), 0.0, 1.0)
            along = sum((p * tangent).sum(-1, keepdims=True) * tangent for tangent in e)
            grit = noise3((p - _F32(1.0 - 1.0 / stretch) * along) * _F32(1.0 / (2.2 * ctx.lattice)), seed + 22) - 0.5
            groove = np.maximum(0.6 * np.exp(-(d / (0.85 * wide)) ** 2) * strength, 0.25 * second)
            return 0.85 - depth * (groove + 0.32 * t * t - 0.1 * (_u(site, 6) - 0.5) - 0.4 * grit)
        return np.maximum(0.85 * np.exp(-(d / wide) ** 2) * strength, 0.45 * second)
    return ctx.image(ctx.map(fn, ctx.normals, *pulls))


# ---------------------------------------------------------------- weave (cloth)
WEAVES = {  # which thread lies on top where column i crosses row j: 1 the upright one, 0 the level one
    "plain": lambda i, j: (i + j) & 1,
    "twill": lambda i, j: ((i + j) % 4) < 2,
    "herringbone": lambda i, j: ((np.where((i // 6) & 1, i, -i) + j) % 4) < 2,
    "basket": lambda i, j: ((i // 2) + (j // 2)) & 1,
}


def _bow(ctx, piece, labels, number, du, dv):
    """(x, y, radius in the middle) in meters of the circle a bow-shaped island is part of, None for a straight piece. Both long
    borders of a bow lie round one center, so the lines square to its borders all meet there."""
    import vtd_morph as ndi
    rows, cols = np.divmod(ctx.idx[piece], ctx.shape[1])
    y0, x0 = max(int(rows.min()) - 1, 0), max(int(cols.min()) - 1, 0)
    box = np.zeros((int(rows.max()) - y0 + 3, int(cols.max()) - x0 + 3), bool)
    box[rows - y0 + (y0 == 0), cols - x0 + (x0 == 0)] = True
    away = ndi.gaussian_filter(ndi.distance_transform_edt(box).astype(np.float32), 2.0)
    gy, gx = np.gradient(away)
    steep = np.hypot(gx, gy)
    inside = box & (away > 3.0) & (away < 0.6 * float(away.max())) & (steep > 0.7)
    yy, xx = np.nonzero(inside)
    if len(yy) < 200:
        return None
    every = slice(None, None, max(1, len(yy) // 20000))
    yy, xx = yy[every], xx[every]
    nx, ny = gx[yy, xx].astype(np.float64) / du, gy[yy, xx].astype(np.float64) / dv
    size = np.hypot(nx, ny)
    nx, ny = nx / size, ny / size
    px, py = (xx + x0 - (x0 == 0)) * float(du), (yy + y0 - (y0 == 0)) * float(dv)
    weight, center = np.ones(len(px)), None
    for _ in range(12):  # the short ends point elsewhere and lose their say
        a = np.stack([ny, -nx], axis=1) * weight[:, None]
        center, _res, rank, _sv = np.linalg.lstsq(a, (px * ny - py * nx) * weight, rcond=None)
        if rank < 2:
            return None
        far = np.hypot(px - center[0], py - center[1])
        off = np.abs((px - center[0]) * ny - (py - center[1]) * nx) / np.maximum(far, 1e-6)
        weight = 1.0 / (1.0 + (off / 0.06) ** 2)
    if float((off < 0.12).mean()) < 0.5:
        return None
    middle = float(np.median(far))
    return None if middle > 4.0 * max(np.ptp(px), np.ptp(py)) else (float(center[0]), float(center[1]), middle)


def _threads(ctx, direction, turn, seed) -> tuple:
    """(s, t, right, down): where every texel lies across the upright and across the level threads, in meters, and how far one
    texel to the right and one down moves both.

    A piece of cloth is cut flat, and an UV island is that flat piece: on every cloth looked at, the threads run
    along the axes of the UVs, straight through folds and over bulges. So the threads are counted on the island, at
    its own size of a texel."""
    y, x = (a.astype(np.float32) for a in np.divmod(ctx.idx, ctx.shape[1]))
    s, t = np.empty(ctx.n, np.float32), np.empty(ctx.n, np.float32)
    right, down = np.zeros((ctx.n, 2), np.float32), np.zeros((ctx.n, 2), np.float32)
    given = _NOW["labels"]
    labels = given if given is not None and given.shape == ctx.shape else ctx.valid.astype(np.int32)
    own = labels.reshape(-1)[ctx.idx]
    order = np.argsort(own, kind="stable")
    cuts = np.flatnonzero(np.diff(own[order])) + 1
    grid = np.full(ctx.shape[0] * ctx.shape[1], -1, np.int64)
    grid[ctx.idx] = np.arange(ctx.n)
    for piece in np.split(order, cuts) if ctx.n else []:
        number = int(own[piece[0]])
        steps = []
        for shift, last in ((1, ctx.shape[1] - 1), (ctx.shape[1], None)):
            some = piece[:: max(1, len(piece) // 20000)]
            some = some[x[some] < last] if last is not None else some[ctx.idx[some] + shift < len(grid)]
            other = grid[ctx.idx[some] + shift]
            pair = (other >= 0) & (own[other] == number)
            gap = np.sqrt(((ctx.pts[some[pair]] - ctx.pts[other[pair]]) ** 2).sum(-1))
            steps.append(float(np.median(gap)) if gap.size else 0.0)
        du, dv = (step or max(steps) or ctx.texel for step in steps)
        angle = np.deg2rad(float(turn))
        px, py = x[piece] * _F32(du), y[piece] * _F32(dv)
        bow = _bow(ctx, piece, labels, number, du, dv) if direction == "bend" else None
        if bow is not None:  # a piece cut as a bow for a round tube: the upright threads run along the bow, the level ones across it
            cx, cy, middle = bow
            dx, dy = px - _F32(cx), py - _F32(cy)
            far = np.maximum(np.hypot(dx, dy), _F32(1e-4))
            way = np.arctan2(dy, dx)
            way = np.mod(way - np.arctan2(dy.mean(), dx.mean()) + np.pi, 2.0 * np.pi) - np.pi
            around = _F32(middle) * dx / far / far, _F32(middle) * dy / far / far
            shift = np.random.default_rng([seed & 0x7FFFFFFF, number]).random(2) * 0.05
            flat, along = (far, (dx / far * _F32(du), dy / far * _F32(dv))), (_F32(middle) * way, (-around[1] * _F32(du), around[0] * _F32(dv)))
            c, n = _F32(np.cos(angle)), _F32(np.sin(angle))
            s[piece], t[piece] = flat[0] * c + along[0] * n + _F32(shift[0]), along[0] * c - flat[0] * n + _F32(shift[1])
            for k, step in enumerate((right, down)):
                step[piece, 0], step[piece, 1] = flat[1][k] * c + along[1][k] * n, along[1][k] * c - flat[1][k] * n
            continue
        if not isinstance(direction, str) and len(piece) > 8:  # a way in the world (down a sleeve): the upright threads run along it
            every = slice(None, None, max(1, len(piece) // 20000))
            some = ctx.pts[piece[every]]
            axis = _normalize(np.asarray(direction, np.float32).reshape(1, 3))[0]
            flat = np.stack([px[every] - px[every].mean(), py[every] - py[every].mean()], axis=1).astype(np.float64)
            rise = np.linalg.lstsq(flat, ((some - some.mean(0)) @ axis).astype(np.float64), rcond=None)[0]
            if np.hypot(*rise) > 0.2:  # an island that lies across the way has none of its own
                angle += np.arctan2(rise[1], rise[0]) - np.pi / 2
        elif direction == "grain" and len(piece) > 8:  # a strap or a hem: the upright threads run along its length
            cx, cy = px - px.mean(), py - py.mean()
            long = 0.5 * np.arctan2(2.0 * float((cx * cy).mean()), float((cx * cx).mean() - (cy * cy).mean()))
            near = np.round(long / (np.pi / 2)) * (np.pi / 2)
            angle += (near if abs(long - near) < np.deg2rad(12.0) else long) - np.pi / 2
        c, n = _F32(np.cos(angle)), _F32(np.sin(angle))
        shift = np.random.default_rng([seed & 0x7FFFFFFF, number]).random(2) * 0.05
        s[piece], t[piece] = px * c + py * n + _F32(shift[0]), py * c - px * n + _F32(shift[1])
        right[piece], down[piece] = (du * c, -du * n), (dv * n, dv * c)
    return s, t, right, down


@grunge("weave", "woven cloth: upright and level threads that pass over and under each other")
def weave(meters, valid, rng, scale=1.0, size=0.0008, pattern="plain", ribs=0.6, uneven=0.4, wander=0.35, turn=0.0,
          direction="uv", output="relief", least=3.5, **_):
    """The threads of a cloth, along the UV axes of every island, which are the threads of the piece it was cut as (_threads).
    Measured on six real cloths:
    threads 2.6 to 4.6 texels of a 2048 map apart, straight and regular, and no relief at all between 8 texels and the folds.

    size       from one thread to the next in meters (0.0003 shirt, 0.0008 canvas and nylon, 0.0015 linen upholstery, 0.003 sacking;
               times scale). Never under `least` texels of a 2048 map: finer threads cannot be drawn, and a cloth
               without threads reads as plastic or paper.
    pattern    plain, twill (diagonal lines: denim, drill), herringbone (webbing, straps), basket (two and two: coarse canvas)
    ribs       0-1: the threads as ribs against their passing over and under: 0.6; 0.9 a coated or tight cloth, 0.3 loose sacking
    uneven     0-1: how much one thread differs from the next in thickness and tone
    wander     how far the threads stray from a straight line, in threads
    turn       degrees; 45 is cloth cut on the bias. direction "grain": the upright threads run along the length of each island
               (straps, hems, belts), "bend": along the bow of an island cut as a bow (the cover of a ring, a tire, a handle),
               "uv": along V.
    output     "relief" (the surface, for a "detail" with "depth_mm": 1 gives a tenth of the thread's width, whatever that is),
               "gaps" (1 between the threads, for shade), "tone" (each thread's own shade round 0.5), "upright" (1 where the
               upright threads lie on top: cloth of two colors, denim), "crowns" (thin lines on top of the threads, each with a
               strength of its own: where a coat wears through to the cloth first) or "net" (1 in the grooves round every crossing, one connected
               net: where dirt stays in a cloth, or in a coat that shows the cloth under it).
    """
    if pattern not in WEAVES:
        raise SystemExit(f"weave: unknown pattern {pattern!r}; it has {', '.join(WEAVES)}")
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    pitch = max(float(size) * float(scale), float(least) * ctx.lattice)
    s, t, right, down = _threads(ctx, direction, turn, seed)
    top = WEAVES[pattern]
    seen = float(smoothstep(1.6, 2.6, pitch / ctx.texel))  # on a small map the threads would only shimmer
    depth = min(pitch / 0.01, 1.0) * seen
    quarter = [(-0.25, -0.25), (0.25, -0.25), (-0.25, 0.25), (0.25, 0.25)]  # four looks per texel: no stairs in the threads

    def fn(p, s_, t_, right_, down_):
        stray = [_F32(wander * 2.0) * (noise3(p * _F32(1.0 / (28.0 * pitch)) + _F32(9.1 * k), seed + k) - _F32(0.5)) for k in range(2)]
        out = np.zeros(len(p), np.float32)
        for a, b in quarter:
            i_, j_ = ((v + a * right_[:, k] + b * down_[:, k]) / _F32(pitch) + stray[k] for k, v in enumerate((s_, t_)))
            i, j = np.floor(i_), np.floor(j_)
            fi, fj = i_ - i - _F32(0.5), j_ - j - _F32(0.5)
            i, j = i.astype(np.int32), j.astype(np.int32)
            own = [_u(_fmix(k.astype(np.uint32) * np.uint32(0x8DA6B343 + 2 * n) ^ np.uint32((seed + 7 * n) & _M32)), 3) for n, k in enumerate((i, j))]
            over = np.where(top(i, j), _F32(1.0), _F32(-1.0))
            # how high each thread runs at this place: up in the middle of a crossing it wins, down where it loses
            next_j = np.where(top(i, j + np.where(fj > 0, 1, -1)), _F32(1.0), _F32(-1.0))
            next_i = np.where(top(i + np.where(fi > 0, 1, -1), j), _F32(1.0), _F32(-1.0))
            bend = [over + (nxt - over) * smoothstep(0.1, 0.9, np.abs(f)) for nxt, f in ((next_j, fj), (next_i, fi))]
            thick = [_F32(1.0) + _F32(0.5 * uneven) * (o - _F32(0.5)) for o in own]
            rib = [np.sqrt(np.clip(1.0 - (2.0 * f / k) ** 2, 0.0, 1.0)) for f, k in ((fi, thick[0]), (fj, thick[1]))]
            up = rib[0] * (_F32(ribs) + _F32(1.0 - ribs) * (_F32(0.5) + _F32(0.5) * bend[0]))
            level = rib[1] * (_F32(ribs) + _F32(1.0 - ribs) * (_F32(0.5) - _F32(0.5) * bend[1]))
            if output == "tone":
                out += np.where(up > level, own[0], own[1])
            elif output == "net":
                out += np.maximum(np.abs(fi), np.abs(fj)) > _F32(0.33)
            elif output == "upright":
                out += up > level
            elif output == "crowns":
                out += np.maximum((_F32(1.0) - smoothstep(0.1, 0.24, np.abs(fi))) * (_F32(0.25) + _F32(0.75) * own[0]), (_F32(1.0) - smoothstep(0.1, 0.24, np.abs(fj))) * (_F32(0.25) + _F32(0.75) * own[1]))
            else:  # both sets are felt in a tight cloth, so the lower one still counts
                out += np.maximum(up, level) * _F32(1.0 - 0.5 * ribs) + np.minimum(up, level) * _F32(0.5 * ribs)
        return out * _F32(0.25)
    field = ctx.map(fn, s, t, right, down)
    if output in ("tone", "upright", "net"):
        return ctx.image(0.5 + (field - 0.5) * seen)
    if output == "crowns":
        return ctx.image(seen * field)
    if output == "gaps":
        return ctx.image(seen * np.clip((0.75 - field) / 0.75, 0.0, 1.0))
    return ctx.image(1.0 - depth * (1.0 - field))


@grunge("twist", "laid rope, cord or cable: strands that wind round each other, with a groove between every two")
def twist(meters, valid, rng, scale=1.0, size=0.0055, strands=3, left=False, uneven=0.4, wander=0.25, yarns=0.35, least=3.4,
          output="relief", **_):
    """The strands of a rope, slanted along the length of every island, which is the rope cut open. A rope is never a smooth tube and
    never a cloth: its grooves run round it at a slant, all at the same distance, and close where the UVs are cut.

    size      along the rope from one groove to the next, in meters (0.0055 on a 10 mm rope: about half its thickness).
              Never under `least` texels of a 2048 map: finer grooves cannot be drawn.
    strands   how many grooves one turn round the rope meets: 3 a laid rope, 6 to 8 a finer lay or a cable, 12 and more a sheath.
              It sets the slant: more strands, steeper grooves.
    left      true winds it the other way
    uneven    0-1: how much one strand differs from the next in tone and thickness
    wander    how far a groove strays, in strands
    yarns     0-1: the fine yarns inside a strand, across its slant
    output    "relief", "gaps" (1 in the groove, where shade, dirt and green stay) or "tone" (each strand's own shade round 0.5)
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    pitch = max(float(size) * float(scale), float(least) * ctx.lattice)
    s, t, right, down = _threads(ctx, "grain", 0.0, seed)
    given = _NOW["labels"]
    own = (given if given is not None and given.shape == ctx.shape else ctx.valid.astype(np.int32)).reshape(-1)[ctx.idx]
    turns = np.zeros(ctx.n, np.float32)  # how many strands one meter across the island meets: whole numbers, so the cut closes
    for number in np.unique(own):
        here = own == number
        lo, hi = np.percentile(s[here], [0.2, 99.8])
        turns[here] = float(strands) / max(float(hi - lo) * 1.02, 1e-4)
    if left:
        turns = -turns
    seen = float(smoothstep(1.6, 2.6, pitch / ctx.texel))
    quarter = [(-0.25, -0.25), (0.25, -0.25), (-0.25, 0.25), (0.25, 0.25)]

    def fn(p, s_, t_, right_, down_, turns_):
        stray = _F32(wander * 2.0) * (noise3(p * _F32(1.0 / (9.0 * pitch)), seed) - _F32(0.5))
        out = np.zeros(len(p), np.float32)
        for a, b in quarter:
            across, along = (v + a * right_[:, k] + b * down_[:, k] for k, v in enumerate((s_, t_)))
            phase = along / _F32(pitch) + across * turns_ + stray
            strand = np.floor(phase)
            f = phase - strand - _F32(0.5)
            tone = _u(_fmix((strand.astype(np.int32) % np.int32(max(int(strands), 1))).astype(np.uint32) * np.uint32(0x8DA6B343) ^ np.uint32(seed & _M32)), 3)
            wide = _F32(1.0) - _F32(0.25 * uneven) * tone
            bulge = np.sqrt(np.clip(1.0 - (2.0 * f / wide) ** 2, 0.0, 1.0))
            if output == "tone":
                out += _F32(0.5) + _F32(uneven) * (tone - _F32(0.5))
            elif output == "gaps":
                out += smoothstep(0.24, 0.47, np.abs(f) + _F32(0.06 * uneven) * (tone - _F32(0.5)))
            else:
                yarn = _F32(0.5) + _F32(0.5) * np.cos(_F32(2.0 * np.pi) * (along / _F32(0.45 * pitch) - across * turns_ * _F32(0.8)))
                out += bulge * (_F32(1.0) - _F32(0.18 * yarns) * yarn)
        return out * _F32(0.25)
    field = ctx.map(fn, s, t, right, down, turns)
    if output == "tone":
        return ctx.image(field)
    return ctx.image(seen * field if output == "gaps" else 1.0 - seen * (1.0 - field))


def _solids(ctx, labels) -> np.ndarray:
    """One number per solid piece of wood: UV islands whose borders meet in space are faces of the same board, whatever edge lies
    between them, so the ends of a plank know which way its grain runs."""
    flat = np.where(ctx.valid, labels, 0)
    edge = np.zeros(ctx.shape, bool)
    for axis in (0, 1):
        for step in (1, -1):
            edge |= np.roll(flat, step, axis) != flat
    own = flat.reshape(-1)[ctx.idx].astype(np.int64)
    some = np.flatnonzero(edge.reshape(-1)[ctx.idx])
    root = {int(k): int(k) for k in np.unique(own)}

    def find(k):
        while root[k] != k:
            root[k] = root[root[k]]
            k = root[k]
        return k
    cell = 2.5 * ctx.texel
    meets = {}
    for shift in (0.0, 0.5):  # two grids, so that no two neighbors are always cut apart
        keys = np.floor(ctx.pts[some] / cell + shift).astype(np.int64)
        code = (keys * np.array([73856093, 19349663, 83492791])).sum(1)
        order = np.lexsort((own[some], code))
        c, o = code[order], own[some][order]
        pair = (c[1:] == c[:-1]) & (o[1:] != o[:-1])
        for a, b in zip(o[:-1][pair], o[1:][pair]):
            meets[int(a), int(b)] = meets.get((int(a), int(b)), 0) + 1
    for (a, b), count in meets.items():
        if count >= 12:
            root[find(a)] = find(b)
    return np.array([find(int(k)) for k in np.unique(own)], np.int64)[np.searchsorted(np.unique(own), own)]


def _wood_axes(points, way) -> tuple:
    """(along, across, through) of a piece of wood: its length, its width and its thickness, or `way` for the first."""
    some = points[:: max(1, len(points) // 50000)].astype(np.float64)
    some = some - some.mean(0)
    _w, axes = np.linalg.eigh(some.T @ some)
    axes = axes.T[::-1]
    for k in range(3):  # a square cut is square: no grain runs off by half a degree because the UVs are denser on one side
        lead = int(np.abs(axes[k]).argmax())
        if abs(axes[k][lead]) > 0.97:
            axes[k] = np.eye(3)[lead]
    if way is not None:
        rest = [a - (a @ way) * way for a in np.eye(3)]
        rest = [a / np.linalg.norm(a) for a in rest if np.linalg.norm(a) > 0.5]
        rest.sort(key=lambda a: -np.ptp(some @ a))
        axes = [way, rest[0], np.cross(way, rest[0])]
    return tuple(a / np.linalg.norm(a) for a in axes)


@grunge("timber", "solid wood: growth rings through the whole board, lines and arches on its faces, curves on its ends, loops in its mouldings")
def timber(meters, valid, rng, scale=1.0, size=0.0025, joints=(), pith=0.09, sawn=0.35, taper=0.5, wander=0.5, uneven=0.5, direction="grain",
           output="rings", **_):
    """Wood cut from a trunk. Its rings stand as tubes round a middle (the pith) that usually lies outside the board, and every face cuts
    them its own way: straight lines on a face that points at the pith, arches on one that lies over it, curves on the ends, and loops
    wherever a groove or a round edge goes through them. A striped noise laid on the faces can do none of that, and runs on over the ends.

    size       from one ring to the next, in meters: 0.0015 slow oak or teak, 0.0025, 0.005 fast pine; times scale
    joints     where boards are glued side by side, as shares of the width of the piece ([0.42, 0.56]), or how many of them
               there are (5). Every board has a pith, a tone and a ring width of its own. A mesh shows none of this.
    pith       how far away the middle of the tree lies, in meters: 0.03 the inner boards, with tight curves on the ends; 0.2 wide old trees
    sawn       0 quarter sawn (straight lines) .. 1 flat sawn (arches); each board differs
    taper      0-1: how far the board runs out of the tree: more makes shorter arches and more of them
    wander     0-1: how much the rings bend on their way
    uneven     0-1: how much good and bad years differ, in width and in strength
    direction  "grain": along the length of every solid piece, found from the mesh (islands that meet in space are faces of one piece);
               or "x", "up", "depth"
    output     "rings" (0 in the pale early wood, rising to 1 in the dark late wood, then a clear step to the next ring), "lines" (only the
               step, a thin line), "pores" (short open vessels in the early wood: dashes on the faces, dots on the ends),
               "rays" (thin sheets from the pith outwards: fine lines across the ends, broad flecks on a quarter-sawn face, hairs on
               a flat one), "streaks" (how the tone drifts in long streaks, evenly spread over 0-1), "board" (each board's own tone round 0.5), "second" (1 on every second board), "seam" (1 on the glue line) or "ends" (1 where the
               wood is cut across)
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    given = _NOW["labels"]
    labels = given if given is not None and given.shape == ctx.shape else ctx.valid.astype(np.int32)
    named = {"x": 0, "up": 1, "depth": 2}
    way = np.eye(3)[named[direction]] if direction in named else None
    solid = _solids(ctx, labels) if ctx.n else np.zeros(0, np.int64)
    if output not in ("rings", "lines", "pores", "rays", "streaks", "board", "second", "seam", "ends"):
        raise SystemExit(f'grunge "timber": "output" is "rings", "lines", "pores", "rays", "streaks", "board", "second", "seam" or "ends", not {output!r}')
    count = int(joints) if np.isscalar(joints) else 0
    place = np.zeros((ctx.n, 3), np.float32)  # along, across, through, each from the middle of the piece
    board = np.zeros((ctx.n, 9), np.float32)
    seam = np.full(ctx.n, 1e3, np.float32)
    cross = np.zeros(ctx.n, np.float32)
    spacing = max(float(size) * float(scale), 2.5 * ctx.lattice)
    for number, piece in enumerate(np.unique(solid)):
        here = np.flatnonzero(solid == piece)
        pts = ctx.pts[here]
        axes = _wood_axes(pts, way)
        at = np.stack([pts @ a.astype(np.float32) for a in axes], 1)
        low, high = at.min(0), at.max(0)
        place[here] = at - 0.5 * (low + high)
        cross[here] = np.abs(ctx.normals[here] @ axes[0].astype(np.float32))
        own = np.random.default_rng([seed & 0x7FFFFFFF, number])
        cuts = np.cumsum(own.uniform(0.7, 1.3, max(count, 1))) if count else None
        cuts = (cuts[:-1] / cuts[-1]) if count else np.sort(np.asarray(joints, np.float64).reshape(-1))
        share = (at[:, 1] - low[1]) / max(float(high[1] - low[1]), 1e-6)
        index = np.searchsorted(cuts, share)
        edges = np.concatenate([[0.0], cuts, [1.0]])
        for cut in cuts:
            seam[here] = np.minimum(seam[here], np.abs(share - _F32(cut)) * (high[1] - low[1]))
        for k in range(len(cuts) + 1):
            r = own.random(8)
            turn = np.pi / 2 * np.clip(float(sawn) + 0.7 * (r[0] - 0.5), 0.0, 1.0)
            far = float(pith) * (0.7 + 0.8 * r[1])
            middle = (0.5 * (edges[k] + edges[k + 1]) - 0.5) * (high[1] - low[1])
            side, under = (1.0 if r[2] > 0.5 else -1.0), (-1.0 if r[3] > 0.3 else 1.0)
            board[here[index == k]] = (middle + side * far * np.cos(turn), under * far * np.sin(turn), (r[4] - 0.5) * 0.09 * float(taper),
                                       spacing * (0.75 + 0.5 * r[5]), r[6], r[7] * 91.0, k, number, r[4])
    if output == "ends":
        return ctx.image(smoothstep(0.55, 0.9, cross))
    if output == "seam":
        return ctx.image(1.0 - smoothstep(0.6 * ctx.lattice, 1.8 * ctx.lattice, seam))
    if output == "board":
        return ctx.image(board[:, 4])
    if output == "second":
        return ctx.image(board[:, 6] % 2)
    thin = max(0.0004 * float(scale), 1.5 * ctx.lattice)

    def fn(p, at, b, across):
        s = at[:, 0]
        u, v = at[:, 1] - b[:, 0], at[:, 2] - b[:, 1]
        own = b[:, 5]
        shift = np.stack([own, own * _F32(1.7), -own], 1)
        far = np.hypot(u, v) + b[:, 2] * s
        slow = np.stack([s / _F32(0.16), at[:, 1] / _F32(0.05), at[:, 2] / _F32(0.05)], 1) + shift
        quick = np.stack([s / _F32(0.035), at[:, 1] / _F32(0.009), at[:, 2] / _F32(0.009)], 1) + shift
        if output == "streaks":  # every board drifts along its own length, and through it: on an end the same streaks are spots
            q = np.stack([s / _F32(0.15 * scale), at[:, 1] / _F32(0.011 * scale), at[:, 2] / _F32(0.011 * scale)], 1) + shift
            return fbm(q, 1.0, 6, seed + 7, gain=0.68)
        gap = b[:, 3]
        far = far + _F32(wander) * gap * (_F32(9.0) * (noise3(slow, seed + 1) - _F32(0.5)) + _F32(1.3) * (noise3(quick, seed + 2) - _F32(0.5)))
        phase = far / gap
        years = np.stack([phase * _F32(0.37), own, own * _F32(0.3)], 1)
        phase = phase + _F32(1.6 * uneven) * (noise3(years, seed + 3) - _F32(0.5))
        ring = np.floor(phase)
        f = phase - ring
        h = _fmix(ring.astype(np.int32).astype(np.uint32) * np.uint32(0x8DA6B343) ^ np.uint32(seed & _M32) ^ (own * 1e4).astype(np.uint32))
        strong = _F32(1.0) - _F32(uneven) * _u(h, 3)
        step = np.clip(_F32(0.9) * _F32(ctx.texel) / gap, 0.06, 0.45)  # the next ring begins within a texel
        if output == "lines":
            bold = _F32(0.12) + _F32(0.88) * _u(h, 5) ** _F32(1.0 + 5.0 * uneven)  # most are faint, a few stand out
            return bold * np.maximum(_F32(1.0) - np.abs(f - (_F32(1.0) - step)) / (_F32(1.6) * step), 0.0)
        if output == "rings":
            return strong * smoothstep(0.1, 0.9, f) * (_F32(1.0) - smoothstep(0.0, 1.0, (f - _F32(1.0) + step) / step))
        if output == "pores":
            q = np.stack([s / _F32(0.0055 * scale), at[:, 1] / _F32(thin), at[:, 2] / _F32(thin)], 1) + shift
            early = _F32(1.0) - smoothstep(0.25, 0.75, f)
            return smoothstep(0.54, 0.9, noise3(q, seed + 4) + _F32(0.14) * early - _F32(0.07)) * (_F32(0.35) + _F32(0.65) * early)
        round_ = np.arctan2(v, u) * np.maximum(np.hypot(u, v), _F32(0.02))
        q = np.stack([round_ / _F32(max(0.0009 * scale, 2.2 * ctx.lattice)), far / _F32(0.024 * scale), (s + _F32(0.45) * far) / _F32(0.0048 * scale)], 1) + shift  # a little aslant
        side = smoothstep(0.55, 0.76, _F32(0.75) * noise3(q, seed + 5) + _F32(0.25) * noise3(q * np.array([1.0, 2.7, 2.7], np.float32), seed + 6))
        q = np.stack([round_ / _F32(max(0.0011 * scale, 2.4 * ctx.lattice)), far / _F32(0.07 * scale), own], 1) + shift  # across an end they run on for centimeters
        end = smoothstep(0.5, 0.72, noise3(q, seed + 5)) * (_F32(0.3) + _F32(0.7) * smoothstep(0.35, 0.6, noise3(q * np.array([1.0, 9.0, 1.0], np.float32), seed + 8)))
        cut = smoothstep(0.55, 0.9, across)
        return side + (end - side) * cut
    field = ctx.map(fn, place, board, cross)
    return ctx.image(share_below(standard_normal(field)) if output == "streaks" and ctx.n else field)


KNITS = ("plain", "purl", "rib", "cord")


@grunge("knit", "knitted cloth: loops that hang in each other, in rows of V, bumps, ribs or cords")
def knit(meters, valid, rng, scale=1.0, size=0.0025, pattern="plain", width=None, uneven=0.4, wander=0.5, ply=0.5, turn=0.0,
         direction="uv", output="relief", least=7.0, **_):
    """The loops of a knitted cloth, along the UV axes of every island like the threads of `weave`. A woven cloth is a grid of straight
    ribs; a knitted one has holes where four loops meet, and every loop is a piece of yarn you can count.

    size       from one row of loops to the next in meters: 0.0015 T-shirt and jersey, 0.0025 work gloves, socks and fine sweaters, 0.005
               sweaters, 0.01 chunky scarves (times scale). Never under `least` texels of a 2048 map
    pattern    plain: columns of V, the outside of a sweater. purl: rows of short bumps, each row half a stitch beside the last, the
               inside of a sweater and the back of a work glove. rib: two columns of V, two sunk ones of bumps, a cuff that stretches.
               cord: a round cord on every row and loose zigzag yarn between them, the elastic cuff of a glove or a sock
    width      of a stitch, in rows: 1.2 plain and rib, 1.65 purl, 1 cord
    uneven     0-1: how much one loop differs from the next in thickness, height and tone
    wander     how far rows and columns stray from a straight line, in stitches; cloth that is worn is pulled out of shape
    ply        0-1: the twist of the yarn, seen from 14 texels a row up
    turn       degrees; direction [x, up, depth] is the way the columns run (along an arm, down a body), whatever way the islands lie;
               "grain": along the length of each island, "uv": along V
    output     "relief", "gaps" (1 in the holes), "tone" (every loop's own shade round 0.5)
    """
    if pattern not in KNITS:
        raise SystemExit(f"knit: unknown pattern {pattern!r}; it has {', '.join(KNITS)}")
    if output not in ("relief", "gaps", "tone"):
        raise SystemExit(f"knit: unknown output {output!r}; it has relief, gaps, tone")
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    row = max(float(size) * float(scale), float(least) * ctx.lattice)
    wide = row * float(width or {"purl": 1.65, "cord": 1.0}.get(pattern, 1.2))
    s, t, right, down = _threads(ctx, direction, turn, seed)
    seen = float(smoothstep(2.5, 4.5, row / ctx.texel))  # on a small map the loops would only shimmer
    twist = _F32(0.22 * float(ply) * float(smoothstep(12.0, 20.0, row / ctx.texel)))
    depth = min(row / 0.01, 1.0) * seen

    def value(a, b, salt):
        h = a.astype(np.int32).astype(np.uint32) * np.uint32(0x8DA6B343) ^ b.astype(np.int32).astype(np.uint32) * np.uint32(0xD8163841)
        return _u(_fmix(h ^ np.uint32((seed * 0x9E3779B1 + salt) & _M32)), 3)

    def strand(across, along, half, own):
        """Height of a round yarn at `across` from its middle line; its plies are wound round it."""
        round_ = np.sqrt(np.clip(1.0 - (across / (half * (_F32(1.0) + _F32(0.45 * uneven) * (own - _F32(0.5))))) ** 2, 0.0, 1.0))
        return round_ * (_F32(1.0) - twist * (_F32(0.5) + _F32(0.5) * np.cos(_F32(6.2832) * (along * _F32(3.0) + across / half * _F32(0.35)))))

    def best(found, height, own):
        up = height > found[0]
        return [np.where(up, height, found[0]), np.where(up, own, found[1])]

    def bumps(a, b, found, level):  # the back of the loops: arcs, those of every second row half a stitch on
        for k in (-1, 0, 1):
            line = np.floor(b * _F32(2.0) + _F32(0.5)) + k
            odd = line.astype(np.int32) & 1
            col = np.floor(a + _F32(0.5) * odd)
            x, y = a + _F32(0.5) * odd - col - _F32(0.5), b - _F32(0.5) * line
            own = value(col, line, 11)
            y = y + (_F32(0.22) - _F32(0.44) * odd) * (x * x * _F32(4.0) - _F32(0.3)) * _F32(0.5)
            long = np.clip(_F32(1.0) - (x / _F32(0.42)) ** 2, 0.0, 1.0)
            found = best(found, level * strand(y, x * _F32(1.4), _F32(0.31) * np.sqrt(long + _F32(1e-4)), own) * np.sqrt(long)
                         * (_F32(1.0) - _F32(0.4 * uneven) * value(col, line, 17)), own)
        return found

    def legs(a, b, found, level):  # the face: two legs that open upward, their feet under the head of the loop below
        col = np.floor(a)
        x = np.abs(a - col - _F32(0.5))
        side = (a - col > 0.5).astype(np.int32)
        for k in (0, 1):
            line = np.floor(b) - k
            up = b - line  # 0 at the foot .. 1.5 where the next loop has covered it
            own = value(col * 2 + side, line, 23)
            middle = _F32(0.07) + _F32(0.27) * np.clip(up / _F32(1.1), 0.0, 1.3)
            rise = np.clip(up / _F32(0.35), 0.0, 1.0) * np.clip((_F32(1.55) - up) / _F32(0.6), 0.0, 1.0)
            found = best(found, level * strand(x - middle, up, _F32(0.19), own) * (_F32(0.35) + _F32(0.65) * rise) * (up < 1.55)
                         * (_F32(1.0) - _F32(0.4 * uneven) * value(col * 2 + side, line, 29)), own)
        return found

    def fn(p, s_, t_, right_, down_):
        stray = [_F32(wander * 2.0) * (fbm(p + _F32(9.1 * k), 1.0 / (22.0 * row), 2, seed + k) - _F32(0.5)) for k in range(2)]
        out = np.zeros(len(p), np.float32)
        for u, v in ((-0.25, -0.25), (0.25, -0.25), (-0.25, 0.25), (0.25, 0.25)):  # four looks per texel: no stairs
            a = (s_ + _F32(u) * right_[:, 0] + _F32(v) * down_[:, 0]) / _F32(wide) + stray[0]
            b = (t_ + _F32(u) * right_[:, 1] + _F32(v) * down_[:, 1]) / _F32(row) + stray[1]
            found = [np.zeros(len(p), np.float32), np.full(len(p), 0.5, np.float32)]
            if pattern == "plain":
                found = legs(a, b, found, _F32(1.0))
            elif pattern == "purl":
                found = bumps(a, b, found, _F32(1.0))
            elif pattern == "rib":
                raised = smoothstep(0.35, 0.65, _F32(0.5) + _F32(0.75) * np.sin(_F32(6.2832) * (a / _F32(4.0) - _F32(0.0))))
                front, back = legs(a, b, found, _F32(1.0)), bumps(a, b, found, _F32(1.0))
                pick = raised > 0.5
                found = [np.where(pick, front[0] * (_F32(0.55) + _F32(0.45) * raised), back[0] * (_F32(0.5) - _F32(0.15) * raised)), np.where(pick, front[1], back[1])]
            else:
                line = np.floor(b + _F32(0.5))
                own = value(line, np.zeros_like(line), 31)
                found = best(found, strand(b - line, a, _F32(0.27), own), own)
                line, col = np.floor(b), np.floor(a)
                own = value(col, line, 37)
                x, y = a - col, b - line
                lean = np.minimum(np.abs(x - _F32(0.5) * y), np.abs(x - _F32(1.0) + _F32(0.5) * y))
                found = best(found, _F32(0.72) * strand(lean, b, _F32(0.18), own) * (_F32(1.0) - _F32(0.5 * uneven) * own), own)
            out += found[1] if output == "tone" else found[0]
        return out * _F32(0.25)
    field = ctx.map(fn, s, t, right, down)
    if output == "tone":
        return ctx.image(0.5 + (field - 0.5) * seen)
    if output == "gaps":
        return ctx.image(seen * np.clip((0.42 - field) / 0.42, 0.0, 1.0))
    return ctx.image(1.0 - depth * (1.0 - field))


@grunge("strips", "woven strips of bamboo, cane, palm or bark: flat ribbons that pass over and under each other, each piece you see with its own tone")
def strips(meters, valid, rng, scale=1.0, size=0.01, pattern="twill", gap=0.06, uneven=0.4, wander=0.35, fray=0.35, turn=0.0,
           direction="uv", output="relief", least=6.0, **_):
    """Flat strips, along the UV axes of every island as in `weave`, but wide enough to see what each of them is made of.

    size       from one strip to the next in meters (0.003 fine hats, 0.006 mats and caskets, 0.01 baskets, 0.03 fences; times scale)
    pattern    as in weave: twill (over two, under two) is the usual basket, plain a chair seat, herringbone and basket too
    gap        share of the pitch that stays open between two strips
    uneven     0-1: how much one strip differs from the next in width and tone
    wander     how far they stray from a straight line, in strips
    fray       0-1: how ragged their edges are; split and used strips are never cut straight
    turn, direction  as in weave
    output     "relief" (the surface; for a "detail" with "depth_mm"), "gaps" (1 between the strips and where one dives under
               another), "piece" (0-1, an own value for every piece that shows between two crossings), "tone" (an own value
               for every strip), "upright" (1 where an upright strip lies on top) or "fiber" (0-1: streaks that run along whatever
               strip lies on top)
    """
    outputs = ("relief", "gaps", "piece", "tone", "upright", "fiber")
    if pattern not in WEAVES:
        raise SystemExit(f"strips: unknown pattern {pattern!r}; it has {', '.join(WEAVES)}")
    if output not in outputs:
        raise SystemExit(f"strips: unknown output {output!r}; it has {', '.join(outputs)}")
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    pitch = max(float(size) * float(scale), float(least) * ctx.lattice)
    s, t, right, down = _threads(ctx, direction, turn, seed)
    top = WEAVES[pattern]
    half = _F32(0.5 * (1.0 - float(gap)))

    def value(a, b, salt):
        h = a.astype(np.uint32) * np.uint32(0x8DA6B343) ^ b.astype(np.uint32) * np.uint32(0xD8163841)
        return _u(_fmix(h ^ np.uint32((seed * 0x9E3779B1 + salt) & _M32)), 3)

    def fn(p, s_, t_, right_, down_):
        stray = [_F32(wander * 2.0) * (noise3(p * _F32(1.0 / (9.0 * pitch)) + _F32(9.1 * k), seed + k) - _F32(0.5)) for k in range(2)]
        rag = [_F32(fray * 0.36) * (fbm(p, 1.0 / (0.55 * pitch), 3, seed + 7 + k, 0.6) - _F32(0.5)) for k in range(2)] if fray else [_F32(0.0)] * 2
        out = np.zeros(len(p), np.float32)
        for a, b in ((-0.25, -0.25), (0.25, -0.25), (-0.25, 0.25), (0.25, 0.25)):
            i_, j_ = ((v + a * right_[:, k] + b * down_[:, k]) / _F32(pitch) + stray[k] for k, v in enumerate((s_, t_)))
            i, j = np.floor(i_), np.floor(j_)
            fi, fj = i_ - i - _F32(0.5), j_ - j - _F32(0.5)
            i, j = i.astype(np.int32), j.astype(np.int32)
            zero = np.zeros_like(i)
            own = [value(i, zero, 11), value(j, zero, 23)]
            over = np.where(top(i, j), _F32(1.0), _F32(-1.0))
            wide = [half * (_F32(1.0) - _F32(0.3 * uneven) * o) + r for o, r in zip(own, rag)]
            inside = [np.abs(f) < w for f, w in zip((fi, fj), wide)]
            upright = np.where(over > 0, inside[0] | ~inside[1], inside[0] & ~inside[1])
            if output in ("piece", "fiber"):  # walk back along the strip to where this piece comes up
                start = [i.copy(), j.copy()]
                for k, (row, col) in enumerate(((i, j - 1), (i - 1, j))):
                    going = np.ones(len(i), bool)
                    for back in range(6):
                        lies = top(row, col - back) if k == 0 else ~np.asarray(top(row - back, col), bool)
                        going &= np.asarray(lies, bool)
                        start[1 - k] -= going
                piece = np.where(upright, value(i, start[1], 37), value(start[0], j, 53))
            if output == "piece":
                out += piece
            elif output == "tone":
                out += np.where(upright, own[0], own[1])
            elif output == "upright":
                out += upright
            elif output == "fiber":
                across, along = np.where(upright, i_, j_), np.where(upright, j_, i_)
                q = np.stack([across * _F32(9.0), along * _F32(0.35), piece * _F32(97.0) + np.where(upright, _F32(0.0), _F32(131.0))], axis=-1).astype(np.float32)
                out += _F32(0.6) * noise3(q, seed + 5) + _F32(0.4) * noise3(q * _F32(2.3), seed + 6)
            else:
                next_j = np.where(top(i, j + np.where(fj > 0, 1, -1)), _F32(1.0), _F32(-1.0))
                next_i = np.where(top(i + np.where(fi > 0, 1, -1), j), _F32(1.0), _F32(-1.0))
                bend = [over + (nxt - over) * smoothstep(0.22, 0.78, np.abs(f)) for nxt, f in ((next_j, fj), (next_i, fi))]
                # a ribbon: level across, its two edges rounded off
                flat = [np.sqrt(np.clip(1.0 - np.clip((np.abs(f) / w - _F32(0.72)) / _F32(0.28), 0.0, 1.0) ** 2, 0.0, 1.0)) for f, w in ((fi, wide[0]), (fj, wide[1]))]
                up = flat[0] * (_F32(0.55) + _F32(0.45) * bend[0]) * inside[0]
                level = flat[1] * (_F32(0.55) - _F32(0.45) * bend[1]) * inside[1]
                out += np.maximum(up, level)
        return out * _F32(0.25)
    field = ctx.map(fn, s, t, right, down)
    if output == "gaps":
        return ctx.image(np.clip((0.72 - field) / 0.6, 0.0, 1.0))
    return ctx.image(field)


# ---------------------------------------------------------------- scratches
@grunge("scratches", "thin random line segments")
def scratches(meters, valid, rng, scale=1.0, density=0.4, length=0.05, direction="random",
              spread=20.0, width=0.0008, crowd=1, **_):
    """Thin scratches lying on the surface, a few cm long, slightly curved, with uneven gaps and pressure.
    Strokes wider than about 2.5 texels taper to points and split into parallel lines.

    density    0-1: 0.15 = a handful, 0.4 = default (~150 per m2), 0.9 = heavily scuffed.
    length     typical scratch length in meters (0.05).
    direction  "random" or degrees around the up axis (scratches follow that direction
               projected onto each surface; on walls facing it they run vertically).
    spread     +- degrees of angle scatter when direction is numeric.
    width      scratch width in meters; never thinner than ~1.5 texels.
    crowd      how many times more of them than density 1 draws: 10 for a surface that is cut on every day.
    Output: 0 background, 0.35-1 along scratches (anti-aliased, faint toward the ends).
    """
    ctx = _Ctx(meters, valid, _.get("grain"))
    seed = _seed(rng)
    big = length * scale
    reach = 0.78 * big
    cell = 2.0 * reach
    half_min = 0.75 * ctx.texel
    aa = 0.8 * ctx.texel

    def shape(s, b, h, dist, idx, p):
        hl = 0.5 * big * (0.5 + _u(h, 8))
        sgn = np.where(_u(h, 11) < 0.5, -1.0, 1.0)
        b = b + sgn * 0.10 * _u(h, 12) * s * s / hl
        t = np.abs(s) / hl
        along = smoothstep(1.0, 0.75, t)
        real = 0.5 * width * scale * (0.6 + 0.8 * _u(h, 9))
        # A stroke several texels wide with one width and blunt ends reads as a worm, so it tapers
        # to points and, where the pressure drops, splits into thin parallel lines. "wide" is 0 up
        # to about 2.5 texels across, where none of this can be drawn: thin scratches stay thin.
        wide = smoothstep(1.2, 2.6, real / ctx.texel)
        lean = 0.6 * (_u(h, 15) - 0.5)
        taper = np.sqrt(np.clip(1.0 - (s / hl - lean * (1.0 - t * t)) ** 2, 0.0, 1.0))
        wd = np.maximum(real * (1.0 - wide * (1.0 - taper)), half_min) * (0.5 + 0.5 * along)
        cov = np.clip((wd - np.abs(b)) / aa + 0.5, 0.0, 1.0) * _thin_fade(real, half_min, ctx.texel)
        across = np.maximum(0.6 * real, 1.8 * ctx.texel)  # never finer than the texels: that draws dots
        k2 = np.stack([s / (9.0 * across), b / across, _u(h, 16) * 97.0], -1).astype(np.float32)
        lines = 0.6 * noise3(k2, seed + 73) + 0.4 * noise3(k2 * np.array([2.6, 1.0, 1.0], np.float32), seed + 74)
        need = 0.30 + 0.16 * np.clip(np.abs(b) / wd, 0.0, 1.0) ** 2 + 0.20 * t * t
        cov = cov * (1.0 - wide * (1.0 - smoothstep(need - 0.06, need + 0.06, lines)))
        # Skips and pressure come from noise along the stroke: a sine draws every scratch as an
        # evenly dashed stitch, and short flecks as tiny barcodes.
        k1 = np.stack([s / (0.45 * hl + 1e-6), _u(h, 13) * 97.0, _u(h, 14) * 97.0], -1).astype(np.float32)
        gaps = 1.0 - 0.9 * smoothstep(0.66, 0.8, noise3(k1, seed + 71))
        gaps = gaps * np.clip(0.45 + 0.88 * noise3(k1 * np.array([2.3, 1.0, 1.0], np.float32), seed + 72), 0.0, 1.0)
        amp = (0.35 + 0.65 * _u(h, 10)) * gaps
        return cov * amp * along * smoothstep(reach, 0.75 * reach, dist)
    return ctx.image(_stroke_field(ctx, seed, cell, reach, max(1, round(4 * crowd)), float(np.clip(density, 0, 1)),
                                   direction, spread, shape))


# ---------------------------------------------------------------- scuffs
@grunge("scuffs", "bundles of soft parallel streaks where a hide or a wall was dragged along something rough")
def scuffs(meters, valid, rng, scale=1.0, density=0.4, length=0.025, width=0.006, line=0.0007, direction="random", spread=25.0, gather=0.5, **_):
    """One rub leaves a bundle of streaks side by side, not one line: it starts at once, trails out, and its streaks break off here and
    there. Leather, suede, cloth, plaster and wood show them pale and soft; a tool on metal leaves "scratches".

    density    0-1: 0.15 = a few, 0.4 = used, 0.9 = knocked about for years.
    length     of a bundle, in meters (0.025).
    width      of a bundle, in meters (0.006); each has its own, from a third to all of it.
    line       width of one streak in a bundle, in meters; never thinner than ~1.8 texels.
    direction  "random" or degrees around the up axis; spread: +- degrees around it.
    gather     0-1 how much they lie in the same places, 0 all over.
    Output: 0 beside them, up to 1 in the clearest streaks.
    """
    ctx = _Ctx(meters, valid, _.get("grain"))
    seed = _seed(rng)
    big, fine = length * scale, max(float(line) * scale, 1.8 * ctx.lattice)
    reach = 0.8 * big + 0.5 * width * scale
    lies = ctx.map(lambda p: smoothstep(0.35, 0.62, fbm(p, 1.0 / (2.6 * big), 2, seed + 31)))

    def shape(s, b, h, dist, idx, p):
        half = 0.5 * big * (0.45 + 0.95 * _u(h, 8) ** 1.5)
        wide = np.maximum(0.5 * width * scale * (0.3 + 0.7 * _u(h, 9)), 0.8 * fine)
        b = b + np.where(_u(h, 11) < 0.5, -1.0, 1.0) * 0.05 * _u(h, 12) * s * s / half
        t = s / half
        along = smoothstep(-1.0, -0.72, t) * smoothstep(1.0, -0.1, t)
        own = _u(h, 13) * _F32(97.0)
        at = np.stack([s / (0.55 * half), b / fine, own], -1).astype(np.float32)
        lines = 0.6 * noise3(at, seed + 32) + 0.4 * noise3(at * np.array([2.7, 1.9, 1.0], np.float32), seed + 33)
        need = 0.34 + 0.3 * np.clip(np.abs(b) / wide, 0.0, 1.5) ** 2 + 0.22 * (1.0 - along)
        return smoothstep(need, need + 0.24, lines) * along ** 0.5 * (0.35 + 0.65 * _u(h, 10)) * smoothstep(reach, 0.8 * reach, dist)
    out = _stroke_field(ctx, seed, 2.0 * reach, reach, 12, float(np.clip(density, 0, 1)), direction, spread, shape)
    return ctx.image(out * (1.0 - gather + gather * lies))


# ---------------------------------------------------------------- fibers
@grunge("fibers", "fine directional fibers")
def fibers(meters, valid, rng, scale=1.0, density=0.5, length=0.012, direction="random",
           spread=25.0, curl=0.35, **_):
    """Dense fine strands, ~1 cm long, slightly curled, aligned around a direction.

    density    0-1: 0.2 = a few loose fibers, 0.5 = default felt, 0.9 = very dense.
    length     typical fiber length in meters.
    direction  "random" or degrees around the up axis (projected onto the surface).
    spread     +- degrees of angle scatter when direction is numeric.
    curl       0-1 waviness of each strand.
    Output: 0 background, 0.25-1 on fibers; patchy brightness from clumping.
    """
    ctx = _Ctx(meters, valid, _.get("grain"))
    seed = _seed(rng)
    big = length * scale
    reach = 0.78 * big
    cell = 2.0 * reach
    half_min = 0.75 * ctx.texel
    aa = 0.8 * ctx.texel

    clump_cache = {}

    def shape(s, b, h, dist, idx, p):
        hl = 0.5 * big * (0.5 + _u(h, 8))
        sgn = np.where(_u(h, 11) < 0.5, -1.0, 1.0)
        b = b + sgn * curl * 0.5 * s * s / hl + 0.12 * curl * hl * np.sin(s * 6.28 / hl + _u(h, 13) * 6.28)
        along = smoothstep(1.0, 0.6, np.abs(s) / hl)
        real = 0.5 * 0.0004 * scale * (0.7 + 0.6 * _u(h, 9))
        wd = np.maximum(real, half_min)
        cov = np.clip((wd - np.abs(b)) / aa + 0.5, 0.0, 1.0) * _thin_fade(real, half_min, ctx.texel)
        key = p.ctypes.data
        if key not in clump_cache:
            clump_cache[key] = smoothstep(0.25, 0.65, fbm(p, 1.0 / (0.1 * scale), 2, seed + 4))
        clump = clump_cache[key][idx]
        amp = (0.25 + 0.75 * _u(h, 10)) * (0.4 + 0.6 * clump)
        return cov * amp * along * smoothstep(reach, 0.75 * reach, dist)
    return ctx.image(_stroke_field(ctx, seed, cell, reach, 5, float(np.clip(density * 1.44, 0, 1)),
                                   direction, spread, shape))



def board_directions(grain: np.ndarray, other: np.ndarray, apart: float = 5.0, most: int = 24) -> np.ndarray:
    """The grain of every texel, taken from the few directions that most of the wood follows (at least `apart`
    degrees from each other); `other` where there is no grain.

    A noise squashed along the grain moves by the distance to the origin times any change of direction: the
    8-bit grain map turns a little from texel to texel, which moved it by 1 to 2 mm, and streaks finer than that
    came out as scales on the legs of painted_wooden_stool. One direction per board keeps them whole."""
    length = np.sqrt((grain * grain).sum(-1, keepdims=True))
    known = length[:, 0] > 0.5
    unit = grain / np.maximum(length, 1e-8)
    lead = np.abs(unit).argmax(1)
    unit = unit * np.sign(np.take_along_axis(unit, lead[:, None], 1))  # a grain has no front end
    sample = unit[known][::max(1, int(known.sum()) // 200000)]
    if not len(sample):
        return other
    bins, index, count = np.unique(np.round(sample * 32.0).astype(np.int16), axis=0, return_inverse=True, return_counts=True)
    mean = np.stack([np.bincount(np.ravel(index), sample[:, c], len(bins)) for c in range(3)], 1)
    mean /= np.maximum(np.linalg.norm(mean, axis=1, keepdims=True), 1e-9)
    kept, near = [], np.cos(np.radians(apart))
    for b in np.argsort(-count, kind="stable"):
        if count[b] < 0.002 * len(sample) and kept or len(kept) >= most:
            break
        if not kept or np.abs(np.array(kept) @ mean[b]).max() < near:
            kept.append(mean[b])
    kept = np.array(kept, np.float32)
    return np.where(known[:, None], kept[np.abs(unit @ kept.T).argmax(1)], other).astype(np.float32)


# ---------------------------------------------------------------- peel
@grunge("peel", "paint peeling off wood: torn flakes stretched along the grain")
def peel(meters, valid, rng, scale=1.0, size=0.04, stretch=5.0, gain=0.62, octaves=6, bend=0.35,
         direction="grain", grain=None, **_):
    """Field for paint that flakes off wood (painted_wooden_cabinet, Poly Haven): threshold it
    with narrow levels, after averaging it with an edge field, so chips open on edges and
    contact points. Measured on that cabinet: chips are 3-10 times longer along the grain
    than across it, with torn outlines and islands of paint left inside.

    size       typical flake length along the grain, meters (before stretch is divided out).
    stretch    how much longer than wide the flakes are (1 = round, 5 = board grain).
    gain       roughness of the outline (fbm gain): 0.5 smooth .. 0.7 torn.
    bend       domain warp: bends the flakes so they do not read as ruled lines (not "warp",
               which is the mask-level edge warp of layer_composite).
    direction  "grain" (per-texel grain map, the default) or degrees around the up axis.
    Output 0-1 around 0.5, crisp: no blur at any scale.
    """
    ctx = _Ctx(meters, valid, grain)
    seed = _seed(rng)
    n, e1, _e2 = ctx.frame(direction)
    if direction == "grain" and ctx.grain is not None:
        e1 = board_directions(ctx.grain, e1)
    p = ctx.pts
    # Squash space along the grain: coordinates across the grain stay in world space, so the
    # flakes run continuously round a board's edge (front face to side face).
    along = (p * e1).sum(-1, keepdims=True)
    q = p + (1.0 / max(float(stretch), 1.0) - 1.0) * along * e1
    freq = 1.0 / max(size * scale / max(float(stretch), 1.0), 1e-5)
    if bend:
        w = np.stack([fbm(q, freq * 0.5, 3, seed + 7 + k * 13) for k in range(3)], -1) - 0.5
        q = q + w * (float(bend) / freq)
    f = fbm(q, freq, int(octaves), seed, gain=float(gain))
    lo, hi = _quantile(f, 0.02), _quantile(f, 0.98)
    return ctx.image((f - lo) / max(hi - lo, 1e-6))


@grunge("bark", "plates of bark round a trunk or a branch: long cracks along the limb, short ones across, every plate with a tone of its own")
def bark(meters, valid, rng, scale=1.0, size=0.045, stretch=2.6, width=0.003, wander=0.5, uneven=0.6, joined=0.45, output="crack", **_):
    """Bark that broke into plates, for "direction": "limb" (always: the cracks need the straight form of the limb, vtd_limb.py).

    The trunk grows thicker and tears its bark along its length; the long strips then break across, each at places of its own, as
    bricks in a wall do. Cells of a noise are round and meet in stars, which reads as dried mud.

    size      a plate across the limb, in meters, on a limb of usual thickness; thinner branches have narrower plates
    stretch   how many times longer than wide a plate is
    width     of an open crack, in meters
    wander    how far the long cracks stray, in plates
    uneven    0-1: how unequal the plates are
    joined    0-1: the share of cracks that are only a hair or closed, so that plates hang together
    output    "crack" (1 in the crack), "plate" (one value for each plate, 0-1), "edge" (0 at the crack to 1 in the middle of a plate) or
              "relief" (plates a little apart in height, with worn edges, and the cracks between them)
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    reach = np.sqrt(ctx.pts[:, 1] ** 2 + ctx.pts[:, 2] ** 2)
    usual = float(np.median(reach)) if ctx.n else 1.0
    columns = max(3, int(round(2.0 * np.pi * usual / max(float(size) * float(scale), 1e-4))))
    long = float(size) * float(scale) * float(stretch)
    thin = 0.7 * ctx.texel

    def fn(p, far):
        x = p[:, 0]
        turn = np.arctan2(p[:, 2], p[:, 1]) / _F32(2.0 * np.pi) * _F32(columns)
        round_ = np.stack([x * _F32(1.0 / (3.0 * long)), p[:, 1] / usual * _F32(0.7), p[:, 2] / usual * _F32(0.7)], 1)
        fine = np.stack([x * _F32(2.2 / long), p[:, 1] * _F32(1.6 / size), p[:, 2] * _F32(1.6 / size)], 1)
        stray = _F32(3.2 * wander) * (noise3(round_, seed + 1) - _F32(0.5)) + _F32(0.55 * wander) * (noise3(fine, seed + 2) - _F32(0.5))
        jag = _F32(0.10) * (noise3(p * _F32(1.0 / (0.012 * scale)), seed + 3) - _F32(0.5))
        jag = jag + _F32(0.09) * (noise3(p * _F32(1.0 / (0.004 * scale)), seed + 4) - _F32(0.5))
        turn = turn + stray + jag
        meter = np.maximum(far, 0.2 * usual) * _F32(2.0 * np.pi / columns)  # one column, here
        column = np.floor(turn)

        def edge(of):  # where the long crack left of a column lies
            return of + _F32(0.55 * uneven) * (_u(_fmix(_idx_u32(np.mod(of, columns)) * np.uint32(0x9E3779B1) ^ np.uint32(_seedmix(seed))), 1) - _F32(0.5))
        column = column - (turn < edge(column)) + (turn >= edge(column + 1.0))
        left, right = (turn - edge(column)) * meter, (edge(column + 1.0) - turn) * meter
        own = _fmix(_idx_u32(np.mod(column, columns)) * np.uint32(0x85EBCA6B) ^ np.uint32(_seedmix(seed + 5)))
        # across: every strip breaks at its own places
        run = x / long + _u(own, 2) * _F32(7.0) + _F32(0.30) * (noise3(fine * _F32(0.8), seed + 6) - _F32(0.5)) + jag * _F32(0.25)
        row = np.floor(run)
        mark = lambda of: of + _F32(0.8 * uneven) * (_u(_fmix(own + _idx_u32(of) * np.uint32(0xC2B2AE35)), 3) - _F32(0.5))  # noqa: E731
        row = row - (run < mark(row)) + (run >= mark(row + 1.0))
        low, high = (run - mark(row)) * _F32(long), (mark(row + 1.0) - run) * _F32(long)
        plate = _fmix(own + _idx_u32(row) * np.uint32(0x27D4EB2F))

        def open_(name, salt, along):
            chance = _u(name, salt)
            part = smoothstep(0.35, 0.65, noise3(along, seed + 20 + salt))
            return smoothstep(joined - 0.25, joined + 0.25, _F32(0.6) * chance + _F32(0.4) * part + _F32(0.05))
        slow = p * _F32(1.0 / (0.9 * long))
        beside = _fmix(_idx_u32(np.mod(column + 1.0, columns)) * np.uint32(0x85EBCA6B) ^ np.uint32(_seedmix(seed + 5)))
        next_ = _fmix(own + _idx_u32(row + 1.0) * np.uint32(0x27D4EB2F))
        sides = [(left, open_(own, 7, slow)), (right, open_(beside, 7, slow)), (low, open_(plate, 8, slow)), (high, open_(next_, 8, slow))]
        crack, near = _F32(0.0), _F32(1e9)
        for gap, wide in sides:
            half = np.maximum(_F32(0.5 * width) * (_F32(0.35) + wide), _F32(thin))
            crack = np.maximum(crack, (_F32(0.25) + _F32(0.75) * wide) * np.exp(-(np.maximum(gap, 0.0) / half) ** 2) * np.minimum(half / thin, 1.0))
            near = np.minimum(near, np.maximum(gap, 0.0) + (_F32(1.0) - wide) * _F32(0.35 * size))
        if output == "plate":
            return _u(plate, 9)
        middle = smoothstep(0.0, 0.3 * size, near)
        if output == "edge":
            return middle
        if output == "relief":
            return _F32(0.62) + _F32(0.20) * (_u(plate, 9) - _F32(0.5)) + _F32(0.10) * middle - _F32(0.5) * crack
        return crack
    return ctx.image(ctx.map(fn, reach))


@grunge("fracture", "broken rock: flat chips that meet in sharp edges, each tilted its own way, smaller ones on the large ones, and open cracks")
def fracture(meters, valid, rng, scale=1.0, size=0.12, levels=4, flatten=1.8, beds="up", width=0.003, open=0.35, ragged=0.5, steps=0.3, output="relief", **_):
    """The face of rock, slate, coal or a chipped block. Noise makes lumps: soft in every place, as if water had worn them. Rock breaks along
    planes, so its face is made of flats that meet in edges, and a step or a crack runs where two of them do.

    size      of the largest flats, in meters
    levels    how many sizes of flats lie on each other; each is 2.6 times smaller than the one before
    flatten   how many times longer the flats are along the beds than across them: 1 for granite, 1.8 for most rock, 4 for slate
    beds      the way the beds are stacked: "up", "x", "depth" or [x, up, depth]
    width     of an open crack, in meters
    open      0-1: the share of borders of the two largest sizes that stand open as cracks
    ragged    0-1: how far the edges stray from straight
    steps     0-1: how often one flat stands higher than the next instead of meeting it in an edge
    output    "relief" (0-1), "crack" (1 in a crack), "edge" (1 on the rim of a flat that stands higher, fading inward),
              "foot" (1 in the corner below such a rim, where shade and dirt sit) or "tone" (one value for
              each of the largest flats, 0-1)
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    axis = {"up": (0.0, 1.0, 0.0), "x": (1.0, 0.0, 0.0), "depth": (0.0, 0.0, 1.0)}.get(beds) if isinstance(beds, str) else beds
    if axis is None:
        raise SystemExit('fracture: "beds" is "up", "x", "depth" or [x, up, depth]')
    axis = np.asarray(axis, np.float32)
    axis = axis / max(float(np.linalg.norm(axis)), 1e-6)
    thin = 0.7 * ctx.texel

    squash = np.eye(3, dtype=np.float32) + _F32(float(flatten) - 1.0) * np.outer(axis, axis)  # across the beds everything is thinner

    def fn(p, n):
        height, crack, rim, foot = (np.zeros(len(p), np.float32) for _ in range(4))
        total, nowhere = 0.0, np.zeros_like(n)
        for k in range(int(levels)):
            cell = float(size) * float(scale) * float(flatten) ** (1.0 / 3.0) / 2.6 ** k
            if cell < 5.0 * ctx.texel:  # flats that small are the grain's business
                break
            stray = _F32(0.30 * ragged * cell)
            q = p + stray * np.stack([fbm(p, 1.6 / cell, 3, seed + 31 * k + c, 0.6) - _F32(0.5) for c in range(3)], axis=1)
            q = q @ squash
            v = surface_cells(q, nowhere, cell, seed + 7 * k, 0.95)  # blocks in space: a crack is a plane that goes on through the rock
            wall = v["wall_dir"] @ squash
            steep = np.sqrt(np.maximum((wall * wall).sum(-1) - (wall * n).sum(-1) ** 2, 1e-9))
            near = v["near"] / steep  # along the surface
            clear = smoothstep(0.25, 0.5, steep)  # a wall that grazes the surface would smear over it

            def plane(way):  # of the flat whose middle lies `way` from here; the same from both sides of a border, so flats meet in edges
                site = (q + way) * _F32(2.7 / cell)
                lean = np.stack([noise3(site, seed + 70 + c) for c in range(3)], axis=1) * _F32(3.2) - _F32(1.6)
                off = noise3(site, seed + 73) * _F32(2.0) - _F32(1.0)
                return -(way * lean).sum(-1) / _F32(cell) + _F32(2.2 * steps) * off * off * off
            face, other = plane(v["site"]), plane(v["beside"])
            level = face - other
            face = np.minimum(face, other + _F32(0.5 * steps))
            part = _F32((0.8, 1.2, 1.2, 0.25)[min(k, 3)] * 2.6 ** -k)  # flats of one to five centimeters lean most (measured)
            height += part * face
            total += float(part)
            if k < 2:
                gate = smoothstep(open + 0.12, open - 0.12, _F32(0.6) * _u(v["wall_id"], 15) + _F32(0.4) * noise3(p * _F32(1.4 / cell), seed + 60 + k))
                half = np.maximum(_F32(0.5 * width * (1.0 if k == 0 else 0.45)) * (_F32(0.3) + gate), _F32(thin))
                full = np.minimum(_F32(0.5 * width * (1.0 if k == 0 else 0.45)) * (_F32(0.3) + gate) / _F32(thin), 1.0)  # thinner than a texel: fainter
                crack = np.maximum(crack, np.exp(-(near / half) ** 2) * gate * clear * full)
            if k < 3:
                sharp = smoothstep(0.45, 0.8, _F32(0.6) * _u(v["wall_id"], 17) + _F32(0.4) * noise3(p * _F32(1.7 / cell), seed + 80 + k))
                foot = np.maximum(foot, sharp * smoothstep(-0.08, -0.45, level) * np.exp(-(near / max(0.03 * cell, thin)) ** 2) * _F32((1.0, 0.9, 0.7)[k]) * clear)
                rim = np.maximum(rim, (_F32(0.35) + _F32(0.65) * sharp) * smoothstep(-0.05, 0.3, level) * np.exp(-near / max(0.035 * cell, 1.5 * thin)) * _F32((1.0, 0.9, 0.7)[k]) * clear)
            if k == 0 and output == "tone":
                return _u(v["site_id"], 16)
        if output == "crack":
            return crack
        if output == "edge":
            return rim * (_F32(1.0) - crack)
        if output == "foot":
            return foot
        return _F32(0.5) + _F32(0.42) * height / _F32(max(total, 1e-6)) - _F32(0.08) * crack
    return ctx.image(ctx.map(fn, ctx.normals))


# ---------------------------------------------------------------- loose earth
@grunge("clods", "loose earth: clods, stones and crumbs of every size that lie on and between each other, with dark gaps")
def clods(meters, valid, rng, scale=1.0, size=0.012, stones=0.5, levels=4, output="relief", **_):
    """Soil that was dug and fell back: a few big clods on top, smaller ones between them, crumbs in the gaps. Noise makes hills
    of one skin; here every clod is a body of its own that hides what lies under it.

    size     meters across the largest clods (never under 6 texels)
    stones   0-1: share of the ground under clods of each of the larger sizes; the crumbs fill what is left
    levels   how many sizes there are, each 2.1 times smaller than the one before
    output   "relief": height, 0 deep in a gap, 1 on top of the largest; "gaps": 1 in the gaps; "tone": one value 0-1 for each
             clod, darker toward its foot; "big": 1 on the two largest sizes, for stones that have a color of their own
    """
    if output not in ("relief", "gaps", "tone", "big"):
        raise SystemExit(f'grunge "clods": "output" is "relief", "gaps", "tone" or "big", not {output!r}')
    ctx = _Ctx(meters, valid)
    seed, large = _seed(rng), max(size * scale, 6.0 * ctx.lattice)

    def fn(p, n):
        top, tone, big = (np.zeros(len(p), np.float32) for _ in range(3))
        for k in reversed(range(int(levels))):  # the crumbs first: what is larger lies over them
            cell = large / 2.1 ** k
            if cell < 2.7 * ctx.lattice:
                continue
            stray = _F32(0.22 * cell)
            q = p + stray * np.stack([fbm(p, 2.2 / cell, 3, seed + 41 * k + c, 0.6) - _F32(0.5) for c in range(3)], axis=1) * _F32(2.0)
            v = surface_cells(q, n, cell * 1.25, seed + 31 * k, flat=1.5)
            own = _u(v["site_id"], 3)
            there = own < (stones * (1.0 - 0.18 * (int(levels) - 1 - k)) if k < int(levels) - 1 else 1.0)
            lies = _F32(0.12) + _F32(0.2) * _u(v["site_id"], 5)  # its own size in its cell
            t = np.clip((v["near"] / _F32(cell) - (lies - _F32(0.12))) / _F32(0.26), 0.0, 1.0) * there
            lean = np.stack([_u(v["site_id"], 6 + c) for c in range(3)], axis=1) - _F32(0.5)
            tilt = np.clip((v["site"] * lean).sum(-1) / _F32(cell), -0.35, 0.35)  # its top is a flat that leans its own way
            body = _F32(0.3 + 0.7 / 1.9 ** k)
            dome = np.where(t > 0.0, body * (_F32(0.35) + _F32(0.65) * np.sqrt(t * (_F32(2.0) - t))) * (_F32(1.0) + _F32(1.1) * tilt), 0.0)
            above = (t > 0.0) & (dome >= top - _F32(0.1))
            top = np.where(above, np.maximum(dome, top * _F32(0.9)), top)
            tone = np.where(above, (_F32(0.25) + _F32(0.75) * _u(v["site_id"], 4)) * smoothstep(-0.3, 0.8, t), tone)
            big = np.where(above, smoothstep(0.0, 0.25, t) if k < 2 else _F32(0.0), big)
        silt = smoothstep(0.42, 0.62, fbm(p, 0.7 / large, 4, seed + 9, 0.6))  # here and there fine earth has filled the gaps
        if output == "relief":
            hills = fbm(p, 0.45 / large, 3, seed + 10, 0.5) - _F32(0.5)
            return np.clip(np.maximum(top, _F32(0.3) * silt) / _F32(1.55) + _F32(0.35) * hills + _F32(0.08), 0.0, 1.0)
        gaps = (_F32(1.0) - smoothstep(0.08, 0.4, top)) * (_F32(1.0) - _F32(0.85) * silt)
        return tone if output == "tone" else big if output == "big" else gaps
    return ctx.image(ctx.map(fn, ctx.normals))


# ---------------------------------------------------------------- strands (chipboard, strand board, straw board)
_STRANDS: dict = {}  # the last board that was drawn


@grunge("strands", "pressed board: flakes of wood that lie across each other, each with its own direction, tone and grain")
def strands(meters, valid, rng, scale=1.0, length=0.025, width=0.24, curl=0.35, frayed=0.6, output="tone", **_):
    """Flakes of wood or straw pressed flat with glue: every one hides what lies under it, its fibers run along it. A noise gives clouds
    without a direction, and fibers give loose hairs on an empty ground; a board is nothing but flakes.

    length   meters of a long flake; the others are down to half of it
    width    of a flake, in lengths (never under 3 texels): 0.24 chipboard, 0.4 strand board for a building site, 0.05 straw
    curl     0-1: how much they bend
    frayed   0-1: how far their ends and sides split into fibers
    output   "tone": one value 0-1 for each flake; "grain": its fibers, streaks along it, 0-1; "relief": height, a step at every border;
             "edge": 1 at the border of a flake, for glue, shadow and dust
    """
    if output not in ("tone", "grain", "relief", "edge"):
        raise SystemExit(f'grunge "strands": "output" is "tone", "grain", "relief" or "edge", not {output!r}')
    ctx = _Ctx(meters, valid)
    seed, big = _seed(rng), length * scale
    half = max(0.5 * width * big, 1.5 * ctx.lattice)
    reach = 0.5 * big + half
    n, e1, e2 = ctx.frame("random")
    fiber = max(0.16 * half, 0.8 * ctx.lattice)

    def fn(p, n_, e1_, e2_):
        top = np.zeros(len(p), np.float32)
        kept = np.repeat(np.float32([[0.5], [0.5], [0.15], [0.0]]), len(p), axis=1)  # where no flake lies: the ground, without a border
        for idx, dx, dy, dz, h in _features(p, 2.0 * reach, seed, 34, 1.0, reach=reach):
            s, b = _stroke_xy(dx, dy, dz, e1_[idx], e2_[idx], _stroke_angle(h, "random", 0.0))
            own_l = _F32(0.5 * big) * (_F32(0.5) + _F32(0.5) * _u(h, 8))
            own_w = _F32(half) * (_F32(0.55) + _F32(0.45) * _u(h, 9))
            b = b + _F32(curl) * (_u(h, 10) - _F32(0.5)) * s * s / own_l
            near = (np.abs(s) < own_l * _F32(1.0 + 0.65 * frayed)) & (np.abs(b) < own_w * _F32(1.0 + 0.25 * frayed)) & (_u(h, 12) > top[idx])
            if not near.any():
                continue
            idx, s, b, h, own_l, own_w = (v[near] for v in (idx, s, b, h, own_l, own_w))
            name = _u(h, 11) * _F32(211.0)
            streak = noise3(np.stack([b / _F32(fiber), s / _F32(14.0 * fiber), name], axis=1), seed + 3)
            broad = noise3(np.stack([b / _F32(3.1 * fiber), s / _F32(22.0 * fiber), name + _F32(5.0)], axis=1), seed + 4)
            # the ends are frayed: every fiber of a flake stops at a place of its own
            ends = np.abs(s) / own_l + _F32(1.3 * frayed) * (_F32(0.6) * broad + _F32(0.4) * streak - _F32(0.5))
            sides = np.abs(b) / own_w + _F32(0.5 * frayed) * (broad - _F32(0.5))
            inside = np.minimum((_F32(1.0) - ends) * own_l, (_F32(1.0) - sides) * own_w)
            on = inside > 0.0
            idx, rank = idx[on], _u(h, 12)[on]
            top[idx] = rank
            kept[0, idx] = _u(h, 13)[on]
            kept[1, idx] = (_F32(0.55) * streak + _F32(0.45) * broad)[on]
            kept[2, idx] = _F32(0.15) + _F32(0.6) * rank + _F32(0.25) * broad[on]
            kept[3, idx] = _F32(1.0) - np.clip(inside[on] / _F32(1.6 * ctx.lattice), 0.0, 1.0)
        return kept
    # one board asks for all four, one after the other
    key = (meters.ctypes.data, ctx.n, seed, float(big), float(half), float(curl), float(frayed), ctx.lattice, float(ctx.pts.sum()) if ctx.n else 0.0)
    if _STRANDS.get("key") != key:
        _STRANDS.clear()
        _STRANDS.update(key=key, value=ctx.map(fn, n, e1, e2))
    return ctx.image(_STRANDS["value"][("tone", "grain", "relief", "edge").index(output)])


# ---------------------------------------------------------------- texel grain
@grunge("texel_grain", "per-texel grain: the 1-texel relief of real paint and plastic")
def texel_grain(meters, valid, rng, scale=1.0, mix=0.3, **_):
    """White noise on a 3D lattice of one texel (times scale), plus a little of a 2-texel
    lattice (mix). Measured on Poly Haven paint and plastic: the fine relief and roughness sit
    at 1 texel (normal 1-texel band 3-4 x100), above the 2-8 texel bands. A speckle or any
    blurred noise puts the relief at 2-8 texels instead, which reads as orange peel.
    Output: uniform 0-1, no structure larger than two texels."""
    ctx = _Ctx(meters, valid)
    seed = _seedmix(_seed(rng))
    out = 0.0
    for k, (cell, w) in enumerate(((1.0, 1.0 - mix), (2.0, mix))):
        if w <= 0:
            continue
        fl = np.floor(ctx.pts / np.float32(ctx.texel * scale * cell))
        iu = _idx_u32(fl)
        h = _fmix((iu[:, 0] * np.uint32(0x8DA6B343)) ^ (iu[:, 1] * np.uint32(0xD8163841))
                  ^ (iu[:, 2] * np.uint32(0xCB1AB31F)) ^ seed ^ np.uint32(k * 0x9E3779B1 & 0xFFFFFFFF))
        out = out + w * (h >> 8).astype(np.float32) * _INV24
    return ctx.image(out)

# ---------------------------------------------------------------- grains (weathered stone, concrete, sandpaper)
@grunge("grains", "open grain of stone and concrete: every grain a rounded bump with a tone of its own")
def grains(meters, valid, rng, scale=1.0, size=0.0012, lost=0.15, small=0.6, output="relief", **_):
    """Grains of sand or gravel that stand free where the paste between them is washed out: large ones and,
    between them, small ones. Noise has no grains: its bumps have no border, and no tone or growth can stop at one.

    size    meters across a large grain (never under 2.7 texels); the small ones are half of it.
    lost    0-1 share of the large grains that fell out and left a hole.
    small   0-1 how high the small grains stand beside the large ones, 0 = none.
    output  "relief": height, 0 in the gaps, 0.2-1 on top of a grain (few stand high); "tone": one value 0-1 for each grain,
            darker toward its border; "gaps": 1 between the grains. The last two are also drivers of a "dissolve", for
            what grows from grain to grain (rule 67).
    """
    if output not in ("relief", "tone", "gaps"):
        raise SystemExit(f'grunge "grains": "output" is "relief", "tone" or "gaps", not {output!r}')
    ctx = _Ctx(meters, valid)
    seed, large = _seed(rng), max(size * scale, 2.7 * ctx.lattice)
    layers = [(large, 1.0, lost)] + [(max(0.55 * large, 1.9 * ctx.lattice), float(small), 0.0)] * (small > 0)

    def fn(p, n):
        top, tone = np.zeros(len(p), np.float32), np.zeros(len(p), np.float32)
        for k, (cell, height, gone) in enumerate(layers):
            v = surface_cells(p, n, cell, seed + 31 * k, flat=1.5)
            t = np.clip(v["near"] / _F32(0.36 * cell), 0.0, 1.0)
            own = _u(v["site_id"], 3)
            stands = own >= gone
            dome = np.sqrt(t * (_F32(2.0) - t)) * _F32(height) * (_F32(0.2) + _F32(0.8) * own * own) * stands
            above = dome >= top
            # it darkens toward its border: a flat tone up to the border is a chip of confetti
            top, tone = np.where(above, dome, top), np.where(above, _u(v["site_id"], 4) * smoothstep(-0.25, 0.9, t) * stands, tone)
        return top if output == "relief" else tone if output == "tone" else _F32(1.0) - smoothstep(0.02, 0.2, top)
    return ctx.image(ctx.map(fn, ctx.normals))


# ---------------------------------------------------------------- smudges
@grunge("smudges", "soft rubbed smears")
def smudges(meters, valid, rng, scale=1.0, density=0.35, length=0.14, direction="random",
            spread=25.0, softness=0.75, **_):
    """Soft finger-wide smears with faint streaks inside, 10-20 cm long.

    density    0-1: 0.15 = a few wipes, 0.35 = default, 0.8 = surface heavily handled.
    length     typical smear length in meters.
    direction  "random" or degrees around the up axis (projected onto the surface).
    spread     +- degrees of angle scatter when direction is numeric.
    softness   0-1 edge softness (0.2 = crisp wipe edge, 0.75 = default, 0.95 = vague cloud).
    Output: 0 background, up to 0.9 at the strongest smear core; overlaps accumulate.
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    big = length * scale
    whmax = 0.032 * scale
    reach = 0.75 * big + 1.3 * whmax
    cell = 2.0 * reach
    n, e1, e2 = ctx.frame(direction)
    prob = float(np.clip(density * 1.5, 0.0, 1.0))

    def fn(p, n_, e1_, e2_):
        acc = np.zeros(len(p), np.float32)
        for idx, dx, dy, dz, h in _features(p, cell, seed, 3, prob, reach=reach):
            ang = _stroke_angle(h, direction, spread)
            s, b = _stroke_xy(dx, dy, dz, e1_[idx], e2_[idx], ang)
            hl = 0.5 * big * (0.5 + _u(h, 8))
            sgn = np.where(_u(h, 11) < 0.5, -1.0, 1.0)
            b = b + sgn * 0.06 * _u(h, 12) * s * s / hl
            wh = whmax * (0.5 + 0.5 * _u(h, 9))
            t = s / hl
            wh = wh * np.clip(1.0 - t ** 4, 0.0, 1.0) ** 0.5
            lat = 1.0 - smoothstep(1.0 - 0.95 * softness, 1.0, np.abs(b) / np.maximum(wh, 1e-5))
            along = smoothstep(1.0, 0.8, np.abs(t)) * (0.75 - 0.25 * np.clip(t, -1, 1))
            f1 = 6.28 / (0.0045 * scale)
            ph = _u(h, 14) * 6.28
            stri = 0.5 + 0.5 * np.sin(b * f1 + ph + 2.0 * np.sin(s * 40.0 + ph * 3))
            stri = stri * (0.5 + 0.5 * np.sin(b * f1 * 0.37 + _u(h, 15) * 6.28))
            val = lat * along * (0.8 + 0.2 * stri) * (0.55 + 0.45 * _u(h, 10))
            val *= smoothstep(reach, 0.7 * reach, np.sqrt(dx * dx + dy * dy + dz * dz))
            acc[idx] = 1.0 - (1.0 - acc[idx]) * (1.0 - 0.9 * val)
        return acc
    out = ctx.map(fn, n, e1, e2)
    cloud = ctx.map(lambda p: fbm(p, 1.0 / (0.05 * scale), 3, seed + 21))
    return ctx.image(out * (0.35 + 1.1 * smoothstep(0.3, 0.7, cloud)))


# ---------------------------------------------------------------- cracks
def _crack_net(p, n, cell, seed, dens, half_w, texel, strength):
    v = voronoi3(p, cell, seed)
    cos_t = np.abs((v["wall_dir"] * n).sum(-1))
    sin_t = np.sqrt(np.clip(1.0 - cos_t * cos_t, 0.0, 1.0))
    wid = v["wall_id"]
    exist = _u(wid, 1) < dens
    gn = fbm(p, 1.0 / (0.6 * cell), 2, seed + 3)
    thr = 0.3 + 0.12 * _u(wid, 2)
    taper = smoothstep(thr, thr + 0.2, gn)
    wig = (fbm(p, 1.0 / (0.4 * cell), 2, seed + 4) - 0.5) * 0.16 * cell + \
        (noise3(p * _F32(1.0 / (0.07 * cell)), seed + 5) - 0.5) * 0.03 * cell
    sd = v["side"] * v["edge"] / np.maximum(sin_t, 0.3) + wig
    dd = np.abs(sd)
    half = np.maximum(half_w * (0.35 + 0.65 * taper), 0.75 * texel)
    aa = 0.8 * texel
    core = np.clip((half - dd) / aa + 0.5, 0.0, 1.0)
    halo = np.exp(-(dd / (4.0 * half)) ** 2) * 0.18
    on = exist * smoothstep(0.0, 0.25, taper) * smoothstep(0.1, 0.4, sin_t)
    return np.maximum(core, halo) * on * strength


@grunge("cracks", "network of thin cracks")
def cracks(meters, valid, rng, scale=1.0, density=0.7, width=0.0024, fine=0.5, **_):
    """Network of thin, wandering cracks following the edges of 3D cellular patches (~15 cm).

    density  0-1 fraction of cell walls that crack: 0.3 = few long cracks, 0.7 = default,
             0.9 = fully crazed.
    width    crack width in meters (never below ~1.5 texels).
    fine     0-1 strength of the secondary fine network (hairline branches), 0 = off.
    Output: 0 background, 1 in the crack core, faint 0.18 halo around it; cracks taper and
    stop mid-way. Cracks that graze the surface at a shallow angle are suppressed.
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    cell = 0.15 * scale

    def fn(p, n):
        out = _crack_net(p, n, cell, seed, density, 0.5 * width * scale, ctx.texel, 1.0)
        if fine > 0.0:
            out = np.maximum(out, _crack_net(p, n, cell * 0.4, seed + 99, density * 0.6,
                                             0.3 * width * scale, ctx.texel, fine))
        return out
    return ctx.image(ctx.map(fn, ctx.normals))


# ---------------------------------------------------------------- leaks
@grunge("leaks", "vertical run-off streaks along the up axis")
def leaks(meters, valid, rng, scale=1.0, density=0.55, length=0.5, width=0.022, haze=0.25, **_):
    """Run-off streaks falling along the up axis (channel 1), thinning and fading downward.

    density  0-1: 0.15 = a few drips, 0.55 = default, 0.9 = heavy weeping everywhere.
    length   longest streak in meters (0.5); lengths vary 15-100% of it.
    width    typical streak width in meters (0.022).
    haze     0-1 faint wide vertical staining between the streaks.
    Output: 0 background, up to 1 at the source of a streak, fading to ~0.5 at its end,
    which finishes in a small bulb. Streaks vanish on horizontal surfaces (tops, bottoms).
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    lmax = length * scale
    wmax = 0.5 * width * scale
    rw = 1.5 * wmax
    cell = np.array([2.0 * rw, lmax, 2.0 * rw], np.float32)
    ny = np.abs(ctx.normals[:, 1])
    prob = float(np.clip(density, 0.0, 1.0))

    def keep(ex, ey, ez):
        return (ex * ex + ez * ez < rw * rw) & (ey > 0.0) & (ey < lmax)

    def fn(p, ny_):
        acc = np.zeros(len(p), np.float32)
        for idx, dx, dy, dz, h in _features(p, cell, seed, 2, prob, keep=keep, shift=(0.5, 0.0, 0.5)):
            ln = lmax * (0.15 + 0.85 * _u(h, 5) ** 1.3)
            t = dy / ln
            ok = t < 1.0
            if not ok.any():
                continue
            idx, dx, dz, h, t = idx[ok], dx[ok], dz[ok], h[ok], t[ok]
            py = p[idx, 1]
            wh = wmax * (0.5 + 0.5 * _u(h, 9))
            w = wh * (1.0 - 0.4 * t) * (1.0 + 0.45 * smoothstep(0.8, 0.95, t))
            w = w * (1.0 + 0.18 * np.sin(py * (6.28 / (0.17 * scale)) + _u(h, 13) * 6.28))
            d = np.sqrt(dx * dx + dz * dz)
            edge = 1.0 - smoothstep(0.4 * w, w, d)
            val = edge * (1.0 - 0.4 * t) * smoothstep(1.0, 0.9, t) * (0.75 + 0.25 * _u(h, 10))
            acc[idx] = np.maximum(acc[idx], val)
        grain = noise3(p * np.array([1 / 0.006, 1 / 0.09, 1 / 0.006], np.float32), seed + 8)
        acc = acc * (0.75 + 0.25 * grain)
        if haze > 0.0:
            hz = fbm(p, np.array([1 / 0.12, 1 / 0.8, 1 / 0.12], np.float32) / scale, 3, seed + 6)
            acc = np.maximum(acc, haze * 0.7 * smoothstep(0.42, 0.7, hz))
        slope = smoothstep(0.97, 0.7, ny_)
        return acc * slope
    return ctx.image(ctx.map(fn, ny))


# ---------------------------------------------------------------- dust
@grunge("dust", "soft fine dust with clumps")
def dust(meters, valid, rng, scale=1.0, density=0.5, settle=0.4, fineness=0.5, **_):
    """Soft, fine-grained dust in clumps, with tiny motes; skewed toward low values.

    density   0-1 fraction of surface carrying dust: 0.2 = light film in patches,
              0.5 = default, 0.85 = thick coat.
    settle    0-1: 0 = dust everywhere, 1 = only on upward-facing surfaces.
    fineness  0-1 grain strength (0 = smooth haze, 1 = coarse grainy).
    Output: mostly 0.1-0.5 haze with grain, bright clumps up to 1, sparse motes.
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)

    def fn(p):
        pw = warp(p, 0.04 * scale, 1.0 / (0.15 * scale), seed + 2, 2)
        clump = fbm(pw, 1.0 / (0.14 * scale), 4, seed)
        fine = fbm(p, 1.0 / (0.008 * scale), 3, seed + 5)
        # Motes: tiny irregular specks. Thresholded noise on its own makes round discs, so
        # the lookup is warped at the speck's own scale and cut by a second noise.
        pm = warp(p, 0.0015 * scale, 1.0 / (0.003 * scale), seed + 11, 2)
        mote = fbm(pm, 1.0 / (0.002 * scale), 3, seed + 9, 0.6)
        cut = fbm(p, 1.0 / (0.0015 * scale), 2, seed + 13)
        return np.stack([clump, fine, mote, cut])
    clump, fine, mote, cut = ctx.map(fn)
    cm = _coverage(clump, density, 1.0)
    grain = 1.0 - fineness * 0.6 * (1.0 - smoothstep(0.25, 0.75, fine))
    motes = smoothstep(0.66, 0.78, mote) * smoothstep(0.35, 0.65, cut) * 0.45 * (0.3 + cm)
    up = smoothstep(0.1, 0.9, ctx.normals[:, 1])
    weight = (1.0 - settle) + settle * (0.12 + 0.88 * up)
    return ctx.image((0.1 + 0.9 * cm) * grain * weight * 0.85 + motes * weight)


# ---------------------------------------------------------------- splatter
@grunge("splatter", "splashes with droplets")
def splatter(meters, valid, rng, scale=1.0, density=0.4, size=1.0, droplets=0.6, irregular=None, **_):
    """Spiky splashes (1-3 cm cores with radial arms) surrounded by flung droplets.

    density   0-1 splash count: 0.15 = a couple, 0.4 = default, 0.8 = splattered all over.
    size      multiplier on the splash core and arm length.
    droplets  0-1 amount of satellite droplets (0 = cores only).
    irregular 0-1: arms of uneven length and torn borders instead of a star and discs (default 0,
              0.8 in the natural style).
    Output: 0 background, 0.85-1 on splashes and droplets (crisp edges).
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    s = scale
    rs = 0.09 * s * max(size, 0.3)
    cell = 2.0 * rs
    texel, aa = ctx.lattice, 0.8 * ctx.texel
    nrays = 32
    rcore, dcore = max(0.02 * s * size, 2.0 * texel), max(0.006 * s * size, 2.0 * texel)
    d_rho = max(0.008 * s, 2.5 * texel)
    prob = float(np.clip(density * 1.3, 0.0, 1.0))
    n, e1, e2 = ctx.frame("random")
    ragged = _irregular(irregular)

    def fn(p, n_, e1_, e2_):
        acc = np.zeros(len(p), np.float32)
        if ragged:  # bends the plane the splash is drawn in, in bays as large as a core and as a droplet
            bend = [ragged * (0.9 * rcore * (fbm(p, 1.0 / (0.9 * rcore), 3, seed + 61 + c, 0.6) - 0.5)
                              + 1.2 * dcore * (noise3(p / _F32(1.1 * dcore), seed + 71 + c) - 0.5)) for c in range(2)]
        for idx, dx, dy, dz, h in _features(p, cell, seed, 3, prob, reach=rs):
            dn = dx * n_[idx, 0] + dy * n_[idx, 1] + dz * n_[idx, 2]
            ok = np.abs(dn) < 0.3 * rs
            if not ok.any():
                continue
            idx, dx, dy, dz, h = idx[ok], dx[ok], dy[ok], dz[ok], h[ok]
            x1 = -(dx * e1_[idx, 0] + dy * e1_[idx, 1] + dz * e1_[idx, 2])
            x2 = -(dx * e2_[idx, 0] + dy * e2_[idx, 1] + dz * e2_[idx, 2])
            if ragged:
                x1, x2 = x1 + bend[0][idx], x2 + bend[1][idx]
            rho = np.sqrt(x1 * x1 + x2 * x2)
            rho3 = rho
            ang = np.arctan2(x2, x1)
            r0 = max(0.02 * s * size, 2.0 * texel) * (0.45 + 1.0 * _u(h, 3) ** 1.5)
            narm = 5.0 + np.floor(_u(h, 4) * 5.0)
            arms = (0.5 + 0.5 * np.cos(narm * ang + _u(h, 5) * 6.28)) ** 4
            arms = arms * (0.5 + 0.5 * np.cos(2.0 * ang + _u(h, 6) * 6.28))
            if ragged:  # each arm its own length
                number = _idx_u32(np.floor((narm * ang + _u(h, 5) * 6.28) / 6.2832 + 0.5))
                arms = arms * (1.0 - ragged + 2.0 * ragged * _u(_fmix(h ^ number), 12))
            edge_r = r0 * (1.0 + (1.0 + 1.4 * _u(h, 7)) * arms + 0.1 * np.cos(3.0 * ang + _u(h, 8) * 6.28))
            t = rho3 / edge_r
            core = 1.0 - smoothstep(0.88, 1.0, t)
            val = core * (0.85 + 0.15 * _u(h, 9))
            if droplets > 0.0:
                a2 = ang + _u(h, 10) * 6.28
                fj = (a2 / (6.2832 / nrays)) % nrays
                j = np.floor(fj)
                fm = rho / d_rho
                m = np.floor(fm)
                sj = np.where(fj - j > 0.5, 1.0, -1.0)
                sm_ = np.where(fm - m > 0.5, 1.0, -1.0)
                hk = _fmix(h ^ 0x51ED270B)
                for dj in (0.0, 1.0):
                    for dm in (0.0, 1.0):
                        jj = (j + dj * sj) % nrays
                        mm = m + dm * sm_
                        valid_m = mm >= 1.0
                        cid = _idx_u32(jj) * 0x9E3779B1 + _idx_u32(mm) * 0x85EBCA6B
                        hc = _fmix(hk ^ cid)
                        rho_c = (mm + 0.1 + 0.8 * _u(hc, 2)) * d_rho
                        ang_c = (jj + 0.1 + 0.8 * _u(hc, 3)) * (6.2832 / nrays) - _u(h, 10) * 6.28
                        fall = np.clip(1.0 - rho_c / rs, 0.0, 1.0)
                        present = (_u(hc, 1) < 1.3 * droplets * fall ** 0.8) & valid_m & (rho_c > 1.3 * r0)
                        arc = rho_c * 6.2832 / nrays
                        rd = np.minimum(0.42 * np.minimum(arc, d_rho), 0.012 * s * size * (0.3 + 0.7 * fall) * (0.3 + 0.7 * _u(hc, 4)))
                        rd = np.maximum(rd, 0.9 * texel)
                        ddx = rho * np.cos(ang) - rho_c * np.cos(ang_c)
                        ddy = rho * np.sin(ang) - rho_c * np.sin(ang_c)
                        dist = np.sqrt(ddx * ddx + ddy * ddy)
                        dv = np.clip((rd - dist) / aa + 0.5, 0.0, 1.0) * present
                        val = np.maximum(val, dv * (0.7 + 0.3 * _u(hc, 5)))
            val *= smoothstep(rs, 0.85 * rs, rho3)
            acc[idx] = np.maximum(acc[idx], val)
        return acc
    return ctx.image(ctx.map(fn, n, e1, e2))


# ---------------------------------------------------------------- creases
@grunge("creases", "folds and score lines of board, sheet and hide, as relief")
def creases(meters, valid, rng, scale=1.0, spacing=0.035, width=0.0016, length=0.16, density=0.5, stray=0.3,
            power=3.0, **_):
    """Long folds along the object's own directions: each a valley between two soft shoulders, most of
    them faint and a few deep. Signed relief around 0.5, for a layer's "detail" ("height": 0.1 to 0.2,
    "color": -0.05 for a paler fold), with "where" for the places that have them.

    spacing   meters between two folds that could be there (0.035); density: share that is (0.5).
    width     half width of the valley in meters (0.0016 for board, 0.006 for hide), never under a texel.
    length    typical length of a stretch (0.16); a fold comes and goes along its line.
    stray     0-1: 0 = parallel to the object's sides, 1 = wandering as far as the next fold.
    power     how rare the deep ones are (1 = every depth alike, 3 = mostly faint).
    "wrinkles" are the short ones that lie any which way.
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    w = float(max(width * scale, 0.9 * ctx.texel))
    gap, stretch = float(spacing * scale), float(length * scale)

    def fn(p, n):
        total = np.zeros(len(p), np.float32)
        for axis in range(3):
            # The folds of one family lie in planes across the axis: they go round the edges of a box
            # and fade where a face runs along the plane. Distances are taken along the surface.
            across = np.sqrt(np.clip(1.0 - n[:, axis] ** 2, 0.0, 1.0))
            seen = smoothstep(0.45, 0.75, across)
            if not seen.any():
                continue
            x, d = p[:, axis], gap * (1.0 + 0.27 * axis)
            first = np.floor(x / _F32(d))
            for step in (-1.0, 0.0, 1.0):
                k = first + _F32(step)
                h = _fmix((_idx_u32(k) * 0x8DA6B343) ^ np.uint32((axis + 1) * 0xD8163 & _M32) ^ np.uint32(_seedmix(seed)))
                on = np.flatnonzero((_u(h, 4) < density) & (seen > 0.0))
                if not on.size:
                    continue
                g = h[on]
                own = np.stack([_u(g, 7), _u(g, 8), _u(g, 9)], axis=1) * _F32(97.0)
                q = p[on]
                run = smoothstep(0.48, 0.64, noise3(q / _F32(stretch) + own, seed + 5))
                wander = (noise3(q / _F32(0.22 * stretch) + own, seed + 9) - 0.5) * 2.4 * w
                wander = wander + (noise3(q / _F32(1.6 * stretch) + own, seed + 13) - 0.5) * (stray * d)
                centre = (k[on] + 0.15 + 0.7 * _u(g, 1)) * _F32(d)
                off = np.abs(x[on] - centre - wander) / np.maximum(across[on], 0.3)
                total[on] += run * seen[on] * (0.12 + 0.88 * _u(g, 3) ** _F32(power)) * _fold(off, w * (0.7 + 1.3 * _u(g, 2)))
        return total
    return ctx.image(0.5 + 0.5 * np.clip(ctx.map(fn, ctx.normals), -1.0, 1.0))


def _fold(off, w):
    """Cross-section of a fold at distance `off`: a valley of half width w and two soft shoulders."""
    t = off / w
    return 0.45 * np.exp(-((t - 2.2) / 1.3) ** 2) - np.exp(-t * t)


@grunge("wrinkles", "short folds lying any which way, as relief: crushed board, worked hide")
def wrinkles(meters, valid, rng, scale=1.0, length=0.03, width=0.0014, density=0.7, direction="random", spread=40.0,
             power=1.5, **_):
    """Short bent folds with soft ends, dense where board or leather was crushed or worked. Signed
    relief around 0.5, like "creases", for a layer's "detail" with "where".

    length     of the longest in meters (0.03 for board; 0.12 with width 0.006 for the folds of hide).
    width      half width of the valley in meters, never under a texel.
    density    0-1: 0.3 = single ones, 0.7 = default, 1 = packed.
    direction  "random" or degrees around the up axis; spread: +- degrees around it.
    power      how rare the deep ones are (1 = every depth alike).
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    big, w = length * scale, float(max(width * scale, 0.9 * ctx.texel))
    reach = 0.55 * big + 3.5 * w
    prob = float(np.clip(density, 0.0, 1.0))
    n, e1, e2 = ctx.frame(direction)

    def fn(p, n_, e1_, e2_):
        total = np.zeros(len(p), np.float32)
        for idx, dx, dy, dz, h in _features(p, 2.0 * reach, seed, 6, prob, reach=reach):
            off_plane = np.abs(dx * n_[idx, 0] + dy * n_[idx, 1] + dz * n_[idx, 2])
            s, b = _stroke_xy(dx, dy, dz, e1_[idx], e2_[idx], _stroke_angle(h, direction, spread))
            half = 0.5 * big * (0.35 + 0.65 * _u(h, 8))
            own = np.stack([s / _F32(0.35 * big), _u(h, 13) * _F32(97.0), _u(h, 14) * _F32(97.0)], axis=1)
            b = b + (_u(h, 12) - 0.5) * 0.7 * s * s / half + (noise3(own, seed + 9) - 0.5) * 3.0 * w
            ends = np.clip(1.0 - (s / half) ** 2, 0.0, 1.0)
            own_width = np.maximum(np.minimum(w * (0.6 + 0.8 * _u(h, 9)), half / 5.0) * (0.6 + 0.4 * ends), 0.7 * ctx.texel)
            depth = (0.12 + 0.88 * _u(h, 10) ** _F32(power)) * ends * np.clip(1.5 - 3.0 * off_plane / reach, 0.0, 1.0)
            total[idx] += depth * _fold(np.abs(b), own_width) * smoothstep(reach, 0.8 * reach, np.sqrt(dx * dx + dy * dy + dz * dz))
        return total
    return ctx.image(0.5 + 0.5 * np.clip(ctx.map(fn, n, e1, e2), -1.0, 1.0))


@grunge("folds", "soft folds of hide or cloth over padding, as relief")
def folds(meters, valid, rng, scale=1.0, size=0.09, length=2.2, slant=0.6, puff=0.3, direction="down", **_):
    """The wide, shallow waves of a cover that is stretched over a cushion and stitched down: rounded swells side by side,
    longer than wide, leaning here and there. Signed relief around 0.5 for a layer's "detail" ("depth_mm": 3 to 6)
    whose mask keeps it near the seams; its "levels" from 0.65 up are the crests, where a hide is rubbed pale.

    size       meters from one swell to the next (0.09 on a sofa, 0.04 on a bag or a glove).
    length     times longer than wide.
    slant      0-1: how far they lean and bend away from their direction.
    puff       0-1: 0 = even waves, 1 = full swells with narrow valleys between, as in a down cushion.
    direction  "down": up and down the walls, the gathers under a seam, and free dimples on top. "around": level rolls
               round the walls, the sagging of a seat; the top stays calm.
    """
    ctx = _Ctx(meters, valid)
    seed = _seed(rng)
    gap = float(size) * float(scale)
    long = 1.0 / max(float(length), 0.1)
    shape = np.array([1.0, long, 1.0] if direction != "around" else [long, 1.0, long], np.float32) * _F32(2.0 / gap)

    def fn(p):
        lean = np.stack([noise3(p * _F32(0.25 / gap) + _F32(9.1 * k), seed + 20 + k) - _F32(0.5) for k in range(3)], axis=1) * _F32(3.0 * slant * gap)
        q = (p + lean) * shape
        wave = 1.7 * (noise3(q, seed) - 0.5) + 0.3 * (noise3(q * _F32(2.0) + _F32(3.7), seed + 1) - 0.5)
        swell = 2.0 * (np.sqrt(wave * wave + 0.09) - 0.3) - 0.5
        return 0.5 + 0.5 * ((1.0 - puff) * wave + puff * swell)
    return ctx.image(ctx.map(fn))


def generate(name: str, meters: np.ndarray, valid: np.ndarray, params: dict, normals=None,
             style: str = "classic", lattice: float | None = None, labels: np.ndarray | None = None) -> np.ndarray:
    """One grunge of the library as an image. normals: baked world normals (H, W, 3), unit length;
    style: "classic" or "natural" (see the module docstring); lattice: texel size of a 2048 map of the
    object in meters (default: this map's own), see _Ctx.lattice; labels: the UV island of every texel (weave)."""
    if name not in REGISTRY:
        raise SystemExit(f"Unknown grunge {name!r}; library has: {', '.join(sorted(REGISTRY))}")
    params = dict(params)
    rng = np.random.default_rng(int(params.pop("seed", 0)))
    fn, _ = REGISTRY[name]
    before = dict(_NOW)
    _NOW.update(natural=style == "natural", normals=normals, lattice=lattice, labels=labels)
    try:
        return np.asarray(fn(np.asarray(meters, np.float32), np.asarray(valid, bool), rng, **params), np.float32)
    finally:
        _NOW.update(before)


if __name__ == "__main__":
    import inspect
    for key, (fn, doc) in sorted(REGISTRY.items()):
        takes = [f"{p.name} {p.default}" for p in inspect.signature(fn).parameters.values()
                 if p.name not in ("meters", "valid", "rng", "scale", "grain", "_")]
        print(f"{key:12s} {doc}\n{'':13s}{', '.join(takes)}")
