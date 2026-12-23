"""What the words of a brief mean, and what is wrong with it. Used by vtd_prop.py, which holds the format.

  describe("used green steel jerrycan")   type, parts and condition of an object, from library/object_types.json
  complete(brief)                         fills in the parts and the condition a brief leaves out, from its "object"
  condition(brief)                        clean, light, used, worn or heavy, from any usual word in English or Portuguese
  check(brief)                            one line for each key, name or value that would change nothing, with the nearest valid one

A misspelt key used to be ignored in silence ("roughnes": 0.2 left the default), and an unknown condition ended
in a KeyError. Keys that start with "_" or "notes" are notes.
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

from vtd_recipe import PLACES, nearest
from vtd_reference import hex_srgb, to_hex
from vtd_regions import CLASSES

ROOT = Path(__file__).resolve().parent.parent
LIBRARY = ROOT / "library"
MATERIAL_CLASS = {"steel_painted": "paint", "plaster_painted": "paint", "plastic": "plastic",
                  "rubber": "rubber", "steel_bare": "metal", "steel_galvanized": "metal",
                  "aluminum": "metal", "brass": "metal", "copper": "metal", "iron_rusted": "metal",
                  "chrome": "chrome", "wood_varnished": "wood", "cardboard": "paper", "packing_tape": "plastic", "concrete": "stone",
                  "ceramic_glazed": "ceramic", "leather": "leather"}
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
RUSTS = ("steel_painted", "steel_bare", "steel_galvanized", "iron_rusted")


def _words(text: str) -> tuple:
    return tuple(text.split())


KEYS = {  # where a key may stand -> the keys known there
    "brief": _words("object condition look seed size parts decals stitches skip tweak wear exposure rest occlusion interior underside "
                    "layers crisp base_normal material_rules bevel relief finish grain effect_relief"),
    "part": _words("name material color roughness metallic params fill class where finish grain mottle mottle_scale relief wear "
                   "imperfections substrate exposure seed") + SCAN_KEYS,
    "fill": PLACES["fill"],
    "where": _words("islands position band mesh_material map mask and"),
    "where, islands": _words("max_share min_share center except plus"),
    "where, position": _words("axis min max"),
    "where, map": _words("name channel above"),
    "where, band": _words("axis at at_m width_m ragged_m torn_m seed along"),
    "along": _words("axis min max torn_m"),
    "wear": _words("amount on off where color"),
    "wear, where": _words("x up depth fade cavity"),
    "exposure": _words("shelter touch ground face"),
    "interior": _words("color amount roughness levels only floor floor_color"),
    "underside": _words("color amount levels shelter only"),
    "rest": PLACES["rest"],
    "decal": _words("text shape points image color font stencil align opacity under_wear cap_m text_m at at_m normal size_m up rotate "
                    "depth_m angle roughness metallic height bevel_px"),
    "stitches": _words("islands band inset_mm stitch_mm gap_mm width_mm along and color roughness opacity seed"),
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


def has(text: str, phrase: str) -> bool:
    return f" {phrase} " in f" {text} "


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
    found = [(len(p.split()), list(known).index(v), v) for p, v in phrases.items() if has(text, p)]
    return max(found)[2] if found else None


def describe(text: str) -> dict:
    """{"type", "condition", "parts", ...} for a sentence about an object, from library/object_types.json: the type gives
    the parts, and a material, color, finish or condition the sentence names wins over the type's own."""
    lib, sentence = library("object_types"), norm(text)
    singular = " ".join(plain(w) for w in sentence.split())
    match = lambda phrase: has(sentence, phrase) or has(singular, phrase)
    # What it is, then what it is made of: "glazed ceramic pot with lid" shares "pot" and "lid" with cookware, and
    # was textured as brass until the material decided (rule 50).
    best, score = None, 0.0
    for name, kind in lib["types"].items():
        hits = sum(len(k.split()) for k in kind["keywords"] if match(k))
        points = hits + (sum(1 for k in kind.get("strong", []) if match(k)) if hits else 0)
        points *= 0.4 if name.startswith("generic") else 1.0
        if points > score:
            best, score = name, points
    made_of = [(len(k.split()), m) for m, entry in lib["materials"].items() for k in entry["words"] if match(k)]
    made_of = max(made_of)[1] if made_of else None
    if best is None and made_of is None:
        return {}
    kind = copy.deepcopy(lib["types"][best]) if best else {"parts": [{"name": "body", "material": made_of}]}
    parts = kind["parts"]
    if made_of and not any(p.get("material") == made_of or p.get("class") == made_of for p in parts):
        parts[0] = {"name": parts[0]["name"], "material": made_of}  # a wooden barrel, a brass gate
    main = parts[0]
    if main.get("material") in ("chrome", "glass"):  # no library material: a fill with the class of its own
        entry, cls = lib["materials"][main["material"]], main.pop("material")
        main.update(fill={"basecolor": entry["color"], "roughness": entry["roughness"], "metallic": 1.0 if cls == "chrome" else 0.0}, **{"class": cls})
    elif "color" not in main and main.get("material") in lib["materials"]:
        main.update(color=lib["materials"][main["material"]]["color"], roughness=lib["materials"][main["material"]]["roughness"])
    paint(main, sentence, lib)
    for rough, words in lib["finishes"].items():
        if any(match(w) for w in words) and "fill" not in main:
            main["roughness"] = float(rough)
    out = {"type": best or "generic", "condition": words_condition(sentence) or kind.get("condition", "used"), "parts": parts}
    return {**out, **{k: v for k, v in kind.items() if k not in ("keywords", "strong", *out)}}


