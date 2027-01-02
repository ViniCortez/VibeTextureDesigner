"""Solid wood, oiled and worked on (rule 80): the grunge `timber`, the material `wood_oiled`, crowded scratches and check 58."""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import layer_composite as lc  # noqa: E402
import vtd_check  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402
from vtd_reference import srgb_to_lab  # noqa: E402

N, LONG, WIDE, THICK = 512, 0.4, 0.2, 0.05
V, U = (np.mgrid[0:N, 0:N] + 0.5) / N
TOP = V < 0.5
END = (V > 0.55) & (V < 0.8) & (U < 0.5)
SIDE = (V > 0.85) & (V < 0.975)
BELOW = (V > 0.55) & (V < 0.8) & (U > 0.5)


def board():
    """A board of 40 x 20 x 5 cm in one picture: its top (the upper half), its sawn end, its side and its underside."""
    places, normals = np.zeros((N, N, 3), np.float32), np.zeros((N, N, 3), np.float32)
    places[TOP] = np.stack([U * LONG, 0 * U + THICK, V * 2 * WIDE], 2)[TOP]
    normals[TOP] = (0, 1, 0)
    places[END] = np.stack([0 * U + LONG, (0.8 - V) / 0.25 * THICK, U * 2 * WIDE], 2)[END]
    normals[END] = (1, 0, 0)
    places[SIDE] = np.stack([U * LONG, (0.975 - V) / 0.125 * THICK, 0 * U + WIDE], 2)[SIDE]
    normals[SIDE] = (0, 0, 1)
    places[BELOW] = np.stack([(U - 0.5) * 2 * LONG, 0 * U, (V - 0.55) / 0.25 * WIDE], 2)[BELOW]
    normals[BELOW] = (0, -1, 0)
    return places, normals


PLACES, NORMALS = board()
VALID = TOP | END | SIDE | BELOW
LABELS = np.where(TOP, 1, np.where(END, 2, np.where(SIDE, 3, np.where(BELOW, 4, 0)))).astype(np.int32)


def timber(output, **params):
    return vtd_grunge.generate("timber", PLACES, VALID, {"seed": 3, "size": 0.004, "direction": "x", "output": output, **params}, labels=LABELS, normals=NORMALS)


