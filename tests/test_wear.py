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
import vtd_image  # noqa: E402
import vtd_look1  # noqa: E402
import vtd_spectrum  # noqa: E402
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


# Coverage (% of the mesh) of each preset in a recipe from before the review, composited with the code of that time.
OLD_COVERAGE = {"rust_edges": 10.99, "edge_chips": 1.84, "cavity_dirt": 12.17, "ground_dirt": 21.98, "top_dust": 7.08, "water_stains": 14.03,
                "rust_spots": 6.44, "handling_wear": 5.55, "sun_fade": 11.2, "surface_scratches": 6.42}


def test_an_old_recipe_keeps_the_wear_it_was_made_with(tmp_path):
    # The presets were redrawn under the same names: the rust on the brackets of the example crate went from 5 % to nothing, without a word.
    from vtd_reference import coverage
    folder = tmp_path / "maps"
    synthetic_maps.build(folder, 512, (1.2, 0.8, 0.6), 0.01)
    layers = [{"name": "paint", "effect": "base", "fill": {"basecolor": [0.29, 0.32, 0.2], "roughness": 0.5}},
              *({"name": n, "fill": {"basecolor": [0.5, 0.38, 0.25]}, "mask": {"source": "preset", "name": n, "params": {"seed": 3}}} for n in OLD_COVERAGE)]
    drawn = {}
    for look in (None, 2):
        recipe = {"size": 512, "maps": str(folder), "wear": "medium", "crisp": 0.6, "layers": layers, **({"look": look} if look else {})}
        path, out = tmp_path / f"{look}.json", tmp_path / f"out{look}"
        path.write_text(json.dumps(recipe))
        run = subprocess.run([sys.executable, str(ROOT / "tools/layer_composite.py"), str(path), "--out", str(out), "--save-masks"], capture_output=True, text=True)
        assert run.returncode == 0, run.stderr[-800:]
        assert ("drawn as then" in run.stderr) == (look is None)
        mesh = coverage(folder, 512)
        drawn[look] = {n: float(np.asarray(Image.open(out / "masks" / f"{n}.png").convert("L"))[mesh].mean() / 2.55) for n in OLD_COVERAGE}
    off = {n: (round(drawn[None][n], 2), old) for n, old in OLD_COVERAGE.items() if abs(drawn[None][n] - old) > 0.2 * old}
    assert not off, off
    assert drawn[2]["rust_edges"] < 3, "today's preset, as a share of the surface"


def test_which_recipes_are_old():
    def made(**extra):
        recipe = {"layers": [{"name": "a", "fill": {"roughness": 1}, "mask": {"source": "preset", "name": "rust_edges"}}], **extra}
        return vtd_look1.keep(recipe), recipe
    kept, recipe = made()
    assert kept == ["rust_edges"] and recipe["look"] == 1 and recipe["layers"][0]["effect"] == "rust" and "preset" not in json.dumps(recipe["layers"])
    assert recipe["material_rules"]["stone"]["chips"] == 1, "concrete had no class then, and crumbled where a layer said so"
    for extra in ({"look": 2}, {"noise_style": "natural"}):
        assert made(**extra)[0] == [] and "material_rules" not in made(**extra)[1]
    with pytest.raises(SystemExit, match='"rust_edges" of look 1 has no share .*"look": 2'):
        vtd_look1.keep({"layers": [{"name": "a", "mask": {"source": "preset", "name": "rust_edges", "params": {"share": 0.1}}}]})


def test_worn_varnish_follows_the_grain_and_the_size_of_the_board(tmp_path):
    # Round, flat, orange patches of 25 mm sat on the 40 mm legs of a bar stool.
    from test_engine import masks, plate
    oak = {"name": "legs", "material": "wood_varnished", "color": "#432a1c"}
    plain, colored = (stack("worn", oak, wear={"edge_wear": spec})[0]["edge_wear"] for spec in ({}, {"color": "#9a6236"}))
    assert plain["mask"]["name"] == "varnish_wear" and "fill" not in plain
    assert colored["fill"]["basecolor"] and colored["opacity"] <= 0.6, "the grain and tone of the wood stay under the color"
    folder = plate(tmp_path / "maps", 256, 0.128)  # half a millimeter per texel, its grain along x
    along = np.zeros((256, 256, 3), np.float32)
    along[..., 0] = 1
    Image.fromarray(((along + 1) * 127.5).astype(np.uint8)).save(folder / "grain_dir.png")
    vtd_image.write_png16(folder / "curvature.png", np.repeat(np.where(abs(np.arange(256) - 128) < 3, 0.8, 0.5)[:, None, None], 256, 1).repeat(3, 2).astype(np.float32))
    Image.new("RGB", (256, 256), (255, 255, 255)).save(folder / "ambient_occlusion.png")
    worn = masks(folder, tmp_path, 256).evaluate({"source": "preset", "name": "varnish_wear", "params": {"share": 0.05, "gaps": 0.3}}) > 0.5
    across, length = (float(np.abs(np.diff(worn.astype(float), axis=k)).mean()) for k in (0, 1))
    assert across > 2 * length, "slivers along the grain"
    assert worn[125:132].mean() > 6 * worn[np.r_[0:110, 146:256]].mean(), "on the edge first"
    widest = max(len(run) for column in worn.T for run in "".join("x" if v else " " for v in column).split())
    assert widest * 0.5 < 12, f"{widest * 0.5} mm wide"


