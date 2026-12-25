"""Polished marble (rule 63): the material, its wear and check 41. A block 0.2 m wide with a fold across it, level, hidden from the sky."""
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
import vtd_image  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_regions  # noqa: E402
import vtd_spectrum  # noqa: E402
import vtd_wear  # noqa: E402

N = 512
MARKS = {"soaked", "soaked_grooves", "soaked_open", "pale_edges", "runs", "cracks", "hairlines"}
BRIEF = {"object": "old marble statue", "seed": 7160, "condition": "worn", "parts": [{"name": "stone", "material": "marble", "color": "#a9a398", "roughness": 0.26}]}


@pytest.fixture(scope="module")
def block(tmp_path_factory):
    folder = tmp_path_factory.mktemp("block")
    rows, u = np.mgrid[0:N, 0:N].astype(np.float64)
    up = 1.0 - (rows + 0.5) / N
    vtd_image.write_png16(folder / "position.png", np.stack([(u + 0.5) / N, up, np.full((N, N), 0.5)], axis=2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", np.broadcast_to(np.float32([0.5, 0.5, 1.0]), (N, N, 3)).astype(np.float32))
    away = np.abs(up - 0.5)  # of the fold, in block heights
    hidden = np.clip(1.0 - away / 0.15, 0.0, 1.0)
    for name in ("ambient_occlusion", "ambient_occlusion_far"):
        Image.fromarray(np.uint8(255 * (1.0 - 0.7 * hidden))).save(folder / f"{name}.png")
    curve = 0.5 + 0.25 * np.exp(-((up - 0.95) / 0.02) ** 2)  # a rounded edge near the top
    Image.fromarray(np.uint8(255 * curve)).save(folder / "curvature.png")
    island = np.zeros((N, N, 3), np.uint8)
    island[..., 0] = 1
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [0.2, 0.2, 0.01], "meters_per_px": 0.0004, "bake_size": N}))
    return folder


def tool(script, *args):
    done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]


@pytest.fixture(scope="module")
def built(block, tmp_path_factory):
    work = tmp_path_factory.mktemp("built")
    (work / "brief.json").write_text(json.dumps({"size": N, **BRIEF}))
    tool("vtd_prop.py", "build", work / "brief.json", block, "--out", work / "recipe.json")
    tool("layer_composite.py", work / "recipe.json", "--out", work / "out")
    color = np.asarray(Image.open(work / "out/basecolor.png").convert("RGB"), np.float32) / 255.0
    rough = vtd_reference.read_image(work / "out/roughness.png", N)
    normal = np.asarray(Image.open(work / "out/normal.png").convert("RGB"), np.float32) / 127.5 - 1.0
    return vtd_spectrum.to_lab(color), (rough if rough.ndim == 2 else rough[..., 0]), normal


def band(low, high):
    return slice(int(N * (1 - high)), int(N * (1 - low)))


def test_a_fold_is_brown_and_dull_and_not_grey(built):
    lab, rough, _ = built
    (lf, af, bf), (lo, ao, bo) = (np.median(lab[band(*b)].reshape(-1, 3), 0) for b in ((0.47, 0.53), (0.1, 0.3)))
    assert 4 < lo - lf < 14
    assert np.hypot(af, bf) / lf > 1.3 * np.hypot(ao, bo) / lo, "a film of dirt would be greyer"
    assert np.median(rough[band(0.47, 0.53)]) > np.median(rough[band(0.1, 0.3)]) + 0.1


def test_the_stain_fades_out(built):
    lab, _, _ = built
    level = np.array([np.median(lab[band(h - 0.01, h + 0.01)][..., 0]) for h in (0.5, 0.55, 0.59, 0.63, 0.75)])
    assert level[0] < level[2] < level[4] and np.abs(np.diff(level)).max() < 0.75 * (level[4] - level[0])


def test_a_rounded_edge_is_paler(built):
    lab, _, _ = built
    assert np.median(lab[band(0.94, 0.96)][..., 0]) > np.median(lab[band(0.75, 0.88)][..., 0]) + 2


def test_marble_stays_polished_and_smooth(built):
    _, rough, normal = built
    assert np.median(rough) < 0.4 and np.percentile(rough, 99.5) < 0.9
    assert np.median(np.hypot(normal[..., 0], normal[..., 1])) < 0.03, "cracks, runs and stains have no relief"


def test_marble_takes_no_film_and_concrete_does():
    generic = {"stains", "rim_dirt", "grime", "ground_dirt", "edge_wear"}
    for material in ("marble", "concrete"):
        parts = [{"name": "w", "material": material, "color": "#a9a398"}]
        names = {x["name"].split(" ")[0] for x in vtd_wear.wear({"object": "x", "parts": parts, "condition": "worn"}, parts, "worn", 1, [])[0]}
        assert (not names & generic and MARKS <= names) if material == "marble" else (generic - {"rim_dirt"} <= names and not names & MARKS), names


def test_only_a_broken_corner_has_relief():
    rows = [r for rows in vtd_brief.library("conditions")["effects"].values() for r in rows if r.get("only_on") == ["marble"]]
    assert {r["name"] for r in rows} == MARKS | {"broken"}
    for row in rows:
        assert ("height" in row.get("fill", {}) or "detail" in row) == (row["name"] == "broken"), row["name"]


@pytest.mark.parametrize("text", ["old marble slab", "piso de mármore velho", "estátua de mármore", "marble statue", "polished stone table"])
def test_a_sentence_finds_marble(text):
    assert vtd_brief.complete({"object": text})[0]["parts"][0]["material"] == "marble"


@pytest.mark.parametrize("name", ["marble_body", "M_Marmore", "granite_top"])
def test_marble_is_stone(name):
    assert vtd_regions.classify({"material": name})[0] == "stone"
    assert vtd_brief.part_class({"name": "x", "material": "marble"}) == "stone"


def test_check_41_tells_a_stain_from_dirt():
    lab = np.zeros((N, N, 3), np.float32) + np.float32([66, 0, 7])
    rough, ao = np.full((N, N), 0.24, np.float32), np.ones((N, N), np.float32)
    ao[:100] = 0.4
    every = np.ones((N, N), bool)
    passes = lambda: all(m >= v for m, v in zip(vtd_check.contact_stain(lab, rough, ao, every), vtd_check.LIMITS["drunk"]))  # noqa: E731
    assert not passes(), "nothing there"
    lab[:100], rough[:100] = [50, 0.2, 5.5], 0.5
    assert not passes(), "grey dirt"
    lab[:100] = [57, 1.5, 11]
    assert passes()
