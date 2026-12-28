"""What grew along a limb (rule 71): the limb laid out straight, bark in plates, marks that bend with it, the material tree_bark, check 49.
The body is a branch 0.1 m thick bent into a quarter of a circle 0.8 m across: u runs along it, v round it."""
import json
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import vtd_check  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402
import vtd_limb  # noqa: E402
import vtd_recipe  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_spectrum  # noqa: E402

N, BEND, HALF = 512, 0.8, 0.05
V, U = (np.mgrid[0:N, 0:N] + 0.5) / N
TURN, ROUND = U * np.pi / 2, V * 2 * np.pi
OUT = np.stack([np.cos(TURN), np.sin(TURN), 0 * TURN], 2)
NORMALS = np.cos(ROUND)[..., None] * OUT + np.sin(ROUND)[..., None] * np.array([0.0, 0.0, 1.0])
PLACES = BEND * OUT + HALF * NORMALS
WAY = np.stack([-np.sin(TURN), np.cos(TURN), 0 * TURN], 2)
LOW, EXTENT = PLACES.min((0, 1)), np.ptp(PLACES, axis=(0, 1))
FLAT = np.ones((N, N), bool)
LONG = BEND * np.pi / 2


@pytest.fixture(scope="module")
def laid():
    out = vtd_limb.straighten(PLACES[FLAT], NORMALS[FLAT])
    return {name: value.reshape(N, N, 3) if name != "radius" else value for name, value in out.items()}


# ---------------------------------------------------------------- the limb
def test_the_limb_is_read_from_its_form(laid):
    assert laid["radius"] == pytest.approx(HALF * 2 / 3, rel=0.1), "this one has no ends"
    middle = np.abs((laid["way"] * WAY).sum(2))[:, 40:-40]
    assert np.percentile(middle, 1) > 0.97, "along the bend, not along an axis"
    along = laid["places"][..., 0]
    assert abs(np.ptp(along.mean(0)) - LONG) < 0.06 * LONG, "as long as its middle line"
    ways = np.sign(along[:, -1].mean() - along[:, 0].mean())
    assert (ways * np.diff(along[:, 40:-40:16].mean(0)) > 0).all()


