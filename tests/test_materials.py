"""Tests of the library materials: each one, clean, as a whole recipe layer builds it. No height from a
scratch, the color and gloss that were asked for, and as much detail at every size as the original measured
in library/spectra.json (within a factor of 2).

Run from the repo root:  python -m pytest tests/test_materials.py -q
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import layer_composite as lc  # noqa: E402
import vtd_image  # noqa: E402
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
    "cardboard": {"row": "cardboard", "colors": ("#c9b48a", "#8a6f45"), "rough": (0.6, 0.1), "tone": (1.5, 8.0), "scale": {"normal": 0.5}},
    "packing_tape": {"row": "tape", "colors": ("#9b8562", "#d8d8d2"), "rough": (0.45, 0.1), "tone": (1.5, 7.0), "scale": {"normal": 0.5}},
    "concrete": {"row": "concrete_new", "colors": ("#a8a59e", "#5a5854"), "rough": (0.82, 0.12), "tone": (2.0, 10.0)},
    "copper": {"row": "copper", "colors": ("#edb89e", "#b27359"), "rough": (0.3, 0.12), "tone": (4.0, 12.0)},
    "leather": {"row": "leather", "colors": ("#8a5936", "#2b2420"), "rough": (0.4, 0.12), "tone": (1.5, 9.0),
                "until": {"normal": 5}},  # from there on the original's relief is the folds of the cushion, which wear brings
    "iron_rusted": {"row": "rust", "colors": ("#8a5230", "#4a2413"), "rough": (0.82, 0.14), "tone": (5.0, 20.0)},
    "plaster_painted": {"row": "plaster", "colors": ("#e6e0d2", "#4a5d52"), "rough": (0.7, 0.12), "tone": (1.5, 5.0)},
    "plastic": {"row": "plastic_new", "colors": ("#e8e6e0", "#141414"), "rough": (0.35, 0.12), "tone": (1.0, 2.5)},
    "rubber": {"row": "rubber_new", "colors": ("#7a4a3a", "#1c1c1c"), "rough": (0.75, 0.12), "tone": (1.0, 4.0)},
    "steel_bare": {"row": "steel_new", "colors": ("#c4c6c7", "#4a4c50"), "rough": (0.35, 0.12), "tone": (1.0, 4.0)},
    "steel_galvanized": {"row": "zinc", "colors": ("#b8bbbe", "#7d8083"), "rough": (0.4, 0.2), "tone": (1.5, 7.0)},
    "steel_painted": {"row": "paint_new", "colors": ("#e6e2d6", "#1f4a30"), "rough": (0.35, 0.12), "tone": (1.0, 4.0)},
    "wood_varnished": {"row": "wood_varnished", "colors": ("#c08a52", "#6b3f22"), "rough": (0.4, 0.24), "tone": (3.5, 16.0)},
}


def rgb(code: str) -> list:
    return [int(code[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]


def lightness(color) -> np.ndarray:
    return vtd_spectrum.to_lab(np.asarray(color, np.float32))[..., 0]


@pytest.fixture(scope="module")
def wall(tmp_path_factory) -> Path:
    """An upright flat square that fills its UV space, with the maps every bake writes and nothing more."""
    folder = tmp_path_factory.mktemp("wall") / "maps"
    folder.mkdir()
    v, u = (np.mgrid[0:SIZE, 0:SIZE] + 0.5) / SIZE
    vtd_image.write_png16(folder / "position.png", np.stack([u, 1.0 - v, np.full_like(u, 0.5)], axis=2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png",
                          np.broadcast_to(np.float32([0.5, 0.5, 1.0]), (SIZE, SIZE, 3)).astype(np.float32))
    for name, value in (("curvature", 128), ("ambient_occlusion", 255)):
        Image.fromarray(np.full((SIZE, SIZE), value, np.uint8)).save(folder / f"{name}.png")
    island = np.zeros((SIZE, SIZE, 3), np.uint8)
    island[..., 0] = 1
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [METERS, METERS, 0.02]}))
    return folder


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
            assert "height" not in (layer.get("fill") or {}) and not layer.get("height_offset"), layer["name"]


def test_every_material_loads_and_uses_known_keys():
    errors, warnings = vtd_recipe.check_library()
    mine = [line for line in errors + warnings if "materials" in line]
    assert not mine, "\n".join(mine)


@pytest.mark.parametrize("name", MATERIALS)
def test_color_and_gloss_are_the_ones_asked_for(wall, tmp_path, name):
    spec = MATERIALS[name]
    for code in spec["colors"]:
        level, spread = spec["rough"]
        maps = build(wall, tmp_path, name, color=rgb(code), roughness=level)
        light, asked = lightness(maps["basecolor"]), float(lightness(rgb(code)))
        assert abs(light.mean() - asked) < spec["tone"][0], (code, light.mean(), asked)
        assert np.abs(np.percentile(light, (2, 98)) - asked).max() < spec["tone"][1], (code, np.percentile(light, (2, 98)))
        assert np.abs(np.percentile(maps["roughness"], (2, 98)) - level).max() < spread, np.percentile(maps["roughness"], (2, 98))


@pytest.mark.parametrize("name", MATERIALS)
def test_detail_is_what_the_original_has(wall, tmp_path, name):
    spec = MATERIALS[name]
    row = vtd_spectrum.row_of(spec["row"], None)
    row = row.get("whole", row)  # a material that draws a pattern is measured with it
    maps = build(wall, tmp_path, name, color=rgb(spec["colors"][1]), roughness=spec["rough"][0])
    planes = {"color": lightness(maps["basecolor"]), "roughness": maps["roughness"] * 100.0, "normal": maps["normal"][..., 0] * 100.0}
    for channel, image in planes.items():
        # "scale": the clean board is flat; half of the relief of the old box is its folds and dents
        want = np.array(row[channel])[SHIFT:] * spec.get("scale", {}).get(channel, 1.0)
        got = octaves(image, 5)
        for k in range(1, 4):  # the first octave of a small map is cut short, the last ones have few patches
            limit = 3.0 if k + SHIFT in spec.get("loose", {}).get(channel, ()) else 2.0
            if want[k] >= 0.04 and k + SHIFT < spec.get("until", {}).get(channel, 99):
                assert want[k] / 2.0 <= got[k] <= want[k] * 2.0, (channel, k + SHIFT, got.round(2), want)


def test_the_warm_patches_of_kraft_are_not_darker(wall, tmp_path):
    """Darker and more orange at once reads as rust on a cardboard box: "tone" turns the hue and leaves the lightness."""
    plain, toned = (build(wall, tmp_path / str(tone), "cardboard", tone=tone)["basecolor"] for tone in (0.0, 1.0))
    lift = lightness(toned) - lightness(plain)
    warmth = (toned[..., 0] - toned[..., 2]) - (plain[..., 0] - plain[..., 2])
    assert np.percentile(warmth, 95) - np.percentile(warmth, 5) > 0.03, "warmer here, yellower there"
    assert np.abs(lift).max() < 1.5, "L*"
