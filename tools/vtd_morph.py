"""Small image morphology for the tools and the example mask scripts, in numpy (and numba when it is there).

The same names and defaults as scipy.ndimage for the few functions VTD uses, so scipy is not needed:
binary_erosion, binary_dilation, binary_opening, binary_closing, binary_fill_holes (4-neighbour cross,
`iterations`), label, find_objects, distance_transform_edt (exact), gaussian_filter, uniform_filter.
2D arrays only. steps_to is VTD's own.
"""
from __future__ import annotations

import numpy as np

try:
    from numba import njit
except ImportError:  # pragma: no cover - the numpy fallback is slower, not different
    def njit(*args, **_kwargs):
        return args[0] if args and callable(args[0]) else (lambda f: f)


def _shifted(mask: np.ndarray, fill: bool) -> list[np.ndarray]:
    padded = np.pad(mask, 1, constant_values=fill)
    return [padded[:-2, 1:-1], padded[2:, 1:-1], padded[1:-1, :-2], padded[1:-1, 2:]]


def binary_dilation(mask: np.ndarray, iterations: int = 1) -> np.ndarray:
    out = np.asarray(mask, bool)
    for _ in range(iterations):
        a, b, c, d = _shifted(out, False)
        out = out | a | b | c | d
    return out


def binary_erosion(mask: np.ndarray, iterations: int = 1) -> np.ndarray:
    out = np.asarray(mask, bool)
    for _ in range(iterations):
        a, b, c, d = _shifted(out, False)
        out = out & a & b & c & d
    return out


def binary_opening(mask: np.ndarray, iterations: int = 1) -> np.ndarray:
    return binary_dilation(binary_erosion(mask, iterations), iterations)


def binary_closing(mask: np.ndarray, iterations: int = 1) -> np.ndarray:
    return binary_erosion(binary_dilation(mask, iterations), iterations)


