"""Reads a recipe before it is composited: misspelt keys, names that do not exist, keys that nothing reads.

A misspelt key ("octave": 7) or a layer with both a "material" and a "fill" would change nothing without a word. check() gives one line for each such
place, with the nearest valid name. layer_composite.py prints them as warnings before it starts, or stops
on them with --strict. What could never run (no "layers", an unknown material) always stops it.

  python tools/vtd_recipe.py recipe.json [more.json ...]   what is wrong, one line each; exit 1 if anything is
  python tools/vtd_recipe.py --library                     the same for the materials and presets of library/
  python tools/vtd_recipe.py --keys [PLACE]                the keys a place takes (layer, noise, spectrum, ...)

A key that starts with "_" is a note and is never checked.
"""

from __future__ import annotations

import argparse
import difflib
import inspect
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_form  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_regions  # noqa: E402
import vtd_runs  # noqa: E402
import vtd_spectrum  # noqa: E402

LIBRARY = Path(__file__).resolve().parent.parent / "library"
CHANNELS = ("basecolor", "roughness", "metallic", "height", "normal")
OPS = ("multiply", "max", "min", "subtract", "add", "screen", "average")
NOTES = ("notes", "comment", "doc", "about", "story")  # free text, and what the prop builder writes down


def _words(text: str) -> tuple:
    return tuple(text.split())


NOISE = _words("scale size_m octaves gain seed noise_style noise_detail")
DETAIL = _words("color roughness height drift depth_mm where")
SOURCES = {  # mask sources and the keys only they read
    "noise": NOISE,
    "grunge": _words("scale seed direction noise_style"),  # and the parameters of the one named
    "preset": _words("params"),
    "height": _words("range_m full zero max_m per wobble"),
    "crease": _words("from side scale length texture pre_blur width threshold"),
    "material": _words("select class"),
    "streaks": _words("from length width depth falloff grid erode"),
    "dissolve": _words("share size_m uneven keep soft seed drivers stretch direction facet_m"),
    "random": _words("per seed map"),
    "sky": _words("spread"),
    "line": _words("points width_m soft_m ragged seed"),
    "near": _words("of reach_m"),
    "rest": _words("share size_m seed interior flat"),
    "runs": tuple(vtd_runs.KEYS),
    "decal": _words("image at at_m normal size_m up rotate depth_m angle roughness metallic height bevel_px"),
    "spectrum": tuple(k for k in vtd_spectrum.KEYS if k != "source") + ("where",),
}
PLACES = {
    "recipe": _words("size maps layers bbox_size base_normal base_normal_directx ambient_occlusion height_normal_strength normal_bits "
                     "wear microsurface physical_scale material_classes material_rules ground_m antialias crisp dirt_soften "
                     "noise_style noise_detail noise_space look style"),
    "style": _words("name seed stroke simplify saturation contrast lift key light warm cool shadow darkest marks keep color_play gloss_from_color metal "
                    "normal_from_strokes detail_normal relief brushes edges creases"),
    "brush": _words("name width spacing aspect opacity dry gate sway cross taper where error from amount lighter darker"),
    "layer": _words("name material params textures fill decal adjust detail rest mask mask_ops mask_invert mask_levels mask_blur "
                    "mask_channel opacity only except effect rules intensity thin shading soften edge crisp halo blend channels "
                    "height_blend height_offset step_mm height_edge normal_strength relief uv_rotate part_offset part_variation "
                    "height_from_color height_normal strips tile detile scan_res roughness_remap tint saturation brightness"),
    "mask": _words("source mask name channel ops op warp wobble blur invert levels gamma grow breakup edge_falloff border soften"),
    "fill": CHANNELS[:4],
    "adjust": _words("saturation brightness contrast hue tint roughness metallic"),
    "halo": _words("fringe_mm fringe granular width_mm adjust strength noise noise_mm seed gain lip_mm lip"),
    "rest": _words("share size_m seed interior flat amount fine mid thin fine_px mid_px"),
    "soften": _words("width detail scale keep seed style size gain edge tear uneven"),
    "breakup": _words("amount spread scale detail seed"),
    "warp": _words("amount scale seed"),
    "part_variation": _words("map brightness saturation roughness"),
    "strips": _words("count first texture_meters uv_meters face_map part_map joint_threshold grain edges along_range"),
    "detile": _words("seed rotate cell"),
    "height_blend": _words("contrast offset level invert"),
    "wear": ("default", *vtd_regions.EFFECTS),
    "microsurface": ("materials", "effects"),
    "driver": ("weight", "mask"),
}
PAIRS = _words("levels mask_levels range_m roughness_remap threshold along_range")
# Read only beside "textures", and only beside "textures" or "material".
OF_TEXTURES = _words("uv_rotate part_offset height_from_color height_normal strips tile detile scan_res")
OF_SURFACES = _words("tint saturation brightness part_variation")
ALSO = {"colour": "color", "color": "basecolor", "albedo": "basecolor", "diffuse": "basecolor", "rough": "roughness",
        "metalness": "metallic", "metal": "metallic", "strength": "opacity", "alpha": "opacity", "type": "source", "clip": "only",
        "exclude": "except"}


