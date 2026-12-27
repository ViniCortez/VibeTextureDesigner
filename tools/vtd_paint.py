"""EXPERIMENTAL: turns a finished set of maps into a hand-painted one, stroke by stroke.

VTD's own look is realistic and stays the default. This is a second, opt-in style: a recipe or a brief
with "style": "painted", or this tool on any finished set of maps.

  python tools/vtd_paint.py paint <textures> <maps> --out <dir> [--style painted] [--set key=value ...] [--size 2048]
  python tools/vtd_paint.py judge <textures before> <textures after> <maps>

What happens, in the order a painter works:

1. simplify   an anisotropic Kuwahara filter takes the photographic noise out and keeps the edges of the
              color areas. It never crosses a UV island and ignores the gutter.
2. light      the color is graded by the shape: lit planes warmer, sheltered ones cooler and darker.
3. strokes    big ones first, then smaller ones where the picture is still off, each with ONE color. They
              live on the surface (in meters), so they cross UV seams, follow the form, stop at a hard edge
              and shrink on thin parts.
4. edges      bevels get strokes of their own along the edge, broken, lighter; creases get dark ones.
5. the rest   gloss and relief are read from the same strokes. A stroke also holds one shading normal, so
              the light itself falls in dabs.

Needs numba (pip install numba).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_fast  # noqa: E402
import vtd_morph  # noqa: E402
from vtd_image import fbm3_values, mesh_info, read_float, resize_plain, to_8bit  # noqa: E402
from vtd_maps import find_map  # noqa: E402

if vtd_fast.AVAILABLE:
    from numba import njit
else:  # pragma: no cover - the tool says so when it is used
    def njit(*args, **_):
        return args[0] if args and callable(args[0]) else (lambda fn: fn)

STYLES = Path(__file__).resolve().parents[1] / "library" / "styles"


def log(message: str) -> None:
    print(f"[vtd_paint] {message}", file=sys.stderr)


# ---------------------------------------------------------------- color
_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])
_I1, _I2 = np.linalg.inv(_M1), np.linalg.inv(_M2)


def to_oklab(rgb: np.ndarray) -> np.ndarray:
    """sRGB 0-1 to OKLab: equal steps look equal, and a hue stays itself when it gets darker."""
    rgb = np.asarray(rgb, np.float32)
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return (np.cbrt(np.maximum(linear @ _M1.T, 0)) @ _M2.T).astype(np.float32)


def from_oklab(lab: np.ndarray) -> np.ndarray:
    linear = ((np.asarray(lab, np.float32) @ _I2.T) ** 3) @ _I1.T
    linear = np.clip(linear, 0.0, 1.0)
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055).astype(np.float32)


# ---------------------------------------------------------------- filters
@njit(cache=True, nogil=True)
def _tensor(gray, ids, out):
    h, w = gray.shape
    for y in range(h):
        for x in range(w):
            i = ids[y, x]
            if i == 0:
                continue
            c = gray[y, x]
            r = gray[y, x + 1] if x + 1 < w and ids[y, x + 1] == i else c
            l = gray[y, x - 1] if x > 0 and ids[y, x - 1] == i else c
            d = gray[y + 1, x] if y + 1 < h and ids[y + 1, x] == i else c
            u = gray[y - 1, x] if y > 0 and ids[y - 1, x] == i else c
            gx, gy = 0.5 * (r - l), 0.5 * (d - u)
            out[y, x, 0], out[y, x, 1], out[y, x, 2] = gx * gx, gx * gy, gy * gy


@njit(cache=True, nogil=True)
def _blur_axis(src, ids, radius, axis, out):
    """Box blur along one axis that never leaves the island."""
    h, w, c = src.shape
    for y in range(h):
        for x in range(w):
            i = ids[y, x]
            if i == 0:
                continue
            n = 0
            for k in range(c):
                out[y, x, k] = 0.0
            for o in range(-radius, radius + 1):
                yy, xx = (y + o, x) if axis == 0 else (y, x + o)
                if 0 <= yy < h and 0 <= xx < w and ids[yy, xx] == i:
                    for k in range(c):
                        out[y, x, k] += src[yy, xx, k]
                    n += 1
            for k in range(c):
                out[y, x, k] /= n


def island_blur(data: np.ndarray, ids: np.ndarray, radius: int, passes: int = 2) -> np.ndarray:
    data = np.ascontiguousarray(np.atleast_3d(data), np.float32)
    for _ in range(passes if radius > 0 else 0):
        for axis in (0, 1):
            out = np.zeros_like(data)
            _blur_axis(data, ids, int(radius), axis, out)
            data = out
    return data


@njit(cache=True, nogil=True, fastmath=True)
def _kuwahara(src, ids, tensor, radius, sharpness, anisotropy, y0, y1, out):
    """Generalized Kuwahara: eight soft sectors of an ellipse that lies along the local direction; the calm
    sectors win. src: h, w, channels, the first three decide."""
    h, w, c = src.shape
    sectors = 8
    mean = np.zeros((sectors, c), np.float32)
    square = np.zeros((sectors, 3), np.float32)
    weight = np.zeros(sectors, np.float32)
    reach = radius * (1.0 + anisotropy)
    hop = 2 if radius >= 6 else 1  # a large kernel looks at every other texel
    span = int(np.ceil(reach)) // hop * hop + hop
    for y in range(y0, y1):
        for x in range(w):
            i = ids[y, x]
            if i == 0:
                continue
            e, f, g = tensor[y, x, 0], tensor[y, x, 1], tensor[y, x, 2]
            root = np.sqrt((e - g) * (e - g) + 4 * f * f)
            l1, l2 = 0.5 * (e + g + root), 0.5 * (e + g - root)
            a = (l1 - l2) / (l1 + l2 + 1e-9)
            # along the edge: across the gradient
            tx, ty = f, l2 - e  # eigenvector of the small eigenvalue
            if abs(tx) + abs(ty) < 1e-12:
                tx, ty = (0.0, 1.0) if e >= g else (1.0, 0.0)
            n = np.sqrt(tx * tx + ty * ty)
            tx, ty = tx / n, ty / n
            long, short = radius * (1.0 + anisotropy * a), radius / (1.0 + anisotropy * a)
            mean[:] = 0
            square[:] = 0
            weight[:] = 0
            for dy in range(-span, span + 1, hop):
                yy = y + dy
                if yy < 0 or yy >= h:
                    continue
                for dx in range(-span, span + 1, hop):
                    xx = x + dx
                    if xx < 0 or xx >= w or ids[yy, xx] != i:
                        continue
                    p, q = (dx * tx + dy * ty) / long, (-dx * ty + dy * tx) / short
                    d = p * p + q * q
                    if d > 1.0:
                        continue
                    fall = (1.0 - 0.9 * d) ** 2
                    # the angle on a diamond: as good as arctan2 for sorting into sectors, and much faster
                    turn = q / (abs(p) + abs(q) + 1e-12)
                    at = (2.0 - turn if p < 0 else (turn if q >= 0 else 4.0 + turn)) * 0.25 * sectors
                    s0 = int(at) % sectors
                    part = at - int(at)
                    for s, share in ((s0, 1.0 - part), ((s0 + 1) % sectors, part)):
                        ww = fall * share if d > 0 else fall / sectors
                        weight[s] += ww
                        for k in range(c):
                            mean[s, k] += ww * src[yy, xx, k]
                        for k in range(3):
                            square[s, k] += ww * src[yy, xx, k] ** 2
            total = 0.0
            for k in range(c):
                out[y, x, k] = 0.0
            for s in range(sectors):
                if weight[s] <= 1e-6:
                    continue
                var = 0.0
                for k in range(3):
                    m = mean[s, k] / weight[s]
                    var += max(square[s, k] / weight[s] - m * m, 0.0)
                ww = 1.0 / (1.0 + (255.0 * np.sqrt(var)) ** sharpness)
                total += ww
                for k in range(c):
                    out[y, x, k] += ww * mean[s, k] / weight[s]
            for k in range(c):
                out[y, x, k] /= total


def kuwahara(data: np.ndarray, ids: np.ndarray, radius: float, anisotropy: float = 1.0, sharpness: float = 8.0,
             smooth: int = 4) -> np.ndarray:
    """Anisotropic Kuwahara of (h, w, c) data (c >= 3) inside the UV islands. anisotropy 0: the round one."""
    data = np.ascontiguousarray(data, np.float32)
    tensor = np.zeros(data.shape[:2] + (3,), np.float32)
    _tensor(data[..., 0], ids, tensor)
    tensor = island_blur(tensor, ids, smooth)
    out = data.copy()
    if radius >= 6:  # the kernel skips texels then, so none may stand alone
        data = island_blur(data, ids, 1, 1)
    vtd_fast.run_ranges(data.shape[0], lambda a, b: _kuwahara(data, ids, tensor, float(radius), float(sharpness),
                                                              float(anisotropy), a, b, out), 32)
    return out


# ---------------------------------------------------------------- the surface
class Surface:
    """The texels on the mesh as points: place in meters, normal, tangents, and where they are in the image."""

    def __init__(self, maps: Path, size: int):
        self.maps, self.size = maps, size
        info = mesh_info(maps)
        self.extent = np.array(info.get("bbox_size_m") or (1.0, 1.0, 1.0), np.float32)
        native = read_float(maps / "position.png", True)
        self.step = max(1, native.shape[0] // size)
        if native.shape[0] % size:
            raise SystemExit(f"--size {size}: the maps are {native.shape[0]} wide, take that or a half of it")
        pick = slice(self.step // 2, None, self.step)
        self.pick = lambda a: a[pick, pick]
        self.texel = float(info.get("meters_per_px") or self.extent.max() / size / 2) * self.step
        self.ids = self.pick(self._labels(maps, native)).astype(np.int32)
        self.on = self.ids > 0
        self.rows, self.cols = (a.astype(np.int32) for a in np.nonzero(self.on))
        place = self.pick(native)
        self.P = (place[self.on] * self.extent).astype(np.float32)
        n = self.pick(read_float(maps / "world_space_normals.png", True))[self.on] * 2 - 1
        self.N = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-6)).astype(np.float32)
        self._tangents(place * self.extent)

    @staticmethod
    def _labels(maps: Path, native) -> np.ndarray:
        covered = read_float(maps / "coverage.png", False) > 0.5 if (maps / "coverage.png").is_file() else native.sum(axis=2) > 1e-4
        if (maps / "island.png").is_file():
            rgb = np.rint(read_float(maps / "island.png", True) * 255.0).astype(np.int32)
            ids = np.maximum(rgb[..., 0] + 256 * rgb[..., 1], 1)
        else:
            ids = np.ones(covered.shape, np.int32)
        return np.where(covered, ids, 0)

    def _tangents(self, place: np.ndarray) -> None:
        def slope(axis):
            ahead, back = np.roll(place, -1, axis), np.roll(place, 1, axis)
            same_a, same_b = np.roll(self.ids, -1, axis) == self.ids, np.roll(self.ids, 1, axis) == self.ids
            return np.where(same_a[..., None], ahead, place) - np.where(same_b[..., None], back, place)
        smooth = island_blur(np.concatenate([slope(1), -slope(0)], axis=2), self.ids, 2, 1)[self.on]
        t = smooth[:, :3] - self.N * (smooth[:, :3] * self.N).sum(1, keepdims=True)
        t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-12)
        b = np.cross(self.N, t)
        flip = np.sign((b * smooth[:, 3:]).sum(1, keepdims=True))
        self.T, self.B = t.astype(np.float32), (b * np.where(flip == 0, 1, flip)).astype(np.float32)

    def read(self, path: Path | None, color: bool, default=None) -> np.ndarray:
        """An image of the set as values per texel of the mesh."""
        if path is None or not Path(path).is_file():
            shape = (len(self.P), 3) if color else (len(self.P),)
            return np.broadcast_to(np.asarray(default, np.float32), shape).copy()
        data = read_float(path, color)
        if data.shape[0] != self.size:
            data = self.pick(data) if data.shape[0] == self.size * self.step else resize_plain(data, self.size)
        return data[self.on].astype(np.float32)

    def baked(self, name: str, default: float) -> np.ndarray:
        path = self.maps / f"{name}.png"
        data = read_float(path, True)[..., 0] if path.is_file() else None
        return np.full(len(self.P), default, np.float32) if data is None else self.pick(data)[self.on].astype(np.float32)

    def image(self, values: np.ndarray) -> np.ndarray:
        out = np.zeros(self.on.shape + values.shape[1:], np.float32)
        out[self.on] = values
        return out

    def world(self, tangent: np.ndarray) -> np.ndarray:
        n = self.T * tangent[:, :1] + self.B * tangent[:, 1:2] + self.N * tangent[:, 2:3]
        return (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-6)).astype(np.float32)

    def tangent(self, world: np.ndarray) -> np.ndarray:
        n = np.stack([(world * self.T).sum(1), (world * self.B).sum(1), (world * self.N).sum(1)], axis=1)
        n[:, 2] = np.maximum(n[:, 2], 0.15)
        return (n / np.linalg.norm(n, axis=1, keepdims=True)).astype(np.float32)


class Grid:
    """Texels sorted into cubes, so that a stroke finds the ones near it."""

    def __init__(self, points: np.ndarray, cell: float):
        self.cell = float(max(cell, np.ptp(points, axis=0).max() / 400.0))
        self.low = points.min(axis=0) - 1e-6
        at = ((points - self.low) / self.cell).astype(np.int64)
        self.dims = at.max(axis=0) + 1  # from the cells themselves: a rounding apart would put the last ones outside
        key = (at[:, 0] * self.dims[1] + at[:, 1]) * self.dims[2] + at[:, 2]
        self.order = np.argsort(key, kind="stable").astype(np.int32)
        self.start = np.zeros(int(self.dims.prod()) + 1, np.int64)
        np.add.at(self.start, key + 1, 1)
        self.start = np.cumsum(self.start)


def _box(volume: np.ndarray, r: int) -> np.ndarray:
    for axis in range(3):
        if r > 0:
            pad = [(0, 0)] * volume.ndim
            pad[axis] = (r + 1, r)
            sums = np.cumsum(np.pad(volume, pad), axis=axis, dtype=np.float64)
            n = volume.shape[axis]
            volume = np.take(sums, np.arange(2 * r + 1, 2 * r + 1 + n), axis) - np.take(sums, np.arange(n), axis)
    return volume


def flow(surface: Surface, reach: float, grain: np.ndarray | None = None) -> np.ndarray:
    """The direction a brush follows at every texel: along edges and the axis of round parts, and from there
    carried into the flat faces. Read from how the normals turn: they stay across the direction the form runs in."""
    cell = max(reach / 3.0, float(surface.extent.max()) / 160.0)
    low = surface.P.min(axis=0)
    at = ((surface.P - low) / cell).astype(np.int64)
    dims = tuple(at.max(axis=0) + 1)
    key = np.ravel_multi_index(at.T, dims)
    count = int(np.prod(dims))
    outer = surface.N[:, :, None] * surface.N[:, None, :]
    volume = np.stack([np.bincount(key, outer[:, a, b], count) for a in range(3) for b in range(3)], axis=1).reshape(dims + (9,))
    turned = _box(volume, 2)
    full = np.unique(key)
    values, vectors = np.linalg.eigh(turned.reshape(-1, 9)[full].reshape(-1, 3, 3))
    trust = (values[:, 1] - values[:, 0]) / np.maximum(values[:, 2], 1e-9)
    trust = np.clip((trust - 0.10) / 0.6, 0, 1)  # a gently round body has no line of its own: its rims lead
    along = vectors[:, :, 0]
    seeds = np.zeros((count, 9))
    seeds[full] = (along[:, :, None] * along[:, None, :]).reshape(-1, 9) * trust[:, None]
    seeds = seeds.reshape(dims + (9,))
    # Beside an edge the edge leads; the middle of a face takes one direction from the whole object around it.
    # (With the middle distances in, a panel fills with nested frames.)
    total = np.zeros_like(seeds)
    for r, gain in ((1, 1.0), (3, 0.12), (24, 0.5)):
        total += gain * _box(seeds, r) / (2 * r + 1) ** 2
    field = total.reshape(-1, 9)[key].reshape(-1, 3, 3).astype(np.float32)
    longest = int(np.argmax(surface.extent))
    field[:, longest, longest] += 1e-6
    T, B = surface.T, surface.B
    onto_t, onto_b = np.einsum("nij,nj->ni", field, T), np.einsum("nij,nj->ni", field, B)
    tensor = np.stack([(onto_t * T).sum(1), (onto_t * B).sum(1), (onto_b * B).sum(1)], axis=1)
    if grain is not None:
        tensor += grain
    angle = 0.5 * np.arctan2(2 * tensor[:, 1], tensor[:, 0] - tensor[:, 2])
    return (T * np.cos(angle)[:, None] + B * np.sin(angle)[:, None]).astype(np.float32)


def grain_of(surface: Surface, light: np.ndarray, radius: int) -> np.ndarray:
    """The direction the material itself runs in (wood grain, brushing, long scratches), as a tensor in the tangent
    plane: strong only where the picture agrees with itself over `radius` texels."""
    tensor = np.zeros(surface.on.shape + (3,), np.float32)
    _tensor(surface.image(light), surface.ids, tensor)
    e, f, g = island_blur(tensor, surface.ids, radius)[surface.on].T
    f = -f  # image rows go down, the bitangent up
    size = np.sqrt((e - g) ** 2 + 4 * f * f)
    sure = size / (e + g + 1e-9)
    # across the gradient, scaled by how sure the picture is
    scale = 0.8 * np.clip((sure - 0.45) / 0.3, 0, 1) * np.clip((np.sqrt(e + g) - 0.003) / 0.006, 0, 1) / (size + 1e-12)
    half = 0.5 * (e - g) * scale
    return np.stack([-half, -f * scale, half], axis=1).astype(np.float32)


# ---------------------------------------------------------------- the brush
@njit(cache=True, nogil=True)
def _hash(i, j, seed):
    n = (i * 374761393 + j * 668265263 + seed * 1274126177) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1103515245) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


@njit(cache=True, nogil=True)
def _noise(x, y, seed):
    ix, iy = int(np.floor(x)), int(np.floor(y))
    fx, fy = x - ix, y - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a = _hash(ix, iy, seed) * (1 - fx) + _hash(ix + 1, iy, seed) * fx
    b = _hash(ix, iy + 1, seed) * (1 - fx) + _hash(ix + 1, iy + 1, seed) * fx
    return a * (1 - fy) + b * fy


@njit(cache=True, nogil=True)
def _nearest(p, n, low, cell, dims, start, order, P, N, reach):
    """The texel nearest to a point whose normal agrees with n, -1 when there is none within reach."""
    best, found = reach * reach, -1
    lo = np.empty(3, np.int64)
    hi = np.empty(3, np.int64)
    for k in range(3):
        lo[k] = max(0, int((p[k] - reach - low[k]) / cell))
        hi[k] = min(dims[k] - 1, int((p[k] + reach - low[k]) / cell))
    for cx in range(lo[0], hi[0] + 1):
        for cy in range(lo[1], hi[1] + 1):
            for cz in range(lo[2], hi[2] + 1):
                key = (cx * dims[1] + cy) * dims[2] + cz
                for s in range(start[key], start[key + 1]):
                    t = order[s]
                    d = (P[t, 0] - p[0]) ** 2 + (P[t, 1] - p[1]) ** 2 + (P[t, 2] - p[2]) ** 2
                    if d < best and N[t, 0] * n[0] + N[t, 1] * n[1] + N[t, 2] * n[2] > 0.5:
                        best, found = d, t
    return found


@njit(cache=True, nogil=True)
def _room(seed, radius, low, cell, dims, start, order, P, N, part, texel, bend):
    """Share of a disc round the seed that the same face fills: under one on thin parts and near borders."""
    skip = max(1, int(np.pi * (radius / texel) ** 2 / 400))  # 400 texels tell enough
    p, n = P[seed], N[seed]
    lo = np.empty(3, np.int64)
    hi = np.empty(3, np.int64)
    for k in range(3):
        lo[k] = max(0, int((p[k] - radius - low[k]) / cell))
        hi[k] = min(dims[k] - 1, int((p[k] + radius - low[k]) / cell))
    count = 0
    for cx in range(lo[0], hi[0] + 1):
        for cy in range(lo[1], hi[1] + 1):
            for cz in range(lo[2], hi[2] + 1):
                key = (cx * dims[1] + cy) * dims[2] + cz
                for s in range(start[key], start[key + 1], skip):
                    t = order[s]
                    if part[t] != part[seed]:
                        continue
                    d = (P[t, 0] - p[0]) ** 2 + (P[t, 1] - p[1]) ** 2 + (P[t, 2] - p[2]) ** 2
                    if d < radius * radius and N[t, 0] * n[0] + N[t, 1] * n[1] + N[t, 2] * n[2] > bend:
                        count += 1
    return count * skip * texel * texel / (np.pi * radius * radius)


@njit(cache=True, nogil=True, fastmath=True)
def _strokes(seeds, widths, lengths, turns, colors, gloss, opacity, dry, salts, gate, bend, relief, taper,
             low, cell, dims, start, order, P, N, F, S, part, target, canvas, shade, rough, height,
             key0, key1):
    """Paints strokes in order. Per texel: canvas (OKLab), shade (world normal), rough, height. Only in the cubes
    key0..key1: every thread paints all strokes on its own share of the surface, so the order holds everywhere."""
    knots = 9
    path = np.empty((knots, 3), np.float32)
    face = np.empty((knots, 3), np.float32)
    lo = np.empty(3, np.int64)
    hi = np.empty(3, np.int64)
    for i in range(len(seeds)):
        seed = seeds[i]
        w, length, salt = widths[i], lengths[i], salts[i]
        half = w * 0.5
        # The path: from the middle both ways along the flow, always back on the surface.
        mid = knots // 2
        path[mid], face[mid] = P[seed], N[seed]
        first, last = 0, knots - 1
        step = length / (knots - 1)
        turn_c, turn_s = np.cos(turns[i]), np.sin(turns[i])
        for way in (-1, 1):
            at, dx, dy, dz = seed, 0.0, 0.0, 0.0
            k = mid
            while 0 < k < knots - 1 or k == mid:
                fx, fy, fz = F[at, 0], F[at, 1], F[at, 2]
                nx, ny, nz = N[at, 0], N[at, 1], N[at, 2]
                gx = fx * turn_c + (ny * fz - nz * fy) * turn_s
                gy = fy * turn_c + (nz * fx - nx * fz) * turn_s
                gz = fz * turn_c + (nx * fy - ny * fx) * turn_s
                if k == mid:
                    gx, gy, gz = gx * way, gy * way, gz * way
                elif gx * dx + gy * dy + gz * dz < 0:
                    gx, gy, gz = -gx, -gy, -gz
                if k != mid:  # a brush turns slowly
                    gx, gy, gz = 0.5 * gx + 0.5 * dx, 0.5 * gy + 0.5 * dy, 0.5 * gz + 0.5 * dz
                g = np.sqrt(gx * gx + gy * gy + gz * gz) + 1e-9
                dx, dy, dz = gx / g, gy / g, gz / g
                nxt = np.array([path[k, 0] + step * dx, path[k, 1] + step * dy, path[k, 2] + step * dz], np.float32)
                hit = _nearest(nxt, N[at], low, cell, dims, start, order, P, N, max(step, cell * 0.6))
                k += way
                if hit < 0 or part[hit] != part[seed]:
                    path[k], face[k] = nxt, N[at]
                    if way < 0:
                        first = k
                    else:
                        last = k
                    break
                path[k], face[k] = P[hit], N[hit]
                at = hit
        for a in range(3):
            small, large = path[first, a], path[first, a]
            for k in range(first, last + 1):
                small, large = min(small, path[k, a]), max(large, path[k, a])
            lo[a] = max(0, int((small - half * 1.2 - low[a]) / cell))
            hi[a] = min(dims[a] - 1, int((large + half * 1.2 - low[a]) / cell))
        whole = (last - first) * step
        near = (half * 1.25 + 0.87 * cell + 0.5 * step) ** 2
        bristles = 7.0 + 9.0 * _hash(salt, 3, 11)
        tone, own = colors[i], target[seed]
        sn = S[seed]
        for cx in range(lo[0], hi[0] + 1):
            for cy in range(lo[1], hi[1] + 1):
                for cz in range(lo[2], hi[2] + 1):
                    key = (cx * dims[1] + cy) * dims[2] + cz
                    if key < key0 or key >= key1 or start[key] == start[key + 1]:
                        continue
                    mx, my, mz = low[0] + (cx + 0.5) * cell, low[1] + (cy + 0.5) * cell, low[2] + (cz + 0.5) * cell
                    close = False
                    for k in range(first, last + 1):
                        if (path[k, 0] - mx) ** 2 + (path[k, 1] - my) ** 2 + (path[k, 2] - mz) ** 2 < near:
                            close = True
                            break
                    if not close:
                        continue
                    for s in range(start[key], start[key + 1]):
                        t = order[s]
                        if part[t] != part[seed]:
                            continue
                        px, py, pz = P[t, 0], P[t, 1], P[t, 2]
                        best, u, v, seg = 1e30, 0.0, 0.0, first
                        for k in range(first, last):
                            ax, ay, az = path[k, 0], path[k, 1], path[k, 2]
                            bx, by, bz = path[k + 1, 0] - ax, path[k + 1, 1] - ay, path[k + 1, 2] - az
                            bb = bx * bx + by * by + bz * bz + 1e-18
                            q = ((px - ax) * bx + (py - ay) * by + (pz - az) * bz) / bb
                            free = q
                            q = min(max(q, 0.0), 1.0)
                            rx, ry, rz = px - ax - q * bx, py - ay - q * by, pz - az - q * bz
                            d = rx * rx + ry * ry + rz * rz
                            if d < best:
                                best, seg = d, k
                                if (k == first and free < 0) or (k == last - 1 and free > 1):
                                    q = free
                                u = (k - first + q) * step
                                nx, ny, nz = face[k, 0], face[k, 1], face[k, 2]
                                root = np.sqrt(bb)
                                sx, sy, sz = ny * bz - nz * by, nz * bx - nx * bz, nx * by - ny * bx
                                v = ((px - ax) * sx + (py - ay) * sy + (pz - az) * sz) / root
                        if abs(v) > half or u < -half or u > whole + half or best > 2.2 * half * half:
                            continue
                        nn = N[t, 0] * face[seg, 0] + N[t, 1] * face[seg, 1] + N[t, 2] * face[seg, 2]
                        if nn < bend:
                            continue
                        r = u / max(whole, 1e-9)  # 0..1 along
                        thin = 1.0 - taper * min(abs(2 * r - 1), 1.0) ** 2.5
                        x = v / (half * thin)  # -1..1 across
                        if abs(x) > 1:
                            continue
                        hair = _noise((x + 1) * bristles, r * 1.5, salt)
                        fine = _noise((x + 1) * bristles * 2.7, r * 3.0, salt + 7)
                        streak = 0.65 * hair + 0.35 * fine
                        # ragged start and end, bristle by bristle; the side borders are nearly straight
                        broad = _noise((x + 1) * 1.6, 0.0, salt + 13)
                        round_ = 0.30 * x * x
                        begin = half * (round_ - 0.45 + 0.35 * broad + 0.22 * hair)
                        end = whole - half * (round_ - 0.45 + 0.9 * dry[i] * broad + (0.2 + 0.5 * dry[i]) * hair)
                        a_u = min((u - begin) / (0.18 * half), (end - u) / ((0.20 + 0.5 * dry[i]) * half))
                        wobble = 0.82 + 0.18 * _noise(r * 4.0, 5.0, salt + 3)
                        a_v = (wobble - abs(x)) / 0.10
                        a = min(max(min(a_u, a_v), 0.0), 1.0)
                        if a <= 0:
                            continue
                        # the brush runs dry towards the end: bristles let go
                        lift = dry[i] * (0.25 + 0.75 * r)
                        a *= min(max((streak - lift * 0.75) / 0.12 + 1.0, 0.0), 1.0) if lift > 0 else 1.0
                        # a stroke stays in the color area it began in
                        if gate > 0:
                            c0, c1, c2 = target[t, 0] - own[0], target[t, 1] - own[1], target[t, 2] - own[2]
                            off = np.sqrt(c0 * c0 + c1 * c1 * 2 + c2 * c2 * 2)
                            a *= min(max((gate * 1.6 - off) / (gate * 0.6), 0.0), 1.0)
                        a *= opacity[i]
                        if a <= 0.003:
                            continue
                        shift = (streak - 0.5) * 0.045
                        canvas[t, 0] += a * (tone[0] + shift - canvas[t, 0])
                        canvas[t, 1] += a * (tone[1] - canvas[t, 1])
                        canvas[t, 2] += a * (tone[2] - canvas[t, 2])
                        for k in range(3):
                            shade[t, k] += a * (sn[k] - shade[t, k])
                        rough[t] += a * (gloss[i] + (0.5 - streak) * 0.10 - rough[t])
                        rim = max(0.0, 1.0 - (wobble - abs(x)) / 0.16)  # paint pushed to the side
                        height[t] = height[t] * (1 - 0.6 * a) + a * relief * (0.35 + 0.45 * streak + 0.35 * rim)


# ---------------------------------------------------------------- the painter
class Painter:
    def __init__(self, surface: Surface, style: dict, part: np.ndarray, target: np.ndarray, shading: np.ndarray,
                 rough: np.ndarray, grain: np.ndarray | None = None):
        self.s, self.style, self.part, self.target, self.shading = surface, style, part, target, shading
        self.canvas = target.copy()
        self.shade = shading.copy()
        self.rough, self.base_rough = rough.copy(), rough
        self.height = np.zeros(len(target), np.float32)
        long = float(surface.extent.max())
        self.flow = flow(surface, 0.05 * long, grain)
        self.near = flow(surface, 0.015 * long, grain)  # what thin strokes follow: the edge itself, not the form around it
        self.rng = np.random.default_rng(int(style.get("seed", 0)) + 101)
        self.lean = fbm3_values(surface.P / long, 4.0, octaves=1, seed=int(style.get("seed", 0)) + 77) * 2 - 1

    def seeds(self, spacing: float, chance: np.ndarray | None = None) -> np.ndarray:
        """Texels spread over the surface about `spacing` meters apart, thinned by chance (0-1 per texel)."""
        jitter = self.rng.random(3) * spacing
        cube = ((self.s.P + jitter) / spacing).astype(np.int64)
        turned = np.argmax(np.abs(self.s.N), axis=1) * 2 + (np.take_along_axis(self.s.N, np.argmax(np.abs(self.s.N), axis=1)[:, None], 1)[:, 0] > 0)
        key = ((cube[:, 0] * 4099 + cube[:, 1]) * 4099 + cube[:, 2]) * 6 + turned
        order = self.rng.permutation(len(key))
        if chance is not None:
            order = order[chance[order] > 0]
        _, first = np.unique(key[order], return_index=True)
        picked = order[first]
        if chance is not None:
            picked = picked[self.rng.random(len(picked)) < chance[picked]]
        return self.rng.permutation(picked).astype(np.int32)

    def layer(self, name: str, width: float, spacing: float, aspect: float, opacity: float, dry: float, gate: float,
              sway: float, relief: float, chance=None, tint=None, bend: float = 0.72, fit: bool = True,
              jitter: float = 1.0, cross: float = 0.0, gloss_shift: float = 0.0,
              taper: float = 0.0, close: bool = False) -> int:
        """One pass over the object with one brush. width and spacing in meters."""
        width, spacing = width * float(self.style["stroke"]), spacing * float(self.style["stroke"])
        s, rng = self.s, self.rng
        seeds = self.seeds(spacing, chance)
        if not len(seeds):
            return 0
        grid = Grid(s.P, max(width * 0.35, 3 * s.texel))
        args = (grid.low.astype(np.float32), grid.cell, grid.dims, grid.start, grid.order)
        widths = width * rng.uniform(0.7, 1.25, len(seeds)).astype(np.float32)
        if fit:
            least = 5.0 * s.texel
            for i, seed in enumerate(seeds):
                for _ in range(5):
                    if widths[i] <= least or _room(seed, widths[i] * 0.75, *args, s.P, s.N, self.part, s.texel, 0.8) > 0.62:
                        break
                    widths[i] *= 0.68
                widths[i] = max(widths[i], least)
        lengths = widths * aspect * rng.uniform(0.6, 1.35, len(seeds))
        turns = rng.normal(0.0, sway, len(seeds))
        if not close:  # neighbours lean the same way, zone by zone
            turns += 1.6 * sway * self.lean[seeds]
        turns += np.where(rng.random(len(seeds)) < cross, np.pi / 2, 0.0)
        colors = self.target[seeds].copy() if tint is None else tint[seeds].copy()
        loose = float(self.style["color_play"]) * jitter
        colors[:, 0] += rng.normal(0, 0.020 * loose, len(seeds))
        spin = rng.normal(0, 0.05 * loose, len(seeds))
        c, z = np.cos(spin), np.sin(spin)
        a, b = colors[:, 1] * c - colors[:, 2] * z, colors[:, 1] * z + colors[:, 2] * c
        # warm and cool neighbours, a painter's grey is never grey
        warm = rng.normal(0, 0.004 * loose, len(seeds))
        colors[:, 1], colors[:, 2] = a + 0.5 * warm, b + warm
        gloss = self.base_rough[seeds] - (colors[:, 0] - self.target[seeds][:, 0]) * float(self.style["gloss_from_color"])
        gloss = np.clip(gloss + gloss_shift + rng.normal(0, 0.04, len(seeds)), 0.12, 0.95)
        n = len(seeds)
        salts = rng.integers(0, 1 << 20, n)
        given = [v.astype(np.float32) for v in (widths, lengths, turns, colors, gloss, opacity * rng.uniform(0.75, 1.0, n),
                                                dry * rng.uniform(0.4, 1.0, n))]
        shares = np.searchsorted(grid.start, np.linspace(0, len(s.P), vtd_fast.THREADS * 2 + 1))
        shares[0], shares[-1] = 0, len(grid.start) - 1

        def job(k):
            _strokes(seeds, *given, salts, float(gate), float(bend), float(relief), float(taper), *args, s.P, s.N,
                     self.near if close else self.flow, self.shading, self.part, self.target, self.canvas, self.shade,
                     self.rough, self.height, int(shares[k]), int(shares[k + 1]))
        vtd_fast.run_all([lambda k=k: job(k) for k in range(len(shares) - 1) if shares[k] < shares[k + 1]])
        log(f"{name}: {n} strokes, {np.median(widths) * 1000:.1f} mm wide")
        return n


def load_style(spec) -> dict:
    """"painted", {"name": "painted", ...changes} or a file, as one dict with every key."""
    spec = {"name": spec} if isinstance(spec, str) else dict(spec)
    name = str(spec.pop("name", "painted"))
    path = STYLES / f"{name}.json"
    if not path.is_file():
        raise SystemExit(f"no style {name!r}: {', '.join(sorted(p.stem for p in STYLES.glob('*.json')))}")
    style = json.loads(path.read_text(encoding="utf-8"))
    for key, value in spec.items():
        if key not in style:
            raise SystemExit(f"style {name}: no key {key!r} ({', '.join(k for k in style if k not in ('name', 'about', 'status'))})")
        if isinstance(style[key], dict):
            wrong = [k for k in (value if isinstance(value, dict) else {"?": 0}) if k not in style[key]]
            if wrong:
                raise SystemExit(f"style {name}: {key} is an object, no key {wrong[0]!r} in it ({', '.join(style[key]) or 'this style has none'})")
            value = {**style[key], **value}
        style[key] = value
    return style


def judge(before: dict, after: dict, folder: Path) -> dict:
    """Three numbers that tell a painting from a photo and from a blurred photo. [before, after] each.

    calm   share of the surface with hardly any change from texel to texel: flat patches of color. Up: painted.
    crisp  share with a hard step: stroke and color borders. A blur or a filter loses nearly all of them, a painting keeps most.
    moved  mean color distance (OKLab x 100) of the large areas from the original's: under 12 it is still that object."""
    size = after["basecolor"].shape[0]
    s = Surface(folder, size)
    out, wide = {}, []
    for maps in (before, after):
        lab = to_oklab(maps["basecolor"])
        light = lab[..., 0]
        step = np.zeros(light.shape, np.float32)
        for axis in (0, 1):
            step = np.maximum(step, np.where(np.roll(s.ids, 1, axis) == s.ids, np.abs(light - np.roll(light, 1, axis)), 0))
        step = step[s.on]
        out.setdefault("calm", []).append(round(float((step < 0.006).mean()), 3))
        out.setdefault("crisp", []).append(round(float((step > 0.035).mean()), 4))
        wide.append(island_blur(lab, s.ids, max(2, size // 40), 2)[s.on])
    out["moved"] = round(100 * float(np.linalg.norm(wide[1] - wide[0], axis=1).mean()), 1)
    return out


def grade(surface: Surface, lab: np.ndarray, metal: np.ndarray, style: dict, fields: dict) -> np.ndarray:
    """The painter's light and color: no new marks, only where each area sits between warm light and cool shadow.

    Paint gets a soft light from the key's side; metal gets what a painter gives metal: a sharp warm light, a
    dark band beside it and a cool light from behind."""
    out = lab.copy()
    middle = float(np.median(lab[:, 0]))
    out[:, 0] = middle + (lab[:, 0] - middle) * float(style["contrast"]) + float(style["lift"])
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    # a dull color gains the most, one that is strong already keeps its place
    out[:, 1:] *= (1 + (float(style["saturation"]) - 1) * np.clip(1.6 - chroma / 0.10, 0, 1.2))[:, None]
    # hue and value drift from zone to zone, a controlled palette and no confetti
    play = float(style["color_play"])
    drift = [fbm3_values(surface.P / surface.extent.max(), 5.0, octaves=2, seed=int(style["seed"]) + 31 + k) * 2 - 1 for k in range(2)]
    out[:, 0] += 0.035 * play * drift[0]
    spin = 0.22 * play * drift[1] * np.minimum(1, 0.06 / np.maximum(chroma, 1e-3))
    c, z = np.cos(spin), np.sin(spin)
    out[:, 1], out[:, 2] = out[:, 1] * c - out[:, 2] * z, out[:, 1] * z + out[:, 2] * c

    key = np.array(style["key"], np.float32)
    key /= np.linalg.norm(key)
    back = np.array([-key[0], 0.15, -key[2]], np.float32)
    back /= max(float(np.linalg.norm(back)), 1e-6)
    facing, behind = surface.N @ key, surface.N @ back
    height = surface.P[:, 1] / max(float(surface.extent[1]), 1e-9)
    open_ = 1 - fields["shelter"]
    soft = np.clip(0.75 * facing + 0.25 * (height * 2 - 1), -1, 1)
    sharp = np.exp((facing - 1) / 0.10)
    band = np.exp(-((facing - 0.35) / 0.28) ** 2)
    rim = np.exp((behind - 1) / 0.16)
    amount = float(style["light"])
    lit = amount * open_ * ((1 - metal) * np.maximum(soft, 0) + metal * (1.25 * sharp + 0.35 * np.maximum(soft, 0)))
    dark = amount * ((1 - metal) * 0.8 * np.maximum(-soft, 0) + metal * (0.45 * band * (1 - sharp) + 0.6 * np.maximum(-soft, 0)))
    dark = np.clip(dark * (1 - 0.8 * rim * open_) + fields["shelter"] * float(style["shadow"]), 0, 1)
    cool = amount * rim * open_ * (0.35 + 0.65 * metal)
    before = out[:, 0].copy()
    out[:, 0] = out[:, 0] * (1 - 0.48 * dark) + (0.10 + 0.12 * metal) * lit + 0.08 * cool
    # a lighter tone keeps its color: chroma goes with the value
    out[:, 1:] *= np.clip(out[:, 0] / np.maximum(before, 0.05), 0.6, 1.35)[:, None]
    for k in (0, 1):
        out[:, 1 + k] += float(style["warm"][k]) * lit + float(style["cool"][k]) * np.maximum(dark, cool)
    low = float(style["darkest"])  # no black holes: the darkest tone still has a color
    if low > 0:
        out[:, 0] = np.where(out[:, 0] < 2 * low, low + np.maximum(out[:, 0], 0) ** 2 / (4 * low), out[:, 0])
    out[:, 0] = np.clip(out[:, 0], 0, 0.97)
    return out


def paint(maps: dict, folder: Path, style: dict) -> dict:
    """maps: basecolor, roughness, metallic, normal (-1..1, OpenGL), height?, ao? as (h, w[, 3]) floats.
    folder: the baked maps. Returns the same set, painted."""
    if not vtd_fast.AVAILABLE:
        raise SystemExit("the painted style needs numba: pip install numba")
    size = maps["basecolor"].shape[0]
    s = Surface(folder, size)
    long = float(s.extent.max())
    on = s.on
    curvature = s.baked("curvature", 0.5)
    near, far = s.baked("ambient_occlusion", 1.0), s.baked("ambient_occlusion_far", 1.0)
    shelter = 1 - (1 - np.clip((0.9 - near) / 0.7, 0, 1)) * (1 - 0.7 * np.clip((0.7 - far) / 0.7, 0, 1))
    fields = {"shelter": shelter.astype(np.float32)}
    ids = np.rint(s.baked("material_id", 0.0) * 255).astype(np.int32)

    lab = to_oklab(maps["basecolor"])
    stack = np.concatenate([lab, maps["roughness"][..., None], maps["metallic"][..., None], maps["normal"]], axis=2)
    radius = float(np.clip(float(style["simplify"]) * long / s.texel, 2, 14))
    calm = kuwahara(stack, s.ids, radius, smooth=max(2, int(radius / 2)))[on]
    calm = kuwahara(s.image(calm), s.ids, radius * 0.6, smooth=max(2, int(radius / 2)))[on]
    target = grade(s, calm[:, :3], np.clip(calm[:, 4], 0, 1), style, fields)
    # What the small brush paints: the marks between the two filters (grain, stains, scratches), pushed a little.
    fine = kuwahara(stack, s.ids, max(1.5, radius * 0.3), smooth=2)[on]
    marks = (fine[:, :3] - calm[:, :3]) * float(style["marks"])
    marks *= np.minimum(1, 0.16 / np.maximum(np.linalg.norm(marks, axis=1, keepdims=True), 1e-6))
    detail = calm[:, 5:8]
    shading = s.world(detail / np.maximum(np.linalg.norm(detail, axis=1, keepdims=True), 1e-6))

    p = Painter(s, style, ids, target, shading, calm[:, 3], grain_of(s, fine[:, 0], int(np.clip(2.5 * radius, 6, 32))))
    for brush in style["brushes"]:
        brush = dict(brush)
        where = brush.pop("where", None)
        chance = None
        if where:
            p.target = np.clip(target + marks, [0.05, -1, -1], [0.97, 1, 1]).astype(np.float32)
            off = np.linalg.norm((p.canvas - p.target) * np.array([1, 1.4, 1.4], np.float32), axis=1)
            chance = np.clip((off - float(brush.get("error", 0.035))) / 0.05, 0, 1)
        p.layer(brush["name"], brush["width"] * long, brush["spacing"] * long, brush["aspect"], brush["opacity"], brush["dry"],
                brush["gate"], brush["sway"], 1.0, chance=chance, cross=brush.get("cross", 0.0), close=bool(where), taper=brush.get("taper", 0.0))
    keep = float(style["keep"])
    if keep > 0:  # lettering and other small sharp things that no brush got right are painted in with care
        off = np.linalg.norm(p.target - p.canvas, axis=1)
        share = island_blur(s.image(np.clip((off - 0.10) / 0.08, 0, 1)), s.ids, 1, 1)[..., 0][s.on] * keep
        p.canvas += (p.target - p.canvas) * share[:, None]
        p.rough += (fine[:, 3] - p.rough) * share
    lines(p, style, curvature, long)
    return finish(maps, s, p, style, calm, fine[:, 5:8])


def lines(p: Painter, style: dict, curvature: np.ndarray, long: float) -> None:
    """Creases, then bevels: strokes that run along them, some long, some left out."""
    s = p.s
    gaps = fbm3_values(s.P / long, 9.0, octaves=2, seed=int(style.get("seed", 0)) + 5)
    for key, sign in (("creases", -1.0), ("edges", 1.0)):
        spec = style[key]
        amount = float(spec["amount"])
        if amount <= 0:
            continue
        # an edge is a line: bent more than what lies around it, which a round shoulder is not
        around = island_blur(s.image(curvature), s.ids, max(2, round(1.2 * float(spec["width"]) * long / s.texel)))[..., 0][s.on]
        curvature_here = 0.5 + (curvature - 0.5) * np.clip(sign * (curvature - around) / 0.05, 0, 1)
        strength = np.clip((sign * (curvature_here - 0.5) - float(spec["from"])) / 0.12, 0, 1)
        chance = strength * np.clip((gaps - (1 - amount) * 0.8) / 0.2, 0, 1)
        tint = p.canvas.copy() if key == "edges" else p.target.copy()
        # where everything is an edge (filigree, chains, threads) a light on each of them would only make it pale
        crowd = island_blur(s.image(strength), s.ids, max(2, round(3 * float(spec["width"]) * long / s.texel)))[..., 0][s.on]
        crowd = 1 - 0.75 * np.clip((crowd - 0.25) / 0.35, 0, 1)
        chance = chance * (0.4 + 0.6 * crowd)
        if key == "edges":
            top = 0.65 + 0.35 * np.clip(s.N[:, 1] + 0.3, 0, 1)
            tone = tint[:, 0].copy()
            tint[:, 0] = np.clip(tone + float(spec["lighter"]) * top * crowd, 0, 0.97)
            tint[:, 1:] = tint[:, 1:] * np.clip(tint[:, :1] / np.maximum(tone[:, None], 0.05), 1, 1.3) + 0.35 * np.array(style["warm"], np.float32)
        else:
            tint[:, 0] = np.clip(tint[:, 0] - float(spec["darker"]), 0.06, 1)
            tint[:, 1:] += 0.6 * np.array(style["cool"], np.float32)
        p.layer(key, spec["width"] * long, spec["spacing"] * long, spec["aspect"], spec["opacity"], spec["dry"], spec["gate"], 0.08, 1.0,
                chance=chance, tint=tint, bend=0.35, fit=False, jitter=0.7, taper=0.5, close=True, gloss_shift=-0.06 if key == "edges" else 0.05)


def finish(maps: dict, s: Surface, p: Painter, style: dict, calm: np.ndarray, own: np.ndarray) -> dict:
    amount = float(style["normal_from_strokes"])
    world = s.N * (1 - amount) + p.shade * amount
    tangent = s.tangent(world / np.maximum(np.linalg.norm(world, axis=1, keepdims=True), 1e-6))
    own = own.copy()
    own[:, :2] *= float(style["detail_normal"])
    slope = own[:, :2] / np.maximum(own[:, 2:], 0.2) + tangent[:, :2] / np.maximum(tangent[:, 2:], 0.2)
    # the paint itself: ridges of the bristles, about 0.15 texels high for each texel of relief 1
    h = island_blur(s.image(p.height), s.ids, 1, 1)[..., 0]
    gx = np.where(np.roll(s.ids, -1, 1) == np.roll(s.ids, 1, 1), np.roll(h, -1, 1) - np.roll(h, 1, 1), 0)[s.on]
    gy = np.where(np.roll(s.ids, -1, 0) == np.roll(s.ids, 1, 0), np.roll(h, 1, 0) - np.roll(h, -1, 0), 0)[s.on]
    slope -= np.clip(np.stack([gx, gy], axis=1) * 0.55 * float(style["relief"]), -0.6, 0.6)
    normal = np.concatenate([slope, np.ones((len(slope), 1), np.float32)], axis=1)
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    metal = np.clip(calm[:, 4], 0, 1) * float(style["metal"])
    out = {"basecolor": from_oklab(p.canvas), "roughness": np.clip(p.rough, 0.1, 1.0), "metallic": metal, "normal": normal.astype(np.float32),
           "height": np.clip(0.5 + 0.1 * (p.height - 0.5), 0, 1)}
    result = dict(maps)
    # Off the mesh: the nearest texel on it, all the way, or mipmaps mix black into the seams.
    rows, cols = vtd_morph.distance_transform_edt(~s.on, return_distances=False, return_indices=True)
    for name, values in out.items():
        result[name] = s.image(values.astype(np.float32))[rows, cols]
    return result


# ---------------------------------------------------------------- command line
def read_set(folder: Path, size: int) -> dict:
    def get(name, color, default):
        path = find_map(folder, name)
        if path is None:
            return np.full((size, size) + ((3,) if color else ()), default, np.float32)
        data = read_float(path, color)
        if data.shape[0] != size:
            data = resize_plain(data, size)
        return data.astype(np.float32)
    normal = get("normal", True, 0.5) * 2 - 1
    if find_map(folder, "normal") is None:
        normal[...] = (0, 0, 1)
    return {"basecolor": get("basecolor", True, 0.5), "roughness": get("roughness", False, 0.5), "metallic": get("metallic", False, 0.0),
            "normal": normal, "height": np.full((size, size), 0.5, np.float32)}


def main() -> None:
    parser = argparse.ArgumentParser(description="EXPERIMENTAL: repaint a finished set of maps in a hand-painted style")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("paint", help="repaint a finished set: vtd's own or an asset's original")
    p.add_argument("textures", type=Path)
    p.add_argument("maps", type=Path, help="the baked maps of the mesh (bake_mesh_maps.py)")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--style", default="painted", help="a file of library/styles: painted, kuwahara")
    p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="change a key of the style, e.g. stroke=1.3 or edges.amount=0.4")
    p.add_argument("--size", type=int, default=0, help="size of the maps (default: the textures' own, at most the bake's)")
    p = sub.add_parser("judge", help="calm, crisp and moved of a painted set beside the one it was painted from")
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("maps", type=Path)
    args = parser.parse_args()
    from PIL import Image
    baked = Image.open(args.maps / "position.png").width

    def width(folder: Path) -> int:
        path = find_map(folder, "basecolor")
        if path is None:
            raise SystemExit(f"no base color map in {folder}")
        return Image.open(path).width
    if args.cmd == "judge":
        size = min(baked, width(args.after))
        print(json.dumps(judge(read_set(args.before, size), read_set(args.after, size), args.maps)))
        return
    spec: dict = {"name": args.style}
    for item in args.set:
        key, _, value = item.partition("=")
        head, _, tail = key.partition(".")
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            raise SystemExit(f"--set {item}: the value is a number, true, false or JSON") from None
        if tail:
            spec.setdefault(head, {})[tail] = value
        else:
            spec[head] = value
    style = load_style(spec)
    import layer_composite
    size = args.size or min(baked, width(args.textures))
    before = read_set(args.textures, size)
    after = paint(before, args.maps, style)
    args.out.mkdir(parents=True, exist_ok=True)
    layer_composite.save_maps(after, args.out)
    print(json.dumps({"out": str(args.out), "size": size, "style": style["name"], "status": style["status"], **judge(before, after, args.maps)}))


if __name__ == "__main__":
    main()
