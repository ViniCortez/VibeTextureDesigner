"""The "spectrum" detail: grain with the energy a real surface has at every size, from one seed.

A scanned surface carries about as much detail in every octave from one texel to a hundred; a mottle
plus white noise has it at the two ends only and reads as clouds with salt on them. And the marks of
a real surface show in every channel at once: a darker fleck is rougher and a little lower. So one
set of noises drives the three channels, each octave weighted from what was measured on an original
(library/spectra.json).

  {"source": "spectrum", "of": "brass", "seed": 3}

  of          a row of library/spectra.json, or a material of the library, or a mix of rows
              ({"plastic_matte": 0.3, "plastic_white": 0.7}). Default: the layer's own "material"
  from, age   the row of the same surface when new, and how far it has gone from there to "of": 0-1, or per
              channel {"color": 0.2, "roughness": 0.45, "normal": 0.3}. Everything between the two is smooth
  amount      1 = as measured, or per channel {"color": 1, "roughness": 1, "normal": 0.5, "hue": 1}
  color       eight numbers instead of the row's: L* per octave (finest first, see spectra.json)
  roughness   the same, x 100
  normal      the same for the tangent x of the normal map, x 100; it goes into the height
  chroma      how much more saturated a lighter mark is, dE per L* (glaze 0.5: gold on black; leather
              -0.2: the darker, the more saturated). Default: the row's
  hue         drift of the saturation on its own, as a share of the L* values (0 = none)
  mottle      1; scales the color patches over about 5 texels and leaves the fine grain (0: no patches)
  uneven      0-1, how much the grain gathers in places and leaves others calm (default: the row's,
              about 0.5; 0 is the same everywhere, like felt)
  stretch     how many times longer than wide the marks are (1; wood 6), along "direction": "grain" (default,
              maps/grain_dir.png from vtd_prop.py), "limb" (a trunk, a branch: vtd_limb.py), "up", "x" or "depth"
  top_up      true (default): only what the layer lacks is added. The layer's own detail is measured first,
              octave by octave, so a scan or a rich material gets little and a flat fill everything
  link        [color, roughness, relief] 0-1: how much of each comes from the common marks
              (default [0.7, 0.87, 0.75], which gives about the correlations of the originals)
  seed        one number for all channels
  where       a mask spec: the grain fades out where it is 0

The numbers belong to texels of a 2048 map. A 4096 map gets one finer octave, a 1024 map loses its
finest one; the octaves they share are the same marks in the same places.
"""

from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_fast  # noqa: E402
import vtd_grunge  # noqa: E402
from vtd_image import NATURAL_ROTATIONS, read_float  # noqa: E402

TABLE = Path(__file__).resolve().parent.parent / "library" / "spectra.json"
KEYS = ("source", "of", "from", "age", "amount", "mottle", "color", "roughness", "normal", "chroma", "hue", "uneven", "stretch", "direction",
        "top_up", "link", "seed")
AXES = {"x": 0, "up": 1, "depth": 2}
CHANNELS = ("color", "roughness", "normal", "hue")
OCTAVES = 8
# Measured between 2 and 16 texels on the originals: L* against roughness -0.6, L* against height +0.24
# to +0.62, roughness against height -0.30 to -0.75. A darker mark is rougher and lower. The relief
# grows with the size of an octave and the color does not, which costs their pairs half of the link.
LINK = (0.7, 0.87, 0.75)
SIGN = (1.0, -1.0, 1.0)
CELL = 1.35  # octave k is gradient noise with cells of CELL * 2^k texels; the finest one is white noise
FIELDS = 4  # three noises mixed into color, roughness and relief, one for the hue
# Grain gathers: on calm places of 12 originals the marks of one octave have a kurtosis of 5 to 17 at
# one texel and 3 to 5 at 30, where noise has 3 everywhere (the same amount in every spot, which reads as
# felt). So a noise of its own, summed from the largest octave down, says how strong each finer octave is.
GATHER = (1.0, 1.0, 1.0, 0.9, 0.7, 0.5, 0.35, 0.25)  # share of "uneven" per octave
FARTHER = 2  # octaves above the table that only say where the grain gathers
DECAY = 0.8
_F32 = np.float32

