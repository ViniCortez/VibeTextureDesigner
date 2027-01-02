"""What the words of a brief mean, and what is wrong with it. Used by vtd_prop.py, which holds the format.

  describe("used green steel jerrycan")   type, parts and condition of an object, from library/object_types.json
  complete(brief)                         fills in the parts and the condition a brief leaves out, from its "object"
  condition(brief)                        clean, light, used, worn or heavy, from any usual word in English or Portuguese
  check(brief)                            one line for each key, name or value that would change nothing, with the nearest valid one

Keys that start with "_" or "notes" are notes.
"""
from __future__ import annotations

import colorsys
import copy
import functools
import json
import re
import unicodedata
import zlib
from pathlib import Path

from vtd_recipe import PLACES, _words, nearest
from vtd_reference import hex_srgb, to_hex
from vtd_regions import CLASSES

ROOT = Path(__file__).resolve().parent.parent
LIBRARY = ROOT / "library"
MATERIAL_CLASS = {"steel_painted": "paint", "plaster_painted": "paint", "plastic": "plastic",
                  "rubber": "rubber", "rubber_aged": "rubber", "steel_bare": "metal", "steel_galvanized": "metal",
                  "aluminum": "metal", "brass": "metal", "bronze": "metal", "copper": "metal", "iron_rusted": "metal", "steel_rusting": "metal", "zinc_weathered": "metal", "cast_iron": "metal", "iron_forged": "metal", "wicker": "wood", "cane_bound": "wood",
                  "chrome": "chrome", "wood_varnished": "wood", "wood_aged": "wood", "tree_bark": "wood", "cardboard": "paper", "packing_tape": "plastic", "concrete": "stone", "stone_weathered": "stone", "rock": "stone",
                  "ceramic_glazed": "ceramic", "leather": "leather", "fabric": "fabric", "knit": "fabric", "rubber_dipped": "rubber", "terracotta": "clay", "marble": "stone",
                  "paper_label": "paper", "tin_rusted": "metal", "soil": "stone", "gilding": "paint", "chipboard": "wood", "leather_worn": "leather", "concrete_painted": "stone", "plastic_aged": "plastic",
                  "cloth_coated": "fabric", "rope": "fabric", "wood_oiled": "wood"}
# Which class a scan has when the part does not say (library/scans.json, "category").
SCAN_CLASS = {"wood": "wood", "metal": "metal", "concrete_plaster": "stone", "brick_stone": "stone", "ground": "stone",
              "tiles_roof": "ceramic", "fabric_leather": "fabric"}
# Keys of a scanned-texture part ("textures": "scan:<id>") that pass through to its layer.
SCAN_KEYS = ("textures", "tile", "uv_rotate", "part_offset", "part_variation", "tint", "saturation",
             "brightness", "roughness_remap", "detile", "scan_res", "strips", "height_from_color")
# Fine relief of a surface, read from the reference (or the photo's highlights): Poly Haven's
# ammo can and TV paint are smooth (fine relief 0.1-0.3), the welding cart's tubes satin (1.0),
# the fire alarm and the LPG tank textured (1.8-3.3). Scales the grain's height only.
FINISH = {"smooth": 0.1, "satin": 1.0, "textured": 2.0, "rough": 3.5}
RUSTS = ("steel_painted", "steel_bare", "steel_galvanized", "iron_rusted", "steel_rusting", "tin_rusted", "cast_iron", "iron_forged")


KEYS = {  # where a key may stand -> the keys known there
    "brief": _words("object condition look seed size parts decals beads stitches skip tweak wear exposure rest occlusion interior filled underside "
                    "layers crisp base_normal material_rules bevel relief finish grain effect_relief"),
    "part": _words("name material color roughness metallic params fill class where finish grain mottle mottle_scale relief wear "
                   "imperfections substrate exposure seed soak label") + SCAN_KEYS,
    "fill": PLACES["fill"],
    "where": _words("islands position band line mesh_material map mask and"),
    "where, islands": _words("max_share min_share center except plus"),
    "where, position": _words("axis min max"),
    "where, map": _words("name channel above"),
    "where, band": _words("axis at at_m width_m ragged_m torn_m seed along"),
    "where, line": _words("points width_m"),
    "along": _words("axis min max torn_m"),
    "wear": _words("amount on off where color"),
    "wear, where": _words("x up depth fade cavity"),
    "exposure": _words("shelter touch ground face"),
    "interior": _words("color amount roughness levels only floor floor_color"),
    "filled": _words("with level color roughness line_color line amount only"),
    "underside": _words("color amount levels shelter only"),
    "rest": PLACES["rest"],
    "decal": _words("text shape points image color font stencil align opacity under_wear cap_m text_m at at_m normal size_m up rotate "
                    "around turn wrap depth_m angle roughness metallic height bevel_px"),
    "label": _words("image at at_m normal size_m up rotate wrap depth_m angle thickness_mm"),
    "beads": _words("at axis width_mm height_mm where"),
    "stitches": _words("islands band points closed facing valley pull_mm pull_reach_mm inset_mm stitch_mm gap_mm width_mm along and color roughness opacity seed"),
}
# Words people use for a key, beside the ones that look like it.
ALSO = {"colour": "color", "colors": "color", "basecolor": "color", "albedo": "color", "rough": "roughness", "gloss": "roughness", "metal": "metallic",
        "metalness": "metallic", "description": "object", "name": "object", "age": "condition", "state": "condition", "wear_level": "condition",
        "material_params": "params", "parameters": "params", "scale": "tile", "random_seed": "seed", "mask": "where", "position": "at", "size": "size_m"}


