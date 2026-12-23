"""The "runs" mask source: drops that run down the real surface.

Each drop starts on a texel of the "from" mask and follows gravity along the surface in 3D, texel
patch by texel patch, so it bends round a belly, crosses UV seams, slows on a slope, stops where
the surface turns level and ends in a small bulb. Drips of glaze, rust below a bolt, rain
tracks. ("streaks" draws straight soft bands below its emitters and "leaks" straight lines everywhere.)

  {"source": "runs", "from": {"source": "map:curvature_wide", "levels": [0.6, 0.7]}, "count": 40}

  from      where drops start (a mask spec); brighter places start more of them
  count     number of drops (40)
  length    of the longest, in meters (0.12); lengths vary from 15 to 100 % of it
  width     at the start, in meters (0.004); it tapers to about half
  meander   0-1, how much they wander sideways (0.3)
  fade      0-1, how much weaker the tail is than the start (0.5)
  bulb      0-1, size of the drop left at the end (0.5)
  seed
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_grunge  # noqa: E402

KEYS = ("from", "count", "length", "width", "meander", "fade", "bulb", "seed")
LEVEL = 0.12  # below this slope (sine) a drop stays where it is


class _Patches:
    """The surface cut into small cubes: the mean place and normal of each, and the texels in it."""

    def __init__(self, points: np.ndarray, normals: np.ndarray, cell: float):
        self.cell, self.low = cell, points.min(0) - 2.0 * cell
        index = ((points - self.low) / cell).astype(np.int64)
        self.dims = index.max(0) + 3
        key = self._key(index)
        self.order = np.argsort(key, kind="stable")
        self.keys, self.first, self.count = np.unique(key[self.order], return_index=True, return_counts=True)
        patch = np.repeat(np.arange(len(self.keys)), self.count)
        mean = lambda data: np.stack([np.bincount(patch, data[self.order, c]) for c in range(3)], axis=1) / self.count[:, None]
        self.place, normal = mean(points), mean(normals)
        self.normal = normal / np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-6)

    def _key(self, index: np.ndarray) -> np.ndarray:
        return (index[..., 0] * self.dims[1] + index[..., 1]) * self.dims[2] + index[..., 2]

    def around(self, at: np.ndarray, reach: int) -> tuple[np.ndarray, np.ndarray]:
        """(which position, which patch) for every patch within `reach` cubes of each position."""
        steps = np.arange(-reach, reach + 1)
        cube = np.stack(np.meshgrid(steps, steps, steps, indexing="ij"), axis=-1).reshape(-1, 3)
        index = ((at - self.low) / self.cell).astype(np.int64)[:, None] + cube[None]
        inside = ((index >= 0) & (index < self.dims)).all(-1)
        key = np.where(inside, self._key(index), -1)
        found = np.minimum(np.searchsorted(self.keys, key), len(self.keys) - 1)
        who, which = np.nonzero(self.keys[found] == key)
        return who, found[who, which]

    def nearest(self, at: np.ndarray, facing: np.ndarray) -> np.ndarray:
        """The patch nearest to each position that does not face the other way; -1 when there is none."""
        who, patch = self.around(at, 1)
        distance = ((self.place[patch] - at[who]) ** 2).sum(1)
        distance[(self.normal[patch] * facing[who]).sum(1) < -0.3] = np.inf  # the back of a thin wall
        out = np.full(len(at), -1, np.int64)
        order = np.lexsort((distance, who))
        first = order[np.unique(who[order], return_index=True)[1]]
        first = first[np.isfinite(distance[first])]
        out[who[first]] = patch[first]
        return out


def trails(patches: _Patches, start: np.ndarray, facing: np.ndarray, length: np.ndarray, width: np.ndarray,
           meander: float, seed: int) -> tuple:
    """All drops at once, step by step: (drop, distance run, place, normal) of every step, and how far each got."""
    step = 0.5 * patches.cell
    down = np.array([0.0, -1.0, 0.0])
    at, normal = start.copy(), facing.copy()
    speed = np.zeros_like(at)
    run = np.zeros(len(at))
    alive = np.arange(len(at))
    log = [(alive, np.zeros(len(at)), at.copy(), normal.copy())]
    number = 0
    while len(alive) and number < 4000:
        number += 1
        n = normal[alive]
        slope = down - n * (n @ down)[:, None]
        steep = np.linalg.norm(slope, axis=1)
        go = steep > LEVEL
        alive, n, slope = alive[go], n[go], slope[go] / steep[go, None]
        if not len(alive):
            break
        side = np.cross(n, slope)
        w = width[alive]
        wave = lambda cells, salt: vtd_grunge.styled("natural", vtd_grunge.noise3, np.stack(
            [run[alive] / (cells * w), alive * 7.31 + salt, np.full(len(alive), 0.37)], axis=1).astype(np.float32), seed + salt) - 0.5
        lean = meander * (5.0 * wave(9.0, 1) + 2.5 * wave(3.0, 2))
        speed[alive] = 0.6 * speed[alive] + 0.4 * (slope + side * lean[:, None])
        ahead = speed[alive] / np.maximum(np.linalg.norm(speed[alive], axis=1, keepdims=True), 1e-9)
        ahead -= n * np.maximum((ahead * n).sum(1), 0.0)[:, None]
        moved = at[alive] + ahead * step
        patch = patches.nearest(moved, n)
        kept = patch >= 0
        alive, moved, patch = alive[kept], moved[kept], patch[kept]
        own = patches.normal[patch]
        off = ((moved - patches.place[patch]) * own).sum(1)
        at[alive] = moved - own * (0.8 * off)[:, None]
        normal[alive] = own
        run[alive] += step
        log.append((alive, run[alive].copy(), at[alive].copy(), own))
        alive = alive[run[alive] < length[alive]]
    drop, along, place, facing = (np.concatenate(part) for part in zip(*log))
    return drop, along, place, facing, run


def draw(points: np.ndarray, normals: np.ndarray, source: np.ndarray, texel: float, options: dict) -> np.ndarray:
    """0-1 on every point."""
    out = np.zeros(len(points), np.float32)
    weight = np.clip(source, 0.0, 1.0).astype(np.float64)
    count, seed = int(options.get("count", 40)), int(options.get("seed", 0))
    if count < 1 or weight.sum() <= 0.0:
        return out
    rng = np.random.default_rng(seed)
    starts = np.searchsorted(np.cumsum(weight) / weight.sum(), rng.random(count))
    length = float(options.get("length", 0.12)) * (0.15 + 0.85 * rng.random(count) ** 1.6)
    width = float(options.get("width", 0.004)) * (0.5 + 0.7 * rng.random(count) ** 1.5) / 2.0
    width = np.maximum(width, 0.9 * texel)
    strength = 0.55 + 0.45 * rng.random(count)
    points, normals = points.astype(np.float64), normals.astype(np.float64)
    patches = _Patches(points, normals, max(2.0 * texel, 0.7 * float(np.median(width)) * 2.0))
    drop, along, place, facing, ran = trails(patches, points[starts], normals[starts], length, width,
                                             float(options.get("meander", 0.3)), seed)
    part = along / np.maximum(ran[drop], 1e-9)
    bulb = float(options.get("bulb", 0.5)) * np.exp(-((part - 0.96) / np.minimum(0.05, 0.5)) ** 2)
    swell = vtd_grunge.styled("natural", vtd_grunge.noise3, np.stack(
        [along / (6.0 * width[drop]), drop * 3.77, np.full(len(drop), 0.71)], axis=1).astype(np.float32), seed + 5) - 0.5
    radius = np.maximum(width[drop] * (1.0 - 0.45 * part) * (1.0 + 0.7 * swell) * (1.0 + bulb), 0.75 * texel)
    value = strength[drop] * (1.0 - float(options.get("fade", 0.5)) * part) * np.minimum(1.0 + 0.5 * bulb, 1.5)
    reach = int(np.ceil(1.15 * radius.max() / patches.cell))
    batch = max(1, 400_000 // (2 * reach + 1) ** 3)
    soft = np.maximum(0.3 * radius, 0.8 * texel)
    for a in range(0, len(drop), batch):
        who, patch = patches.around(place[a:a + batch], reach)
        who = who + a
        many = patches.count[patch]
        texels = patches.order[np.repeat(patches.first[patch] - np.concatenate([[0], np.cumsum(many)[:-1]]), many) + np.arange(many.sum())]
        who = np.repeat(who, many)
        near = np.linalg.norm(points[texels] - place[who], axis=1)
        ok = (near < radius[who] + soft[who]) & ((normals[texels] * facing[who]).sum(1) > 0.2)
        who, texels, near = who[ok], texels[ok], near[ok]
        cover = np.clip((radius[who] - near) / soft[who] + 0.5, 0.0, 1.0)
        rim = 0.8 + 0.2 * np.minimum((near / radius[who]) ** 2, 1.0)  # a dried run is a little stronger at its border
        np.maximum.at(out, texels, (value[who] * cover * rim).astype(np.float32))
    return np.clip(out, 0.0, 1.0)
