"""The object materials are judged on, a rounded box beside a cylinder: its maps and a small renderer.

  python tools/vtd_swatch.py maps OUT [--size 2048] [--scale 1]      the maps bake_mesh_maps.py would write
  python tools/vtd_swatch.py wrap TEXTURES OUT --meters 1.0          a tiling texture or a crop of one, on it
  python tools/vtd_swatch.py render TEX OUT.png [--view whole] [--light day]

A flat plate hides what a material does at an edge, on another face or across a highlight. The box is
30 x 20 x 20 cm with 8 mm edges, the cylinder 14 cm wide and as high; both share one map (0.4 mm per texel
at 2048). "--scale 0.35" makes the 10 cm object, 6 the 2 m one.

The renderer needs neither Blender nor a GPU: the shapes are exact, light comes from a painted studio
through the same GGX lobe an engine uses, and 0.5 megapixels take two seconds. Every texture set gets the
same light and camera, so pictures of an original and of a material can stand side by side.
  day   soft key light from the left over a grey sky: color, gloss, how a highlight breaks
  low   lights that graze the object from beside and behind: relief and gloss, hardly any color
  whole the object; close: 12 cm of the box, a corner with three faces; round: 12 cm of the cylinder
"""

from __future__ import annotations

import argparse
import json
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vtd_image import read_float, resize_tileable, sample_wrap, to_8bit, write_png16  # noqa: E402
from vtd_maps import find_map, grow  # noqa: E402

# Everything in meters at scale 1, in the maps' own frame: x to the right, up, and toward the front.
BOX = {"centre": (-0.09, 0.10, 0.0), "half": (0.15, 0.10, 0.10), "edge": 0.008}
ROUND = {"centre": (0.17, 0.10, 0.0), "radius": 0.07, "half": 0.10, "edge": 0.004}
LOW, HIGH = np.array((-0.24, 0.0, -0.10)), np.array((0.24, 0.20, 0.10))
SIDE = 0.82  # of the UV square
GAP = 0.006
VIEWS = {  # what the camera looks at, from where (degrees to the right of the front, over the horizon), width of the picture
    "whole": ((0.0, 0.092, 0.0), -30.0, 22.0, 0.52),
    "close": ((-0.205, 0.165, 0.085), -36.0, 24.0, 0.12),
    "round": ((0.17, 0.155, 0.02), -30.0, 20.0, 0.17),
}
LIGHTS = ("day", "low")


# ---------------------------------------------------------------- shape
def _arc(s: np.ndarray, half: float, edge: float) -> tuple[np.ndarray, np.ndarray]:
    """(place of the inner corner, angle round the edge) at the distance s along a side from its middle."""
    flat = half - edge
    return np.clip(s, -flat, flat), np.sign(s) * np.maximum(np.abs(s) - flat, 0.0) / edge


def _face(normal, along, up):
    """A face of the box: its island's local meters -> (points, normals)."""
    n, a, b = (np.array(v, np.float64) for v in (normal, along, up))
    half, edge, centre = np.array(BOX["half"]), BOX["edge"], np.array(BOX["centre"])
    ha, hb, hn = (float(np.abs(v) @ half) for v in (a, b, n))

    def at(s, t):
        cs, ts = _arc(s, ha, edge)
        ct, tt = _arc(t, hb, edge)
        d = np.stack([np.tan(ts), np.tan(tt), np.ones_like(s)], -1)
        d /= np.linalg.norm(d, axis=-1, keepdims=True)
        out = d[..., :1] * a + d[..., 1:2] * b + d[..., 2:] * n
        return centre + cs[..., None] * a + ct[..., None] * b + (hn - edge) * n + edge * out, out
    reach = edge * np.pi / 4 - edge
    return at, ha + reach, hb + reach


def _wall():
    r, half, edge, centre = ROUND["radius"], ROUND["half"], ROUND["edge"], np.array(ROUND["centre"])

    def at(s, t):
        ct, tt = _arc(t, half, edge)
        angle = s / r
        ring = np.stack([np.sin(angle), np.zeros_like(s), np.cos(angle)], -1)
        up = np.array((0.0, 1.0, 0.0))
        out = ring * np.cos(tt)[..., None] + up * np.sin(tt)[..., None]
        return centre + ring * (r - edge) + ct[..., None] * up + edge * out, out
    return at, np.pi * r, half + edge * np.pi / 4 - edge


