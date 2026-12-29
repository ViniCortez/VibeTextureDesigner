"""Knitted cloth and the rubber it is dipped in (rule 73): the grunge `knit`, the net of `weave`, a part's `soak` and check 51."""
from __future__ import annotations

import json
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import vtd_check  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402
import vtd_prop  # noqa: E402
import vtd_reference  # noqa: E402

N, WIDE = 512, 0.12  # a piece of cloth of 12 cm
V, U = (np.mgrid[0:N, 0:N] + 0.5) / N
CLOTH = np.stack([U * WIDE, (1 - V) * WIDE, 0 * U], 2).astype(np.float32)
FLAT = np.ones((N, N), bool)
LOOP = 0.0024  # 10 texels


def draw(name="knit", places=CLOTH, valid=FLAT, labels=None, **params):
    return vtd_grunge.generate(name, places, valid, {"size": LOOP, "seed": 3, "wander": 0.0, **params}, normals=None, style="natural", labels=labels)


def waves(field):
    """The strongest wave of a square: (cycles down, cycles across) over the whole picture."""
    power = np.abs(np.fft.rfft2(field - field.mean())) ** 2
    down, across = np.unravel_index(power.argmax(), power.shape)
    return min(down, N - down), across


# ---------------------------------------------------------------- the grunge
def test_every_row_of_loops_is_counted():
    rows = WIDE / LOOP
    down, across = waves(draw(pattern="cord"))
    assert abs(down - rows) <= 1 and across == 0, "a cord on every row"
    down, across = waves(draw(pattern="purl", uneven=0))
    assert down == pytest.approx(rows, abs=1) or down == pytest.approx(2 * rows, abs=2)


def test_a_knit_has_holes_and_a_weave_has_not():
    for pattern, least, most in (("plain", 0.05, 0.45), ("purl", 0.05, 0.45), ("cord", 0.05, 0.45)):
        share = float((draw(pattern=pattern, output="gaps") > 0.5).mean())
        assert least < share < most, (pattern, share)
    relief, gaps = draw(pattern="purl"), draw(pattern="purl", output="gaps")
    assert relief[gaps > 0.6].mean() < relief[gaps < 0.1].mean() - 0.05, "the holes are deep"


def test_loops_differ():
    even, odd = (draw(pattern="purl", uneven=u, output="gaps") for u in (0.0, 0.9))
    assert odd.std() != pytest.approx(even.std(), abs=1e-3)
    tone = draw(pattern="purl", output="tone")
    assert abs(float(tone.mean()) - 0.5) < 0.05 and tone.std() > 0.05


def test_unknown_words_stop():
    for wrong in ({"pattern": "crochet"}, {"output": "holes"}):
        with pytest.raises(SystemExit):
            draw(**wrong)