# ---------------------------------------------------------------- the library
@functools.lru_cache(maxsize=None)
def library(name: str) -> dict:
    return json.loads((LIBRARY / f"{name}.json").read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=None)
def material(name: str) -> dict:
    """A library material's file ({} when there is none)."""
    path = LIBRARY / "materials" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def materials() -> list:
    return sorted(p.stem for p in (LIBRARY / "materials").glob("*.json"))


# ---------------------------------------------------------------- colors and parts
def srgb(h: str) -> list:
    return [round(float(v), 4) for v in hex_srgb(h)]


def shade(h: str, value: float, sat: float) -> str:
    """The same hue, value and saturation scaled (dark scratches, light worn edges)."""
    r, g, b = hex_srgb(h)
    hh, ss, vv = colorsys.rgb_to_hsv(r, g, b)
    return to_hex(colorsys.hsv_to_rgb(hh, min(1.0, ss * sat), min(1.0, vv * value)))


def resolve(value, part_color: str | None):
    if isinstance(value, str) and value.startswith("{"):
        base = part_color or "#808080"
        return srgb(shade(base, 0.55, 0.6) if value == "{dark}" else shade(base, 1.25, 0.8))
    if isinstance(value, str) and value.startswith("#"):
        return srgb(value)
    return value


def part_only(names) -> dict:
    """A layer's "only" for brief parts, always by name. A bare string that happens to be a class
    name ("chrome", "metal", "rubber", "glass", "plastic") selects the class instead: the gaming
    console's chrome logo, a part named "chrome" of class metal, came out with no texel at all."""
    return {"name": names}


def part_class(part: dict) -> str:
    """The class of a part: what it says, else its material's, its scan's, or that of the default material (plastic)."""
    if part.get("class"):
        return part["class"]
    if "textures" in part:
        source = str(part["textures"])
        scan = library("scans")["materials"].get(source[5:]) if source.startswith("scan:") else None
        return SCAN_CLASS.get(scan["category"], "unknown") if scan else "unknown"
    if "fill" in part and "material" not in part:
        return "metal" if float(part["fill"].get("metallic", part.get("metallic", 0.0)) or 0.0) >= 0.5 else "unknown"
    return MATERIAL_CLASS.get(part.get("material", "plastic"), "unknown")


def substrate_class(part: dict) -> str | None:
    """Class of what lies under a part's paint ("substrate": {"material": "wood_varnished", ...})."""
    sub = part.get("substrate")
    if not sub:
        return None
    cls = sub.get("class") or MATERIAL_CLASS.get(sub["material"], "other")
    return cls


def rusts(part: dict) -> bool:
    """Steel and iron rust, bare or under paint; brass, copper, aluminum, chrome, plaster and concrete do not."""
    cls, sub = part_class(part), part.get("substrate")
    if cls not in ("paint", "metal"):
        return False
    if sub:
        return substrate_class(part) == "metal" and sub.get("material") in (None, *RUSTS)
    if "material" in part or not ("fill" in part or "textures" in part):
        return part.get("material") in RUSTS
    color = part.get("color") or part.get("fill", {}).get("basecolor")
    if cls == "metal" and isinstance(color, str) and color.startswith("#"):
        r, g, b = hex_srgb(color)
        return max(r, g, b) - min(r, g, b) < 0.12  # a grey metal is steel; a yellow or a red one is brass or copper
    return True


