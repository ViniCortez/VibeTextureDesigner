"""Stone after decades outdoors (rule 67): grains, growth that stops at a grain, the material, clean-normal --wider, check 45.
The body is a bulging wall 0.4 m wide: its top looks up at the sky, its foot looks down."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import layer_composite as lc  # noqa: E402
import vtd_brief  # noqa: E402
import vtd_check  # noqa: E402
import vtd_image  # noqa: E402
import vtd_morph  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_spectrum  # noqa: E402

N, METERS = 512, 0.4
TEXEL = METERS / N
UP = np.sin(np.linspace(1.4, -1.4, N, dtype=np.float32))[:, None] * np.ones((1, N), np.float32)


@pytest.fixture(scope="module")
def body(tmp_path_factory):
    folder = tmp_path_factory.mktemp("body")
    rows, u = (np.mgrid[0:N, 0:N] + 0.5) / N
    out = np.sqrt(1 - UP ** 2)
    vtd_image.write_png16(folder / "position.png", np.stack([u, 1.0 - rows, 0.5 + 0.0 * u], axis=2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", (np.stack([0 * UP, UP, out], axis=2) * 0.5 + 0.5).astype(np.float32))
    for name, value in (("curvature", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    island = np.zeros((N, N, 3), np.uint8)
    island[..., 0] = 1
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [METERS, METERS, METERS], "meters_per_px": TEXEL, "bake_size": N}))
    return folder


@pytest.fixture(scope="module")
def ctx(body, tmp_path_factory):
    work = tmp_path_factory.mktemp("work")
    return lc.build_context({"size": N, "maps": str(body), "layers": [{"name": "x", "fill": {"roughness": 0.5}}]}, work, work, N)[0]


# ---------------------------------------------------------------- grains
def grains(ctx, output, **more):
    return ctx.evaluate({"source": "grunge", "name": "grains", "size": 0.006, "seed": 5, "output": output, **more})


def test_a_grain_has_one_tone_and_stands_over_its_gaps(ctx):
    relief, tone, gaps = (grains(ctx, k) for k in ("relief", "tone", "gaps"))
    assert relief[gaps > 0.9].max() < 0.1 < 0.3 < relief[gaps < 0.1].mean()
    assert tone[gaps > 0.9].mean() < 0.5 * tone[gaps < 0.1].mean(), "dark between the grains"
    assert tone[gaps < 0.1].std() > 0.15, "each its own"
    assert 0.03 < (gaps > 0.5).mean() < 0.5


def test_grains_that_fell_out_leave_holes(ctx):
    assert (grains(ctx, "gaps", lost=0.6, small=0) > 0.5).mean() > 1.5 * (grains(ctx, "gaps", lost=0, small=0) > 0.5).mean()


def test_an_unknown_output_is_refused(ctx):
    with pytest.raises(SystemExit, match="gaps"):
        grains(ctx, "color")


def test_growth_takes_the_dark_grains_first(ctx):
    cloud = {"source": "dissolve", "shape": "spray", "share": 0.4, "size_m": 0.1, "seed": 3, "soft": 1.5}
    grown = ctx.evaluate({**cloud, "drivers": [{"weight": -2.4, "mask": {"source": "grunge", "name": "grains", "size": 0.006, "seed": 5, "output": "tone"}}]})
    tone = grains(ctx, "tone")
    step = lambda m: np.abs(np.diff(m, axis=1)).mean()  # noqa: E731
    assert abs((grown > 0.5).mean() - 0.4) < 0.05
    assert np.corrcoef(grown.ravel(), tone.ravel())[0, 1] < -0.25
    assert step(vtd_morph.gaussian_filter(grown, 1.0)) > 1.3 * step(vtd_morph.gaussian_filter(ctx.evaluate(cloud), 1.0)), "its border runs along grains"


# ---------------------------------------------------------------- the material
def build(body, work, **brief):
    maps = work / "maps"
    maps.mkdir()
    for file in body.iterdir():
        (maps / file.name).write_bytes(file.read_bytes())
    brief = {"object": "old stone trough", "seed": 7, "size": N, **brief}
    (work / "brief.json").write_text(json.dumps(brief))
    for script, args in (("vtd_prop.py", ("build", work / "brief.json", maps, "--out", work / "recipe.json")),
                         ("layer_composite.py", (work / "recipe.json", "--out", work / "out"))):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-2000:]
    color = np.asarray(Image.open(work / "out/basecolor.png").convert("RGB"), np.float32) / 255.0
    return vtd_spectrum.to_lab(color), vtd_reference.gray(vtd_reference.read_image(work / "out/roughness.png", N))


def stone(body, work, condition="worn", **params):
    return build(body, work, condition=condition, parts=[{"name": "body", "material": "stone_weathered", "params": params}])


@pytest.fixture(scope="module")
def old(body, tmp_path_factory):
    return stone(body, tmp_path_factory.mktemp("old"))


def test_the_sky_sets_the_tone(old):
    lightness = old[0][..., 0].mean(1)
    assert lightness[:N // 6].mean() - lightness[-N // 6:].mean() > 12


def test_nothing_shines(old):
    assert np.percentile(old[1], 2) > 0.75


def test_algae_are_green_and_no_dirt(old):
    lab = old[0]
    slow = np.stack([vtd_morph.gaussian_filter(lab[..., k], 6.0) for k in range(3)], axis=2)
    green = slow[..., 1] < np.quantile(slow[..., 1], 0.15)
    bare = slow[..., 1] > np.quantile(slow[..., 1], 0.6)
    assert slow[green][:, 1].mean() < slow[bare][:, 1].mean() - 2.5
    level = lambda m: np.median((lab[..., 0] - lab[..., 0].mean(1, keepdims=True))[m])  # noqa: E731
    assert level(green) - level(bare) > -8, "against what lies at its height"


def test_algae_keep_to_a_mask(body, tmp_path):
    side = np.zeros((N, N), np.uint8)
    side[:, :N // 2] = 255
    Image.fromarray(side).save(tmp_path / "side.png")
    lab, _ = stone(body, tmp_path, algae_where={"source": "side.png"}, follow=4, crust=0)
    assert lab[:, 20:N // 2 - 20, 1].mean() < lab[:, N // 2 + 20:-20, 1].mean() - 2


def test_a_clean_one_has_no_growth(body, tmp_path, old):
    lab, _ = stone(body, tmp_path, condition="clean")
    drift = lambda x: vtd_check.weathering(x, UP, np.ones((N, N), bool), 12)[1]  # noqa: E731
    assert drift(lab) < 0.6 * drift(old[0])
    calm = vtd_brief.library("conditions")["calm"]["stone_weathered"]
    for key, row in calm.items():
        values = [row[c] for c in ("clean", "light", "used", "worn", "heavy")]
        assert values == sorted(values) and values[0] == 0, key


@pytest.mark.parametrize("text", ["old stone fountain", "mossy stone trough", "vaso de pedra velha com limo", "weathered concrete bollard"])
def test_a_sentence_finds_it(text):
    assert vtd_brief.complete({"object": text})[0]["parts"][0]["material"] == "stone_weathered"


@pytest.mark.parametrize("text, material", [("concrete barrier", "concrete"), ("old marble bust", "marble")])
def test_other_stone_stays_what_it_is(text, material):
    assert vtd_brief.complete({"object": text})[0]["parts"][0]["material"] == material


# ---------------------------------------------------------------- check 45
def test_weathering_tells_old_stone_from_grey_stone(old):
    every, grey = np.ones((N, N), bool), old[0].copy()
    grey[..., 0] = 60 + 0.2 * (grey[..., 0] - 60)
    grey[..., 1:] = grey[..., 1:].mean((0, 1))
    tone, hue = vtd_check.weathering(old[0], UP, every, 6)
    assert tone > 10 and hue > 2
    flat = vtd_check.weathering(grey, UP, every, 6)
    assert flat[0] < 0.5 * tone and flat[1] < 0.1


# ---------------------------------------------------------------- clean-normal --wider
def test_wide_shapes_stay_and_grain_as_steep_goes(tmp_path):
    x = np.arange(N) * TEXEL
    rng = np.random.default_rng(1)
    form = 0.5 * np.sin(2 * np.pi * x / 0.1)[None, :] * np.ones((N, 1))
    grain = 0.5 * rng.standard_normal((N, N))
    normal = lambda s: np.stack([s, 0 * s, np.ones_like(s)], 2) / np.sqrt(1 + s * s)[..., None]  # noqa: E731
    vtd_image.write_png16(tmp_path / "normal.png", (normal(form + grain) * 0.5 + 0.5).astype(np.float32))
    done = subprocess.run([sys.executable, str(ROOT / "tools/vtd_reference.py"), "clean-normal", "normal.png", "clean.png", "--wider", "24"],
                          cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
    kept = vtd_reference.read_image(tmp_path / "clean.png", N)[..., 0] * 2 - 1
    wanted = normal(form)[..., 0]
    assert np.corrcoef(kept.ravel(), wanted.ravel())[0, 1] > 0.95
    assert 0.6 < kept.std() / wanted.std() < 1.1
