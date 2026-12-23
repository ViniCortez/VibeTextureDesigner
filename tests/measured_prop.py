"""A small made-up prop for the tests of the measuring tools: the baked maps, an "original" texture set
built like the real ones (grain everywhere, marks in groups that leave calm areas, sheltered places
darker and duller) and wrong versions of it, each with one fault."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from vtd_maps import write_png16  # noqa: E402
from vtd_reference import box, srgb_to_lab  # noqa: E402

N = 512
MAPS = ("basecolor", "roughness", "metallic", "normal")
PARTS = {  # name: class, color, roughness, slope of its fine relief
    "shell": ("paint", (0.52, 0.21, 0.13), 0.35, 0.006),
    "grip": ("leather", (0.21, 0.19, 0.18), 0.55, 0.12),
}


def smooth(noise: np.ndarray, radius: int) -> np.ndarray:
    """Noise with patches of about `radius` texels, mean 0 and spread 1."""
    for _ in range(3):
        noise = box(noise.astype(np.float32), radius)
    return (noise - noise.mean()) / noise.std()


def layout(n: int = N) -> dict:
    """Two parts of two square UV islands each, with a gutter; every island is one side of a box."""
    gap, half = n // 32, n // 2
    ids, islands, inset = np.zeros((n, n), int), np.zeros((n, n), int), np.zeros((n, n), np.float32)
    position, normal = np.zeros((n, n, 3), np.float32), np.full((n, n, 3), 0.5, np.float32)
    sides = [((0, 0), 1, (0, 0, 1)), ((half, 0), 1, (1, 0, 0)), ((0, half), 2, (-1, 0, 0)), ((half, half), 2, (0, 0, -1))]
    for k, ((y, x), part, facing) in enumerate(sides):
        s = np.s_[y + gap:y + half - gap, x + gap:x + half - gap]
        m = half - 2 * gap
        rows, cols = np.mgrid[0:m, 0:m]
        ids[s], islands[s] = part, k + 1
        inset[s] = np.minimum.reduce([rows, cols, m - 1 - rows, m - 1 - cols]) + 1
        across, up = (cols + 0.5) / m, 1 - (rows + 0.5) / m
        flat = np.zeros_like(up)
        position[s] = np.stack({(0, 0, 1): (across, up, flat + 1), (1, 0, 0): (flat + 1, up, across),
                                (-1, 0, 0): (flat, up, across), (0, 0, -1): (across, up, flat)}[facing], -1)
        normal[s] = np.array(facing) * 0.5 + 0.5
    return {"ids": ids, "islands": islands, "inset": inset, "position": position, "normal": normal, "covered": ids > 0}


def bake(folder: Path, n: int = N) -> dict:
    """The maps bake_mesh_maps.py and vtd_prop.py would leave in the maps folder."""
    folder.mkdir(parents=True, exist_ok=True)
    plan = layout(n)
    covered, inset = plan["covered"], plan["inset"]
    gray = lambda a: np.repeat(np.asarray(a, np.float32)[..., None], 3, -1)  # noqa: E731
    write_png16(folder / "position.png", plan["position"])
    write_png16(folder / "world_space_normals.png", plan["normal"])
    write_png16(folder / "curvature.png", gray(np.where(covered & (inset <= 3), 0.8, 0.5)))
    shelter = covered & (plan["position"][..., 1] < 0.3)
    write_png16(folder / "ambient_occlusion.png", gray(np.where(shelter, 0.35, 1.0)))
    write_png16(folder / "island_edge.png", gray(np.where(covered, np.clip(1 - inset / 24, 0, 1), 0)))
    byte = np.zeros((n, n, 3), np.uint8)
    byte[..., 0] = plan["islands"]
    Image.fromarray(byte).save(folder / "island.png")
    Image.fromarray((covered * 255).astype(np.uint8)).save(folder / "coverage.png")
    byte[..., 0] = plan["ids"]
    Image.fromarray(byte).save(folder / "material_id.png")
    entries = [{"id": i + 1, "object": "prop", "material": name, "class": p[0], "color": [0.5, 0.5, 0.5], "metallic": 0.0,
                "roughness": p[2]} for i, (name, p) in enumerate(PARTS.items())]
    (folder / "material_ids.json").write_text(json.dumps({"entries": entries}))
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [0.4, 0.4, 0.4]}))
    return {**plan, "shelter": shelter}


def original(plan: dict) -> dict:
    n = len(plan["ids"])
    rng = np.random.default_rng(4)
    grain = [rng.normal(size=(n, n)).astype(np.float32) for _ in range(5)]
    # Marks of 8-32 texels stand in the busy half of every island; the other half stays calm.
    busy = np.clip(smooth(rng.normal(size=(n, n)), 40) + 0.1, 0, 1)
    marks = np.clip(smooth(rng.normal(size=(n, n)), 5) - 0.6, 0, 1.5) * busy
    shelter = box(plan["shelter"].astype(np.float32), 6)
    maps = {"basecolor": np.full((n, n, 3), 0.3, np.float32), "roughness": np.full((n, n), 0.5, np.float32),
            "metallic": np.zeros((n, n), np.float32), "normal": np.full((n, n, 3), (0.5, 0.5, 1.0), np.float32)}
    for i, (_, color, rough, relief) in enumerate(PARTS.values()):
        s = plan["ids"] == i + 1
        shade = 1 + 0.022 * grain[0] + 0.012 * smooth(grain[4], 1) - 0.28 * marks - 0.18 * shelter
        maps["basecolor"][s] = (np.array(color, np.float32) * shade[..., None])[s]
        maps["roughness"][s] = (rough + 0.02 * grain[1] + 0.12 * marks + 0.22 * shelter)[s]
        slope = relief * np.stack([grain[2], grain[3]], -1)
        maps["normal"][s] = np.concatenate([0.5 + 0.5 * slope, np.ones((n, n, 1))], -1)[s]
    return {k: np.clip(v, 0, 1) for k, v in maps.items()}


def save(folder: Path, maps: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in maps.items():
        write_png16(folder / f"{name}.png", data if data.ndim == 3 else np.repeat(data[..., None], 3, -1))
    return folder


def blurred(data: np.ndarray, where: np.ndarray, radius: int) -> np.ndarray:
    """Box blur that stays inside `where`."""
    weight = np.maximum(box(where.astype(np.float32), radius), 1e-4)
    planes = data[..., None] if data.ndim == 2 else data
    out = np.stack([box(np.where(where, planes[..., c], 0).astype(np.float32), radius) / weight for c in range(planes.shape[-1])], -1)
    return np.where(where[..., None], out, planes)[..., 0] if data.ndim == 2 else np.where(where[..., None], out, planes)


def wrong(kind: str, good: dict, plan: dict) -> dict:
    """The original with one fault."""
    maps = {k: v.copy() for k, v in good.items()}
    n, covered, ids = len(plan["ids"]), plan["covered"], plan["ids"]
    rng = np.random.default_rng(9)
    parts = [ids == i + 1 for i in range(len(PARTS))]
    if kind == "flat":  # every part filled with one color and one roughness
        for s in parts:
            maps["basecolor"][s] = np.median(good["basecolor"][s], 0)
            maps["roughness"][s] = np.median(good["roughness"][s])
        maps["normal"][:] = (0.5, 0.5, 1.0)
    elif kind == "blur":
        maps = {k: blurred(v, covered, 2) for k, v in good.items()}
    elif kind == "recolor":  # one part 9 dE off, all its detail kept
        maps["basecolor"][parts[1]] += (0.035, -0.02, 0.035)
    elif kind == "noise":  # the original's texels, shuffled inside each part
        for s in parts:
            where = np.flatnonzero(s)
            order = rng.permutation(where)
            for name, data in maps.items():
                data.reshape(n * n, -1)[where] = good[name].reshape(n * n, -1)[order]
    elif kind == "calm blurred":  # the calm half smoothed: what a mask of calm areas did to the grain
        busy = np.linalg.norm(good["basecolor"] - blurred(good["basecolor"], covered, 8), axis=-1)
        calm = blurred(busy, covered, 16)
        for s in parts:
            place = s & (calm < np.percentile(calm[s], 35))
            for name in ("basecolor", "roughness"):
                maps[name][place] = blurred(good[name], s, 4)[place]
    elif kind == "even marks":  # the same amount of marks everywhere, no calm area
        marks = smooth(rng.normal(size=(n, n)), 3)
        for s in parts:
            maps["basecolor"][s] = (np.median(good["basecolor"][s], 0) * (1 + 0.04 * rng.normal(size=(n, n, 1)) + 0.12 * marks[..., None]))[s]
    elif kind == "even gloss":
        for s in parts:
            maps["roughness"][s] = np.median(good["roughness"][s])
    elif kind == "no relief":
        maps["normal"] = blurred(good["normal"], covered, 2)
    elif kind == "double relief":
        maps["normal"][..., :2] = 0.5 + 2 * (good["normal"][..., :2] - 0.5)
    elif kind == "scratched relief":  # scratches cut into the normal map
        lines = np.zeros((n, n), np.float32)
        for _ in range(60):
            y, x, a = rng.integers(0, n), rng.integers(0, n), rng.uniform(0, np.pi)
            t = np.arange(rng.integers(40, 160))
            lines[np.clip((y + t * np.sin(a)).astype(int), 0, n - 1), np.clip((x + t * np.cos(a)).astype(int), 0, n - 1)] = 1
        gy, gx = np.gradient(box(lines, 1))
        maps["normal"][..., 0] += 0.8 * gx
        maps["normal"][..., 1] -= 0.8 * gy
    elif kind == "salt":  # one texel in 200 is 25 L* off
        maps["basecolor"][rng.random((n, n)) < 0.005] += 0.25
    elif kind == "clouds":  # soft light and dark clouds without a cause
        maps["basecolor"] *= 1 + 0.14 * np.clip(smooth(rng.normal(size=(n, n)), 22), -1.6, 1.6)[..., None]
    elif kind == "gloss clouds":
        maps["roughness"] += 0.10 * np.clip(smooth(rng.normal(size=(n, n)), 22), -1.6, 1.6)
    elif kind == "hard dirt":  # brown blobs with a cut edge on 6 % of the prop
        blobs = smooth(rng.normal(size=(n, n)), 9)
        cut = blobs > np.percentile(blobs[covered], 94)
        maps["basecolor"][cut] = maps["basecolor"][cut] * 0.4 + np.array([0.05, 0.035, 0.02])
        maps["roughness"][cut] = 0.9
    elif kind == "even edge line":  # a pale line of one strength on every convex edge
        maps["basecolor"][covered & (plan["inset"] <= 3)] += 0.16
    elif kind != "same":
        raise ValueError(kind)
    return {k: np.clip(v, 0, 1).astype(np.float32) for k, v in maps.items()}


class Prop:
    """maps/, ref/ (the original) and recipe.json in a folder; result(kind) composites a wrong version."""

    def __init__(self, folder: Path, n: int = N):
        self.folder, self.maps, self.ref = folder, folder / "maps", folder / "ref"
        self.plan = bake(self.maps, n)
        self.good = original(self.plan)
        save(self.ref, self.good)
        self.recipe = {"maps": "maps", "resolution": n, "layers": [
            {"name": name, "effect": "base", "class": p[0]} for name, p in PARTS.items()]
            + [{"name": "dust", "effect": "dust", "mask": {"source": "noise"}}]}
        self.path = folder / "recipe.json"
        self.path.write_text(json.dumps(self.recipe))

    def result(self, kind: str = "same", masks: bool = True) -> Path:
        out = save(self.folder / kind.replace(" ", "_"), wrong(kind, self.good, self.plan))
        if masks:
            (out / "masks").mkdir(exist_ok=True)
            shades = {name: self.plan["ids"] == i + 1 for i, name in enumerate(PARTS)}
            # A soft layer with grain in it, thinner towards the top, as the compositor writes them.
            rng = np.random.default_rng(2)
            height = self.plan["position"][..., 1]
            shades["dust"] = self.plan["covered"] * np.clip(0.7 - 1.4 * height + 0.1 * rng.normal(size=height.shape), 0, 1)
            for name, mask in shades.items():
                Image.fromarray((mask * 255).astype(np.uint8)).save(out / "masks" / f"{name}.png")
        return out


def delta_e(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(srgb_to_lab(np.asarray(a, np.float32)) - srgb_to_lab(np.asarray(b, np.float32))))
