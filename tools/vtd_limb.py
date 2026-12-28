"""The straight form of a crooked limb: a trunk, a branch, a root, a horn, a cable, a hose.

Bark cracks, wood fibers and runs follow the limb round every bend, and no axis of the world, no UV island and no
single direction per part does. This finds the way along the limb at every point from the form alone, and lays the
limb out straight: x is the way along it (meters), y and z the place in its cross section. Any 3D pattern drawn in
that space with its grain along x bends with the limb, has no seam and is not stretched.

  way     the direction round which the normals turn: on a cylinder no normal points along the axis. Taken over a ball
          about as large as the limb is thick
  along   the distance along the limb: the field whose slope is `way`
  center  the middle of the surface round a point, and from there out as far as the limb is thick
"""

from __future__ import annotations

import numpy as np

MOST = 96  # voxels along the longest side


def thickness(places: np.ndarray, normals: np.ndarray, area: np.ndarray) -> float:
    """The radius of a rod with the same volume and surface, meters (two thirds of it when the mesh has no ends)."""
    middle = (places * area[:, None]).sum(0) / area.sum()
    volume = abs(float((((places - middle) * normals).sum(1) * area).sum())) / 3.0
    return 2.0 * volume / float(area.sum())


def _blur(grid: np.ndarray, sigma: float) -> np.ndarray:
    """A Gaussian over three axes; nothing outside the grid."""
    reach = max(1, int(3.0 * sigma + 0.5))
    kernel = np.exp(-0.5 * (np.arange(-reach, reach + 1) / sigma) ** 2)
    for axis in range(3):
        grid = np.apply_along_axis(np.convolve, axis, grid, kernel / kernel.sum(), "full")
        grid = np.take(grid, np.arange(reach, grid.shape[axis] - reach), axis)
    return grid


def _spread(cell: np.ndarray, shape: tuple, values: np.ndarray, sigma: float) -> np.ndarray:
    grid = np.bincount(cell, values, minlength=int(np.prod(shape))).reshape(shape)
    return _blur(grid, sigma)


def _sample(grid: np.ndarray, at: np.ndarray) -> np.ndarray:
    """Trilinear, `at` in voxels (N, 3)."""
    top = np.array(grid.shape[:3]) - 2
    base = np.clip(np.floor(at).astype(np.int64), 0, top)
    f = np.clip(at - base, 0.0, 1.0).astype(np.float32)
    out = 0.0
    for corner in np.ndindex(2, 2, 2):
        w = np.prod([f[:, k] if c else 1.0 - f[:, k] for k, c in enumerate(corner)], axis=0)
        value = grid[tuple((base + corner).T)]
        out = out + (value * w[:, None] if value.ndim > 1 else value * w)
    return out


def _one_way(way: np.ndarray, pairs: list, strength: np.ndarray) -> np.ndarray:
    """The same end first everywhere: signs carried from neighbour to neighbour, the clearest voxels first."""
    count = len(way)
    a, b = np.concatenate([p[0] for p in pairs]), np.concatenate([p[1] for p in pairs])
    a, b = np.concatenate([a, b]), np.concatenate([b, a])
    order = np.argsort(a, kind="stable")
    a, b = a[order], b[order]
    start = np.searchsorted(a, np.arange(count + 1))
    sign = np.zeros(count)
    for seed in np.argsort(-strength):
        if sign[seed]:
            continue
        sign[seed] = np.sign(way[seed][np.argmax(np.abs(way[seed]))]) or 1.0
        front = np.array([seed])
        while len(front):
            steps = np.concatenate([np.arange(start[i], start[i + 1]) for i in front])
            source, other = a[steps], b[steps]
            fresh = sign[other] == 0
            source, other = source[fresh], other[fresh]
            if not len(other):
                break
            agree = (way[source] * way[other]).sum(1) * sign[source]
            total = np.bincount(other, agree, minlength=count)
            front = np.unique(other)
            sign[front] = np.where(total[front] >= 0, 1.0, -1.0)
    return way * sign[:, None]


