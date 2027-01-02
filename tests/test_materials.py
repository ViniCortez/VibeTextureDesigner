"""Tests of the library materials: each one, clean, as a whole recipe layer builds it. No height from a
scratch, the color and gloss that were asked for, and as much detail at every size as the original measured
in library/spectra.json (within a factor of 2).

Run from the repo root:  python -m pytest tests/test_materials.py -q
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import layer_composite as lc  # noqa: E402
import vtd_check  # noqa: E402
import vtd_form  # noqa: E402
import vtd_image  # noqa: E402
import vtd_morph  # noqa: E402
import vtd_recipe  # noqa: E402
import vtd_spectrum  # noqa: E402

METERS = 0.82  # a wall that a 2048 map would show at 0.4 mm per texel
SIZE = 512
SHIFT = 2  # octaves of the table that a map of 512 is too coarse for

# "row": of library/spectra.json. "colors": a light and a dark one. "rough": what to ask for and how far the
# 2nd and 98th percentiles may be from it. "tone": how far L* may be from the color asked for, on average and at
# the 2nd and 98th percentiles.
MATERIALS = {
    "aluminum": {"row": "aluminum", "colors": ("#f0f0f1", "#8c8d90"), "rough": (0.35, 0.14), "tone": (2.0, 5.0)},
    "brass": {"row": "brass", "colors": ("#eed9a8", "#a8794a"), "rough": (0.24, 0.12), "tone": (2.0, 12.0)},
    "bronze": {"row": "bronze", "colors": ("#6a5a4c", "#40342d"), "rough": (0.23, 0.12), "tone": (4.0, 12.0),  # its drift only brightens
               "params": {"patina": 0, "verdigris": 0, "rubbed": 0, "black": 0}},  # the skin: test_bronze
    "ceramic_glazed": {"row": "glaze", "colors": ("#a99468", "#54402a"), "rough": (0.45, 0.2), "tone": (4.0, 18.0)},
    "cardboard": {"row": "cardboard", "colors": ("#c9b48a", "#8a6f45"), "rough": (0.6, 0.1), "tone": (1.5, 8.0), "scale": {"normal": 0.5}},
    "packing_tape": {"row": "tape", "colors": ("#9b8562", "#d8d8d2"), "rough": (0.45, 0.1), "tone": (1.5, 7.0), "scale": {"normal": 0.5}},
    "cast_iron": {"row": "cast_iron", "colors": ("#6a625d", "#2b2928"), "rough": (0.6, 0.12), "tone": (1.5, 4.0)},
    "concrete": {"row": "concrete_new", "colors": ("#a8a59e", "#5a5854"), "rough": (0.82, 0.12), "tone": (2.0, 10.0)},
    "marble": {"row": "marble", "colors": ("#cfcac0", "#6f6b63"), "rough": (0.3, 0.12), "tone": (2.0, 9.0)},
    "stone_weathered": {"row": "stone_open", "colors": ("#9f9384", "#8a8378"), "rough": (0.97, 0.17), "tone": (3.0, 22.0),  # every grain its own, a few glint
                        "params": {"algae": 0, "crust": 0, "lichen": 0}},  # the growth: test_stone
    "copper": {"row": "copper", "colors": ("#edb89e", "#b27359"), "rough": (0.3, 0.12), "tone": (4.0, 12.0)},
    "leather": {"row": "leather", "colors": ("#8a5936", "#2b2420"), "rough": (0.4, 0.12), "tone": (1.5, 9.0), "params": {"grain": 1.0},  # the row is of a pebbled hide
                "until": {"normal": 5}},  # from there on the original's relief is the folds of the cushion, which wear brings
    "leather_worn": {"row": "leather_worn", "colors": ("#af8467", "#4a3325"), "rough": (0.79, 0.12), "tone": (6.0, 16.0), "until": {"roughness": 5},  # its larger ones go with the tone
                     "params": {"torn": 0, "scuffs": 0, "grease": 0, "pull": 0}},  # the seams and the rubs: test_worn_leather
    "concrete_painted": {"row": "concrete_painted", "colors": ("#aca495", "#434039"), "rough": (0.76, 0.12), "tone": (2.0, 8.0),
                         "params": {"bare": 0, "pits": 0, "gouges": 0, "film": 0, "relief": 0}},  # what is gone and what lies on it: test_painted_concrete
    "plastic_aged": {"row": "plastic_matte", "colors": ("#a99f8c", "#803a2a"), "rough": (0.34, 0.24), "tone": (5.0, 17.0), "scale": {"roughness": 0.5},  # on a shining skin the grain of the gloss swings half as far
                     "params": {"fade": 0, "film": 0, "mud": 0, "mud_bits": 0, "haze": 0, "crumbs": 0, "crumbs_fine": 0, "scuffs": 0, "rub": 0, "relief": 0,
                                "grain": 1, "gloss_grain": 1, "tooth": 1}},  # what lies on it: test_aged_plastic
    "fabric": {"row": "cloth", "colors": ("#e4633f", "#42493f"), "rough": (0.8, 0.12), "tone": (4.0, 14.0),
               "until": {"normal": 3}},  # beyond the threads the originals' relief is their folds, which wear brings
    "terracotta": {"row": "terracotta", "colors": ("#9b604d", "#b99b74"), "rough": (0.6, 0.12), "tone": (3.0, 10.0), "until": {"normal": 1}},  # relief: its own test
    "iron_rusted": {"row": "rust", "colors": ("#8a5230", "#4a2413"), "rough": (0.82, 0.14), "tone": (5.0, 20.0)},
    "plaster_painted": {"row": "plaster", "colors": ("#e6e0d2", "#4a5d52"), "rough": (0.7, 0.12), "tone": (1.5, 5.0)},
    "plastic": {"row": "plastic_new", "colors": ("#e8e6e0", "#141414"), "rough": (0.35, 0.12), "tone": (1.0, 2.5)},
    "rubber": {"row": "rubber_new", "colors": ("#7a4a3a", "#1c1c1c"), "rough": (0.75, 0.12), "tone": (1.0, 4.0)},
    "rubber_aged": {"row": "rubber_new", "colors": ("#7a4a3a", "#1c1c1c"), "rough": (0.76, 0.12), "tone": (1.0, 7.0), "until": {"normal": 3},
                    "params": {"bloom": 0, "dust": 0, "cracks": 0}},  # the film, the crumbs and the pattern: test_molded
    "steel_bare": {"row": "steel_new", "colors": ("#c4c6c7", "#4a4c50"), "rough": (0.35, 0.12), "tone": (1.0, 4.0)},
    "steel_rusting": {"row": "steel_dull", "colors": ("#808183", "#5d6066"), "rough": (0.42, 0.12), "tone": (4.0, 17.0), "params": {"rust": 0}},  # the rust: test_rusting
    "steel_galvanized": {"row": "zinc", "colors": ("#b8bbbe", "#7d8083"), "rough": (0.4, 0.2), "tone": (1.5, 7.0)},
    "zinc_weathered": {"row": "zinc_old", "colors": ("#909397", "#6d7074"), "rough": (0.28, 0.12), "tone": (1.0, 5.0),  # its drift only brightens
                       "params": {"bloom": 0, "grime": 0, "flakes": 0}},  # the oxide and the grime: test_zinc
    "steel_painted": {"row": "paint_new", "colors": ("#e6e2d6", "#1f4a30"), "rough": (0.35, 0.12), "tone": (1.0, 4.0)},
    "iron_forged": {"row": "iron_forged", "colors": ("#7a706a", "#453f3d"), "rough": (0.56, 0.14), "tone": (2.0, 7.0), "until": {"normal": 3}},  # then the hammer
    "rock": {"row": "rock", "colors": ("#857464", "#5f564e"), "rough": (0.86, 0.12), "tone": (8.0, 26.0), "scale": {"normal": 0.5},  # a flat wall shows its broken side only in part
             "params": {"earth": 0, "rust": 0, "lichen": 0, "grey_lichen": 0, "moss": 0}},  # the chips, the earth and the lichens: test_rock
    "tree_bark": {"row": "bark", "colors": ("#8a7a62", "#64523a"), "rough": (0.77, 0.14), "tone": (8.0, 26.0), "until": {"normal": 3},
                  "params": {"bare": 0, "pale": 0, "crust": 0, "moss": 0, "lichen": 0}},  # the wood, the crust and the lichen: test_bark
    "wood_aged": {"row": "wood_aged", "colors": ("#9a7a55", "#72482a"), "rough": (0.52, 0.14), "tone": (3.0, 14.0), "until": {"normal": 3}},
    "tin_rusted": {"row": "tin_rusted", "colors": ("#8a7a5c", "#75583f"), "rough": (0.69, 0.3), "tone": (4.0, 16.0), "until": {"normal": 3},
                   "params": {"tin": 1, "crumbled": 0, "bright": 0, "dusty": 0, "dark": 0, "crumbs": 0}},  # the tin that is left: test_label
    "paper_label": {"row": "paper_label", "colors": ("#e4e4d9", "#a58f5f"), "rough": (0.44, 0.12), "tone": (1.0, 8.0), "until": {"normal": 3},
                    "params": {"dirt": 0, "scuffs": 0, "cockle": 0, "spots": 0}},  # the print and the stains: test_label
    "gilding": {"row": "gilding", "colors": ("#9b7743", "#65533a"), "rough": (0.53, 0.25), "tone": (4.0, 18.0), "until": {"normal": 3},
                "params": {"bole": 0, "dust": 0, "glaze": 0}},  # the wear is in test_gilding
    "chipboard": {"row": "chipboard", "colors": ("#a48057", "#8a6d4c"), "rough": (0.57, 0.15), "tone": (5.0, 22.0), "until": {"normal": 3},
                  "params": {"dark": 0, "damp": 0}},
    "soil": {"row": "soil", "colors": ("#7a7763", "#4a3d30"), "rough": (0.9, 0.12), "tone": (10.0, 45.0), "until": {"normal": 3},
             "params": {"stones": 0.3, "moss": 0, "roots": 0}},  # with its clods, which are most of it: test_label
    "knit": {"row": "knit", "colors": ("#4ba985", "#6d6a63"), "rough": (0.8, 0.22), "tone": (4.0, 14.0), "until": {"normal": 3},  # dull where it was rubbed
             "scale": {"color": 0.5}, "params": {"knit": 0, "holes": 0, "fade": 0}},  # the loops: test_knit
    "rubber_dipped": {"row": "rubber_dipped", "colors": ("#302e2e", "#7a4a3a"), "rough": (0.65, 0.16), "tone": (2.0, 9.0), "until": {"normal": 3},
                      "params": {"grid": 0, "earth": 0, "stain": 0, "lint": 0, "worn": 0}},  # the grid and the earth: test_knit
    "cloth_coated": {"row": "cloth_coated", "colors": ("#a5281c", "#5d6a52"), "rough": (0.31, 0.12), "tone": (1.5, 9.0), "until": {"normal": 3}, "scale": {"normal": 0.8, "roughness": 1.0},
                     "params": {"worn": 0, "crowns": 0, "peel": 0, "lines": 0, "dull": 0, "covered": 0, "weave": 0, "creases": 0, "gloss_grain": 1}},  # the wear: test_coated_cloth
    "rope": {"row": "cloth", "colors": ("#aea48a", "#6d7f92"), "rough": (0.6, 0.12), "tone": (1.0, 12.0), "until": {"normal": 1}, "scale": {"color": 0.7, "roughness": 0.4, "normal": 0.5},
             "params": {"grooves": 0, "relief": 0, "worn": 0, "soiled": 0}},  # the strands: test_coated_cloth
    "wood_oiled": {"row": "wood_oiled", "colors": ("#bda279", "#6b5240"), "rough": (0.83, 0.14), "tone": (0.5, 14.0), "until": {"normal": 3}, "scale": {"roughness": 1.0, "normal": 0.5},
                   "params": {"soak": 0, "figure": 0, "pores": 0, "rays": 0, "ends": 0, "cuts": 0, "border": 0, "damp": 0, "boards": 0, "groove": 0}},  # the rings and the oil: test_solid_wood
    "wicker": {"row": "wood_aged", "colors": ("#b38554", "#8c6a44"), "rough": (0.42, 0.14), "tone": (4.0, 14.0), "until": {"normal": 3},
               "params": {"pieces": 0, "specks": 0, "streaks": 0, "shade": 0, "relief": 0}},  # the strips: test_wicker
    "cane_bound": {"row": "wood_aged", "colors": ("#cca875", "#8c6a44"), "rough": (0.5, 0.14), "tone": (6.0, 22.0), "until": {"normal": 3},
                   "params": {"cover": 0, "relief": 0}},  # the turns: test_wicker
    "wood_varnished": {"row": "wood_varnished", "colors": ("#c08a52", "#6b3f22"), "rough": (0.4, 0.24), "tone": (3.5, 16.0)},
}


def rgb(code: str) -> list:
    return [int(code[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]


def lightness(color) -> np.ndarray:
    return vtd_spectrum.to_lab(np.asarray(color, np.float32))[..., 0]


def square(folder: Path, meters: float) -> Path:
    """An upright flat square that fills its UV space, with the maps every bake writes and nothing more."""
    folder.mkdir(parents=True)
    v, u = (np.mgrid[0:SIZE, 0:SIZE] + 0.5) / SIZE
    vtd_image.write_png16(folder / "position.png", np.stack([u, 1.0 - v, np.full_like(u, 0.5)], axis=2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png",
                          np.broadcast_to(np.float32([0.5, 0.5, 1.0]), (SIZE, SIZE, 3)).astype(np.float32))
    for name, value in (("curvature", 128), ("ambient_occlusion", 255)):
        Image.fromarray(np.full((SIZE, SIZE), value, np.uint8)).save(folder / f"{name}.png")
    island = np.zeros((SIZE, SIZE, 3), np.uint8)
    island[..., 0] = 1
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [meters, meters, 0.02]}))
    return folder


@pytest.fixture(scope="module")
def wall(tmp_path_factory) -> Path:
    return square(tmp_path_factory.mktemp("wall") / "maps", METERS)


@pytest.fixture(scope="module")
def close(tmp_path_factory) -> Path:
    """A quarter of the wall, at the texel size of a 2048 map: marks of a few mm have a shape here."""
    return square(tmp_path_factory.mktemp("close") / "maps", METERS / 4)


def build(wall: Path, work: Path, name: str, **params) -> dict:
    """The final maps of a recipe with this one material."""
    recipe = {"size": SIZE, "maps": str(wall), "layers": [{"name": "all", "material": name, "params": params}]}
    ctx, story = lc.build_context(recipe, work, work, SIZE)
    result, _ = lc.composite_layers(recipe["layers"], ctx, work, work, SIZE, None, story)
    return lc.finish(result, recipe, work, ctx, SIZE)


def octaves(image: np.ndarray, count: int) -> np.ndarray:
    """Median spread per octave, as library/spectra.json was measured."""
    f = np.fft.fftfreq(SIZE)[:, None] ** 2 + np.fft.rfftfreq(SIZE)[None] ** 2
    padded = np.asarray(image, np.float64)
    wave, before, out = np.fft.rfft2(padded), padded, []
    for k in range(count):
        blurred = np.fft.irfft2(wave * np.exp(-2 * np.pi ** 2 * f * (0.6 * 2 ** k) ** 2), s=padded.shape)
        tiles = ((before - blurred) ** 2).reshape(SIZE // 64, 64, SIZE // 64, 64).mean(axis=(1, 3))
        out.append(np.sqrt(np.median(tiles)))
        before = blurred
    return np.array(out)


def layers_of(name: str) -> list:
    return json.loads((lc.LIBRARY / "materials" / f"{name}.json").read_text(encoding="utf-8"))["layers"]


def sources(spec) -> list:
    """Every grunge, noise and preset name a mask is made of."""
    if isinstance(spec, dict):
        own = [spec.get("name")] if spec.get("source") in ("grunge", "preset") else []
        return own + [n for value in spec.values() for n in sources(value)]
    return [n for value in spec for n in sources(value)] if isinstance(spec, list) else []


@pytest.mark.parametrize("name", sorted(path.stem for path in (lc.LIBRARY / "materials").glob("*.json")))
def test_no_scratch_has_relief(name):
    """Vini's rule 1: a scratch is a line in the gloss and the color, never in the normal map or the height."""
    for layer in layers_of(name):
        details = layer.get("detail") or []
        for detail in details if isinstance(details, list) else [details]:
            assert not (any("scratch" in n for n in sources(detail)) and (detail.get("height") or detail.get("depth_mm"))), layer["name"]
        if any("scratch" in str(n) for n in [layer["name"], *sources(layer.get("mask"))]):
            assert "height" not in (layer.get("fill") or {}) and not (layer.get("height_offset") or layer.get("step_mm")), layer["name"]


