"""Maps of the form that no bake writes, worked out from the ones it does (position, normals, AO).

  shelter         0 open .. 1 sheltered: near and far occlusion together. Sheltered places of real
                  props are 4 to 15 L* darker and 0.12 to 0.35 rougher than open ones
  curvature_wide  0.5 flat, above convex, below concave, over 4 % of the object's size (4 to 30 mm, or three texels):
                  the rounded, crushed and rubbed edges that the 2 to 4 mm curvature bake calls flat
  sky             0-1: how much of the open sky above a place lets rain, dust and sun reach it
  face_tone       0-1, one random value per direction a surface faces (and per part): the faces of a
                  box differ, a round body drifts slowly, and no UV seam shows

A recipe names them like any other map ("map:shelter"); the first use writes them next to the baked
ones with a note of what they were made from (form.json), and they are made again when that
changes. A map of that name without a note came from elsewhere and is left alone.

  python tools/vtd_form.py <maps folder> [names ...]      writes them now (default: all)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_fast  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_morph  # noqa: E402
from vtd_image import read_float, resize_within, write_png16  # noqa: E402

NOTE = "form.json"
VERSION = 2  # raise when a map comes out differently
READS = {"shelter": ("ambient_occlusion", "ambient_occlusion_far", "position", "world_space_normals", "coverage", "island"),
         "enclosed": ("ambient_occlusion_far", "position", "world_space_normals", "coverage", "island"),
         "curvature_wide": ("position", "world_space_normals", "coverage", "island"),
         "sky": ("position", "world_space_normals", "coverage", "island"),
         "face_tone": ("world_space_normals", "material_id", "coverage", "island", "position")}
MAPS = tuple(READS)
CELLS = 160  # of the visibility grid along the longest side
MOST_CELLS = 8e6  # of the grid of curvature_wide: some seconds and 0.3 GB
WORK_SIZE = 1024  # these maps are smooth: made at this size, enlarged inside the UV islands


# ---------------------------------------------------------------- space
def along_line(places: np.ndarray, points: np.ndarray, half: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(short, along, away) of every place to the line through `points`, all in meters: how far outside the line, `half` wide on
    both sides, it lies (under 0 inside), how far along the line its nearest point is, and the way from that point to the place."""
    short, run = np.full(len(places), np.inf, np.float32), np.zeros(len(places), np.float32)
    off = np.zeros((len(places), 3), np.float32)
    start_at = 0.0
    for k in range(1, len(points)) if len(points) > 1 else [0]:
        start, way = points[k - 1], points[k] - points[k - 1]
        along = np.clip((places - start) @ way / max(float(way @ way), 1e-12), 0.0, 1.0)
        away = places - start - along[:, None] * way
        gap = np.linalg.norm(away, axis=1) - (half[k - 1] + along * (half[k] - half[k - 1]))
        near = gap < short
        short[near], run[near], off[near] = gap[near], (start_at + along * float(np.linalg.norm(way)))[near], away[near]
        start_at += float(np.linalg.norm(way))
    return short, run, off


