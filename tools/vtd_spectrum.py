"""The "spectrum" detail: grain with the energy a real surface has at every size, from one seed.

A scanned surface carries about as much detail in every octave from one texel to a hundred; a mottle
plus white noise has it at the two ends only and reads as clouds with salt on them. And the marks of
a real surface show in every channel at once: a darker fleck is rougher and a little lower. So one
set of noises drives the three channels, each octave weighted from what was measured on an original
(library/spectra.json).

  {"source": "spectrum", "of": "brass", "seed": 3}

  of          a row of library/spectra.json, or a material of the library. Default: the layer's
              own "material"
  amount      1 = as measured, or per channel {"color": 1, "roughness": 1, "normal": 0.5, "hue": 1}
  color       eight numbers instead of the row's: L* per octave (finest first, see spectra.json)
  roughness   the same, x 100
  normal      the same for the tangent x of the normal map, x 100; it goes into the height
  hue         drift along the color's own hue, as a share of the L* values (0 = none)
  top_up      true (default): only what the layer lacks is added. The layer's own detail is measured first,
              octave by octave, so a scan or a rich material gets little and a flat fill everything
  uneven      0-1, how much the grain comes and goes over the surface (0.25; the originals 0.15 to 0.4)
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
from vtd_image import NATURAL_ROTATIONS  # noqa: E402

TABLE = Path(__file__).resolve().parent.parent / "library" / "spectra.json"
KEYS = ("source", "of", "amount", "color", "roughness", "normal", "hue", "top_up", "uneven", "link", "seed")
CHANNELS = ("color", "roughness", "normal", "hue")
OCTAVES = 8
# Measured between 2 and 16 texels on the originals: L* against roughness -0.6, L* against height +0.24
# to +0.62, roughness against height -0.30 to -0.75. A darker mark is rougher and lower. The relief
# grows with the size of an octave and the color does not, which costs their pairs half of the link.
LINK = (0.7, 0.87, 0.75)
SIGN = (1.0, -1.0, 1.0)
CELL = 1.35  # octave k is gradient noise with cells of CELL * 2^k texels; the finest one is white noise
FIELDS = 4  # three noises mixed into color, roughness and relief, one for the hue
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


def row_of(name: str | None, material: str | None) -> dict:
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
    """{"color", "roughness", "normal", "hue"}: targets per octave of a detail spec, amounts included."""
    given = {c: detail[c] for c in ("color", "roughness", "normal") if detail.get(c) is not None}
    known = detail.get("of") is not None or material in table()["materials"]
    row = row_of(detail.get("of"), material) if known or not given else {}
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
    out["normal"] *= amounts["normal"]
    ratio = float(detail["hue"] if detail.get("hue") is not None else row.get("hue", 0.0))
    # Color drift is measured from the second octave on; below it a photo has little of its own.
    out["hue"] = out["color"] * ratio * amounts["hue"] * np.array([0.5] + [1.0] * (OCTAVES - 1))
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
        slope -= (np.roll(maps["height"], -1, 1) - np.roll(maps["height"], 1, 1)) * np.float32(getattr(ctx, "height_strength", 6.0) * size / 1024.0)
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
def octave_sums(points: np.ndarray, cells, numbers_, seed: int, mix: np.ndarray) -> np.ndarray:
    """Sum over octaves of mix[channel, field, octave] * noise[field, octave], (channels, N).
    Every field is a gradient noise of its own, all from one hash per lattice corner."""
    points = np.ascontiguousarray(points, np.float32)
    cells = np.asarray(cells, np.float32)
    rotations = np.ascontiguousarray(NATURAL_ROTATIONS[[k % len(NATURAL_ROTATIONS) for k in numbers_]], np.float32)
    shifts = np.array([k * 17.31 for k in numbers_], np.float32)
    mixes = np.array([vtd_grunge._seedmix(seed + 101 * k) for k in numbers_], np.uint32)
    mix = np.ascontiguousarray(mix, np.float32)
    if vtd_fast.AVAILABLE:
        return vtd_fast.spectrum(points, cells, rotations, shifts, mixes, mix)
    out = np.zeros((mix.shape[0], len(points)), np.float32)
    for o in range(len(cells)):
        inv = _F32(1.0) / cells[o]
        x, y, z = (points[:, c] * inv for c in range(3))
        r = rotations[o]
        q = [x * r[c, 0] + y * r[c, 1] + z * r[c, 2] + shifts[o] for c in range(3)]
        fl = [np.floor(v) for v in q]
        f = [v - w for v, w in zip(q, fl)]
        t = [v * v * v * (v * (v * _F32(6.0) - _F32(15.0)) + _F32(10.0)) for v in f]
        ix = [vtd_grunge._idx_u32(v) for v in fl]
        noise, corner = np.empty((mix.shape[1], len(points)), np.float32), {}
        for dz in (0, 1):
            for dy in (0, 1):
                for dx in (0, 1):
                    d = (dx, dy, dz)
                    h = vtd_grunge._fmix(((ix[0] + np.uint32(dx)) * 0x8DA6B343) ^ ((ix[1] + np.uint32(dy)) * 0xD8163841)
                                         ^ ((ix[2] + np.uint32(dz)) * 0xCB1AB31F) ^ mixes[o])
                    g = [f[c] - _F32(d[c]) for c in range(3)]
                    corner[d] = [vtd_grunge._edge_dot(h >> np.uint32(28 - 4 * n), *g) for n in range(mix.shape[1])]
        for n in range(mix.shape[1]):
            rows = [corner[0, dy, dz][n] + (corner[1, dy, dz][n] - corner[0, dy, dz][n]) * t[0] for dz in (0, 1) for dy in (0, 1)]
            low, high = rows[0] + (rows[1] - rows[0]) * t[1], rows[2] + (rows[3] - rows[2]) * t[1]
            noise[n] = low + (high - low) * t[2]
        for c in range(mix.shape[0]):
            for n in range(mix.shape[1]):
                out[c] += mix[c, n, o] * noise[n]
    return out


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


def fields(targets: dict, ctx, area: np.ndarray, seed: int, link=LINK) -> dict:
    """{"color": L*, "roughness": 0-1, "normal": height, "hue": dE} swings on the texels of `area`."""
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
    out = white(index, size, seed, mix[:, :, 0])
    if len(numbers_) > 1:
        texel = ctx.nominal_texel()
        cells = [CELL * 2.0 ** k * texel for k in numbers_[1:]]
        out += octave_sums(ctx.meters().reshape(-1, 3)[index], cells, numbers_[1:], seed, mix[:, :, 1:] / vtd_fast.GRADIENT_SD)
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
            step = np.where(step < 0.0, most * np.expm1(np.minimum(step / most, _F32(0.0))), step) / np.maximum(np.sqrt(du * du + dv * dv), _F32(1e-6))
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
    targets, seed = resolve(detail, material), int(detail.get("seed", 0))
    index = np.flatnonzero(area.ravel())
    if not len(index):
        return
    if detail.get("top_up", True):
        have = present(maps, ctx, area)
        targets = {c: np.sqrt(np.maximum(t ** 2 - have[c] ** 2, 0.0)) for c, t in targets.items()}
    swing = fields(targets, ctx, area, seed, detail.get("link", LINK))
    fade = None if where is None else where.ravel()[index]
    uneven = float(np.clip(detail.get("uneven", 0.25), 0.0, 1.0))
    if uneven:
        patches = octave_sums(ctx.meters().reshape(-1, 3)[index], [180.0 * ctx.nominal_texel()], (8,), seed + 7,
                              np.full((1, 1, 1), uneven / vtd_fast.GRADIENT_SD, np.float32))[0]
        fade = np.exp(patches) if fade is None else fade * np.exp(patches)
    if fade is not None:
        swing = {channel: values * fade for channel, values in swing.items()}
    if "basecolor" in maps and (targets["color"].any() or targets["hue"].any()):
        color = maps["basecolor"].reshape(-1, 3)
        color[index] = shift_color(color[index], swing["color"], swing["hue"] if targets["hue"].any() else None)
    if "roughness" in maps and targets["roughness"].any():
        rough = maps["roughness"].reshape(-1)
        rough[index] = np.clip(rough[index] + swing["roughness"], 0.0, 1.0)
    if "height" in maps and targets["normal"].any():
        maps["height"].reshape(-1)[index] += swing["normal"]
