"""Relief that a mold repeats around an axis: the tread and the side walls of a tire, a roller, a knurled knob, a ribbed cap.

A game mesh leaves these grooves out, and no noise can stand in for them: the eye counts them. A pattern is a list of strokes,
each drawn a whole number of times around the axis, in space, so no UV seam cuts it. library/molded.json holds the
ready ones; a recipe can also write its own strokes in place of a name.

A stroke: {"points": [[along, across, deep], ...], "times": 24, "width_mm": 4.5, "on": "tread"}

  points    along 0-1 of one repeat (it may leave 0-1), across the band, and how deep the groove is there, 0-1 (1 when left out):
            on the tread -1 is one shoulder, 0 the middle and 1 the other; on a side wall 0 is the inner rim and 1 the shoulder.
            [[0, 0.4], [1, 0.4]] is a ring; [[0.5, 0.1], [0.5, 0.2]] with "times" 700 is a band of fine teeth
  times     repeats around the axis
  width_mm  of the groove, on a wheel 0.6 m across; it scales with the wheel
  on        "tread" (what faces away from the axis) or "side" (what faces along it)
  mirror    also on the other half of the tread, "shift" of a repeat further (0.5)
  raised    true: a rib that stands out, not a groove
"""

from __future__ import annotations

import functools
import json
from pathlib import Path

import numpy as np

TABLE = Path(__file__).resolve().parent.parent / "library" / "molded.json"
KEYS = ("points", "times", "width_mm", "on", "mirror", "shift", "raised")
SHOULDER = 0.5  # a tread ends where the surface leans 63 degrees away from it
WHEEL_M = 0.6  # the wheel the widths of the table are written for


@functools.lru_cache(maxsize=1)
def table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))["patterns"]


def strokes(pattern) -> list:
    """The strokes of a pattern: a name of library/molded.json, several names, or strokes written out. Mirrored ones come twice."""
    if pattern in (None, "", "none"):
        return []
    out = []
    for one in pattern if isinstance(pattern, list) else [pattern]:
        if isinstance(one, str):
            if one not in table():
                raise SystemExit(f'no molded pattern {one!r}: use {", ".join(table())}, or a list of strokes (tools/vtd_molded.py)')
            out += strokes(table()[one]["strokes"])
            continue
        unknown = sorted(set(one) - set(KEYS))
        if unknown or not one.get("points"):
            raise SystemExit(f'a molded stroke needs "points" and takes {", ".join(KEYS)}' + (f', not {", ".join(unknown)}' if unknown else ""))
        points = np.array([[*p, 1.0][:3] for p in one["points"]], np.float64)
        out.append({"times": 1, "width_mm": 4.0, "on": "tread", "raised": False, **one, "points": points})
        if one.get("mirror"):
            out.append({**out[-1], "points": points * (1, -1, 1) + (float(one.get("shift", 0.5)), 0, 0)})
    return out


def strokes_key(drawn: list) -> list:
    """The strokes as plain values, for the name of a stored mask."""
    return [{**stroke, "points": np.round(stroke["points"], 5).tolist()} for stroke in drawn]


def frame(extent, axis="short", center=(0.5, 0.5, 0.5)) -> tuple[np.ndarray, np.ndarray]:
    """(center in meters, unit axis) of a round thing: its axis is the shortest side of its bounding box unless told otherwise."""
    extent = np.asarray(extent, np.float64)
    names = {"x": 0, "up": 1, "depth": 2, "short": int(np.argmin(extent)), "long": int(np.argmax(extent))}
    if isinstance(axis, str) and axis not in names:
        raise SystemExit(f'"axis" is {", ".join(names)} or [x, up, depth], not {axis!r}')
    way = np.eye(3)[names[axis]] if isinstance(axis, str) else np.asarray(axis, np.float64)
    return np.asarray(center, np.float64) * extent, way / np.linalg.norm(way)


def unroll(places: np.ndarray, normals: np.ndarray, center: np.ndarray, axis: np.ndarray, tread: float | None = None,
           side: tuple | None = None) -> dict:
    """Every place in the coordinates of the pattern: "turn" 0-1 around the axis, "radius" in meters, "on" (1 tread, 2 side wall, 0
    neither: what faces the axis or the middle), "across" and "scale", the meters that 1 of "across" is long.

    The bands are read from the form: the tread reaches as far as what faces outward does, a side wall from its inner rim to
    the shoulder. `tread` (half its width in meters) and `side` (its two radii) set them by hand, for a tire on its rim."""
    way = places - center
    height = way @ axis
    flat = way - height[:, None] * axis
    radius = np.linalg.norm(flat, axis=1)
    first = np.eye(3)[int(np.argmin(np.abs(axis)))]
    first = first - (first @ axis) * axis
    first /= np.linalg.norm(first)
    turn = np.arctan2(flat @ np.cross(axis, first), flat @ first) / (2.0 * np.pi) % 1.0
    outward = (normals * flat).sum(1) / np.maximum(radius, 1e-9)
    along = (normals @ axis) * np.sign(height)
    tread_side = outward >= SHOULDER * along  # the pattern goes on round the shoulder
    on = np.where(tread_side & (outward > 0.3), 1, np.where(~tread_side & (along > 0.35), 2, 0))
    most = float(np.percentile(radius[on == 1], 99)) if (on == 1).any() else float(radius.max(initial=1e-6))
    on = np.where((on == 1) & (radius < 0.85 * most), 0, on)  # the edge of an inner rim faces outward too
    if tread is None:
        tread = float(np.percentile(np.abs(height[on == 1]), 99.5)) if (on == 1).any() else 1.0
    if side is None:
        side = tuple(np.percentile(radius[on == 2], (0.5, 99.5))) if (on == 2).any() else (0.0, 1.0)
    span = max(float(side[1]) - float(side[0]), 1e-6)
    across = np.where(on == 2, (radius - side[0]) / span, height / max(tread, 1e-6))
    return {"turn": turn, "radius": radius, "on": on, "across": across, "scale": np.where(on == 2, span, tread), "most": most}