def test_its_round_is_as_long_as_it_was(laid):
    """Marks must be no wider than asked: the middle of the places near one is drawn to its own side of the limb."""
    cut = laid["places"][:, N // 2, 1:]
    steps = np.linalg.norm(np.diff(cut, axis=0), axis=1)
    assert steps.sum() == pytest.approx(2 * np.pi * HALF, rel=0.12)
    assert steps.max() < 2.0 * np.median(steps), "no jump"
    assert np.linalg.norm(cut[0] - cut[-1]) < 3 * np.median(steps), "and it closes"


def test_a_flat_sheet_is_a_piece_of_a_thick_trunk():
    x, y = np.meshgrid(np.linspace(0, 0.6, 80), np.linspace(0, 0.2, 40))
    places = np.stack([x.ravel(), 0 * x.ravel(), y.ravel()], 1)
    out = vtd_limb.straighten(places, np.broadcast_to((0.0, 1.0, 0.0), places.shape))
    assert np.isfinite(out["places"]).all() and abs(out["way"][0]) @ (1, 0, 0) == pytest.approx(1)
    assert np.ptp(out["places"][:, 0]) == pytest.approx(0.6) and np.ptp(out["places"][:, 1:], axis=0).max() == pytest.approx(0.2)


def across(image, sel=np.s_[8:-8, 60:-60]):
    """Share of the change of an image that goes round the limb."""
    dv, du = np.gradient(image)
    dv, du = dv / (2 * np.pi * HALF / N), du / (LONG / N)
    return float((dv[sel] ** 2).sum() / (dv[sel] ** 2 + du[sel] ** 2).sum())


# ---------------------------------------------------------------- bark
def bark(laid, **params):
    return vtd_grunge.generate("bark", laid["places"], FLAT, {"size": 0.03, "seed": 3, "direction": "grain",
                               "grain": np.broadcast_to(np.array([1.0, 0, 0], np.float32), PLACES.shape), **params}, normals=laid["normals"])


def test_bark_is_long_plates_with_cracks_between(laid):
    crack, plate = bark(laid, width=0.004), bark(laid, output="plate")
    assert 0.03 < (crack > 0.5).mean() < 0.3
    assert across(crack) > 0.7, "more cracks along than across"
    assert len(np.unique(np.round(plate[:, N // 2], 4))) >= 6, "several plates round the limb"
    inside = crack < 0.02
    assert np.abs(np.diff(plate, axis=0))[inside[1:] & inside[:-1]].mean() < 0.01, "a plate has one tone"
    seam = np.abs(crack[0] - crack[-1]).mean()
    assert seam < 3 * np.abs(np.diff(crack, axis=0)).mean() + 0.02, "no seam round the limb"


def test_joined_plates_have_fewer_cracks(laid):
    assert (bark(laid, joined=0.9) > 0.5).mean() < 0.6 * (bark(laid, joined=0.0) > 0.5).mean()


# ---------------------------------------------------------------- the material
@pytest.fixture(scope="module")
def branch(tmp_path_factory):
    folder = tmp_path_factory.mktemp("branch")
    vtd_image.write_png16(folder / "position.png", ((PLACES - LOW) / EXTENT).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", (NORMALS * 0.5 + 0.5).astype(np.float32))
    for name, value in (("curvature", 128), ("curvature_wide", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    Image.fromarray(np.full((N, N, 3), (1, 0, 0), np.uint8)).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": EXTENT.tolist(), "meters_per_px": LONG / N, "bake_size": N}))
    return folder


def build(branch, work, brief):
    maps = work / "maps"
    maps.mkdir()
    for file in branch.iterdir():
        (maps / file.name).write_bytes(file.read_bytes())
    (work / "brief.json").write_text(json.dumps({"seed": 5, "size": N, **brief}))
    for script, args in (("vtd_prop.py", ("build", work / "brief.json", maps, "--out", work / "recipe.json")),
                         ("layer_composite.py", (work / "recipe.json", "--out", work / "out", "--save-masks"))):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-2000:]
        assert "WARNING" not in done.stderr + done.stdout
    color = np.asarray(Image.open(work / "out/basecolor.png").convert("RGB"), np.float32) / 255.0
    return {"lab": vtd_spectrum.to_lab(color), "rough": vtd_reference.gray(vtd_reference.read_image(work / "out/roughness.png", N)),
            "recipe": json.loads((work / "recipe.json").read_text()), "maps": maps}


def part(**params):
    return {"parts": [{"name": "limb", "material": "tree_bark", "params": params}]}


@pytest.fixture(scope="module")
def trunk(branch, tmp_path_factory):
    return build(branch, tmp_path_factory.mktemp("trunk"), {"object": "dead tree trunk", "condition": "worn"})


@pytest.fixture(scope="module")
def alive(branch, tmp_path_factory):
    return build(branch, tmp_path_factory.mktemp("alive"), {"object": "limb", **part(bare=0, pale=0, crust=0, moss=0, lichen=0)})


@pytest.fixture(scope="module")
def bare(branch, tmp_path_factory):
    return build(branch, tmp_path_factory.mktemp("bare"), {"object": "limb", **part(bare=1, pale=0, crust=0, moss=0, lichen=0)})


def test_one_sentence_gives_bark(trunk):
    assert trunk["recipe"]["layers"][0]["material"] == "tree_bark"


def test_marks_bend_with_the_limb(trunk, bare):
    assert across(trunk["lab"][..., 0]) > 0.6 and across(bare["lab"][..., 0]) > 0.75


def test_the_wood_under_the_bark_is_paler_and_more_colored(alive, bare):
    skin, wood = (np.median(m["lab"], axis=(0, 1)) for m in (alive, bare))
    assert wood[0] > skin[0] + 5 and wood[1] > skin[1] + 2, (skin, wood)


def test_the_bark_goes_as_the_share_says(alive, bare, trunk):
    skin, wood = (np.median(m["lab"], axis=(0, 1)) for m in (alive, bare))
    torn = np.linalg.norm(trunk["lab"] - wood, axis=2) < np.linalg.norm(trunk["lab"] - skin, axis=2)
    assert 0.15 < torn.mean() < 0.6


# ---------------------------------------------------------------- the source and check 49
def test_the_recipe_knows_the_source():
    assert "limb" in vtd_recipe.SOURCES and "output" in vtd_recipe.SOURCES["limb"]


def check(maps, mine, orig, material="tree_bark"):
    parts = [{"name": "limb", "material": material}]
    job = types.SimpleNamespace(rep=vtd_check.Report(), maps=maps, covered=FLAT, parts=parts,
                                judged=lambda words, area, least: [("limb", FLAT)],
                                map=lambda name, channel: vtd_reference.read_image(maps / f"{name}.png", N),
                                lightness=lambda side: mine if side == "o" else orig)
    vtd_check.marks_follow_the_limb(job)
    return [row["status"] for row in job.rep.rows]


def test_check_49(trunk):
    light, maps = trunk["lab"][..., 0], trunk["maps"]
    rng = np.random.default_rng(1)
    ways = rng.normal(size=(60, 3))
    waves = PLACES.reshape(-1, 3) @ (ways / np.linalg.norm(ways, axis=1, keepdims=True) * 2 * np.pi / 0.02).T
    even = (40 + 2 * np.cos(waves + rng.uniform(0, 6.3, 60)).sum(1)).reshape(N, N).astype(np.float32)  # marks 1 cm wide, any way round
    assert check(maps, light, light) == ["ok"]
    assert check(maps, even, light) == ["FAIL"], "noise that knows nothing of the limb"
    assert check(maps, light, even) == ["skip"], "an original without a direction"
    assert check(maps, light, light, "steel_bare") == [], "metal has no fibers"