def _cap(sign: float):
    r, half, edge, centre = ROUND["radius"], ROUND["half"], ROUND["edge"], np.array(ROUND["centre"])
    n, a, b = np.array((0.0, sign, 0.0)), np.array((1.0, 0.0, 0.0)), np.array((0.0, 0.0, -sign))

    def at(s, t):
        rho = np.hypot(s, t)
        ring = (s[..., None] * a + t[..., None] * b) / np.maximum(rho, 1e-9)[..., None]
        c, turn = _arc(rho, r, edge)
        out = ring * np.sin(turn)[..., None] + n * np.cos(turn)[..., None]
        return centre + (half - edge) * n + ring * c[..., None] + edge * out, out
    reach = r + edge * np.pi / 4 - edge
    return at, reach, reach


def islands() -> list:
    """[(name, corner x, corner y, half width, half height, shape, is a disc)] in meters of the UV square, y down."""
    x, y, z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
    neg = lambda v: tuple(-c for c in v)
    rows = [[("front", _face(z, x, y)), ("top", _face(y, x, neg(z))), ("right", _face(x, neg(z), y))],
            [("back", _face(neg(z), neg(x), y)), ("bottom", _face(neg(y), x, z)), ("left", _face(neg(x), z, y))],
            [("wall", _wall()), ("lid", _cap(1.0)), ("foot", _cap(-1.0))]]
    out, top = [], GAP
    for row in rows:
        left = GAP
        for name, (shape, hw, hh) in row:
            out.append((name, left, top, hw, hh, shape, name in ("lid", "foot")))
            left += 2 * hw + GAP
        top += 2 * max(hh for _, (_, _, hh) in row) + GAP
    return out


def texels(size: int) -> dict:
    """Of every texel: "island" (0 = none), "s" and "t" (meters from the island's middle, right and up), "point", "normal"."""
    centre = (np.arange(size) + 0.5) / size * SIDE
    out = {"island": np.zeros((size, size), np.int32), "s": np.zeros((size, size)), "t": np.zeros((size, size)),
           "point": np.zeros((size, size, 3)), "normal": np.zeros((size, size, 3))}
    for i, (_, left, top, hw, hh, shape, disc) in enumerate(islands()):
        rows, cols = np.flatnonzero(np.abs(centre - top - hh) <= hh), np.flatnonzero(np.abs(centre - left - hw) <= hw)
        t, s = np.meshgrid(top + hh - centre[rows], centre[cols] - left - hw, indexing="ij")
        inside = np.hypot(s, t) <= hw if disc else np.ones(s.shape, bool)
        points, normals = shape(s, t)
        at = np.ix_(rows, cols)
        for name, values in (("s", s), ("t", t), ("island", np.full(s.shape, i + 1)), ("point", points), ("normal", normals)):
            block = out[name][at]
            block[inside] = values[inside]
            out[name][at] = block
    return out


def write_maps(folder: Path, size: int = 2048, scale: float = 1.0) -> Path:
    """The maps bake_mesh_maps.py would write for the swatch, `scale` times as large."""
    folder.mkdir(parents=True, exist_ok=True)
    t = texels(size)
    on = t["island"] > 0
    # Curvature as the baker draws it: a rounded edge is bright, and still a little beside it.
    bent = np.zeros((size, size))
    for i, (name, _, _, hw, hh, _, disc) in enumerate(islands()):
        here = t["island"] == i + 1
        edge = ROUND["edge"] if name in ("wall", "lid", "foot") else BOX["edge"]
        sides = [hw - np.hypot(t["s"], t["t"])] if disc else [hh - np.abs(t["t"])] + ([] if name == "wall" else [hw - np.abs(t["s"])])
        beyond = np.min(sides, axis=0) - edge * np.pi / 4  # from where the rounding starts, inward
        bent = np.where(here, 1.0 / (1.0 + np.exp(beyond / 0.0012)) + (0.06 if name == "wall" else 0.0), bent)
    maps = {"position": (t["point"] - LOW) / (HIGH - LOW), "world_space_normals": t["normal"] * 0.5 + 0.5,
            "curvature": np.repeat(0.5 + 0.38 * bent[..., None], 3, 2), "ambient_occlusion": np.ones((size, size, 3))}
    for name, data in maps.items():
        write_png16(folder / f"{name}.png", grow(data.astype(np.float32), on))
    ids = np.zeros((size, size, 3), np.uint8)
    ids[..., 0] = t["island"]
    Image.fromarray(ids).save(folder / "island.png")
    Image.fromarray(on.astype(np.uint8) * 255).save(folder / "coverage.png")
    (folder / "mesh_info.json").write_text(json.dumps(
        {"frame": "x, up, depth", "bbox_size_m": [round(float(v) * scale, 5) for v in HIGH - LOW], "objects": ["swatch"],
         "bake_size": size, "meters_per_px": SIDE * scale / size, "uv_coverage": round(float(on.mean()), 4)}, indent=1), encoding="utf-8")
    return folder