def test_the_columns_follow_a_way_in_space_on_every_island():
    """Two pieces of one cloth, the second lies turned by a quarter in the UVs: "uv" turns its rows, a direction does not."""
    places, labels = CLOTH.copy(), np.where(U < 0.5, 1, 2)
    turned = np.stack([V * WIDE, U * WIDE, 0 * U], 2).astype(np.float32)
    places[U >= 0.5] = turned[U >= 0.5]
    steep = {}
    for way in ("uv", [0, 1, 0]):
        field = draw(places=places, labels=labels, pattern="cord", direction=way)
        down, across = np.gradient(field)
        steep[str(way)] = [(down[side] ** 2).sum() / (across[side] ** 2).sum() for side in (np.s_[20:-20, 20:N // 2 - 20], np.s_[20:-20, N // 2 + 20:-20])]
    assert steep["[0, 1, 0]"][0] > 1.5 and steep["[0, 1, 0]"][1] < 0.67, "rows across the arm on both"
    assert steep["uv"][0] > 1.5 and steep["uv"][1] > 1.5


def test_a_net_is_one_piece():
    net = draw("weave", pattern="plain", output="net", size=0.0024, uneven=0.2)
    on = net > 0.5
    assert 0.2 < on.mean() < 0.7
    assert on.any(0).all() and on.any(1).all()
    assert on.mean(0).max() > 0.8 and on.mean(1).max() > 0.8, "grooves run through in both ways"
    relief = draw("weave", pattern="plain", size=0.0024, uneven=0.2)
    assert relief[on].mean() < relief[~on].mean(), "the net lies in the grooves"


# ---------------------------------------------------------------- the coat and its border
@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    folder = tmp_path_factory.mktemp("knit") / "maps"
    folder.mkdir()
    vtd_image.write_png16(folder / "position.png", np.stack([U, 1 - V, 0 * U], 2).astype(np.float32))
    up = np.broadcast_to(np.array([0.5, 0.5, 1.0], np.float32), (N, N, 3))
    vtd_image.write_png16(folder / "world_space_normals.png", up.copy())
    for name, value in (("curvature", 128), ("curvature_wide", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255), ("coverage", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    Image.fromarray(np.full((N, N, 3), (1, 0, 0), np.uint8)).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [WIDE, WIDE, 0.01], "meters_per_px": WIDE / N, "bake_size": N}))
    return folder


PARTS = [{"name": "cloth", "material": "knit", "params": {"pattern": "purl", "loop": LOOP}}]


def test_a_soaked_border_goes_round_the_loops(maps):
    straight = V > 0.5
    ids = np.ones((N, N), np.int32)
    border = vtd_prop.soaked(straight, True, PARTS, ids, maps, N)
    moved = (border != straight).any(1)
    assert 0.02 < moved.mean() < 0.25, "a few loops wide and no more"
    assert abs(border.mean() - straight.mean()) < 0.03, "it takes as much as it gives"
    top = border.argmax(0)
    assert len(np.unique(top)) > 8 and np.abs(np.diff(top)).max() >= 3, "it steps from loop to loop"
    assert border[int(0.75 * N):].all() and not border[:int(0.25 * N)].any()
    assert np.array_equal(vtd_prop.soaked(straight, True, [{"name": "wood", "material": "wood_aged"}], ids, maps, N), straight), "only cloth soaks"


def test_a_coat_has_no_border_at_the_end_of_an_island(maps):
    """The position map is padded past the islands: a coat over a whole island showed crumbs of bare cloth along its outline."""
    disc = np.hypot(U - 0.5, V - 0.5) < 0.35
    Image.fromarray((disc[..., None] * np.array([1, 0, 0])).astype(np.uint8)).save(maps / "island.png")
    try:
        done = vtd_prop.soaked(disc, True, PARTS, np.ones((N, N), np.int32), maps, N)
    finally:
        Image.fromarray(np.full((N, N, 3), (1, 0, 0), np.uint8)).save(maps / "island.png")
    assert done[disc].all()


def build(maps, work, brief):
    (work / "brief.json").write_text(json.dumps({"condition": "worn", "seed": 5, "size": N, **brief}))
    for script, args in (("vtd_prop.py", ("build", work / "brief.json", maps, "--out", work / "recipe.json")),
                         ("layer_composite.py", (work / "recipe.json", "--out", work / "out"))):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-2000:]
    return vtd_reference.srgb_to_lab(vtd_reference.read_image(work / "out/basecolor.png", N)[..., :3]), vtd_reference.read_image(work / "out/normal.png", N)


def test_a_dirty_palm_is_a_net_on_dark_rubber(maps, tmp_path):
    brief = {"object": "work gloves", "parts": [
        *PARTS, {"name": "palm", "material": "rubber_dipped", "params": {"earth": 0.3, "earth_where": {"source": "map:position", "channel": "r", "levels": [0.4, 0.6]}, "lint": 0, "stain": 0},
                 "where": {"position": {"axis": "up", "max": 0.5}}, "soak": True}]}
    lab, normal = build(maps, tmp_path, brief)
    palm = np.zeros((N, N), bool)
    palm[int(0.6 * N):] = True
    light = lab[..., 0]
    assert np.median(light[palm]) < 32 and np.median(light[:int(0.4 * N)]) > np.median(light[palm]) + 8
    left, right = palm & (U < 0.35), palm & (U > 0.65)
    earthy = lab[..., 2] > 8
    assert earthy[right].mean() > 0.06 and earthy[left].mean() < 0.4 * earthy[right].mean()
    assert earthy[right].mean() < 0.7, "a net, not a film: the coat shows between its lines"
    assert vtd_check.cloth_print(normal, palm) > vtd_check.LIMITS["print"][0]


# ---------------------------------------------------------------- check 51
def slopes(height, depth):
    down, right = np.gradient(height * depth / (WIDE / N))
    way = np.stack([-right, down, np.ones_like(height)], 2)
    return way / np.linalg.norm(way, axis=2, keepdims=True) * 0.5 + 0.5


def check(mine, orig, material="rubber_dipped"):
    job = types.SimpleNamespace(rep=vtd_check.Report(), covered=FLAT, parts=[{"name": "palm", "material": material}],
                                judged=lambda words, area, least: [("palm", area)], get=lambda side, channel: mine if side == "o" else orig)
    vtd_check.cloth_shows_through(job)
    return [row["status"] for row in job.rep.rows]


def test_check_51():
    grid = slopes(draw("weave", pattern="plain", size=0.0012), 0.0004)
    noise = slopes(vtd_grunge.styled("natural", vtd_grunge.fbm, CLOTH.reshape(-1, 3), 1 / 0.002, 4, 7).reshape(N, N), 0.0004)
    assert check(grid, grid) == ["ok"]
    assert check(noise, grid) == ["FAIL"], "rubber with a grain is molded, not dipped"
    assert check(grid, noise) == ["skip"], "an original without a grid"
    assert check(noise, grid, "knit") == [] == check(noise, grid, "ceramic_glazed"), "a cloth is judged elsewhere, and no glaze covers one"


# ---------------------------------------------------------------- the words
def test_a_work_glove_is_cloth_then_coat():
    types_ = json.loads((ROOT / "library/object_types.json").read_text())["types"]
    palm = next(p for p in types_["work_glove"]["parts"] if p["name"] == "palm")
    assert palm["soak"] and palm["material"] == "rubber_dipped"
    names = [p["name"] for p in types_["work_glove"]["parts"]]
    assert names.index("palm") > names.index("cloth"), "the coat comes after the cloth it is dipped on"
