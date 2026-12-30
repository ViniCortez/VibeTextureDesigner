"""Old leather whose finish is gone (rule 76): panels parted by the grooves of the mesh (vtd_form.panels, `"per": "panel"`), the grunge
`scuffs`, the material `leather_worn`, and check 54. The body is a flat hide of 0.2 m sewn of six panels: two rows of three."""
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
import vtd_brief  # noqa: E402
import vtd_check  # noqa: E402
import vtd_form  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402
import vtd_wear  # noqa: E402
from vtd_reference import srgb_to_lab  # noqa: E402

N, WIDE = 512, 0.2
TEXEL = WIDE / N
V, U = (np.mgrid[0:N, 0:N] + 0.5) / N
EXTENT = np.array([WIDE, WIDE, 0.02])
PLACES = np.stack([U * WIDE, (1 - V) * WIDE, 0 * U + 0.01], 2)
FRONT = np.broadcast_to(np.array([0.0, 0.0, 1.0]), PLACES.shape)
ALL = np.ones((N, N), bool)
AWAY = np.minimum.reduce([np.abs(U - 1 / 3), np.abs(U - 2 / 3), np.abs(V - 0.5)]) * WIDE  # meters from a seam
GROOVE = AWAY < 1.5 * TEXEL
WHICH = np.floor(U * 3).astype(int) + 3 * (V > 0.5)


def panels(groove=GROOVE, labels=None, gap=0.003):
    labels = ALL.astype(np.int64) if labels is None else labels
    on = labels > 0
    return vtd_form.panels(labels, groove, PLACES[on], FRONT[on], TEXEL, gap)


# ---------------------------------------------------------------- the panels
def test_the_grooves_of_the_mesh_part_the_panels():
    found = panels()
    assert len(np.unique(found)) == 6 and (found > 0).all(), "what lies in a groove belongs to the panel beside it"
    for k in range(6):
        assert len(np.unique(found[(WHICH == k) & ~GROOVE])) == 1


def test_a_hole_in_a_groove_parts_all_the_same():
    broken = GROOVE & ~(np.abs(V - 0.25) < 0.002 / WIDE / 2)
    assert len(np.unique(panels(broken))) == 6
    open_seam = GROOVE & ~(np.abs(V - 0.25) < 0.02 / WIDE / 2)
    assert len(np.unique(panels(open_seam))) == 4, "a seam that ends is no border: the upper row is one panel"
    assert len(np.unique(panels(np.zeros_like(GROOVE)))) == 1


def test_a_uv_cut_across_a_panel_does_not_part_it_and_one_down_a_groove_does():
    across = panels(labels=np.where(V < 0.25, 1, 2).astype(np.int64))
    assert len(np.unique(across)) == 6
    along = panels(labels=np.where(V < 0.5, 1, 2).astype(np.int64))
    assert len(np.unique(along)) == 6 and not set(np.unique(along[V < 0.49])) & set(np.unique(along[V > 0.51]))