# ---------------------------------------------------------------- textures on it
def load_maps(folder: Path) -> dict:
    """The maps of a texture folder as floats; roughness .5, metallic 0 and a flat normal where there is none."""
    out = {}
    for name, color in (("basecolor", True), ("roughness", False), ("metallic", False), ("normal", True)):
        path = find_map(Path(folder), name)
        out[name] = read_float(path, color) if path else None
    if out["basecolor"] is None:
        raise SystemExit(f"no color map in {folder}")
    shape = out["basecolor"].shape[:2]
    for name, value in (("roughness", 0.5), ("metallic", 0.0), ("normal", (0.5, 0.5, 1.0))):
        if out[name] is None:
            out[name] = np.broadcast_to(np.float32(value), shape + ((3,) if name == "normal" else ())).copy()
    return out


def wrap(maps: dict, meters: float, size: int = 2048, scale: float = 1.0, crop=None, turn: bool = False) -> dict:
    """A tiling texture `meters` wide laid on the swatch at its real size, every face from another place of it.
    crop: (x, y, w, h) in 0-1 of the map, a clean place of an object's own map: it is mirrored at its borders.
    turn: the texture's grain runs up its image; without it, across. It lies along the box and up the cylinder."""
    t = texels(size)
    on = t["island"] > 0
    fine = SIDE * scale / size  # meters per texel of the swatch
    height, width = maps["basecolor"].shape[:2]
    if crop:
        x, y, w, h = (int(round(v * n)) for v, n in zip(crop, (width, height, width, height)))
        maps = {name: data[y:y + h, x:x + w] for name, data in maps.items()}
    per_px = meters / width
    small = {}
    for name, data in maps.items():
        h, w = data.shape[:2]
        shrink = min(1.0, per_px / fine)
        small[name] = resize_tileable(data, max(8, round(h * shrink)), max(8, round(w * shrink))) if shrink < 0.99 else data
    per_px = meters / width * maps["basecolor"].shape[1] / small["basecolor"].shape[1]
    s, up = t["s"][on] * scale, t["t"][on] * scale
    ids = t["island"][on]
    names = [i[0] for i in islands()]
    upright = np.isin(ids, [names.index(n) + 1 for n in ("wall", "left", "right")])  # the grain stands up there
    swap = upright != turn if turn else upright
    u, v = np.where(swap, up, s), np.where(swap, -s, up)
    shift = np.random.default_rng(3).random((len(names) + 1, 2)) * 7.0
    x, y = u / per_px + shift[ids, 0] * small["basecolor"].shape[1], -v / per_px + shift[ids, 1] * small["basecolor"].shape[0]
    flip_x = flip_y = np.ones(len(u), np.float32)
    if crop:
        h, w = small["basecolor"].shape[:2]
        flip_x, flip_y = (np.where(np.floor(p / n) % 2 > 0, -1.0, 1.0).astype(np.float32) for p, n in ((x, w), (y, h)))
        x, y = (np.where(f < 0, n - np.mod(p, n) - 1e-3, np.mod(p, n)) for p, n, f in ((x, w, flip_x), (y, h, flip_y)))
    out = {}
    for name, data in small.items():
        values = np.clip(sample_wrap(data, x - 0.5, y - 0.5, cubic=True), 0.0, 1.0)
        if name == "normal":
            n = values * 2.0 - 1.0
            nx, ny = n[:, 0] * flip_x, n[:, 1] * flip_y
            n[:, 0], n[:, 1] = np.where(swap, -ny, nx), np.where(swap, nx, ny)
            values = n * 0.5 + 0.5
        image = np.zeros((size, size) + data.shape[2:], np.float32)
        image[on] = values
        out[name] = grow(image if image.ndim == 3 else np.repeat(image[..., None], 3, 2), on)
        out[name] = out[name] if image.ndim == 3 else out[name][..., 0]
    return out


