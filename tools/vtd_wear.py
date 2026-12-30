"""What a prop's life has done to it, for props built from a brief: grain, exposure, relief and wear as recipe layers.

The numbers are in library/conditions.json, the brief's keys in vtd_prop.py. From the bottom up:

  grain       the measured grain of the part's material (detail source "spectrum") and a tone of its own for every face
  interior    the inside of a vessel or a box: the part's own color, aged (rule 49)
  exposure    color and gloss follow the form: what is sheltered is darker and rough, what looks up or sticks out is
              rubbed smooth, the foot is dull. Without it one gloss covers the whole prop and it looks airbrushed
  relief      dents, creases, wrinkles and folds, unless the object's own normal map brings them
  wear        edges, chips, rust, scratches, stains, dirt and dust: how much of each comes from the condition

Every layer is an ordinary recipe layer: read the recipe, copy a layer into the brief's "layers" and change it.
"""
from __future__ import annotations

import copy
import json

import numpy as np

from vtd_brief import FINISH, library, material, part_class, part_only, resolve, rusts, shift_seeds, srgb, substrate_class, where_ops
from vtd_reference import hex_srgb

PLAIN = {"rules": False, "intensity": False, "thin": False}  # not wear: the form decides, nothing else
META = ("classes", "over", "rusts", "only_on", "not_on", "feature", "amount", "why")  # keys of conditions.json that are not a layer's
# Rows of library/spectra.json: what a surface of this class looks like once it is old. The library material brings the
# grain it has when new; the condition says how far a part has gone from there. Paint and plastic were measured both new and
# old ("aging" in conditions.json), so they go from one row to the other.
GRAIN_OF = {"metal": "steel", "rubber": "rubber", "wood": "wood_varnished", "ceramic": "glaze", "leather": "leather", "fabric": "cloth", "clay": "terracotta", "paper": "cardboard", "stone": "concrete"}


def number(value, default=1.0) -> float:
    """An amount given as a number, true or {"amount": ...}."""
    if isinstance(value, dict):
        value = value.get("amount", default)
    return float(default if value is None or value is True else value)


def roughness_of(part: dict) -> float:
    base = part.get("roughness", (part.get("fill") or {}).get("roughness"))
    if base is None:
        base = material(part.get("material", "plastic")).get("params", {}).get("roughness", {}).get("default", 0.5)
    return float(base)


def color_of(part: dict) -> str:
    color = part.get("color") or (part.get("fill") or {}).get("basecolor")
    if isinstance(color, str) and color.startswith("#"):
        return color
    default = color or material(part.get("material", "plastic")).get("params", {}).get("color", {}).get("default", [0.5, 0.5, 0.5])
    return "#" + "".join(f"{int(round(255 * min(max(float(v), 0.0), 1.0))):02x}" for v in default)


# ---------------------------------------------------------------- grain and faces
def grain_row(part: dict, condition: str) -> dict | None:
    """The keys of a "spectrum" detail that fit a part: the row of library/spectra.json it has when old, and for paint and plastic
    the one it has when new and how far it is from there (None: a surface without grain, like glass). It depends on what the
    part is and on its age. It once depended on its gloss, by a limit at 0.45: plastic turned to stone from 0.44 to 0.45."""
    cls = part_class(part)
    if cls in ("glass", "lens", "chrome"):
        return None
    if part.get("material") == "plaster_painted" or (cls == "paint" and substrate_class(part) == "wood"):
        return {"of": "paint_wood"}
    aging, own = library("conditions")["aging"].get(cls), library("spectra")["materials"].get(part.get("material"))
    if not aging or part.get("material") == "packing_tape" or cls == "paint" and own not in (None, aging["new"]):  # gilding is no enamel
        row = own or GRAIN_OF.get(cls)
        return {"of": row} if row else None
    between = lambda row, other, share: {row: round(1.0 - share, 2), other: share} if 0.0 < share < 1.0 else other if share else row
    old, new, light = aging["old"], aging["new"], sum(hex_srgb(color_of(part))) / 3.0
    if "pale" in aging:  # scuffs and dirt hardly show on white plastic: the paler, the more of the row measured on it
        old = between(old, aging["pale"], round(float(np.clip((light - 0.5) / 0.4, 0.0, 1.0)), 2))
    if "black" in aging:  # and dust shows most on black: twice the mottle of a colored one, new or used
        new = between(new, aging["black"], round(float(np.clip((0.3 - light) / 0.15, 0.0, 1.0)), 2))
    return {"of": old, "from": new, "age": aging[condition]}