def where_ops(where: dict) -> list:
    """Mask ops that keep a wear effect inside a band of the object: {"up": [0.55, 0.8]} (0-1 of
    the bounding box, also "x" and "depth"), soft over "fade" (default 0.04) and wobbly, so the
    grime of the LPG tank's shoulder sits where the reference has it instead of everywhere."""
    ops, fade = [], float(where.get("fade", 0.04))
    for axis, channel in (("x", "r"), ("up", "g"), ("depth", "b")):
        if axis not in where:
            continue
        lo, hi = where[axis]
        if lo > 0:
            ops.append({"op": "multiply", "source": {"source": "map:position", "channel": channel,
                                                     "levels": [lo - fade, lo + fade]}})
        if hi < 1:
            ops.append({"op": "multiply", "source": {"source": "map:position", "channel": channel,
                                                     "levels": [1 - hi - fade, 1 - hi + fade], "invert": True}})
            # invert runs before the levels: 1 below hi, 0 above
    if where.get("cavity"):
        ops.append({"op": "multiply", "source": {"source": "map:ambient_occlusion", "invert": True,
                                                 "levels": [0.2, 0.7]}})
    return ops


# ---------------------------------------------------------------- seeds
def seed_of(brief: dict) -> int:
    """The brief's "seed", else a number of its own for every object: with fixed seeds the same stain sat on every
    prop. 0 leaves all seeds as the library has them."""
    if brief.get("seed") is not None:
        return int(brief["seed"])
    text = norm(str(brief.get("object", "")))
    return zlib.crc32(text.encode()) % 8999 + 1 if text else 0


def part_seed(seed: int, name: str) -> int:
    """Two parts of one material do not carry the same marks."""
    return zlib.crc32(f"{seed} {name}".encode()) % 8999 + 1 if seed else 0


def shift_seeds(value, by: int):
    """The same spec with `by` added to every "seed" in it."""
    if isinstance(value, dict):
        return {k: v + by if k == "seed" and isinstance(v, int) else shift_seeds(v, by) for k, v in value.items()}
    return [shift_seeds(v, by) for v in value] if isinstance(value, list) else value


