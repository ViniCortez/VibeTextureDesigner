"""The look of props built before the review of December 2026: a brief with "look": 1.

vtd_prop.py builds look 2 (tools/vtd_wear.py). This module keeps the old grain, wear stack and inside faces, with
the numbers and the mask presets of that time (library/look1.json), so an old brief can still give the recipe it
always gave, and an old recipe the wear it was made with. Nothing here is to be improved. Library materials are not
pinned: a material that was rebuilt since looks as it does now.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from vtd_brief import FINISH, LIBRARY, MATERIAL_CLASS, part_only, resolve, substrate_class, where_ops
from vtd_regions import layer_effect


def load() -> dict:
    return json.loads((LIBRARY / "look1.json").read_text(encoding="utf-8"))


def part_class(part: dict) -> str:
    """The class of a part, as it was: a part without a material was "unknown", and so was concrete."""
    if "class" in part:
        return part["class"]
    cls = MATERIAL_CLASS.get(part.get("material", ""), "unknown")
    return "unknown" if cls == "stone" else cls


def grain(part: dict, brief: dict, seed: int) -> list | None:
    """Mottle in the color, one-texel grain in gloss and relief."""
    values = load()["materials"].get(part.get("material", "plastic"), {}).get("grain")
    if "textures" in part and not str(part["textures"]).startswith("scan:") and "grain" not in part:
        # The object's own texture set (a folder painted in its UV space) already carries its fine detail; a
        # procedural grain on top read as a green stipple over the smooth rubber boots (training, rule 34).
        return None
    if not values or not part.get("grain", 1.0):
        return None
    k = float(part.get("grain", 1.0)) * float(brief.get("grain", 1.0))
    finish = part.get("finish", brief.get("finish", "satin"))
    values = dict(values, height=values["height"] * (float(finish) if isinstance(finish, (int, float)) else FINISH[finish]))
    values = {key: round(v * k, 4) for key, v in values.items()}
    return [
        {"source": "grunge", "name": "mottle", "scale": float(part.get("mottle_scale", 0.25)), "grain": 0.8, "seed": seed + 1,
         "color": round(values.get("color", 0) * float(part.get("mottle", 1.0)), 4)},
        {"source": "grunge", "name": "texel_grain", "seed": seed, "roughness": values.get("roughness", 0)},
        {"source": "grunge", "name": "texel_grain", "seed": seed + 2, "height": values.get("height", 0)}]


def wear(brief: dict, parts: list, condition: str, protect: list) -> tuple[list, dict]:
    """(layers, wear levels per effect) of the old condition stack."""
    lib = load()["conditions"]
    skip, tweak, asked = set(brief.get("skip", [])), brief.get("tweak", {}), brief.get("wear", {})
    unknown = set(asked) - {t["name"] for t in lib[condition]}
    if unknown:
        raise SystemExit(f"\"wear\" names {', '.join(sorted(unknown))}, not in condition {condition} of look 1: "
                         f"{', '.join(t['name'] for t in lib[condition])}")
    layers, levels = [], {}
    for template in lib[condition]:
        if template["name"] in skip:
            continue
        spec = asked.get(template["name"], 1.0)
        spec = {"amount": spec} if isinstance(spec, (int, float)) else dict(spec)
        amount = float(spec.get("amount", 1.0))
        if amount <= 0:
            continue
        layer = json.loads(json.dumps(template))
        layer.update(tweak.get(layer["name"], {}))
        allowed = layer.pop("classes", None)
        off, on = set(spec.get("off", [])), spec.get("on")
        targets = [p for p in parts if (allowed is None or part_class(p) in allowed) and p["name"] not in off
                   and (on is None or p["name"] in on) and float(p.get("wear", {}).get(layer["name"], 1.0)) > 0]
        # Paint over wood (or plastic, plaster...): chips open onto that material and no rust forms.
        if layer.get("effect") == "rust" or layer.get("material") == "iron_rusted":
            targets = [p for p in targets if substrate_class(p) in (None, "metal")]
        groups = [(layer, targets)]
        if layer.get("effect") == "chips" and "material" in layer:
            under = {}
            for p in targets:
                if substrate_class(p) not in (None, "metal"):
                    under.setdefault(json.dumps(p["substrate"], sort_keys=True), []).append(p)
            if under:
                groups = [(layer, [p for p in targets if substrate_class(p) in (None, "metal")])]
                for key, group in under.items():
                    sub, copy = json.loads(key), json.loads(json.dumps(layer))
                    copy["name"] = f"{layer['name']} {'+'.join(q['name'] for q in group)}"
                    copy["material"] = sub["material"]
                    copy["params"] = {k: v for k, v in sub.items() if k not in ("material", "class")}
                    copy.pop("halo", None)  # a rust and primer halo belongs to steel
                    groups.append((copy, group))
        for layer, targets in groups:
            if not targets:
                continue
            restricted = allowed is not None or off or on is not None or len(targets) < len(parts)
            effect = layer.get("effect", "")
            if effect in ("chips", "rust"):
                levels[effect] = round(0.5 * min(amount, 2.0), 3)  # 1 = as drawn, 2 = heavy
            else:
                layer["opacity"] = round(float(layer.get("opacity", 1.0)) * amount, 4)
            if "color" in spec:
                layer.setdefault("fill" if "fill" in layer else "params", {})["basecolor" if "fill" in layer else "color"] = spec["color"]
            if "where" in spec:
                layer["mask_ops"] = layer.get("mask_ops", []) + where_ops(spec["where"])
            fill = layer.get("fill", {})
            if protect:
                layer["mask_ops"] = layer.get("mask_ops", []) + protect
            if "params" in layer and "color" in layer["params"]:
                layer["params"]["color"] = resolve(layer["params"]["color"], None)
            if any(isinstance(v, str) and v.startswith("{") for v in fill.values()):  # "{light}": each part's own color
                for p in targets:
                    copy = json.loads(json.dumps(layer))
                    copy["name"], copy["only"] = f"{layer['name']} {p['name']}", part_only(p["name"])
                    color = p.get("color") or p.get("fill", {}).get("basecolor")
                    copy["fill"] = {k: resolve(v, color) for k, v in fill.items()}
                    if "textures" in p and effect == "fade":  # a scan has its own colors: grey and lighten them
                        copy.pop("fill")
                        copy["adjust"] = {"saturation": -0.5, "brightness": 0.06}
                    layers.append(copy)
                continue
            if restricted:
                layer["only"] = part_only([p["name"] for p in targets])
            if fill:
                layer["fill"] = {k: resolve(v, None) for k, v in fill.items()}
            else:
                layer.pop("fill", None)
            layers.append(layer)
    return layers, levels


def imperfections(parts: list) -> list:
    kinds, layers = load()["imperfections"], []
    for p in parts:
        wanted = p.get("imperfections") or {}
        for name, amount in ({name: 1.0 for name in wanted} if isinstance(wanted, list) else wanted).items():
            layer = json.loads(json.dumps(kinds[name]))
            layer.update(name=f"{name} {p['name']}", only=part_only(p["name"]), opacity=round(float(layer.get("opacity", 1.0)) * float(amount), 4))
            layers.append(layer)
    return layers


def interior(spec: dict, parts: list) -> list:
    """Inside faces as a coat of another color (rule 49). Look 2 ages the part's own color instead."""
    only = spec.get("only") or [p["name"] for p in parts if part_class(p) in ("metal", "chrome", "ceramic")]
    levels = spec.get("levels", [0.15, 0.6])
    out = [{"name": "interior", "effect": "stains", "crisp": 0, "only": part_only(only),
            "fill": {"basecolor": resolve(spec.get("color", "#a57652"), None), "roughness": float(spec.get("roughness", 0.24))},
            "opacity": float(spec.get("amount", 0.85)),
            "mask": {"source": "map:ambient_occlusion_far", "invert": True, "levels": levels}}]
    if float(spec.get("floor", 0.6)) > 0:
        out.append({"name": "interior_floor", "effect": "stains", "crisp": 0, "only": part_only(only),
                    "fill": {"basecolor": resolve(spec.get("floor_color", "#7c5238"), None)}, "opacity": float(spec.get("floor", 0.6)),
                    "mask": {"source": {"source": "map:ambient_occlusion_far", "invert": True, "levels": levels},
                             "ops": [{"op": "multiply", "source": "map:position", "channel": "g", "invert": True, "levels": [0.35, 0.95]}]}})
    return out


