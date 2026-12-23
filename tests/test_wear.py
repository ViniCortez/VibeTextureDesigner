"""vtd_wear.py, vtd_look1.py and the look-2 build: seeds, amounts, exposure, what rusts and what a chip shows."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import synthetic_maps  # noqa: E402
import vtd_brief  # noqa: E402
import vtd_wear  # noqa: E402

DATA = Path(__file__).parent / "data"
STEEL = {"name": "body", "material": "steel_painted", "color": "#4f5f3e"}


@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    folder = tmp_path_factory.mktemp("prop") / "maps"
    synthetic_maps.build(folder, 128, (0.4, 0.4, 0.3))
    synthetic_maps.add_islands(folder)
    return folder


def build(maps, brief, name="recipe"):
    folder = maps.parent
    (folder / f"{name}_brief.json").write_text(json.dumps({"size": 128, **brief}))
    run = subprocess.run([sys.executable, str(ROOT / "tools/vtd_prop.py"), "build", str(folder / f"{name}_brief.json"), str(maps), "--out", str(folder / f"{name}.json")],
                         capture_output=True, text=True)
    return (json.loads((folder / f"{name}.json").read_text()) if run.returncode == 0 else None), run


def composite(maps, name="recipe"):
    out = maps.parent / name
    run = subprocess.run([sys.executable, str(ROOT / "tools/layer_composite.py"), str(maps.parent / f"{name}.json"), "--out", str(out)], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-800:]
    report = json.loads(run.stdout[run.stdout.index("{"):])
    return {line["layer"]: line.get("coverage", 0.0) for line in report["layers"]}, run.stderr


def stack(condition, *parts, **brief):
    layers, notes = vtd_wear.wear({"parts": list(parts), **brief}, list(parts), condition, 0, [])
    return {layer["name"]: layer for layer in layers}, notes


def share(layer):
    return layer["mask"]["params"]["share"]


def test_look_1_still_gives_the_old_recipe(tmp_path):
    synthetic_maps.build(tmp_path / "maps", 64)
    synthetic_maps.add_islands(tmp_path / "maps")
    subprocess.run([sys.executable, str(ROOT / "tools/vtd_prop.py"), "build", str(DATA / "look1_brief.json"), str(tmp_path / "maps"), "--out", str(tmp_path / "r.json")],
                   check=True, capture_output=True)
    made = json.loads((tmp_path / "r.json").read_text().replace(str(tmp_path / "maps"), "MAPS"))
    assert made == json.loads((DATA / "look1_recipe.json").read_text())


def test_a_new_build_uses_look_2(maps):
    recipe, run = build(maps, {"parts": [STEEL], "object": "used jerrycan"})
    assert recipe["noise_style"] == "natural" and recipe["noise_space"] == "isotropic" and recipe["dirt_soften"] == {"style": "torn"}
    assert "WARNING" not in run.stderr and "ERROR" not in run.stderr
    assert recipe["layers"][0]["detail"][0]["source"] == "spectrum"
    rest = next(layer["rest"] for layer in recipe["layers"] if "rest" in layer)
    assert rest["fine"] <= 0.2 and rest["thin"] > 0


def test_every_condition_builds_runs_and_differs(maps):
    chips = []
    for condition in ("clean", "light", "used", "worn", "heavy"):
        _, run = build(maps, {"parts": [STEEL], "condition": condition, "seed": 3}, condition)
        assert run.returncode == 0, run.stderr
        cover, _ = composite(maps, condition)
        chips.append(cover.get("chips", 0.0))
        if condition == "clean":
            assert set(cover) <= {"body", "shelter", "rest"}, "clean is clean"
    assert chips[0] == chips[1] == 0
    assert 0.006 < chips[2] < chips[3] < chips[4] < 0.09
    colors = [np.asarray(Image.open(maps.parent / c / "basecolor.png"), np.float32) for c in ("clean", "light", "used", "worn", "heavy")]
    for a, b in zip(colors, colors[1:]):
        assert np.abs(a - b).mean() > 0.8


def test_amounts_multiply_and_split_by_part():
    two = {**STEEL, "name": "lid", "wear": {"grime": 0.3}}
    layers, _ = stack("used", STEEL, two)
    assert layers["grime lid"]["opacity"] == pytest.approx(0.3 * layers["grime body"]["opacity"])  # it used to act as 1
    assert "only" not in layers["dust"]
    base = share(layers["chips"])
    assert share(stack("used", STEEL, wear={"chips": 0.5})[0]["chips"]) == pytest.approx(base / 2)
    assert "chips" not in stack("used", STEEL, wear={"chips": 0})[0]
    assert "chips" not in stack("used", STEEL, skip=["chips"])[0]
    assert "scratches" not in stack("light", STEEL, wear={"fine_scratches": 0})[0], "the old name still counts"


def test_two_effects_of_one_kind_keep_their_own_amounts():
    layers, _ = stack("heavy", STEEL, wear={"rust_spots": 0.2, "rust_edges": 2})
    plain, _ = stack("heavy", STEEL)
    assert share(layers["rust_spots"]) == pytest.approx(0.2 * share(plain["rust_spots"]), rel=0.01)
    assert share(layers["rust_edges"]) == pytest.approx(2 * share(plain["rust_edges"]), rel=0.01)


def test_wear_can_add_an_effect_its_condition_lacks():
    assert "rust_spots" not in stack("used", STEEL)[0]
    assert "rust_spots" in stack("used", STEEL, wear={"rust_spots": 0.5})[0]
    layers, _ = stack("clean", STEEL, {**STEEL, "name": "lid", "wear": {"chips": 1}})
    assert set(layers) == {"chips", "chips_rim"} and layers["chips"]["only"] == {"name": ["lid"]}


@pytest.mark.parametrize("part, rust", [
    ({"material": "steel_painted"}, True), ({"material": "steel_bare"}, True), ({"material": "brass"}, False), ({"material": "copper"}, False),
    ({"material": "aluminum"}, False), ({"material": "concrete"}, False), ({"material": "plaster_painted"}, False), ({}, False), ({"material": "plastic"}, False),
    ({"material": "steel_painted", "substrate": {"material": "aluminum"}}, False), ({"material": "steel_painted", "substrate": {"material": "wood_varnished"}}, False),
    ({"fill": {"basecolor": "#8c8c88", "metallic": 1}, "class": "metal"}, True), ({"fill": {"basecolor": "#c9a864", "metallic": 1}, "class": "metal"}, False)])
def test_only_steel_and_iron_rust(part, rust):
    layers, notes = stack("heavy", {"name": "body", **part}, wear={"rust_edges": 1})
    assert any(name.startswith("rust") for name in layers) == rust
    assert bool(notes) != rust, "a brief that asks for rust on brass hears why nothing came"


@pytest.mark.parametrize("part, brief, why", [
    (STEEL, {"wear": {"dust": 1}, "skip": ["dust"]}, 'the brief\'s own "skip" drops it'),
    (STEEL, {"wear": {"dust": {"amount": 1, "off": ["body"]}}}, '"on", "off" and the amounts leave no part to it'),
    ({"material": "brass"}, {"wear": {"rust_edges": 1}}, "only steel and iron rust"),
    ({"material": "brass"}, {"wear": {"chips": 1}}, "it is for paint"),
    ({"material": "steel_painted", "substrate": {"material": "wood_varnished"}}, {"wear": {"dents": 1}}, "it is for metal, paint over metal")])
def test_an_effect_that_was_asked_for_and_draws_nothing_says_why(part, brief, why):
    # An effect in "wear" and in "skip" printed an empty reason.
    layers, notes = stack("used", {"name": "body", **part}, **brief)
    effect = next(iter(brief["wear"]))
    assert effect not in layers and notes == [f'"{effect}" does nothing here: {why}']


def test_cast_iron_rusts_all_over_and_does_not_dent(maps):
    iron, rust = {"name": "body", "material": "cast_iron"}, []
    for condition in ("clean", "light", "used", "worn", "heavy"):
        recipe, _ = build(maps, {"parts": [iron], "condition": condition, "seed": 3})
        layers = {layer["name"]: layer for layer in recipe["layers"]}
        rust.append(layers["body"]["params"]["rust"])
        assert not {"dents", "tarnish", "rust_edges", "rust_spots"} & set(layers), "flakes of rust and dents are for sheet"
        assert layers["body"]["detail"][0]["amount"]["normal"] == 0.0, "\"skin\" says how rough a casting is, not its age"
    assert rust[0] == 0 and rust == sorted(rust) and rust[-1] > 0.7
    assert build(maps, {"parts": [{**iron, "params": {"rust": 0.5}}], "condition": "heavy"})[0]["layers"][0]["params"]["rust"] == 0.5
    assert "cast iron does not dent" in stack("used", iron, wear={"dents": 1})[1][0]


def test_a_chip_shows_what_is_under_the_paint():
    assert stack("used", STEEL)[0]["chips"]["material"] == "steel_bare"
    wood = stack("used", {**STEEL, "substrate": {"material": "wood_varnished", "color": "#7a5b46"}})[0]["chips"]
    assert wood["material"] == "wood_varnished" and wood["mask"]["name"] == "wood_flakes" and wood["params"]["color"][0] > wood["params"]["color"][2]
    assert wood["step_mm"] < 0 and wood["halo"]["adjust"]["tint"][0] < 1, "the paint stands over the wood and is dirty beside a flake"
    plaster = stack("used", {"name": "wall", "material": "plaster_painted"})[0]["chips"]
    assert "material" not in plaster and plaster["fill"]["metallic"] == 0


def test_no_scratch_dirt_or_dust_has_a_height_and_dust_is_color_only():
    for effect, rows in vtd_brief.library("conditions")["effects"].items():
        for row in rows:
            if row["effect"] in ("scratches", "dirt", "dust", "stains", "fade") or (row["effect"] == "wear" and not row.get("feature")):
                assert "height" not in row.get("fill", {}) and not (row.get("detail") or {}).get("height"), effect
            if row["effect"] == "dust":
                assert set(row["fill"]) == {"basecolor"}


def test_relief_features_stay_off_beside_the_objects_own_normal_map(maps):
    box = {"name": "body", "material": "cardboard"}
    names = lambda recipe: {layer["name"] for layer in recipe["layers"]}
    assert {"creases", "wrinkles"} <= names(build(maps, {"parts": [box]})[0])
    shutil.copy(maps / "world_space_normals.png", maps.parent / "own.png")
    recipe, run = build(maps, {"parts": [box], "base_normal": "own.png", "wear": {"creases": 1}})
    assert not {"creases", "wrinkles"} & names(recipe) and "own normal map" in run.stderr


def exposed(condition="used", part=STEEL, **brief):
    return {layer["name"]: layer for layer in vtd_wear.exposure({"parts": [part], **brief}, [part], condition, 0)}


def test_exposure_follows_condition_brief_and_part():
    rough = lambda layers: layers["shelter"]["adjust"]["roughness"]
    assert rough(exposed("clean")) < rough(exposed("light")) < rough(exposed("used")) < rough(exposed("worn"))
    assert exposed()["touch"]["adjust"]["roughness"] < 0 < exposed()["ground"]["adjust"]["roughness"]
    assert exposed(exposure=0) == {} and exposed(part={**STEEL, "exposure": 0}) == {}
    assert set(exposed(exposure={"ground": 0})) == {"shelter", "touch"}


def test_exposure_does_not_darken_twice():
    tint = lambda layers: layers["shelter"]["adjust"].get("tint", [1])[0]
    assert tint(exposed()) < tint(exposed(occlusion=0.25)) < tint(exposed(occlusion=0.5)) == 1
    leather = exposed(part={"name": "seat", "material": "leather"})["shelter"]["adjust"]
    if any(layer["name"] == "sheltered" for layer in vtd_brief.material("leather")["layers"]):
        assert "roughness" not in leather, "the material brings its own matte gaps"
    pot = {"name": "pot", "material": "brass"}
    ops = exposed(part=pot, interior=True)["shelter"]["mask"]["ops"]
    assert any(op["source"] == "map:ambient_occlusion_far" for op in ops), "the inside belongs to \"interior\""


def test_interior_ages_the_parts_own_color():
    steel = {"name": "pot", "material": "steel_bare", "color": "#b0b0ac"}
    layer = vtd_wear.interior({"interior": True}, [steel])[0]
    assert "fill" not in layer and layer["adjust"]["tint"] == [0.76] * 3  # it used to paint a steel pot brass brown
    brown = vtd_wear.interior({"interior": {"color": "#58585a"}}, [steel])[0]["adjust"]["tint"]
    assert brown == pytest.approx([0x58 / 0xb0, 0x58 / 0xb0, 0x5a / 0xac], abs=0.01)


def test_a_covered_edge_of_bare_metal_and_glaze_stays_bright():
    """The lid's edge and the mouth of a pot lie in the occlusion of each other and are the lightest places of the original."""
    edges = lambda layer: [op for op in layer["mask"]["ops"] if op["source"] == "map:curvature_wide"]
    for name in ("brass", "ceramic_glazed"):
        pot = {"name": "pot", "material": name}
        for layer in (exposed(part=pot)["shelter"], vtd_wear.interior({"interior": True}, [pot])[0]):
            assert len(edges(layer)) == 1 and edges(layer)[0]["levels"][0] > edges(layer)[0]["levels"][1] > 0.5, name
    assert not edges(exposed()["shelter"])  # painted steel: a covered edge is as dark as the rest of the corner