def maps_read(data) -> set:
    """The names of every "map:<name>" inside a library file, the presets it uses included."""
    if isinstance(data, dict):
        source, found = data.get("source", data.get("mask")), set()
        if isinstance(source, str) and source.startswith("map:"):
            found.add(source[4:])
        if source == "preset" and (LIBRARY / "masks" / f"{data.get('name')}.json").is_file():
            found |= maps_read(json.loads((LIBRARY / "masks" / f"{data['name']}.json").read_text(encoding="utf-8")).get("spec"))
        return found.union(*(maps_read(v) for v in data.values()))
    return set().union(*(maps_read(v) for v in data)) if isinstance(data, list) else set()


def nearest(word: str, known) -> str:
    """' (did you mean "octaves"?)', or nothing when no known word is close."""
    known = [str(k) for k in known]
    close = [ALSO[word]] if ALSO.get(word) in known else difflib.get_close_matches(str(word), known, 1, 0.6)
    return f' (did you mean "{close[0]}"?)' if close else ""


def spec_keys(spec: dict) -> tuple:
    """The keys a mask spec takes, by its source."""
    source = spec.get("source", spec.get("mask"))
    extra = SOURCES.get(source, ()) if isinstance(source, str) else ()
    if source == "grunge" and spec.get("name") in vtd_grunge.REGISTRY:
        extra = (*extra, *(k for k in inspect.signature(vtd_grunge.REGISTRY[spec["name"]][0]).parameters
                           if k not in ("meters", "valid", "rng", "_")))
    if source == "map:position":
        extra = ("wobble",)
    return (*PLACES["mask"], *extra)


def is_number(value) -> bool:
    if isinstance(value, bool) or value is None:
        return isinstance(value, bool)
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False


