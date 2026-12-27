"""Tests of the hand-painted style (tools/vtd_paint.py, experimental) and of its being off unless asked for."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(ROOT / "tests"))

import synthetic_maps  # noqa: E402
import vtd_paint  # noqa: E402
import vtd_recipe  # noqa: E402

SIZE = 256
needs_numba = pytest.mark.skipif(not vtd_paint.vtd_fast.AVAILABLE, reason="the painted style needs numba")


@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    out = tmp_path_factory.mktemp("paint") / "maps"
    synthetic_maps.build(out, SIZE, (0.5, 0.5, 0.5), 0.01)
    synthetic_maps.add_islands(out)
    return out


def photo(seed=0, split=True) -> dict:
    """A noisy surface like a scan: red on the left of every image row, blue on the right."""
    rng = np.random.default_rng(seed)
    color = np.empty((SIZE, SIZE, 3), np.float32)
    color[:] = (0.60, 0.22, 0.16)
    if split:
        color[:, ::] = np.where((np.arange(SIZE) // 21 % 2 == 0)[None, :, None], (0.60, 0.22, 0.16), (0.16, 0.24, 0.55))
    color += rng.normal(0, 0.05, (SIZE, SIZE, 1))
    normal = np.zeros((SIZE, SIZE, 3), np.float32)
    normal[..., 2] = 1
    return {"basecolor": np.clip(color, 0, 1).astype(np.float32), "roughness": np.full((SIZE, SIZE), 0.5, np.float32),
            "metallic": np.zeros((SIZE, SIZE), np.float32), "normal": normal, "height": np.full((SIZE, SIZE), 0.5, np.float32)}


@pytest.fixture(scope="module")
def painted(maps):
    return vtd_paint.paint(photo(), maps, vtd_paint.load_style("painted"))


# ---------------------------------------------------------------- off by default
def test_a_recipe_without_a_style_never_reaches_the_painter(maps, tmp_path):
    """Realistic is the default: the painter is not even loaded, and the maps are the same with "style": null."""
    layers = [{"name": "paint", "fill": {"basecolor": "#7a2a1c", "roughness": 0.5}}]
    outs = []
    for name, extra in (("none", {}), ("null", {"style": None})):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps({"size": SIZE, "maps": str(maps), "layers": layers, **extra}))
        code = ("import sys, runpy; sys.argv = sys.argv[1:]; sys.path.insert(0, 'tools')\n"
                "runpy.run_path(sys.argv[0], run_name='__main__')\nassert 'vtd_paint' not in sys.modules")
        subprocess.run([sys.executable, "-c", code, str(TOOLS / "layer_composite.py"), str(path), "--out", str(tmp_path / name)],
                       check=True, capture_output=True, cwd=ROOT)
        outs.append({f.name: f.read_bytes() for f in (tmp_path / name).glob("*.png")})
    assert outs[0] and outs[0] == outs[1]


def test_a_brief_hands_its_style_to_the_recipe_and_nothing_else_changes(maps, tmp_path):
    recipes = []
    for name, extra in (("plain", {}), ("painted", {"style": "painted"})):
        (tmp_path / f"{name}.json").write_text(json.dumps({"object": "used red steel box", "size": SIZE, **extra}))
        subprocess.run([sys.executable, str(TOOLS / "vtd_prop.py"), "build", str(tmp_path / f"{name}.json"), str(maps), "--out",
                        str(tmp_path / f"{name}_recipe.json")], check=True, capture_output=True)
        recipes.append(json.loads((tmp_path / f"{name}_recipe.json").read_text()))
    assert "style" not in recipes[0]
    assert recipes[1].pop("style") == "painted"
    assert recipes[0] == recipes[1]


def test_the_realistic_checks_refuse_a_painted_recipe(maps, tmp_path):
    path = tmp_path / "recipe.json"
    path.write_text(json.dumps({"size": SIZE, "maps": str(maps), "look": 2, "style": "painted", "layers": [{"name": "a", "fill": {"basecolor": "#884422"}}]}))
    done = subprocess.run([sys.executable, str(TOOLS / "vtd_check.py"), str(path), str(tmp_path)], capture_output=True, text=True)
    assert done.returncode != 0 and "measure realism" in done.stderr


# ---------------------------------------------------------------- styles
def test_every_style_is_marked_experimental_and_has_every_key():
    keys = set(json.loads((vtd_paint.STYLES / "painted.json").read_text()))
    for path in vtd_paint.STYLES.glob("*.json"):
        style = json.loads(path.read_text())
        assert style["name"] == path.stem and style["status"] == "experimental" and set(style) == keys
        assert keys - {"about", "status"} == set(vtd_recipe.PLACES["style"])


def test_a_misspelt_style_or_key_is_named():
    layers = [{"name": "a", "fill": {"basecolor": "#884422"}}]
    assert not vtd_recipe.check({"layers": layers, "style": {"name": "painted", "stroke": 1.4, "edges": {"amount": 0.3}}})[0]
    assert "painted" in vtd_recipe.check({"layers": layers, "style": "paintd"})[0][0]
    assert "strokes" in vtd_recipe.check({"layers": layers, "style": {"strokes": 2}})[0][0]
    assert "amonut" in vtd_recipe.check({"layers": layers, "style": {"edges": {"amonut": 2}}})[0][0]


# ---------------------------------------------------------------- the painter
@needs_numba
def test_painted_maps_are_complete_and_the_same_every_time(maps, painted):
    again = vtd_paint.paint(photo(), maps, vtd_paint.load_style("painted"))
    for name, data in painted.items():
        assert np.isfinite(data).all() and np.array_equal(data, again[name]), name
    assert np.allclose(np.linalg.norm(painted["normal"], axis=2), 1, atol=0.05)
    assert painted["basecolor"].min() >= 0 and painted["basecolor"].max() <= 1
    other = vtd_paint.paint(photo(), maps, vtd_paint.load_style({"name": "painted", "seed": 5}))
    assert not np.array_equal(painted["basecolor"], other["basecolor"])


@needs_numba
def test_no_black_is_left_between_the_islands(maps, painted):
    """Mipmaps mix the empty space into the seams, so it holds the color of the nearest island."""
    off = ~vtd_paint.Surface(maps, SIZE).on
    assert off.any() and painted["basecolor"][off].max(axis=1).min() > 0.05
    assert painted["normal"][off][:, 2].min() > 0.2


@needs_numba
def test_noise_becomes_flat_strokes_with_crisp_borders(maps, painted):
    numbers = vtd_paint.judge(photo(), painted, maps)
    assert numbers["calm"][1] > numbers["calm"][0] + 0.15
    filtered = vtd_paint.judge(photo(), vtd_paint.paint(photo(), maps, vtd_paint.load_style("kuwahara")), maps)
    assert numbers["crisp"][1] > filtered["crisp"][1]
    assert numbers["moved"] < 15 and filtered["moved"] < 4


@needs_numba
def test_a_stroke_stays_in_its_color_area(maps, painted):
    """Red stripes stay red and blue ones blue: no brush smears one into the other."""
    surface = vtd_paint.Surface(maps, SIZE)
    red = np.broadcast_to((np.arange(SIZE) // 21 % 2 == 0)[None], (SIZE, SIZE))
    inner = np.broadcast_to((np.arange(SIZE) % 21 > 5) & (np.arange(SIZE) % 21 < 15), (SIZE, SIZE)) & surface.on
    balance = painted["basecolor"][..., 0] - painted["basecolor"][..., 2]
    assert (balance[inner & red] > 0.05).mean() > 0.97
    assert (balance[inner & ~red] < -0.05).mean() > 0.97


@needs_numba
def test_gloss_and_relief_come_from_the_strokes(maps):
    """Lighter strokes are glossier, and the normal map holds the brush; a flat input has neither."""
    out = vtd_paint.paint(photo(split=False), maps, vtd_paint.load_style("painted"))
    on = vtd_paint.Surface(maps, SIZE).on
    light = vtd_paint.to_oklab(out["basecolor"])[..., 0]
    assert np.corrcoef(light[on], out["roughness"][on])[0, 1] < -0.3
    assert np.abs(out["normal"][..., :2])[on].mean() > 0.005


@needs_numba
def test_a_stroke_crosses_a_uv_seam(tmp_path):
    """One flat plate cut into two islands that lie apart in the texture: the paint runs on over the cut."""
    maps = tmp_path / "maps"
    maps.mkdir()
    size, half = SIZE, SIZE // 2
    x, y = np.meshgrid((np.arange(size) + 0.5) / size, 1 - (np.arange(size) + 0.5) / size)
    place = np.stack([np.where(np.arange(size)[None] < half, x, 1.5 - x), y, np.zeros_like(x)], axis=2)  # the right half is mirrored
    normal = np.broadcast_to(np.array([0.5, 0.5, 0.0]), place.shape)
    island = np.zeros_like(place)
    island[..., 0] = np.where(np.arange(size)[None] < half, 1, 2) / 255
    synthetic_maps.write_png16(maps / "position.png", place)
    synthetic_maps.write_png16(maps / "world_space_normals.png", normal)
    synthetic_maps.write_png16(maps / "island.png", island)
    synthetic_maps.write_png16(maps / "coverage.png", np.ones_like(place))
    (maps / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [1, 1, 0.01], "meters_per_px": 1 / size}))
    out = vtd_paint.paint(photo(split=False), maps, vtd_paint.load_style("painted"))["basecolor"]
    at_cut = np.abs(out[:, half - 2] - out[:, -2]).mean()  # x = 0.5 from both sides
    apart = np.abs(out[:, half - 2] - np.roll(out[:, -2], size // 3, axis=0)).mean()
    assert at_cut < 0.45 * apart


@needs_numba
def test_kuwahara_keeps_edges_and_never_crosses_an_island():
    rng = np.random.default_rng(1)
    data = np.zeros((64, 64, 3), np.float32)
    data[:, 20:] = 0.6
    data[:, 40:] = 1.0
    noisy = data + rng.normal(0, 0.05, data.shape).astype(np.float32)
    ids = np.ones((64, 64), np.int32)
    ids[:, 40:] = 2
    ids[:4] = 0
    out = vtd_paint.kuwahara(noisy, ids, 5)
    assert np.abs(out - data)[6:-6, 6:16].mean() < 0.5 * np.abs(noisy - data)[6:-6, 6:16].mean()
    assert (out[8:-8, 22] - out[8:-8, 17]).mean() > 0.5  # still a step
    lone = noisy.copy()
    lone[:, 40:] = 0
    assert np.array_equal(vtd_paint.kuwahara(lone, ids, 5)[4:, :40], out[4:, :40])


@needs_numba
def test_the_command_line_paints_a_folder(maps, tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    Image.fromarray((photo()["basecolor"] * 255).astype(np.uint8)).save(folder / "basecolor.png")
    done = subprocess.run([sys.executable, str(TOOLS / "vtd_paint.py"), "paint", str(folder), str(maps), "--out", str(tmp_path / "out"),
                           "--set", "stroke=1.5", "--set", "edges.amount=0"], capture_output=True, text=True, check=True)
    report = json.loads(done.stdout)
    assert report["status"] == "experimental" and "edges:" not in done.stderr
    assert {p.name for p in (tmp_path / "out").glob("*.png")} == {"basecolor.png", "roughness.png", "metallic.png", "normal.png", "height.png", "orm.png"}