# ---------------------------------------------------------------- words
def norm(text: str) -> str:
    """Lower case, no accents, only words: "Galão de plástico" -> "galao de plastico"."""
    text = "".join(c for c in unicodedata.normalize("NFKD", str(text)) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def plain(word: str) -> str:
    """The singular of an English or Portuguese noun, good enough to match "chairs" and "cadeiras"."""
    if len(word) > 4 and word.endswith(("ches", "shes", "sses", "xes")):
        return word[:-2]
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def condition(brief: dict) -> str:
    """The brief's condition as one of the five the library knows, or one line that lists the words it takes."""
    known, aliases = library("conditions")["conditions"], library("conditions")["aliases"]
    given = brief.get("condition")
    if given is None:
        return words_condition(norm(brief.get("object", ""))) or "used"
    text = norm(given)
    if text in known:
        return text
    if text in aliases:
        return aliases[text]
    found = words_condition(text)
    if found:
        return found
    raise SystemExit(f"brief: unknown \"condition\" {given!r}{nearest(text, [*known, *aliases])}; it is one of {', '.join(known)}, "
                     f"or a word for one of them such as {', '.join(list(aliases)[:3])}, usado, velho, enferrujado")


def words_condition(text: str) -> str | None:
    """The condition a sentence speaks of: the heaviest one, unless a longer phrase says it better ("lightly used")."""
    known, aliases = library("conditions")["conditions"], library("conditions")["aliases"]
    # "light" and "normal" mean other things in a sentence: a light blue door, a normal chair
    phrases = {**{k: k for k in known if k not in ("light", "heavy")}, **{k: v for k, v in aliases.items() if k not in ("medium", "normal", "good", "leve", "medio", "zero", "pesado")}}
    found = [(len(p.split()), list(known).index(v), v) for p, v in phrases.items() if spot(text.split(), p) >= 0]
    return max(found)[2] if found else None


# ---------------------------------------------------------------- a sentence about an object
LINKS = ("with", "com")  # what follows is a piece of the object ("with wooden feet"), not the object
MORE = ("and", "e", "plus", "mais")  # one more piece
COAT = ("paint", "varnish", "enamel", "finish", "coat", "coating", "lacquer", "tinta", "pintura", "verniz", "esmalte", "laca", "acabamento")  # with blue paint: its own
PAINTED = ("painted", "repainted", "pintado", "pintada")
DARK, LIGHT = ("dark", "deep", "escuro", "escura"), ("light", "pale", "claro", "clara")
SMALL = ("a an the of in on at to for from by is it its this that some made used as my our o os as um uma uns umas de do da dos das em no na nos nas para por que "
         "meu minha feito feita color colored colour coloured cor").split()
METALS = ("steel_painted", "steel_bare", "steel_galvanized", "zinc_weathered", "iron_rusted", "steel_rusting", "cast_iron", "iron_forged", "aluminum", "chrome")  # one kind of object can be made of any of them


@functools.lru_cache(maxsize=None)
def words_of_objects() -> dict:
    """library/object_types.json and the tables {name: [phrases]} the reader looks its words up in."""
    lib = library("object_types")
    keywords = [k for kind in lib["types"].values() for k in kind["keywords"]]
    exact = {name: entry["words"] for group in ("materials", "no_material") for name, entry in lib[group].items()}
    return {**lib, "exact": exact, "hues": {name: entry["words"] for name, entry in lib["colors"].items()}, "shared": {k for k in keywords if keywords.count(k) > 1},
            "things": set(keywords).difference(*exact.values(), *lib["any_metal"].values())}  # what an object is called, not what it is made of


def spot(words: list, phrase: str) -> int:
    """Where a phrase stands in a list of words, singular or plural (-1: nowhere)."""
    want = phrase.split()
    return next((i for i in range(len(words) - len(want) + 1) if all(w in (have, plain(have)) for w, have in zip(want, words[i:]))), -1)


def mentions(words: list, table: dict) -> list:
    """[(start, end, name)] of everything a table {name: [phrases]} knows in the words: what is named first, and the longest name at one place."""
    found = [(at, at + len(phrase.split()), name) for name, phrases in table.items() for phrase in phrases if (at := spot(words, phrase)) >= 0]
    return sorted(found, key=lambda m: (m[0], -m[1]))


def taken(words: list, phrases) -> set:
    """The words that belong to one of the phrases."""
    return {w for phrase in phrases if (at := spot(words, phrase)) >= 0 for w in words[at:at + len(phrase.split())]}


def named_material(words: list, lib: dict) -> tuple:
    """(material, whether any metal will do) that the words name first. A loose word ("metal", "aco") yields to the exact name behind it
    ("chapa de aco galvanizado"). (None, False) when they name none."""
    exact, loose = mentions(words, lib["exact"]), mentions(words, lib["any_metal"])
    if not loose or exact and exact[0][0] <= loose[0][0]:
        return (exact[0][2] if exact else None), False
    end = loose[0][1]
    while end < len(words) and (words[end] in SMALL or any(end == start for start, _, _ in loose)):
        end += 1
    beside = [name for start, _, name in exact if start == end and name in METALS]
    return (beside[0], False) if beside else (loose[0][2], True)


def split_sentence(text: str, lib: dict) -> tuple[list, list]:
    """(the words about the object itself, [(name of a piece or None, its words)]): "leather sofa with wooden feet" is a sofa of leather."""
    own, pieces, here, link = [], [], None, ""  # here: the piece the words go to, None for the object
    for chunk in re.split(r"[,;:.()]+", str(text)):
        words = norm(chunk).split()
        if here is not None or own and mentions(words, lib["pieces"]) and (named_material(words, lib)[0] or mentions(words, lib["hues"])):
            here = []  # a comma between pieces, or before the first: "wooden chair, leather seat"
            pieces.append((link, here))
        for word in words:
            if word in LINKS or here is not None and word in MORE:
                link, here = word if word in LINKS else link, []
                pieces.append((link, here))
            else:
                (own if here is None else here).append(word)
    named = []
    for link, words in pieces:  # English puts the noun last ("a screw cap"), Portuguese first ("tampa de rosca")
        nouns = mentions(words, lib["pieces"])
        if not nouns and taken(words, COAT):
            own += words
        elif words:
            named.append((nouns[0 if link == "com" else -1][2] if nouns else None, words))
    # The same without a link: "steel frame chair", "mesa pes de ferro". Where the piece is the object ("brass knob", "tampa de ferro") it stays.
    for start, end, name in mentions(own, lib["pieces"]):
        before = [m for m in mentions(own, {**lib["exact"], **lib["any_metal"]}) if m[1] == start]
        if before and taken(own[end:], lib["things"]):
            start = before[0][0]
        elif not (own[end:end + 1] == ["de"] and named_material(own[end + 1:end + 2], lib)[0] and taken(own[:start], lib["things"])):
            continue
        else:
            end = len(own)
        return own[:start] + own[end:], [*named, (name, own[start:end])]
    return own, named


def kind_of(own: list, pieces: list, made_of: str | None, lib: dict) -> str | None:
    """The type of an object: what it is called, among the types of the material it is made of. A type of another material is out ("pan": brass,
    for a pan of iron); only one that its name alone means ("gate", "barrel") stays, and takes the material."""
    best, score = None, ()
    for name, kind in lib["types"].items():
        def weigh(phrases):  # a word about a piece says little: a notebook with a drawer is no wardrobe
            return sum(len(k.split()) * (1.0 if spot(own, k) >= 0 else 0.4 * any(spot(words, k) >= 0 for _, words in pieces)) for k in phrases)
        hits, usual, named = weigh(kind["keywords"]), kind["parts"][0], not name.startswith("generic")
        usual = usual.get("material") or usual["class"]
        fits = made_of in (None, usual) or made_of in METALS and usual in METALS or bool(set(kind.get("strong", [])) & set(lib["exact"].get(made_of, [])))
        if not hits or hits < 1.0 and made_of is None or not fits and (kind.get("strong") or {k for k in kind["keywords"] if spot(own, k) >= 0} <= lib["shared"]):
            continue
        rank = (named, fits, hits + weigh(kind.get("strong", [])))
        if not score or rank > score:
            best, score = name, rank
    return best


def of_material(part: dict, made_of: str | None, any_metal: bool, lib: dict) -> dict:
    """The part itself when it is made of that already, else one of that material with its usual color and gloss."""
    usual = part.get("material") or part.get("class")
    if made_of in (None, usual) or any_metal and usual in METALS or (made_of, usual) in (("wood_varnished", "wood_aged"), ("wood_varnished", "wood_oiled"), ("leather", "leather_worn")):
        return part  # "wood" alone says nothing about a varnish, nor "leather" about its finish: this kind's is bare
    entry = lib["materials"][made_of]
    if made_of in ("chrome", "glass"):  # no library material: a fill with the class of its own
        return {"name": part["name"], "fill": {"basecolor": entry["color"], "roughness": entry["roughness"], "metallic": float(made_of == "chrome")}, "class": made_of}
    return {"name": part["name"], "material": made_of, "color": entry["color"], "roughness": entry["roughness"]}


def paint(part: dict, words: list, lib: dict) -> set:
    """The color the words name, on a part: paint over metal, a stain or a paint on wood, a tint of glass. The words it used."""
    hues, painted, cls = mentions(words, lib["hues"]), taken(words, PAINTED), part_class(part)
    start, end, name = min(hues, key=lambda m: (m[0] - m[1], m[0])) if hues else (0, 0, None)  # "olive green" before "green"
    if name is None and not painted:  # dark wood, madeira clara
        found = mentions(words, lib["exact"])
        start, end = found[0][:2] if found and part.get("material") == found[0][2] else (0, 0)
    beside = words[max(start - 1, 0):start] + words[end:end + 1] if end else []
    dark, light = (any(w in beside for w in shades) for shades in (DARK, LIGHT))
    used = {*painted, *(words[start:end] if name else ()), *(w for w in beside if w in (*DARK, *LIGHT))}
    if name is None and not painted:
        if dark or light:
            part["color"] = shade(part["color"], 0.62 if dark else 1.35, 0.95 if dark else 0.8)
        return used
    if part.get("material") in ("brass", "bronze", "copper") or cls in ("chrome", "metal") and name in ("silver", "grey", "gold", None) or cls == "chrome":
        return used if name in ("silver", "grey", "gold") else painted  # a metal's own color
    color = lib["colors"].get(name, {})
    if cls == "glass":
        if name not in (None, "white"):  # colored through: a dark glass of that hue
            part["fill"]["basecolor"] = shade(color["hex"], 0.6 if dark else 1.0 if light else 0.8, 1.2)
        return used
    if cls == "metal" and not (part["material"] in ("cast_iron", "iron_forged") and name in ("black", "charcoal", "brown")):  # iron is black by itself
        if part["material"] in ("aluminum", "cast_iron", "iron_forged"):
            part["substrate"] = {"material": part["material"]}
        part.pop("params", None)
        part.update(material="steel_painted", roughness=0.45)
    if cls == "wood" and (painted or name not in ("brown", "tan", "beige", "orange")):
        under = {"material": "wood_varnished", "color": "#7a5b46", "roughness": 0.8, "varnish": 0.0, "direction": "grain"}
        part.update(material="plaster_painted", params={"texture": 0, "cracks": 0, "specks": 0}, roughness=0.55, substrate=under, color="#cfcabb")
        part["class"] = "paint"
    if name:
        part["color"] = color.get(MATERIAL_CLASS.get(part.get("material", ""), ""), color["hex"])
        if dark or light:
            part["color"] = shade(part["color"], 0.68 if dark else 1.55, 0.95 if dark else 0.6)
    return used


def read_piece(name: str | None, words: list, parts: list, lib: dict) -> set:
    """A piece the sentence names ("black wooden legs") as one of the parts, new or not. The words it used."""
    made_of, any_metal = named_material(words, lib)
    if name is None or made_of in lib["no_material"] or not (made_of or mentions(words, lib["hues"])):
        return set()
    at = next((i for i, p in enumerate(parts) if i and plain(p["name"]) == plain(name)), len(parts))
    if at == len(parts):
        hue = next((name for _, _, name in mentions(words, lib["hues"])), None)
        made_of, any_metal = made_of or {"silver": "steel_bare", "gold": "brass"}.get(hue, "plastic" if part_class(parts[0]) == "glass" else None), False
        parts.append({**copy.deepcopy(parts[0]), "name": name})
    parts[at] = of_material(parts[at], made_of, any_metal, lib)
    return paint(parts[at], words, lib) | taken(words, [*lib["pieces"][name], *lib["exact"].get(made_of, []), *sum(lib["any_metal"].values(), [])])


def describe(text: str) -> dict:
    """{"type", "condition", "parts", ...} for a sentence about an object, from library/object_types.json. The type gives the parts, and a material,
    color, finish or condition the sentence names wins over the type's own. The object is made of what is named for it, the first if there are two;
    what is named behind "with" is a piece of it. "unused": the words that changed nothing. {"missing": a material the library lacks} when it is made
    of that, {} when the sentence says neither what it is nor what it is made of."""
    lib = words_of_objects()
    own, pieces = split_sentence(text, lib)
    # A chair with a steel frame is a steel chair; one with a leather seat is not one of leather.
    made_of, any_metal = next((found for words in (own, *(w for name, w in pieces if name in ("frame", "body"))) if (found := named_material(words, lib))[0]), (None, False))
    best = kind_of(own, pieces, made_of, lib)
    if made_of in lib["no_material"]:
        return {"missing": made_of}
    if best is None and made_of is None:
        return {}
    kind = copy.deepcopy(lib["types"][best]) if best else {"parts": [{"name": "body"}]}
    parts = kind["parts"]
    main = parts[0] = of_material(parts[0], made_of, any_metal and not str(best).startswith("generic"), lib)  # a wooden barrel, a brass gate
    read = paint(main, own, lib)
    for rough, words in lib["finishes"].items():
        if (gloss := taken(own, words)) and "fill" not in main:
            main["roughness"] = float(rough)
            read |= gloss
    state = own + sum((words for _, words in pieces if not (named_material(words, lib)[0] or mentions(words, lib["hues"]))), [])  # "with rusty edges"
    for name, words in pieces:
        read |= read_piece(name, words, parts, lib)
    known = library("conditions")
    read |= {*SMALL, *LINKS, *MORE, *COAT} | taken(state, (*known["conditions"], *known["aliases"]))
    read |= taken(own, [*kind.get("keywords", []), *kind.get("strong", []), *lib["exact"].get(made_of, []), *(sum(lib["any_metal"].values(), []) if made_of in (*METALS, "brass", "bronze", "copper") else [])])
    unused = [w for w in dict.fromkeys(norm(text).split()) if w not in read and not w.isdigit()]
    out = {"type": best or "generic", "condition": words_condition(" ".join(state)) or kind.get("condition", "used"), "parts": parts,
           **({"unused": " ".join(unused)} if unused else {})}
    return {**out, **{k: v for k, v in kind.items() if k not in ("keywords", "strong", *out)}}


def complete(brief: dict) -> tuple[dict, list]:
    """The brief with parts, and a line for each thing that was filled in. A brief may be one sentence: {"object": "used green steel jerrycan"}."""
    if brief.get("parts"):
        return brief, []
    lib, found = library("object_types"), describe(brief.get("object", ""))
    if "missing" in found:
        raise SystemExit(f'brief: no "parts", and its "object" is made of {found["missing"]}: {lib["no_material"][found["missing"]]["say"]}')
    if not found:
        raise SystemExit("brief: no \"parts\", and its \"object\" names nothing library/object_types.json knows; "
                         "say what the object is and what it is made of (\"old wooden table\"), or give its parts")
    main, others = found["parts"][0], found["parts"][1:]
    if "material" in main:  # parameters of a material that was rebuilt since
        main["params"] = {k: v for k, v in main.get("params", {}).items() if k in material(main["material"]).get("params", {})}
        if not main["params"]:
            del main["params"]
    brief = {**brief, "condition": brief.get("condition") or found["condition"], "parts": [main]}
    look = lambda part: f'{part.get("material") or part["class"]} {part.get("color") or part["fill"]["basecolor"]}'
    lines = [f'no "parts": the whole object is {look(main)}, condition {condition(brief)}, from its "object" ({found["type"]})']
    usual = lib["types"].get(found["type"], {}).get("parts", [])
    asked, rest = [f'{p["name"]} ({look(p)})' for p in others if p not in usual and look(p) != look(main)], [p["name"] for p in others if p in usual]
    how = 'with "where" (vtd_prop.py islands, defaults)'
    if asked:
        lines.append(f'its words also name {", ".join(asked)}: a sentence makes one part, so give {"them parts" if len(asked) > 1 else "it a part"} {how}')
    if rest:
        lines.append(f'an object of this kind usually has {", ".join(rest)} too: name those parts {how}')
    if "unused" in found:
        lines.append(f'these words of its "object" changed nothing: {found["unused"]}')
    return brief, lines


# ---------------------------------------------------------------- checks
class Check:
    def __init__(self, brief: dict):
        self.brief, self.errors, self.warnings = brief, [], []
        self.parts = [p.get("name") for p in brief.get("parts", []) if isinstance(p, dict)]

    def keys(self, data, place: str, where: str) -> bool:
        if not isinstance(data, dict):
            self.errors.append(f'{where}: needs {{...}}, got {json.dumps(data)[:60]}')
            return False
        for key in data:
            if key not in KEYS[place] and not key.startswith(("_", "notes")):
                meant = f' (did you mean "{ALSO[key]}"?)' if ALSO.get(key) in KEYS[place] else nearest(key, KEYS[place])
                self.warnings.append(f'{where}: unknown key "{key}"{meant}, it changes nothing')
        return True

    def names(self, given, where: str) -> None:
        for name in [given] if isinstance(given, str) else given or []:
            if name not in self.parts:
                self.warnings.append(f'{where}: no part "{name}"{nearest(name, self.parts)}; the parts are {", ".join(map(str, self.parts))}')

    def number(self, data: dict, keys, where: str) -> None:
        for key in keys:
            if key in data and (isinstance(data[key], (str, list, dict)) or data[key] is None):
                self.errors.append(f'{where}: "{key}" needs a number, got {json.dumps(data[key])[:60]}')

    def color(self, value, where: str) -> None:
        if not (isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value)):
            self.errors.append(f'{where}: a color is sRGB hex such as "#a02a1c", got {json.dumps(value)[:60]}')

    def effect(self, name: str, where: str, more=()) -> None:
        effects = library("conditions")["effects"]
        names = {*effects, *library("conditions")["names"], *(row["name"] for rows in effects.values() for row in rows if "name" in row), *more}
        if name not in names:
            self.warnings.append(f'{where}: no effect "{name}"{nearest(name, names)}, it changes nothing; there are {", ".join(effects)}')

    def place(self, where, label: str) -> None:
        if where in (None, "rest"):
            return
        if not self.keys(where, "where", label):
            return
        for key in ("islands", "position", "map"):
            if isinstance(where.get(key), dict):
                self.keys(where[key], f"where, {key}", f"{label}, {key}")
        for band in where["band"] if isinstance(where.get("band"), list) else [where["band"]] if "band" in where else []:
            if self.keys(band, "where, band", f"{label}, band") and "along" in band:
                self.keys(band["along"], "along", f"{label}, along")
        for line in where["line"] if isinstance(where.get("line"), list) else [where["line"]] if "line" in where else []:
            self.keys(line, "where, line", f"{label}, line")
        for sub in where["and"] if isinstance(where.get("and"), list) else [where["and"]] if "and" in where else []:
            self.place(sub, f"{label}, and")

    def exposure(self, value, where: str) -> None:
        if isinstance(value, dict):
            self.keys(value, "exposure", where)
        elif isinstance(value, (str, list)):
            self.errors.append(f'{where}: a number (1 as drawn, 0 off) or {{{", ".join(KEYS["exposure"])}}}, got {json.dumps(value)[:60]}')

    def part(self, part, i: int) -> None:
        if not isinstance(part, dict) or not part.get("name"):
            self.errors.append(f'part {i + 1}: no "name"')
            return
        where = f'part "{part["name"]}"'
        self.keys(part, "part", where)
        if self.parts.count(part["name"]) > 1 and self.parts.index(part["name"]) == i:
            self.errors.append(f'{where}: two parts have this name')
        self.number(part, ("roughness", "metallic", "grain", "mottle", "relief"), where)
        base = [k for k in ("fill", "textures", "material") if k in part]
        for other in base[1:]:
            self.warnings.append(f'{where}: "{base[0]}" wins, its "{other}" changes nothing')
        if "material" in part and part["material"] not in materials():
            self.errors.append(f'{where}: no material "{part["material"]}"{nearest(part["material"], materials())}; the library has {", ".join(materials())}')
        elif base[:1] in (["material"], []):
            known = material(part.get("material", "plastic")).get("params", {})
            for key in part.get("params", {}):
                if key not in known:
                    self.warnings.append(f'{where}: {part.get("material", "plastic")} has no parameter "{key}"{nearest(key, known)}; it takes {", ".join(known)}')
        if base[:1] == ["fill"] and self.keys(part["fill"], "fill", f"{where}, fill"):
            for key in ("color", "params"):
                if key in part and not (key == "color" and "basecolor" not in part["fill"]):
                    self.warnings.append(f'{where}: "{key}" changes nothing beside a "fill"' + (' that has a "basecolor"' if key == "color" else ""))
        if "color" in part:
            self.color(part["color"], where)
        if part.get("class") is not None and part["class"] not in CLASSES:
            self.errors.append(f'{where}: no class "{part["class"]}"{nearest(part["class"], CLASSES)}; there are {", ".join(CLASSES)}')
        finish = part.get("finish")
        if isinstance(finish, str) and finish not in FINISH:
            self.errors.append(f'{where}: "finish" is a number or one of {", ".join(FINISH)}{nearest(finish, FINISH)}')
        if part.get("substrate") and part["substrate"].get("material") not in materials():
            self.errors.append(f'{where}: its substrate needs a library "material"{nearest(str(part["substrate"].get("material")), materials())}')
        self.place(part.get("where"), f"{where}, where")
        label = part.get("label")
        if label is not None and self.keys(label, "label", f"{where}, label") and not (label.get("image") and ("at" in label or "at_m" in label)):
            self.errors.append(f'{where}: its label needs an "image" and its place, "at" (0-1 of the box)')
        for name, amount in (part.get("wear") or {}).items():
            self.effect(name, f"{where}, wear")
            if isinstance(amount, dict):
                self.keys(amount, "wear", f"{where}, wear, {name}")
        self.exposure(part.get("exposure"), f"{where}, exposure")
        kinds = library("imperfections")["kinds"]
        for name in part.get("imperfections") or ():
            if name not in kinds:
                self.errors.append(f'{where}: no imperfection "{name}"{nearest(name, kinds)}; there are {", ".join(kinds)}')

    def run(self) -> None:
        brief = self.brief
        if not self.keys(brief, "brief", "brief"):
            return
        self.number(brief, ("size", "relief", "crisp", "grain", "occlusion", "seed"), "brief")
        for i, part in enumerate(brief.get("parts", [])):
            self.part(part, i)
        if isinstance(brief.get("finish"), str) and brief["finish"] not in FINISH:
            self.errors.append(f'brief: "finish" is a number or one of {", ".join(FINISH)}{nearest(brief["finish"], FINISH)}')
        for name, spec in (brief.get("wear") or {}).items():
            where = f"wear, {name}"
            self.effect(name, "wear")
            if isinstance(spec, dict) and self.keys(spec, "wear", where):
                for key in ("on", "off"):
                    self.names(spec.get(key), f"{where}, {key}")
                if spec.get("where"):
                    self.keys(spec["where"], "wear, where", f"{where}, where")
                if "color" in spec:
                    self.color(spec["color"], where)
        for name in brief.get("skip", []):
            self.effect(name, "skip")
        for name, change in (brief.get("tweak") or {}).items():
            self.effect(name, "tweak")
            if isinstance(change, dict):
                for key in change:
                    if key not in PLACES["layer"] and not key.startswith("_"):
                        self.warnings.append(f'tweak, {name}: unknown key "{key}"{nearest(key, PLACES["layer"])}, it changes nothing')
        self.exposure(brief.get("exposure"), "exposure")
        for key in ("interior", "filled", "underside", "rest"):
            if isinstance(brief.get(key), dict):
                self.keys(brief[key], key, key)
                self.names(brief[key].get("only"), f"{key}, only")
        for name in brief.get("effect_relief") or {}:
            if name not in PLACES["wear"][1:]:
                self.warnings.append(f'effect_relief: no effect "{name}"{nearest(name, PLACES["wear"][1:])}; there are {", ".join(PLACES["wear"][1:])}')
        for key, place in (("decals", "decal"), ("beads", "beads"), ("stitches", "stitches")):
            for i, entry in enumerate(brief.get(key, [])):
                self.keys(entry, place, f"{place} {i + 1}")


def check(brief: dict) -> tuple[list, list]:
    """(errors, warnings): what cannot be built, and what would change nothing."""
    walk = Check(brief)
    walk.run()
    return walk.errors, walk.warnings
