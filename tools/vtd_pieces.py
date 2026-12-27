"""The pieces an original normal map shows: strips of a weave, planks, bricks, tiles, cobbles.

With the original's normal as the target, the relief already says where every piece lies. A material that draws strips of its
own over it puts tones and streaks across pieces that are not there. This reads the pieces out of the relief instead:

  python tools/vtd_reference.py pieces <original normal.png> <maps> --width 0.01 --out <folder> [--colors <original basecolor.png>]

writes, for a brief's "params" and masks:

  tone.png     0-1, one value for every piece: random, or with --colors its rank from the darkest to the palest piece of its island
  specks.png   0-1, a second value for every piece: random, or with --colors its rank from plain to speckled
  gaps.png     1 in the grooves between the pieces, soft
  streaks.png  0-1, fine streaks that run along each piece, whichever way it lies
"""

from __future__ import annotations

import numpy as np

import vtd_morph as nd
from vtd_grunge import noise3, smoothstep


def bend(normal: np.ndarray, blur: float = 1.0) -> np.ndarray:
    """How sharply the relief turns up at each texel: over 0 in a groove, under 0 on an edge. `normal` is -1 to 1, green up."""
    z = np.maximum(normal[..., 2], 0.2)
    x, y = (nd.gaussian_filter((a / z).astype(np.float32), blur) for a in (normal[..., 0], -normal[..., 1]))
    return -(np.gradient(x, axis=1) + np.gradient(y, axis=0)).astype(np.float32)


def shapes(some: np.ndarray, count: int) -> tuple[np.ndarray, np.ndarray]:
    """(area, how much of the rectangle around it each piece fills): 1 for a strip or a brick, 0.6 for two that form an L."""
    yy, xx = np.nonzero(some)
    own = some[yy, xx]
    area = np.maximum(np.bincount(own, minlength=count + 1), 1).astype(np.float64)
    mean = [np.bincount(own, v, minlength=count + 1) / area for v in (xx, yy)]
    dx, dy = xx - mean[0][own], yy - mean[1][own]
    sxx, syy, sxy = (np.bincount(own, v, minlength=count + 1) / area + e for v, e in ((dx * dx, 1 / 12), (dy * dy, 1 / 12), (dx * dy, 0.0)))
    return np.where(np.arange(count + 1) > 0, area, 0.0), area / (12.0 * np.sqrt(np.maximum(sxx * syy - sxy * sxy, 1e-6)))