def test_every_material_loads_and_uses_known_keys():
    errors, warnings = vtd_recipe.check_library()
    mine = [line for line in errors + warnings if "materials" in line]
    assert not mine, "\n".join(mine)


@pytest.mark.parametrize("name", MATERIALS)
def test_color_and_gloss_are_the_ones_asked_for(wall, tmp_path, name):
    spec = MATERIALS[name]
    for code in spec["colors"]:
        level, spread = spec["rough"]
        maps = build(wall, tmp_path, name, color=rgb(code), roughness=level, **spec.get("params", {}))
        light, asked = lightness(maps["basecolor"]), float(lightness(rgb(code)))
        assert abs(light.mean() - asked) < spec["tone"][0], (code, light.mean(), asked)
        assert np.abs(np.percentile(light, (2, 98)) - asked).max() < spec["tone"][1], (code, np.percentile(light, (2, 98)))
        assert np.abs(np.percentile(maps["roughness"], (2, 98)) - level).max() < spread, np.percentile(maps["roughness"], (2, 98))


@pytest.mark.parametrize("name", MATERIALS)
def test_detail_is_what_the_original_has(wall, tmp_path, name):
    spec = MATERIALS[name]
    row = vtd_spectrum.row_of(spec["row"], None)
    row = row.get("whole", row)  # a material that draws a pattern is measured with it
    maps = build(wall, tmp_path, name, color=rgb(spec["colors"][1]), roughness=spec["rough"][0], **spec.get("params", {}))
    planes = {"color": lightness(maps["basecolor"]), "roughness": maps["roughness"] * 100.0, "normal": maps["normal"][..., 0] * 100.0}
    for channel, image in planes.items():
        # "scale": the clean board is flat; half of the relief of the old box is its folds and dents
        want = np.array(row[channel])[SHIFT:] * spec.get("scale", {}).get(channel, 1.0)
        got = octaves(image, 5)
        for k in range(1, 4):  # the first octave of a small map is cut short, the last ones have few patches
            if want[k] >= 0.04 and k + SHIFT < spec.get("until", {}).get(channel, 99):
                assert want[k] / 2.0 <= got[k] <= want[k] * 2.0, (channel, k + SHIFT, got.round(2), want)


