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
    ("rusty can", "tin_can", "tin_rusted"), ("lata enferrujada", "tin_can", "tin_rusted"),
    ("gilded frame", "picture_frame", "gilding"), ("moldura dourada", "picture_frame", "gilding"),
    ("old crate of weathered plastic", "plastic_container", "plastic_aged"), ("bombona de plastico velho", "plastic_container", "plastic_aged"),
    ("old cutting board", "cutting_board", "wood_oiled"), ("tabua de corte velha de madeira", "cutting_board", "wood_oiled"), ("table of oiled wood", "wooden_furniture", "wood_oiled"),
    ("old tent of coated canvas", "fabric_goods", "cloth_coated"), ("barraca de lona emborrachada", "fabric_goods", "cloth_coated"),
    ("old kerb of painted concrete", "barrier", "concrete_painted"), ("mureta pintada velha", "barrier", "concrete_painted"),
    ("old football", "leather_ball", "leather_worn"), ("bola de couro velha", "leather_ball", "leather_worn"), ("worn leather boots", "leather_goods", "leather_worn"),
    ("pneu", "tire", "rubber_aged"), ("galão de plástico", "plastic_container", "plastic"), ("gerador", "generator", "steel_painted"), ("televisão", "television", "steel_painted"),
    ("caixa de ferramentas", "toolbox", "steel_painted"), ("caixa de papelão", "cardboard_box", "cardboard"), ("sofá de couro", "leather_furniture", "leather"),
    ("wooden chair", "wooden_furniture", "wood_varnished"), ("chair", "wooden_furniture", "wood_varnished"), ("plastic chair", "plastic_furniture", "plastic"),
    ("metal chair", "metal_furniture", "steel_painted"), ("leather armchair", "leather_furniture", "leather"), ("fridge", "appliance", "steel_painted"),
    ("tire", "tire", "rubber_aged"), ("concrete barrier", "barrier", "concrete"), ("gate", "gate", "steel_painted"), ("wrench", "hand_tool", "steel_bare"),
    ("wooden barrel", "barrel", "wood_varnished"), ("ammo box", "ammo_box", "steel_painted"), ("used green steel jerrycan", "jerrycan", "steel_painted"),
    ("work gloves", "work_glove", "knit"), ("luvas de jardim", "work_glove", "knit"), ("leather gloves", "leather_goods", "leather"),
    ("wool sweater", "knitwear", "knit"), ("cachecol de crochê", "knitwear", "knit"), ("gloves", "fabric_goods", "fabric"),
    ("boulder", "rock", "rock"), ("pedra bruta", "rock", "rock"), ("slate cliff", "rock", "rock"), ("dead tree trunk", "tree_trunk", "tree_bark"), ("tronco de árvore", "tree_trunk", "tree_bark"), ("fallen log", "tree_trunk", "tree_bark"),
    ("old wooden table", "wooden_furniture", "wood_varnished"), ("old wooden bucket with iron hoops", "wooden_bucket", "wood_aged"),
    ("balde de madeira com aros de ferro", "wooden_bucket", "wood_aged"), ("blue bucket", "plastic_container", "plastic"),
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


PLASTIC, WOOD, STEEL, LEATHER, IRON = "plastic", "wood_varnished", "steel_painted", "leather", "cast_iron"


@pytest.mark.parametrize("text, kind, main, pieces", [
    # one material: it is the object's, also when a type of another material shares its name
    ("tambor de aço azul usado", "barrel", STEEL, {}), ("banco de bar de madeira velho", "wooden_furniture", WOOD, {}), ("sofá de couro", "leather_furniture", LEATHER, {}),
    ("bolsa de couro caramelo", "leather_goods", LEATHER, {}), ("brown leather bag", "leather_goods", LEATHER, {}), ("caixa de ferramentas de metal", "toolbox", STEEL, {}),
    ("rusty cast iron manhole cover", "manhole_cover", IRON, {}), ("tampa de bueiro de ferro fundido enferrujada", "manhole_cover", IRON, {}),
    ("panela de ferro fundido", "generic_metal", IRON, {}), ("cast iron pan", "generic", IRON, {}), ("frigideira de ferro velha", "generic_metal", IRON, {}),
    ("iron gate", "gate", STEEL, {}), ("portão de ferro preto", "gate", STEEL, {}), ("cast iron gate", "gate", IRON, {}), ("metal lamp", "generic_metal", STEEL, {}),
    ("chapa de aço galvanizado", "generic_metal", "steel_galvanized", {}), ("stainless steel fridge", "appliance", "steel_bare", {}), ("brass lamp", "generic", "brass", {}),
    ("garrafa de vidro verde", "glassware", "glass", {}), ("plastic toolbox", "toolbox", PLASTIC, {}), ("wooden box", "crate", WOOD, {}), ("brass knob", "cookware", "brass", {}),
    # two: the one behind "with" belongs to that piece
    ("sofá de couro com pés de madeira", "leather_furniture", LEATHER, {"feet": WOOD}), ("leather sofa with wooden feet", "leather_furniture", LEATHER, {"feet": WOOD}),
    ("cadeira de couro marrom com pés de madeira", "leather_furniture", LEATHER, {"feet": WOOD}),
    ("brown leather dining chair with steel legs", "leather_furniture", LEATHER, {"feet": STEEL}),
    ("caixa de ferramentas de metal com alça de plástico", "toolbox", STEEL, {"handle": PLASTIC}), ("plastic toolbox with a rubber handle", "toolbox", PLASTIC, {"handle": "rubber"}),
    ("mesa de madeira com pés de ferro", "wooden_furniture", WOOD, {"feet": IRON}), ("steel chair with wooden seat", "metal_furniture", STEEL, {"seat": WOOD}),
    ("chrome bar stool with black leather seat", "metal_furniture", "chrome", {"seat": LEATHER}), ("panela de ferro fundido com tampa de vidro", "generic_metal", IRON, {"lid": "glass"}),
    ("faca com cabo de madeira", "hand_tool", "steel_bare", {"handle": WOOD}), ("galvanized bucket with a wooden handle", "metal_bucket", "steel_galvanized", {"handle": WOOD}),
    ("barril de madeira com aros de ferro", "wooden_bucket", "wood_aged", {"hoops": "iron_forged"}), ("copper kettle with a black plastic handle", "cookware", "copper", {"handle": PLASTIC}),
    # and when it stands without "with", or the object itself has none
    ("steel frame chair with plastic seat", "metal_furniture", STEEL, {"seat": PLASTIC}), ("wooden chair, black leather seat, steel legs", "wooden_furniture", WOOD, {"seat": LEATHER, "feet": STEEL}),
    ("mesa de madeira pés de ferro", "wooden_furniture", WOOD, {"feet": IRON}), ("banco de jardim de ferro e madeira", "metal_furniture", STEEL, {}),
    ("wood and iron park bench", "wooden_furniture", WOOD, {}), ("cadeira com estrutura de madeira e assento de couro", "wooden_furniture", WOOD, {"seat": LEATHER})])