def test_seeds_differ_by_object_and_part_and_can_be_pinned(maps):
    seeds = lambda text: sorted(set(vtd_wear.json.dumps(text).split('"seed": ')[1:]))
    recipes = [build(maps, {"parts": [STEEL, {**STEEL, "name": "lid", "where": {"position": {"min": 0.8}}}], "object": o})[0] for o in ("used red drum", "used green can", "used red drum")]
    assert recipes[0] == recipes[2] and seeds(recipes[0]["layers"]) != seeds(recipes[1]["layers"])
    a, b = recipes[0]["layers"][:2]
    assert a["params"]["seed"] != b["params"]["seed"]
    pinned = build(maps, {"parts": [STEEL], "object": "x", "seed": 0})[0]["layers"]
    chips = next(layer for layer in pinned if layer["name"] == "chips")
    assert chips["mask"]["params"]["seed"] == 5 and "seed" not in pinned[0]["params"]


def test_metal_fills_are_metal_and_a_part_can_set_metallic(maps):
    layers = build(maps, {"parts": [{"name": "a", "fill": {"basecolor": "#999999"}, "class": "metal"},
                                    {"name": "b", "material": "steel_painted", "metallic": 0.4, "where": {"position": {"min": 0.5}}}]})[0]["layers"]
    assert layers[0]["fill"]["metallic"] == 1.0
    assert next(layer for layer in layers if layer["name"] == "b metallic")["fill"] == {"metallic": 0.4}


def test_a_scan_takes_the_parts_color_and_roughness(maps):
    scan = maps.parent / "wood"
    scan.mkdir(exist_ok=True)
    Image.new("RGB", (8, 8), (100, 80, 60)).save(scan / "basecolor.png")
    Image.new("L", (8, 8), 153).save(scan / "roughness.png")
    layer = build(maps, {"parts": [{"name": "a", "textures": "wood", "class": "wood", "color": "#c8a03c", "roughness": 0.4}]})[0]["layers"][0]
    assert layer["tint"] == pytest.approx([2.0, 2.0, 1.0], abs=0.02)
    assert layer["roughness_remap"] == pytest.approx([-0.2, 0.8], abs=0.01)


def test_missing_islands_and_empty_parts_are_said(maps):
    _, run = build(maps, {"parts": [STEEL, {**STEEL, "name": "lid", "where": {"islands": [999]}}]})
    assert "no island 999" in run.stderr and 'part "lid" covers nothing' in run.stderr