def grain(part: dict, brief: dict, condition: str, seed: int, faces: float = 1.0) -> list:
    """The "detail" of a part's base layer in look 2: grain at every size from one seed, and each face's own tone."""
    lib, cls = library("conditions"), part_class(part)
    out, row = [], grain_row(part, condition)
    own_maps = "textures" in part and not str(part["textures"]).startswith("scan:")
    # The object's own texture set already carries its fine detail (rule 34).
    k = 0.0 if own_maps and "grain" not in part else number(part.get("grain")) * number(brief.get("grain"))
    if row and k > 0:
        ages = lib["ages"].get(cls, 0.7) if "from" not in row else 0.0
        amount = {c: k * max(1.0 - ages * (1.0 - v), 0.0) for c, v in lib["conditions"][condition]["grain"].items()}
        finish = part.get("finish", brief.get("finish", "satin"))
        amount["normal"] *= FINISH[finish] if isinstance(finish, str) else float(finish)
        if "textures" in part or "skin" in material(part.get("material", "")).get("params", {}):
            amount["normal"] = 0.0  # a scan has the relief it was scanned with, a casting the one its "skin" says
        amount = {c: round(v, 3) for c, v in amount.items()}
        out.append({"source": "spectrum", **row, **({"amount": amount} if set(amount.values()) != {1.0} else {}), "seed": seed})
        if (mottle := round(number(part.get("mottle")) * lib["aging"].get(cls, {}).get("mottle", {}).get(condition, 1.0), 3)) != 1.0:
            out[0]["mottle"] = mottle
    face = exposed(part).get("face")
    if face and faces > 0:
        out.append({"source": "random", "per": face.get("per", "face"), "seed": seed, **{c: round(v * faces, 4) for c, v in face.items() if c != "per"}})
    return out


# ---------------------------------------------------------------- exposure
def exposed(part: dict) -> dict:
    """The row of "exposure" for a part: its material's own one, else its class's."""
    table = library("conditions")["exposure"]
    return table.get(part.get("material")) or table.get(part_class(part), {})


def strengths(part: dict, brief: dict, condition: str) -> dict:
    """How strongly each term of the exposure works on a part: the condition's, times the brief's, times the part's."""
    out = dict.fromkeys(("shelter", "touch", "ground", "face"), 1.0)
    for value in (library("conditions")["conditions"][condition]["exposure"], brief.get("exposure", 1.0), part.get("exposure", 1.0)):
        for term in out:
            out[term] *= number(value.get(term)) if isinstance(value, dict) else number(value)
    return out


def inside_parts(brief: dict, parts: list) -> list:
    """The parts whose inside "interior" ages: the ones it names, else every vessel (metal, chrome, ceramic)."""
    spec = brief.get("interior")
    if not spec:
        return []
    only = spec.get("only") if isinstance(spec, dict) else None
    only = [only] if isinstance(only, str) else only
    return [p["name"] for p in parts if (p["name"] in only if only else part_class(p) in ("metal", "chrome", "ceramic", "clay"))]


def has_own_shelter(part: dict) -> bool:
    """Leather brings its own matte gaps (a layer "sheltered" in the material): its gloss is not added twice."""
    made_of = material(part.get("material", "")) if "fill" not in part and "textures" not in part else {}
    wanted = part.get("params", {}).get("sheltered", made_of.get("params", {}).get("sheltered", {}).get("default", 0))
    return any(layer.get("name") == "sheltered" for layer in made_of.get("layers", [])) and number(wanted, 0) > 0


# The mouth of a pot and the edge of its lid lie covered, and hands and cloths still reach them: on both Poly Haven pots they are
# 17 L* lighter than the open wall. On paint, plastic, leather and cardboard a covered edge is as dark as what is round it.
RUBBED_EDGES = ("metal", "chrome", "ceramic")
NO_EDGE = {"op": "multiply", "source": "map:curvature_wide", "levels": [0.7, 0.6]}


