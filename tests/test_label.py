"""A printed label rolled round a can (rule 74): the decal key `wrap`, a part's `label`, the materials `paper_label` and `tin_rusted`, the earth
of `soil` with its grunge `clods`, and check 52."""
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
import vtd_brief  # noqa: E402
import vtd_check  # noqa: E402
import vtd_decals  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402
import vtd_reference  # noqa: E402

N, RADIUS, TALL = 512, 0.04, 0.12  # a can 8 cm across and 12 cm high: its side fills the map, once round from left to right
V, U = (np.mgrid[0:N, 0:N] + 0.5) / N
ANGLE = 2 * np.pi * U
OUT = np.stack([np.sin(ANGLE), 0 * U, np.cos(ANGLE)], 2).astype(np.float32)
FLAT = np.ones((N, N), bool)
LABEL = {"image": "label.png", "at": [0.5, 0.5, 1.0], "wrap": [0.5, 0, 0.5], "size_m": [np.pi * RADIUS, 0.06]}  # half round, half as high


@pytest.fixture(scope="module")
def can(tmp_path_factory):
    folder = tmp_path_factory.mktemp("label")
    maps = folder / "maps"
    maps.mkdir()
    vtd_image.write_png16(maps / "position.png", np.stack([0.5 + 0.5 * OUT[..., 0], 1 - V, 0.5 + 0.5 * OUT[..., 2]], 2).astype(np.float32))
    vtd_image.write_png16(maps / "world_space_normals.png", OUT * 0.5 + 0.5)
    for name, value in (("curvature", 128), ("curvature_wide", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255), ("coverage", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(maps / f"{name}.png")
    Image.fromarray(np.full((N, N, 3), (1, 0, 0), np.uint8)).save(maps / "island.png")
    (maps / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [2 * RADIUS, TALL, 2 * RADIUS], "meters_per_px": TALL / N, "bake_size": N}))
    print_ = np.full((240, 500, 4), 255, np.uint8)
    print_[:80, :, :3] = (50, 60, 150)  # a blue band on top, white paper below, one black bar on the left
    print_[120:140, 40:200, :3] = 25
    Image.fromarray(print_).save(folder / "label.png")
    return folder