def straighten(places: np.ndarray, normals: np.ndarray, area: np.ndarray | None = None, radius: float | None = None) -> dict:
    """The limb laid out straight, for every place (N, 3 in meters, with its normal): "places" (x along the limb), "normals" and "way"
    (the direction along it, in the world), and "radius", half its usual thickness."""
    places, normals = np.asarray(places, np.float64), np.asarray(normals, np.float64)
    area = np.ones(len(places)) if area is None else np.asarray(area, np.float64)
    some = slice(None, None, max(1, len(places) // 400000))
    p, n, w = places[some], normals[some], area[some]
    radius = float(radius or thickness(p, n, w))
    low, high = places.min(0), places.max(0)
    if radius < 0.01 * float(np.linalg.norm(high - low)) and float(np.linalg.norm((n * w[:, None]).sum(0) / w.sum())) > 0.8:
        return _sheet(places, normals, n, w)
    radius = max(radius, 0.01 * float((high - low).max()))
    step = max(radius / 2.5, float((high - low).max()) / MOST)
    pad = 3
    shape = tuple(int(v) for v in np.ceil((high - low) / step) + 2 * pad + 1)
    at = (p - low) / step + pad
    cell = np.ravel_multi_index(tuple(np.round(at).astype(np.int64).T), shape)
    sigma = max(1.1 * radius / step, 1.0)
    weight = _spread(cell, shape, w, sigma)
    keep = np.maximum(weight, 1e-12)
    turn = np.empty(shape + (3, 3))
    for i, j in ((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2)):
        turn[..., i, j] = turn[..., j, i] = _spread(cell, shape, w * n[:, i] * n[:, j], sigma) / keep
    center = np.stack([_spread(cell, shape, w * p[:, k], sigma) / keep for k in range(3)], -1)
    solid = _blur(np.bincount(cell, minlength=int(np.prod(shape))).reshape(shape).astype(np.float32), 0.8) > 1e-4
    where = np.argwhere(solid)
    number = np.full(shape, -1, np.int64)
    number[solid] = np.arange(len(where))
    values, vectors = np.linalg.eigh(turn[solid])
    way, clear = vectors[:, :, 0], values[:, 1] - values[:, 0]
    pairs = []
    for ahead in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, -1, 0), (1, 0, 1), (1, 0, -1), (0, 1, 1), (0, 1, -1)):
        other = where + ahead
        fits = ((other >= 0) & (other < shape)).all(1)
        mate = np.full(len(where), -1)
        mate[fits] = number[tuple(other[fits].T)]
        good = mate >= 0
        pairs.append((np.flatnonzero(good), mate[good]))
    way = _one_way(way, pairs, clear)
    # The clear places tell the others: a broken end or a fork has no direction of its own.
    smooth = np.zeros(shape + (3,), np.float32)
    trust = np.zeros(shape, np.float32)
    smooth[solid], trust[solid] = way * clear[:, None], clear
    smooth = np.stack([_blur(smooth[..., k], sigma) for k in range(3)], -1)
    way = smooth[solid]
    way = way / np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-9)

    # along: least squares over the links between voxels, by conjugate gradients
    a, b = np.concatenate([q[0] for q in pairs]), np.concatenate([q[1] for q in pairs])
    rise = (0.5 * (way[a] + way[b]) * (where[b] - where[a])).sum(1) * step
    count = len(where)
    push = lambda e: np.bincount(b, e, minlength=count) - np.bincount(a, e, minlength=count)  # noqa: E731
    along = (where * way.mean(0)).sum(1) * step
    rest = push(rise) - push(along[b] - along[a])
    move, size = rest.copy(), float(rest @ rest)
    for _ in range(600):
        if size < 1e-12 * count:
            break
        pull = push(move[b] - move[a])
        gain = size / max(float(move @ pull), 1e-30)
        along, rest = along + gain * move, rest - gain * pull
        new = float(rest @ rest)
        move, size = rest + (new / size) * move, new

    def filled(values):
        """On the voxels next to the solid ones too, for the trilinear lookup."""
        grid = np.zeros(shape + values.shape[1:], np.float64)
        grid[solid] = values
        have = solid.copy()
        for _ in range(3):
            total, near = np.zeros_like(grid), np.zeros(shape)
            for axis in range(3):
                for turn_by in (1, -1):
                    ok = np.roll(have, turn_by, axis)
                    total += np.roll(grid, turn_by, axis) * (ok[..., None] if grid.ndim > 3 else ok)
                    near += ok
            new = ~have & (near > 0)
            grid[new] = total[new] / (near[new][:, None] if grid.ndim > 3 else near[new])
            have |= new
        return grid

    at = (places - low) / step + pad
    ways = _sample(filled(way), at)
    ways = ways / np.maximum(np.linalg.norm(ways, axis=1, keepdims=True), 1e-9)
    middle = _sample(filled(center[solid]), at)
    run = _sample(filled(along[:, None]), at)[:, 0]
    out = places - middle
    out = out - (out * ways).sum(1, keepdims=True) * ways
    # A mean of the places near one is drawn to its own side of the limb, so the way out from it is too short, and a pattern read there
    # comes out too long round the limb. By how much: a step round the limb, against how far the middle goes along with it.
    round_ = np.cross(ways[some], n)
    size = np.linalg.norm(round_, axis=1, keepdims=True)
    round_, ahead = round_ / np.maximum(size, 1e-9), 0.3 * radius / step
    went = ((_sample(center, at[some] + ahead * round_) - _sample(center, at[some] - ahead * round_)) * round_).sum(1) / (2.0 * ahead * step)
    count_ = w * size[:, 0]
    short = _spread(cell, shape, count_ * np.clip(1.0 - went, 0.2, 1.0), sigma) / np.maximum(_spread(cell, shape, count_, sigma), 1e-12)
    out = out / np.maximum(_sample(filled(short[solid][:, None]), at), 0.2)
    flat = np.stack([run, *_section(out, ways)], 1)
    turned = np.stack([(normals * ways).sum(1), *_section(normals, ways)], 1)
    return {"places": flat.astype(np.float32), "normals": turned.astype(np.float32), "way": ways.astype(np.float32), "radius": radius}