def wound(places: np.ndarray, points: np.ndarray, half: np.ndarray, every: float, cover: float, lean: float, uneven: float,
          seed: int, flat: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(short, across, own, along) of a strip wound round the line through `points`: how far outside the line each place lies, how
    far it is from the middle of its turn (0 the middle, 1 its edge, over 1 between the turns), a value 0-1 of its own for every
    turn, and how far along the line it is. The strip climbs `lean` turns on its way round: a whole number closes on itself.
    `flat`: the line runs along the edge of a sheet, over which the strip goes up one side and down the other."""
    short, run, off = along_line(places, points, half)
    length = float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum()) if len(points) > 1 else every
    closed = len(points) > 2 and float(np.linalg.norm(points[0] - points[-1])) < 0.02 * length
    turns = max(1.0, round(length / every))
    axis = np.linalg.svd(points - points.mean(0))[2][2] if len(points) > 2 else np.array([0.0, 1.0, 0.0])
    if len(points) <= 2 and abs(float(((points[-1] - points[0]) @ axis))) > 0.9 * length:
        axis = np.array([1.0, 0.0, 0.0])
    out = places - off - points.mean(0)
    out = out - (out @ axis)[:, None] * axis if closed else np.broadcast_to(np.cross(points[-1] - points[0], axis), off.shape)
    out = out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
    up, side = off @ axis, (off * out).sum(1)
    inside = short < 0.0
    if flat and inside.any():  # its free edge is where the surface ends first
        up = up if up[inside].max() < -up[inside].min() else -up
        around = np.where(side > 0, 1.0, -1.0) * np.clip(np.percentile(up[inside], 98.0) - up, 0.0, None) / (4.0 * float(half.mean()))
    else:
        around = np.arctan2(up, side) / (2.0 * np.pi)
    q = run / length * turns + lean * around
    q = q + 0.7 * uneven * (vtd_grunge.noise3((places / (3.0 * every)).astype(np.float32), seed + 3) - 0.5)
    own = np.random.default_rng([seed & 0x7FFFFFFF, 71]).random(int(turns) + 8)[np.floor(q).astype(np.int64) % (int(turns) if closed else int(turns) + 8)]
    across = np.abs(q - np.floor(q) - 0.5) / (0.5 * max(cover, 0.02) * (1.0 + 0.6 * uneven * (own - 0.5)))
    if cover <= 0.0:
        across = np.full(len(places), 9.0)
    return short, across.astype(np.float32), own.astype(np.float32), run


def nearness(points: np.ndarray, normals: np.ndarray | None, source: np.ndarray, reach: float, step: float) -> np.ndarray:
    """0-1 for every point: 1 where it touches one of the points `source`, 0 at `reach` meters. Measured in space, so it
    crosses UV islands and parts. The way starts a little over the surface: what lies on the other side of a board is far.
    `step`: meters between two neighbouring texels, the finest a cell can be."""
    if not len(source) or not len(points):
        return np.zeros(len(points), np.float32)
    lo = source.min(axis=0) - 1.5 * reach
    span = source.max(axis=0) + 1.5 * reach - lo
    cell = max(reach / 6.0, 1.5 * step, float(np.cbrt(np.prod(span) / MOST_CELLS)))
    dims = np.ceil(span / cell).astype(np.int64) + 2
    side = int(np.ceil(reach / cell)) + 1
    far = np.full(dims, np.float32((side + 1) ** 2))
    far[tuple(((source - lo) / cell).astype(np.int64).T)] = 0.0
    for axis in range(3):  # the squared distance to the nearest full cell, one axis after the other
        flat = np.moveaxis(far, axis, 0)
        best = flat.copy()
        for k in range(1, side + 1):
            np.minimum(best[k:], flat[:-k] + k * k, out=best[k:])
            np.minimum(best[:-k], flat[k:] + k * k, out=best[:-k])
        far = np.moveaxis(best, 0, axis)
    far = np.sqrt(far)
    at = points if normals is None else points + normals * (0.4 * reach)
    at = (at - lo) / cell
    inside = ((at >= 0.5) & (at < dims - 1.5)).all(axis=1)
    out = np.zeros(len(points), np.float32)
    away = np.zeros(int(inside.sum()), np.float32)
    for index, weight in _corners(tuple(dims), at[inside]):
        away += far.reshape(-1)[index] * weight
    # Half a cell is how far the middle of a full cell lies from what filled it.
    out[inside] = np.clip(1.0 - np.maximum(away - 0.5, 0.0) * cell / reach, 0.0, 1.0)
    return out


def panels(labels: np.ndarray, groove: np.ndarray, points: np.ndarray, normals: np.ndarray, step: float, gap: float) -> np.ndarray:
    """One number per panel: the pieces of a cover that is sewn, welded or laid together, parted by the grooves the mesh shows.
    groove: (h, w), True in them; gap: how wide a hole in a groove may be, in meters, before two panels run together. What the
    grooves cover goes to the panel beside it. A panel that a UV cut parts is one, unless the cut runs down a groove."""
    away = vtd_morph.distance_transform_edt((labels > 0) & ~groove & ~_borders(labels, True))
    cores, count = vtd_morph.label(away * step > 0.5 * gap)
    if not count:
        return labels
    held = np.bincount(cores.ravel(), minlength=count + 1)
    small = held < max(24.0, (2.0 * gap / step) ** 2)
    small[0] = True
    cores = np.where(small[cores], 0, cores)
    if not cores.any():
        return labels
    out = np.zeros_like(cores)
    for island in np.unique(labels[labels > 0]):  # the nearest panel of its own island
        ys, xs = np.nonzero(labels == island)
        box = slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1)
        own = np.where(labels[box] == island, cores[box], 0)
        if own.any():
            _, (iy, ix) = vtd_morph.distance_transform_edt(own == 0, return_indices=True)
            out[box] = np.where(labels[box] == island, own[iy, ix], out[box])
        else:
            out[box] = np.where(labels[box] == island, count + int(island), out[box])
    return boards(out, points, normals, step, _borders(labels) & (vtd_morph.distance_transform_edt(~groove) * step > 0.5 * gap))


def _borders(labels: np.ndarray, between_only: bool = False) -> np.ndarray:
    """Where another island, or with `between_only` another island and not the gutter, begins."""
    border = np.zeros(labels.shape, bool)
    for axis in (0, 1):
        for shift in (1, -1):
            other = np.roll(labels, shift, axis)
            border |= (other != labels) & (other > 0) & (labels > 0) if between_only else other != labels
    return border


def boards(labels: np.ndarray, points: np.ndarray, normals: np.ndarray, step: float, border: np.ndarray | None = None) -> np.ndarray:
    """One number per board, plank or panel: UV islands that go on in each other without an edge (the seam down a turned
    leg) count as one, so a tone per board never shows a UV seam. labels: (h, w), 0 off the mesh; points, normals: of
    the texels on it; border: the texels where two may meet (default: every border)."""
    on = labels > 0
    border = _borders(labels) if border is None else border
    sel = border[on]
    ids, at, facing = labels[on][sel].astype(np.int64), points[sel], normals[sel]
    pairs = []
    cell = 2.0 * step
    for offset in np.stack(np.meshgrid(*[(0.0, 0.5)] * 3), -1).reshape(-1, 3):  # shifted grids: neighbours share a cell in one of them
        key = np.floor((at - at.min(axis=0)) / cell + offset).astype(np.int64) if len(at) else np.zeros((0, 3), np.int64)
        order = np.lexsort((ids, key[:, 2], key[:, 1], key[:, 0]))
        a, b = order[:-1], order[1:]
        meet = (key[a] == key[b]).all(axis=1) & (ids[a] != ids[b]) & ((facing[a] * facing[b]).sum(axis=1) > 0.985)
        pairs.append(np.sort(np.stack([ids[a[meet]], ids[b[meet]]], 1), axis=1))
    group = np.arange(int(labels.max()) + 1)

    def root(i):
        while group[i] != i:
            i = group[i]
        return i
    known, count = np.unique(np.concatenate(pairs), axis=0, return_counts=True)
    for (a, b), n in zip(known, count):
        if n >= 24:  # some texels of a seam, not two corners that touch
            group[max(root(a), root(b))] = min(root(a), root(b))
    return np.array([root(i) for i in range(len(group))])[labels]


def between(meters: np.ndarray, labels: np.ndarray) -> np.ndarray:
    """The points halfway between neighbouring texels of an island, so that a sparsely unwrapped wall
    leaves no holes in the grid."""
    out = []
    for dy, dx in ((0, 1), (1, 0), (1, 1)):
        a, b = (slice(0, -dy or None), slice(0, -dx or None)), (slice(dy, None), slice(dx, None))
        same = (labels[a] == labels[b]) & (labels[a] > 0)
        out.append((meters[a][same] + meters[b][same]) * 0.5)
    return np.concatenate(out)


def occupancy(points: np.ndarray, cells: int = CELLS) -> tuple[np.ndarray, np.ndarray, float]:
    """(True where the surface passes, lower corner, cell size) of a grid with a free border."""
    low, high = points.min(0), points.max(0)
    cell = max(float((high - low).max()) / cells, 1e-6)
    low = low - 3.0 * cell
    grid = np.zeros(np.ceil((high - low) / cell).astype(int) + 4, bool)
    grid[tuple(((points - low) / cell).astype(int).T)] = True
    return grid, low, cell


def _open_along(grid: np.ndarray, direction: np.ndarray) -> np.ndarray:
    """How freely a ray leaves every cell in one direction (1 = nothing in the way).

    One pass over the slices across the direction's main axis: a cell sees as much as the place one
    slice further on does, less what is solid there. No ray is marched, so it costs the same however
    many texels ask."""
    axis = int(np.abs(direction).argmax())
    others = [a for a in range(3) if a != axis]
    solid = np.moveaxis(grid, axis, 0)
    if direction[axis] < 0:
        solid = solid[::-1]
    step = [float(direction[a] / abs(direction[axis])) for a in others]
    whole = [int(np.floor(s)) for s in step]
    part = [s - w for s, w in zip(step, whole)]
    out = np.ones(solid.shape, np.float32)

    def shifted(plane, dy, dx):
        moved = np.ones_like(plane)  # outside the grid is open air
        h, w = plane.shape
        y0, y1, x0, x1 = max(dy, 0), min(h + dy, h), max(dx, 0), min(w + dx, w)
        if y1 > y0 and x1 > x0:
            moved[y0 - dy:y1 - dy, x0 - dx:x1 - dx] = plane[y0:y1, x0:x1]
        return moved
    for k in range(len(solid) - 2, -1, -1):
        beyond = out[k + 1] * ~solid[k + 1]
        total = 0.0
        for iy, wy in ((0, 1.0 - part[0]), (1, part[0])):
            for ix, wx in ((0, 1.0 - part[1]), (1, part[1])):
                if wy * wx > 1e-6:
                    total = total + shifted(beyond, whole[0] + iy, whole[1] + ix) * np.float32(wy * wx)
        out[k] = total
    if direction[axis] < 0:
        out = out[::-1]
    return np.moveaxis(out, 0, axis)


def _corners(shape, at: np.ndarray):
    """(flat index, weight) of the eight cells around each position (in cells, centres at .5)."""
    q = np.clip(at - 0.5, 0.0, np.array(shape) - 1.001)
    i = q.astype(np.int64)
    f = (q - i).astype(np.float32)
    _, b, c = shape
    base = (i[:, 0] * b + i[:, 1]) * c + i[:, 2]
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = (f[:, 0] if dx else 1 - f[:, 0]) * (f[:, 1] if dy else 1 - f[:, 1]) * (f[:, 2] if dz else 1 - f[:, 2])
                yield base + (dx * b + dy) * c + dz, w


def _read_grid(volume: np.ndarray, at: np.ndarray) -> np.ndarray:
    flat, out = volume.ravel(), np.zeros(len(at), np.float32)
    for index, weight in _corners(volume.shape, at):
        out += flat[index] * weight
    return out


def visibility(points: np.ndarray, normals: np.ndarray, surface: np.ndarray, directions: np.ndarray, soft: float = 1.0) -> np.ndarray:
    """Share (0-1) of the directions that reach each point, weighed by how squarely they meet it.
    surface: points that fill the object's surface. soft: 1 = by the cosine; higher values count slanted
    directions more (up to full)."""
    grid, low, cell = occupancy(surface)
    start = (points + normals * (1.8 * cell) - low) / cell  # clear of the point's own surface
    total = np.zeros(len(points), np.float32)
    for direction in directions:
        facing = (normals @ direction.astype(np.float32)).astype(np.float32)
        lit = np.flatnonzero(facing > 0.02)
        if len(lit):
            total[lit] += np.minimum(facing[lit] * np.float32(soft), 1.0) * _read_grid(_open_along(grid, direction), start[lit])
    return total


def cone(count: int, spread: float) -> np.ndarray:
    """Directions spread evenly over a cone of `spread` degrees around straight up."""
    turn = np.arange(count) * 2.399963
    height = 1.0 - (np.arange(count) + 0.5) / count * (1.0 - np.cos(np.radians(spread)))
    side = np.sqrt(np.maximum(1.0 - height ** 2, 0.0))
    return np.stack([side * np.cos(turn), height, side * np.sin(turn)], axis=1)


def sky(bake, spread: float = 35.0, count: int = 32) -> np.ndarray:
    return visibility(bake.points, bake.normals, bake.surface(), cone(count, spread), 1.5) / count


def far_occlusion(bake, count: int = 96) -> np.ndarray:
    """0-1 openness to all sides, for bakes without ambient_occlusion_far."""
    return np.clip(visibility(bake.points, bake.normals, bake.surface(), cone(count, 180.0)) / (0.25 * count), 0.0, 1.0)


def _box3(grid: np.ndarray, r: int) -> np.ndarray:
    """Box blur of a volume along its three axes, zero outside it."""
    if vtd_fast.AVAILABLE:
        return vtd_fast.box_blur3(grid, r)
    for axis in range(3):
        sums = np.cumsum(np.pad(grid, [(r + 1, r) if a == axis else (0, 0) for a in range(3)]), axis=axis, dtype=np.float64)
        n = grid.shape[axis]
        grid = ((np.take(sums, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis) - np.take(sums, np.arange(n), axis=axis)) / (2 * r + 1)).astype(np.float32)
    return grid


def curvature_wide(points: np.ndarray, normals: np.ndarray, radius: float) -> np.ndarray:
    """How far the centre of the surface inside a ball lies below (+, convex) or above (-, concave) each
    point, in radii. Works across UV islands and needs no rays. The far side of a thin sheet is left
    out: only surfaces that do not face the other way count.

    The surface is summed up in a grid. When a quarter of the radius makes too many cells of a large object, a coarser
    grid holds the same ball, and past that the ball grows, so time and memory end at MOST_CELLS."""
    for r, per_radius in ((2, 4.0), (1, 2.35)):  # steps of the blur and cells in a radius: two ways to draw one ball
        low, cell = points.min(0) - radius, radius / per_radius
        dims = np.ceil((points.max(0) + radius - low) / cell).astype(int) + 2
        cells = float(np.prod(dims.astype(float)))
        if cells <= MOST_CELLS:
            break
    else:
        return curvature_wide(points, normals, radius * (cells / MOST_CELLS) ** (1.0 / 3.0) * 1.05)
    axis = np.abs(normals).argmax(1)
    side = axis * 2 + (np.take_along_axis(normals, axis[:, None], 1)[:, 0] > 0)
    at = (points - low) / cell
    # Each point is shared out over eight cells: in the nearest one alone, ripples of the grid showed.
    sides = {b: side == b for b in np.unique(side)}
    shares = {b: tuple(np.concatenate(one) for one in zip(*_corners(dims, at[s]))) for b, s in sides.items()}
    sums = np.zeros((4, len(points)), np.float32)  # the mass around each point, and its moments along x, up and depth
    for c in range(4):
        whole = np.zeros(dims, np.float32)
        for b, (index, weight) in shares.items():
            if c:
                weight = weight * np.tile(points[sides[b], c - 1] - low[c - 1], 8)
            grid = np.bincount(index, weight, whole.size).astype(np.float32).reshape(dims)
            grid = _box3(_box3(grid, r), r)
            whole += grid
            if b ^ 1 in sides:
                sums[c, sides[b ^ 1]] -= _read_grid(grid, at[sides[b ^ 1]])
        sums[c] += _read_grid(whole, at)
    centre = (sums[1:] / np.maximum(sums[0], 1e-9)).T + low
    return -((centre - points) * normals).sum(1).astype(np.float32) / np.float32(radius)


def face_tone(normals: np.ndarray, parts: np.ndarray | None, seed: int = 0) -> np.ndarray:
    """A smooth random function of the direction a texel faces, 0-1 over the object."""
    at = normals * 1.15 + float(seed) * 3.7
    if parts is not None:
        at = at + np.stack([np.sin(parts * 12.9 + k * 78.2) * 7.0 for k in range(3)], axis=1)
    tone = vtd_grunge.styled("natural", vtd_grunge.fbm, at.astype(np.float32), 1.0, 2, 11 + seed)
    low, high = np.quantile(tone[::max(1, len(tone) // 200000)], (0.02, 0.98))
    return np.clip((tone - low) / max(high - low, 1e-6), 0.0, 1.0).astype(np.float32)


# ---------------------------------------------------------------- the maps
class Bake:
    """The baked maps a form map reads, on the texels of the mesh, at a working size."""

    def __init__(self, maps: Path):
        from layer_composite import MaskContext, mesh_info  # the one place that knows what lies on the mesh
        self.maps = maps
        if not (maps / "position.png").is_file() or not (maps / "world_space_normals.png").is_file():
            raise SystemExit(f"the form maps need position.png and world_space_normals.png in {maps} (bake_mesh_maps.py)")
        self.native = read_float(maps / "position.png", True).shape[0]
        self.size = min(self.native, WORK_SIZE)
        self.extent = mesh_info(maps).get("bbox_size_m") or [1.0, 1.0, 1.0]
        self.ctx = MaskContext(maps, maps, self.size, maps, self.extent)
        self.labels = self.ctx.labels()
        self.on_mesh = self.labels > 0
        self.points = self.ctx.meters()[self.on_mesh].astype(np.float64)
        self.normals = self.ctx.world_normals()[self.on_mesh]

    def surface(self) -> np.ndarray:
        return np.concatenate([self.points, between(self.ctx.meters(), self.labels)])

    def image(self, values: np.ndarray) -> np.ndarray:
        out = np.zeros(self.on_mesh.shape, np.float32)
        out[self.on_mesh] = values
        if self.size == self.native:
            return out
        labels, off = self.labels.copy(), ~self.on_mesh
        rows, cols = vtd_morph.distance_transform_edt(off, return_distances=False, return_indices=True)
        out[off], labels[off] = out[rows[off], cols[off]], labels[rows[off], cols[off]]
        return resize_within(out, labels, self.native, self.ctx.labels(self.native))


def make(name: str, maps: Path) -> np.ndarray:
    bake = Bake(maps)
    if name == "curvature_wide":
        # At least three texels: a small texture of a large object has no finer shape to follow.
        radius = max(float(np.clip(0.04 * max(bake.extent), 0.004, 0.03)), 3.0 * bake.ctx.texel_m())
        return bake.image(np.clip(0.5 + curvature_wide(bake.points, bake.normals, radius), 0.0, 1.0))
    if name == "sky":
        return bake.image(sky(bake))
    if name == "face_tone":
        ids = None
        if (maps / "material_id.png").is_file():
            ids = np.rint(bake.ctx.picked("material_id") * 255.0)[bake.on_mesh]
        return bake.image(face_tone(bake.normals, ids))
    if name == "enclosed":
        # How much of the space in front is taken by the object itself, 0 on a free face: the sides of two cushions that
        # face each other, a panel under a strap. It rises long before "shelter", which starts where a hand no longer gets in.
        free = bake.ctx.baked("ambient_occlusion_far", "r")[bake.on_mesh] if (maps / "ambient_occlusion_far.png").is_file() else far_occlusion(bake)
        image = np.zeros(bake.on_mesh.shape, np.float32)
        image[bake.on_mesh] = 1.0 - np.clip(free, 0.0, 1.0)
        return bake.image(bake.ctx.island_blur(image, 4.0 * bake.size / 1024.0)[bake.on_mesh])
    if name == "shelter":
        near = np.clip((0.92 - bake.ctx.baked("ambient_occlusion", "r")[bake.on_mesh]) / 0.5, 0.0, 1.0)
        if (maps / "ambient_occlusion_far.png").is_file():
            far = bake.ctx.baked("ambient_occlusion_far", "r")[bake.on_mesh]
        else:
            far = far_occlusion(bake)
        far = np.clip((0.75 - far) / 0.6, 0.0, 1.0)
        image = np.zeros(bake.on_mesh.shape, np.float32)
        image[bake.on_mesh] = 1.0 - (1.0 - near) * (1.0 - far)
        return bake.image(bake.ctx.island_blur(image, 3.0 * bake.size / 1024.0)[bake.on_mesh])
    raise SystemExit(f"no form map {name!r}: {', '.join(MAPS)}")


def notes(maps: Path) -> dict:
    try:
        return json.loads((maps / NOTE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ensure(maps: Path, name: str, spare: Path | None = None) -> Path:
    """The path of a form map, made (again) first when it is missing or its bake has changed. It goes to
    the folder `spare` when nothing can be written next to the baked maps."""
    path = maps / f"{name}.png"
    if path.is_file() and name not in notes(maps):
        return path  # somebody else's
    folder = maps if spare is None or os.access(maps, os.W_OK) else spare
    path = folder / f"{name}.png"
    note = notes(folder).get(name)
    digest = hashlib.sha1(str(VERSION).encode())
    for source in READS[name]:
        file = maps / f"{source}.png"
        digest.update(source.encode() + (hashlib.sha1(file.read_bytes()).digest() if file.is_file() else b"-"))
    stamp = digest.hexdigest()[:16]
    if path.is_file() and note == stamp:
        return path
    print(f"[vtd_form] writing {path}", file=sys.stderr)
    data = np.repeat(make(name, maps)[..., None], 3, axis=2)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        write_png16(part, data)
        os.replace(part, path)
        known = {**notes(folder), name: stamp}
        part.write_text(json.dumps(known, indent=2) + "\n", encoding="utf-8")
        os.replace(part, folder / NOTE)
    finally:
        part.unlink(missing_ok=True)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("maps", type=Path)
    parser.add_argument("names", nargs="*", help=f"of {', '.join(MAPS)} (default: all)")
    args = parser.parse_args()
    for name in args.names or MAPS:
        if name not in MAPS:
            raise SystemExit(f"no form map {name!r}: {', '.join(MAPS)}")
        print(ensure(args.maps, name))


if __name__ == "__main__":
    main()