def find(normal: np.ndarray, islands: np.ndarray, width: float, groove: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """(pieces, gaps): the number of the piece each texel belongs to (0 off the mesh) and how much it is a groove, 0-1.

    width    of a piece in texels
    groove   how sharp a groove has to be to count; lower it when pieces run together, raise it when they are cut up

    The sharp grooves part most pieces. What still hangs together, too large or no rectangle, is parted again by fainter
    grooves and by shrinking it, so one faint border costs nothing where all others are clear.
    """
    scale = max(0.6, width / 22.0)
    mesh = islands > 0
    turn = bend(normal, scale)
    # the spread of what is no groove: the middle of the values, which a few deep seams do not move
    limit = max(float(groove) * 1.5 * float(np.median(np.abs(turn[mesh]))) if mesh.any() else 0.0, 1e-4)
    least, most, thin = 0.12 * width * width, 7.0 * width * width, max(1, int(round(0.04 * width)))
    cores = np.zeros(mesh.shape, np.int32)
    count, todo = 0, mesh
    tries = [(2.0, 1), (1.4, 1), (1.0, 1), (0.7, 1), (0.7, 2), (0.45, 2), (0.45, 3), (0.45, 5)]
    for turn_no, (sharp, times) in enumerate(tries):
        some, n = nd.label(nd.binary_erosion(todo & (turn < sharp * limit), thin * times))
        if not n:
            break
        area, solid = shapes(some, n)
        last = turn_no == len(tries) - 1
        good = (area >= least * 0.6 ** times) & ((area <= most) & (solid > 0.84 - 0.02 * turn_no) | last)
        number = np.zeros(n + 1, np.int32)
        number[good] = np.arange(1, int(good.sum()) + 1) + count
        count += int(good.sum())
        cores = np.where(number[some] > 0, number[some], cores)
        _, back = nd.steps_to(some > 0)  # the texels the shrinking took belong to the nearest rest
        todo = todo & ~good[some.reshape(-1)[back]] & (cores == 0)
        if not todo.any():
            break
    if not count:
        return np.where(mesh, 1, 0).astype(np.int32), np.zeros(mesh.shape, np.float32)
    _, nearest = nd.steps_to(cores > 0)
    pieces = np.where(mesh, cores.reshape(-1)[nearest], 0)
    gaps = smoothstep(0.8 * limit, 2.6 * limit, nd.gaussian_filter(turn, 0.6 * scale)) * mesh
    return pieces.astype(np.int32), gaps.astype(np.float32)


def ranks(values: np.ndarray, group: np.ndarray) -> np.ndarray:
    """0-1 by order among the pieces of one island: whatever the values are, a tenth of the pieces lies under 0.1."""
    order = np.lexsort((values, group))
    first, many = np.unique(group[order], return_index=True)[1], np.bincount(group)
    out = np.empty(len(values), np.float32)
    out[order] = (np.arange(len(values)) - np.repeat(first, np.diff([*first, len(values)])) + 0.5) / many[group[order]]
    return out


def means(pieces: np.ndarray, data: np.ndarray, count: int) -> np.ndarray:
    n = np.maximum(np.bincount(pieces.ravel(), minlength=count), 1)
    return np.bincount(pieces.ravel(), data.ravel().astype(np.float64), minlength=count) / n


def lie(pieces: np.ndarray, count: int, island: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(cos, sin) of the way each piece is longer, in texels right and down. `island` says on which UV island each piece lies.

    Strips and bricks lie along two directions of their island. A short or ragged piece says little by itself, so it takes
    the nearer of the two that the long ones agree on."""
    yy, xx = np.mgrid[0:pieces.shape[0], 0:pieces.shape[1]].astype(np.float32)
    mx, my = means(pieces, xx, count), means(pieces, yy, count)
    dx, dy = xx - mx[pieces].astype(np.float32), yy - my[pieces].astype(np.float32)
    sxx, syy, sxy = means(pieces, dx * dx, count), means(pieces, dy * dy, count), means(pieces, dx * dy, count)
    angle = 0.5 * np.arctan2(2.0 * sxy, sxx - syy)
    longer = np.hypot(sxx - syy, 2.0 * sxy) / np.maximum(sxx + syy, 1e-6)  # 0 a square, 0.6 twice as long as wide
    weight = longer ** 2 * np.bincount(pieces.ravel(), minlength=count)
    weight[0] = 0.0
    turn = np.bincount(island, weight * np.exp(4j * angle).real) + 1j * np.bincount(island, weight * np.exp(4j * angle).imag)
    main = np.angle(turn)[island] / 4.0
    off = (angle - main + np.pi / 4) % (np.pi / 2) - np.pi / 4
    angle = np.where((longer > 0.75) & (np.abs(off) > np.deg2rad(20.0)), angle, angle - off)
    return np.cos(angle).astype(np.float32), np.sin(angle).astype(np.float32)


def read(normal: np.ndarray, islands: np.ndarray, width: float, lightness: np.ndarray | None = None, groove: float = 1.0,
         streaks: float = 9.0, seed: int = 0) -> dict[str, np.ndarray]:
    pieces, gaps = find(normal, islands, width, groove)
    mesh, count = islands > 0, int(pieces.max()) + 1
    rng = np.random.default_rng(seed)
    island = np.zeros(count, np.int64)
    island[pieces[mesh]] = islands[mesh]
    tone, specks = rng.random(count - 1), rng.random(count - 1)
    if lightness is not None:
        bare = np.where(gaps > 0.3, 0, pieces) if count > 1 else pieces
        wide = nd.gaussian_filter(lightness.astype(np.float32), 0.12 * width)
        tone = means(bare, lightness, count)[1:]
        specks = means(bare, np.maximum(wide - lightness, 0.0) ** 2, count)[1:]
    tone, specks = (ranks(v, island[1:]) for v in (tone, specks))
    cos, sin = lie(pieces, count, island)
    yy, xx = np.mgrid[0:mesh.shape[0], 0:mesh.shape[1]].astype(np.float32)
    along, across = xx * cos[pieces] + yy * sin[pieces], yy * cos[pieces] - xx * sin[pieces]
    spot = np.stack([across * np.float32(streaks / width), along * np.float32(0.35 / width), pieces * np.float32(7.31)], -1)[mesh]
    lines = np.zeros(mesh.shape, np.float32)
    lines[mesh] = 0.6 * noise3(spot, seed + 5) + 0.4 * noise3(spot * np.float32(2.3), seed + 6)
    spread = lambda v: np.where(mesh, np.concatenate([[0.5], v]).astype(np.float32)[pieces], 0.5)
    return {"pieces": pieces, "tone": spread(tone), "specks": spread(specks), "gaps": gaps, "streaks": np.where(mesh, lines, 0.5).astype(np.float32)}