@njit(cache=True)
def _label(mask):
    h, w = mask.shape
    out = np.zeros((h, w), np.int32)
    parent = np.zeros(h * w // 2 + 2, np.int32)
    count = 0
    for y in range(h):
        for x in range(w):
            if not mask[y, x]:
                continue
            up = out[y - 1, x] if y else 0
            left = out[y, x - 1] if x else 0
            while parent[up] != up:
                up = parent[up]
            while parent[left] != left:
                left = parent[left]
            if up == 0 and left == 0:
                count += 1
                parent[count] = count
                out[y, x] = count
            elif up == 0 or left == 0:
                out[y, x] = max(up, left)
            else:
                low, high = min(up, left), max(up, left)
                parent[high] = low
                out[y, x] = low
    final = np.zeros(count + 1, np.int32)
    n = 0
    for i in range(1, count + 1):  # a parent is always lower than its children
        if parent[i] == i:
            n += 1
            final[i] = n
        else:
            final[i] = final[parent[i]]
    for y in range(h):
        for x in range(w):
            out[y, x] = final[out[y, x]]
    return out, n


def label(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """4-connected components, numbered from 1 in reading order."""
    out, count = _label(np.asarray(mask, np.bool_))
    return out, int(count)


def find_objects(labels: np.ndarray) -> list:
    """The bounding slices of each label (None for a missing one)."""
    count = int(labels.max()) if labels.size else 0
    ys, xs = np.nonzero(labels)
    ids = labels[ys, xs]
    lo_y, lo_x = np.full(count + 1, 1 << 30), np.full(count + 1, 1 << 30)
    hi_y, hi_x = np.full(count + 1, -1), np.full(count + 1, -1)
    np.minimum.at(lo_y, ids, ys), np.minimum.at(lo_x, ids, xs)
    np.maximum.at(hi_y, ids, ys), np.maximum.at(hi_x, ids, xs)
    return [None if hi_y[i] < 0 else (slice(int(lo_y[i]), int(hi_y[i]) + 1), slice(int(lo_x[i]), int(hi_x[i]) + 1))
            for i in range(1, count + 1)]


def binary_fill_holes(mask: np.ndarray) -> np.ndarray:
    mask = np.asarray(mask, bool)
    outside, _ = label(np.pad(~mask, 1, constant_values=True))
    return (outside != outside[0, 0])[1:-1, 1:-1]


@njit(cache=True)
def _edt_rows(f):
    """Lower envelope of parabolas along each row (Felzenszwalb and Huttenlocher)."""
    h, n = f.shape
    out = np.empty_like(f)
    near = np.empty((h, n), np.int32)
    v = np.zeros(n, np.int64)
    z = np.zeros(n + 1, np.float64)
    for y in range(h):
        k = 0
        v[0], z[0], z[1] = 0, -1e30, 1e30
        for q in range(1, n):
            s = ((f[y, q] + q * q) - (f[y, v[k]] + v[k] * v[k])) / (2.0 * (q - v[k]))
            while s <= z[k]:
                k -= 1
                s = ((f[y, q] + q * q) - (f[y, v[k]] + v[k] * v[k])) / (2.0 * (q - v[k]))
            k += 1
            v[k], z[k], z[k + 1] = q, s, 1e30
        k = 0
        for q in range(n):
            while z[k + 1] < q:
                k += 1
            out[y, q] = (q - v[k]) ** 2 + f[y, v[k]]
            near[y, q] = v[k]
    return out, near


def distance_transform_edt(mask: np.ndarray, return_distances: bool = True, return_indices: bool = False):
    """Distance of every True texel to the nearest False one (0 on False texels), and with
    return_indices the (2, h, w) row and column of that nearest False texel."""
    f = np.where(np.asarray(mask, bool), 1e12, 0.0)
    rows, near_x = _edt_rows(f)
    both, near_y = _edt_rows(np.ascontiguousarray(rows.T))
    distance = np.sqrt(np.minimum(both.T, 1e12))
    if not return_indices:
        return distance
    near_y = near_y.T
    indices = np.stack([near_y, np.take_along_axis(near_x, near_y.astype(np.int64), 0)])
    return (distance, indices) if return_distances else indices


def steps_to(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(steps, index): how many steps along rows and columns lead from each texel to the nearest True one, and that
    one's index in the flat map. Two sweeps per axis, however far it is (growing the mask texel by texel took minutes
    on a 4096 map). Where nothing is True, the steps are more than the map is wide and high."""
    h, w = mask.shape
    n = h * w
    key = np.where(mask, 0, (h + w) * n) + np.arange(n, dtype=np.int64).reshape(h, w)  # steps first, then who they lead to
    for axis, ramp in ((1, np.arange(w, dtype=np.int64)[None] * n), (0, np.arange(h, dtype=np.int64)[:, None] * n)):
        ahead = np.minimum.accumulate(key - ramp, axis) + ramp
        back = np.flip(np.minimum.accumulate(np.flip(key + ramp, axis), axis), axis) - ramp
        key = np.minimum(ahead, back)
    return key // n, key % n


def _convolve(data: np.ndarray, kernel: np.ndarray, axis: int) -> np.ndarray:
    radius = len(kernel) // 2
    pad = [(0, 0), (0, 0)]
    pad[axis] = (radius, radius)
    padded = np.pad(data, pad, mode="symmetric")
    out = np.zeros_like(data)
    for i, weight in enumerate(kernel):
        cut = [slice(None), slice(None)]
        cut[axis] = slice(i, i + data.shape[axis])
        out += weight * padded[tuple(cut)]
    return out


def gaussian_filter(data: np.ndarray, sigma: float, truncate: float = 4.0) -> np.ndarray:
    data = np.asarray(data, np.float64 if np.asarray(data).dtype == np.float64 else np.float32)
    radius = int(truncate * sigma + 0.5)
    if radius < 1:
        return data.copy()
    x = np.arange(-radius, radius + 1)
    kernel = np.exp(-0.5 * (x / sigma) ** 2)
    kernel /= kernel.sum()
    return _convolve(_convolve(data, kernel, 0), kernel, 1)


def uniform_filter(data: np.ndarray, size: int = 3) -> np.ndarray:
    """Mean over an odd size x size window."""
    data = np.asarray(data, np.float64 if np.asarray(data).dtype == np.float64 else np.float32)
    kernel = np.full(size, 1.0 / size)
    return _convolve(_convolve(data, kernel, 0), kernel, 1)