def pin(layers: list) -> list:
    """Writes the mask presets of that time into the layers in place of their names, and returns those names."""
    masks, pinned = load()["masks"], set()

    def fill_in(value, params):
        if isinstance(value, str) and value.startswith("$") and value[1:] in params:
            return params[value[1:]]
        if isinstance(value, dict):
            return {k: fill_in(v, params) for k, v in value.items()}
        return [fill_in(v, params) for v in value] if isinstance(value, list) else value

    def walk(value, where):
        if isinstance(value, list):
            return [walk(v, where) for v in value]
        if not isinstance(value, dict):
            return value
        value = {k: walk(v, where) for k, v in value.items()}
        if value.get("source") == "preset" and value.get("name") in masks:
            name, given = value["name"], value.get("params") or {}
            old, unknown = masks[name], sorted(k for k in given if k not in masks[name]["params"] and not k.startswith("_"))
            if unknown:
                raise SystemExit(f'layer "{where}": the preset "{name}" of look 1 has no {", ".join(unknown)} (it takes '
                                 f'{", ".join(sorted(old["params"]))}); "look": 2 in the recipe takes the presets of today')
            pinned.add(name)
            spec = fill_in(old["spec"], {**old["params"], **given})
            return {"source": walk(spec, where), **{k: v for k, v in value.items() if k not in ("source", "name", "params")}}
        return value

    for layer in layers:
        if not isinstance(layer, dict):
            continue  # vtd_recipe.py says so
        if "mask" in layer and "effect" not in layer and layer_effect(layer) != "base":
            layer["effect"] = layer_effect(layer)  # the name of its preset said so, and is about to go
        for key in ("mask", "mask_ops", "detail"):
            if key in layer:
                layer[key] = walk(layer[key], layer.get("name"))
    return sorted(pinned)