def test_the_object_is_made_of_what_is_named_for_it(text, kind, main, pieces):
    # Ties between two materials went to the last name in the alphabet: a leather chair with wooden feet came out as a chair of wood.
    found = vtd_brief.describe(text)
    of = {p["name"]: p.get("material") or p["class"] for p in found["parts"]}
    assert (found["type"], of[found["parts"][0]["name"]]) == (kind, main)
    assert {name: of.get(name) for name in pieces} == pieces


def test_a_metal_named_alone_is_the_types_own():
    assert vtd_brief.describe("metal bucket")["parts"][0]["material"] == "steel_galvanized"
    assert vtd_brief.describe("steel wrench")["parts"][0]["material"] == "steel_bare"
    assert vtd_brief.describe("brass toolbox")["parts"][0]["material"] == "brass", "another part of a toolbox is brass, the box itself was left painted steel"


@pytest.mark.parametrize("text, piece, hue", [
    ("cadeira de couro marrom com pés pretos", "leather", "brown"), ("brown leather chair with black legs", "feet", "black"), ("jerrycan with chipped green paint", "body", "green"),
    ("tambor com tinta azul descascada", "body", "blue"), ("green glass bottle", "body", "green"), ("garrafa de vidro verde", "body", "green"),
    ("extintor vermelho com mangueira preta", "hose", "black"), ("white aluminum chair", "body", "white")])
def test_a_color_goes_to_what_it_is_named_for(text, piece, hue):
    part = next(p for p in vtd_brief.describe(text)["parts"] if p["name"] == piece)
    r, g, b = (int((part.get("color") or part["fill"]["basecolor"])[i:i + 2], 16) for i in (1, 3, 5))
    assert {"brown": r > g > b and r < 140, "black": max(r, g, b) < 50, "green": g > r and g > b, "blue": b > r and b > g, "white": min(r, g, b) > 180}[hue], (r, g, b)


@pytest.mark.parametrize("text, condition", [
    ("botas de couro velhas", "worn"), ("leather sofa with worn wooden legs", "light"), ("green jerrycan with rusty edges", "heavy"), ("tambor azul com ferrugem", "worn")])
def test_the_condition_of_a_piece_with_a_material_of_its_own_is_not_the_objects(text, condition):
    assert vtd_brief.describe(text)["condition"] == condition


@pytest.mark.parametrize("text, says", [
    ("cadeira de couro marrom com pés de madeira", "its words also name feet (wood_varnished #7d5a38)"), ("banco de bar de madeira", 'changed nothing: bar'),
    ("blue and white porcelain vase", "changed nothing: white"), ("chrome lamp, red", "changed nothing: lamp red"), ("wood and iron park bench", "changed nothing: iron park")])
def test_what_one_part_leaves_out_is_said_in_one_line(text, says):
    _, lines = vtd_brief.complete({"object": text})
    assert sum(says in line for line in lines) == 1, lines


@pytest.mark.parametrize("text, reason", [("cortina de veludo", "no cloth with a pile"), ("paper bag", "no paper"), ("notebook with a wooden cover", "names nothing"), ("banana", "names nothing")])
def test_what_the_library_cannot_draw_stops_with_a_reason(text, reason):
    with pytest.raises(SystemExit, match=reason):
        vtd_brief.complete({"object": text})


@pytest.mark.parametrize("text", ["sofá de tecido cinza", "canvas tent", "mochila de lona", "denim backpack"])
def test_a_sentence_about_cloth_is_cloth(text):
    brief, _ = vtd_brief.complete({"object": text})
    assert [p["material"] for p in brief["parts"]] == ["fabric"]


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
