"""Bare clay (rule 61): the material terracotta, its film and salts, "filled", and check 39. A cup, 0.2 m high, seen as two
upright walls: the left half of the map is its outside, the right half its inside."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import vtd_brief  # noqa: E402
import vtd_check  # noqa: E402
import vtd_image  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_regions  # noqa: E402
import vtd_spectrum  # noqa: E402
import vtd_wear  # noqa: E402

N = 512
POT = {"object": "clay cup", "condition": "worn", "parts": [{"name": "pot", "material": "terracotta", "color": "#9b604d", "roughness": 0.5}]}


@pytest.fixture(scope="module")
def cup(tmp_path_factory):
    folder = tmp_path_factory.mktemp("cup")
    v, u = (np.mgrid[0:N, 0:N] + 0.5) / N
    inside = u >= 0.5
    vtd_image.write_png16(folder / "position.png", np.stack([u, 1.0 - v, np.where(inside, 0.4, 0.9)], axis=2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", np.broadcast_to(np.float32([0.5, 0.5, 1.0]), (N, N, 3)).astype(np.float32))
    for name, value in (("curvature", 128), ("ambient_occlusion", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    Image.fromarray(np.where(inside, 40, 255).astype(np.uint8)).save(folder / "ambient_occlusion_far.png")
    island = np.zeros((N, N, 3), np.uint8)
    island[..., 0] = np.where(inside, 2, 1)
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [0.2, 0.2, 0.2], "meters_per_px": 0.0004, "bake_size": N}))
    return folder


def tool(script, *args):
    done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]


def made(cup, tmp_path, brief, name="out"):
    path = tmp_path / f"{name}.json"
    path.write_text(json.dumps({"size": N, **brief}))
    recipe = tmp_path / f"{name}_recipe.json"
    tool("vtd_prop.py", "build", path, cup, "--out", recipe)
    tool("layer_composite.py", recipe, "--out", tmp_path / name)
    color = np.asarray(Image.open(tmp_path / name / "basecolor.png").convert("RGB"), np.float32) / 255.0
    rough = vtd_reference.read_image(tmp_path / name / "roughness.png", N)
    return vtd_spectrum.to_lab(color), rough if rough.ndim == 2 else rough[..., 0]


@pytest.mark.parametrize("name, cls", [("terracotta_pot", "clay"), ("vaso_de_barro", "clay"), ("roof_tiles", "clay"), ("M_Brick", "stone"), ("glazed_pot", "ceramic")])
def test_clay_is_a_class_of_its_own(name, cls):
    assert vtd_regions.classify({"material": name})[0] == cls


@pytest.mark.parametrize("text", ["old terracotta flower pot", "vaso de barro velho", "clay jug"])
def test_a_sentence_about_clay_is_bare_clay(text):
    brief, _ = vtd_brief.complete({"object": text})
    assert [p["material"] for p in brief["parts"]] == ["terracotta"]


def test_a_glazed_pot_is_still_glazed():
    assert vtd_brief.complete({"object": "vaso de cerâmica"})[0]["parts"][0]["material"] == "ceramic_glazed"


def test_only_clay_gets_salts_and_a_film():
    for material, wanted in (("terracotta", {"film", "film_warm", "salts", "crystals"}), ("concrete", set()), ("ceramic_glazed", set())):
        parts = [{"name": "a", "material": material, "color": "#9b604d"}]
        layers, _ = vtd_wear.wear({"object": "x", "parts": parts, "condition": "worn"}, parts, "worn", 1, [])
        assert {x["name"] for x in layers} & {"film", "film_warm", "salts", "crystals"} == wanted, material


@pytest.mark.parametrize("brief, films", [({"wear": {"stains": 0}}, []), ({"wear": {"stains": {"off": ["b"]}}}, ["film"]), ({"_b": 0.5}, ["film a", "film b"])])
def test_salts_find_the_film_under_the_name_it_got(brief, films):
    parts = [{"name": n, "material": "terracotta", "color": "#9b604d", **({"wear": {"stains": brief["_b"]}} if n == "b" and "_b" in brief else {})} for n in "ab"]
    layers, _ = vtd_wear.wear({"object": "x", "parts": parts, "condition": "worn", **brief}, parts, "worn", 1, [])
    salts = next(x for x in layers if x["name"].startswith("salts"))
    assert [d["mask"]["source"][6:] for d in salts["mask"]["drivers"] if str(d["mask"]["source"]).startswith("layer:")] == films
    assert set(films) <= {x["name"] for x in layers}


def test_stains_take_the_red_and_the_gloss_and_leave_the_light(cup, tmp_path):
    lab, rough = made(cup, tmp_path, POT)
    outside = np.zeros((N, N), bool)
    outside[:, 8:N // 2 - 8] = True
    red, light = (lab[:, 8:N // 2 - 8, i].reshape(N // 8, 8, -1, 8).mean(axis=(1, 3)) for i in (1, 0))  # places, not the single crumbs of salt
    assert np.percentile(red, 90) - np.percentile(red, 10) > 1.2 * (np.percentile(light, 90) - np.percentile(light, 10))
    assert vtd_check.stain_link(lab, rough, outside) > vtd_check.LIMITS["clay_stain"]


def test_what_it_held_stained_the_inside_up_to_the_line(cup, tmp_path):
    held = {**POT, "condition": "clean", "filled": {"with": "soil", "level": 0.6}}
    lab, rough = made(cup, tmp_path, held)
    plain, dry = made(cup, tmp_path, {**POT, "condition": "clean"}, "plain")
    rows = lambda low, high: slice(int(N * (1 - high)), int(N * (1 - low)))  # noqa: E731  heights 0-1 of the cup
    left, right = slice(8, N // 2 - 8), slice(N // 2 + 8, N - 8)
    assert np.abs(lab[:, left] - plain[:, left]).max() < 1.0, "the outside keeps its color"
    below, above = lab[rows(0.1, 0.45), right], lab[rows(0.95, 0.99), right]
    assert np.median(below[..., 1]) < 10 < np.median(above[..., 1]), "hardly red below the line, clay at the top"
    assert abs(np.median(below[..., 0]) - np.median(plain[..., 0])) < 6, "as light as the clay"
    assert np.median(rough[rows(0.1, 0.45), right]) > np.median(dry[rows(0.1, 0.45), right]) + 0.2
    assert (below[..., 1] > 14).mean() < 0.01, "solid: no holes in it"


def test_filled_says_what_is_wrong(cup, tmp_path):
    with pytest.raises(SystemExit, match="soil and water"):
        vtd_wear.filled({"filled": {"with": "gold"}}, POT["parts"], 1)
    _, warnings = vtd_brief.check({**POT, "filled": {"levle": 0.5}})
    assert any("levle" in w for w in warnings)
    assert vtd_wear.filled(POT, POT["parts"], 1) == []


def test_dirt_painted_over_clay_does_not_link_red_and_gloss():
    rng = np.random.default_rng(1)
    coarse = np.kron(rng.random((128, 128)), np.ones((4, 4)))
    other = np.kron(rng.random((128, 128)), np.ones((4, 4)))
    lab = np.zeros((N, N, 3), np.float32)
    lab[..., 1] = 10 + 12 * coarse
    every = np.ones((N, N), bool)
    assert vtd_check.stain_link(lab, (0.8 - 0.3 * coarse).astype(np.float32), every) > 0.99
    assert vtd_check.stain_link(lab, (0.8 - 0.3 * other).astype(np.float32), every) < 0.1
    assert vtd_check.stain_link(np.zeros_like(lab), other.astype(np.float32), every) is None, "no stain, nothing to say"


def test_rings_are_level_and_gone_when_told(cup, tmp_path):
    tilt = {}
    for rings in (0.0, 1.0):
        recipe = {"size": N, "maps": str(cup), "physical_scale": True, "look": 2, "bbox_size": [0.2, 0.2, 0.2],
                  "layers": [{"name": "c", "material": "terracotta", "params": {"rings": rings, "rings_inside": rings, "lumps": 0, "pits": 0}}]}
        path = tmp_path / f"r{rings}.json"
        path.write_text(json.dumps(recipe))
        tool("layer_composite.py", path, "--out", tmp_path / f"r{rings}")
        normal = vtd_reference.read_image(tmp_path / f"r{rings}" / "normal.png", N)[..., :2] - 0.5
        tilt[rings] = [float(np.abs(normal[..., i].mean(axis=1)).mean()) for i in (0, 1)]
    assert tilt[1.0][1] > 5 * tilt[0.0][1] and tilt[1.0][1] > 5 * tilt[1.0][0], tilt
