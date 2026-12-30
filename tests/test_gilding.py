"""Worn gilding and pressed board (rule 75): ornament drawn along a molding (tools/vtd_frieze.py), the materials `gilding` and `chipboard`, the
grunge `strands`, and check 53. The body is a flat frame 0.6 m wide and 0.4 m high that looks along depth and fills the map."""
from __future__ import annotations

import json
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
import vtd_frieze  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402
import vtd_recipe  # noqa: E402
import vtd_wear  # noqa: E402
from vtd_reference import srgb_to_lab  # noqa: E402

N, WIDE, TALL = 512, 0.6, 0.4
V, U = (np.mgrid[0:N, 0:N] + 0.5) / N
EXTENT = np.array([WIDE, TALL, 0.02])
PLACES = np.stack([U * WIDE, (1 - V) * TALL, 0 * U + 0.01], 2)
FRONT = np.broadcast_to(np.array([0.0, 0.0, 1.0]), PLACES.shape)
ALL = np.ones((N, N), bool)
ROUND = {"pattern": "beads", "inner": [0.3, 0.3], "width_m": 0.04}
PROUD = np.abs(V - 0.1) < 0.03  # a rail along the top stands out, the wide field under it is flat


def carve(frieze, normals=FRONT):
    height, foot = vtd_frieze.carve(PLACES[ALL], normals[ALL], EXTENT, vtd_frieze.read(frieze))
    return height.reshape(N, N), foot.reshape(N, N)


def band_of(frieze):
    across = vtd_frieze.band(PLACES[ALL], EXTENT, vtd_frieze.read(frieze))[1].reshape(N, N)
    return (across >= 0) & (across <= 1)


# ---------------------------------------------------------------- the ornament
def test_a_frieze_goes_round_with_whole_repeats():
    (height, foot), inside = carve(ROUND), band_of(ROUND)
    x, up = np.abs(U - 0.5) * WIDE, np.abs(V - 0.5) * TALL
    out = np.maximum(x - 0.3 * WIDE, up - 0.3 * TALL)
    np.testing.assert_array_equal(inside, (out >= 0) & (out <= 0.04))
    assert height.max() > 0.98 and height[~inside].max() == 0 == foot[~inside].max()
    assert foot[inside & (height == 0)].mean() > 0.3 and foot[height > 0.5].max() == 0, "dirt stays round the beads, not on them"
    np.testing.assert_allclose(height, height[:, ::-1], atol=0.05)  # whole repeats: left and right mirror each other
    np.testing.assert_allclose(height, height[::-1], atol=0.05)
    frieze = vtd_frieze.read(ROUND)
    along, _, length = vtd_frieze.band(np.array([[0.1, 0.1, 0.0], [0.3, 0.06, 0.0]]), EXTENT, frieze)
    whole = 2 * (np.array([0.3 * WIDE, 0.3 * TALL]) + 0.02)
    assert all(any(abs(w / one - round(w / one)) < 1e-9 for w in whole) for one in length)


def test_a_straight_molding_and_what_looks_away():
    straight = {"pattern": "egg_dart", "along": "x", "at": {"across": "up", "from": 0.8}, "width_m": 0.04}
    height, _ = carve(straight)
    assert band_of(straight).mean() == pytest.approx(0.1, abs=0.01)
    row = height[int(N * 0.15)]
    one = N // round(WIDE / vtd_frieze.read(straight)["repeat_m"])
    assert np.abs(row[:one] - row[one:2 * one]).mean() < 0.12, "it repeats"
    aside = np.broadcast_to(np.array([1.0, 0.0, 0.0]), PLACES.shape)
    assert carve(straight, aside)[0].max() == 0, "the side of the molding stays plain"


@pytest.mark.parametrize("name", vtd_frieze.table())
def test_every_ornament_fills_its_band(name):
    height, _ = carve({**ROUND, "pattern": name})
    shown = (height > 0)[band_of(ROUND)].mean()
    assert 0.25 < shown < 0.97, shown
    assert vtd_frieze.table()[name]["doc"]


