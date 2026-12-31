"""Plastic that lived outdoors (rule 78): the material `plastic_aged`, what the wear layers leave to it, and check 56.
The body is a slab of 0.3 x 0.3 m that stands upright."""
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
from vtd_reference import srgb_to_lab  # noqa: E402

N, WIDE = 512, 0.3
V, U = (np.mgrid[0:N, 0:N] + 0.5) / N
HIGH = 1 - V
OFF = {"fade": 0, "film": 0, "mud": 0, "mud_bits": 0, "haze": 0, "crumbs": 0, "crumbs_fine": 0, "scuffs": 0, "rub": 0}


@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    folder = tmp_path_factory.mktemp("slab") / "maps"
    folder.mkdir()
    vtd_image.write_png16(folder / "position.png", np.stack([U, HIGH, 0 * U + 0.5], 2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", np.broadcast_to(np.float32([0.5, 0.5, 1.0]), (N, N, 3)).copy())
    for name, value in (("curvature", 128), ("curvature_wide", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255), ("coverage", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    Image.fromarray(np.full((N, N, 3), (1, 0, 0), np.uint8)).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [WIDE, WIDE, 0.05], "meters_per_px": WIDE / N, "bake_size": N}))
    return folder


def build(maps, work, **params):
    recipe = {"size": N, "maps": str(maps), "layers": [{"name": "all", "material": "plastic_aged", "params": params}]}
    ctx, story = lc.build_context(recipe, work, work, N)
    out = lc.finish(lc.composite_layers(recipe["layers"], ctx, work, work, N, None, story)[0], recipe, work, ctx, N)
    return {**out, "lab": srgb_to_lab(out["basecolor"].astype(np.float32))}


def test_the_crust_is_dull_low_down_and_leaves_the_color(maps, tmp_path):
    with_mud, without = build(maps, tmp_path, mud=0.35), build(maps, tmp_path, mud=0)
    dull = with_mud["roughness"] > 0.72
    assert dull[HIGH < 0.3].mean() > 0.5 and dull[HIGH > 0.85].mean() < 0.15
    assert (without["roughness"] > 0.72).mean() < 0.15
    change = np.linalg.norm(with_mud["lab"] - without["lab"], axis=-1)
    assert np.median(change[dull]) < 4, "mud takes the gloss, hardly the color"


def test_the_outline_of_the_crust_is_crisp(maps, tmp_path):
    rough = build(maps, tmp_path, **{**OFF, "mud": 0.4, "gloss_grain": 0})["roughness"]
    between = (rough > 0.55) & (rough < 0.7)
    assert between.mean() < 0.2
    dull = vtd_morph.gaussian_filter((rough > 0.62).astype(np.float32), 1) > 0.5
    assert 0.2 < dull.mean() < 0.6


def test_oil_runs_from_where_it_is_told_to_and_shines(maps, tmp_path):
    top = {"source": "map:position", "channel": "g", "wobble": 0, "levels": [0.93, 0.95]}
    oiled, dry = (build(maps, tmp_path, **OFF, oil=on, oil_from=top, runs=14, run_length=0.12) for on in (1, 0))
    wet = (dry["lab"][..., 0] - oiled["lab"][..., 0]) > 6
    assert 0.005 < wet.mean() < 0.2 and wet[HIGH < 0.45].mean() == 0
    assert np.median(oiled["roughness"][wet]) < 0.2 < np.median(oiled["roughness"][~wet])


def test_a_print_goes_in_patches_and_is_whole_beside_them(maps, tmp_path):
    panel = {"source": "map:position", "channel": "g", "wobble": 0, "levels": [0.49, 0.5]}
    lab = build(maps, tmp_path, **OFF, print=1, print_where=panel, print_worn=0.4, print_worn_where={"source": "map:position", "channel": "r", "wobble": 0})["lab"]
    ink = lab[..., 0] > 56
    assert ink[HIGH < 0.48].mean() < 0.01
    left, right = ink[(HIGH > 0.52) & (U < 0.35)].mean(), ink[(HIGH > 0.52) & (U > 0.65)].mean()
    assert left > 0.8 and right < 0.6, "gone where it is told to go first"
    half = (lab[..., 0] > 42) & (lab[..., 0] < 66)
    assert half[HIGH > 0.52].mean() < 0.15, "gone or whole, hardly anything thinned"


def test_the_general_wear_of_plastic_stays_off_it():
    rows = json.loads((ROOT / "library/conditions.json").read_text())
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("effect") in ("fade", "wear", "scratches", "dust") and "plastic" in node.get("classes", ["plastic"]):
                found.append("plastic_aged" in node.get("not_on", ()))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(rows)
    assert found and all(found)


def test_the_words_for_old_plastic():
    assert vtd_brief.MATERIAL_CLASS["plastic_aged"] == "plastic"
    errors, warnings = vtd_brief.check({"object": "old crate", "parts": [{"name": "body", "material": "plastic_aged", "params": {"mud": 0.4}}]})
    assert not errors and not warnings


# ---------------------------------------------------------------- check 56
def check(mine, orig, material="plastic_aged"):
    places = np.stack([U, HIGH, 0 * U], 2)
    part = {"name": "body", "material": material}
    job = types.SimpleNamespace(rep=vtd_check.Report(), covered=np.ones((N, N), bool), size=N, parts=[part], part_sel={"body": np.ones((N, N), bool)},
                                map=lambda name, channel=0: places[..., channel], get=lambda side, name: mine if side == "o" else orig)
    vtd_check.plastic_two_surfaces(job)
    return [row["status"] for row in job.rep.rows]


def test_check_56():
    rng = np.random.default_rng(5)
    clouds = vtd_morph.gaussian_filter(rng.normal(size=(N, N)).astype(np.float32), 6)
    clouds = clouds / clouds.std()
    gloss = lambda where, dull=0.88, clean=0.3: np.where(clouds < where, dull, clean) + rng.normal(0, 0.03, (N, N))  # noqa: E731
    low = np.where(HIGH < 0.5, 0.4, -1.2)
    assert check(gloss(low + 0.1), gloss(low)) == ["ok"]
    assert check(gloss(low + 0.1), gloss(low), "plastic") == ["ok"], "any material of the class may do it"
    assert check(gloss(low, 0.5), gloss(low)) == ["FAIL"], "one even gloss"
    assert check(gloss(low[::-1]), gloss(low)) == ["FAIL"], "dull at the top in place of the foot"
    assert check(gloss(low), gloss(low, 0.45)) == ["skip"], "the original has one surface"
    assert check(gloss(low), gloss(low), "steel_painted") == []