def _sheet(places: np.ndarray, normals: np.ndarray, n: np.ndarray, w: np.ndarray) -> dict:
    """A flat sheet (a swatch, a slab of bark) has no middle: a piece of the skin of a trunk 1 m thick, along its longest side."""
    up = (n * w[:, None]).sum(0)
    up /= np.linalg.norm(up)
    wide = np.eye(3) - np.outer(up, up)
    way = wide[int(np.argmax(np.ptp(places, axis=0) * (np.linalg.norm(wide, axis=0) > 0.5)))]
    way = way / np.linalg.norm(way)
    out = places - places.mean(0) + 0.5 * up
    ways = np.broadcast_to(way, places.shape)
    flat = np.stack([(out * ways).sum(1), *_section(out - (out * ways).sum(1, keepdims=True) * ways, ways)], 1)
    turned = np.stack([(normals * ways).sum(1), *_section(normals, ways)], 1)
    return {"places": flat.astype(np.float32), "normals": turned.astype(np.float32), "way": ways.astype(np.float32), "radius": 0.5}


def _section(v: np.ndarray, way: np.ndarray) -> tuple:
    """The y and z of v once `way` is turned onto the x axis by the shortest turn."""
    x, y, z = way.T
    k = 1.0 / np.maximum(1.0 + x, 1e-3)
    dot = y * v[:, 1] + z * v[:, 2]
    return v[:, 1] - y * v[:, 0] - y * k * dot, v[:, 2] - z * v[:, 0] - z * k * dot
