"""Zinc sheet after years outdoors (rule 66): clouds that thin out into specks, the material, pressed beads, check 44. A wall 0.4 m wide."""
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
import vtd_border  # noqa: E402
import vtd_brief  # noqa: E402
import vtd_image  # noqa: E402
import vtd_morph  # noqa: E402
import vtd_prop  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_spectrum  # noqa: E402

N, METERS = 512, 0.4
TEXEL = METERS / N
ZINC, GRIME = np.float32([60.5, 0.0, -1.7]), np.float32([37.0, 1.4, 4.0])


@pytest.fixture(scope="module")
def wall(tmp_path_factory):
    folder = tmp_path_factory.mktemp("wall")
    rows, u = (np.mgrid[0:N, 0:N] + 0.5) / N
    vtd_image.write_png16(folder / "position.png", np.stack([u, 1.0 - rows, np.full((N, N), 0.5)], axis=2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", np.broadcast_to(np.float32([0.5, 0.5, 1.0]), (N, N, 3)).astype(np.float32))
    for name, value in (("curvature", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    island = np.zeros((N, N, 3), np.uint8)
    island[..., 0] = 1
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [METERS, METERS, 0.01], "meters_per_px": TEXEL, "bake_size": N}))
    return folder


@pytest.fixture(scope="module")
def ctx(wall, tmp_path_factory):
    work = tmp_path_factory.mktemp("work")
    return lc.build_context({"size": N, "maps": str(wall), "layers": [{"name": "x", "fill": {"roughness": 0.5}}]}, work, work, N)[0]


def cloud(ctx, share=0.3, **more):
    return ctx.evaluate({"source": "dissolve", "shape": "spray", "share": share, "size_m": 0.12, "seed": 3, "soft": 2.0, "specks_mm": 1.6, **more})


def painted(mask):
    return ZINC + (GRIME - ZINC) * mask[..., None]


@pytest.mark.parametrize("share", [0.15, 0.4, 0.7])
def test_half_of_a_cloud_is_its_share(ctx, share):
    assert abs((cloud(ctx, share) > 0.5).mean() - share) < 0.02


def test_a_cloud_has_two_sizes_and_nothing_between(ctx):
    """Its specks go, its slow part stays when it is blurred: little of it is left at 4 to 16 texels."""
    mask = cloud(ctx, soft=8.0)
    levels = [vtd_morph.gaussian_filter(mask, s) for s in (0.01, 1.5, 6.0)]
    fine, middle, slow = ((a - b).std() for a, b in ((levels[0], levels[1]), (levels[1], levels[2]), (levels[2], levels[2].mean())))
    assert fine > 1.5 * middle and slow > 1.5 * middle
    assert (cloud(ctx, soft=8.0, specks=0) - vtd_morph.gaussian_filter(cloud(ctx, soft=8.0, specks=0), 1.5)).std() < 0.3 * fine


def test_the_haze_tells_a_cloud_from_a_torn_and_a_blurred_one(ctx):
    every = np.ones((N, N), bool)
    spray = vtd_border.haze(painted(cloud(ctx)), every)
    torn = vtd_border.haze(painted(ctx.evaluate({"source": "dissolve", "share": 0.3, "size_m": 0.12, "seed": 3, "keep": 0.6, "uneven": 0})), every)
    blurred = vtd_border.haze(painted(cloud(ctx, specks=0)), every)
    assert spray[0] > 1.4 * torn[0], (spray, torn)
    assert spray[1] > 2.0 * blurred[1], (spray, blurred)
    assert vtd_border.haze(painted(np.zeros((N, N), np.float32)), every) is None, "one tone has no cloud"


def build(wall, work, **brief):
    maps = work / "maps"
    maps.mkdir()
    for file in wall.iterdir():
        (maps / file.name).write_bytes(file.read_bytes())
    brief = {"object": "old zinc tub", "seed": 7, "size": N, **brief}
    (work / "brief.json").write_text(json.dumps(brief))
    for script, args in (("vtd_prop.py", ("build", work / "brief.json", maps, "--out", work / "recipe.json")),
                         ("layer_composite.py", (work / "recipe.json", "--out", work / "out"))):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-2000:]
    gray = lambda k: vtd_reference.gray(vtd_reference.read_image(work / f"out/{k}.png", N))  # noqa: E731
    color = np.asarray(Image.open(work / "out/basecolor.png").convert("RGB"), np.float32) / 255.0
    return vtd_spectrum.to_lab(color), gray("roughness"), gray("metallic"), vtd_reference.read_image(work / "out/normal.png", N)[..., :3] * 2 - 1, maps


