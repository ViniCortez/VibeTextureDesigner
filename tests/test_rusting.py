"""Rust that eats bare sheet steel (rules 64 and 65): marks that grow from points, the material, its borders, checks 42 and 43.
A wall 0.4 m wide."""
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
import vtd_check  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402
import vtd_morph  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_spectrum  # noqa: E402
import vtd_wear  # noqa: E402

N, METERS = 512, 0.4
TEXEL = METERS / N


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


def marks(ctx, share, **more):
    return ctx.evaluate({"source": "dissolve", "shape": "colonies", "share": share, "size_m": 0.03, "seed": 3, "uneven": 0.5, **more})


@pytest.mark.parametrize("share", [0.1, 0.4, 0.8])
def test_the_share_is_kept(ctx, share):
    assert abs(marks(ctx, share).mean() - share) < 0.02


def test_marks_only_grow(ctx):
    small, large = marks(ctx, 0.2) > 0.5, marks(ctx, 0.5) > 0.5
    assert not (small & ~large).any()


def test_the_rim_has_one_width(ctx):
    """An inset of 2.4 mm takes three texels off every border, and what is left of a mark never touches the bare metal."""
    whole, heart = marks(ctx, 0.35) > 0.5, marks(ctx, 0.35, inset_m=0.0024) > 0.5
    assert heart.any() and not (heart & ~whole).any()
    near = whole & (vtd_morph.gaussian_filter((~whole).astype(np.float32), 0.8) > 0.05)
    assert not (heart & near).any()


def test_the_rims_stay_as_a_net_where_the_marks_met(ctx):
    whole, heart = marks(ctx, 1.0) > 0.5, marks(ctx, 1.0, inset_m=0.001) > 0.5
    assert whole.mean() > 0.999 and 0.3 < heart.mean() < 0.95


def test_marks_are_rounder_than_a_cut_noise(ctx):
    """Texels of border for each texel of mark, at the same share: crumbs have far more."""
    def border(mask):
        solid = mask > 0.5
        return (solid[1:] != solid[:-1]).sum() / solid.sum()
    crumbs = ctx.evaluate({"source": "dissolve", "share": 0.2, "size_m": 0.03, "seed": 3})
    assert border(marks(ctx, 0.2)) < 0.6 * border(crumbs)


def test_a_driver_moves_them(ctx):
    mask = marks(ctx, 0.3, drivers=[{"weight": 3, "mask": {"source": "map:position", "channel": "g", "levels": [0.45, 0.55]}}])
    assert mask[:N // 3].mean() > 4 * mask[-N // 3:].mean()


def test_an_unknown_shape_is_an_error(ctx):
    with pytest.raises(SystemExit, match="shape"):
        marks(ctx, 0.3, shape="blobs")


def test_depth_and_seam_are_distances():
    line = np.zeros((4000, 3), np.float32)
    line[:, 0] = np.linspace(0, 0.4, 4000)
    depth, met = vtd_grunge.colonies(line, 0.03, 5)
    step = 0.4 / 4000
    assert np.abs(np.diff(depth)).max() < 2.5 * step and met.min() >= 0


@pytest.fixture(scope="module")
def built(wall, tmp_path_factory):
    work = tmp_path_factory.mktemp("built")
    brief = {"object": "old brazier", "seed": 7, "condition": "heavy", "size": N, "skip": ["dents", "scratches", "dust"],
             "parts": [{"name": "sheet", "material": "steel_rusting", "params": {"rust": 0.65, "burnt": 1, "bare": 3}}]}
    (work / "brief.json").write_text(json.dumps(brief))
    for script, args in (("vtd_prop.py", ("build", work / "brief.json", wall, "--out", work / "recipe.json")),
                         ("layer_composite.py", (work / "recipe.json", "--out", work / "out"))):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-2000:]
    gray = lambda k: vtd_reference.gray(vtd_reference.read_image(work / f"out/{k}.png", N))  # noqa: E731
    color = np.asarray(Image.open(work / "out/basecolor.png").convert("RGB"), np.float32) / 255.0
    normal = np.asarray(Image.open(work / "out/normal.png").convert("RGB"), np.float32) / 127.5 - 1.0
    return vtd_spectrum.to_lab(color), gray("roughness"), normal, gray("metallic")


