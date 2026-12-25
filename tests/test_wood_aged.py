"""Old bare wood and forged iron (rule 62): their materials and wear, the mask source "near", a tone per board, and check 40.
Four upright boards, 0.2 m high, side by side; an iron strap runs level across them, 2 mm in front."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import vtd_brief  # noqa: E402
import vtd_check  # noqa: E402
import vtd_form  # noqa: E402
import vtd_image  # noqa: E402
import vtd_recipe  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_spectrum  # noqa: E402
import vtd_wear  # noqa: E402

N = 512
WALL = slice(0, 448)  # rows of the boards; the strap's front has the 64 rows below them
STRAP = (0.45, 0.55)  # of the height
BRIEF = {"object": "wooden wall", "condition": "worn",
         "parts": [{"name": "boards", "material": "wood_aged", "color": "#72482a", "roughness": 0.52},
                   {"name": "strap", "material": "iron_forged", "color": "#5f5550", "roughness": 0.56, "where": {"islands": [5]}}]}


@pytest.fixture(scope="module")
def wall(tmp_path_factory):
    folder = tmp_path_factory.mktemp("wall")
    rows, u = np.mgrid[0:N, 0:N].astype(np.float64)
    u = (u + 0.5) / N
    boards = rows < WALL.stop
    up = np.where(boards, 1.0 - (rows + 0.5) / WALL.stop, STRAP[1] - (rows - WALL.stop + 0.5) / 64 * (STRAP[1] - STRAP[0]))
    vtd_image.write_png16(folder / "position.png", np.stack([u, up, np.where(boards, 0.4, 0.6)], axis=2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", np.broadcast_to(np.float32([0.5, 0.5, 1.0]), (N, N, 3)).astype(np.float32))
    Image.fromarray(np.full((N, N), 128, np.uint8)).save(folder / "curvature.png")
    for name in ("ambient_occlusion", "ambient_occlusion_far"):  # open everywhere: only "near" can find the strap
        Image.fromarray(np.full((N, N), 255, np.uint8)).save(folder / f"{name}.png")
    island = np.zeros((N, N, 3), np.uint8)
    island[..., 0] = np.where(boards, 1 + (u * 4).astype(int), 5)
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [0.2, 0.2, 0.01], "meters_per_px": 0.0004, "bake_size": N}))
    return folder


def tool(script, *args):
    done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]


@pytest.fixture(scope="module")
def built(wall, tmp_path_factory):
    work = tmp_path_factory.mktemp("built")
    (work / "brief.json").write_text(json.dumps({"size": N, **BRIEF}))
    tool("vtd_prop.py", "build", work / "brief.json", wall, "--out", work / "recipe.json")
    tool("layer_composite.py", work / "recipe.json", "--out", work / "out")
    color = np.asarray(Image.open(work / "out/basecolor.png").convert("RGB"), np.float32) / 255.0
    rough = vtd_reference.read_image(work / "out/roughness.png", N)
    return vtd_spectrum.to_lab(color)[WALL], (rough if rough.ndim == 2 else rough[..., 0])[WALL]


def heights(low, high):
    return slice(int(WALL.stop * (1 - high)), int(WALL.stop * (1 - low)))


def test_wood_goes_black_and_dull_behind_the_iron_and_keeps_its_hue(built):
    lab, rough = built
    under, away = heights(0.47, 0.53), [heights(0.1, 0.3), heights(0.7, 0.9)]
    far, dull = np.concatenate([lab[a].reshape(-1, 3) for a in away]), np.concatenate([rough[a].ravel() for a in away])
    (ln, an, bn), (lo, a, b) = np.median(lab[under].reshape(-1, 3), 0), np.median(far, 0)
    assert ln < lo - 8 and np.median(rough[under]) > np.median(dull) + 0.2
    assert np.hypot(an, bn) / ln > 0.95 * np.hypot(a, b) / lo, "a film of dirt would be greyer"
    assert np.percentile(rough, 99.5) < 0.99, "stain and dry border together stay under 1"


def test_the_stain_fades_out(built):
    lab, _ = built
    level = np.array([np.median(lab[heights(h - 0.01, h + 0.01)][..., 0]) for h in (0.5, 0.57, 0.6, 0.63, 0.75)])
    assert level[0] < level[2] < level[4] and np.abs(np.diff(level)).max() < 0.7 * (level[4] - level[0])


def test_aged_wood_and_forged_iron_take_no_film_and_no_polish():
    generic = {"stains", "rim_dirt", "ground_dirt", "handling", "tarnish", "rust_edges", "fade"}
    for wood, iron in (("wood_aged", "iron_forged"), ("wood_varnished", "steel_bare")):
        parts = [{"name": "w", "material": wood, "color": "#72482a"}, {"name": "i", "material": iron, "color": "#5f5550"}]
        layers, _ = vtd_wear.wear({"object": "x", "parts": parts, "condition": "worn"}, parts, "worn", 1, [])
        names = {x["name"].split(" ")[0] for x in layers}
        if wood == "wood_aged":
            assert not names & generic and {"contact", "dry_borders", "rubbed_skin", "rust_bloom"} <= names
        else:
            assert generic <= names and not names & {"contact", "dry_borders", "rubbed_skin", "rust_bloom"}


@pytest.mark.parametrize("text, materials", [("old wooden bucket", ["wood_aged"]), ("balde de madeira velho", ["wood_aged"]),
                                             ("weathered wood fence", ["wood_aged"]), ("wooden chair", ["wood_varnished"])])
def test_a_sentence_finds_the_right_wood(text, materials):
    brief, _ = vtd_brief.complete({"object": text})
    assert [p["material"] for p in brief["parts"]] == materials


def test_wrought_iron_is_forged_and_cast_iron_is_cast():
    assert vtd_brief.complete({"object": "ferro forjado"})[0]["parts"][0]["material"] == "iron_forged"
    assert vtd_brief.complete({"object": "ferro fundido"})[0]["parts"][0]["material"] == "cast_iron"


def test_near_is_measured_in_space_and_not_through_a_board():
    x = np.linspace(0.0, 0.1, 101)
    strap = np.stack([x, np.zeros(101), np.full(101, 0.002)], 1)
    front = np.stack([np.full(101, 0.05), x, np.zeros(101)], 1)
    behind = front - [0.0, 0.0, 0.012]
    out = lambda points, z: vtd_form.nearness(points, np.tile([0.0, 0.0, z], (101, 1)), strap, 0.016, 0.0005)  # noqa: E731
    near = out(front, 1.0)
    assert near[:3].min() > 0.6 and near[30] == 0 and (np.diff(near) <= 0.05).all()
    assert out(behind, -1.0).max() < 0.15
    assert vtd_form.nearness(front, None, np.zeros((0, 3)), 0.016, 0.0005).max() == 0


def test_near_needs_what_it_is_near_to():
    layer = {"name": "a", "fill": {"roughness": 0.5}, "mask": {"source": "near", "reach_m": 0.02}}
    errors = "\n".join(vtd_recipe.check({"size": 64, "maps": "maps", "layers": [layer]})[0])
    assert '"near" needs "of"' in errors


def test_a_tone_per_board_does_not_show_a_seam():
    """Two halves of a round leg go on in each other: one board. Two flat boards with a joint between them are two."""
    size = 128
    angle, up = np.meshgrid(np.linspace(0, 2 * np.pi, size, endpoint=False), np.linspace(0, 0.2, size))
    labels = np.where(angle < np.pi, 1, 2)
    normals = np.stack([np.cos(angle), np.zeros_like(up), np.sin(angle)], -1).reshape(-1, 3)
    points = normals * 0.03 + np.stack([np.zeros_like(up), up, np.zeros_like(up)], -1).reshape(-1, 3)
    assert len(np.unique(vtd_form.boards(labels, points, normals, 0.0016))) == 1
    flat = np.stack([angle * 0.03 + 0.006 * (labels == 2), up, np.zeros_like(up)], -1).reshape(-1, 3)
    assert len(np.unique(vtd_form.boards(labels, flat, np.tile([0.0, 0.0, 1.0], (size * size, 1)), 0.0016))) == 2


def test_check_40_tells_a_stain_from_a_film():
    lab = np.zeros((N, N, 3), np.float32) + np.float32([35, 15, 25])
    rough, ao = np.full((N, N), 0.5, np.float32), np.ones((N, N), np.float32)
    ao[:100] = 0.4
    every = np.ones((N, N), bool)
    limits = vtd_check.LIMITS["contact"]
    passes = lambda: all(m >= v for m, v in zip(vtd_check.contact_stain(lab, rough, ao, every), limits))  # noqa: E731
    assert not passes(), "nothing there"
    lab[:100], rough[:100] = [22, 11, 17], 0.8
    assert passes()
    lab[:100] = [25, 5, 12]  # as dark, but grey: dirt over the wood
    assert not passes()
    assert vtd_check.contact_stain(lab, rough, np.ones((N, N), np.float32), every) is None