@pytest.fixture(scope="module")
def old(wall, tmp_path_factory):
    return build(wall, tmp_path_factory.mktemp("old"), condition="worn", parts=[{"name": "sheet", "material": "zinc_weathered"}])


@pytest.fixture(scope="module")
def beaded(wall, tmp_path_factory):
    return build(wall, tmp_path_factory.mktemp("beaded"), condition="worn", skip=["dents"], parts=[{"name": "sheet", "material": "zinc_weathered"}],
                 beads=[{"at": [0.7], "width_mm": 12, "height_mm": 1.5}])


def test_oxide_is_in_the_gloss_more_than_in_the_color(old):
    lab, rough, metal, _, _ = old
    zinc = metal > 0.6
    smooth, chalk = zinc & (rough < 0.4), zinc & (rough > 0.7)
    assert smooth.mean() > 0.1 and chalk.mean() > 0.1
    assert 2 < np.median(lab[chalk][:, 0]) - np.median(lab[smooth][:, 0]) < 10


def test_grime_lies_low_and_is_dull(old):
    lab, rough, metal, _, _ = old
    brown = lab[..., 0] < 46
    assert brown[-N // 8:].mean() > 0.35 > 0.12 > brown[:N // 2].mean()
    assert np.median(rough[brown]) > 0.95 and np.median(metal[brown]) < 0.25


def test_the_grime_thins_out(old):
    wide, specks = vtd_border.haze(old[0], np.ones((N, N), bool))
    assert wide > 0.35 and specks > 0.08


def test_a_clean_one_is_hardly_marked():
    calm = vtd_brief.library("conditions")["calm"]["zinc_weathered"]
    assert calm["grime"]["clean"] == calm["flakes"]["clean"] == 0
    for key, row in calm.items():
        values = [row[c] for c in ("clean", "light", "used", "worn", "heavy")]
        assert values == sorted(values), key


@pytest.mark.parametrize("text", ["weathered zinc bucket", "old galvanized watering can", "balde de zinco velho"])
def test_a_sentence_finds_it(text):
    assert vtd_brief.complete({"object": text})[0]["parts"][0]["material"] == "zinc_weathered"


def test_a_new_bucket_keeps_its_crystals():
    assert vtd_brief.complete({"object": "galvanized bucket"})[0]["parts"][0]["material"] == "steel_galvanized"


# ---------------------------------------------------------------- beads
def test_a_bead_rises_and_falls_at_its_height(beaded):
    slope = beaded[3][..., 1].mean(1)  # up in the picture is up on the wall
    middle, half = int(N * 0.3), round(0.006 / TEXEL)
    above, below = slope[middle - half:middle].mean(), slope[middle + 1:middle + half + 1].mean()
    assert above > 0.1 and below < -0.1 and abs(above + below) < 0.05
    assert np.abs(slope[middle + 3 * half:]).max() < 0.06, "nothing elsewhere"


def test_the_masks_find_a_bead(beaded):
    curve = vtd_reference.gray(vtd_reference.read_image(beaded[4] / "curvature.png", N)).mean(1)
    middle, half = int(N * 0.3), round(0.006 / TEXEL)
    assert curve[middle] > 0.8 and curve[middle - half - 1:middle - half + 2].min() < 0.42 and abs(curve[N // 2 + 40:] - 0.5).max() < 0.02
    brown = (beaded[0][..., 0] < 50).mean(1)
    assert brown[middle - 2:middle + 3].mean() > brown[middle + 3 * half:middle + 8 * half].mean() + 0.1, "grime lies on it"


def test_built_twice_a_bead_is_drawn_once(beaded):
    brief = {"beads": [{"at": 0.7, "width_mm": 12, "height_mm": 1.5}]}
    before = vtd_reference.read_image(beaded[4] / "curvature.png", N)
    assert len(vtd_prop.bead_layers(brief, beaded[4], N, {})) == 1
    assert np.array_equal(before, vtd_reference.read_image(beaded[4] / "curvature.png", N))


def test_an_unknown_word_in_a_bead_is_reported():
    brief = {"object": "x", "parts": [{"name": "a", "material": "zinc_weathered"}], "beads": [{"at": 0.5, "wide": 3}]}
    assert any("wide" in line for line in vtd_brief.check(brief)[1])