def band(low, high):
    return slice(int(N * (1 - high)), int(N * (1 - low)))


def test_fire_scale_then_bare_sheet_then_rust(built):
    lab, _, _, metal = built
    foot, sheet, top = band(0.0, 0.03), band(0.18, 0.28), band(0.55, 1.0)
    assert np.median(lab[foot][..., 0]) < np.median(lab[top][..., 0]) - 8
    assert (metal[sheet] > 0.2).mean() > 0.4 > 0.2 > (metal[top] > 0.2).mean()


def test_the_rust_is_a_film_with_rims(built):
    lab, rough, normal, metal = built
    follows, bumps = vtd_check.rust_film(lab, rough, normal, metal, np.ones((N, N), bool))
    least, _, most = vtd_check.LIMITS["rust_film"]
    assert follows > least + 0.15 and bumps < most


def test_check_42_tells_scale_from_a_film(built):
    lab, rough, normal, metal = (a.copy() for a in built)
    every, rust = np.ones((N, N), bool), built[3] < 0.12
    noise = np.random.default_rng(1).normal(size=(N, N)).astype(np.float32)
    rough[rust] = 0.8 + 0.05 * noise[rust]
    normal[..., 0][rust] = 0.1 * noise[rust]
    follows, bumps = vtd_check.rust_film(lab, rough, normal, metal, every)
    assert follows < 0.2 and bumps > 3
    assert vtd_check.rust_film(lab * np.float32([1, 0, 0]), rough, normal, metal, every) is None, "no rust, nothing to judge"


@pytest.mark.parametrize("condition, low, high", [("clean", 0.0, 0.0), ("used", 0.1, 0.3), ("heavy", 0.7, 0.9)])
def test_the_condition_says_how_much_has_rusted(condition, low, high):
    share = vtd_brief.library("conditions")["calm"]["steel_rusting"]["rust"][condition]
    assert low <= share <= high


def test_no_second_rust_and_no_grey_film_on_it():
    for material in ("steel_rusting", "steel_bare"):
        parts = [{"name": "w", "material": material, "color": "#808183"}]
        effects = {x["effect"] for x in vtd_wear.wear({"object": "x", "parts": parts, "condition": "heavy"}, parts, "heavy", 1, [])[0]}
        assert ("rust" in effects and "dirt" in effects) == (material == "steel_bare"), effects


@pytest.mark.parametrize("text", ["old brazier", "rusty stove pipe", "braseiro velho", "chapa enferrujada", "corten planter"])
def test_a_sentence_finds_it(text):
    assert vtd_brief.complete({"object": text})[0]["parts"][0]["material"] == "steel_rusting"


def test_an_oil_drum_stays_painted():
    assert vtd_brief.complete({"object": "old oil drum"})[0]["parts"][0]["material"] == "steel_painted"


def test_a_parameter_may_be_a_mask_that_names_others():
    layer = {"mask": {"source": "$where"}, "opacity": "$a*$b"}
    params = {"where": {"source": "map:position", "levels": "$zone"}, "zone": [0.1, 0.4], "a": 0.5, "b": 0.5}
    assert lc.substitute(layer, params) == {"mask": {"source": {"source": "map:position", "levels": [0.1, 0.4]}}, "opacity": 0.25}
    assert lc.substitute("$loop", {"loop": {"source": "$loop"}}) == {"source": "$loop"}


# ---------------------------------------------------------------- borders (rule 65)
def disc(ctx, **band):
    """A round patch 0.2 m across in the middle of the wall, or a strip along its border."""
    ctx.anchors = {"disc": (np.hypot(*(np.mgrid[0:N, 0:N] + 0.5 - N / 2)) < N / 4).astype(np.float32)}
    return ctx.evaluate({"source": "layer:disc", **band})


@pytest.mark.parametrize("low, high", [(3, 12), (-12, -3), (-6, 6)])
def test_a_band_lies_between_two_distances_from_the_outline(ctx, low, high):
    strip = disc(ctx, band_mm=[low, high], band_rough=0) > 0.5
    inside = (N / 4 - np.hypot(*(np.mgrid[0:N, 0:N] + 0.5 - N / 2))) * TEXEL * 1000
    assert abs(inside[strip].min() - low) < 1.6 * TEXEL * 1000 and abs(inside[strip].max() - high) < 1.6 * TEXEL * 1000


