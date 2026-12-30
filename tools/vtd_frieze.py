"""Ornament that repeats along a straight molding or round a rectangular frame: leaves, beads, egg and dart, rope.

A game mesh leaves the small carving out and has it in the normal map only, and no noise can stand in for it: the eye counts it (as on
a tire, vtd_molded.py). An ornament is a list of bumps in one repeat; library/friezes.json holds the ready ones. It is drawn in space, so
no UV seam cuts it, and a whole number of repeats goes on every side.

A frieze: {"pattern": "leaf_bead", "inner": [0.304, 0.33], "width_m": 0.018}

  pattern   a name of library/friezes.json, or a list of bumps of your own: [{"at": [along, across], "size": [along, across], "turn", "height"}]
  inner     round a frame: how far the inner edge of the band lies from "center", as shares of the object's size in the two directions
            of its plane ([x, up] when it faces "depth"). For a straight molding give "along" and "at" in its place
  along     "x", "up" or "depth": the molding runs this way, and "at" is where its band begins: {"across": "up", "from": 0.82}
  width_m   of the band, in meters
  repeat_m  length of one repeat; default the usual one of the pattern. It is stretched a little so that whole ones fit
  facing    the axis that the front looks along ("depth"): only what faces that way within 75 degrees is carved
  center    of the frame, 0-1 (default the middle)
"""

from __future__ import annotations

import functools
import json
from pathlib import Path

import numpy as np

TABLE = Path(__file__).resolve().parent.parent / "library" / "friezes.json"
KEYS = ("pattern", "inner", "along", "at", "width_m", "repeat_m", "facing", "center")
AXES = {"x": 0, "up": 1, "depth": 2}
GROOVE, SHADE = 0.09, 0.09  # how far dirt reaches from the borders of the band and from the foot of a bump, in widths of the band


@functools.lru_cache(maxsize=1)
def table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))["friezes"]


def read(frieze) -> dict | None:
    """A frieze with every key filled in, or None where there is none; stops with a word on what is wrong."""
    if frieze in (None, "", "none"):
        return None
    unknown = sorted(set(frieze) - set(KEYS)) if isinstance(frieze, dict) else ["it is not an object"]
    if unknown:
        raise SystemExit(f'a frieze takes {", ".join(KEYS)}, not {", ".join(unknown)}')
    pattern = frieze.get("pattern", "leaf_bead")
    if isinstance(pattern, str) and pattern not in table():
        raise SystemExit(f'no frieze {pattern!r}: use {", ".join(table())}, or a list of bumps (tools/vtd_frieze.py)')
    if not frieze.get("width_m") or ("inner" in frieze) == ("along" in frieze):
        raise SystemExit('a frieze needs "width_m", and "inner" (round a frame) or "along" with "at" (a straight molding)')
    own = table()[pattern] if isinstance(pattern, str) else {"repeat": 1.0, "bumps": pattern}
    out = {"facing": "depth", "center": [0.5, 0.5, 0.5], "repeat_m": own["repeat"] * float(frieze["width_m"]), **frieze, "bumps": own["bumps"]}
    for key in ("facing", "along"):
        if key in out and out[key] not in AXES:
            raise SystemExit(f'a frieze\'s "{key}" is "x", "up" or "depth", not {out[key]!r}')
    if "along" in out and not {"across", "from"} <= set(out.get("at") or {}):
        raise SystemExit('a straight frieze needs "at": {"across": "up", "from": 0.82}, where its band begins')
    return out


def band(places: np.ndarray, extent, frieze: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(along, across, length) of every place (meters): along counts repeats, across is 0-1 in the band, length is one repeat in meters."""
    extent, width = np.asarray(extent, np.float64), float(frieze["width_m"])
    if "along" in frieze:
        run, side = AXES[frieze["along"]], AXES[frieze["at"]["across"]]
        whole = float(extent[run])
        times = max(1, round(whole / float(frieze["repeat_m"])))
        across = (places[:, side] - float(frieze["at"]["from"]) * extent[side]) / width
        return places[:, run] / whole * times, across, np.full(len(places), whole / times)
    first, second = (axis for axis in range(3) if axis != AXES[frieze["facing"]])
    center = np.asarray(frieze["center"], np.float64) * extent
    way = places - center
    inner = np.asarray(frieze["inner"], np.float64) * extent[[first, second]]
    out = np.abs(way[:, [first, second]]) - inner
    upright = out[:, 0] > out[:, 1]  # the left and right sides; they meet the others in a miter
    whole = 2.0 * (np.where(upright, inner[1], inner[0]) + 0.5 * width)
    times = np.maximum(1, np.round(whole / float(frieze["repeat_m"])))
    along = (np.where(upright, way[:, second], way[:, first]) / whole + 0.5) * times
    return along, out.max(1) / width, whole / times


def carve(places: np.ndarray, normals: np.ndarray, extent, frieze: dict) -> tuple[np.ndarray, np.ndarray]:
    """(height, foot), both 0-1, at every place: how far the ornament stands out of the band's floor, and where dirt stays: at the foot of
    the bumps and in the two grooves the band lies between. Halfway to the next bump the floor is wiped and open again."""
    along, across, length = band(np.asarray(places, np.float64), extent, frieze)
    width, cell = float(frieze["width_m"]), along % 1.0
    inside = (across >= 0.0) & (across <= 1.0) & (np.abs(normals[:, AXES[frieze["facing"]]]) > 0.26)
    height, foot = np.zeros(len(places), np.float32), np.zeros(len(places), np.float32)
    near = np.flatnonzero(inside)
    foot[near] = np.clip(1.0 - np.minimum(across[near], 1.0 - across[near]) / GROOVE, 0.0, 1.0)
    for bump in frieze["bumps"]:
        turn = np.radians(float(bump.get("turn", 0.0)))
        for lap in (-1, 0, 1):
            x = (cell[near] - float(bump["at"][0]) - lap) * length[near] / width
            y = across[near] - float(bump["at"][1])
            s, t = x * np.cos(turn) + y * np.sin(turn), y * np.cos(turn) - x * np.sin(turn)
            out = np.hypot(s / float(bump["size"][0]), t / float(bump["size"][1]))  # 1 on the outline
            height[near] = np.maximum(height[near], float(bump.get("height", 1.0)) * np.sqrt(np.maximum(1.0 - out * out, 0.0)))
            foot[near] = np.maximum(foot[near], np.clip(1.0 - (out - 1.0) * min(bump["size"]) / SHADE, 0.0, 1.0))
    return height, foot * (1.0 - np.minimum(height / 0.35, 1.0))