# ------------------------------------------------------------------ brass
def marks(maps: dict, plain: dict, step: float = 2.0) -> np.ndarray:
    """Where a feature darkened the surface by more than `step` L*."""
    return lightness(plain["basecolor"]) - lightness(maps["basecolor"]) > step


def reach(mask: np.ndarray, axis: int, far: int) -> float:
    """How likely a texel `far` further along an axis is marked too."""
    shifted = np.roll(mask, far, axis=axis)
    return float((mask & shifted).mean() / max(mask.mean(), 1e-9))


def test_brass_flecks_are_crumbs_not_dashes(close, tmp_path):
    """The old flecks were equal little rectangles, "confetti". Those of the original differ in size, gather, and lie level."""
    quiet = dict(tone=0, tarnish=0, lines=0, dents=0, pits=0, scratches=0, polish=0)
    plain, spotted = build(close, tmp_path, "brass", flecks=0, **quiet), build(close, tmp_path, "brass", flecks=1, **quiet)
    mask = marks(spotted, plain, 6.0)
    assert 0.01 < mask.mean() < 0.12
    assert reach(mask, 1, 3) > 1.25 * reach(mask, 0, 3)  # drawn out level round a wall
    labels, count = vtd_morph.label(mask)
    area = np.bincount(labels.ravel())[1:]
    assert count > 40 and np.percentile(area, 95) > 6 * np.percentile(area, 40), np.percentile(area, (40, 95))
    tiles = mask.reshape(8, SIZE // 8, 8, SIZE // 8).mean(axis=(1, 3))
    assert tiles.max() > 3 * np.median(tiles)  # clusters, and places with hardly any


def test_brass_drifts_round_its_own_color(wall, tmp_path):
    """Copper and beige patches are tints of the color asked for: the old ones were two fixed colors of a new brass."""
    for code in ("#eed9a8", "#a8794a"):
        flat, old = build(wall, tmp_path, "brass", color=rgb(code), tone=0, flecks=0), build(wall, tmp_path, "brass", color=rgb(code), tone=1, flecks=0)
        lab = lambda maps: vtd_spectrum.to_lab(maps["basecolor"].astype(np.float32))
        smooth = lambda image: image.reshape(16, SIZE // 16, 16, SIZE // 16).mean(axis=(1, 3))
        red, before = smooth(lab(old)[..., 1]), smooth(lab(flat)[..., 1])
        assert red.max() - before.max() > 1.5 and before.min() - red.min() > 1.0, code  # some redder, some greener
        assert abs(lab(old)[..., 0].mean() - lab(flat)[..., 0].mean()) < 1.5, code  # no darker for it


def test_verdigris_fills_a_groove_without_gaps(wall, tmp_path):
    """The old line of verdigris was cut to dashes by a noise."""
    grooved = tmp_path / "maps"
    shutil.copytree(wall, grooved)
    curvature = np.full((SIZE, SIZE), 128, np.uint8)
    curvature[250:256] = 40  # a level groove, 9 mm wide
    Image.fromarray(curvature).save(grooved / "curvature.png")
    green = build(grooved, tmp_path, "brass", color=rgb("#d2a374"), verdigris=1.0, flecks=0)
    lab = vtd_spectrum.to_lab(green["basecolor"].astype(np.float32))[..., 1]
    assert (lab[251:255].mean(axis=0) < 0).mean() > 0.95  # green nearly all the way along
    assert (lab[:230] < 0).mean() < 0.01  # and nowhere else


# ------------------------------------------------------------------ leather
def test_the_usual_leather_is_a_smooth_hide(close, tmp_path):
    """The default had the full net of a pebbled ottoman: a dining chair came out with a pale outline round every cell. The grain of its
    original (dining_chair_02) can hardly be seen: 0.2 to 0.3 L* per octave under 10 texels, where the pebbled hide has 0.4 to 0.8."""
    for code in ("#31231c", "#8a5936", "#d9d2c4"):
        usual, pebbled, none = (build(close, tmp_path, "leather", color=rgb(code), **more) for more in ({}, {"grain": 1.0}, {"grain": 0.0}))
        net = lambda maps, plane: float(np.std(plane(maps) - plane(none)))
        color, relief = (lambda maps: lightness(maps["basecolor"])), (lambda maps: maps["normal"][..., 0])
        assert net(usual, color) < 0.25 * net(pebbled, color) and net(usual, color) < 0.6, code
        assert 0.2 < net(usual, relief) / net(pebbled, relief) < 0.6, f"{code}: one still feels it"
        assert net(pebbled, color) > 1.2, code


def test_the_ottomans_briefs_ask_for_their_own_net():
    for name in ("brief_photo", "brief_reference"):
        parts = json.loads((ROOT / f"examples/ottoman/{name}.json").read_text(encoding="utf-8"))["parts"]
        assert [p["params"]["grain"] for p in parts if p.get("material") == "leather"] == [1.0, 1.0]


# ------------------------------------------------------------------ cast iron
def test_a_casting_is_rough_from_the_sand_and_rusts_softly(close, tmp_path):
    """Measured on a manhole cover: 0.13 of tilt at one texel on its rough sides, where rust has 0.03 and a steel sheet 0.002, one dull brown
    over all of it, and on the walked top a mix with no outline. As rusted iron it had no skin, as steel a sheet with pasted flakes."""
    slope = lambda name, **params: octaves(build(close, tmp_path, name, **params)["normal"][..., 0] * 100.0, 1)[0]
    rough = slope("cast_iron", skin=1.0)
    assert rough > 1.7 * slope("iron_rusted") and rough > 20.0 * slope("steel_bare") and slope("cast_iron", skin=0.1) < 0.2 * rough
    part, whole = (build(close, tmp_path, "cast_iron", rust=share, skin=0.4) for share in (0.4, 1.0))
    lab = vtd_spectrum.to_lab(whole["basecolor"].astype(np.float32)).reshape(-1, 3).mean(axis=0)
    assert np.abs(lab - np.array([34.9, 8.2, 12.0])).max() < 1.8 and abs(whole["roughness"].mean() - 0.82) < 0.03, lab
    red = vtd_spectrum.to_lab(part["basecolor"].astype(np.float32))[..., 1]
    red = vtd_morph.gaussian_filter(red, 2.0)
    step = np.hypot(*np.gradient(red))
    assert red.max() - red.min() > 4 and np.percentile(step, 99) < 0.08 * (red.max() - red.min())  # here and there, but over a dozen texels


# ------------------------------------------------------------------ ceramic
@pytest.fixture(scope="module")
def jar(tmp_path_factory) -> Path:
    """A round jar 0.4 m wide, analytic: foot, belly, shoulder, a hollow neck under a wide lip. v runs up the wall."""
    folder = tmp_path_factory.mktemp("jar") / "maps"
    folder.mkdir(parents=True)
    knots = np.array([(0.12, 0.0), (0.17, 0.05), (0.2, 0.12), (0.195, 0.19), (0.165, 0.215), (0.14, 0.24), (0.135, 0.29), (0.14, 0.33), (0.165, 0.355), (0.18, 0.37), (0.165, 0.385)])
    t = np.linspace(0, len(knots) - 1, 4000)
    r, y = (vtd_morph.gaussian_filter(np.tile(np.interp(t, np.arange(len(knots)), knots[:, k])[:, None], (1, 9)), 90)[:, 4] for k in (0, 1))
    along = np.concatenate([[0], np.cumsum(np.hypot(np.diff(r), np.diff(y)))])
    v = (np.arange(SIZE) + 0.5) / SIZE
    r, y = (np.interp((1 - v) * along[-1], along, q) for q in (r, y))
    dr, dy = np.gradient(r), np.gradient(y)
    tilt = -np.stack([dy, -dr]) / np.hypot(dr, dy)  # (outward, up); v runs down, so both turn round
    turn = 2 * np.pi * (np.arange(SIZE) + 0.5) / SIZE
    grid = lambda a, f: (a[:, None] * f[None]).astype(np.float32)
    ones = np.ones(SIZE)
    place = np.stack([0.5 + grid(r, np.cos(turn)) / 0.4, grid(y, ones) / 0.4, 0.5 + grid(r, np.sin(turn)) / 0.4], axis=2)
    normal = np.stack([grid(tilt[0], np.cos(turn)), grid(tilt[1], ones), grid(tilt[0], np.sin(turn))], axis=2)
    vtd_image.write_png16(folder / "position.png", place.astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", (normal * 0.5 + 0.5).astype(np.float32))
    for name, value in (("curvature", 128), ("ambient_occlusion", 255)):
        Image.fromarray(np.full((SIZE, SIZE), value, np.uint8)).save(folder / f"{name}.png")
    island = np.zeros((SIZE, SIZE, 3), np.uint8)
    island[..., 0] = 1
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [0.4, 0.4, 0.4]}))
    return folder