# What an octave of unit deviation leaves in every measuring band (bands as in spectra.json, in texels
# of the map itself): row 0 is the white octave, row j gradient noise with cells of CELL * 2^j
# texels. RELIEF is the same for the tangent x of the normal that comes out of the height, per unit of height,
# at 2048 and the default height_normal_strength. Both measured on flat plates with the statistic of the table.
BANDS = np.array((
    (0.66, 0.31, 0.158, 0.079, 0.039, 0.019, 0.009, 0.004, 0.002),
    (0.312, 0.376, 0.31, 0.159, 0.075, 0.036, 0.017, 0.008, 0.003),
    (0.099, 0.214, 0.376, 0.31, 0.159, 0.074, 0.035, 0.015, 0.007),
    (0.027, 0.074, 0.216, 0.377, 0.307, 0.154, 0.071, 0.031, 0.013),
    (0.007, 0.020, 0.073, 0.214, 0.372, 0.301, 0.149, 0.064, 0.027),
    (0.002, 0.005, 0.020, 0.073, 0.213, 0.366, 0.285, 0.132, 0.055),
    (0.0, 0.001, 0.005, 0.020, 0.073, 0.209, 0.345, 0.247, 0.113),
    (0.0, 0.0, 0.001, 0.005, 0.018, 0.066, 0.184, 0.297, 0.220),
    (0.0, 0.0, 0.0, 0.001, 0.004, 0.017, 0.062, 0.172, 0.267)))
RELIEF = np.array((
    (10.86, 5.73, 2.34, 0.68, 0.17, 0.04, 0.01, 0.0, 0.0),
    (5.92, 6.82, 4.49, 1.39, 0.34, 0.08, 0.02, 0.0, 0.0),
    (1.46, 2.91, 4.35, 2.51, 0.72, 0.17, 0.04, 0.01, 0.0),
    (0.24, 0.62, 1.63, 2.35, 1.29, 0.35, 0.08, 0.02, 0.0),
    (0.03, 0.09, 0.32, 0.84, 1.18, 0.64, 0.17, 0.04, 0.01),
    (0.0, 0.01, 0.05, 0.16, 0.41, 0.57, 0.30, 0.08, 0.02),
    (0.0, 0.0, 0.01, 0.02, 0.08, 0.20, 0.28, 0.14, 0.03),
    (0.0, 0.0, 0.0, 0.0, 0.01, 0.04, 0.09, 0.12, 0.06),
    (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.02, 0.04, 0.05)))


# ---------------------------------------------------------------- the table
@lru_cache(maxsize=1)
def table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def mixed(rows: list, shares: dict) -> dict:
    """Several rows as one, channel by channel: what lies between two measured surfaces. shares: {channel: a share for each row}."""
    def one(key, default, channel):
        return float(np.dot([row.get(key, default) for row in rows], shares[channel]))
    out = {c: np.dot(np.array([np.array(row.get(c, (0.0,) * OCTAVES)) * (row.get("grain", 1.0) if c == "normal" else 1.0) for row in rows]).T, shares[c]).tolist()
           for c in ("color", "roughness", "normal")}
    return {**out, **{key: one(key, default, "color") for key, default in (("chroma", 0.0), ("hue", 0.0), ("uneven", 0.5), ("stretch", 1.0))}}


def row_of(name: str | dict | None, material: str | None) -> dict:
    if isinstance(name, dict):
        parts = np.array([float(v) for v in name.values()]) / max(sum(map(float, name.values())), 1e-9)
        return mixed([row_of(n, None) for n in name], dict.fromkeys(CHANNELS, parts))
    rows, materials = table()["rows"], table()["materials"]
    for key in (name, materials.get(name), materials.get(material) if name is None else None):
        if key in rows:
            return rows[key]
    asked = f"\"of\": {name!r}" if name is not None else f"the material {material!r}" if material else "this layer (no material)"
    raise SystemExit(f"spectrum: library/spectra.json has no row for {asked}; set \"of\" to one of {', '.join(sorted(rows))}")


def numbers(values, name: str) -> tuple:
    if len(np.shape(values)) != 1 or len(values) != OCTAVES:
        raise SystemExit(f"spectrum: \"{name}\" needs {OCTAVES} numbers, one per octave from the finest (got {values!r})")
    return tuple(float(v) for v in values)