def test_a_rough_band_wanders_and_keeps_its_width(ctx):
    even, rough = (disc(ctx, band_mm=[4, 10], band_rough=r) for r in (0, 1))
    assert 0.8 < rough.sum() / even.sum() < 1.25 and np.abs(rough - even).mean() > 0.1 * even.mean()


def test_a_mask_without_a_border_has_no_band(ctx):
    for value in (0.0, 1.0):
        ctx.anchors = {"flat": np.full((N, N), value, np.float32)}
        assert ctx.evaluate({"source": "layer:flat", "band_mm": [-5, 5]}).max() < 0.01


def test_a_uv_seam_is_no_border(ctx, monkeypatch):
    halves = np.ones((N, N), np.int32)
    halves[:, N // 2:] = 2
    monkeypatch.setattr(ctx, "labels", lambda: halves)
    monkeypatch.setattr(ctx, "island_blur", lambda mask, pixels: mask)
    ctx.anchors = {"half": (halves == 2).astype(np.float32)}
    assert ctx.evaluate({"source": "layer:half", "band_mm": [-5, 5], "band_rough": 0}).max() == 0


def patches(line=0.0, stain=0.0):
    """Orange patches on gray; `line` is how much lighter they are at 1-5 texels from their border, `stain` how far the gray goes."""
    lab = np.zeros((2048, 2048, 3), np.float32)
    rows, cols = np.mgrid[0:2048, 0:2048]
    depth = 70 - np.hypot(rows % 256 - 128, cols % 256 - 128)
    lab[:] = (48, 1, 2)
    lab[depth > 0] = (46, 17, 24)
    lab[(depth > 1) & (depth < 5)] += np.float32([1, 0, 1]) * line
    lab += np.float32([-2, 16, 22]) * (stain * np.exp(depth / 4) * (depth <= 0))[..., None]
    return lab + np.random.default_rng(0).normal(0, 0.4, lab.shape).astype(np.float32)


def test_the_border_of_a_cut_and_of_a_transition():
    every = np.ones((2048, 2048), bool)
    ring = lambda rows: rows[vtd_border.NEAR].mean(0)  # noqa: E731
    cut = vtd_border.borders(patches(), every)
    soft = vtd_border.borders(patches(3, 0.5), every)
    assert np.linalg.norm(ring(cut["colored"][1])) < 0.5 and ring(cut["gray"][0]) < 0.03
    assert np.allclose(ring(soft["colored"][1]), (3, 0, 3), atol=0.8) and 0.15 < ring(soft["gray"][0]) < 0.45
    assert vtd_border.borders(np.zeros((256, 256, 3), np.float32), np.ones((256, 256), bool)) == {}


def test_rust_is_lightest_and_yellowest_at_its_border(built):
    """Beside the steel, against the hearts of the same spots; and the steel there is warm, not a dark outline."""
    lab, _, _, metal = built
    steel, zone = metal > 0.2, np.zeros((N, N), bool)
    zone[band(0.2, 0.5)] = True
    away = vtd_morph.distance_transform_edt(~vtd_morph.binary_opening(steel, 1))
    rust, open_steel = zone & (metal < 0.05), zone & steel
    border, heart = rust & (away >= 1.5) & (away < 3.5), rust & (away >= 6)
    assert border.sum() > 300 and heart.sum() > 300
    assert (lab[border] @ [1, 0, 1]).mean() > (lab[heart] @ [1, 0, 1]).mean() + 2
    near = vtd_morph.distance_transform_edt(steel)
    beside, far = open_steel & (near < 4), open_steel & (near > 12)
    assert lab[beside][:, 2].mean() > lab[far][:, 2].mean() + 1.5 and lab[beside][:, 0].mean() > lab[far][:, 0].mean() - 4


def test_rust_that_breaks_through_brings_its_border():
    parts = [{"name": "w", "material": "steel_painted", "color": "#7d8a8c"}]
    layers = [x["name"] for x in vtd_wear.wear({"object": "x", "parts": parts, "condition": "heavy"}, parts, "heavy", 1, [])[0]]
    assert layers.index("rust_spots") < layers.index("rust_bleed") < layers.index("rust_rim")
