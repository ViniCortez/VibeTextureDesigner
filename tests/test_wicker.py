"""Woven strips (rule 69): every piece its own tone, streaks along it, dark gaps, the pieces of an original normal, a rim wound with cane,
check 47. The body is a flat wall 0.2 m wide."""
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

import layer_composite  # noqa: E402
import vtd_brief  # noqa: E402
import vtd_check  # noqa: E402
import vtd_form  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402
import vtd_pieces  # noqa: E402
import vtd_prop  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_spectrum  # noqa: E402

N, METERS, STRIP = 512, 0.2, 0.012
EVERY = np.ones((N, N), bool)
ROWS, U = (np.mgrid[0:N, 0:N] + 0.5) / N
WALL = np.stack([U * METERS, (1 - ROWS) * METERS, 0 * U], 2).astype(np.float32)


def strips(output, **more):
    return np.asarray(vtd_grunge.strips(WALL, EVERY, np.random.default_rng(4), size=STRIP, output=output, **more))


@pytest.fixture(scope="module")
def body(tmp_path_factory):
    folder = tmp_path_factory.mktemp("body")
    vtd_image.write_png16(folder / "position.png", np.stack([U, 1.0 - ROWS, 0.5 + 0.0 * U], axis=2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", np.full((N, N, 3), (0.5, 0.5, 1.0), np.float32))
    for name, value in (("curvature", 128), ("curvature_wide", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    island = np.zeros((N, N, 3), np.uint8)
    island[..., 0] = 1
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [METERS] * 3, "meters_per_px": METERS / N, "bake_size": N}))
    return folder


def build(body, work, **part):
    maps = work / "maps"
    maps.mkdir()
    for file in body.iterdir():
        (maps / file.name).write_bytes(file.read_bytes())
    (work / "brief.json").write_text(json.dumps({"object": "basket", "seed": 7, "size": N, "condition": "used", "wear": {"dust": 0},
                                                 "parts": [{"name": "body", **part}]}))
    for script, args in (("vtd_prop.py", ("build", work / "brief.json", maps, "--out", work / "recipe.json")),
                         ("layer_composite.py", (work / "recipe.json", "--out", work / "out"))):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-2000:]
    color = np.asarray(Image.open(work / "out/basecolor.png").convert("RGB"), np.float32) / 255.0
    return {"lab": vtd_spectrum.to_lab(color), "rough": vtd_reference.gray(vtd_reference.read_image(work / "out/roughness.png", N)),
            "normal": vtd_reference.read_image(work / "out/normal.png", N)[..., :3] * 2 - 1}


@pytest.fixture(scope="module")
def basket(body, tmp_path_factory):
    return build(body, tmp_path_factory.mktemp("basket"), material="wicker", params={"strip": STRIP})


def normal_of(height, depth=0.0012):
    slope = [np.gradient(height * depth, METERS / N, axis=a) for a in (1, 0)]
    n = np.stack([-slope[0], slope[1], np.ones_like(height)], 2)
    return n / np.linalg.norm(n, axis=2, keepdims=True)


# ---------------------------------------------------------------- the strips
def test_a_piece_has_one_tone_and_its_neighbor_another():
    piece, gaps = strips("piece"), strips("gaps")
    solid = gaps < 0.05
    step = np.abs(np.diff(piece, axis=1))[solid[:, 1:] & solid[:, :-1]]
    assert (step < 1e-4).mean() > 0.93, "flat inside a piece"
    assert piece[solid].std() > 0.2


def test_streaks_run_along_whatever_lies_on_top():
    fiber, up = strips("fiber"), strips("upright")
    across, down = np.abs(np.diff(fiber, axis=1))[:-1], np.abs(np.diff(fiber, axis=0))[:, :-1]
    upright, level = up[:-1, :-1] > 0.99, up[:-1, :-1] < 0.01
    assert across[upright].mean() > 2.5 * down[upright].mean()
    assert down[level].mean() > 2.5 * across[level].mean()


def test_strips_dive_into_dark_gaps(basket):
    assert strips("relief")[strips("gaps") > 0.9].mean() < 0.4
    turn = vtd_pieces.bend(basket["normal"])
    groove = turn > np.percentile(turn, 95)
    light = basket["lab"][..., 0]
    assert light[groove].mean() < light.mean() - 4
    assert basket["rough"][groove].mean() > basket["rough"].mean() + 0.03


def test_pale_pieces_are_the_smooth_ones(basket):
    assert np.corrcoef(basket["lab"][..., 0].ravel(), basket["rough"].ravel())[0, 1] < -0.7


def test_the_tones_reach_the_color(basket, body, tmp_path):
    """A detail only reaches the channels its layer changes: written without them, the pieces were all one tone."""
    even = build(body, tmp_path, material="wicker", params={"strip": STRIP, "pieces": 0, "specks": 0, "streaks": 0})
    solid = strips("gaps") < 0.05
    assert basket["lab"][..., 0][solid].std() > even["lab"][..., 0][solid].std() + 3
    fine = [np.abs(np.diff(b["lab"][..., 0], axis=1))[solid[:, 1:]].mean() for b in (basket, even)]
    assert fine[0] > 1.15 * fine[1], "and the streaks"


def test_unknown_words_stop_it():
    for wrong in ({"pattern": "knit"}, {"output": "holes"}):
        with pytest.raises(SystemExit, match="unknown"):
            vtd_grunge.strips(WALL, EVERY, np.random.default_rng(0), **wrong)


@pytest.mark.parametrize("text", ["old wicker basket", "woven bamboo tray", "cesto de vime", "rattan chair"])
def test_a_sentence_finds_it(text):
    assert vtd_brief.complete({"object": text})[0]["parts"][0]["material"] == "wicker"


