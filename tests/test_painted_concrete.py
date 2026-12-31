"""Paint on concrete that stood outdoors (rule 77): the mask source `stripes`, the material `concrete_painted`, and check 55.
The body is a slab of 0.6 x 0.6 m that stands upright."""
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
import vtd_image  # noqa: E402
import vtd_morph  # noqa: E402
import vtd_recipe  # noqa: E402
from vtd_reference import srgb_to_lab  # noqa: E402

N, WIDE = 512, 0.6
TEXEL = WIDE / N
V, U = (np.mgrid[0:N, 0:N] + 0.5) / N
HIGH = 1 - V
EXTENT = np.array([WIDE, WIDE, 0.05])
WHITE, BLACK = np.array([68.0, 0.8, 9.2]), np.array([27.2, 0.6, 4.1])
SOIL = np.array([46.2, 2.9, 13.6])


@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    folder = tmp_path_factory.mktemp("slab") / "maps"
    folder.mkdir()
    vtd_image.write_png16(folder / "position.png", np.stack([U, HIGH, 0 * U + 0.5], 2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", np.broadcast_to(np.float32([0.5, 0.5, 1.0]), (N, N, 3)).copy())
    for name, value in (("curvature", 128), ("curvature_wide", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255), ("coverage", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    Image.fromarray(np.full((N, N, 3), (1, 0, 0), np.uint8)).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": EXTENT.tolist(), "meters_per_px": TEXEL, "bake_size": N}))
    return folder


@pytest.fixture(scope="module")
def slab(maps, tmp_path_factory):
    work = tmp_path_factory.mktemp("work")
    return lc.build_context({"size": N, "maps": str(maps), "layers": []}, work, work, N)[0]


# ---------------------------------------------------------------- stripes
def stripes(slab, **spec):
    return slab.evaluate({"source": "stripes", "wander_mm": 0, **spec})


def test_blocks_by_their_edges(slab):
    mask = stripes(slab, edges=[0.25, 0.5, 0.75])
    for low, high, value in ((0.0, 0.24, 0), (0.26, 0.49, 1), (0.51, 0.74, 0), (0.76, 1.0, 1)):
        inside = (U > low) & (U < high)
        assert mask[inside].mean() == pytest.approx(value, abs=0.01)
    assert ((mask > 0.1) & (mask < 0.9)).mean() < 0.02, "a crisp border"


def test_blocks_by_their_width_start_and_share(slab):
    assert stripes(slab, every_m=0.1).mean() == pytest.approx(0.5, abs=0.02)
    assert stripes(slab, every_m=0.1, share=0.25).mean() == pytest.approx(0.25, abs=0.02)
    moved = stripes(slab, every_m=0.1, start_m=0.1)
    assert np.abs(moved + stripes(slab, every_m=0.1) - 1).mean() < 0.02


def test_stripes_run_up_or_slanted(slab):
    assert np.ptp(stripes(slab, every_m=0.1, along="up"), axis=1).max() < 0.05
    slanted = stripes(slab, every_m=0.1, along=[1, 1, 0])
    step = 40
    assert np.abs(slanted[step:, step:] - slanted[:-step, :-step]).mean() < 0.02, "the same along the other diagonal"
    assert np.abs(slanted[:, step:] - slanted[:, :-step]).mean() > 0.2


def test_the_hand_strays_and_the_seed_changes_it(slab):
    straight, one, two = (stripes(slab, edges=[0.5], wander_mm=w, seed=s) for w, s in ((0, 0), (6, 1), (6, 2)))
    off = lambda mask: (mask > 0.5).sum(1) * TEXEL  # noqa: E731
    assert np.std(off(straight)) < 0.0005 < np.std(off(one)) < 0.012
    assert np.abs(off(one) - off(two)).max() > 0.001


def test_the_border_alone(slab):
    line = stripes(slab, edges=[0.5], output="border", width_mm=30)
    assert (line > 0.5).mean() * WIDE == pytest.approx(0.03, abs=0.004)
    assert line[:, N // 2].min() > 0.9 and line[:, : N // 4].max() == 0


def test_stripes_say_what_they_lack(slab):
    for spec in ({}, {"along": "sideways", "every_m": 0.1}):
        with pytest.raises(SystemExit):
            stripes(slab, **spec)
    assert {"along", "edges", "every_m", "share", "wander_mm", "output"} <= set(vtd_recipe.SOURCES["stripes"])


# ---------------------------------------------------------------- the material
def build(maps, work, **params):
    recipe = {"size": N, "maps": str(maps), "layers": [{"name": "all", "material": "concrete_painted", "params": params}]}
    ctx, story = lc.build_context(recipe, work, work, N)
    out = lc.finish(lc.composite_layers(recipe["layers"], ctx, work, work, N, None, story)[0], recipe, work, ctx, N)
    return {**out, "lab": srgb_to_lab(out["basecolor"].astype(np.float32))}


def bare_of(lab):
    return np.linalg.norm(lab - SOIL, axis=-1) < np.linalg.norm(lab - WHITE, axis=-1)


CLEAN = {"film": 0, "pits": 0}


def test_the_coat_is_gone_down_to_the_brown_concrete_first_at_the_foot(maps, tmp_path):
    some, much = (build(maps, tmp_path, bare=share, gouges=0, **CLEAN) for share in (0.15, 0.4))
    gone = [bare_of(b["lab"]) for b in (some, much)]
    assert gone[0].mean() == pytest.approx(0.15, abs=0.07) and gone[1].mean() == pytest.approx(0.4, abs=0.1)
    assert gone[1][HIGH < 0.1].mean() > 1.4 * gone[1][(HIGH > 0.6) & (HIGH < 0.85)].mean()
    middle = np.median(much["lab"][gone[1]], axis=0)
    assert middle[2] > np.median(much["lab"][~gone[1]], axis=0)[2] + 2 and middle[0] < 52, "browner than the coat, not new grey"
    assert np.median(much["roughness"][gone[1]]) > np.median(much["roughness"][~gone[1]]) + 0.02


def test_the_outline_is_crisp_and_the_coat_warms_before_it(maps, tmp_path):
    slab = build(maps, tmp_path, bare=0.3, gouges=0, grain=0, **CLEAN)
    gone = bare_of(slab["lab"])
    away = vtd_morph.distance_transform_edt(~gone) * TEXEL
    near, far = (away > 0.004) & (away < 0.012), away > 0.04
    assert slab["lab"][..., 2][near].mean() > slab["lab"][..., 2][far].mean() + 0.3
    assert slab["roughness"][near].mean() > slab["roughness"][far].mean() + 0.005
    between = np.abs(slab["lab"][..., 0] - 57) < 4
    assert between.mean() < 0.1, "either coat or concrete, hardly anything half gone"


def test_two_colors_in_blocks_and_one_without(maps, tmp_path):
    blocks = {"source": "stripes", "along": "x", "edges": [0.5], "wander_mm": 0}
    two = build(maps, tmp_path, second=1, blocks=blocks, bare=0.1, gouges=0, **CLEAN)["lab"]
    left, right = np.median(two[U < 0.45], axis=0), np.median(two[U > 0.55], axis=0)
    assert np.linalg.norm(left - WHITE) < 4 and np.linalg.norm(right - BLACK) < 6
    one = build(maps, tmp_path, blocks=blocks, bare=0.1, gouges=0, **CLEAN)["lab"]
    assert np.linalg.norm(np.median(one[U > 0.55], axis=0) - WHITE) < 4


def test_the_film_stays_on_its_side(maps, tmp_path):
    side = {"source": "map:position", "channel": "r", "levels": [0.5, 0.52]}
    dirty = build(maps, tmp_path, film=0.7, film_where=side, bare=0, gouges=0, pits=0)["lab"][..., 0]
    clean = build(maps, tmp_path, film=0, bare=0, gouges=0, pits=0)["lab"][..., 0]
    change = clean - dirty
    assert change[U > 0.6].mean() > 6 and abs(change[U < 0.48].mean()) < 0.5, "a share larger than the side does not spill"


def test_the_words_for_painted_concrete():
    assert vtd_brief.MATERIAL_CLASS["concrete_painted"] == "stone"
    errors, warnings = vtd_brief.check({"object": "old bollard", "parts": [{"name": "post", "material": "concrete_painted", "params": {"bare": 0.4}}]})
    assert not errors and not warnings


# ---------------------------------------------------------------- check 55
def color(text):
    return [int(text[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def check(mine, orig, *parts):
    places = np.stack([U, HIGH, 0 * U], 2)
    job = types.SimpleNamespace(rep=vtd_check.Report(), covered=np.ones((N, N), bool), size=N, parts=[p for p, _ in parts], part_sel={p["name"]: s for p, s in parts},
                                map=lambda name, channel=0: places[..., channel], lab=lambda side: mine if side == "o" else orig)
    vtd_check.coat_is_gone(job)
    return [row["status"] for row in job.rep.rows]


def test_check_55():
    rng = np.random.default_rng(3)
    patches = vtd_morph.gaussian_filter(rng.normal(size=(N, N)).astype(np.float32), 5)
    patches = patches / patches.std()
    coat = lambda gone, white=WHITE: np.where((patches < gone)[..., None], SOIL, np.where((U < 0.5)[..., None], white, BLACK)) + rng.normal(0, 0.8, (N, N, 3))  # noqa: E731
    foot = np.where(HIGH < 0.3, 1.5, -0.6)
    both = [({"name": "body", "material": "concrete_painted", "params": {"second": 1}}, np.ones((N, N), bool))]
    halves = [({"name": "a", "material": "plaster_painted", "params": {"color": color("#aca495")}}, U < 0.5), ({"name": "b", "material": "plaster_painted", "params": {"color": color("#434039")}}, U >= 0.5)]
    for parts in (both, halves):
        assert check(coat(foot + 0.1), coat(foot), *parts) == ["ok"]
        assert check(coat(-9), coat(foot), *parts) == ["FAIL"], "a whole coat where the original's is gone"
        assert check(coat(9), coat(foot), *parts) == ["FAIL"], "and none at all"
        assert check(coat(foot[::-1]), coat(foot), *parts) == ["FAIL"], "gone at the top in place of the foot"
        assert check(coat(foot), coat(-9), *parts) == ["skip"], "the original's coat is whole"
    assert check(coat(foot, WHITE + np.array([2.5, 0, -1.5])), coat(foot), *both) == ["ok"], "a slightly other white is still the coat"
    assert check(coat(-9), coat(foot), ({"name": "body", "material": "concrete"}, np.ones((N, N), bool))) == []