def test_a_new_build_uses_look_2(maps):
    recipe, run = build(maps, {"parts": [STEEL], "object": "used jerrycan"})
    assert recipe["look"] == 2 and recipe["noise_style"] == "natural" and recipe["noise_space"] == "isotropic" and recipe["dirt_soften"] == {"style": "torn"}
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


@pytest.mark.parametrize("part, effect", [(STEEL, "scratches"), ({"name": "body", "material": "plastic"}, "scratches"), (STEEL, "chips"), (STEEL, "dust")])
def test_an_amount_grows_until_the_build_says_it_is_full(part, effect):
    # "scratches": 2.4 and 50 gave the same layer, at opacity 0.25, and no line said so.
    def drawn(amount):
        layers, notes = stack("used", part, wear={effect: amount})
        layer = layers[effect]
        home = next((layer["mask"]["params"][k] for k in ("share", "area") if k in layer["mask"]["params"]), 1.0)
        return home * layer.get("opacity", 1.0), [n for n in notes if "more than it can draw" in n]
    steps = [drawn(a) for a in (0.5, 1, 2.4, 4, 7, 12, 50, 100)]
    for (little, _), (more, said) in zip(steps, steps[1:]):
        assert more > 1.05 * little or said, (little, more)
    assert steps[-1][1] and not steps[1][1] and steps[-1][0] <= 1.0