def paint(main: dict, sentence: str, lib: dict) -> None:
    """The color a sentence names, on the main part: paint over bare metal, a stain or a paint on wood."""
    named = [(len(w.split()), -sentence.index(w), name, w) for name, entry in lib["colors"].items() for w in entry["words"] if has(sentence, w)]
    painted = any(has(sentence, w) for w in ("painted", "pintado", "pintada"))
    if not named and not painted:
        return
    _, _, name, word = max(named) if named else (0, 0, None, "")
    cls = MATERIAL_CLASS.get(main.get("material", ""), "")
    if main.get("material") in ("brass", "copper", "aluminum") or cls in ("", "chrome") or (cls == "metal" and name in ("silver", "grey", "gold")):
        return  # the metal's own color
    dark = any(has(sentence, w) for w in (f"dark {word}", f"deep {word}", f"{word} escuro", f"{word} escura"))
    light = any(has(sentence, w) for w in (f"light {word}", f"pale {word}", f"{word} claro", f"{word} clara"))
    if cls == "metal":
        main["material"], main["roughness"] = "steel_painted", 0.45
    if cls == "wood" and (painted or name not in (None, "brown", "tan", "beige", "orange")):
        under = {"material": "wood_varnished", "color": "#7a5b46", "roughness": 0.8, "varnish": 0.0, "direction": "grain"}
        main.update(material="plaster_painted", params={"texture": 0.15, "cracks": 0, "specks": 0}, roughness=0.55, substrate=under, color="#cfcabb")
        main["class"] = "paint"
    if name:
        entry = lib["colors"][name]
        main["color"] = entry.get(MATERIAL_CLASS.get(main.get("material", ""), ""), entry["hex"])
        if dark or light:
            main["color"] = shade(main["color"], 0.68 if dark else 1.55, 0.95 if dark else 0.6)


def complete(brief: dict) -> tuple[dict, list]:
    """The brief with parts, and a line for each thing that was filled in. A brief may be one sentence: {"object": "used green steel jerrycan"}."""
    if brief.get("parts"):
        return brief, []
    found = describe(brief.get("object", ""))
    if not found:
        raise SystemExit("brief: no \"parts\", and its \"object\" names nothing library/object_types.json knows; "
                         "say what the object is and what it is made of (\"old wooden table\"), or give its parts")
    main, others = found["parts"][0], [p["name"] for p in found["parts"][1:]]
    if "material" in main:  # parameters of a material that was rebuilt since
        main["params"] = {k: v for k, v in main.get("params", {}).items() if k in material(main["material"]).get("params", {})}
        if not main["params"]:
            del main["params"]
    brief = {**brief, "condition": brief.get("condition") or found["condition"], "parts": [main]}
    look = main.get("material") or main["class"]
    lines = [f'no "parts": the whole object is {look} {main.get("color") or main["fill"]["basecolor"]}, condition {condition(brief)}, from its "object" ({found["type"]})']
    if others:
        lines.append(f'a {found["type"]} usually has {", ".join(others)} too: name those parts with "where" (vtd_prop.py islands, defaults)')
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
        for key in ("interior", "underside", "rest"):
            if isinstance(brief.get(key), dict):
                self.keys(brief[key], key, key)
                self.names(brief[key].get("only"), f"{key}, only")
        for name in brief.get("effect_relief") or {}:
            if name not in PLACES["wear"][1:]:
                self.warnings.append(f'effect_relief: no effect "{name}"{nearest(name, PLACES["wear"][1:])}; there are {", ".join(PLACES["wear"][1:])}')
        for key, place in (("decals", "decal"), ("stitches", "stitches")):
            for i, entry in enumerate(brief.get(key, [])):
                self.keys(entry, place, f"{place} {i + 1}")


def check(brief: dict) -> tuple[list, list]:
    """(errors, warnings): what cannot be built, and what would change nothing."""
    walk = Check(brief)
    walk.run()
    return walk.errors, walk.warnings