CALM = dict(tone=0, rings=0, flow=0, pool=0, breaks=0, stains=0, flakes=0, crazing=0, specks=0)


def form(jar: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(how far up a place looks 0-1, how it bulges, how much sky it sees) of every row of the jar."""
    read = lambda path: vtd_image.read_float(path, True).reshape(SIZE, SIZE, -1)
    row = lambda name: read(vtd_form.ensure(jar, name))[..., 0].mean(axis=1)
    return read(jar / "world_space_normals.png")[..., 1].mean(axis=1), row("curvature_wide"), row("sky")


def test_a_fired_glaze_is_smooth(close, tmp_path):
    """A glaze is glass: smooth to the touch, a sixth of the fine relief of a grained plastic (rule 50). It does swell: the body
    of Poly Haven's pot tilts 0.0113 on average, 0.0015 of it finer than 2 texels of 0.6 mm. (This test used to compare the whole
    tilt at 5 mm per texel, where the swell counts and the grain of the plastic is gone, and asked for a glaze flatter than the original.)"""
    slope = lambda name, **params: build(close, tmp_path, name, **params)["normal"][..., :2]
    fine = lambda n: np.hypot(*(n[..., k] - vtd_morph.gaussian_filter(n[..., k], 2.0) for k in (0, 1))).mean()
    glaze, plastic = slope("ceramic_glazed"), slope("plastic", texture=0.4)
    assert fine(glaze) <= 0.2 * fine(plastic)
    assert np.hypot(glaze[..., 0], glaze[..., 1]).mean() < 0.0125


def test_the_second_glaze_lies_on_what_bulges_and_looks_up(jar, tmp_path):
    maps = build(jar, tmp_path, "ceramic_glazed", reactive=1.0, reactive_share=0.12, **CALM)
    plain = build(jar, tmp_path, "ceramic_glazed", **CALM)
    changed = np.abs(maps["basecolor"] - plain["basecolor"]).max(axis=2) > 0.12
    looks, bulge, _ = form(jar)
    rows = changed.mean(axis=1)
    assert rows[(bulge > 0.62) & (looks > 0.55)].mean() > 0.5
    assert rows[(bulge < 0.51) | (looks < 0.25)].mean() < 0.02  # a share larger than the rim does not spill over the jar
    seen = maps["basecolor"][changed]
    for name in ("reactive_a", "reactive_b", "reactive_c"):  # all three colors are there
        want = json.loads((lc.LIBRARY / "materials/ceramic_glazed.json").read_text())["params"][name]["default"]
        assert (np.abs(seen - np.array(want)).max(axis=1) < 0.09).mean() > 0.04, name


def test_a_band_stands_clear_of_hollow_and_overhang(jar, tmp_path):
    light = lightness(build(jar, tmp_path, "ceramic_glazed", bands=1.0, **CALM)["basecolor"]) - lightness(build(jar, tmp_path, "ceramic_glazed", **CALM)["basecolor"])
    looks, bulge, sky = form(jar)
    rows = light.mean(axis=1)
    wall = (bulge > 0.495) & (bulge < 0.53) & (looks < 0.7)
    assert rows[wall & (sky > 0.09)].mean() > 12 and rows[wall & (sky < 0.005)].mean() < 1  # nothing under the lip
    assert rows[bulge < 0.455].mean() < 7
    band = light[wall & (sky > 0.09)]
    assert np.percentile(band, 90) - np.percentile(band, 10) > 4  # torn, not a painted ring


def test_glaze_pools_dark_and_breaks_pale(jar, tmp_path):
    quiet = {k: v for k, v in CALM.items() if k not in ("pool", "breaks")}
    plain = build(jar, tmp_path, "ceramic_glazed", **CALM)
    made = build(jar, tmp_path, "ceramic_glazed", pool=1.0, breaks=1.0, **quiet)
    change = (lightness(made["basecolor"]) - lightness(plain["basecolor"])).mean(axis=1)
    gloss = (made["roughness"] - plain["roughness"]).mean(axis=1)
    looks, bulge, _ = form(jar)
    rim, hollow = (bulge > 0.66) & (looks > 0.6), bulge < 0.455
    assert change[hollow].mean() < -4 and change[rim].mean() > 8
    assert gloss[rim].mean() < -0.08 and gloss[hollow].mean() > 0.03


def test_drips_run_down_and_flow_has_no_wood_grain(jar, tmp_path):
    plain = build(jar, tmp_path, "ceramic_glazed", **CALM)
    drips = marks(build(jar, tmp_path, "ceramic_glazed", drips=1.0, **CALM), plain, 8.0)
    assert 0.001 < drips.mean() < 0.06 and reach(drips, 0, 12) > 2 * reach(drips, 1, 12)
    quiet = {k: v for k, v in CALM.items() if k != "flow"}
    runs = lightness(build(jar, tmp_path, "ceramic_glazed", flow=1.0, **quiet)["basecolor"]) - lightness(plain["basecolor"])
    strong = np.abs(runs) > 8.0  # over the grain
    assert 0.05 < strong.mean() < 0.4  # single runs with calm glaze between them: the old ones covered the wall like a veneer
    tiles = strong.reshape(8, SIZE // 8, 16, SIZE // 16).mean(axis=(1, 3))
    assert tiles.max() > 1.6 * np.median(tiles)  # more in some places than in others


def test_flakes_gather_above_and_leave_calm_glaze(wall, tmp_path):
    quiet = {k: v for k, v in CALM.items() if k not in ("stains", "flakes")}
    plain = build(wall, tmp_path, "ceramic_glazed", **CALM)
    aged = marks(build(wall, tmp_path, "ceramic_glazed", stains=0, flakes=1.0, **quiet), plain, 8.0)
    assert aged[: SIZE // 3].mean() > 4 * aged[-SIZE // 5:].mean()  # row 0 is the top
    tiles = aged[: SIZE // 2].reshape(8, SIZE // 16, 8, SIZE // 8).mean(axis=(1, 3))
    assert tiles.max() > 0.4 and tiles.min() < 0.1
def test_the_warm_patches_of_kraft_are_not_darker(wall, tmp_path):
    """Darker and more orange at once reads as rust on a cardboard box: "tone" turns the hue and leaves the lightness."""
    plain, toned = (build(wall, tmp_path / str(tone), "cardboard", tone=tone)["basecolor"] for tone in (0.0, 1.0))
    lift = lightness(toned) - lightness(plain)
    warmth = (toned[..., 0] - toned[..., 2]) - (plain[..., 0] - plain[..., 2])
    assert np.percentile(warmth, 95) - np.percentile(warmth, 5) > 0.03, "warmer here, yellower there"
    assert np.abs(lift).max() < 1.5, "L*"


# ------------------------------------------------------------------ fabric (rule 60)
def test_a_cloth_shows_threads_and_other_materials_do_not(close, tmp_path):
    share = {}
    for name in ("fabric", "leather", "plastic", "cardboard"):
        maps = build(close, tmp_path, name)
        share[name] = vtd_check.thread_share(maps["normal"], np.ones((SIZE, SIZE), bool))
    assert share["fabric"] > 2 * vtd_check.LIMITS["threads"], share
    assert max(share[n] for n in share if n != "fabric") < vtd_check.LIMITS["threads"], share


def test_threads_run_straight_and_nothing_lies_between_them_and_the_folds(close, tmp_path):
    normal = build(close, tmp_path, "fabric", weave=1.0, thread=0.0024)["normal"][..., :2]
    fine = np.abs(np.fft.fft2(normal[..., 0] - normal[..., 0].mean())) + np.abs(np.fft.fft2(normal[..., 1] - normal[..., 1].mean()))
    row, col = np.unravel_index(np.argmax(fine[:SIZE // 2, :SIZE // 2]), (SIZE // 2, SIZE // 2))
    assert min(row, col) <= 2 or row == pytest.approx(col, abs=2), "along the axes of the UVs, or where they cross"
    assert SIZE / max(row, col) == pytest.approx(6, rel=0.12) or SIZE / max(row, col) == pytest.approx(3, rel=0.12), "0.0024 m at 0.4 mm a texel"
    spread = octaves(normal[..., 0] * 100.0, 6)
    assert spread[4:].max() < 0.35 * spread[:3].max(), spread


def test_denim_has_two_colors_and_a_coated_nylon_one(close, tmp_path):
    light = {two: lightness(build(close, tmp_path, "fabric", color=rgb("#2c3a55"), pattern="twill", two_tone=two, thread=0.0016)["basecolor"]) for two in (0.0, 1.0)}
    assert light[1.0].std() > 2.5 * light[0.0].std()


UNHEARD = {("cardboard", "wrinkles"), ("fabric", "yarn"), ("packing_tape", "wrinkles"), ("plastic_aged", "grain"), ("zinc_weathered", "crust")}  # their looks were tuned without it: change them with their originals


@pytest.mark.parametrize("name", MATERIALS)
def test_a_detail_reaches_what_it_names(name):
    """A layer's detail only reaches the channels its fill or adjust names. A color swing on a layer without one does nothing,
    and nothing says so: write "brightness": 0.0 or "roughness": 0.0 in its adjust."""
    for layer in layers_of(name):
        adjust = set(layer.get("adjust", {}))
        has = set(layer.get("fill", {})) | adjust | ({"basecolor"} if adjust & {"saturation", "brightness", "contrast", "hue", "tint"} else set())
        details = layer.get("detail") or []
        for detail in details if isinstance(details, list) else [details]:
            wants = {channel for key, channel in (("color", "basecolor"), ("roughness", "roughness")) if detail.get(key)}
            amount = detail.get("amount", 1)
            if detail.get("source") == "spectrum":  # its amounts stand for the keys
                wants = {"roughness"} if (amount.get("roughness", 1) if isinstance(amount, dict) else amount) else set()
            if (name, layer["name"]) not in UNHEARD:
                assert wants <= has, (layer["name"], wants - has)