def masks(seed: int) -> dict:
    """Where each term of the exposure works. Soft fields of the form, broken by a noise so that no line follows a bake."""
    return {
        "shelter": {"source": "map:shelter",
                    "ops": [{"op": "multiply", "source": "noise", "size_m": 0.05, "octaves": 5, "seed": seed + 51, "levels": [-0.5, 0.65]}]},
        "touch": {"source": {"source": "map:sky", "levels": [0.35, 0.95]},
                  "ops": [{"op": "max", "source": {"source": "map:curvature_wide", "levels": [0.53, 0.68],
                                                   "ops": [{"op": "multiply", "source": "map:position", "channel": "g", "levels": [0.0, 0.7]}]}},
                          {"op": "multiply", "source": "map:shelter", "levels": [0.5, 0.05]},
                          {"op": "multiply", "source": "noise", "size_m": 0.12, "octaves": 4, "noise_detail": 0.5, "seed": seed + 52, "levels": [-0.3, 0.7]}]},
        "ground": {"source": {"source": "height", "full": 0.0, "zero": 0.35, "max_m": 0.5},
                   "ops": [{"op": "multiply", "source": "noise", "size_m": 0.07, "octaves": 5, "seed": seed + 53, "levels": [-0.5, 0.65]}]},
    }


def exposure(brief: dict, parts: list, condition: str, seed: int) -> list:
    """Color and gloss that follow the form, per class of material (finding of the December 2026 review: the form
    explains 30 to 66 % of the large gloss changes of an original and explained almost nothing of ours)."""
    inside = inside_parts(brief, parts)
    # A brief that darkens its recesses by hand has that part of it already.
    by_hand = min(1.0, number(brief.get("occlusion"), 0.0) / 0.5)
    groups: dict = {}
    for part in parts:
        entry, power, rough = exposed(part), strengths(part, brief, condition), roughness_of(part)
        for term in ("shelter", "touch", "ground"):
            values = entry.get(term)
            k = power[term]
            if not values or k <= 0:
                continue
            gloss, dark = float(values.get("gloss", 0.0)), 1.0
            if term == "shelter":
                dark = 1.0 - by_hand
                gloss *= not has_own_shelter(part)
            change = {"tint": round(1.0 - (1.0 - float(values.get("tint", 1.0))) * k * dark, 3), "saturation": round(float(values.get("saturation", 0.0)) * k * dark, 3),
                      "roughness": round(round(gloss * k * ((1.0 - rough) if gloss > 0 else rough) / 0.02) * 0.02, 2)}
            change = {c: v for c, v in change.items() if v != (1.0 if c == "tint" else 0.0)}
            if change:
                sheltered = term == "shelter"
                key = json.dumps([term, change, sheltered and part["name"] in inside, sheltered and part_class(part) in RUBBED_EDGES], sort_keys=True)
                groups.setdefault(key, []).append(part["name"])
    layers, where = [], masks(seed)
    for term in ("shelter", "touch", "ground"):
        found = [(json.loads(key), names) for key, names in groups.items() if json.loads(key)[0] == term]
        for (_, change, interior, rubbed), names in found:
            mask = copy.deepcopy(where[term])
            if rubbed:
                mask["ops"].append(dict(NO_EDGE))
            if interior:  # the far occlusion is 0 inside: "interior" ages those faces
                mask["ops"].append({"op": "multiply", "source": "map:ambient_occlusion_far", "levels": [0.15, 0.6]})
            if "tint" in change:
                change["tint"] = [change["tint"]] * 3
            layers.append({"name": term if len(found) == 1 else f"{term} {'+'.join(names)}"[:60], "effect": "fade", **PLAIN, "crisp": 0.15,
                           "only": part_only(names), "adjust": change, "mask": mask})
            if len(names) == len(parts):
                layers[-1].pop("only")
    return layers


