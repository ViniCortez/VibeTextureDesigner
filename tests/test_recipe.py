"""Tests of tools/vtd_recipe.py: misspelt keys, ignored keys and bad inputs give one clear line.

Run from the repo root:  python -m pytest tests -q
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import vtd_recipe  # noqa: E402

GREY = {"name": "base", "fill": {"basecolor": [0.5, 0.5, 0.5]}}


def lines(*layers, base=None, **recipe) -> tuple[list, list]:
    return vtd_recipe.check({"size": 64, "layers": [*layers], **recipe}, base)


def with_mask(**mask) -> dict:
    return {**GREY, "name": "marks", "mask": mask}


@pytest.mark.parametrize("layer, key, meant", [
    ({**GREY, "opacty": 0.5}, "opacty", "opacity"),
    ({**GREY, "fill": {"rougness": 0.5}}, "rougness", "roughness"),
    ({**GREY, "fill": {"color": [1, 0, 0]}}, "color", "basecolor"),
    ({"name": "a", "adjust": {"saturaton": -0.2}}, "saturaton", "saturation"),
    ({**GREY, "detail": {"source": "noise", "color": 0.1, "octave": 7}}, "octave", "octaves"),
    ({**GREY, "detail": {"source": "spectrum", "of": "brass", "unevn": 1}}, "unevn", "uneven"),
    ({**GREY, "detail": {"source": "grunge", "name": "spots", "roughness": 0.1, "densty": 1}}, "densty", "density"),
    (with_mask(source="noise", level=[0.2, 0.4]), "level", "levels"),
    (with_mask(source="map:position", ops=[{"op": "max", "source": "noise", "sed": 2}]), "sed", "seed"),
    (with_mask(source={"source": "crease", "widht": 4}), "widht", "width"),
    (with_mask(source="noise", soften={"stile": "torn"}), "stile", "style"),
    (with_mask(source="dissolve", drivers=[{"wieght": 1, "mask": {"source": "noise"}}]), "wieght", "weight"),
    ({"name": "calm", "rest": {"shares": 0.3}}, "shares", "share"),
])
def test_an_unknown_key_names_the_nearest_one(layer, key, meant):
    errors, warnings = lines(layer)
    assert errors == [] and len(warnings) == 1, warnings
    assert f'unknown key "{key}"' in warnings[0] and f'did you mean "{meant}"' in warnings[0]
    assert layer["name"] in warnings[0], "the line says in which layer"


@pytest.mark.parametrize("layer, says", [
    ({**GREY, "material": "plastic"}, '"fill" is ignored'),
    ({"name": "a", "material": "plastic", "adjust": {"brightness": 0.1}}, '"adjust" is ignored'),
    ({"name": "a", "opacity": 0.5}, "paints nothing"),
    ({**GREY, "tile": 3}, '"tile" only counts with textures'),
    ({**GREY, "tint": [1, 1, 0.9]}, '"tint" only counts with textures or material'),
    ({**GREY, "mask": {"source": "noise"}, "mask_levels": [0.2, 0.4]}, 'put them inside "mask"'),
    ({**GREY, "mask_ops": [{"source": "noise"}]}, 'ignored without a "mask"'),
    ({**GREY, "relief": 1, "normal_strength": 0.5}, '"relief" is ignored'),
    (with_mask(source="noise", size_m=0.1, scale=4), '"size_m" wins'),
    ({**GREY, "detail": {"source": "noise"}}, "it changes nothing"),
    ({"name": "calm", "rest": {"share": 0.3}, "mask": {"source": "noise"}}, '"mask" is ignored'),
])
def test_keys_that_nothing_reads_are_named(layer, says):
    errors, warnings = lines(layer)
    assert errors == [] and any(says in w for w in warnings), warnings


@pytest.mark.parametrize("layer, says", [
    ({"fill": {}}, 'no "name"'),
    ({"name": "a", "material": "steel_paint"}, 'did you mean "steel_painted"'),
    ({"name": "a", "material": "steel_painted", "params": {"colour": [1, 0, 0]}}, 'no parameter "colour" (did you mean "color"?)'),
    (with_mask(source="grunge", name="blotchs"), 'did you mean "blotches"'),
    (with_mask(source="preset", name="edge_ware"), 'did you mean "edge_wear"'),
    (with_mask(source="noise", ops=[{"op": "mutiply", "source": "noise"}]), 'did you mean "multiply"'),
    (with_mask(source="noise", levels=[0.4]), '"levels" needs two numbers'),
    (with_mask(levels=[0, 1]), 'no "source"'),
    (with_mask(source="layer:bse"), 'did you mean "base"'),
    (with_mask(source="runs"), 'needs "from"'),
    ({**GREY, "name": "b", "effect": "dirtt"}, 'did you mean "dirt"'),
    ({**GREY, "name": "b", "opacity": "half"}, '"opacity" needs a number'),
])
def test_what_cannot_run_is_an_error(layer, says):
    errors, _ = lines(GREY, layer)
    assert len(errors) == 1 and says in errors[0], errors


def test_files_and_maps_are_looked_for(tmp_path):
    (tmp_path / "maps").mkdir()
    (tmp_path / "maps" / "curvature.png").write_bytes(b"")
    errors, _ = lines(with_mask(source="map:curvatur"), {"name": "b", "textures": "scans/oak"}, with_mask(source="logo.png"), base=tmp_path)
    assert len(errors) == 3
    assert 'did you mean "curvature"' in errors[0] and "no folder" in errors[1] and "nor a file" in errors[2]
    errors, _ = lines(GREY, base=tmp_path, maps="nowhere")
    assert "no maps folder" in errors[0]
    errors, _ = lines(GREY, base=tmp_path, base_normal="bevel.png")
    assert '"base_normal": no file' in errors[0]
    assert lines(with_mask(source="map:shelter"), base=tmp_path)[0] == [], "a map of the form is made on demand"


def test_names_of_a_recipe_are_checked():
    errors, warnings = lines(GREY, wear={"rust": "hevy"}, material_classes={"*": "plstic"}, noise_stile="natural")
    assert any('did you mean "heavy"' in e for e in errors) and any('did you mean "plastic"' in e for e in errors)
    assert any('did you mean "noise_style"' in w for w in warnings)
    assert "earlier layer" in lines(GREY, GREY)[1][0]
    assert lines({**GREY, "_note": 1, "notes": "why"}, notes=["free text"], story={"any": 1}) == ([], [])


def test_a_retired_parameter_still_runs_with_a_warning():
    errors, warnings = lines(with_mask(source="preset", name="edge_wear", params={"scale": 6}))
    assert errors == [] and len(warnings) == 1 and 'no longer reads "scale"' in warnings[0] and "share" in warnings[0]


def test_the_library_and_the_examples_use_known_keys():
    errors, warnings = vtd_recipe.check_library()
    assert errors == [] and warnings == []
    recipes = sorted((ROOT / "examples").glob("*/recipe*.json"))
    assert recipes
    for path in recipes:
        assert vtd_recipe.check(json.loads(path.read_text(encoding="utf-8"))) == ([], []), path


def run(tmp_path, recipe, *options):
    path = tmp_path / "recipe.json"
    path.write_text(recipe if isinstance(recipe, str) else json.dumps(recipe))
    return subprocess.run([sys.executable, str(ROOT / "tools" / "layer_composite.py"), str(path), "--out", str(tmp_path / "out"), *options],
                          capture_output=True, text=True)


def test_the_compositor_warns_and_strict_stops(tmp_path):
    recipe = {"size": 32, "layers": [{**GREY, "opacty": 0.5}]}
    loose, strict = run(tmp_path, recipe), run(tmp_path, recipe, "--strict")
    assert loose.returncode == 0 and 'WARNING layer "base": unknown key "opacty"' in loose.stderr
    assert strict.returncode == 1 and 'ERROR layer "base": unknown key "opacty"' in strict.stderr


def test_bad_inputs_give_one_line_and_no_traceback(tmp_path):
    broken = run(tmp_path, '{"size": 32,\n "layers": [}')
    assert broken.returncode == 1 and "line 2" in broken.stderr and "Traceback" not in broken.stderr
    failing = run(tmp_path, {"size": 32, "layers": [GREY, {**GREY, "name": "odd", "fill": {"basecolor": [1, 2, 3, 4]}}]})
    assert failing.returncode == 1 and 'layer "odd"' in failing.stderr and "Traceback" not in failing.stderr
    lost = run(tmp_path, {"size": 32, "layers": [GREY]}, "--until", "bas")
    assert lost.returncode == 1 and 'did you mean "base"' in lost.stderr