# ---------------------------------------------------------------- light
def _studio(light: str, d: np.ndarray) -> np.ndarray:
    """Light that comes from the directions d (..., 3), seen from the camera: x right, y up, z toward it."""
    side = lambda v, edge: 1.0 / (1.0 + np.exp(-np.clip(v / edge, -30, 30)))

    def panel(around, height, wide, high, power, edge=0.02):
        """A soft box: degrees around the object from the camera, over the horizon, half width and half height."""
        a, h = np.radians(around), np.radians(height)
        n = np.array((np.sin(a) * np.cos(h), np.sin(h), np.cos(a) * np.cos(h)))
        right = np.array((np.cos(a), 0.0, -np.sin(a)))
        z = d @ n
        x, y = d @ right / np.maximum(z, 1e-3), d @ np.cross(n, right) / np.maximum(z, 1e-3)
        w, t = np.tan(np.radians(wide)), np.tan(np.radians(high))
        return power * side(w - np.abs(x), edge) * side(t - np.abs(y), edge) * (z > 0.0)
    y = d[..., 1]
    if light == "low":
        return 0.05 + 0.05 * side(y, 0.2) + panel(-112, 14, 15, 26, 6.0) + panel(112, 14, 15, 26, 6.0) + panel(180, 20, 30, 7, 4.5)
    if light == "day":
        sky = 0.20 + 0.42 * side(y, 0.10) + 0.18 * np.clip(y, 0.0, 1.0)
        card = panel(65, -18, 5, 30, 1.9, 0.08)  # stands beside the object, so that its front has something to mirror
        return sky + card + panel(-52, 42, 17, 17, 9.0) + panel(82, 34, 6, 26, 4.0) + panel(150, 40, 25, 10, 2.5)
    raise SystemExit(f"light {light!r}: use {' or '.join(LIGHTS)}")


LEVELS = (0.04, 0.09, 0.15, 0.22, 0.30, 0.40, 0.52, 0.66, 0.82, 1.0)