def interior(brief: dict, parts: list) -> list:
    """Inside faces age apart from the outside (rule 49). On Poly Haven's brass pot the outside, which gets polished and handled,
    is a light pink-beige, while the inside and the lid's underside, which nobody polishes and the heat tarnishes, are one even
    darker brown (15 L* less). The far occlusion (bake --ao-far, about the object's size) is 0 on those faces and 1 outside.
    It ages the part's own color: a coat of one color hid three quarters of the detail inside the ceramic pot."""
    names, layers = inside_parts(brief, parts), []
    spec = brief["interior"] if isinstance(brief.get("interior"), dict) else {}
    levels = spec.get("levels", [0.15, 0.6])
    for part in (p for p in parts if p["name"] in names):
        own, cls = hex_srgb(color_of(part)), part_class(part)
        tint = [0.76] * 3 if cls in ("metal", "chrome") else [0.84] * 3
        if "color" in spec:
            tint = [round(min(max(float(a) / max(float(b), 0.02), 0.05), 2.0), 3) for a, b in zip(hex_srgb(spec["color"]), own)]
        measured = {} if part.get("material") not in library("conditions")["exposure"] else exposed(part).get("inside", {})
        tint = measured.get("tint", tint) if "color" not in spec else tint
        rough = float(spec["roughness"]) - roughness_of(part) if "roughness" in spec else measured.get("roughness", 0.3 * (cls == "ceramic") + 0.02)
        inside = {"source": {"source": "map:ambient_occlusion_far", "invert": True, "levels": levels}, "ops": [dict(NO_EDGE)]}
        label = "" if len(names) == 1 else f" {part['name']}"
        layers.append({"name": "interior" + label, "effect": "fade", **PLAIN, "crisp": 0.15, "only": part_only(part["name"]),
                       "adjust": {"tint": tint, "roughness": round(rough, 3)}, "opacity": float(spec.get("amount", 0.85)), "mask": inside})
        floor = float(spec.get("floor", 0.6 if cls == "metal" else 0.0))
        if floor > 0:
            # Darkest low down, where heat, food and standing water act longest: 8 L* in the lowest fifth of the brass pot.
            deep = [0.75, 0.69, 0.68]
            if "floor_color" in spec:
                deep = [round(min(float(a) / max(float(b) * t, 0.02), 1.0), 3) for a, b, t in zip(hex_srgb(spec["floor_color"]), own, tint)]
            layers.append({"name": "interior_floor" + label, "effect": "fade", **PLAIN, "crisp": 0.15, "only": part_only(part["name"]),
                           "adjust": {"tint": deep}, "opacity": floor,
                           "mask": {"source": inside, "ops": [{"op": "multiply", "source": "map:position", "channel": "g", "invert": True, "levels": [0.35, 0.95]}]}})
    return layers


HELD = {  # what a vessel held for years: the stain below its line, the line, and how rough each is
    "soil": {"color": "#866b4d", "roughness": 0.83, "amount": 0.96, "line_color": "#4f4a2b", "line_roughness": 1.0, "line": 0.8},
    "water": {"color": "#8f8a78", "roughness": 0.7, "amount": 0.25, "line_color": "#c4bda9", "line_roughness": 0.8, "line": 0.8},
}