def test_an_ornament_of_your_own_and_the_words_for_a_wrong_one():
    own = {**ROUND, "pattern": [{"at": [0.5, 0.5], "size": [0.2, 0.2]}]}
    assert 0 < (carve(own)[0] > 0).mean() < (carve(ROUND)[0] > 0).mean()
    assert vtd_frieze.read(None) is None
    for wrong in ({**ROUND, "pattern": "tulips"}, {**ROUND, "size": 1}, {"pattern": "beads", "width_m": 0.02}, {**ROUND, "along": "x"},
                  {"pattern": "beads", "along": "x", "width_m": 0.02}, {**ROUND, "facing": "front"}, "beads"):
        with pytest.raises(SystemExit):
            vtd_frieze.read(wrong)


# ---------------------------------------------------------------- the materials
@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    folder = tmp_path_factory.mktemp("frame") / "maps"
    folder.mkdir()
    vtd_image.write_png16(folder / "position.png", (PLACES / EXTENT).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", (FRONT * 0.5 + 0.5).astype(np.float32))
    curved = np.where(PROUD, 190, 128) - np.where(np.abs(V - 0.17) < 0.03, 50, 0)  # and a groove runs beside the rail
    for name, value in (("curvature", curved), ("curvature_wide", curved), ("ambient_occlusion", 0 * V + 255), ("ambient_occlusion_far", 0 * V + 255), ("coverage", 0 * V + 255)):
        Image.fromarray(value.astype(np.uint8)).save(folder / f"{name}.png")
    Image.fromarray(np.full((N, N, 3), (1, 0, 0), np.uint8)).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": EXTENT.tolist(), "meters_per_px": WIDE / N, "bake_size": N}))
    return folder


def build(maps, work, material, **params):
    recipe = {"size": N, "maps": str(maps), "layers": [{"name": "all", "material": material, "params": params}]}
    ctx, story = lc.build_context(recipe, work, work, N)
    out = lc.finish(lc.composite_layers(recipe["layers"], ctx, work, work, N, None, story)[0], recipe, work, ctx, N)
    return {**out, "lab": srgb_to_lab(out["basecolor"].astype(np.float32))}


def test_gold_is_worn_to_a_dark_clay_where_it_stands_proud(maps, tmp_path):
    gold = build(maps, tmp_path, "gilding", bole=0.06)
    rail, field, groove = PROUD, V > 0.4, np.abs(V - 0.17) < 0.015
    middle = lambda sel: np.median(gold["lab"][sel], axis=0)  # noqa: E731
    assert middle(rail)[0] < middle(field)[0] - 4, "darker"
    assert middle(rail)[2] < middle(field)[2] - 3, "less yellow"
    clay = (gold["lab"][..., 1] / gold["lab"][..., 2] > 0.42)
    assert clay[rail].mean() > 0.3 and clay[field].mean() < 0.08
    assert np.median(gold["roughness"][groove]) > np.median(gold["roughness"][field]) + 0.03, "hollows are duller"
    assert middle(groove)[0] < middle(field)[0] - 3, "and brown with glaze"


def test_the_frieze_is_carved_worn_and_glazed_with_the_rest(maps, tmp_path):
    frieze = {**ROUND, "pattern": "leaf_bead"}
    plain, carved = build(maps, tmp_path, "gilding", bole=0.03), build(maps, tmp_path, "gilding", bole=0.03, frieze=frieze)
    height, foot = carve(frieze)
    tilt = lambda m: np.abs(m["normal"][..., :2]).sum(-1)  # noqa: E731
    band, rest = band_of(frieze), (V > 0.45) & (V < 0.55) & (np.abs(U - 0.5) < 0.2)
    assert tilt(carved)[band].mean() > 2 * tilt(plain)[band].mean()
    assert abs(tilt(carved)[rest].mean() - tilt(plain)[rest].mean()) < 0.3 * tilt(plain)[rest].mean()
    clay = carved["lab"][..., 1] / carved["lab"][..., 2] > 0.42
    floor = foot > 0.6
    assert clay[height > 0.85].mean() > clay[floor].mean() + 0.1
    assert np.median(carved["lab"][..., 0][floor]) < np.median(plain["lab"][..., 0][floor]) - 2
    assert {"of", "output"} <= set(vtd_recipe.SOURCES["frieze"])


def test_a_board_is_flakes_with_fibers(maps, tmp_path):
    board = build(maps, tmp_path, "chipboard", length=0.06, dark=0.12, damp=0.0)
    light = board["lab"][..., 0]
    assert 2.0 < light.std() < 9.0
    assert np.percentile(light, 95) - np.percentile(light, 5) > 8


def test_strands_hide_each_other():
    draw = lambda **k: vtd_grunge.generate("strands", PLACES.astype(np.float32), ALL, {"seed": 4, "length": 0.08, "width": 0.3, **k}, normals=FRONT.astype(np.float32), style="natural")  # noqa: E731
    tone, grain, relief, edge = (draw(output=o) for o in ("tone", "grain", "relief", "edge"))
    assert tone.std() > 0.15 and grain.std() > 0.05 and relief.std() > 0.02
    step = np.abs(np.diff(tone, axis=0))
    assert (step < 0.01).mean() > 0.6, "one tone for the whole of a flake"
    assert 0.02 < (edge > 0.5).mean() < 0.6
    inside = edge[1:] < 0.05
    assert step[~inside].mean() > 2 * step[inside].mean(), "it changes at the borders"
    along = [np.abs(np.diff(np.where(edge < 0.05, grain, np.nan), axis=a)) for a in (0, 1)]
    assert all(np.nanmean(d) > 0.005 for d in along)
    with pytest.raises(SystemExit):
        draw(output="holes")


def test_the_words_for_a_frame():
    assert vtd_brief.MATERIAL_CLASS["gilding"] == "paint" and vtd_brief.MATERIAL_CLASS["chipboard"] == "wood"
    errors, warnings = vtd_brief.check({"object": "gilded frame", "parts": [{"name": "frame", "material": "gilding", "params": {"frieze": ROUND, "bole": 0.1}}]})
    assert not errors and not warnings


def test_gilding_has_its_own_grain_and_not_that_of_enamel():
    assert vtd_wear.grain_row({"material": "gilding"}, "worn") == {"of": "gilding"}
    assert vtd_wear.grain_row({"material": "steel_painted"}, "worn")["of"] == "paint_aged"


# ---------------------------------------------------------------- check 53
def check(mine, orig, material="gilding"):
    job = types.SimpleNamespace(rep=vtd_check.Report(), covered=ALL, part_sel={"frame": ALL}, parts=[{"name": "frame", "material": material}], map=lambda name: np.where(PROUD, 0.75, 0.5),
                                judged=lambda words, area, least: [("frame", area)], lightness=lambda side: mine if side == "o" else orig)
    vtd_check.wear_goes_the_original_way(job)
    return [row["status"] for row in job.rep.rows]


def test_check_53():
    grain = np.random.default_rng(1).normal(0, 1.5, (N, N))
    worn = lambda step: 50 + grain + step * PROUD  # noqa: E731
    assert check(worn(-6), worn(-9)) == ["ok"]
    assert check(worn(+5), worn(-9)) == ["FAIL"], "chipped paint where gold is rubbed to its clay"
    assert check(worn(-1), worn(-9)) == ["FAIL"], "and no wear at all"
    assert check(worn(+8), worn(+12)) == ["ok"] and check(worn(-4), worn(+12)) == ["FAIL"]
    assert check(worn(+3), worn(-1)) == ["skip"], "the original shows no way"
    assert check(worn(+5), worn(-9), "marble") == [], "not a coat"