def resolve(detail: dict, material: str | None) -> dict:
    """{"color", "roughness", "normal", "hue"}: targets per octave of a detail spec, amounts included, and
    its "chroma", "uneven" and "stretch"."""
    given = {c: detail[c] for c in ("color", "roughness", "normal") if detail.get(c) is not None}
    known = detail.get("of") is not None or material in table()["materials"]
    row = row_of(detail.get("of"), material) if known or not given else {}
    if detail.get("from") is not None:
        age = detail.get("age", 1.0)
        age = {c: float(np.clip(age.get(c, 1.0) if isinstance(age, dict) else age, 0.0, 1.0)) for c in CHANNELS}
        row = mixed([row_of(detail["from"], None), row], {c: np.array([1.0 - v, v]) for c, v in age.items()})
    amount = detail.get("amount", 1.0)
    amounts = {c: float(amount.get(c, 1.0) if isinstance(amount, dict) else amount) for c in CHANNELS}
    out = {c: np.array(numbers(given.get(c, row.get(c, (0.0,) * OCTAVES)), c)) for c in ("color", "roughness", "normal")}
    for c in ("color", "roughness"):
        if c not in given:
            # Color and gloss stop at patches of about 60 texels. What a row has beyond that came from ageing,
            # shelter and handling, which follow the form and have layers of their own: as noise, with the
            # very same numbers, it made camouflage of the cardboard box and the ceramic pot.
            out[c][5] = min(out[c][5], 1.2 * np.median(out[c][:5]))
            out[c][6:] = 0.0
        out[c] *= amounts[c]
    if (mottle := float(detail.get("mottle", 1.0))) != 1.0:
        out["color"] = np.array([*out["color"][:3], *(out["color"][3:6] * mottle), 0.0, 0.0])
    out["normal"] *= amounts["normal"] * (1.0 if "normal" in given else row.get("grain", 1.0))
    one = lambda key, default: float(detail[key] if detail.get(key) is not None else row.get(key, default))
    # Color drift is measured from the second octave on; below it a photo has little of its own.
    out["hue"] = out["color"] * one("hue", 0.0) * amounts["hue"] * np.array([0.5] + [1.0] * (OCTAVES - 1))
    out["chroma"] = one("chroma", 0.0) * amounts["hue"]
    out["uneven"] = float(np.clip(one("uneven", 0.5), 0.0, 1.0))
    out["stretch"] = max(one("stretch", 1.0), 1.0)
    return out


# ---------------------------------------------------------------- what is there already
def _bands(planes: np.ndarray, weight: np.ndarray, sigmas, tile: int, first: np.ndarray | None = None) -> np.ndarray:
    """Median over tiles of the spread left between successive Gaussian blurs, for planes (n, h, w);
    texels of weight 0 do not count. The statistic library/spectra.json was measured with."""
    n, h, w = planes.shape
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None]
    decay = -2.0 * np.pi ** 2 * (fy ** 2 + fx ** 2)
    data, cover = np.fft.rfft2(planes * weight), np.fft.rfft2(weight)
    before, out = first if first is not None else planes, []
    margin = (h % tile) // 2
    rows, cols = (h - 2 * margin) // tile, (w - 2 * margin) // tile

    def tiles(image):
        inner = image[:, margin:margin + rows * tile, margin:margin + cols * tile]
        return inner.reshape(n, rows, tile, cols, tile).sum(axis=(2, 4)).reshape(n, -1)
    full = tiles(weight)
    good = full > 0.5 * tile * tile
    for sigma in sigmas:
        spread = np.exp(decay * sigma ** 2)
        blurred = np.fft.irfft2(data * spread, s=(h, w)) / np.maximum(np.fft.irfft2(cover * spread, s=(h, w)), 0.05)
        power = tiles((before - blurred) ** 2 * weight) / np.maximum(full, 1.0)
        out.append(float(np.sqrt(np.median(power[good]))) if good.any() else 0.0)
        before = blurred
    return np.array(out)