def test_a_share_of_pieces():
    field = np.linspace(0, 1, 1000, dtype=np.float32)[None]
    for share in (0.0, 0.1, 0.5):
        for key in ("upper", "lower"):
            low, high = layer_composite.share_levels({key: share})
            kept = np.clip((field - low) / (high - low), 0, 1)
            assert kept.mean() == pytest.approx(share, abs=0.012)
            assert share == 0 or (kept[0, -1] if key == "upper" else kept[0, 0]) == pytest.approx(1)


# ---------------------------------------------------------------- the pieces of an original
def test_pieces_are_read_from_a_normal():
    normal, tone = normal_of(strips("relief", fray=0, uneven=0.2)), strips("piece", fray=0, uneven=0.2)
    found = vtd_pieces.read(normal, EVERY.astype(np.int32), STRIP / METERS * N, lightness=60 + 20 * tone)
    solid = strips("gaps", fray=0, uneven=0.2) < 0.05
    assert np.corrcoef(found["tone"][solid], tone[solid])[0, 1] > 0.85
    count, true = found["pieces"].max(), (METERS / STRIP) ** 2 / 2
    assert 0.6 * true < count < 1.6 * true
    up = strips("upright", fray=0, uneven=0.2)
    across, down = np.abs(np.diff(found["streaks"], axis=1))[:-1], np.abs(np.diff(found["streaks"], axis=0))[:, :-1]
    inside = solid[:-1, :-1]
    assert across[inside & (up[:-1, :-1] > 0.99)].mean() > 1.5 * down[inside & (up[:-1, :-1] > 0.99)].mean()
    assert found["gaps"][strips("gaps", fray=0, uneven=0.2) > 0.9].mean() > 3 * found["gaps"][solid].mean()


def test_pieces_on_a_flat_map():
    flat = np.zeros((64, 64, 3), np.float32)
    flat[..., 2] = 1
    found = vtd_pieces.read(flat, np.ones((64, 64), np.int32), 12.0)
    assert all(np.isfinite(v).all() for v in found.values()) and found["gaps"].max() == 0


def test_the_command_writes_the_masks(body, tmp_path):
    vtd_image.write_png16(tmp_path / "n.png", (normal_of(strips("relief")) * 0.5 + 0.5).astype(np.float32))
    done = subprocess.run([sys.executable, str(ROOT / "tools/vtd_reference.py"), "pieces", str(tmp_path / "n.png"), str(body), "--width", str(STRIP),
                           "--out", str(tmp_path / "p")], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-1500:]
    assert {f.name for f in (tmp_path / "p").iterdir()} == {"tone.png", "specks.png", "gaps.png", "streaks.png"}


# ---------------------------------------------------------------- the bound rim
def ring(count=60):
    a = np.linspace(0, 2 * np.pi, count)
    return np.stack([np.cos(a), 0 * a, np.sin(a)], 1) * 0.1


def test_a_strip_wound_round_a_ring_closes():
    points, half = ring(), np.full(60, 0.01)
    a = np.linspace(-0.02, 0.02, 9)
    places = np.stack([0.105 * np.cos(a), 0 * a + 0.002, 0.105 * np.sin(a)], 1).astype(np.float32)
    short, across, own, run = vtd_form.wound(places, points, half, 0.01, 0.4, 1, 0.0, 0)
    assert (short < 0).all()
    assert np.abs(np.diff(across)).max() < 1.5, "no jump where the ring begins"


def test_the_rim_is_a_part_with_its_turns(body, tmp_path):
    line = [[0.0, 0.8, 0.5], [1.0, 0.8, 0.5]]
    assert vtd_prop.part_mask({"line": {"points": line, "width_m": 0.02}}, body, N, {}).mean() == pytest.approx(0.1, abs=0.01)
    out = build(body, tmp_path, material="cane_bound", params={"lines": [line], "every": 0.012, "relief": 1})
    row = out["lab"][int(0.2 * N) - 3:int(0.2 * N) + 3, :, 0].mean(0)
    power = np.abs(np.fft.rfft(row - row.mean()))
    assert abs(int(power[5:60].argmax()) + 5 - METERS / 0.012) < 2.5, "a turn every 12 mm"
    assert np.percentile(row, 95) - np.percentile(row, 5) > 12


# ---------------------------------------------------------------- check 47
def test_check_47(basket, body, tmp_path):
    sharp, steps = vtd_check.piecewise(basket["lab"][..., 0], basket["normal"], EVERY, 1)
    assert sharp > 0.1 and steps > 1.2
    wood = build(body, tmp_path, material="wood_aged", color="#b4824d")
    assert vtd_check.piecewise(wood["lab"][..., 0], wood["normal"], EVERY, 1)[0] < 0.05, "no grooves"
    assert vtd_check.piecewise(wood["lab"][..., 0], basket["normal"], EVERY, 1)[1] < 1.1, "wood drawn over the pieces"


def test_check_47_leaves_cloth_out(tmp_path):
    """Webbing has grooves as sharp as a basket's, but its threads are finer than a tone."""
    job = types.SimpleNamespace(rep=vtd_check.Report(), covered=EVERY, px=lambda n: 1, judged=lambda *_: [("straps", EVERY)], kind=lambda name: "fabric")
    vtd_check.tone_steps_at_grooves(job)
    assert [row["status"] for row in job.rep.rows] == ["skip"] and "cloth" in job.rep.rows[0]["why"]


def test_every_check_is_printed():
    """A topic the report does not know is counted as failed and never shown."""
    assert {topic for _, topic, *_ in vtd_check.CHECKS} <= set(vtd_check.TOPICS)
