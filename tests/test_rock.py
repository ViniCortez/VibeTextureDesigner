"""Broken rock (rule 72): the grunge that cuts it into chips, the material and check 50."""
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
import vtd_look  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_spectrum  # noqa: E402

N, WIDE = 512, 0.75  # a wall of 75 cm
V, U = (np.mgrid[0:N, 0:N] + 0.5) / N
WALL = np.stack([U * WIDE, (1 - V) * WIDE, 0 * U], 2).astype(np.float32)
FRONT = np.broadcast_to(np.array([0, 0, 1], np.float32), WALL.shape)
FLAT = np.ones((N, N), bool)


def fracture(places=WALL, normals=FRONT, **params):
    return vtd_grunge.generate("fracture", places, FLAT, {"size": 0.2, "seed": 4, **params}, normals=normals, style="natural")


def slopes(height, depth):
    down, right = np.gradient(height * depth / (WIDE / N))
    way = np.stack([-right, down, np.ones_like(height)], 2)
    return way / np.linalg.norm(way, axis=2, keepdims=True) * 0.5 + 0.5


# ---------------------------------------------------------------- the grunge
def test_chips_bend_in_their_edges_and_noise_everywhere():
    chips = vtd_look.bending(slopes(fracture(), 0.05), FLAT)
    lumps = vtd_grunge.styled("natural", vtd_grunge.fbm, WALL.reshape(-1, 3), 1 / 0.05, 4, 7).reshape(N, N)
    strong, weak = (vtd_look.bending(slopes(lumps, depth), FLAT) for depth in (0.02, 0.01))
    assert chips[0] > 0.3 and strong[0] < 0.23, (chips, strong)
    assert abs(strong[0] - weak[0]) < 0.02, "how strong the noise is makes no difference"


def test_a_crack_is_a_plane_through_the_rock():
    front = fracture(output="crack", open=0.6, ragged=0.0, width=0.004)
    behind = fracture(places=WALL + np.array([0, 0, 0.002], np.float32), output="crack", open=0.6, ragged=0.0, width=0.004)
    assert 0.003 < (front > 0.5).mean() < 0.15
    assert np.corrcoef(front.ravel(), behind.ravel())[0, 1] > 0.6, "two millimeters deeper the crack is still there"
    assert (fracture(output="crack", open=0.05) > 0.5).mean() < 0.5 * (front > 0.5).mean()


def test_beds_lie_flat():
    crack = fracture(output="crack", open=0.9, flatten=4, ragged=0.2)
    level, upright = ((np.gradient(crack, axis=a) ** 2).sum() for a in (0, 1))
    assert level > 1.5 * upright, "slate splits along its beds"
    turned = fracture(output="crack", open=0.9, flatten=4, ragged=0.2, beds=[1, 0, 0])
    level, upright = ((np.gradient(turned, axis=a) ** 2).sum() for a in (0, 1))
    assert upright > 1.5 * level


def test_outputs_agree():
    height, edge, foot = fracture(steps=0.8), fracture(steps=0.8, output="edge"), fracture(steps=0.8, output="foot")
    assert height[edge > 0.4].mean() > height[foot > 0.4].mean() + 0.02, "a rim stands higher than the foot below it"
    tone = fracture(output="tone")
    assert 3 < len(np.unique(np.round(tone, 4))) < 400
    with pytest.raises(SystemExit):
        fracture(beds="sideways")


# ---------------------------------------------------------------- the material
@pytest.fixture(scope="module")
def built(tmp_path_factory):
    work = tmp_path_factory.mktemp("rock")
    maps = work / "maps"
    maps.mkdir()
    vtd_image.write_png16(maps / "position.png", np.stack([U, 1 - V, 0 * U], 2).astype(np.float32))
    vtd_image.write_png16(maps / "world_space_normals.png", (FRONT * 0.5 + 0.5).astype(np.float32))
    for name, value in (("curvature", 128), ("curvature_wide", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(maps / f"{name}.png")
    Image.fromarray(np.full((N, N, 3), (1, 0, 0), np.uint8)).save(maps / "island.png")
    (maps / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [WIDE, WIDE, 0.01], "meters_per_px": WIDE / N, "bake_size": N}))
    right = {"source": "map:position", "channel": "r", "levels": [0.4, 0.6]}
    (work / "brief.json").write_text(json.dumps({"object": "boulder", "condition": "worn", "seed": 5, "size": N, "parts": [{"name": "rock", "material": "rock", "params": {
        "lichen": 0.12, "grey_lichen": 0.12, "lichen_where": right, "grey_where": right, "follow": 4, "moss": 0}}]}))
    for script, args in (("vtd_prop.py", ("build", work / "brief.json", maps, "--out", work / "recipe.json")),
                         ("layer_composite.py", (work / "recipe.json", "--out", work / "out", "--save-masks"))):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-2000:]
        assert "WARNING" not in done.stderr + done.stdout
    color = np.asarray(Image.open(work / "out/basecolor.png").convert("RGB"), np.float32) / 255.0
    return {"lab": vtd_spectrum.to_lab(color), "normal": vtd_reference.read_image(work / "out/normal.png", N)}


def test_two_lichens_share_a_side(built):
    hue = built["lab"][..., 2]
    left, right = np.s_[:, :N // 2 - 40], np.s_[:, N // 2 + 40:]
    for one in (hue > 26, hue < 7):  # the orange one and the grey one
        assert one[right].mean() > 0.07 and one[left].mean() < 0.3 * one[right].mean(), (one[left].mean(), one[right].mean())


def test_no_lichen_covers_another():
    layers = {layer["name"]: layer for layer in json.loads((ROOT / "library/materials/rock.json").read_text())["layers"]}
    away = [d["weight"] for d in layers["orange_lichen"]["mask"]["drivers"] if d["mask"] == {"source": "layer:grey_lichen"}]
    assert away and away[0] <= -2


def check(mine, orig, material="rock"):
    parts = [{"name": "rock", "material": material}]
    job = types.SimpleNamespace(rep=vtd_check.Report(), covered=FLAT, parts=parts, judged=lambda words, area, least: [("rock", area)],
                                get=lambda side, channel: mine if side == "o" else orig)
    vtd_check.stone_is_broken(job)
    return [row["status"] for row in job.rep.rows]


def test_check_50(built):
    lumps = vtd_grunge.styled("natural", vtd_grunge.fbm, WALL.reshape(-1, 3), 1 / 0.02, 4, 7).reshape(N, N)
    noise, chips = slopes(lumps, 0.02), slopes(fracture(size=0.1), 0.12)
    assert vtd_look.bending(chips, FLAT)[1] > vtd_check.LIMITS["broken"][2]
    assert check(chips, chips) == ["ok"]
    assert check(noise, chips) == ["FAIL"], "noise is clay, however strong"
    assert check(chips, noise) == ["skip"], "an original without edges"
    assert check(noise, chips, "steel_bare") == [], "only stone breaks like this"


def test_the_material_passes_its_own_check(built):
    assert vtd_look.bending(built["normal"], FLAT)[0] > 0.23