def present(maps: dict, ctx, area: np.ndarray) -> dict:
    """The detail a layer already has on `area`, per octave of a 2048 map, in the units of the table."""
    size = ctx.size
    shift = int(round(np.log2(2048.0 / size)))
    out = {c: np.zeros(OCTAVES) for c in CHANNELS}
    planes = {}
    slope = np.zeros((size, size), np.float32)
    if "height" in maps:
        steep = np.float32(getattr(ctx, "height_strength", 6.0) * size / 1024.0)
        slope -= (np.roll(maps["height"], -1, 1) - np.roll(maps["height"], 1, 1)) * steep
    for normal in (maps.get("normal"), ctx.mesh_normal()):  # the mesh's own normal map counts: it shows in the end
        if normal is not None:
            slope += normal[..., 0] / np.maximum(normal[..., 2], 0.05)
    sources = {"normal": slope, **{c: maps[c] for c in ("basecolor", "roughness") if c in maps}}
    # Fine octaves on up to 48 windows of the full map, large ones on the map shrunk 8 times.
    window, margin = 96, 16
    starts = [(y, x) for y in range(0, size - window + 1, 48) for x in range(0, size - window + 1, 48)]
    covered = [(float(area[y:y + window:4, x:x + window:4].mean()), y, x) for y, x in starts]
    best = [c for c in covered if c[0] > 0.97] or sorted(covered, reverse=True)[:16]
    pick = np.random.default_rng(5).permutation(len(best))[:48]
    cut = lambda data: np.stack([data[best[i][1]:best[i][1] + window, best[i][2]:best[i][2] + window] for i in pick])
    block = 8
    n = size // block
    mean = lambda data: data[:n * block, :n * block].reshape((n, block, n, block) + data.shape[2:]).mean(axis=(1, 3))
    small = mean(area.astype(np.float32))

    def views(data):
        shape = data.shape[2:]
        weighed = mean(data * area.reshape(area.shape + (1,) * len(shape)))
        return cut(data), (weighed / np.maximum(small, 1e-3).reshape(small.shape + (1,) * len(shape)))[None]
    for name, data in sources.items():
        near, far = views(np.asarray(data, np.float32))
        if name == "basecolor":
            near, far = to_lab(near), to_lab(far)
            planes["color"] = near[..., 0], far[..., 0]
            planes["a"], planes["b"] = (near[..., 1], far[..., 1]), (near[..., 2], far[..., 2])
        else:
            planes[name] = near * 100.0, far * 100.0
    fine, large = [0.6 * 2.0 ** k for k in range(4)], [0.6 * 2.0 ** k / block for k in range(4, 9)]
    weights_near, weights_far = cut(area).astype(np.float32), (small > 0.5).astype(np.float32)[None]
    found = {}
    for name, (near, far) in planes.items():
        spread = _bands(near, weights_near, fine, window - 2 * margin)
        blurred = [np.sqrt(max((0.6 * 8.0) ** 2 - (block ** 2 - 1) / 12.0, 0.01)) / block]  # the block mean is a blur too
        rest = _bands(far, weights_far, blurred + large, 8)[1:]
        found[name] = np.concatenate([spread, rest])
    if "a" in found:
        found["hue"] = np.sqrt(found["a"] ** 2 + found["b"] ** 2)
    for channel in CHANNELS:
        if channel in found:
            for k in range(OCTAVES):
                if 0 <= k - shift < len(found[channel]):
                    out[channel][k] = found[channel][k - shift]
    return out


# ---------------------------------------------------------------- weights
def _fit(response: np.ndarray, target: np.ndarray, fixed: np.ndarray, free: np.ndarray) -> np.ndarray:
    """Amplitudes >= 0 whose octaves add up (in energy) to the target in every band; the ones that
    are not free keep their value. Multiplicative updates: never negative, no solver needed."""
    energy, goal = response.T ** 2, np.maximum(target, 1e-9) ** 2
    w = np.where(free, goal.mean() / max(float(energy.mean()), 1e-12), fixed ** 2)
    if not free.any() or not np.any(target > 0):
        return np.sqrt(np.where(free, 0.0, w))
    total = np.maximum(energy.sum(0), 1e-12)
    for _ in range(3000):
        w = np.where(free, w * (energy.T @ (goal / np.maximum(energy @ w, 1e-15))) / total, w)
    return np.sqrt(w)


@lru_cache(maxsize=256)
def weights(target: tuple, shift: int, relief: bool) -> tuple:
    """(octave numbers, amplitudes) for a map `shift` octaves coarser than 2048. Octave 0 is one texel
    of a 2048 map; the first of the list is white noise, the others keep their weight at every size."""
    response = RELIEF if relief else BANDS
    goal = np.array(target)
    base = _fit(response[:OCTAVES, :OCTAVES], goal, np.zeros(OCTAVES), np.ones(OCTAVES, bool))
    numbers_ = np.arange(shift, OCTAVES)
    if shift == 0:
        return tuple(numbers_), tuple(base)
    if len(numbers_) < 1:
        return (), ()
    n = min(len(numbers_), len(response))  # a map finer than the table: its largest octaves are left as they are
    fixed = np.array([base[k] if k > max(shift, 0) else 0.0 for k in numbers_[:n]])
    free = numbers_[:n] <= max(shift, 0)
    scale = 2.0 ** -shift if relief else 1.0  # the slope strength grows with the size, the weight does not
    wanted = np.array([goal[max(k, 0)] for k in numbers_[:n]])
    fitted = _fit(response[:n, :n] * scale, wanted, fixed, free)
    return tuple(numbers_), tuple(np.concatenate([fitted, base[numbers_[n:]]]))