def test_the_rings_go_through_the_board():
    """Where the top meets the side and the end, both show the same ring."""
    rings = timber("rings", wander=0.2)
    top, side, end = rings[N // 2 - 1], rings[int(0.85 * N) + 1], rings[:, N // 2 - 1]
    assert np.corrcoef(rings[int(0.55 * N) + 2, :N // 2], rings[: N // 2, N - 1][np.linspace(0, N // 2 - 1, N // 2).astype(int)])[0, 1] > 0.5, "the end goes on where the top stops"
    assert np.abs(np.median(top) - np.median(side)) < 0.35 and end.std() > 0


def test_lines_run_along_the_faces_and_across_the_end():
    rings = timber("rings")
    along = lambda a: np.abs(np.diff(a, axis=1)).mean()  # noqa: E731
    across = lambda a: np.abs(np.diff(a, axis=0)).mean()  # noqa: E731
    face = rings[20:N // 2 - 20, 20:-20]
    assert across(face) > 2.5 * along(face), "long lines on the top"
    assert timber("ends")[END].mean() > 0.95 and timber("ends")[TOP | SIDE | BELOW].max() < 0.05


def test_every_glued_board_has_rings_and_a_tone_of_its_own():
    tone = timber("board", joints=[0.4, 0.6])
    rows = [tone[int(s * N / 2), 50] for s in (0.2, 0.5, 0.8)]
    assert len(np.unique(tone[TOP].round(4))) == 3 and len(set(np.round(rows, 4))) == 3
    assert tone[int(0.6 * N), int(0.1 * N)] == pytest.approx(rows[0]), "the end shows the same boards"
    second = timber("second", joints=[0.4, 0.6])
    assert second[int(0.25 * N), 50] == 1 and second[int(0.1 * N), 50] == 0
    assert len(np.unique(timber("board", joints=5)[TOP].round(4))) == 5


def test_an_unknown_output_is_named():
    with pytest.raises(SystemExit, match="timber"):
        timber("bark")


# ---------------------------------------------------------------- the material
@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    folder = tmp_path_factory.mktemp("board") / "maps"
    folder.mkdir()
    size = np.float32([LONG, LONG, LONG])
    vtd_image.write_png16(folder / "position.png", PLACES / size)
    vtd_image.write_png16(folder / "world_space_normals.png", NORMALS * 0.5 + 0.5)
    for name, value in (("curvature", 128), ("curvature_wide", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    Image.fromarray((VALID * 255).astype(np.uint8)).save(folder / "coverage.png")
    ids = np.zeros((N, N, 3), np.uint8)
    ids[..., 0] = LABELS
    Image.fromarray(ids).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [LONG, LONG, LONG], "meters_per_px": LONG / N, "bake_size": N}))
    return folder


def build(maps, work, **params):
    recipe = {"size": N, "maps": str(maps), "layers": [{"name": "all", "material": "wood_oiled", "params": {"direction": "x", "along": "x", **params}}]}
    ctx, story = lc.build_context(recipe, work, work, N)
    out = lc.finish(lc.composite_layers(recipe["layers"], ctx, work, work, N, None, story)[0], recipe, work, ctx, N)
    return {**out, "lab": srgb_to_lab(out["basecolor"].astype(np.float32))}


SLOPE = {"source": "map:position", "channel": "r", "levels": [0.0, 1.0]}  # oil from nothing at the left to all of it at the right
PLAIN = {"figure": 0, "pores": 0, "rays": 0, "cuts": 0, "boards": 0, "border": 0, "damp": 0, "groove": 0}


def test_oil_goes_over_amber(maps, tmp_path):
    lab = build(maps, tmp_path, soak_where=SLOPE, drift=[-3, 4], **PLAIN)["lab"][: N // 2]
    light, chroma = (np.median(a, 0) for a in (lab[..., 0], np.hypot(lab[..., 1], lab[..., 2])))
    assert light[:30].mean() > 60 and light[-30:].mean() < 36
    assert chroma.max() > max(chroma[:30].mean(), chroma[-30:].mean()) + 5
    assert np.abs(np.diff(light)).max() < 3, "no border"


def test_the_oil_lies_where_it_is_used(maps, tmp_path):
    light = build(maps, tmp_path)["lab"][..., 0]
    assert np.median(light[TOP]) < np.median(light[BELOW]) - 12
    bare = build(maps, tmp_path, soak=0)["lab"][..., 0]
    assert abs(np.median(bare[TOP]) - np.median(bare[BELOW])) < 4


def test_cuts_are_pale_and_only_color(maps, tmp_path):
    none, cut = (build(maps, tmp_path, cuts=c) for c in (0, 1))
    change = (cut["lab"] - none["lab"])[..., 0]
    assert 0.02 < (change[TOP] > 4).mean() < 0.6 and change[TOP].min() > -2.5
    assert np.abs(change[BELOW | SIDE]).max() < 1
    assert np.abs(cut["normal"] - none["normal"]).max() < 0.01


def test_crowd_draws_more_of_them():
    draw = lambda **k: vtd_grunge.generate("scratches", PLACES, VALID, {"seed": 2, "density": 1.0, "length": 0.03, **k}, labels=LABELS, normals=NORMALS)[TOP]  # noqa: E731
    assert (draw(crowd=6) > 0.3).mean() > 2.5 * (draw() > 0.3).mean()


# ---------------------------------------------------------------- check 58
def checked(tmp_path, mine, ref, material="wood_oiled"):
    (tmp_path / "mesh_info.json").write_text(json.dumps({"meters_per_px": LONG / N, "bake_size": N}))
    lines = []
    rep = types.SimpleNamespace(add=lambda name, ok, text: lines.append(ok), skip=lambda *a: lines.append(None))
    every = np.ones((N, N), bool)
    job = types.SimpleNamespace(parts=[{"name": "top", "material": material}], part_sel={"top": every}, covered=every, maps=tmp_path, size=N, rep=rep,
                                kind=lambda name: "wood", lab=lambda side: {"r": ref, "o": mine}[side])
    vtd_check.oil_over_amber(job)
    return lines


def wood(amber, dark=30.0):
    chroma = 26 + 4 * U + amber * np.sin(np.pi * U)
    return np.stack([62 + (dark - 62) * U, 0.35 * chroma, 0.94 * chroma], 2).astype(np.float32)


def test_check_58_asks_for_amber_where_the_original_has_it(tmp_path):
    assert checked(tmp_path, wood(12), wood(14)) == [True]
    assert checked(tmp_path, wood(0), wood(14)) == [False], "straight from pale to brown"
    assert checked(tmp_path, wood(14, dark=50), wood(14)) == [False], "never got dark"
    assert checked(tmp_path, wood(0), wood(0)) == [None], "the original has none"
    assert checked(tmp_path, wood(0), wood(14), "tree_bark") == [], "not for bark"
