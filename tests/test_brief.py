"""vtd_brief.py: the words of a brief, in English and Portuguese, and one line for each thing that is wrong with it."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import vtd_brief  # noqa: E402

BODY = {"name": "body", "material": "steel_painted"}


@pytest.mark.parametrize("word, meant", [
    ("mint", "clean"), ("usado", "used"), ("novo", "clean"), ("velho", "worn"), ("rusty", "heavy"), ("dirty", "worn"), ("damaged", "worn"),
    ("Enferrujado", "heavy"), ("seminovo", "light"), ("very old", "heavy"), ("impecável", "clean"), ("old and dirty", "worn"), ("USED", "used")])
def test_conditions_by_their_usual_words(word, meant):
    assert vtd_brief.condition({"condition": word}) == meant


def test_an_unknown_condition_lists_the_known_ones():
    with pytest.raises(SystemExit, match='unknown "condition" \'wron\' .did you mean "worn".*clean, light, used, worn, heavy'):
        vtd_brief.condition({"condition": "wron"})


def test_every_alias_is_a_condition():
    lib = vtd_brief.library("conditions")
    assert set(lib["aliases"].values()) <= set(lib["conditions"])
    assert all(vtd_brief.norm(a) == a for a in lib["aliases"]), "aliases are written without accents"


@pytest.mark.parametrize("text, kind, material", [
    ("vaso de cerâmica", "pottery", "ceramic_glazed"), ("panela de latão", "cookware", "brass"), ("cadeira de madeira", "wooden_furniture", "wood_varnished"),
    ("mesa de madeira", "wooden_furniture", "wood_varnished"), ("extintor", "fire_extinguisher", "steel_painted"), ("botijão", "gas_cylinder", "steel_painted"),
    ("geladeira", "appliance", "steel_painted"), ("tambor", "barrel", "steel_painted"), ("barril", "barrel", "steel_painted"), ("lata", "tin_can", "steel_galvanized"),
    ("pneu", "tire", "rubber"), ("galão de plástico", "plastic_container", "plastic"), ("gerador", "generator", "steel_painted"), ("televisão", "television", "steel_painted"),
    ("caixa de ferramentas", "toolbox", "steel_painted"), ("caixa de papelão", "cardboard_box", "cardboard"), ("sofá de couro", "leather_furniture", "leather"),
    ("wooden chair", "wooden_furniture", "wood_varnished"), ("chair", "wooden_furniture", "wood_varnished"), ("plastic chair", "plastic_furniture", "plastic"),
    ("metal chair", "metal_furniture", "steel_painted"), ("leather armchair", "leather_furniture", "leather"), ("fridge", "appliance", "steel_painted"),
    ("tire", "tire", "rubber"), ("concrete barrier", "barrier", "concrete"), ("gate", "gate", "steel_painted"), ("wrench", "hand_tool", "steel_bare"),
    ("wooden barrel", "barrel", "wood_varnished"), ("ammo box", "ammo_box", "steel_painted"), ("used green steel jerrycan", "jerrycan", "steel_painted"),
    ("old wooden table", "wooden_furniture", "wood_varnished"), ("old wooden bucket with iron hoops", "wooden_bucket", "wood_varnished"),
    ("balde de madeira com aros de ferro", "wooden_bucket", "wood_varnished"), ("blue bucket", "plastic_container", "plastic"),
    ("balde", "plastic_container", "plastic"), ("metal bucket", "metal_bucket", "steel_galvanized"), ("balde de aço", "metal_bucket", "steel_galvanized")])
def test_objects_in_both_languages(text, kind, material):
    found = vtd_brief.describe(text)
    assert (found["type"], found["parts"][0]["material"]) == (kind, material)


def test_a_sentence_sets_condition_and_color():
    found = vtd_brief.describe("used green steel jerrycan")
    r, g, b = (int(found["parts"][0]["color"][i:i + 2], 16) for i in (1, 3, 5))
    assert found["condition"] == "used" and g > r and g > b
    assert vtd_brief.describe("a light blue door")["condition"] == "used", "\"light\" is a shade there"
    painted = vtd_brief.describe("cadeira de madeira branca velha")
    assert painted["condition"] == "worn" and painted["parts"][0]["substrate"]["material"] == "wood_varnished"
    assert vtd_brief.describe("banana") == {}


def test_a_brief_can_be_one_sentence():
    brief, lines = vtd_brief.complete({"object": "geladeira velha"})
    assert brief["condition"] == "worn" and len(brief["parts"]) == 1 and any("gasket" in line for line in lines)
    assert vtd_brief.check(brief) == ([], [])
    with pytest.raises(SystemExit, match='no "parts"'):
        vtd_brief.complete({"object": "thing"})


@pytest.mark.parametrize("brief, says", [
    ({"parts": [BODY], "conditon": "used"}, 'unknown key "conditon" (did you mean "condition"?)'),
    ({"parts": [{**BODY, "roughnes": 0.2}]}, 'part "body": unknown key "roughnes" (did you mean "roughness"?)'),
    ({"parts": [{**BODY, "colour": "#112233"}]}, '(did you mean "color"?)'),
    ({"parts": [BODY], "skip": ["ground_dirts"]}, 'skip: no effect "ground_dirts" (did you mean "ground_dirt"?)'),
    ({"parts": [BODY], "tweak": {"grim": {"opacity": 0.1}}}, 'tweak: no effect "grim" (did you mean "grime"?)'),
    ({"parts": [BODY], "tweak": {"grime": {"opacty": 0.1}}}, '(did you mean "opacity"?)'),
    ({"parts": [BODY], "wear": {"chip": 1}}, 'wear: no effect "chip" (did you mean "chips"?)'),
    ({"parts": [BODY], "wear": {"chips": {"amount": 1, "off": ["bdy"]}}}, 'no part "bdy" (did you mean "body"?)'),
    ({"parts": [BODY], "wear": {"chips": {"on": ["lid"]}}}, 'no part "lid"'),
    ({"parts": [{**BODY, "where": {"island": [1]}}]}, '(did you mean "islands"?)'),
    ({"parts": [{**BODY, "params": {"glos_patches": 0}}]}, 'steel_painted has no parameter "glos_patches"'),
    ({"parts": [{"name": "a", "fill": {"basecolor": "#112233"}, "material": "plastic"}]}, '"fill" wins'),
    ({"parts": [BODY], "exposure": {"shelters": 1}}, '(did you mean "shelter"?)')])
def test_what_changes_nothing_is_said_in_one_line(brief, says):
    errors, warnings = vtd_brief.check(brief)
    assert errors == [] and len(warnings) == 1 and says in warnings[0], (errors, warnings)


@pytest.mark.parametrize("brief, says", [
    ({"parts": [{"name": "a", "material": "steel_paint"}]}, 'no material "steel_paint" (did you mean "steel_painted"?)'),
    ({"parts": [{**BODY, "color": "red"}]}, "a color is sRGB hex"),
    ({"parts": [{**BODY, "class": "metl"}]}, '(did you mean "metal"?)'),
    ({"parts": [{**BODY, "finish": "saten"}]}, '(did you mean "satin"?)'),
    ({"parts": [{**BODY, "imperfections": ["smudge"]}]}, '(did you mean "smudges"?)'),
    ({"parts": [BODY, BODY]}, "two parts have this name"),
    ({"parts": [{"material": "plastic"}]}, 'no "name"')])
def test_what_cannot_be_built_is_an_error(brief, says):
    errors, _ = vtd_brief.check(brief)
    assert len(errors) == 1 and says in errors[0], errors


def test_the_examples_have_no_unknown_keys():
    for path in sorted((ROOT / "examples").glob("*/*.json")):
        brief = json.loads(path.read_text(encoding="utf-8"))
        if "parts" in brief and "layers" not in str(path.name) and isinstance(brief["parts"], list):
            errors, warnings = vtd_brief.check(brief)
            assert errors == [], path
            assert [w for w in warnings if "unknown key" in w or "no effect" in w] == [], path


def test_class_of_default_parts_and_scans():
    assert vtd_brief.part_class({"name": "a"}) == "plastic", "a part without a material looks like plastic and wears like it"
    assert vtd_brief.part_class({"name": "a", "material": "concrete"}) == "stone"
    assert vtd_brief.part_class({"name": "a", "textures": "scan:rough_wood"}) == "wood"


def test_the_command_says_it_in_one_line(tmp_path):
    (tmp_path / "b.json").write_text(json.dumps({"parts": [{"name": "a", "material": "stel_bare"}], "wear": {"chps": 1}}))
    run = subprocess.run([sys.executable, str(ROOT / "tools/vtd_prop.py"), "build", str(tmp_path / "b.json"), str(tmp_path), "--out", str(tmp_path / "r.json")], capture_output=True, text=True)
    assert run.returncode == 1 and "Traceback" not in run.stderr
    assert 'did you mean "steel_bare"' in run.stderr and 'did you mean "chips"' in run.stderr