# ---------------------------------------------------------------- noise
@lru_cache(maxsize=64)
def _strengths(uneven: tuple) -> tuple:
    """(slope, level) of every octave: it is multiplied by level * (1 + slope * the sum of the larger octaves
    of the gathering noise) ** 8, close to an exponential, whose mean square is 1. uneven: spread of its
    logarithm, per octave from the finest up, then for the one below the finest."""
    count = len(uneven) - 1
    slope, level = np.zeros(count + 1), np.ones(count + 1)
    x = np.linspace(-5.0, 5.0, 2001)
    bell = np.exp(-0.5 * x * x) / np.exp(-0.5 * x * x).sum()
    for o, spread in enumerate(uneven):
        larger = count - 1 - o if o < count else count
        if larger > 0 and spread > 0.0:
            s = spread / 8.0
            slope[o] = s / (vtd_fast.GRADIENT_SD * np.sqrt(sum(DECAY ** (2 * m) for m in range(larger))))
            level[o] = 1.0 / np.sqrt(np.sum(bell * (1.0 + s * x) ** 16))
    return np.array(slope, np.float32), np.array(level, np.float32)


def octave_sums(points: np.ndarray, cells, numbers_, seed: int, mix: np.ndarray, uneven=None) -> tuple:
    """(sum over octaves of mix[channel, field, octave] * noise[field, octave] * strength[octave], (channels, N);
    the strength of the next finer octave, (N,)). The octaves go from the finest to the largest; their
    numbers choose the seeds. Every field is a gradient noise of its own, all from one hash per lattice
    corner. uneven: how much each octave gathers, see _strengths (None: not at all)."""
    points = np.ascontiguousarray(points, np.float32)
    cells = np.asarray(cells, np.float32)
    rotations = np.ascontiguousarray(NATURAL_ROTATIONS[[k % len(NATURAL_ROTATIONS) for k in numbers_]], np.float32)
    shifts = np.array([k * 17.31 for k in numbers_], np.float32)
    mixes = np.array([vtd_grunge._seedmix(seed + 101 * k) for k in numbers_], np.uint32)
    mix = np.ascontiguousarray(mix, np.float32)
    slope, level = _strengths(tuple(float(u) for u in uneven) if uneven is not None else (0.0,) * (len(cells) + 1))
    if vtd_fast.AVAILABLE:
        return vtd_fast.spectrum(points, cells, rotations, shifts, mixes, mix, slope, level, DECAY)
    out = np.zeros((mix.shape[0], len(points)), np.float32)
    run = np.zeros(len(points), np.float32)

    def strength(o):
        value = run * slope[o] + _F32(1.0)
        value = value * value
        value = value * value
        return value * value * level[o]
    for o in range(len(cells) - 1, -1, -1):
        inv = _F32(1.0) / cells[o]
        x, y, z = (points[:, c] * inv for c in range(3))
        r = rotations[o]
        q = [x * r[c, 0] + y * r[c, 1] + z * r[c, 2] + shifts[o] for c in range(3)]
        fl = [np.floor(v) for v in q]
        f = [v - w for v, w in zip(q, fl)]
        t = [v * v * v * (v * (v * _F32(6.0) - _F32(15.0)) + _F32(10.0)) for v in f]
        ix = [vtd_grunge._idx_u32(v) for v in fl]
        noise, corner = np.empty((FIELDS + 1, len(points)), np.float32), {}
        for dz in (0, 1):
            for dy in (0, 1):
                for dx in (0, 1):
                    d = (dx, dy, dz)
                    h = vtd_grunge._fmix(((ix[0] + np.uint32(dx)) * 0x8DA6B343) ^ ((ix[1] + np.uint32(dy)) * 0xD8163841)
                                         ^ ((ix[2] + np.uint32(dz)) * 0xCB1AB31F) ^ mixes[o])
                    g = [f[c] - _F32(d[c]) for c in range(3)]
                    corner[d] = [vtd_grunge._edge_dot(h >> np.uint32(28 - 4 * n), *g) for n in range(FIELDS + 1)]
        for n in range(FIELDS + 1):
            rows = [corner[0, dy, dz][n] + (corner[1, dy, dz][n] - corner[0, dy, dz][n]) * t[0] for dz in (0, 1) for dy in (0, 1)]
            low, high = rows[0] + (rows[1] - rows[0]) * t[1], rows[2] + (rows[3] - rows[2]) * t[1]
            noise[n] = low + (high - low) * t[2]
        if mix[:, :, o].any():
            power = strength(o)
            for c in range(mix.shape[0]):
                for n in range(mix.shape[1]):
                    out[c] += mix[c, n, o] * (noise[n] * power)
        run = run * _F32(DECAY) + noise[FIELDS]
    return out, strength(len(cells))