class Check:
    """Walks a recipe or a library file. errors: what cannot run; warnings: what does not do what it says."""

    def __init__(self, base: Path | None = None, maps: Path | None = None):
        self.base = base
        self.maps = None if maps is None or not maps.is_dir() else {f.stem for f in maps.glob("*.png")} | set(vtd_form.MAPS)
        self.errors, self.warnings = [], []

    def param(self, value) -> bool:
        """A "$name" that a library file fills in later."""
        return isinstance(value, str) and value.startswith("$")

    def keys(self, data, known, where: str) -> bool:
        if not isinstance(data, dict):
            if not self.param(data):
                self.errors.append(f"{where}: needs {{...}}, got {json.dumps(data)[:60]}")
            return False
        for key in data:
            if key not in known and not key.startswith("_") and key not in NOTES:
                self.warnings.append(f'{where}: unknown key "{key}"{nearest(key, known)}, it changes nothing')
        for key in PAIRS:
            value = data.get(key)
            if value is not None and not self.param(value) and not (
                    isinstance(value, (list, tuple)) and len(value) == 2 and all(is_number(v) or self.param(v) for v in value)):
                self.errors.append(f'{where}: "{key}" needs two numbers, got {json.dumps(value)[:60]}')
        return True

    def number(self, data: dict, keys, where: str) -> None:
        for key in keys:
            if data.get(key) is not None and not is_number(data[key]) and not self.param(data[key]):
                self.errors.append(f'{where}: "{key}" needs a number, got {json.dumps(data[key])[:60]}')

    def options(self, data: dict, key: str, where: str, place: str | None = None) -> None:
        """A key that is either a switch or number, or a dict of options."""
        if isinstance(data.get(key), dict):
            self.keys(data[key], PLACES[place or key], f"{where}, {key}")

    # -------------------------------------------------------- masks
    def spec(self, spec, where: str, detail: bool = False, inside_ops: bool = False) -> None:
        if isinstance(spec, str):
            spec = {"source": spec}
        if not isinstance(spec, dict):
            self.errors.append(f"{where}: a mask is a {{\"source\": ...}} or the name of a file, got {json.dumps(spec)[:60]}")
            return
        source = spec.get("source", spec.get("mask"))
        if source == "spectrum" and detail:
            self.keys(spec, ("source", *SOURCES["spectrum"]), where)
            if spec.get("where"):
                self.spec(spec["where"], f"{where}, where")
            return
        self.keys(spec, (*spec_keys(spec), *(DETAIL if detail else ())), where)
        self.number(spec, _words("blur gamma grow edge_falloff border wobble octaves gain seed"), where)
        if source is None:
            self.errors.append(f'{where}: no "source"')
        elif isinstance(source, dict):
            self.spec(source, f"{where}, source")
        elif isinstance(source, str) and not self.param(source):
            self.source(source, spec, where)
        if "source" in spec and "mask" in spec:
            self.warnings.append(f'{where}: "source" and "mask" are the same key: "mask" is ignored')
        if "op" in spec and not inside_ops:
            self.warnings.append(f'{where}: "op" only counts inside "ops" and "mask_ops"')
        for a, b in (("size_m", "scale"), ("range_m", "full"), ("range_m", "zero")):
            if source in ("noise", "height") and spec.get(a) is not None and spec.get(b) is not None:
                self.warnings.append(f'{where}: "{a}" wins over "{b}", which is ignored')
        for key in ("from", "map") if source in ("streaks", "runs") else ("of",) if source == "near" else ():
            if isinstance(spec.get(key), dict):
                self.spec(spec[key], f"{where}, {key}")
        if source in ("streaks", "runs") and "from" not in spec:
            self.errors.append(f'{where}: "{source}" needs "from", the mask of the places it starts at')
        if source == "near" and "of" not in spec:
            self.errors.append(f'{where}: "near" needs "of", the mask of what it is near to')
        for i, driver in enumerate(spec.get("drivers") or [] if source == "dissolve" else []):
            place = f"{where}, driver {i + 1}"
            if isinstance(driver, dict) and "mask" in driver:
                self.keys(driver, PLACES["driver"], place)
                self.spec(driver["mask"], place)
            elif isinstance(driver, dict):
                self.spec({k: v for k, v in driver.items() if k != "weight"}, place)
        self.operations(spec.get("ops"), f"{where}, ops")
        for key in ("warp", "breakup", "soften"):
            self.options(spec, key, where)

    def operations(self, ops, where: str) -> None:
        if ops is None:
            return
        if not isinstance(ops, list):
            self.errors.append(f"{where}: needs a list of masks, each with an \"op\"")
            return
        for i, op in enumerate(ops):
            self.spec(op, f"{where} {i + 1}", inside_ops=True)
            kind = op.get("op", "multiply") if isinstance(op, dict) else "multiply"
            if kind not in OPS and not self.param(kind):
                self.errors.append(f'{where} {i + 1}: unknown op "{kind}"{nearest(kind, OPS)}; there are {", ".join(OPS)}')

    def source(self, source: str, spec: dict, where: str) -> None:
        if source in SOURCES and source != "spectrum":
            if source == "grunge" and not self.param(spec.get("name")) and spec.get("name") not in vtd_grunge.REGISTRY:
                known = sorted(vtd_grunge.REGISTRY)
                self.errors.append(f'{where}: ' + (f'unknown grunge "{spec["name"]}"{nearest(spec["name"], known)}' if spec.get("name")
                                                   else 'a grunge needs a "name"') + f'; there are {", ".join(known)}')
            if source == "preset":
                self.library_file("masks", spec.get("name"), spec.get("params"), where)
            if source == "decal":
                self.decal(spec, where)
        elif source == "spectrum":
            self.errors.append(f'{where}: "spectrum" is a source of "detail" only, it cannot be a mask')
        elif source.startswith("map:"):
            if self.maps and source[4:] not in self.maps:
                self.errors.append(f'{where}: no map "{source[4:]}"{nearest(source[4:], self.maps)}; '
                                   f'the maps folder has {", ".join(sorted(self.maps))}')
        elif source.startswith(("layer:", "stack:")):
            pass  # layer() knows the layers above, the engine the channels
        elif self.base is not None and not (self.base / source).is_file():
            known = [*(k for k in SOURCES if k != "spectrum"), "map:", "layer:", "stack:"]
            self.errors.append(f'{where}: "{source}" is neither a source{nearest(source, known)} nor a file')

    def decal(self, spec: dict, where: str) -> None:
        if not spec.get("image"):
            self.errors.append(f'{where}: a decal needs an "image"')
        elif self.base is not None and not (self.base / spec["image"]).is_file():
            self.errors.append(f'{where}: no file {self.base / spec["image"]}')

    def library_file(self, kind: str, name, params, where: str) -> None:
        if self.param(name):
            return
        known = sorted(p.stem for p in (LIBRARY / kind).glob("*.json"))
        one = kind[:-1] if kind == "materials" else "preset"
        if name not in known:
            self.errors.append(f'{where}: ' + (f'unknown {one} "{name}"{nearest(name, known)}' if name else f'no name of a {one}')
                               + f'; the library has {", ".join(known)}')
            return
        entry = json.loads((LIBRARY / kind / f"{name}.json").read_text(encoding="utf-8"))
        given = entry.get("params", {})
        if self.maps and (lost := sorted(maps_read(entry.get("spec")) - self.maps)):  # a material may read one in a layer it leaves out
            built = " (vtd_prop.py build writes it)" if set(lost) <= {"island_edge", "fold_edge", "grain_dir"} else ""
            self.errors.append(f'{where}: {one} "{name}" reads {", ".join(f"{m}.png" for m in lost)}, not in the maps folder{built}')
        for key in params or {}:
            if key not in given and not key.startswith("_"):
                self.errors.append(f'{where}: {one} "{name}" has no parameter "{key}"{nearest(key, given)}; '
                                   f'it takes {", ".join(sorted(given)) or "none"}')
            elif isinstance(given.get(key), dict) and given[key].get("retired"):
                self.warnings.append(f'{where}: {one} "{name}" no longer reads "{key}"; '
                                     f'it takes {", ".join(k for k in sorted(given) if not given[k].get("retired"))}')

    # -------------------------------------------------------- layers
    def layer(self, layer, where: str, above=()) -> None:
        if not self.keys(layer, PLACES["layer"], where):
            return
        self.number(layer, _words("opacity crisp height_offset step_mm mask_blur height_normal"), where)
        if "rest" in layer:
            if isinstance(layer["rest"], dict):
                self.keys(layer["rest"], PLACES["rest"], f"{where}, rest")
            for key in layer:
                if key not in ("name", "rest", "effect", "_notes") and key in PLACES["layer"]:
                    self.warnings.append(f'{where}: a "rest" layer reads only its "rest" keys, "{key}" is ignored')
            return
        paints = [k for k in ("decal", "material", "textures", "fill") if layer.get(k) is not None]
        for other in paints[1:]:
            self.warnings.append(f'{where}: paints its "{paints[0]}" only, "{other}" is ignored (give it a layer of its own)')
        first = paints[0] if paints else None
        if "adjust" in layer and first not in (None, "fill"):
            self.warnings.append(f'{where}: "adjust" is ignored beside "{first}" (put it in a layer above)')
        if first is None and not any(layer.get(k) for k in ("adjust", "detail", "height_offset", "step_mm")):
            self.warnings.append(f'{where}: paints nothing (no material, textures, fill, decal, adjust or detail)')
        for keys, needs in ((OF_TEXTURES, ("textures",)), (OF_SURFACES, ("textures", "material")), (("params",), ("material",))):
            for key in keys:
                if key in layer and first not in needs:
                    self.warnings.append(f'{where}: "{key}" only counts with {" or ".join(needs)}, it is ignored')
        if "normal_strength" in layer and "relief" in layer:
            self.warnings.append(f'{where}: "normal_strength" and "relief" are the same key: "relief" is ignored')
        if first == "material":
            self.library_file("materials", layer["material"], layer.get("params"), where)
        if first == "textures":
            self.textures(layer["textures"], where)
        if first == "decal" and self.keys(layer["decal"], SOURCES["decal"], f"{where}, decal"):
            self.decal(layer["decal"], f"{where}, decal")
        for key in ("fill", "adjust", "halo", "part_variation", "strips"):
            if layer.get(key) is not None:
                self.keys(layer[key], PLACES[key], f"{where}, {key}")
        if isinstance(layer.get("halo"), dict) and layer["halo"].get("adjust"):
            self.keys(layer["halo"]["adjust"], PLACES["adjust"], f"{where}, halo, adjust")
        for key in ("soften", "detile", "height_blend"):
            self.options(layer, key, where)
        for channel in layer.get("channels") or ():
            if channel not in CHANNELS:
                self.warnings.append(f'{where}, channels: unknown channel "{channel}"{nearest(channel, CHANNELS)}')
        if layer.get("effect") is not None and layer["effect"] not in (*vtd_regions.EFFECTS, "base", "decal"):
            self.errors.append(f'{where}: unknown effect "{layer["effect"]}"{nearest(layer["effect"], vtd_regions.EFFECTS)}; '
                               f'there are {", ".join(vtd_regions.EFFECTS)}, base, decal')
        self.mask_of(layer, where)
        details = layer.get("detail") or []
        for i, detail in enumerate(details if isinstance(details, list) else [details]):
            place = f"{where}, detail" + (f" {i + 1}" if isinstance(details, list) and len(details) > 1 else "")
            self.spec(detail, place, detail=True)
            if isinstance(detail, dict) and detail.get("source") != "spectrum" and not any(k in detail for k in DETAIL[:5]):
                self.warnings.append(f'{place}: no color, roughness, height, drift or depth_mm: it changes nothing')
        for source in self.names(layer):
            if source not in above:
                self.errors.append(f'{where}: "layer:{source}": no layer of that name above this one{nearest(source, above)}')

    def mask_of(self, layer: dict, where: str) -> None:
        old = [k for k in ("mask_invert", "mask_levels", "mask_blur", "mask_channel") if k in layer]
        if "mask" in layer:
            self.spec(layer["mask"], f"{where}, mask")
            if old and isinstance(layer["mask"], dict):
                self.warnings.append(f'{where}: {", ".join(old)} only count with a mask that is a file name; put them inside "mask"')
            if layer.get("soften") and isinstance(layer["mask"], dict) and "soften" in layer["mask"]:
                self.warnings.append(f'{where}: its mask has a "soften" of its own, the layer\'s is ignored')
        else:
            for key in (*old, *(k for k in ("mask_ops", "soften") if layer.get(k))):
                self.warnings.append(f'{where}: "{key}" is ignored without a "mask"')
        self.operations(layer.get("mask_ops"), f"{where}, mask_ops")

    def textures(self, source, where: str) -> None:
        if not isinstance(source, str):
            self.errors.append(f'{where}: "textures" is a folder or "scan:<id>"')
        elif source.startswith("scan:") or self.base is None or self.param(source):
            return
        elif not (self.base / source).is_dir():
            self.errors.append(f'{where}: no folder {self.base / source}')
        elif not any((self.base / source).glob("basecolor.*")):
            self.errors.append(f'{where}: no basecolor.png or .jpg in {self.base / source}')

    def names(self, data) -> list:
        """Every "layer:<name>" anywhere inside."""
        if isinstance(data, dict):
            return [n for key, value in data.items() for n in (
                [value[6:]] if key in ("source", "mask") and isinstance(value, str) and value.startswith("layer:") else self.names(value))]
        return [n for value in data for n in self.names(value)] if isinstance(data, list) else []

    def stack(self, layers, where: str = "") -> None:
        if not isinstance(layers, list) or not layers:
            self.errors.append(f'{where or "recipe"}: no "layers"')
            return
        above = []
        for i, layer in enumerate(layers):
            name = layer.get("name") if isinstance(layer, dict) else None
            if not name:
                self.errors.append(f'{where}layer {i + 1}: no "name"')
            elif name in above:
                self.warnings.append(f'{where}layer {i + 1}: "{name}" is the name of an earlier layer: '
                                     f'its mask file and "layer:{name}" show this one')
            self.layer(layer, f'{where}layer "{name}"' if name else f"{where}layer {i + 1}", above)
            above.append(name)

    def recipe(self, recipe) -> None:
        if not self.keys(recipe, PLACES["recipe"], "recipe"):
            return
        self.number(recipe, _words("size height_normal_strength ground_m crisp noise_detail normal_bits"), "recipe")
        for key in ("wear", "microsurface"):
            self.options(recipe, key, "recipe")
        levels = recipe["wear"].values() if isinstance(recipe.get("wear"), dict) else [recipe.get("wear", "light")]
        for level in levels:
            if isinstance(level, str) and level not in vtd_regions.LEVELS:
                self.errors.append(f'recipe, wear: unknown level "{level}"{nearest(level, vtd_regions.LEVELS)}; '
                                   f'use {", ".join(vtd_regions.LEVELS)} or 0-1')
        self.options(recipe, "dirt_soften", "recipe", "soften")
        if recipe.get("look", 2) not in (1, 2):
            self.errors.append(f'recipe: "look" is 2 (the mask presets of today) or 1 (those from before December 2026), got {json.dumps(recipe["look"])[:60]}')
        if recipe.get("style"):
            import vtd_paint  # only a stylized recipe needs it
            try:
                vtd_paint.load_style(recipe["style"])
            except SystemExit as error:
                self.errors.append(f"recipe: {error}")
        classes = recipe.get("material_classes") if isinstance(recipe.get("material_classes"), dict) else {}
        rules = recipe.get("material_rules") if isinstance(recipe.get("material_rules"), dict) else {}
        for key, name in [("material_classes", c) for c in classes.values()] + [("material_rules", c) for c in rules]:
            if name not in vtd_regions.CLASSES:
                self.errors.append(f'recipe, {key}: unknown class "{name}"{nearest(name, vtd_regions.CLASSES)}; '
                                   f'there are {", ".join(vtd_regions.CLASSES)}')
        for name, effects in rules.items():
            if isinstance(effects, dict):
                self.keys(effects, (*vtd_regions.EFFECTS, "metallic"), f"recipe, material_rules, {name}")
        if self.base is not None and recipe.get("maps") and not (self.base / recipe["maps"]).is_dir():
            self.errors.append(f'recipe: no maps folder {self.base / recipe["maps"]} (bake_mesh_maps.py writes it)')
        for key in ("base_normal", "ambient_occlusion"):
            path = recipe.get(key)
            if key == "base_normal" and isinstance(path, dict):
                self.keys(path, ("file", "smooth"), "recipe, base_normal")
                path = path.get("file")
            if self.base is not None and path and not (self.base / str(path)).is_file():
                self.errors.append(f'recipe: "{key}": no file {self.base / str(path)}')
        self.stack(recipe.get("layers"))