# ---------------------------------------------------------------- the material
@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hide") / "maps"
    folder.mkdir()
    vtd_image.write_png16(folder / "position.png", (PLACES / EXTENT).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", (FRONT * 0.5 + 0.5).astype(np.float32))
    curved = np.where(GROOVE, 80, 128)
    for name, value in (("curvature", curved), ("curvature_wide", curved), ("ambient_occlusion", 0 * V + 255), ("ambient_occlusion_far", 0 * V + 255), ("coverage", 0 * V + 255)):
        Image.fromarray(value.astype(np.uint8)).save(folder / f"{name}.png")
    Image.fromarray(np.full((N, N, 3), (1, 0, 0), np.uint8)).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": EXTENT.tolist(), "meters_per_px": TEXEL, "bake_size": N}))
    return folder


def build(maps, work, **params):
    recipe = {"size": N, "maps": str(maps), "layers": [{"name": "all", "material": "leather_worn", "params": params}]}
    ctx, story = lc.build_context(recipe, work, work, N)
    out = lc.finish(lc.composite_layers(recipe["layers"], ctx, work, work, N, None, story)[0], recipe, work, ctx, N)
    return {**out, "lab": srgb_to_lab(out["basecolor"].astype(np.float32))}


def test_the_seams_are_torn_to_a_redder_brown_and_the_field_is_not(maps, tmp_path):
    hide = build(maps, tmp_path)
    field, strip = AWAY > 0.01, (AWAY > 0.0006) & (AWAY < 0.003)
    middle = np.median(hide["lab"][field], axis=0)
    dark = hide["lab"][..., 0] < middle[0] - 6
    assert 0.08 < dark[strip].mean() < 0.7, "in lobes, not a band"
    assert dark[field].mean() < 0.06
    torn = np.median(hide["lab"][dark & strip], axis=0) - middle
    assert torn[1] > -0.5 and torn[0] < -7, "brown, no grey grime"
    assert np.median(hide["roughness"][dark & strip]) > np.median(hide["roughness"][field]) + 0.01, "and duller"
    whole = build(maps, tmp_path, torn=0.0)
    assert (whole["lab"][..., 0][strip] < middle[0] - 6).mean() < 0.5 * dark[strip].mean()


def test_every_panel_has_its_own_tone(maps, tmp_path):
    tones = lambda **k: [float(np.median(build(maps, tmp_path, cloud=0, torn=0, scuffs=0, grease=0, **k)["lab"][..., 0][(WHICH == n) & (AWAY > 0.006)])) for n in range(6)]  # noqa: E731
    sewn, one = tones(panels=1.0), tones(panels=0.0)
    assert np.std(sewn) > 1.0 > 2.5 * np.std(one)


def test_the_fine_relief_is_a_tooth_and_the_lips_are_pulled_in(maps, tmp_path):
    tilt = lambda m: np.abs(m["normal"][..., :2]).sum(-1)  # noqa: E731
    sewn, flat = build(maps, tmp_path), build(maps, tmp_path, pull=0)
    lips, field = AWAY < 0.0012, AWAY > 0.01
    assert tilt(sewn)[lips].mean() > 1.5 * tilt(flat)[lips].mean()
    assert tilt(sewn)[field].mean() == pytest.approx(tilt(flat)[field].mean(), rel=0.05)


# ---------------------------------------------------------------- the grunge
def scuffs(**k):
    return vtd_grunge.generate("scuffs", PLACES.astype(np.float32), ALL, {"seed": 4, "length": 0.03, "width": 0.008, "line": 0.001, **k},
                               normals=FRONT.astype(np.float32), style="natural")


def test_scuffs_are_bundles_of_streaks():
    some, many = scuffs(density=0.3, gather=0), scuffs(density=1.0, gather=0)
    assert 0.002 < (some > 0.2).mean() < (many > 0.2).mean() < 0.35
    level = scuffs(density=1.0, direction=0, spread=4, gather=0)
    across, along = (np.abs(np.diff(level, axis=a)).mean() for a in (0, 1))
    assert across > 2.5 * along, "the streaks run along the rub"
    shown = level > 0.15
    beside = np.mean([shown[k:][shown[:-k]].mean() for k in (4, 5, 6)])
    assert beside > 1.8 * shown.mean(), "side by side"


# ---------------------------------------------------------------- the words and the check
def test_the_words_for_old_leather():
    assert vtd_brief.MATERIAL_CLASS["leather_worn"] == "leather"
    errors, warnings = vtd_brief.check({"object": "old leather ball", "parts": [{"name": "hide", "material": "leather_worn", "params": {"torn": 0.1}}]})
    assert not errors and not warnings
    assert vtd_wear.grain_row({"material": "leather_worn"}, "worn")["of"] == "leather_worn"


def check(maps, mine, orig, material="leather_worn"):
    curvature = np.where(GROOVE, 0.3, 0.5)
    job = types.SimpleNamespace(rep=vtd_check.Report(), covered=ALL, size=N, maps=maps, part_sel={"hide": ALL}, parts=[{"name": "hide", "material": material}],
                                map=lambda name: curvature, judged=lambda words, area, least: [("hide", area)], lab=lambda side: mine if side == "o" else orig)
    vtd_check.seams_wear_their_own(job)
    return [row["status"] for row in job.rep.rows]


def test_check_54(maps):
    patches = vtd_grunge.noise3((PLACES / 0.004).reshape(-1, 3).astype(np.float32), 3).reshape(N, N) > 0.55
    hide = np.broadcast_to(np.array([54.0, 9.6, 19.6]), (N, N, 3)) + np.random.default_rng(2).normal(0, 0.8, (N, N, 3))
    worn = lambda *off: hide + ((AWAY < 0.003) & patches)[..., None] * np.array(off)  # noqa: E731
    torn = worn(-11, 1.0, -2.5)
    assert check(maps, worn(-10, 0.4, -2.5), torn) == ["ok"]
    assert check(maps, worn(-10, -3.0, -3.8), torn) == ["FAIL"], "grime where the hide is torn"
    assert check(maps, hide, torn) == ["FAIL"], "and nothing at all"
    assert check(maps, torn, hide) == ["skip"], "sound seams"
    assert check(maps, worn(-10, -3.0, -3.8), torn, "rubber") == []
