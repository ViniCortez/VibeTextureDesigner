"""Tests for the compositor features added for large, multi-material assets.

Run from the repo root:  python -m pytest tests -q
They need numpy and Pillow only (no Blender, no numba, no vtd binary: recipes here use
fills and the built-in presets, which the compositor handles in Python).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(ROOT / "tests"))

import synthetic_maps  # noqa: E402
import vtd_image  # noqa: E402
import vtd_regions  # noqa: E402
import layer_composite  # noqa: E402

SIZE = 256


@pytest.fixture(scope="module")
def big_maps(tmp_path_factory):
    """A 9 x 3 x 3 m box with a painted body, a rubber hose strip and a lamp."""
    out = tmp_path_factory.mktemp("big") / "maps"
    synthetic_maps.build(out, SIZE, (9.0, 3.0, 3.0), 0.04)
    return out


@pytest.fixture(scope="module")
def small_maps(tmp_path_factory):
    out = tmp_path_factory.mktemp("small") / "maps"
    synthetic_maps.build(out, SIZE, (1.2, 0.8, 0.6), 0.01)
    return out


def run_recipe(maps: Path, layers: list, tmp_path: Path, **extra) -> tuple[dict, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    recipe = {"size": SIZE, "maps": str(maps), "layers": layers, **extra}
    path = tmp_path / "recipe.json"
    path.write_text(json.dumps(recipe))
    out = tmp_path / "out"
    proc = subprocess.run([sys.executable, str(TOOLS / "layer_composite.py"), str(path), "--out", str(out)],
                          capture_output=True, text=True, check=True)
    return json.loads(proc.stdout[proc.stdout.index("{"):]), out


def load(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path), np.float32) / 255.0


def ids(maps: Path) -> np.ndarray:
    return np.asarray(Image.open(maps / "material_id.png").convert("RGB"))[..., 0]


# ------------------------------------------------------------------ performance paths

def test_box_blur_matches_naive():
    rng = np.random.default_rng(1)
    image = rng.random((64, 48)).astype(np.float32)
    radius = 3
    padded = np.pad(image.astype(np.float64), radius, mode="edge")
    naive = np.zeros_like(image, dtype=np.float64)
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            naive += padded[radius + dy:radius + dy + 64, radius + dx:radius + dx + 48]
    naive /= (2 * radius + 1) ** 2
    assert np.allclose(layer_composite.box_blur(image, radius), naive, atol=1e-4)


def test_fbm3_only_valid_texels_change():
    rng = np.random.default_rng(2)
    position = rng.random((32, 32, 3)).astype(np.float32)
    valid = rng.random((32, 32)) > 0.3
    full = vtd_image.fbm3(position, 4.0, 3, 0.5, 7, None)
    masked = vtd_image.fbm3(position, 4.0, 3, 0.5, 7, valid)
    assert masked.shape == full.shape
    assert np.isfinite(masked).all()
    assert masked[valid].min() >= 0.0 and masked[valid].max() <= 1.0


# ------------------------------------------------------------------ material regions

@pytest.mark.parametrize("name,expected", [
    ("M_Hydraulic_Hose", "rubber"), ("Mangueira_Borracha", "rubber"), ("TailLamp", "lens"),
    ("Cabin_Glass", "glass"), ("Piston_Chrome", "chrome"), ("M_Paint_Yellow", "paint"),
    ("Tyre", "rubber"), ("Product_Label", "unknown"),
])
def test_classify_names(name, expected):
    entry = {"material": name, "object": "", "color": [0.5, 0.5, 0.5], "metallic": 0.0,
             "roughness": 0.5, "alpha": 1.0, "transmission": 0.0}
    assert vtd_regions.classify(entry)[0] == expected


def test_rubber_gets_no_rust_or_metal(big_maps, tmp_path):
    layers = [
        {"name": "paint", "fill": {"basecolor": [0.8, 0.6, 0.1], "roughness": 0.4, "metallic": 0.0}},
        {"name": "rust", "fill": {"basecolor": [0.4, 0.15, 0.05], "roughness": 0.9, "metallic": 1.0},
         "effect": "rust", "mask": {"source": "preset", "name": "rust_edges"}},
    ]
    report, out = run_recipe(big_maps, layers, tmp_path, wear="medium")
    material = ids(big_maps)
    metallic = load(out / "metallic.png")
    hose = material == 2
    body = material == 1
    assert hose.sum() > 30
    assert metallic[hose].max() < 0.02, "rubber must not turn metallic"
    assert metallic[body].max() > 0.5, "the painted body still rusts"
    classes = {m["material"]: m["class"] for m in report["materials"]}
    assert classes["M_Hydraulic_Hose"] == "rubber" and classes["M_Lamp_Red"] == "lens"


def test_only_clips_layer_to_material(big_maps, tmp_path):
    layers = [
        {"name": "paint", "fill": {"basecolor": [1.0, 1.0, 1.0]}},
        {"name": "hose", "only": "rubber", "fill": {"basecolor": [0.0, 0.0, 0.0]}},
    ]
    _, out = run_recipe(big_maps, layers, tmp_path)
    color = load(out / "basecolor.png")[..., 0]
    material = ids(big_maps)
    inner = material == 2
    assert color[inner].mean() < 0.05
    assert color[material == 1].mean() > 0.95


# ------------------------------------------------------------------ physical scale

def test_a_part_that_is_not_there_is_said(small_maps, tmp_path):
    # A crate composited before its parts were painted came out all wood, and the drum stopped after 82 s for a map the check had passed.
    def run(layers, folder):
        folder.mkdir()
        (folder / "r.json").write_text(json.dumps({"size": SIZE, "look": 2, "maps": str(small_maps), "layers": layers}))
        return subprocess.run([sys.executable, str(TOOLS / "layer_composite.py"), str(folder / "r.json"), "--out", str(folder / "out")], capture_output=True, text=True)
    body = {"name": "body", "effect": "base", "fill": {"roughness": 0.5}}
    made = run([body, {"name": "brackets", "effect": "base", "only": {"name": "brackets"}, "fill": {"roughness": 0.4}}], tmp_path / "a")
    assert "WARNING brackets: a base layer that covers nothing" in made.stderr and "WARNING body" not in made.stderr
    made = run([body, {"name": "grime", "fill": {"roughness": 0.9}, "mask": {"source": "preset", "name": "rim_dirt"}}], tmp_path / "b")
    assert made.returncode and "coverage" not in made.stderr
    assert 'ERROR layer "grime", mask: preset "rim_dirt" reads island_edge.png, not in the maps folder (vtd_prop.py build writes it)' in made.stderr


def test_small_objects_keep_cell_scale(small_maps, tmp_path):
    ctx, _ = layer_composite.build_context({"maps": str(small_maps), "bbox_size": [1.2, 0.8, 0.6]},
                                           tmp_path, tmp_path / "work", SIZE)
    assert list(ctx.noise_gain) == [1.0, 1.0, 1.0]
    assert ctx.noise_scale({"scale": 4}) == [4.0, 4.0, 4.0]
    assert ctx.resolvable_octaves({"scale": 400, "octaves": 5}, [400.0] * 3) == 5


def test_large_objects_scale_noise_in_meters(big_maps, tmp_path):
    ctx, _ = layer_composite.build_context({"maps": str(big_maps)}, tmp_path, tmp_path / "work", SIZE)
    assert ctx.extent == pytest.approx([9.0, 3.0, 3.0], rel=1e-3)
    # 4 cells across a 1.6 m prop = 0.4 m features; on 9 m that is ~22 cells, not 4.
    assert ctx.noise_scale({"scale": 4})[0] == pytest.approx(4 * 9.0 / 1.6, rel=1e-3)
    assert ctx.noise_scale({"size_m": 0.5})[0] == pytest.approx(18.0, rel=1e-3)
    # micro grain far below a texel of a 9 m box at 256 px is dropped, not aliased.
    assert ctx.resolvable_octaves({"scale": 700, "octaves": 3}, ctx.noise_scale({"scale": 700})) == 0


def test_ground_dirt_reaches_about_a_meter(big_maps, tmp_path):
    layers = [{"name": "base", "fill": {"basecolor": [1, 1, 1]}},
              {"name": "ground", "fill": {"basecolor": [0, 0, 0]},
               "mask": {"source": "preset", "name": "ground_dirt"}}]
    _, out = run_recipe(big_maps, layers, tmp_path, wear="medium", material_rules={})
    dark = 1.0 - load(out / "basecolor.png")[..., 0]
    up = load(big_maps / "position.png")[..., 1] * 3.0
    valid = load(big_maps / "position.png").sum(axis=2) > 0
    assert dark[valid & (up < 0.3)].mean() > 0.4
    assert dark[valid & (up > 1.5)].mean() < 0.02, "a 3 m tall box is not dirty to the roof"


# ------------------------------------------------------------------ wear intensity

def test_intensity_levels_are_ordered():
    rng = np.random.default_rng(3)
    mask = (vtd_image.fbm3(rng.random((128, 128, 3)).astype(np.float32), 3.0, 3, 0.5, 1, None) > 0.6)
    mask = layer_composite.box_blur(mask.astype(np.float32), 2)
    blur = lambda m, px: layer_composite.box_blur(m, max(1, int(px)))  # noqa: E731
    noise = lambda: np.full(mask.shape, 0.7, np.float32)  # noqa: E731
    cover = {level: vtd_regions.apply_intensity(mask, vtd_regions.intensity_value(level), blur, noise).mean()
             for level in ("none", "light", "medium", "heavy")}
    assert cover["none"] == 0.0
    assert cover["light"] < cover["medium"] < cover["heavy"]
    assert np.array_equal(vtd_regions.apply_intensity(mask, 0.5, blur, noise), mask)


# ------------------------------------------------------------------ decals and preview

def test_decal_lands_on_the_facing_side_only(big_maps, tmp_path):
    decal = tmp_path / "square.png"
    Image.new("RGBA", (64, 64), (0, 0, 0, 255)).save(decal)
    layers = [{"name": "base", "fill": {"basecolor": [1, 1, 1]}},
              {"name": "sticker", "decal": {"image": str(decal), "at": [0.5, 0.5, 0.0],
                                            "normal": [0, 0, -1], "size_m": 0.8}}]
    _, out = run_recipe(big_maps, layers, tmp_path)
    color = load(out / "basecolor.png")[..., 0]
    normals = load(big_maps / "world_space_normals.png") * 2.0 - 1.0
    hit = color < 0.5
    assert hit.sum() > 20
    assert (normals[hit][:, 2] < -0.9).all(), "the decal stays on the face it points at"


def test_preview_writes_a_sheet(big_maps, tmp_path):
    recipe = {"size": SIZE, "maps": str(big_maps), "layers": [
        {"name": "base", "fill": {"basecolor": [0.8, 0.6, 0.1]}},
        {"name": "edges", "fill": {"basecolor": [0.3, 0.3, 0.3]}, "mask": {"source": "preset", "name": "edge_chips"}},
        {"name": "dust", "fill": {"basecolor": [0.6, 0.6, 0.6]}, "mask": {"source": "preset", "name": "top_dust"}}]}
    path = tmp_path / "recipe.json"
    path.write_text(json.dumps(recipe))
    subprocess.run([sys.executable, str(TOOLS / "layer_composite.py"), str(path), "--out", str(tmp_path / "p"),
                    "--preview", "128", "--until", "edges"], check=True, capture_output=True)
    sheet = Image.open(tmp_path / "p" / "preview_sheet.png")
    assert sheet.size[0] >= 128 * 2  # base and edges, dust skipped by --until
    assert (tmp_path / "p" / "basecolor.png").is_file()


def test_color_ids_classify_and_match():
    """Texture sets named after the mesh (TS_Body) carry their materials as color ids."""
    rod = {"object": "SM_Boom", "material": "TS_Attachment", "id_color": "#dadddf"}
    lens = {"object": "SM_Upper", "material": "TS_Body", "id_color": "#8d0202"}
    hose = {"object": "SM_EX_Hoses", "material": "TS_Hoses", "id_color": "#3c3f42"}
    assert vtd_regions.classify(rod)[0] == "chrome"
    assert vtd_regions.classify(lens)[0] == "lens"
    assert vtd_regions._matches(hose, "*Hoses*#3c3f42")
    assert vtd_regions._matches(hose, "#3c3f42")
    assert vtd_regions._matches(hose, "TS_Hoses#3c3f42")
    assert not vtd_regions._matches(hose, "*#000000")
    assert not vtd_regions._matches(rod, "*Hoses*")


# ------------------------------------------------------------------ microsurface

def relief(out: Path) -> float:
    """Spread of the 16-bit height map: the relief that ends up in the normal map."""
    return float(np.asarray(Image.open(out / "height.png"), np.float32).std())


def test_scratches_stay_out_of_the_normal_map(small_maps, tmp_path):
    """Use scratches are roughness and color only (library/microsurface.json)."""
    layers = [{"name": "paint", "fill": {"basecolor": [0.6, 0.5, 0.1], "roughness": 0.4}},
              {"name": "scratches", "material": "steel_bare", "effect": "scratches",
               "mask": {"source": "noise", "scale": 4, "levels": [0.3, 0.6]}}]
    _, out = run_recipe(small_maps, layers, tmp_path / "default", wear="medium")
    _, raw = run_recipe(small_maps, layers, tmp_path / "raw", wear="medium", microsurface=False)
    assert relief(out) < 1.0  # flat as the fill below
    assert relief(raw) > 50.0  # the material's own brushing and scratch relief
    assert not np.allclose(load(out / "roughness.png"), 0.4, atol=0.01)  # still visible in roughness


def test_smooth_materials_get_less_relief(small_maps, tmp_path):
    layers = [{"name": "plastic", "material": "plastic", "params": {"scuffs": 0.5}}]
    _, smooth = run_recipe(small_maps, layers, tmp_path / "default")
    _, raw = run_recipe(small_maps, layers, tmp_path / "raw", microsurface=False)
    assert relief(smooth) < 0.25 * relief(raw)


# ------------------------------------------------------------------ anchors, blend modes, height blend
def test_layer_anchor_reads_an_earlier_layer(small_maps, tmp_path):
    """"layer:<name>" gives the final mask of a layer above: dirt sits only in the chips."""
    layers = [
        {"name": "paint", "fill": {"basecolor": [0.2, 0.4, 0.8], "roughness": 0.4}},
        {"name": "chips", "fill": {"basecolor": [0.6, 0.6, 0.6], "roughness": 0.3},
         "mask": {"source": "noise", "scale": 4, "levels": [0.55, 0.6]}},
        {"name": "dirt_in_chips", "fill": {"basecolor": [0.1, 0.05, 0.0], "roughness": 0.9},
         "mask": {"source": "layer:chips"}},
    ]
    _, out = run_recipe(small_maps, layers, tmp_path)
    color = load(out / "basecolor.png")
    blue = color[..., 2] > 0.6
    dark = color[..., 0] < 0.15
    assert blue.sum() > 100 and dark.sum() > 100
    assert not (blue & dark).any(), "the dirt only lands where the chips were painted"


def test_anchor_must_name_an_earlier_layer(small_maps, tmp_path):
    layers = [{"name": "paint", "fill": {"basecolor": [0.5, 0.5, 0.5]}},
              {"name": "dirt", "fill": {"basecolor": [0.1, 0.1, 0.1]}, "mask": {"source": "layer:later"}},
              {"name": "later", "fill": {"basecolor": [0.9, 0.9, 0.9]}}]
    with pytest.raises(subprocess.CalledProcessError) as error:
        run_recipe(small_maps, layers, tmp_path)
    assert "no layer of that name above" in error.value.stderr + error.value.stdout


def test_blend_modes_per_channel(small_maps, tmp_path):
    layers = [{"name": "paint", "fill": {"basecolor": [0.8, 0.8, 0.8], "roughness": 0.4, "metallic": 0.0}},
              {"name": "tint", "fill": {"basecolor": [0.5, 0.5, 0.5], "roughness": 0.7, "metallic": 1.0},
               "blend": {"basecolor": "multiply", "roughness": "add", "metallic": "none"}}]
    _, out = run_recipe(small_maps, layers, tmp_path)
    color = load(out / "basecolor.png")[..., 0]
    rough = load(out / "roughness.png")
    metal = load(out / "metallic.png")
    inside = load(small_maps / "island.png") > 0 if (small_maps / "island.png").is_file() else np.ones_like(rough, bool)
    if inside.ndim == 3:
        inside = inside[..., 0]
    assert abs(float(np.median(color[inside])) - 0.4) < 0.03, "multiply: 0.8 x 0.5"
    assert abs(float(np.median(rough[inside])) - 0.6) < 0.03, "add around 0.5: 0.4 + 0.2"
    assert float(metal[inside].max()) < 0.02, "none leaves the channel alone"


def test_unknown_blend_mode_is_refused(small_maps, tmp_path):
    layers = [{"name": "paint", "fill": {"basecolor": [0.5, 0.5, 0.5]}, "blend": "dodge"}]
    with pytest.raises(subprocess.CalledProcessError):
        run_recipe(small_maps, layers, tmp_path)


def test_height_blend_fills_the_low_parts():
    below = np.linspace(0.0, 1.0, 101, dtype=np.float32)[None, :].repeat(4, 0)
    fill = layer_composite.height_blend(None, below, {"level": 0.5, "contrast": 1.0})
    assert fill[0, :45].min() > 0.99 and fill[0, 55:].max() < 0.01
    soft = layer_composite.height_blend(None, below, {"level": 0.5, "contrast": 0.0})
    ramp = soft[0, 46:55]
    assert 0.05 < ramp.min() < 0.5 < ramp.max() < 0.95, "contrast 0 keeps a soft ramp 0.1 high"
    top = layer_composite.height_blend(None, below, {"level": 0.5, "contrast": 1.0, "invert": True})
    assert top[0, 60:].min() > 0.99, "invert keeps the high parts"


# ------------------------------------------------------------------ crease lines (rule 38)

def test_crease_traces_the_step_not_the_dents(tmp_path):
    """Vini, 18/12 (jerrycan): cavity dirt must trace the crease of a stamped groove as a thin
    line, not fill blotches. The "crease" source finds a step (concave foot beside a convex
    ridge, as a 2K bake draws a stamped groove wall) and leaves round dents and grain alone."""
    size = 2048
    maps = tmp_path / "maps"
    synthetic_maps.build(maps, size, (1.0, 1.0, 1.0), 0.003)
    pad = max(2, size // 64)
    w = size // 3 - 2 * pad
    x0 = y0 = pad
    curv = np.asarray(layer_composite.load(maps / "curvature.png", False), np.float64)
    curv = curv[..., 0] if curv.ndim == 3 else curv
    rng = np.random.default_rng(5)
    line_x = x0 + w // 2
    yy, xx = np.mgrid[0:size, 0:size]
    rows = (yy > y0 + w // 8) & (yy < y0 + w - w // 8)
    step = -0.15 * np.exp(-(xx - (line_x - 4)) ** 2 / 4.5) + 0.15 * np.exp(-(xx - (line_x + 4)) ** 2 / 4.5)
    curv += step * rows
    for _ in range(40):  # round dents away from the line
        cx = int(rng.integers(x0 + 30, x0 + w - 30))
        cy = int(rng.integers(y0 + 30, y0 + w - 30))
        if abs(cx - line_x) < 60:
            continue
        curv -= 0.12 * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * 3.0 ** 2))
    curv[y0:y0 + w, x0:x0 + w] += rng.normal(0.0, 0.01, (w, w))
    synthetic_maps.write_png16(maps / "curvature.png", np.repeat(np.clip(curv, 0, 1)[..., None], 3, axis=2))
    ctx, _ = layer_composite.build_context({"maps": str(maps)}, tmp_path, tmp_path / "work", size)
    crease = ctx.crease({"width": 1})
    inner = np.zeros((size, size), bool)
    inner[y0 + w // 8 + 40:y0 + w - w // 8 - 40, x0 + 30:x0 + w - 30] = True
    band = crease[inner & (np.abs(xx - line_x) <= 8)].reshape(-1, 17)
    assert (band.max(1) > 0.5).mean() > 0.9, "the step is traced end to end"
    away = inner & (np.abs(xx - line_x) > 24)
    assert (crease[away] > 0.5).mean() < 0.005, "dents and grain stay clean"


@pytest.mark.parametrize("bend", [0.12, -0.12])
def test_the_border_of_a_wide_curve_is_no_crease(tmp_path, bend):
    # The flat strip beside a rounded edge lies "below" the edge: the stool got a row of smudges down the middle of every leg.
    size = 1024
    maps = tmp_path / "maps"
    synthetic_maps.build(maps, size, (1.0, 1.0, 1.0), 0.003)
    pad = max(2, size // 64)
    w = size // 3 - 2 * pad
    yy, xx = np.mgrid[0:size, 0:size]
    band = np.clip((30 - np.abs(xx - (pad + w // 2))) / 3 + 0.5, 0, 1)  # 60 texels wide with soft borders
    inside = (yy >= pad) & (yy < pad + w) & (xx >= pad) & (xx < pad + w)
    curv = np.where(inside, 0.5 + bend * band, 0.5)
    synthetic_maps.write_png16(maps / "curvature.png", np.repeat(curv[..., None], 3, axis=2))
    ctx, _ = layer_composite.build_context({"maps": str(maps)}, tmp_path, tmp_path / "work", size)
    flat = inside & (band == 0)
    for side in ("step", "concave", "convex", "both"):
        assert ctx.crease({"width": 1, "side": side})[flat].max() < 0.05, side
    assert bend > 0 and ctx.crease({"width": 1})[inside].max() < 0.05 or bend < 0, "a rounded edge has no foot"


def test_brass_ages_without_large_blotches(small_maps, tmp_path):
    # Rule 48 (Poly Haven brass pot, 20/12): the old brass drew its tarnish as object-scale noise,
    # olive-brown camouflage blotches (large-scale L* std 4.8 on this box); real aged brass varies
    # in a low-contrast two-tone mottle with its detail at the fine scale (new: 1.8).
    import vtd_reference
    _, out = run_recipe(small_maps, [{"name": "b", "material": "brass"}], tmp_path)
    rgb = np.asarray(Image.open(out / "basecolor.png").convert("RGB"), np.float32) / 255.0
    L = vtd_reference.srgb_to_lab(rgb.reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
    covered = np.asarray(Image.open(small_maps / "position.png").convert("RGB")).sum(-1) > 0
    large = vtd_reference.box(L, 8)
    assert float(np.std(large[covered])) < 3.0


def test_ceramic_stains_come_from_above(small_maps, tmp_path):
    # Rule 50 (Poly Haven ceramic pot, 21/12): the body is pale and calm low down and stained high
    # up, where spills from the rim and the hands at the handles run down. The stains of
    # ceramic_glazed follow the part's own height ("height" source with "per": "part").
    import vtd_reference
    calm = {"flow": 0, "tone": 0, "pool": 0, "breaks": 0, "rings": 0, "crazing": 0, "specks": 0}
    _, out = run_recipe(small_maps, [{"name": "c", "material": "ceramic_glazed",
                                      "params": dict(calm, stains=1.0)}], tmp_path)
    rgb = np.asarray(Image.open(out / "basecolor.png").convert("RGB"), np.float32) / 255.0
    L = vtd_reference.srgb_to_lab(rgb.reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
    pos = np.asarray(Image.open(small_maps / "position.png").convert("RGB"), np.float32) / 255.0
    covered = pos.sum(-1) > 0
    up = pos[..., 1]
    low, high = covered & (up < 0.25), covered & (up > 0.75)
    assert float(L[high].mean()) < float(L[low].mean()) - 2.0


def test_height_per_part_spans_each_part(small_maps, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    regions = vtd_regions.Regions(small_maps, SIZE, None, None)
    if not regions.available:
        pytest.skip("synthetic maps have no material_id.png")
    ctx = layer_composite.MaskContext(tmp_path, small_maps, SIZE, work, (1.2, 0.8, 0.6), regions=regions)
    mask = ctx.evaluate({"source": "height", "per": "part", "full": 0.0, "zero": 1.0, "wobble": 0})
    _, valid = ctx.position()
    checked = 0
    for label in np.unique(regions.ids[valid]):
        sel = valid & (regions.ids == label)
        if sel.sum() < 200:
            continue
        # every part reaches (nearly) both ends of the band, whatever its height in the object
        assert float(mask[sel].max()) > 0.9 and float(mask[sel].min()) < 0.1
        checked += 1
    assert checked >= 2