def white(index: np.ndarray, width: int, seed: int, mix: np.ndarray) -> np.ndarray:
    """The finest octave: independent values per texel (unit deviation), (channels, N). They depend on
    the texel and the seed only, so a layer limited to one part gets the same grain as a whole one."""
    rows, cols = np.divmod(index, width)
    h = vtd_grunge._fmix((rows.astype(np.uint32) * 0x8DA6B343) ^ (cols.astype(np.uint32) * 0xD8163841)
                         ^ np.uint32(vtd_grunge._seedmix(seed)))
    values = [(vtd_grunge._u(h, 40 + n) - _F32(0.5)) * _F32(np.sqrt(12.0)) for n in range(mix.shape[1])]
    return np.stack([sum(_F32(m) * v for m, v in zip(row, values)) for row in mix])


def shares(link) -> np.ndarray:
    """How much of three independent noises goes into color, roughness and relief, so that the pairs
    correlate as if each took link[c] of a common one: a triangular root of their correlations."""
    common = np.array(SIGN) * np.clip(np.array(link, np.float64), 0.0, 0.999)
    correlation = np.outer(common, common)
    np.fill_diagonal(correlation, 1.0)
    return np.linalg.cholesky(correlation)


def directions(direction: str, ctx, index: np.ndarray, asked: bool) -> np.ndarray | None:
    """Unit vectors (N, 3) along an axis of the object or the grain of its boards; None when the direction is the
    grain and there is no map of it (an error when asked for)."""
    if direction in AXES:
        return np.broadcast_to(np.eye(3, dtype=np.float32)[AXES[direction]], (len(index), 3))
    if direction == "limb":
        return ctx.limb()[2].reshape(-1, 3)[index]
    if direction != "grain":
        raise SystemExit(f"\"direction\": {direction!r}: use grain, limb, {', '.join(AXES)}")
    path = ctx.maps / "grain_dir.png"
    if not path.is_file():
        if asked:
            raise SystemExit(f"\"stretch\" along the grain needs {path} (vtd_prop.py build writes it); or set \"direction\"")
        return None
    along = (ctx._fit(read_float(path, True)) * 2.0 - 1.0).reshape(-1, 3)[index]
    along = along / np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-6)
    return vtd_grunge.board_directions(along, along)  # one per board: a noise squashed along a turning direction draws bars


def squashed(points: np.ndarray, stretch: float, direction: str, ctx, index: np.ndarray, asked: bool) -> np.ndarray | None:
    """The points with their distances along the direction divided by `stretch`, so that the noise comes out
    that much longer; None when there is no such direction (directions())."""
    if direction in AXES:
        points = points.copy()
        points[:, AXES[direction]] /= _F32(stretch)
        return points
    if direction == "limb":  # places in meters
        return ctx.limb()[0].reshape(-1, 3)[index] / np.array([stretch, 1.0, 1.0], np.float32)
    along = directions(direction, ctx, index, asked)
    if along is None:
        return None
    return (points - along * ((points * along).sum(axis=1, keepdims=True) * (1.0 - 1.0 / stretch))).astype(np.float32)