def filled(brief: dict, parts: list, seed: int) -> list:
    """What a vessel held has marked its inside up to a line (rule 61). On an old clay vessel the wall below the soil is
    one calm brown, as light as the clay and hardly red, rough (0.83 against 0.51) and even; along the line stands a band of green
    algae, 5 to 20 mm high and gone in places; above it salts creep up the wall. The line follows the soil, not the horizon."""
    spec = brief.get("filled")
    if not spec:
        return []
    spec = {"with": "soil", **(spec if isinstance(spec, dict) else {})}
    if spec["with"] not in HELD:
        raise SystemExit(f"brief: \"filled\" knows {' and '.join(HELD)}, not {spec['with']!r}")
    held = {**HELD[spec["with"]], **{k: v for k, v in spec.items() if k not in ("with", "only", "level")}}
    level = number(spec.get("level"), 0.7)
    only = {"only": part_only(*spec["only"]) if isinstance(spec.get("only"), list) else part_only(spec["only"])} if spec.get("only") else {}
    inside = {"op": "multiply", "source": "map:enclosed", "levels": [0.04, 0.12]}

    def height(low: float, high: float, wobble: float = 0.05) -> dict:  # 1 at `low` of the object's height, 0 at `high`, or the other way round
        return {"source": "map:position", "channel": "g", "wobble": wobble, "levels": [high, low]}
    def torn(source: dict, low: float = 0.4, high: float = 0.6) -> dict:  # solid where the source is full, bare where it is 0, torn between
        noise = {"op": "average", "source": "noise", "size_m": [0.05, 0.02, 0.05], "octaves": 7, "gain": 0.75, "noise_detail": 1.0, "seed": seed + 61, "levels": [-0.4, 1.4]}
        return {"source": {"source": source, "ops": [noise], "levels": [low, high]}, "ops": [dict(inside)]}
    common = {**PLAIN, **only, "crisp": 0, "soften": False}
    grain = [{"source": "spectrum", "of": "terracotta", "amount": {"color": 0.7, "roughness": 0.7, "normal": 0, "hue": 0.3}, "seed": seed + 62, "top_up": False},
             {"source": "noise", "size_m": [3.0, 0.012, 3.0], "octaves": 3, "gain": 0.6, "seed": seed + 65, "color": 0.045, "roughness": 0.01}]  # it dried level by level
    layers = [{"name": "held_damp", "effect": "stains", **common, "adjust": {"tint": [0.98, 1.02, 0.92], "saturation": -0.3, "roughness": 0.14}, "opacity": 0.85,
               "mask": torn(height(level + 0.02, level + 0.3))},
              {"name": "held", "effect": "stains", **common, "fill": {"basecolor": srgb(held["color"]), "roughness": float(held["roughness"])},
               "opacity": float(held["amount"]), "detail": grain, "mask": torn(height(level - 0.03, level + 0.05))}]
    if number(held["line"]) > 0:
        def band(low: float, top: float, reach: float) -> dict:
            return {"source": height(level + low, level + top), "ops": [{"op": "multiply", "source": height(level - low, level - reach)}]}
        thick = {"op": "multiply", "source": "noise", "size_m": 0.09, "octaves": 3, "seed": seed + 64, "levels": [0.0, 0.7]}
        layers += [{"name": "held_line_dull", "effect": "stains", **common, "adjust": {"roughness": 0.12, "tint": [0.98, 1.0, 0.92]}, "opacity": number(held["line"]),
                    "mask": torn(band(0.01, 0.05, 0.12))},
                   {"name": "held_line", "effect": "stains", **common, "fill": {"basecolor": srgb(held["line_color"]), "roughness": float(held["line_roughness"])},
                    "opacity": number(held["line"]), "mask": torn({**(b := band(0.0, 0.02, 0.035)), "ops": [*b["ops"], thick]}, 0.3, 0.8)}]
    for name, share, size, color, opacity, crumb in (("held_salts", 0.02, 0.02, "#a59176", 0.55, False), ("held_crystals", 0.008, 0.0025, "#b9a997", 0.85, True)):
        drivers = [{"weight": 2.2, "mask": {"source": height(level + 0.05, level + 0.26), "ops": [{"op": "multiply", "source": height(level + 0.05, level + 0.02)}]}}]
        drivers += [{"weight": 1.4, "mask": {"source": "layer:held_salts"}}] if crumb else []
        layers += [{"name": name, "effect": "stains", **common, "fill": {"basecolor": srgb(color), "roughness": 0.72}, "opacity": opacity,
                    **({"edge": "crisp"} if crumb else {"detail": {"source": "spectrum", "of": "terracotta_film", "seed": seed + 67}}),
                    "mask": {"source": {"source": "dissolve", "share": share, "size_m": size, "keep": 0.8 if crumb else 0.93, "uneven": 0.9, "soft": 0.5 if crumb else 0.9,
                                        "seed": seed + 63, "drivers": drivers}, "ops": [dict(inside), {"op": "multiply", "source": height(level + 0.04, level)}]}}]
    return layers


# ---------------------------------------------------------------- wear
def canonical(wear: dict | None) -> dict:
    """The effects of a "wear" or "tweak", each under its own name, not an older one."""
    names = library("conditions")["names"]
    return {names.get(k, k): v for k, v in (wear or {}).items()}


def amounts(brief: dict, parts: list, condition: str, effect: str) -> dict:
    """{part name: amount} of an effect: the condition's number, times the brief's "wear", times the part's own."""
    lib = library("conditions")
    base, asked = lib["conditions"][condition]["wear"].get(effect), canonical(brief.get("wear")).get(effect)
    spec = asked if isinstance(asked, dict) else {}
    on, off = ([v] if isinstance(v, str) else v for v in (spec.get("on"), spec.get("off", [])))
    skipped = {lib["names"].get(k, k) for k in brief.get("skip", [])}
    out = {}
    for part in parts:
        own = canonical(part.get("wear")).get(effect)
        if effect in skipped or part["name"] in off or (on is not None and part["name"] not in on) or (base is None and asked is None and own is None):
            continue
        amount = (1.0 if base is None else float(base)) * number(asked) * number(own)
        if amount > 0:
            out[part["name"]] = round(amount, 4)
    return out