# ---------------------------------------------------------------- round the can
def test_a_label_keeps_its_width_round_the_can(can):
    on = vtd_decals.coverage(LABEL, can / "maps", N, can) > 0.5
    assert on.mean() == pytest.approx(0.25, abs=0.01), "half round and half as high"
    middle = np.roll(on, N // 2, 1)[N // 2]  # the seam of the map is the middle of the label
    assert middle[N // 4 + 3:3 * N // 4 - 3].all() and not middle[:N // 4 - 3].any(), "it goes to where the side has turned away"
    flat = {k: v for k, v in LABEL.items() if k != "wrap"}
    assert (vtd_decals.coverage({**flat, "normal": [0, 0, 1]}, can / "maps", N, can) > 0.5).mean() < 0.2, "projected flat it ends before"


def test_a_wrapped_label_reads_from_left_to_right(can):
    ctx = types.SimpleNamespace(maps=can / "maps", base=can, extent=[2 * RADIUS, TALL, 2 * RADIUS], texel_m=lambda: 0.0005, world_normals=lambda: OUT,
                                position=lambda: (np.stack([0.5 + 0.5 * OUT[..., 0], 1 - V, 0.5 + 0.5 * OUT[..., 2]], 2).astype(np.float32), FLAT))
    maps, alpha = vtd_decals.project(LABEL, ctx)
    dark = (maps["basecolor"].max(-1) < 0.3) & (alpha > 0.5)
    seen_from_outside = OUT[..., 0][dark]  # who stands in front of the can (+depth) and looks back has x to the right
    assert dark.any() and seen_from_outside.mean() < -0.2, "the bar on the left of the picture is on the left"
    flat, _ = vtd_decals.project({**{k: v for k, v in LABEL.items() if k != "wrap"}, "normal": [0, 0, 1]}, ctx)
    assert OUT[..., 0][(flat["basecolor"].max(-1) < 0.3) & (_ > 0.5)].mean() < 0, "as a flat decal has it"
    _, ink = vtd_decals.project({**LABEL, "ink": True}, ctx)
    blue = (maps["basecolor"][..., 2] > maps["basecolor"][..., 0] + 0.2) & (alpha > 0.5)
    assert ink[blue].min() > 0.9 and ink[(maps["basecolor"].min(-1) > 0.98) & (alpha > 0.5)].max() < 0.05, "white is bare paper"
    empty, none = vtd_decals.project(None, ctx)
    assert not none.any() and empty["basecolor"].shape == (N, N, 3)
    with pytest.raises(SystemExit):
        vtd_decals.project({**LABEL, "at": [0.5, 0.5, 0.5]}, ctx)


# ---------------------------------------------------------------- the paper
def build(can, work, parts, **brief):
    (work / "brief.json").write_text(json.dumps({"object": "tin can", "condition": "worn", "seed": 5, "size": N, "parts": parts, **brief}))
    Image.open(can / "label.png").save(work / "label.png")
    for script, args in (("vtd_prop.py", ("build", work / "brief.json", can / "maps", "--out", work / "recipe.json")),
                         ("layer_composite.py", (work / "recipe.json", "--out", work / "out"))):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-2000:]
    return vtd_reference.srgb_to_lab(vtd_reference.read_image(work / "out/basecolor.png", N)[..., :3])


@pytest.fixture(scope="module")
def stained(can, tmp_path_factory):
    parts = [{"name": "body", "material": "tin_rusted"}, {"name": "label", "material": "paper_label", "label": LABEL, "params": {"stain": 0.35, "scuffs": 0, "dirt": 0}}]
    return build(can, tmp_path_factory.mktemp("stained"), parts)


def test_rust_soaks_the_paper_and_not_the_ink(can, stained):
    on = vtd_decals.coverage(LABEL, can / "maps", N, can) > 0.99
    ink = vtd_decals.coverage({**LABEL, "ink": True}, can / "maps", N, can)
    blue, paper = on & (ink > 0.9) & (V < 0.41), on & (ink < 0.02) & (V > 0.45)
    brown = (stained[..., 0] < 58) & (stained[..., 1] > 6) & (stained[..., 2] > 12)
    assert 0.2 < brown[paper].mean() < 0.75
    assert (stained[..., 0][paper] > 80).mean() > 0.1, "white is left"
    assert brown[blue].mean() < 0.03, "ink does not go brown"
    assert np.ptp(np.percentile(stained[..., 2][blue], (5, 95))) > 12, "it takes a yellow cast where the stain is"
    assert np.percentile(stained[..., 0][blue], 95) < 60
    bar = on & (ink > 0.9) & (V > 0.45)
    assert np.median(stained[..., 0][bar]) < 32, "print stays readable over rust"
    assert vtd_check.soaked_border(stained, paper) > 2 * vtd_check.LIMITS["soaked"][1]


def test_tin_is_left_in_islands_that_run_out(can, stained):
    body = ~(vtd_decals.coverage(LABEL, can / "maps", N, can) > 0.0)
    assert 3 < stained[..., 0][body].std() < 12
    assert np.median(stained[..., 1][body]) > 3, "mostly rust"


def test_a_label_needs_a_place():
    errors, _ = vtd_brief.check({"object": "can", "parts": [{"name": "label", "material": "paper_label", "label": {"image": "label.png"}}]})
    assert any("place" in e for e in errors)
    errors, warnings = vtd_brief.check({"object": "can", "parts": [{"name": "label", "material": "paper_label", "label": LABEL}]})
    assert not errors and not warnings


# ---------------------------------------------------------------- check 52
def check(mine, orig=None, material="paper_label"):
    job = types.SimpleNamespace(rep=vtd_check.Report(), covered=FLAT, parts=[{"name": "label", "material": material}],
                                judged=lambda words, area, least: [("label", area)], lab=lambda side: mine if side == "o" else orig,
                                get=lambda side, channel: orig if side == "r" else mine)
    vtd_check.stains_pass_over_yellow(job)
    return [row["status"] for row in job.rep.rows]


def test_check_52():
    brown, yellow, white = (np.array(c, float) for c in ((46, 11, 20), (74, 1, 36), (89, -2, 7)))
    away = np.clip((np.hypot((U * 4) % 1 - 0.5, (V * 4) % 1 - 0.5) - 0.25) / 0.12, 0, 1)[..., None]
    mixed = brown + (white - brown) * away
    soaked = np.where(away < 0.5, brown + (yellow - brown) * away * 2, yellow + (white - yellow) * (away * 2 - 1))
    assert check(soaked) == ["ok"] == check(soaked, soaked)
    assert check(mixed) == ["FAIL"] == check(mixed, soaked), "a brown paint with a soft edge is no stain"
    assert check(np.where(away > 0.5, white, brown)) == ["FAIL"], "nor is a sticker"
    assert check(mixed, mixed) == ["ok"], "an original of that kind sets the bar"
    assert check(np.broadcast_to(white, soaked.shape)) == ["skip"]
    assert check(mixed, material="steel_painted") == []


# ---------------------------------------------------------------- the earth
def test_clods_lie_on_each_other():
    places = np.stack([U * 0.1, 0 * U, V * 0.1], 2).astype(np.float32)
    up = np.broadcast_to(np.array([0, 1, 0], np.float32), (N, N, 3))
    draw = lambda **k: vtd_grunge.generate("clods", places, FLAT, {"seed": 3, **k}, normals=up, style="natural")  # noqa: E731
    relief, gaps, big, tone = (draw(output=o) for o in ("relief", "gaps", "big", "tone"))
    assert 0.03 < (gaps > 0.5).mean() < 0.35 and 0.1 < (big > 0.5).mean() < 0.7
    assert relief[big > 0.5].mean() > relief[gaps > 0.5].mean() + 0.2
    assert tone.std() > 0.1
    assert (draw(output="big", stones=0.1) > 0.5).mean() < 0.5 * (big > 0.5).mean()
    with pytest.raises(SystemExit):
        draw(output="holes")
