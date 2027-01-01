"""Coated cloth worn down to its cloth, and rope (rule 79): the materials `cloth_coated` and `rope`, the grunge `twist`, the threads that
follow a bow, and check 57."""
from __future__ import annotations

import json
import shutil
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import layer_composite as lc  # noqa: E402
import vtd_brief  # noqa: E402
import vtd_check  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402
import vtd_morph  # noqa: E402
from vtd_reference import srgb_to_lab  # noqa: E402

N, WIDE = 512, 0.3
V, U = (np.mgrid[0:N, 0:N] + 0.5) / N
OFF = {"worn": 0, "crowns": 0, "peel": 0, "lines": 0, "dull": 0, "covered": 0, "creases": 0, "weave": 0}


@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    """A flat cloth of 0.3 m, with a strap over its left sixth: what lies under it is hidden."""
    folder = tmp_path_factory.mktemp("cloth") / "maps"
    folder.mkdir()
    vtd_image.write_png16(folder / "position.png", np.stack([U, 1 - V, 0 * U + 0.5], 2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", np.broadcast_to(np.float32([0.5, 0.5, 1.0]), (N, N, 3)).copy())
    for name, value in (("curvature", 128), ("curvature_wide", 128), ("ambient_occlusion_far", 255), ("coverage", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    Image.fromarray(np.where(U < 1 / 6, 5, 255).astype(np.uint8)).save(folder / "ambient_occlusion.png")
    Image.fromarray(np.full((N, N, 3), (1, 0, 0), np.uint8)).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [WIDE, WIDE, 0.05], "meters_per_px": WIDE / N, "bake_size": N}))
    return folder


def build(maps, work, material="cloth_coated", **params):
    recipe = {"size": N, "maps": str(maps), "layers": [{"name": "all", "material": material, "params": params}]}
    ctx, story = lc.build_context(recipe, work, work, N)
    out = lc.finish(lc.composite_layers(recipe["layers"], ctx, work, work, N, None, story)[0], recipe, work, ctx, N)
    return {**out, "lab": srgb_to_lab(out["basecolor"].astype(np.float32))}


FREE = U > 0.4


def chroma(lab):
    return np.hypot(lab[..., 1], lab[..., 2])


def test_it_goes_pale_along_one_line_of_color(maps, tmp_path):
    lab = build(maps, tmp_path)["lab"][FREE]
    low, high = np.quantile(chroma(lab), (0.1, 0.9))
    assert high - low > 18, "full color and worn cloth side by side"
    assert np.corrcoef(lab[:, 0], chroma(lab))[0, 1] < -0.6, "paler and greyer together"
    assert chroma(build(maps, tmp_path, **OFF)["lab"][FREE]).std() < 0.3 * chroma(lab).std()


def test_the_threads_show_first(maps, tmp_path):
    grid = build(maps, tmp_path, **{**OFF, "crowns": 0.8, "grain": 0})["lab"][..., 0]
    assert 0.5 < grid[FREE].std() < 5
    fine = vtd_morph.gaussian_filter(grid, 0.8) - vtd_morph.gaussian_filter(grid, 3)
    gy, gx = np.gradient(fine)
    way, strong = np.arctan2(gy, gx)[FREE], np.hypot(gx, gy)[FREE]
    assert (np.cos(4 * way) * strong ** 2).sum() / (strong ** 2).sum() > 0.15, "lines along the two ways of the threads, hardly one between"


def test_gloss_goes_its_own_way(maps, tmp_path):
    out = build(maps, tmp_path)
    assert abs(np.corrcoef(out["lab"][..., 0][FREE], out["roughness"][FREE])[0, 1]) < 0.3
    assert 0.03 < (out["roughness"][FREE] > 0.45).mean() < 0.3


def test_beside_a_strap_it_stays_dark_and_under_it_the_cloth_shows(maps, tmp_path):
    lab = build(maps, tmp_path, **{**OFF, "covered": 0.8, "under": 0.9})["lab"][..., 0]
    edge = N // 6
    beside, away, under = lab[:, edge + 4:edge + 16].mean(), lab[:, -60:].mean(), lab[:, 10:edge - 20].mean()
    assert beside < away - 3 and under > away + 8


def test_a_print_wears_with_the_skin(maps, tmp_path):
    words = {"source": "map:position", "channel": "g", "wobble": 0, "levels": [0.49, 0.5]}
    light = build(maps, tmp_path, print=1, print_where=words)["lab"][..., 0]
    assert light[:200][FREE[:200]].mean() > light[300:][FREE[300:]].mean() + 4
    assert light[:200][FREE[:200]].std() > 4, "not a flat sticker"


def test_wrinkles_are_relief_only(maps, tmp_path):
    flat, crushed = (build(maps, tmp_path, **OFF, wrinkles=w) for w in (0, 1))
    tilt = lambda out: np.median(np.hypot(*np.moveaxis(out["normal"][..., :2], -1, 0)))  # noqa: E731
    assert tilt(crushed) > 0.15 > 3 * tilt(flat)
    assert np.abs(crushed["lab"] - flat["lab"]).max() < 2


# ---------------------------------------------------------------- rope
TEXEL = 0.0005


def rope_places(wide=40, long=400):
    y, x = np.mgrid[0:long, 0:wide]
    around = 2 * np.pi * x / wide
    radius = wide * TEXEL / (2 * np.pi)
    return np.stack([radius * np.cos(around) + 0.1, y * TEXEL, radius * np.sin(around) + 0.1], 2).astype(np.float32)


def twist(places, **params):
    valid = np.ones(places.shape[:2], bool)
    return vtd_grunge.generate("twist", places, valid, {"seed": 4, "wander": 0, **params}, labels=valid.astype(np.int32))


def test_the_strands_are_slanted_and_close_where_the_rope_is_cut_open():
    gaps = twist(rope_places(), size=0.005, strands=4, output="gaps")
    per_length = np.abs(np.fft.rfft(gaps[:, 20] - gaps[:, 20].mean()))
    assert len(gaps) / per_length.argmax() == pytest.approx(10, rel=0.06), "a groove every 5 mm"
    assert np.abs(gaps[:, 0] - gaps[:, -1]).mean() < 0.6 * np.abs(gaps[:, 0] - gaps[:, 5]).mean(), "the last column meets the first"
    right, left = gaps, twist(rope_places(), size=0.005, strands=4, left=True, output="gaps")
    assert np.corrcoef(right.ravel(), left[:, ::-1].ravel())[0, 1] > np.corrcoef(right.ravel(), left.ravel())[0, 1]


def test_the_grooves_are_low_and_hold_the_dark(maps, tmp_path):
    places = rope_places()
    assert np.corrcoef(twist(places).ravel(), twist(places, output="gaps").ravel())[0, 1] < -0.6
    out = build(maps, tmp_path, "rope", groove_color=[0.1, 0.3, 0.12])
    light = out["lab"][..., 0]
    assert np.subtract(*np.quantile(light, (0.95, 0.05))) > 20
    assert out["lab"][..., 1][light < np.quantile(light, 0.05)].mean() < out["lab"][..., 1][light > np.median(light)].mean() - 6, "green in the grooves"


def test_a_recipe_winds_every_piece_of_rope_on_its_own(maps, tmp_path):
    """Two pieces side by side on the sheet: each closes at its own width, and both keep the distance asked for."""
    own = tmp_path / "maps"
    shutil.copytree(maps, own)
    ids = np.zeros((N, N, 3), np.uint8)
    ids[..., 0] = np.where(U < 0.25, 1, 2)
    Image.fromarray(ids).save(own / "island.png")
    light = build(own, tmp_path, "rope", lay=0.006, strands=3, soiled=0, worn=0)["lab"][..., 0]

    def slant(part):
        line = lambda x: np.fft.rfft(light[:, x] - light[:, x].mean())  # noqa: E731
        first, last = line(part.start + 20), line(part.start + 21)
        k = np.abs(first[5:]).argmax() + 5
        assert N / k == pytest.approx(0.006 / (WIDE / N), rel=0.08)
        return abs(np.angle(last[k] / first[k]))
    assert slant(slice(0, N // 4)) > 1.8 * slant(slice(N // 4, N)), "three strands round a thinner rope lie steeper"


# ---------------------------------------------------------------- threads round a bow
def bow():
    y, x = np.mgrid[0:600, 0:600].astype(np.float32)
    far, way = np.hypot(x - 50, y - 300), np.arctan2(y - 300, x - 50)
    inside = (far > 300) & (far < 430) & (np.abs(way) < 0.65)
    return np.stack([x, y, 0 * x], 2) * TEXEL, inside, way


def test_the_threads_follow_the_bow():
    places, inside, way = bow()
    cloth = lambda direction: vtd_grunge.generate("weave", places * inside[..., None], inside, {"size": 0.004, "direction": direction, "output": "crowns", "wander": 0, "seed": 2},  # noqa: E731
                                                  labels=inside.astype(np.int32))
    core = vtd_morph.distance_transform_edt(inside) > 6

    def along(image, turn):
        gy, gx = np.gradient(vtd_morph.gaussian_filter(image, 0.7))
        angle, strong = np.arctan2(gy, gx) - turn, np.hypot(gx, gy)
        return float((np.cos(4 * angle) * strong ** 2)[core].sum() / (strong ** 2)[core].sum())
    bent, flat = cloth("bend"), cloth("uv")
    assert along(bent, way) > 0.5 and along(flat, 0) > 0.5
    assert along(bent, 0) < along(bent, way) - 0.3


def test_a_straight_piece_has_no_bow():
    y, x = np.mgrid[0:300, 0:300].astype(np.float32)
    inside = (x > 60) & (x < 160) & (y > 20) & (y < 280)
    weave = lambda direction: vtd_grunge.generate("weave", np.stack([x, y, 0 * x], 2) * TEXEL * inside[..., None], inside, {"size": 0.004, "direction": direction, "seed": 2}, labels=inside.astype(np.int32))  # noqa: E731
    assert np.array_equal(weave("bend"), weave("uv"))


# ---------------------------------------------------------------- the rest of VTD
@pytest.mark.parametrize("name", ["cloth_coated", "rope"])
def test_the_general_wear_of_cloth_stays_off_it(name):
    rows, found = json.loads((ROOT / "library/conditions.json").read_text()), []

    def walk(node):
        if isinstance(node, dict):
            if "effect" in node and "fabric" in node.get("classes", ["fabric"]):
                found.append(name in node.get("not_on", ()))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(rows)
    assert found and all(found)


def test_a_brief_takes_them():
    assert vtd_brief.MATERIAL_CLASS["cloth_coated"] == vtd_brief.MATERIAL_CLASS["rope"] == "fabric"
    errors, warnings = vtd_brief.check({"object": "old boat cover", "parts": [{"name": "cover", "material": "cloth_coated", "params": {"worn": 0.3}}, {"name": "cord", "material": "rope", "where": {"islands": [2]}}]})
    assert not errors and not warnings


# ---------------------------------------------------------------- check 57
def check(mine, orig, material="cloth_coated"):
    part = {"name": "cover", "material": material}
    job = types.SimpleNamespace(rep=vtd_check.Report(), covered=np.ones((N, N), bool), size=N, parts=[part], part_sel={"cover": np.ones((N, N), bool)}, maps=None,
                                map=lambda name, channel=0: np.ones((N, N), np.float32), lab=lambda side: mine if side == "o" else orig)
    vtd_check.coat_on_cloth_wears(job)
    return [row["status"] for row in job.rep.rows]


def test_check_57():
    rng = np.random.default_rng(5)

    def cloth(size, span=1.0):
        clouds = vtd_morph.gaussian_filter(rng.normal(size=(N, N)).astype(np.float32), size)
        t = np.clip(0.4 + 0.35 * span * clouds / clouds.std(), 0, 1)[..., None]
        return (np.float32([32, 50, 37]) * (1 - t) + np.float32([61, 10, 2]) * t).astype(np.float32)
    worn = cloth(1.5)
    assert check(cloth(1.5), worn) == ["ok"]
    assert check(cloth(1.5), worn, "fabric") == ["ok"], "any material of the class may do it"
    assert check(cloth(1.5, 0.3), worn) == ["FAIL"], "one even color"
    assert check(cloth(30), worn) == ["FAIL"], "soft clouds without anything fine in them"
    assert check(worn, cloth(1.5, 0.15)) == ["skip"], "the original is new"
    assert check(worn, worn, "plastic_aged") == []