def carve(where: dict, drawn: list, wall: float, texel: float) -> tuple[np.ndarray, np.ndarray]:
    """(grooves, ribs) at every place of unroll(), 0-1: how deep it is carved and how far it stands out. `wall` is how wide the slope
    between the top and the floor is, `texel` the size of a texel, both in meters."""
    shape = where["turn"].shape
    out = [np.zeros(shape, np.float32), np.zeros(shape, np.float32)]
    size = 2.0 * where["most"] / WHEEL_M
    for stroke in drawn:
        points, times = stroke["points"], max(1, int(round(stroke["times"])))
        half = 0.0005 * float(stroke["width_mm"]) * size
        slope = max(min(wall, half), 0.75 * texel)
        reach = (half + slope + texel) / max(float(where["scale"].min(initial=1.0)), 1e-6)
        low, high = points[:, 1].min() - reach, points[:, 1].max() + reach
        near = np.flatnonzero((where["on"] == (2 if stroke["on"] == "side" else 1)) & (where["across"] >= low) & (where["across"] <= high))
        if not len(near):
            continue
        cell = where["turn"][near] * times % 1.0
        length = 2.0 * np.pi * where["radius"][near] / times  # meters of one repeat, here
        across, scale = where["across"][near], where["scale"][near]
        best = np.zeros(len(near), np.float32)
        for a, b in zip(points[:-1], points[1:]) if len(points) > 1 else [(points[0], points[0])]:
            for lap in range(int(np.floor(-points[:, 0].max())), int(np.ceil(2.0 - points[:, 0].min()))):
                ax, bx = (a[0] + lap - cell) * length, (b[0] + lap - cell) * length
                close = np.flatnonzero((np.minimum(ax, bx) <= half + slope) & (np.maximum(ax, bx) >= -half - slope))
                if not len(close):
                    continue
                ax, bx, ay, by = ax[close], bx[close], (a[1] - across[close]) * scale[close], (b[1] - across[close]) * scale[close]
                wx, wy = bx - ax, by - ay
                part = np.clip(-(ax * wx + ay * wy) / np.maximum(wx * wx + wy * wy, 1e-15), 0.0, 1.0)
                gap = np.hypot(ax + part * wx, ay + part * wy)
                deep = np.clip((half + 0.5 * slope - gap) / slope, 0.0, 1.0) * (a[2] + part * (b[2] - a[2]))
                best[close] = np.maximum(best[close], deep)
        kind = out[1 if stroke["raised"] else 0]
        kind[near] = np.maximum(kind[near], best)
    return out[0], out[1]


def repeats(values: np.ndarray, where: dict, bins: int = 2048, rows: int = 24) -> tuple[float, int]:
    """(share, times): how much of the fine change of `values` round the axis comes back a whole number of times, and that number.
    A tread gives 0.3 and more, stains and grain next to nothing. `where` comes from unroll()."""
    power = np.zeros(bins // 2 + 1)
    for on in (1, 2):
        low = -1.0 if on == 1 else 0.0
        row = np.floor((where["across"] - low) / (1.0 - low) * rows).astype(np.int64)
        here = (where["on"] == on) & (row >= 0) & (row < rows)
        cell = row[here] * bins + (where["turn"][here] * bins).astype(np.int64) % bins
        count = np.bincount(cell, minlength=rows * bins).reshape(rows, bins)
        total = np.bincount(cell, values[here], minlength=rows * bins).reshape(rows, bins)
        full = (count > 0).mean(1) > 0.8
        if bins > 512 and not full.any() and here.any():  # a small or coarse map
            return repeats(values, where, bins // 2, rows)
        if not full.any():
            continue
        count, total = count[full], total[full]
        mean = total.sum(1, keepdims=True) / count.sum(1, keepdims=True)
        line = np.where(count > 0, total / np.maximum(count, 1), mean) - mean
        power += (np.abs(np.fft.rfft(line, axis=1)) ** 2).sum(0)
    power[:12] = 0.0  # a sun side and a dirty foot are not a pattern
    if power.sum() <= 0.0:
        return 0.0, 0
    times = np.arange(12, bins // 8)
    share = np.array([power[n::n].sum() for n in times]) / power.sum()
    share = (share - 1.0 / times) / (1.0 - 1.0 / times)  # what any noise gives
    best = int(np.argmax(share))
    return float(share[best]), int(times[best])