def finer(points: np.ndarray, first: int, spreads, seed: int, uneven: float = 0.5) -> np.ndarray:
    """Octaves first, first + 1, ... of a noise whose octave k has cells 2 ** -k wide, each with its spread, and
    marks that gather: here a cluster with crumbs around it, there nothing. The octaves keep their marks
    whatever the number asked for, so a coarser map shows the same ones."""
    count, larger = len(spreads), FARTHER if uneven > 0.0 else 0
    octaves = range(first + count - 1, first - 1 - larger, -1)
    mix = np.zeros((1, FIELDS, count + larger))
    mix[0, 0, :count] = np.array(spreads)[::-1] / vtd_fast.GRADIENT_SD
    return octave_sums(points, [2.0 ** -k for k in octaves], [32 - k for k in octaves], seed, mix, [uneven] * (count + larger + 1))[0][0]


def fields(targets: dict, ctx, area: np.ndarray, seed: int, link=LINK, uneven: float = 0.0, points: np.ndarray | None = None) -> dict:
    """{"color": L*, "roughness": 0-1, "normal": height, "hue": dE} swings on the texels of `area`.
    points: other places than the texels' own to read the noise at (squashed())."""
    size = ctx.size
    shift = int(round(np.log2(2048.0 / size)))
    index = np.flatnonzero(area.ravel())
    per_octave, numbers_ = [], ()
    for channel, factor in zip(CHANNELS, (1.0, 0.01, 0.01 * 6.0 / getattr(ctx, "height_strength", 6.0), 1.0)):
        numbers_, amplitudes = weights(tuple(targets[channel]), shift, channel == "normal")
        per_octave.append(np.array(amplitudes) * factor)
    if not numbers_ or not len(index):
        return {c: np.zeros(len(index), np.float32) for c in CHANNELS}
    mix = np.zeros((len(CHANNELS), FIELDS, len(numbers_)))
    mix[:3, :3] = shares(link)[:, :, None] * np.array(per_octave[:3])[:, None, :]
    mix[3, 3] = per_octave[3]
    # The finest octave is one value per texel, unless the marks are drawn out along a direction.
    first = 1 if points is None else 0
    octaves = [int(k) for k in numbers_[first:]] + [int(numbers_[-1]) + 1 + k for k in range(FARTHER if uneven > 0.0 else 0)]
    weigh = np.zeros((len(CHANNELS), FIELDS, len(octaves)))
    weigh[:, :, :len(numbers_) - first] = mix[:, :, first:] / vtd_fast.GRADIENT_SD
    texel = ctx.nominal_texel()
    gather = [uneven * GATHER[int(np.clip(k, 0, OCTAVES - 1))] for k in (*octaves, octaves[0] - 1)]
    out, strength = octave_sums(ctx.meters().reshape(-1, 3)[index] if points is None else points,
                                [CELL * 2.0 ** k * texel for k in octaves], octaves, seed, weigh, gather)
    if first:
        out = white(index, size, seed, mix[:, :, 0]) * strength + out
    return dict(zip(CHANNELS, out))


# ---------------------------------------------------------------- color
_TO_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
_TO_WHITE = _TO_XYZ / _TO_XYZ.sum(axis=1)[:, None]


def to_lab(rgb: np.ndarray) -> np.ndarray:
    """CIE L*a*b* (D65) of sRGB colors 0-1."""
    c = np.clip(np.asarray(rgb, np.float64), 0.0, 1.0)
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = linear @ _TO_WHITE.T
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    return np.stack([116.0 * f[..., 1] - 16.0, 500.0 * (f[..., 0] - f[..., 1]), 200.0 * (f[..., 1] - f[..., 2])], axis=-1)