def test_a_used_drum_has_clusters_of_short_level_scratches(maps, tmp_path):
    """Poly Haven's barrel_03: most of the scratched area lies in marks 5 to 16 mm long, three quarters of them within 10 degrees of level, 0.2 %
    of the wall over 20 L* paler. Ours were a few long ones, 0.14 % of the surface at an opacity of 0.25."""
    size, wide = 512, 0.36
    wall = tmp_path / "wall"
    synthetic_maps.build(wall, size, (wide, wide, 0.02))
    v, u = (np.mgrid[0:size, 0:size] + 0.5) / size
    vtd_image.write_png16(wall / "position.png", np.stack([u, 1.0 - v, np.full_like(u, 0.5)], axis=2).astype(np.float32))
    vtd_image.write_png16(wall / "world_space_normals.png", np.broadcast_to(np.float32([0.5, 0.5, 1.0]), (size, size, 3)).astype(np.float32))
    for name, value in (("curvature", 128), ("ambient_occlusion", 255)):
        Image.fromarray(np.full((size, size), value, np.uint8)).save(wall / f"{name}.png")
    layers, _ = stack("used", STEEL)
    assert all("height" not in json.dumps(layers[n].get("fill")) for n in ("scratches", "scratches_long"))
    recipe = {"size": size, "maps": str(wall), "noise_style": "natural", "noise_detail": 0.9, "noise_space": "isotropic",
              "wear": "medium", "layers": [{"name": "grey", "effect": "base", "fill": {"basecolor": [0.24, 0.34, 0.45], "roughness": 0.35}}, layers["scratches"]]}
    (tmp_path / "r.json").write_text(json.dumps(recipe))
    subprocess.run([sys.executable, str(ROOT / "tools/layer_composite.py"), str(tmp_path / "r.json"), "--out", str(tmp_path / "out")], check=True, capture_output=True)
    light = vtd_spectrum.to_lab(np.asarray(Image.open(tmp_path / "out/basecolor.png").convert("RGB"), np.float32) / 255.0)[..., 0]
    marks = light - np.median(light) > 4.0
    assert 0.0015 < marks.mean() < 0.02 and 0.0003 < (light - np.median(light) > 20.0).mean() < 0.006
    along, across = (np.mean([(marks & np.roll(marks, k, axis)).sum() / marks.sum() for k in (4, 5, 6)]) for axis in (1, 0))
    assert along > 3.0 * across, "they run level"
    assert (marks & np.roll(marks, 34, 1)).sum() < 0.12 * marks.sum(), "and are short: 2.4 cm on there is another one at most"
    tiles = marks.reshape(8, size // 8, 8, size // 8).mean(axis=(1, 3))
    assert np.median(tiles) < 0.3 * tiles.max(), "in clusters"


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
    ({"material": "brass"}, {"wear": {"chips": 1}}, "it is for marble, paint"),
    ({"material": "marble"}, {"wear": {"grime": 1}}, "marble ages in a way of its own, without it"),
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


CONDITIONS = ("clean", "light", "used", "worn", "heavy")
GRAINY = {"plastic": {"material": "plastic", "color": "#1c4e8f"}, "unknown": {"fill": {"basecolor": "#1c4e8f"}}, "paint": {"material": "steel_painted"}, "wood": {"material": "wood_varnished"},
          "metal": {"material": "steel_bare"}, "metal fill": {"fill": {"metallic": 1}, "class": "metal"}, "rubber": {"material": "rubber"}, "leather": {"material": "leather"}}


def grain(condition, **part):
    """L*, gloss and relief per octave that a part's base layer asks for."""
    return np.stack([vtd_spectrum.resolve(vtd_wear.grain({"name": "body", **part}, {}, condition, 1)[0], part.get("material"))[c] for c in ("color", "roughness", "normal")])


@pytest.mark.parametrize("name", GRAINY)
def test_the_grain_has_no_step_in_gloss_or_color(name):
    # Blue plastic was smooth at roughness 0.44 and stone at 0.45: four times the mottle, from a limit in the gloss. White plastic had one in its lightness.
    part = GRAINY[name]
    given = lambda key, value: {**part, "fill": {**part["fill"], "basecolor" if key == "color" else key: value}} if "fill" in part else {**part, key: value}
    for condition in CONDITIONS:
        for key, values in (("roughness", np.arange(0.05, 0.95, 0.01).round(2).tolist()), ("color", [f"#{v:02x}{v:02x}{v:02x}" for v in range(4, 256, 3)])):
            rows = [grain(condition, **given(key, v)) for v in values]
            step = max(np.abs(b - a).max() for a, b in zip(rows, rows[1:]))
            assert step <= (0.0 if key == "roughness" else 0.05 * max(r.max() for r in rows)), (condition, key, step)


def test_plastic_is_smooth_until_it_is_old():
    # The mottle was measured on one can that stood outdoors for years. A used cleaner jug has 0.11 to 0.18 L* per octave and 0.4 to 0.5 in gloss.
    for name in ("plastic", "unknown"):
        color, gloss, relief = np.moveaxis(np.stack([grain(c, **GRAINY[name]) for c in CONDITIONS]), 1, 0)
        assert color[:3, 1:5].max() < 0.21 and gloss[:3, 1:5].max() < 0.6 and relief[:3].max() < 0.5, "clean, light and used"
        assert color[4, 1:5].min() > 0.7 and gloss[4, 1:5].min() > 3.0, "heavy: the old can"
        assert all((b >= a - 1e-9).all() for v in (color, gloss, relief) for a, b in zip(v, v[1:])), "every condition has more than the one before"
    black = grain("used", material="plastic", color="#161616")[0]
    assert black[2:6].mean() > 1.3 * grain("used", **GRAINY["plastic"])[0][2:6].mean(), "a black console shows more of it"


def test_used_enamel_is_even_over_a_hand():
    # A used steel drum: 0.17, 0.13 and 0.12 L* in the octaves of 5 to 20 texels, where the old jerrycan has 0.5. As a used can's it read as felt.
    color, gloss, _ = grain("used", **GRAINY["paint"])
    assert color[3:6].max() < 0.2 < 0.25 < color[0] and 1.2 < gloss[1:5].mean() < 1.7
    assert grain("worn", **GRAINY["paint"])[0][3:6].min() > 0.35


def test_a_hundredth_of_roughness_changes_the_maps_by_a_hundredth(maps):
    made = []
    for rough in (0.44, 0.45):
        build(maps, {"parts": [{"name": "body", "material": "plastic", "color": "#1c4e8f", "roughness": rough}], "condition": "used", "object": "jug"}, f"gloss{rough}")
        composite(maps, f"gloss{rough}")
        made.append([np.asarray(Image.open(maps.parent / f"gloss{rough}" / f"{n}.png"), np.float32) for n in ("basecolor", "roughness")])
    (color, gloss), (color2, gloss2) = made
    assert np.abs(color - color2).mean() < 0.3 and 0 < (gloss2 - gloss).mean() < 4 and np.abs(gloss - gloss2).max() < 8


def test_the_mottle_of_a_part_leaves_its_fine_grain():
    calm, plain = grain("worn", **GRAINY["paint"], mottle=0), grain("worn", **GRAINY["paint"])
    assert (calm[0][3:] == 0).all() and (calm[0][:3] == plain[0][:3]).all() and (calm[1:] == plain[1:]).all()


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