def _frame(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    other = np.where(np.abs(n[..., 1:2]) < 0.9, np.array((0.0, 1.0, 0.0)), np.array((1.0, 0.0, 0.0)))
    a = np.cross(other, n)
    a /= np.linalg.norm(a, axis=-1, keepdims=True)
    return a, np.cross(n, a)


def _sphere(rows: int) -> np.ndarray:
    height = np.pi * (0.5 - (np.arange(rows) + 0.5) / rows)
    around = 2.0 * np.pi * (np.arange(2 * rows) + 0.5) / (2 * rows)
    return np.stack([np.cos(height)[:, None] * np.sin(around), np.repeat(np.sin(height)[:, None], 2 * rows, 1),
                     np.cos(height)[:, None] * np.cos(around)], -1)


@lru_cache(maxsize=None)
def light_tables(light: str) -> tuple:
    """(the studio seen through the GGX lobe of every roughness of LEVELS, through a matt surface's): one picture
    of the sphere each. The split-sum light of a real-time engine."""
    count = 256
    i = np.arange(count)
    u = (i + 0.5) / count
    bits = np.array([int(f"{k:08b}"[::-1], 2) for k in range(count)]) / 256.0 + 1.0 / 512.0
    turn = 2.0 * np.pi * bits
    glossy = []
    for rough in LEVELS:
        normal = _sphere(int(np.clip(6.0 / rough ** 1.6, 24, 128)))
        a = rough * rough
        cos = np.sqrt((1.0 - u) / (1.0 + (a * a - 1.0) * u))
        sin = np.sqrt(np.maximum(1.0 - cos * cos, 0.0))
        half = np.stack([sin * np.cos(turn), sin * np.sin(turn), cos], -1)
        out = np.zeros(normal.shape[:2])
        for row in range(normal.shape[0]):
            n = normal[row]
            t, b = _frame(n)
            h = half[None, :, 0:1] * t[:, None] + half[None, :, 1:2] * b[:, None] + half[None, :, 2:] * n[:, None]
            to = 2.0 * (h * n[:, None]).sum(-1, keepdims=True) * h - n[:, None]
            weight = np.maximum((to * n[:, None]).sum(-1), 0.0)
            out[row] = (_studio(light, to) * weight).sum(1) / np.maximum(weight.sum(1), 1e-6)
        glossy.append(out)
    normal = _sphere(24)
    r = np.sqrt(u)
    local = np.stack([r * np.cos(turn), r * np.sin(turn), np.sqrt(1.0 - u)], -1)
    t, b = _frame(normal)
    to = (local[:, 0, None, None, None] * t + local[:, 1, None, None, None] * b + local[:, 2, None, None, None] * normal)
    return glossy, _studio(light, to).mean(0)


def _look_up(picture: np.ndarray, d: np.ndarray) -> np.ndarray:
    rows = picture.shape[0]
    y = (0.5 - np.arcsin(np.clip(d[:, 1], -1.0, 1.0)) / np.pi) * rows - 0.5
    x = np.mod(np.arctan2(d[:, 0], d[:, 2]) / (2.0 * np.pi), 1.0) * 2 * rows - 0.5
    y = np.clip(y, 0.0, rows - 1.0)
    return sample_wrap(picture.astype(np.float32), x, np.minimum(y, rows - 1.001))


# ---------------------------------------------------------------- camera
def _distance(p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Distance of points to the box and to the cylinder."""
    q = np.abs(p - np.array(BOX["centre"])) - (np.array(BOX["half"]) - BOX["edge"])
    box = np.linalg.norm(np.maximum(q, 0.0), axis=-1) + np.minimum(q.max(-1), 0.0) - BOX["edge"]
    c = p - np.array(ROUND["centre"])
    a = np.hypot(c[..., 0], c[..., 2]) - (ROUND["radius"] - ROUND["edge"])
    b = np.abs(c[..., 1]) - (ROUND["half"] - ROUND["edge"])
    tube = np.hypot(np.maximum(a, 0.0), np.maximum(b, 0.0)) + np.minimum(np.maximum(a, b), 0.0) - ROUND["edge"]
    return box, tube


def _unwrap(p: np.ndarray, boxy: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(u, v in 0-1 of the map with v down, the island's direction of u, of v) for points on the surface."""
    u, v = np.zeros(len(p)), np.zeros(len(p))
    along, up = np.zeros((len(p), 3)), np.zeros((len(p), 3))
    table = {name: (left + hw, top + hh) for name, left, top, hw, hh, _, _ in islands()}

    def put(at, name, s, t, a, b):
        x, y = table[name]
        u[at], v[at] = (x + s) / SIDE, (y - t) / SIDE
        along[at], up[at] = a, b
    x, y, z = np.eye(3)
    half, edge = np.array(BOX["half"]), BOX["edge"]
    q = p - np.array(BOX["centre"])
    inner = np.clip(q, -(half - edge), half - edge)
    out = q - inner
    lead = np.where(np.abs(q) >= half - edge - 1e-6, np.abs(out), -1.0).argmax(1)
    for axis, sign, name, a, b in ((2, 1, "front", x, y), (1, 1, "top", x, -z), (0, 1, "right", -z, y),
                                   (2, -1, "back", -x, y), (1, -1, "bottom", x, z), (0, -1, "left", z, y)):
        at = np.flatnonzero(boxy & (lead == axis) & (np.sign(out[:, axis]) == sign))
        n = np.maximum(np.abs(out[at, axis]), 1e-9)
        put(at, name, inner[at] @ a + edge * np.arctan2(out[at] @ a, n), inner[at] @ b + edge * np.arctan2(out[at] @ b, n), a, b)
    c = p - np.array(ROUND["centre"])
    r, h, edge = ROUND["radius"], ROUND["half"], ROUND["edge"]
    rho, angle = np.hypot(c[:, 0], c[:, 2]), np.arctan2(c[:, 0], c[:, 2])
    side, rise = rho - (r - edge), np.abs(c[:, 1]) - (h - edge)
    flat = rise > np.maximum(side, 0.0)
    at = np.flatnonzero(~boxy & ~flat)
    t = np.clip(c[at, 1], -(h - edge), h - edge) + np.sign(c[at, 1]) * edge * np.arctan2(np.maximum(rise[at], 0.0), np.maximum(side[at], 1e-9))
    put(at, "wall", angle[at] * r, t, np.stack([np.cos(angle[at]), np.zeros(len(at)), -np.sin(angle[at])], -1), y)
    for sign, name in ((1.0, "lid"), (-1.0, "foot")):
        at = np.flatnonzero(~boxy & flat & (np.sign(c[:, 1]) == sign))
        far = np.minimum(rho[at], r - edge) + edge * np.arctan2(np.maximum(side[at], 0.0), np.maximum(rise[at], 1e-9))
        k = far / np.maximum(rho[at], 1e-9)
        put(at, name, c[at, 0] * k, -sign * c[at, 2] * k, x, -sign * z)
    return u, v, along, up


@lru_cache(maxsize=8)
def _shot(view: str, width: int, height: int, fine: int) -> tuple:
    """(pixels that see the object, points, normals, to the camera, camera axes, u, v, directions of u and v)."""
    if view not in VIEWS:
        raise SystemExit(f"view {view!r}: use {', '.join(VIEWS)}")
    target, around, over, wide = VIEWS[view]
    a, h = np.radians(around), np.radians(over)
    back = np.array((np.sin(a) * np.cos(h), np.sin(h), np.cos(a) * np.cos(h)))
    right = np.array((np.cos(a), 0.0, -np.sin(a)))
    top = np.cross(back, right)
    far = wide * 3.2  # a long lens: 18 degrees
    eye = np.array(target) + back * far
    w, h = width * fine, height * fine
    x = (np.arange(w) + 0.5) / w - 0.5
    y = (0.5 - (np.arange(h) + 0.5) / h) * h / w
    d = -back + (x[None, :, None] * right + y[:, None, None] * top) * (wide / far)
    d = (d / np.linalg.norm(d, axis=-1, keepdims=True)).reshape(-1, 3)
    # The box around both shapes first, then walk along the ray by the distance to the surface.
    with np.errstate(divide="ignore", invalid="ignore"):
        t0, t1 = (LOW - 1e-3 - eye) / d, (HIGH + 1e-3 - eye) / d
    near, end = np.minimum(t0, t1).max(1), np.maximum(t0, t1).min(1)
    live = np.flatnonzero(near < end)
    walked = near[live].copy()
    for _ in range(60):
        step = np.minimum(*_distance(eye + d[live] * walked[:, None]))
        walked += step
        keep = (walked < end[live]) & (step > -1.0)
        if np.abs(step).max(initial=0.0) < 1e-6:
            break
        live, walked = live[keep], walked[keep]
    p = eye + d[live] * walked[:, None]
    box, tube = _distance(p)
    hit = np.minimum(box, tube) < 1e-4
    live, p, box, tube = live[hit], p[hit], box[hit], tube[hit]
    boxy = box < tube
    e = 1e-5
    pick = lambda q: np.where(boxy, *_distance(q))
    n = np.stack([pick(p + e * axis) - pick(p - e * axis) for axis in np.eye(3)], -1)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    u, v, along, up = _unwrap(p, boxy)
    return live, p, n, -d[live], np.stack([right, top, back]), u, v, along, up


def render(maps: dict, view: str = "whole", light: str = "day", width: int = 640, height: int | None = None, fine: int = 2) -> np.ndarray:
    """A picture (h, w, 3), sRGB 0-1, of a texture set on the swatch. fine: samples per pixel along each side."""
    height = height or width * 3 // 4
    live, _, n, to_eye, axes, u, v, along, up = _shot(view, width, height, fine)
    size = maps["basecolor"].shape[0]
    x, y = u * size - 0.5, v * size - 0.5
    read = lambda name: sample_wrap(np.asarray(maps[name], np.float32), x, y)
    color, rough, metal, bump = read("basecolor"), read("roughness"), read("metallic"), read("normal") * 2.0 - 1.0
    a = along - n * (along * n).sum(1, keepdims=True)
    a /= np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-9)
    b = np.cross(n, a)
    b *= np.sign((b * up).sum(1, keepdims=True))
    m = a * bump[:, :1] + b * bump[:, 1:2] + n * np.maximum(bump[:, 2:3], 0.05)
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    facing = np.clip((m * to_eye).sum(1), 0.02, 1.0)
    bounce = 2.0 * facing[:, None] * m - to_eye
    glossy, matt = light_tables(light)
    seen, flat = bounce @ axes.T, m @ axes.T
    rough = np.clip(rough, LEVELS[0], 1.0)
    level = np.interp(rough, LEVELS, np.arange(len(LEVELS)))
    low = np.minimum(level.astype(int), len(LEVELS) - 2)
    shine = np.zeros(len(level), np.float32)
    for k in np.unique(low):
        at = np.flatnonzero(low == k)
        f = (level[at] - k).astype(np.float32)
        shine[at] = _look_up(glossy[k], seen[at]) * (1.0 - f) + _look_up(glossy[k + 1], seen[at]) * f
    shine *= np.clip(1.0 + 4.0 * (bounce * n).sum(1), 0.0, 1.0)  # what the surface itself hides
    linear = np.where(color <= 0.04045, color / 12.92, ((np.maximum(color, 0.0) + 0.055) / 1.055) ** 2.4)
    mirror = 0.04 * (1.0 - metal)[:, None] + linear * metal[:, None]
    r = 1.0 - rough
    falls = np.minimum(r * r, 2.0 ** (-9.28 * facing)) * r + 0.0425 - 0.0275 * rough
    scale, bias = -1.04 * falls + 1.04 - 0.572 * rough, 1.04 * falls - 0.04 + 0.022 * rough
    spec = mirror * scale[:, None] + np.maximum(bias, 0.0)[:, None]
    lit = linear * (1.0 - metal[:, None]) * (1.0 - spec) * _look_up(matt, flat)[:, None] + spec * shine[:, None]
    lit *= {"day": 1.15, "low": 1.9}[light]
    lit = 1.12 * lit / (lit + 0.92)  # a long shoulder: a highlight on bare metal keeps its shape
    image = np.full((height * fine * width * fine, 3), 0.018, np.float32)
    image[live] = lit
    image = image.reshape(height, fine, width, fine, 3).mean((1, 3))
    return np.where(image <= 0.0031308, image * 12.92, 1.055 * np.clip(image, 0.0, 1.0) ** (1.0 / 2.4) - 0.055).astype(np.float32)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="what", required=True)
    one = sub.add_parser("maps")
    one.add_argument("out", type=Path)
    two = sub.add_parser("wrap")
    two.add_argument("textures", type=Path)
    two.add_argument("out", type=Path)
    two.add_argument("--meters", type=float, required=True, help="real width of the texture (of the whole map with --crop)")
    two.add_argument("--crop", type=float, nargs=4, metavar=("X", "Y", "W", "H"), help="a clean place of the map, 0-1")
    two.add_argument("--turn", action="store_true", help="the grain runs up the texture's image, not across")
    three = sub.add_parser("render")
    three.add_argument("tex", type=Path)
    three.add_argument("out", type=Path)
    three.add_argument("--view", choices=tuple(VIEWS), default="whole")
    three.add_argument("--light", choices=LIGHTS, default="day")
    three.add_argument("--width", type=int, default=800)
    for each in (one, two):
        each.add_argument("--size", type=int, default=2048)
        each.add_argument("--scale", type=float, default=1.0)
    args = parser.parse_args()
    if args.what == "maps":
        print(f"[vtd_swatch] maps -> {write_maps(args.out, args.size, args.scale)}")
    elif args.what == "wrap":
        args.out.mkdir(parents=True, exist_ok=True)
        for name, data in wrap(load_maps(args.textures), args.meters, args.size, args.scale, args.crop, args.turn).items():
            if name == "normal":
                write_png16(args.out / "normal.png", data)
            else:
                Image.fromarray(to_8bit(data)).save(args.out / f"{name}.png")
        print(f"[vtd_swatch] {args.textures} -> {args.out}")
    else:
        Image.fromarray(to_8bit(render(load_maps(args.tex), args.view, args.light, args.width))).save(args.out)
        print(f"[vtd_swatch] {args.view}, {args.light} -> {args.out}")


if __name__ == "__main__":
    main()