def shift_color(rgb: np.ndarray, lightness: np.ndarray | None, drift: np.ndarray | None) -> np.ndarray:
    """sRGB colors (N, 3) moved by `lightness` (L*) and by `drift` (dE) along their own hue.

    Real surfaces vary along the hue they have, turned a little toward red (0 to 35 degrees on
    13 originals), hardly across it; two equal axes gave pink and green camouflage. A grey has
    no hue to drift along, so its share fades to 0.15."""
    to_xyz = _TO_WHITE.astype(np.float32)
    to_rgb = np.linalg.inv(_TO_WHITE).astype(np.float32)

    def part(a, b):
        c = np.clip(np.asarray(rgb[a:b], np.float32), 0.0, 1.0)
        linear = np.where(c <= 0.04045, c / _F32(12.92), ((c + _F32(0.055)) / _F32(1.055)) ** _F32(2.4))
        xyz = np.stack([linear[:, 0] * m[0] + linear[:, 1] * m[1] + linear[:, 2] * m[2] for m in to_xyz])
        f = np.where(xyz > 0.008856, np.cbrt(xyz), _F32(7.787) * xyz + _F32(16.0 / 116.0))
        fx, fy, fz = f
        if drift is not None:
            u, v = _F32(500.0) * (fx - fy), _F32(200.0) * (fy - fz)
            chroma = np.sqrt(u * u + v * v)
            safe = np.maximum(chroma, _F32(1e-6))
            turn = _F32(np.radians(15.0)) * v / safe  # toward red from yellow and from blue
            cos, sin = np.cos(turn), np.sin(turn)
            # own hue turned, plus a bit of warm yellow that only a near grey feels
            du, dv = u * cos + v * sin + _F32(0.85), v * cos - u * sin + _F32(1.81)
            step = drift[a:b] * np.minimum(_F32(1.0), _F32(0.15) + chroma / _F32(18.0))
            most = _F32(0.6) * chroma + _F32(0.3)  # paler, never past grey into the opposite color
            step = np.where(step < 0.0, most * np.expm1(np.minimum(step / most, _F32(0.0))), step)
            step = step / np.maximum(np.sqrt(du * du + dv * dv), _F32(1e-6))
            fx, fz = fx + step * du / _F32(500.0), fz - step * dv / _F32(200.0)
        if lightness is not None:
            light = np.maximum(lightness[a:b] / _F32(116.0), _F32(16.0 / 116.0) - fy)
            fx, fy, fz = fx + light, fy + light, fz + light
        f = np.stack([fx, fy, fz])
        xyz = np.where(f > 6.0 / 29.0, f * f * f, (f - _F32(16.0 / 116.0)) / _F32(7.787))
        linear = np.stack([xyz[0] * m[0] + xyz[1] * m[1] + xyz[2] * m[2] for m in to_rgb], axis=1)
        linear = np.clip(linear, 0.0, 1.0)
        return np.where(linear <= 0.0031308, linear * _F32(12.92), _F32(1.055) * linear ** _F32(1.0 / 2.4) - _F32(0.055)).astype(np.float32)
    steps = range(0, len(rgb), 1 << 16)
    parts = vtd_fast.run_all([lambda a=a: part(a, a + (1 << 16)) for a in steps])
    return np.concatenate(parts) if parts else np.zeros((0, 3), np.float32)


# ---------------------------------------------------------------- the detail
def apply(maps: dict, detail: dict, ctx, area: np.ndarray, material: str | None = None, where: np.ndarray | None = None) -> None:
    """Adds the grain to the channels a layer has, in place, on the texels of `area`, faded by `where`."""
    unknown = set(detail) - set(KEYS)
    if unknown:
        raise SystemExit(f"spectrum detail: unknown keys {sorted(unknown)}; it takes {', '.join(KEYS[1:])}")
    row, seed = resolve(detail, material), int(detail.get("seed", 0))
    targets = {c: row[c] for c in CHANNELS}
    index = np.flatnonzero(area.ravel())
    if not len(index):
        return
    if detail.get("top_up", True):
        have = present(maps, ctx, area)
        targets = {c: np.sqrt(np.maximum(t ** 2 - have[c] ** 2, 0.0)) for c, t in targets.items()}
    points = None
    if row["stretch"] > 1.0:
        points = squashed(ctx.meters().reshape(-1, 3)[index], row["stretch"], detail.get("direction", "grain"), ctx, index,
                          detail.get("stretch") is not None)
    swing = fields(targets, ctx, area, seed, detail.get("link", LINK), row["uneven"], points)
    if where is not None:
        fade = where.ravel()[index]
        swing = {channel: values * fade for channel, values in swing.items()}
    drift = swing["hue"] + _F32(row["chroma"]) * swing["color"]
    if "basecolor" in maps and (targets["color"].any() or targets["hue"].any()):
        color = maps["basecolor"].reshape(-1, 3)
        color[index] = shift_color(color[index], swing["color"], drift if targets["hue"].any() or row["chroma"] else None)
    if "roughness" in maps and targets["roughness"].any():
        rough = maps["roughness"].reshape(-1)
        rough[index] = np.clip(rough[index] + swing["roughness"], 0.0, 1.0)
    if "height" in maps and targets["normal"].any():
        maps["height"].reshape(-1)[index] += swing["normal"]