def fits(row: dict, part: dict) -> bool:
    if "classes" in row and part_class(part) not in row["classes"]:
        return False
    if row.get("rusts") and not rusts(part) or {part.get("material"), part.get("substrate", {}).get("material")} & set(row.get("not_on", ())):
        return False
    if "only_on" in row and part.get("material") not in row["only_on"]:
        return False
    under = substrate_class(part)
    if row.get("over") == "metal":
        return under in (None, "metal") and part.get("material") != "plaster_painted"
    if "over" in row:  # "wood", or "rest": everything else under a paint
        return (under == "wood") == (row["over"] == "wood")
    return True


MOST = 0.6  # of the surface: more of a share or an area is no longer marks on it


def scale(layer: dict, what: str, amount: float) -> float:
    """The amount on the number it stands for: a parameter of the mask (share, count, area), else the opacity. What is over the most
    a mask covers goes into the opacity. Returns the amount that is drawn: less than asked for when both are full."""
    mask = layer.get("mask") if isinstance(layer.get("mask"), dict) else {}
    home = mask.get("params", {}) if what in mask.get("params", {}) else mask if what in mask else None
    if what == "count" and home is not None:
        home[what] = int(round(home[what] * amount))
        return amount
    strength, over, full = float(layer.get("opacity", 1.0)), amount, 1.0
    if what != "opacity" and home is not None:
        full = MOST / float(home[what])
        over = max(amount / full, 1.0)
        home[what] = round(min(float(home[what]) * amount, MOST), 5)
    if over != 1.0:
        layer["opacity"] = round(min(strength * over, 1.0), 4)
    return min(amount, full / strength)


def opened(layer: dict, part: dict) -> dict:
    """What a chip shows: the steel under a paint, or the part's "substrate" (wood, plastic, plaster) as that material."""
    sub = part.get("substrate")
    if sub and substrate_class(part) != "metal":
        layer = {**layer, "material": sub["material"], "params": {k: v for k, v in sub.items() if k not in ("material", "class")}}
        if substrate_class(part) != "wood":
            layer.pop("halo", None)  # the greasy rim of the row for steel
    elif sub:
        layer = {**layer, "material": sub["material"], "params": {**layer.get("params", {}), **{k: v for k, v in sub.items() if k not in ("material", "class")}}}
    elif part.get("material") == "plaster_painted":
        layer = {k: v for k, v in layer.items() if k not in ("material", "params", "halo")}
        layer["fill"] = {"basecolor": "#b3a999", "roughness": 0.92, "metallic": 0.0}
    return layer


def wear(brief: dict, parts: list, condition: str, seed: int, protect: list, features: bool = True) -> tuple[list, list]:
    """(layers, lines to print): the effects of library/conditions.json that this brief's condition, "wear", "skip" and "tweak" ask
    for, one layer per kind of material and distinct amount. features: false leaves out the relief a normal map already has."""
    lib, layers, notes = library("conditions"), [], []
    tweak, asked = canonical(brief.get("tweak")), canonical(brief.get("wear"))
    for effect, rows in lib["effects"].items():
        amount, made, drawn = amounts(brief, parts, condition, effect), [], {}
        spec = asked.get(effect) if isinstance(asked.get(effect), dict) else {}
        for row in rows:
            if row.get("feature") and not features:
                continue
            name, groups = row.get("name", effect), {}
            for part in parts:
                if part["name"] not in amount or not fits(row, part):
                    continue
                layer = {"name": name, **{k: copy.deepcopy(v) for k, v in row.items() if k not in (*META, "name")}}
                change = tweak.get(name, {})
                layer.update(copy.deepcopy(change))
                if layer.get("effect") == "chips" and "material" in layer and "material" not in change:
                    layer = opened(layer, part)
                drawn[part["name"]] = max(drawn.get(part["name"], 0.0), scale(layer, row.get("amount", "opacity"), amount[part["name"]]))
                groups.setdefault(json.dumps(layer, sort_keys=True), (layer, []))[1].append(part["name"])
            made += groups.values()
        for layer, names in made:
            if "color" in spec and layer["name"] == effect:
                home, key = (layer.setdefault("params", {}), "color") if "material" in layer else (layer.setdefault("fill", {}), "basecolor")
                home[key] = spec["color"]
                if part_class(next(p for p in parts if p["name"] == names[0])) == "wood":
                    layer["opacity"] = round(0.7 * float(layer.get("opacity", 1.0)), 4)  # the grain and tone of the wood stay under it
            for home in ("fill", "params"):
                if home in layer:
                    layer[home] = {k: resolve(v, None) for k, v in layer[home].items()}
            ops = (where_ops(spec["where"]) if spec.get("where") else []) + protect
            if ops and "mask" in layer:
                layer["mask_ops"] = layer.get("mask_ops", []) + ops
            if len(names) < len(parts):
                layer["only"] = part_only(names)
            if sum(other["name"].split(" ")[0] == layer["name"] for other, _ in made) > 1:
                layer["name"] = f"{layer['name']} {'+'.join(names)}"[:60]
            layers.append(shift_seeds(linked(layer, layers), seed))
        full = [n for n, most in drawn.items() if most < 0.99 * amount[n]]
        if full and effect in asked:
            notes.append(f'"{effect}" at {amount[full[0]]:g} times a used object is more than it can draw: it stops at {drawn[full[0]]:.3g} (a layer of your own in "layers" can go further)')
        if not made and (number(asked.get(effect), 0.0) > 0 or any(number(canonical(p.get("wear")).get(effect), 0.0) > 0 for p in parts)):
            skipped = effect in {lib["names"].get(k, k) for k in brief.get("skip", [])}
            notes.append(f'"{effect}" does nothing here: {why_nothing(rows, [p for p in parts if p["name"] in amount], skipped, features)}')
    return layers, notes