def check(recipe, base: Path | None = None) -> tuple[list, list]:
    """(errors, warnings) of a recipe, one line each. base: the folder its paths start at (None: files are not looked for)."""
    walk = Check(base, base / str(recipe.get("maps", "maps")) if base is not None and isinstance(recipe, dict) else None)
    walk.recipe(recipe)
    return walk.errors, walk.warnings


def check_library() -> tuple[list, list]:
    """The same for every material and preset of the library, and the wear layers of library/conditions.json."""
    errors, warnings = [], []
    for path in sorted((LIBRARY / "materials").glob("*.json")) + sorted((LIBRARY / "masks").glob("*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        walk = Check()
        where = f"library/{path.parent.name}/{path.name}: "
        walk.stack(entry.get("layers"), where) if path.parent.name == "materials" else walk.spec(entry.get("spec"), where + "spec")
        walk.options(entry, "soften", where + "file")
        text = json.dumps(entry)
        walk.warnings += [f'{where}parameter "{p}" is never used' for p, about in entry.get("params", {}).items()
                          if f'"${p}"' not in text and not about.get("retired")]
        errors, warnings = errors + walk.errors, warnings + walk.warnings
    conditions = LIBRARY / "conditions.json"
    if conditions.is_file():
        above = []
        own = ("classes", "over", "rusts", "only_on", "not_on", "feature", "amount", "why", "name")  # what vtd_wear.py reads itself
        for effect, rows in json.loads(conditions.read_text(encoding="utf-8"))["effects"].items():
            walk = Check()
            for i, row in enumerate(rows):
                name = row.get("name", effect)
                walk.layer({"name": name, **{k: v for k, v in row.items() if k not in own}}, f"library/conditions.json, {effect} {i + 1}", above)
                above.append(name)
            errors, warnings = errors + walk.errors, warnings + walk.warnings
    return errors, warnings


def read(path: Path) -> tuple[dict, list]:
    """(recipe, presets): a recipe file, with the mask presets it was made with when it is from before December 2026, and their names."""
    import vtd_look1  # it reads the briefs' module, which reads this one
    recipe = load(path)
    return recipe, vtd_look1.keep(recipe)


def load(path: Path) -> dict:
    """A recipe or brief file as it is, or one line that says why it cannot be read."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise SystemExit(f"{path}: {error.strerror or error}") from None
    except json.JSONDecodeError as error:
        raise SystemExit(f"{path}: not valid JSON, line {error.lineno} column {error.colno}: {error.msg}") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("recipes", type=Path, nargs="*")
    parser.add_argument("--library", action="store_true")
    parser.add_argument("--keys", nargs="?", const="", metavar="PLACE")
    args = parser.parse_args()
    if args.keys is not None:
        places = {**PLACES, **{k: v for k, v in SOURCES.items() if k not in PLACES}, "detail": DETAIL}
        if args.keys and args.keys not in places:
            raise SystemExit(f'no place "{args.keys}"{nearest(args.keys, places)}; there are {", ".join(sorted(places))}')
        for name in [args.keys] if args.keys else sorted(places):
            print(f"{name}: {', '.join(places[name])}")
        return
    if not args.recipes and not args.library:
        parser.error("name a recipe, or use --library or --keys")
    wrong = 0
    for path in args.recipes:
        errors, warnings = check(read(path)[0], path.resolve().parent)
        for line in [f"ERROR {e}" for e in errors] + warnings:
            print(f"{path.name}: {line}")
        wrong += len(errors) + len(warnings)
    if args.library:
        errors, warnings = check_library()
        print("\n".join([f"ERROR {e}" for e in errors] + warnings) or "library: every key is known")
        wrong += len(errors) + len(warnings)
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