def keep(recipe) -> list:
    """A recipe from before the review, back to what it was made with: its mask presets, redrawn since under the same names,
    took the rust off the brackets of a crate (5 % of the object, then nothing). Such a recipe has no "look" and none of the noise
    keys every build writes since. It is marked "look": 1, and the names of the presets it pinned are returned."""
    if not isinstance(recipe, dict) or not isinstance(recipe.get("layers"), list):
        return []
    if recipe.get("look", 2 if "noise_style" in recipe or "noise_space" in recipe else 1) != 1:
        return []
    recipe["look"] = 1
    rules = json.loads((LIBRARY / "material_rules.json").read_text(encoding="utf-8"))["classes"]
    if isinstance(recipe.setdefault("material_rules", {}), dict):  # concrete had no class then: the crumbled edges of a barrier went
        recipe["material_rules"].setdefault("stone", rules["unknown"])
    return pin(recipe["layers"])


def crisp_field(ctx) -> np.ndarray:
    """The grain that soft edges got: a quarter per texel, the rest 1.5 mm. Its mean was taken with the gutter, so it
    widened every soft mask by up to a third, and the old recipes were tuned on that."""
    white = np.random.default_rng(1234).random((ctx.size, ctx.size), dtype=np.float32) * 2.0 - 1.0
    fine = np.where(ctx.position()[1], ctx.noise({"size_m": 0.0015, "octaves": 2, "gain": 0.5, "seed": 991}), 0.0)
    fine = (fine - float(fine.mean())) / max(float(fine.std()), 1e-6) * 0.5
    return np.clip(0.25 * white + 0.75 * fine, -1.0, 1.0).astype(np.float32)