def linked(layer: dict, above: list) -> dict:
    """A row whose marks gather in those of another ("drivers" with "layer:film") finds that layer under the name it got: one per
    group of parts, or none where the brief leaves it out. Without it the marks place themselves."""
    mask = layer.get("mask")
    if not isinstance(mask, dict) or "drivers" not in mask:
        return layer
    drivers = []
    for driver in mask["drivers"]:
        source = driver.get("mask", {}).get("source")
        if isinstance(source, str) and source.startswith("layer:"):
            wanted = source[6:]
            drivers += [{**driver, "mask": {**driver["mask"], "source": f"layer:{other['name']}"}} for other in above
                        if other["name"] == wanted or other["name"].startswith(wanted + " ")]
        else:
            drivers.append(driver)
    return {**layer, "mask": {**mask, "drivers": drivers}}


def why_nothing(rows: list, parts: list, skipped: bool, features: bool) -> str:
    """Why an effect that the brief asks for draws nothing."""
    if skipped:
        return 'the brief\'s own "skip" drops it'
    if not parts:
        return '"on", "off" and the amounts leave no part to it'
    if not features and all(row.get("feature") for row in rows):
        return "the object's own normal map (\"base_normal\") has this relief already"
    if all(row.get("rusts") for row in rows) and not any(map(rusts, parts)):
        return "only steel and iron rust"
    if own := sorted({p["material"] for p in parts for row in rows if p.get("material") in row.get("not_on", ()) and p["material"] != "cast_iron"}):
        return f"{', '.join(own)} ages in a way of its own, without it"
    if any(p.get("material") in row.get("not_on", ()) for p in parts for row in rows):
        return 'cast iron does not dent, and it rusts all over by its own "params": {"rust": 0.4}'
    wide = [row for row in rows if "only_on" not in row]  # a row for one material of a class adds nothing to say
    classes = {c for row in wide for c in row.get("classes", [])}
    classes |= {m for row in rows if not classes & set(row.get("classes", [])) for m in row.get("only_on", [])}
    return "it is for " + ", ".join(sorted(classes)) + (" over metal" if all(row.get("over") == "metal" for row in wide or rows) else "")


def imperfections(parts: list, seeds: dict) -> list:
    """Marks that live mostly in the roughness (fingerprints, smudges, dust along a screen's edges, hairline scratches), part
    by part, from library/imperfections.json. Glass, glossy plastic and polished metal show them first."""
    layers = []
    for part in parts:
        wanted = part.get("imperfections") or {}
        wanted = {name: 1.0 for name in wanted} if isinstance(wanted, list) else wanted
        for name, amount in wanted.items():
            layer = copy.deepcopy(library("imperfections")["kinds"][name]["layer"])
            layer = {"name": f"{name} {part['name']}", "only": part_only(part["name"]), **layer}
            layer["opacity"] = round(min(float(layer.get("opacity", 1.0)) * number(amount), 1.0), 4)
            layers.append(shift_seeds(layer, seeds.get(part["name"], 0)))
    return layers

