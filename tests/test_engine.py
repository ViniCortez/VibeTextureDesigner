"""Tests of the compositing engine: what a layer does to every channel, scans, noise, the gutter,
input and output files, the cache. In process and at small sizes, so the whole file takes seconds.

Run from the repo root:  python -m pytest tests -q
"""

from __future__ import annotations

import json
import shutil
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import layer_composite as lc  # noqa: E402
import synthetic_maps  # noqa: E402
import vtd_fast  # noqa: E402
import vtd_form  # noqa: E402
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402
import vtd_morph  # noqa: E402
import vtd_spectrum  # noqa: E402

GREY = {"name": "base", "effect": "base", "fill": {"basecolor": [0.5, 0.5, 0.5], "roughness": 0.5, "height": 0.5}}
UP, DOWN, SIDE = (0.0, 1.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)


# ------------------------------------------------------------------ stand-ins for baked maps
def plate(folder: Path, size: int = 128, meters: float = 0.128, normal=UP, height: float = 0.5, box=None) -> Path:
    """A flat square that fills its UV space."""
    folder.mkdir(parents=True, exist_ok=True)
    v, u = (np.mgrid[0:size, 0:size] + 0.5) / size
    level = np.full_like(u, height)
    position = np.stack([u, 1.0 - v, level] if normal == SIDE else [u, level, v], axis=2)
    vtd_image.write_png16(folder / "position.png", position.astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png",
                          np.broadcast_to(np.float32(normal) * 0.5 + 0.5, (size, size, 3)).astype(np.float32))
    one = np.zeros((size, size, 3), np.uint8)
    one[..., 0] = 1
    Image.fromarray(one).save(folder / "island.png")
    box = box or ([meters, meters, 0.02] if normal == SIDE else [meters, 0.02, meters])
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": box}))
    return folder


@pytest.fixture(scope="module")
def flat(tmp_path_factory):
    return plate(tmp_path_factory.mktemp("flat") / "maps")


@pytest.fixture(scope="module")
def box(tmp_path_factory):
    """A box of six islands with empty space between them."""
    out = tmp_path_factory.mktemp("box") / "maps"
    synthetic_maps.build(out, 192, (0.3, 0.3, 0.3), 0.004)
    return out


def compose(maps: Path, layers: list, work: Path, size: int = 128, **recipe):
    """(final maps, context, report) of a recipe, in process."""
    recipe = {"size": size, "maps": str(maps), "wear": "medium", "layers": layers, **recipe}
    folder = work / "work"
    folder.mkdir(parents=True, exist_ok=True)
    ctx, story = lc.build_context(recipe, work, folder, size)
    result, report = lc.composite_layers(layers, ctx, work, folder, size, None, story)
    return lc.finish(result, recipe, work, ctx, size), ctx, report


def scan(folder: Path, size: int = 64, seed: int = 0, bumps: float = 1.0) -> Path:
    """A tileable texture set whose detail goes down to one texel."""
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    grain = rng.random((size, size)).astype(np.float32)
    grain = 0.5 * grain + 0.5 * (grain + np.roll(grain, 1, 0) + np.roll(grain, 1, 1) + np.roll(grain, -1, 1)) / 4
    Image.fromarray((np.repeat(grain[..., None], 3, 2) * 255).astype(np.uint8)).save(folder / "basecolor.png")
    Image.fromarray((grain * 255).astype(np.uint8)).save(folder / "roughness.png")
    slope = lc.normal_from_height(grain * bumps, 1.0)
    vtd_image.write_png16(folder / "normal.png", (slope * 0.5 + 0.5).astype(np.float32))
    return folder


def finest(image: np.ndarray) -> float:
    """Spread of the differences between neighbouring texels: what a blur takes away first."""
    return float(np.diff(image, axis=1).std())


# ------------------------------------------------------------------ what a layer does to the channels
def test_adjust_and_fill_in_one_layer_both_count(flat, tmp_path):
    layer = {"name": "crease", "effect": "base", "height_edge": "sharp", "adjust": {"brightness": -0.2, "roughness": 0.2},
             "fill": {"height": 0.3, "roughness": 0.9},
             "mask": {"source": "map:position", "channel": "r", "wobble": 0, "levels": [0.499, 0.501]}}
    maps, _, _ = compose(flat, [GREY, layer], tmp_path)
    left, right = (slice(8, -8), slice(4, 56)), (slice(8, -8), slice(72, 124))
    assert np.allclose(maps["basecolor"][left], 0.5, atol=1e-3) and np.allclose(maps["basecolor"][right], 0.3, atol=1e-3)
    assert np.allclose(maps["height"][right], 0.3, atol=1e-3)
    assert np.allclose(maps["roughness"][right], 0.9, atol=1e-3), "the fill's own channel wins over the adjust"
    assert np.abs(maps["normal"][8:-8, 60:68, 0]).max() > 0.1, "the step reaches the normal map"


def test_a_film_keeps_the_relief_below(flat, tmp_path):
    base = {"name": "cloth", "effect": "base", "textures": str(scan(tmp_path / "scan")), "tile": 2}
    film = {"name": "dirt", "effect": "dirt", "fill": {"basecolor": [0.2, 0.15, 0.1], "roughness": 0.9}, "opacity": 0.9}
    bare, _, _ = compose(flat, [base], tmp_path / "a")
    dirty, _, _ = compose(flat, [base, film], tmp_path / "b")
    assert np.array_equal(bare["normal"], dirty["normal"])
    paint = {"name": "paint", "effect": "base", "fill": {"basecolor": [0.2, 0.15, 0.1], "height": 0.6}}
    painted, _, _ = compose(flat, [base, paint], tmp_path / "c")
    assert np.abs(painted["normal"][..., :2]).max() < 1e-3, "a fill with a height is a new surface"


def test_a_layer_switched_off_costs_no_mask(flat, tmp_path, monkeypatch):
    """A material switches a feature off with "opacity": 0. Its mask was worked out all the same."""
    asked = []
    plain = lc.layer_mask
    monkeypatch.setattr(lc, "layer_mask", lambda layer, *rest: asked.append(layer["name"]) or plain(layer, *rest))
    off = {"name": "stain", "effect": "stains", "opacity": 0, "fill": {"basecolor": [0.1, 0.0, 0.0]},
           "mask": {"source": "noise", "scale": 5}}
    halo = {"name": "halo", "effect": "stains", "fill": {"basecolor": [0.0, 0.9, 0.0]}, "mask": {"source": "layer:stain"}}
    final, ctx, report = compose(flat, [GREY, off, halo], tmp_path)
    assert "stain" not in asked and "halo" in asked
    assert report[1]["coverage"] == 0.0
    alone, *_ = compose(flat, [GREY], tmp_path / "alone")
    assert np.array_equal(final["basecolor"], alone["basecolor"])  # nothing painted, nothing for the halo to follow


def test_relief_of_a_fill_is_its_step(flat, tmp_path):
    def step(**keys):
        layer = {"name": "crust", "effect": "base", "fill": {"height": 0.7}, **keys}
        return float(compose(flat, [GREY, layer], tmp_path / str(len(keys)), recipe=1)[0]["height"][64, 64])
    assert step() == pytest.approx(0.7, abs=1e-3) and step(relief=0.25) == pytest.approx(0.55, abs=1e-3)


@pytest.mark.parametrize("size", (128, 256))
def test_a_step_in_millimeters_is_as_deep_at_every_size(tmp_path, size):
    maps = plate(tmp_path / "maps", size, 0.128)
    half = np.zeros((size, size, 3), np.float32)
    half[:, size // 2:] = 1.0
    vtd_image.write_png16(tmp_path / "half.png", half)
    bare = {"name": "bare", "effect": "chips", "fill": {"height": 0.9}, "relief": 1, "step_mm": -0.6, "height_edge": "sharp", "mask": str(tmp_path / "half.png"), "crisp": 0}
    x = compose(maps, [GREY, bare], tmp_path, size)[0]["normal"][size // 2]
    drop = np.abs(x[size // 2 - 6:size // 2 + 6, 0] / x[size // 2 - 6:size // 2 + 6, 2]).sum() * 128 / size
    assert drop == pytest.approx(0.6, rel=0.1), "the slopes across the step add up to its height, whatever the fill's own height"


def test_the_grain_of_a_film_stays_out_of_the_height(flat, tmp_path):
    film = {"name": "dirt", "effect": "dirt", "fill": {"basecolor": [0.2, 0.15, 0.1]},
            "detail": {"source": "grunge", "name": "texel_grain", "color": 0.3, "height": 0.05}}
    height = lambda layer, name: float(compose(flat, [GREY, layer], tmp_path / name)[0]["height"].std())
    assert height(film, "a") == 0.0
    assert height({**film, "relief": 1.0}, "b") > 0.01, "a relief on the layer asks for it"
    assert height({**film, "fill": {**film["fill"], "height": 0.5}}, "c") > 0.01, "so does a height"


def lean(maps: dict) -> np.ndarray:
    """How steep the normal map says the surface is, as rise over run."""
    x, y, z = np.moveaxis(maps["normal"], 2, 0)
    return np.hypot(x, y) / z


def test_a_detail_in_millimeters_is_as_deep_as_it_says_and_as_fine_as_a_texel(tmp_path):
    line = np.zeros((128, 128, 3), np.float32)
    line[:, 40] = 1.0  # one texel of 1 mm
    vtd_image.write_png16(tmp_path / "line.png", line)
    maps = plate(tmp_path / "maps")
    cut = lambda **swing: compose(maps, [{**GREY, "detail": {"source": "line.png", **swing}}], tmp_path)[0]
    deep = cut(depth_mm=0.5)
    assert lean(deep)[:, 39:41] == pytest.approx(0.5, abs=0.01), "half a millimeter over a millimeter"
    assert lean(deep)[:, [38, 41, 42]].max() < 0.01, "a line of one texel has two sides, and nothing beside them"
    assert deep["normal"][64, 39, 0] < 0 < deep["normal"][64, 40, 0], "raised: it leans away on both sides"
    assert np.ptp(deep["height"]) < 1e-3, "height.png does not carry it"
    wide = lean(cut(height=0.02))
    assert wide[64, [39, 41]].min() > 100 * wide[64, 40], "a height looks two texels apart and leaves the line itself flat"


def test_a_fine_relief_stops_at_the_border_of_an_island():
    relief, labels = np.zeros((32, 32), np.float32), np.ones((32, 32), np.int32)
    relief[:, 16:], labels[:, 16:] = 5.0, 2
    assert np.abs(lc.fine_normal(relief, labels)[..., :2]).max() == 0.0
    assert np.abs(lc.fine_normal(relief, None)[..., :2]).max() > 0.9
    assert np.abs(lc.fine_normal(np.where(labels == 1, relief, 0) + np.eye(32, dtype=np.float32), labels)[:, 15:17, 0]).max() < 0.8


def test_a_smoothed_base_normal_keeps_the_folds_and_loses_the_grain(flat, tmp_path):
    along = np.arange(128)[None].repeat(128, 0)
    slope = 0.15 * np.sin(2 * np.pi * along / 64) + 0.3 * np.where(along % 2, 1, -1)
    normal = np.stack([-slope, np.zeros_like(slope), np.ones_like(slope)], axis=2)
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    vtd_image.write_png16(tmp_path / "own.png", (normal * 0.5 + 0.5).astype(np.float32))
    kept = {smooth: compose(flat, [GREY], tmp_path, base_normal={"file": "own.png", "smooth": smooth})[0]["normal"][64, 8:120, 0] for smooth in (0, 48)}
    assert np.abs(np.diff(kept[0])).mean() > 0.4 > 0.02 > np.abs(np.diff(kept[48])).mean()
    assert np.corrcoef(-kept[48], np.sin(2 * np.pi * along[0, 8:120] / 64))[0, 1] > 0.9 and np.ptp(kept[48]) > 0.12


@pytest.mark.parametrize("direction", ["down", "around"])
def test_folds_are_soft_waves_along_their_direction(direction):
    meters, normals = sheet(256, 0.002, SIDE)
    field = vtd_grunge.generate("folds", meters, np.ones((256, 256), bool), {"direction": direction, "slant": 0, "seed": 3}, normals=normals, style="natural")
    assert field.mean() == pytest.approx(0.5, abs=0.08) and field.std() > 0.05
    down, across = (np.abs(np.diff(field, axis=axis)).mean() for axis in (0, 1))
    assert (across > 1.4 * down) if direction == "down" else (down > 1.4 * across)
    assert max(np.abs(np.diff(field, 2, axis=axis)).max() for axis in (0, 1)) < 0.04, "no edge or kink anywhere"


def test_the_fine_relief_of_a_film_is_left_out(flat, tmp_path):
    film = {"name": "dirt", "effect": "dirt", "fill": {"basecolor": [0.2, 0.15, 0.1]},
            "detail": {"source": "grunge", "name": "texel_grain", "color": 0.3, "depth_mm": 0.5}}
    assert lean(compose(flat, [GREY, film], tmp_path / "a")[0]).max() < 0.02
    assert lean(compose(flat, [GREY, {**film, "relief": 1.0}], tmp_path / "b")[0]).mean() > 0.05


def test_contrast_turns_around_the_part_not_the_picture(box, tmp_path):
    even = {**GREY, "fill": {**GREY["fill"], "basecolor": [0.1, 0.1, 0.1]}}
    maps, ctx, _ = compose(box, [even, {"name": "calm", "effect": "base", "adjust": {"contrast": -0.5}}], tmp_path, 192)
    assert np.allclose(maps["basecolor"][ctx.labels() > 0], 0.1, atol=2e-3)


def test_detail_keeps_the_mean_color(box, tmp_path):
    grain = {**GREY, "detail": {"source": "grunge", "name": "mottle", "color": 0.4, "roughness": 0.2}}
    maps, ctx, _ = compose(box, [grain], tmp_path, 192)
    on_mesh = ctx.labels() > 0
    assert on_mesh.mean() < 0.9  # a loose layout: its empty space used to pull the mean
    assert maps["basecolor"][on_mesh].mean() == pytest.approx(0.5, abs=0.01)
    assert maps["roughness"][on_mesh].mean() == pytest.approx(0.5, abs=0.01)


# ------------------------------------------------------------------ scans
@pytest.mark.parametrize("tile", [1, 2, 3, 5, 7, 1.8, [4, 1]])
def test_scans_keep_their_finest_detail(flat, tmp_path, tile):
    folder = scan(tmp_path / "scan", 64)
    maps, _, _ = compose(flat, [{"name": "s", "effect": "base", "textures": str(folder), "tile": tile}], tmp_path)
    source = vtd_image.read_float(folder / "basecolor.png", False)
    if np.max(tile) < 2:  # enlarged: every texel of the scan shows, spread over almost two
        assert finest(maps["basecolor"][..., 0]) > 0.45 * finest(source)
    else:  # one texel of the shrunk scan per output texel, and no averaging on top
        across, down = (int(round(128 / r)) for r in np.broadcast_to(tile, 2))
        assert finest(maps["basecolor"][..., 0]) > 0.92 * finest(vtd_image.resize_tileable(source, min(down, 64), across))


@pytest.mark.parametrize("tile", [1, 2, 3, 5, 7])
def test_a_tiled_sheet_wraps(tmp_path, tile):
    """Maps that know no mesh are a tileable sheet: its right edge must continue on its left."""
    (tmp_path / "maps").mkdir()
    folder = scan(tmp_path / "scan", 64)
    maps, _, _ = compose(tmp_path / "maps", [{"name": "s", "effect": "base", "textures": str(folder), "tile": tile}], tmp_path)
    for image in (maps["basecolor"][..., 0], maps["normal"][..., 0]):
        for one in (image, image.T):
            steps = np.abs(np.diff(one, axis=1)).mean(0)
            assert np.abs(one[:, 0] - one[:, -1]).mean() < 1.05 * np.quantile(steps, 0.98)
    if 128 % tile == 0:
        assert np.allclose(maps["basecolor"], np.roll(maps["basecolor"], 128 // tile, axis=1), atol=1e-4)


def test_no_line_at_the_repeats(flat, tmp_path):
    """A shrink that filters each border from one side only draws a line at every repeat."""
    y, x = np.mgrid[0:256, 0:256] / 256.0 * 2 * np.pi
    smooth = (0.5 + 0.2 * np.sin(x * 3 + np.sin(y)) * np.cos(y * 2)).astype(np.float32)
    small = vtd_image.resize_tileable(smooth, 32, 32)
    wrapped = np.abs(np.diff(np.concatenate([small, small[:, :2]], axis=1), 2, axis=1)).max(0)
    assert wrapped[-2:].max() < 1.3 * wrapped[:-2].max()


def test_detile_rotate_turns_the_patches(flat, tmp_path):
    folder = str(scan(tmp_path / "scan", 64))
    made = [compose(flat, [{"name": "s", "effect": "base", "textures": folder, "tile": 4, "detile": {"seed": 1, "rotate": turn}}],
                    tmp_path / str(turn))[0]["basecolor"] for turn in (False, True)]
    assert np.abs(made[0] - made[1]).mean() > 0.02
    assert finest(made[1][..., 0]) > 0.7 * finest(made[0][..., 0])


# ------------------------------------------------------------------ the mesh and the space around it
def test_the_gutter_repeats_the_nearest_texel(box, tmp_path):
    edge = {"name": "edge", "effect": "base", "fill": {"basecolor": [0.9, 0.1, 0.1], "metallic": 1.0},
            "mask": {"source": "map:curvature", "levels": [0.55, 0.6]}}
    maps, ctx, _ = compose(box, [GREY, edge], tmp_path, 192)
    labels = ctx.labels()
    rows, cols = np.nonzero((labels[:, 1:-1] == 0) & (labels[:, :-2] > 0) & (labels[:, 2:] == 0))
    assert len(rows)
    for channel in ("basecolor", "metallic", "roughness", "height", "normal"):
        assert np.allclose(maps[channel][rows, cols + 1], maps[channel][rows, cols], atol=1e-6), channel


def test_coverage_map_tells_the_padding_from_the_surface(tmp_path):
    maps = plate(tmp_path / "maps", 64)
    covered = np.zeros((64, 64), np.uint8)
    covered[16:48, 16:48] = 255
    Image.fromarray(covered).save(maps / "coverage.png")
    ctx, _ = lc.build_context({"maps": str(maps), "layers": []}, tmp_path, tmp_path, 64)
    assert np.array_equal(ctx.labels() > 0, covered > 0)


def test_crisp_noise_is_even_on_the_mesh(box, tmp_path):
    ctx, _ = lc.build_context({"maps": str(box), "layers": []}, tmp_path, tmp_path, 192)
    field, on_mesh = lc.crisp_field(ctx), ctx.labels() > 0
    assert abs(field[on_mesh].mean()) < 0.02 and field[on_mesh].std() == pytest.approx(0.42, abs=0.03)
    assert not field[~on_mesh].any()


def test_blur_never_reads_the_neighbour_island(tmp_path):
    maps = plate(tmp_path / "maps", 64)
    island = np.zeros((64, 64, 3), np.uint8)
    island[:, :32, 0], island[:, 32:, 0] = 1, 2
    Image.fromarray(island).save(maps / "island.png")
    ctx, _ = lc.build_context({"maps": str(maps), "layers": []}, tmp_path, tmp_path, 64)
    mask = (island[..., 0] == 1).astype(np.float32)
    assert np.array_equal(ctx.island_blur(mask, 24), mask)


def test_dust_settles_by_the_baked_normals(tmp_path):
    """An inner floor faces up although it lies below the object's centre; the guess had it face down."""
    params = {"source": "grunge", "name": "dust", "settle": 1.0, "seed": 1}
    amount = {}
    for name, normal, height in (("floor", UP, 0.05), ("ceiling", DOWN, 0.95)):
        ctx, _ = lc.build_context({"maps": str(plate(tmp_path / name, 64, normal=normal, height=height)), "layers": []},
                                  tmp_path, tmp_path, 64)
        amount[name] = float(ctx.evaluate(params).mean())
    assert amount["floor"] > 4 * amount["ceiling"]


def test_scratches_have_no_even_dashes():
    """A sine broke every stroke into six or seven equal dashes, a ladder."""
    size, texel = 256, 0.0005
    v, u = np.mgrid[0:size, 0:size] * texel
    meters = np.stack([u, np.zeros_like(u), v], axis=2).astype(np.float32) + 0.1
    field = vtd_grunge.generate("scratches", meters, np.ones((size, size), bool),
                                {"seed": 2, "density": 0.9, "length": 0.05, "direction": 0, "spread": 0},
                                normals=np.broadcast_to(np.float32(UP), meters.shape))
    marks = short_gaps = 0
    for step in np.diff(np.pad(field > 0.2, ((0, 0), (1, 1))).astype(int), axis=1):
        begins, ends = np.flatnonzero(step == 1), np.flatnonzero(step == -1)
        marks, short_gaps = marks + len(begins), short_gaps + int(((begins[1:] - ends[:-1]) < 12).sum())
    assert marks > 20 and short_gaps < 0.2 * marks


# ------------------------------------------------------------------ files
def filtered_png16(path: Path, data: np.ndarray, kind: int) -> None:
    """A 16-bit PNG with row filter `kind`, as image tools write them."""
    h, w = data.shape[:2]
    planes = 1 if data.ndim == 2 else data.shape[2]
    raw = np.frombuffer((data * 65535 + 0.5).astype(">u2").tobytes(), np.uint8).reshape(h, -1).astype(np.int32)
    step = 2 * planes
    left = np.pad(raw, ((0, 0), (step, 0)))[:, :-step]
    up = np.pad(raw, ((1, 0), (0, 0)))[:-1]
    corner = np.pad(left, ((1, 0), (0, 0)))[:-1]
    p = left + up - corner
    da, db, dc = np.abs(p - left), np.abs(p - up), np.abs(p - corner)
    paeth = np.where((da <= db) & (da <= dc), left, np.where(db <= dc, up, corner))
    body = ((raw - {0: 0, 1: left, 2: up, 3: (left + up) // 2, 4: paeth}[kind]) % 256).astype(np.uint8)
    rows = b"".join(bytes([kind]) + row.tobytes() for row in body)

    def chunk(tag, data_):
        return len(data_).to_bytes(4, "big") + tag + data_ + (zlib.crc32(tag + data_) & 0xFFFFFFFF).to_bytes(4, "big")
    header = w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes([16, {1: 0, 3: 2, 4: 6}[planes], 0, 0, 0])
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


@pytest.mark.parametrize("planes", [1, 3, 4])
def test_16_bit_files_are_read_at_full_precision(tmp_path, planes):
    data = np.random.default_rng(planes).random((9, 7, planes) if planes > 1 else (9, 7)).astype(np.float32)
    for kind in range(5):
        filtered_png16(tmp_path / f"{kind}.png", data, kind)
        read = vtd_image.read_float(tmp_path / f"{kind}.png", planes > 1)
        want = data[..., :3] if planes > 1 else data
        assert np.abs(read - want).max() < 1.0 / 65535, f"row filter {kind}"


def test_outputs_are_rounded_not_cut(flat, tmp_path):
    value = 100.0 / 255.0 + 0.9 / 255.0
    maps, _, _ = compose(flat, [{**GREY, "fill": {"basecolor": [value] * 3, "roughness": value}}], tmp_path)
    lc.save_maps(maps, tmp_path)
    assert (np.asarray(Image.open(tmp_path / "basecolor.png")) == 101).all()
    assert (np.asarray(Image.open(tmp_path / "orm.png"))[..., 1] == 101).all()
    normal = vtd_image.read_float(tmp_path / "normal.png", True)
    assert np.abs(normal - [0.5, 0.5, 1.0]).max() < 1.0 / 65535, "a flat normal decodes to flat"


def test_orm_needs_no_binary_and_holds_ao_roughness_metal(flat, tmp_path):
    Image.fromarray(np.full((64, 64), 128, np.uint8)).save(flat / "ao.png")
    layer = {**GREY, "fill": {"basecolor": [0.5] * 3, "roughness": 0.2, "metallic": 1.0}}
    maps, _, _ = compose(flat, [layer], tmp_path, ambient_occlusion=str(flat / "ao.png"))
    lc.save_maps(maps, tmp_path)
    assert np.asarray(Image.open(tmp_path / "orm.png"))[5, 5].tolist() == [128, 51, 255]


def test_a_white_decal_on_white_leaves_no_fringe(tmp_path):
    maps = plate(tmp_path / "maps", 128, normal=SIDE)
    art = np.zeros((32, 32, 4), np.uint8)
    art[8:24, 8:24] = 255  # the transparent rest is black, as image editors save it
    Image.fromarray(art).save(tmp_path / "logo.png")
    white = {**GREY, "fill": {"basecolor": [1.0, 1.0, 1.0], "roughness": 0.5}}
    decal = {"name": "logo", "decal": {"image": str(tmp_path / "logo.png"), "at": [0.5, 0.5, 0.5], "normal": [0, 0, 1], "width_m": 0.08}}
    result, _, report = compose(maps, [white, decal], tmp_path)
    assert report[1]["coverage"] > 0.05
    assert result["basecolor"].min() > 0.995


# ------------------------------------------------------------------ sizes and repeat runs
def test_positions_resize_inside_their_island(box, tmp_path):
    """Averaging two islands puts texels in the middle of the object, where they pick up other masks."""
    ctx, _ = lc.build_context({"maps": str(box), "layers": []}, tmp_path, tmp_path, 96)
    position, valid = ctx.position()
    off_surface = np.minimum(np.abs(position), np.abs(1.0 - position)).min(axis=2)
    assert off_surface[valid].max() < 0.03


@pytest.mark.parametrize("pixels", [1, 2, 4, 7, 12, 30])
def test_blur_width_follows_the_number(pixels):
    spike = np.zeros((257, 257), np.float32)
    spike[128, 128] = 1.0
    blurred = lc.soft_blur(spike, pixels)
    x = np.arange(257) - 128
    spread = np.sqrt((blurred.sum(0) * x ** 2).sum() / blurred.sum())
    r = pixels / 3.0
    assert spread == pytest.approx(np.sqrt(r * (r + 1.0)), rel=0.03)


def test_blur_is_as_wide_at_every_size(tmp_path):
    maps, wide = plate(tmp_path / "maps", 256), {}
    for size in (64, 128, 256):
        ctx, _ = lc.build_context({"maps": str(maps), "layers": []}, tmp_path, tmp_path, size, px_scale=size / 2048)
        half = np.zeros((size, size), np.float32)
        half[:, size // 2:] = 1.0
        profile = ctx.island_blur(half, ctx.px(96))[size // 2]
        wide[size] = float((profile * (1.0 - profile)).sum() / size)
    assert wide[64] == pytest.approx(wide[256], rel=0.12) and wide[128] == pytest.approx(wide[256], rel=0.06)


WORN_BOX = [
    {"name": "paint", "effect": "base", "material": "steel_painted", "detail": {"source": "spectrum", "seed": 3}},
    {"name": "chips", "effect": "chips", "material": "steel_bare", "height_edge": "sharp", "mask": {
        "source": "dissolve", "share": 0.03, "size_m": 0.02,
        "drivers": [{"weight": 2, "mask": {"source": "map:curvature", "levels": [0.55, 0.8]}}]}},
    {"name": "scratches", "effect": "scratches", "fill": {"basecolor": [0.7, 0.7, 0.7], "roughness": 0.3},
     "mask": {"source": "grunge", "name": "scratches", "density": 0.6}},
    {"name": "dirt", "effect": "dirt", "fill": {"basecolor": [0.2, 0.15, 0.1], "roughness": 0.9},
     "detail": {"source": "grunge", "name": "dust", "color": 0.3},
     "mask": {"source": "map:ambient_occlusion", "invert": True, "levels": [0.1, 0.6], "ops": [
         {"op": "multiply", "source": "noise", "size_m": 0.05, "levels": [0.3, 0.7]}]}}]
NEW_LOOK = {"noise_style": "natural", "noise_detail": 0.9, "noise_space": "isotropic", "dirt_soften": {"style": "torn"}, "crisp": 0.4}


@pytest.mark.parametrize("look", [{}, NEW_LOOK], ids=["old", "new"])
def test_two_output_sizes_show_the_same_object(tmp_path, look):
    """A 1K look must show what the 2K result will have: the same marks, in the same places, as much of them."""
    maps, out = tmp_path / "maps", {}
    synthetic_maps.build(maps, 512, (0.3, 0.3, 0.3), 0.004)
    for size in (256, 512):
        out[size], ctx, _ = compose(maps, WORN_BOX, tmp_path / str(size), size, **look)
        on_mesh = ctx.labels() > 0 if size == 256 else on_mesh
    for channel in ("basecolor", "roughness"):
        small = out[256][channel].reshape(256, 256, -1)[on_mesh]
        shrunk = out[512][channel].reshape(256, 2, 256, 2, -1).mean(axis=(1, 3))[on_mesh]
        assert small.mean() == pytest.approx(shrunk.mean(), rel=0.03), channel
        assert np.corrcoef(small.ravel(), shrunk.ravel())[0, 1] > 0.93, channel


@pytest.mark.skipif(not vtd_fast.AVAILABLE, reason="needs numba")
@pytest.mark.parametrize("look", [{}, NEW_LOOK], ids=["old", "new"])
def test_a_whole_recipe_is_the_same_without_numba(box, tmp_path, monkeypatch, look):
    fast, _, _ = compose(box, WORN_BOX, tmp_path / "fast", 192, **look)
    monkeypatch.setattr(vtd_fast, "AVAILABLE", False)
    slow, _, _ = compose(box, WORN_BOX, tmp_path / "slow", 192, **look)
    for channel in fast:
        off = np.abs(fast[channel] - slow[channel])
        assert off.max() < 2e-3 and off.mean() < 1e-5, channel


def test_a_second_run_is_the_same_picture(box, tmp_path):
    layers = [{"name": "m", "effect": "base", "material": "steel_painted"},
              {"name": "rust", "effect": "rust", "fill": {"basecolor": [0.4, 0.2, 0.1], "roughness": 0.9},
               "mask": {"source": "preset", "name": "edge_wear"}}]
    first, _, _ = compose(box, layers, tmp_path, 192)
    second, _, _ = compose(box, layers, tmp_path, 192)  # from the cache
    fresh, _, _ = compose(box, layers, tmp_path / "other", 192)
    for channel in first:
        assert np.array_equal(first[channel], second[channel]) and np.array_equal(first[channel], fresh[channel]), channel


def test_a_broken_cache_file_is_made_again(flat, tmp_path):
    layer = {"name": "n", "effect": "base", "fill": {"basecolor": [0, 0, 0]}, "mask": {"source": "noise", "scale": 5}}
    first, _, _ = compose(flat, [GREY, layer], tmp_path)
    stored = list((tmp_path / "work").glob("noise_*.npy"))
    assert stored
    for file in stored:
        file.write_bytes(file.read_bytes()[:200])  # a run killed while it wrote
    second, _, _ = compose(flat, [GREY, layer], tmp_path)
    assert np.array_equal(first["basecolor"], second["basecolor"])


def test_the_cache_is_named_by_content_and_trimmed(flat, tmp_path, monkeypatch):
    ctx, _ = lc.build_context({"maps": str(flat), "layers": []}, tmp_path, tmp_path, 128)
    name = ctx.key(["noise"])
    monkeypatch.setitem(lc._STAMPS, "code", "other code")
    assert ctx.key(["noise"]) != name
    for i in range(4):
        np.save(tmp_path / f"noise_{i}.npy", np.zeros(300_000, np.uint8))
    monkeypatch.setenv("VTD_CACHE_MB", "0.7")
    lc.trim_cache(tmp_path)
    assert len(list(tmp_path.glob("noise_*.npy"))) == 2


# ------------------------------------------------------------------ noise
@pytest.mark.skipif(not vtd_fast.AVAILABLE, reason="needs numba")
@pytest.mark.parametrize("style", ["classic", "natural"])
def test_numpy_and_compiled_paths_give_the_same_values(box, style, monkeypatch):
    position = vtd_image.read_float(box / "position.png", True)[::2, ::2]
    valid, meters = position.sum(2) > 1e-4, position * np.float32(0.3)

    def everything():
        made = {name: vtd_grunge.generate(name, meters, valid, {"seed": 3}, style=style) for name in vtd_grunge.REGISTRY}
        made["noise source"] = vtd_image.fbm3(position, [20.0, 20.0, 20.0], 5, 0.5, 3, valid)
        return made
    fast = everything()
    monkeypatch.setattr(vtd_fast, "AVAILABLE", False)
    slow = everything()
    for name in fast:
        assert np.array_equal(fast[name], slow[name]), name


@pytest.mark.parametrize("seed", [0, 3])
def test_natural_noise_keeps_the_coverage_of_a_mask(flat, tmp_path, seed):
    """Levels were tuned on the classic noise; another style or more octaves must cover the same share."""
    spec = {"source": "noise", "size_m": 0.02, "octaves": 3, "seed": seed}
    share = {}
    for name, keys in (("classic", {}), ("natural", {"noise_style": "natural"}), ("full", {"noise_detail": 0.9}),
                       ("both", {"noise_style": "natural", "noise_detail": 0.9})):
        ctx, _ = lc.build_context({"maps": str(flat), "layers": [], **keys}, tmp_path, tmp_path, 128)
        field = ctx.evaluate(spec)
        share[name] = [float((field > level).mean()) for level in (0.3, 0.5, 0.7)]
        assert field.min() >= 0.0 and field.max() <= 1.0
    for name in ("natural", "full", "both"):
        assert np.allclose(share[name], share["classic"], atol=0.09), (name, share)
    assert np.allclose(share["both"], share["natural"], atol=0.02), "matched to the same values"


def test_noise_detail_goes_down_to_two_texels(flat, tmp_path):
    spec = {"source": "noise", "size_m": 0.04, "octaves": 2, "seed": 1}
    coarse, fine = (lc.build_context({"maps": str(flat), "layers": [], "noise_detail": keep}, tmp_path, tmp_path, 128)[0].evaluate(spec)
                    for keep in (0.0, 0.9))
    assert finest(fine) > 3 * finest(coarse)


def test_isotropic_noise_is_round_on_a_long_object(tmp_path):
    maps = plate(tmp_path / "maps", 128, normal=SIDE, box=[0.9, 0.3, 0.02])  # the same texels, three times as wide in meters
    stretch = {}
    for space in ("bounds", "isotropic"):
        ctx, _ = lc.build_context({"maps": str(maps), "layers": [], "noise_space": space}, tmp_path, tmp_path, 128)
        field = ctx.evaluate({"source": "noise", "scale": 12, "octaves": 1, "seed": 2})
        across, up = np.abs(np.diff(field, axis=1)).mean() / (0.9 / 128), np.abs(np.diff(field, axis=0)).mean() / (0.3 / 128)
        stretch[space] = up / across  # steepness per meter in the two directions
    assert stretch["bounds"] > 2.2 and stretch["isotropic"] == pytest.approx(1.0, abs=0.35)


def test_natural_cells_do_not_line_up_like_bricks():
    """Sites in the middle of an axis-aligned cell made rows: their distances repeat along the axes."""
    rng = np.random.default_rng(0)
    points = (rng.random((40000, 3)) * [30.0, 30.0, 0.0] + [0.0, 0.0, 0.4]).astype(np.float32)
    lined = {}
    for style in ("classic", "natural"):
        cells = vtd_grunge.styled(style, vtd_grunge.voronoi3, points, 1.0, 1)
        ids, where = np.unique(cells["site_id"], return_index=True)
        # where the walls stand: classic ones gather at the borders of the lattice
        at_wall = points[cells["edge"] < 0.05][:, :2] % 1.0
        lined[style] = np.histogram(at_wall[:, 0], 10, (0, 1))[0].std() / (len(at_wall) / 10)
        assert len(ids) > 500
    assert lined["natural"] < 0.5 * lined["classic"]


@pytest.mark.parametrize("name, params", [("speckle", {"density": 0.8}), ("spots", {}), ("pitting", {"density": 0.9}),
                                          ("splatter", {"density": 1})])
def test_small_marks_sit_in_the_same_places_at_every_size(tmp_path, name, params):
    """Their lattice followed the texel size, so a 1K look showed other flecks than the 2K result."""
    maps = plate(tmp_path / "maps", 1024, 0.6)  # 0.3 mm per texel at 2048
    image = {}
    for size in (512, 1024):
        ctx, _ = lc.build_context({"maps": str(maps), "layers": []}, tmp_path, tmp_path, size)
        image[size] = ctx.evaluate({"source": "grunge", "name": name, "seed": 3, **params})
    shrunk = image[1024].reshape(512, 2, 512, 2).mean(axis=(1, 3))
    assert shrunk.std() > 0.01
    assert np.corrcoef(shrunk.ravel(), image[512].ravel())[0, 1] > 0.85
    assert image[512].mean() == pytest.approx(shrunk.mean(), rel=0.25)


# ------------------------------------------------------------------ leather grain
def sheet(size: int = 320, texel: float = 0.0009, normal=UP) -> tuple[np.ndarray, np.ndarray]:
    """(meters, normals) of a flat piece away from the origin, first axis down the map."""
    down, along = np.mgrid[0:size, 0:size].astype(np.float32) * texel
    still = np.zeros_like(down)
    meters = np.stack([along, still, down] if normal == UP else [along, down, still], axis=2) + np.float32((0.31, 0.12, 0.07))
    return meters, np.broadcast_to(np.float32(normal), meters.shape)


@pytest.mark.parametrize("normal", [UP, SIDE, (0.48, 0.6, 0.64)])
def test_surface_cells_share_the_surface_evenly(normal):
    """A cut through 3D cells has slivers and smeared walls; these lie in the surface."""
    n = np.float32(normal)
    a = np.cross(n, (0.0, 0.0, 1.0) if normal != SIDE else (0.0, 1.0, 0.0))
    a /= np.linalg.norm(a)
    b = np.cross(n, a)
    size, texel, cell = 400, 0.0005, 0.01
    rows, cols = np.mgrid[0:size, 0:size] * texel
    points = (rows[..., None] * a + cols[..., None] * b + 0.2).reshape(-1, 3).astype(np.float32)
    normals = np.broadcast_to(n, points.shape)
    even = vtd_grunge.surface_cells(points, normals, cell, 3)
    ids, areas = np.unique(even["site_id"], return_counts=True)
    assert len(ids) == pytest.approx((size * texel / cell) ** 2, rel=0.35), "about one cell on each cell x cell"
    # an honest distance to the wall: it grows by a meter per meter, whatever the surface faces
    near = even["near"].reshape(size, size)
    steep = np.hypot(np.diff(near, axis=0)[:, :-1], np.diff(near, axis=1)[:-1]) / texel
    assert np.median(steep) == pytest.approx(1.0, abs=0.05) and (steep < 0.5).mean() < 0.08
    assert (even["far"] >= even["near"]).all()
    assert np.abs((even["wall_dir"] * normals).sum(1)).max() < 1e-3, "walls stand upright on the surface"
    # pulled along a: longer that way
    pulled = vtd_grunge.surface_cells(points, normals, cell, 3, pulls=[np.broadcast_to(np.float32(a), points.shape)], stretch=2.0)
    names = pulled["site_id"].reshape(size, size)
    crossings = [(np.diff(names.astype(np.int64), axis=axis) != 0).mean() for axis in (0, 1)]
    assert crossings[1] / crossings[0] == pytest.approx(2.0, rel=0.3)


@pytest.mark.parametrize("normal", [UP, SIDE])
@pytest.mark.parametrize("style", ["classic", "natural"])
def test_the_crevices_of_leather_are_one_net(normal, style):
    """Loose worms and brick courses were the leather of the first round: a hide's crevices join up."""
    meters, normals = sheet(normal=normal)
    crevice, relief, cells = (vtd_grunge.generate("pebble", meters, np.ones(meters.shape[:2], bool), {"size": 0.0056, "seed": 2, "output": o},
                                                  normals=normals, style=style) for o in ("crevice", "relief", "cells"))
    line = crevice > 0.2
    pieces, _ = vtd_morph.label(line)
    assert np.bincount(pieces[line]).max() > 0.97 * line.sum(), "one piece"
    assert 0.3 < line.mean() < 0.55
    closed, count = vtd_morph.label(~line)
    assert count > 0.4 * (320 * 0.0009 / 0.0056) ** 2, "it goes round the cells"
    assert np.corrcoef(crevice.ravel(), relief.ravel())[0, 1] < -0.8 and np.corrcoef(crevice.ravel(), cells.ravel())[0, 1] < -0.5
    # it runs level: walls are crossed more often on the way up than along
    crossed = [(np.diff(line.astype(np.int8), axis=axis) != 0).mean() for axis in (0, 1)]
    assert crossed[0] > 1.15 * crossed[1]


def test_leather_cells_never_get_too_small_to_draw():
    meters, normals = sheet()
    count = {}
    for size in (0.0005, 0.005):
        line = vtd_grunge.generate("pebble", meters, np.ones(meters.shape[:2], bool), {"size": size, "seed": 1}, normals=normals) > 0.3
        count[size] = vtd_morph.label(~line)[1]
    assert count[0.0005] == pytest.approx(count[0.005], rel=0.25), "5 texels of 0.9 mm are 4.5 mm"


# ------------------------------------------------------------------ spectrum
def octaves(image: np.ndarray, count: int = 5) -> np.ndarray:
    """Median spread per octave, as library/spectra.json was measured."""
    size = image.shape[0]
    f = np.fft.fftfreq(size)[:, None] ** 2 + np.fft.rfftfreq(size)[None] ** 2
    wave, before, out = np.fft.rfft2(image), image, []
    for k in range(count):
        blurred = np.fft.irfft2(wave * np.exp(-2 * np.pi ** 2 * f * (0.6 * 2 ** k) ** 2), s=image.shape)
        tiles = ((before - blurred) ** 2).reshape(size // 64, 64, size // 64, 64).mean(axis=(1, 3))
        out.append(np.sqrt(np.median(tiles)))
        before = blurred
    return np.array(out)


@pytest.mark.parametrize("row", ["paint_aged", "brass", "cardboard"])
def test_spectrum_gives_the_measured_detail(tmp_path, row):
    size = 256
    maps = plate(tmp_path / "maps", size, 0.128)
    layer = {**GREY, "detail": {"source": "spectrum", "of": row, "seed": 4, "uneven": 0}}
    # a map of 256 texels stands for 2048 here, so that all octaves of the table fit in
    ctx, _ = lc.build_context({"maps": str(maps), "layers": []}, tmp_path, tmp_path, size)
    made = {"basecolor": np.full((size, size, 3), 0.5, np.float32), "roughness": np.full((size, size), 0.5, np.float32),
            "height": np.full((size, size), 0.5, np.float32)}
    targets = vtd_spectrum.resolve({"of": row}, None)
    vtd_spectrum.apply(made, layer["detail"], ctx, np.ones((size, size), bool))
    shift = 3  # 256 is three octaves coarser than 2048
    want = {c: targets[c][shift:] for c in ("color", "roughness")}
    got = {"color": octaves(vtd_spectrum.to_lab(made["basecolor"])[..., 0]), "roughness": octaves(made["roughness"]) * 100}
    for channel in want:
        assert np.allclose(got[channel][:3], want[channel][:3], rtol=0.25), channel
    light = vtd_spectrum.to_lab(made["basecolor"])[..., 0]
    band = lambda one: (lc.soft_blur(one, 3) - lc.soft_blur(one, 6)).ravel()  # one octave: each channel weighs them its own way
    pairs = np.corrcoef([band(one.astype(np.float32)) for one in (light, made["roughness"], made["height"])])
    assert pairs[0, 1] < -0.4 and pairs[0, 2] > 0.1 and pairs[1, 2] < -0.1, "darker marks are rougher and lower"
    assert light.mean() == pytest.approx(vtd_spectrum.to_lab(np.full(3, 0.5))[0], abs=0.3)


def test_a_surface_ages_from_one_row_to_the_other():
    row = lambda **detail: vtd_spectrum.resolve(detail, None)
    new, old = row(of="paint_new"), row(of="paint_aged")
    half = row(**{"of": "paint_aged", "from": "paint_new", "age": 0.5})
    for channel in ("color", "roughness", "normal"):
        assert np.allclose(half[channel], (new[channel] + old[channel]) / 2, atol=0.03), channel
        assert np.allclose(row(**{"of": "paint_aged", "from": "paint_new", "age": 0})[channel], new[channel])
    split = row(**{"of": "paint_aged", "from": "paint_new", "age": {"color": 0, "roughness": 1, "normal": 0}, "amount": 0.5})
    assert np.allclose(split["color"], new["color"] / 2) and np.allclose(split["roughness"], old["roughness"] / 2)
    both = row(of={"plastic_matte": 1, "plastic_white": 3})
    assert np.allclose(both["color"][:5], ((row(of="plastic_matte")["color"] + 3 * row(of="plastic_white")["color"]) / 4)[:5])
    assert (row(of="paint_aged", mottle=0)["color"][3:] == 0).all() and (row(of="paint_aged", mottle=0)["color"][:3] == old["color"][:3]).all()


def test_spectrum_shares_its_marks_between_sizes(tmp_path):
    maps = plate(tmp_path / "maps", 512, 0.256)
    height = {}
    for size in (256, 512):
        ctx, _ = lc.build_context({"maps": str(maps), "layers": []}, tmp_path, tmp_path, size)
        made = {"height": np.zeros((size, size), np.float32)}
        vtd_spectrum.apply(made, {"source": "spectrum", "of": "leather", "seed": 1, "top_up": False}, ctx, np.ones((size, size), bool))
        height[size] = made["height"]
    shrunk = height[512].reshape(256, 2, 256, 2).mean(axis=(1, 3))
    assert np.corrcoef(shrunk.ravel(), height[256].ravel())[0, 1] > 0.93


def test_spectrum_adds_only_what_is_missing(tmp_path):
    maps = plate(tmp_path / "maps", 256, 0.128)
    once = {"source": "spectrum", "of": "brass", "seed": 4, "uneven": 0}
    one, _, _ = compose(maps, [{**GREY, "detail": [once]}], tmp_path, 256)
    two, _, _ = compose(maps, [{**GREY, "detail": [once, {**once, "seed": 9}]}], tmp_path, 256)
    both, _, _ = compose(maps, [{**GREY, "detail": [once, {**once, "seed": 9, "top_up": False}]}], tmp_path, 256)
    assert two["roughness"].std() < 1.1 * one["roughness"].std() < 0.9 * both["roughness"].std()


def swings(tmp_path, size=256, **detail) -> tuple[dict, dict]:
    """(what a detail adds to an even beige plate, the maps with it)."""
    ctx, _ = lc.build_context({"maps": str(plate(tmp_path / "maps", size, size * 0.0005)), "layers": []}, tmp_path, tmp_path, size)
    beige = np.broadcast_to(np.float32([0.62, 0.55, 0.42]), (size, size, 3))
    grey = np.full((size, size), 0.5, np.float32)
    made = {"basecolor": beige.copy(), "roughness": grey.copy(), "height": grey.copy()}
    vtd_spectrum.apply(made, {"source": "spectrum", "of": "brass", "seed": 4, "top_up": False, **detail}, ctx, np.ones((size, size), bool))
    lab = vtd_spectrum.to_lab(made["basecolor"])
    start = vtd_spectrum.to_lab(beige[:1, :1])
    chroma = np.hypot(lab[..., 1], lab[..., 2]) - np.hypot(start[..., 1], start[..., 2])
    return {"light": (lab - start)[..., 0], "chroma": chroma, "roughness": made["roughness"] - 0.5, "height": made["height"] - 0.5}, made


def test_grain_gathers_in_places(tmp_path):
    def grain(uneven):
        light = swings(tmp_path, uneven=uneven)[0]["light"].astype(np.float32)
        fine = light - lc.soft_blur(light, 3)
        tiles = np.sort(fine.reshape(16, 16, 16, 16).std(axis=(1, 3)).ravel())
        return light.std(), (fine ** 4).mean() / (fine ** 2).mean() ** 2, tiles[-26:].mean() / tiles[:26].mean()
    even, gathered = grain(0), grain(0.5)
    assert gathered[0] == pytest.approx(even[0], rel=0.2), "as much grain in all"
    assert even[1] < 3.2 and gathered[1] > 4.0, "a few strong marks and much that is calm, as on scanned surfaces"
    assert gathered[2] > 1.5 * even[2]


def test_marks_gather_too(tmp_path):
    """The edge of a stain is frayed here and smooth there; "dissolve" leaves clusters and clean places."""
    ctx, _ = lc.build_context({"maps": str(plate(tmp_path / "maps", 512, 0.256)), "layers": []}, tmp_path, tmp_path, 512)

    def patchy(mask):  # how much the amount differs between places of 64 texels
        return mask.reshape(8, 64, 8, 64).mean(axis=(1, 3)).std() / mask.mean()
    salt, clusters = (ctx.evaluate({"source": "dissolve", "share": 0.04, "size_m": 0.012, "seed": 5, "uneven": u}) for u in (0, 0.6))
    assert salt.mean() == pytest.approx(0.04, rel=0.1) and clusters.mean() == pytest.approx(0.04, rel=0.1)
    assert patchy(clusters) > 1.4 * patchy(salt)

    def edges(detail):  # texels on the outline of a stain
        stain = ctx.evaluate({"source": "noise", "size_m": 0.08, "octaves": 2, "seed": 3, "noise_style": "natural", "noise_detail": detail,
                              "levels": [0.55, 0.6]})
        return stain.mean(), np.abs(np.diff(stain, axis=1))[:, :511].sum(axis=1).reshape(16, 32).sum(axis=1)
    (plain, few), (fine, many) = edges(0), edges(0.9)
    assert fine == pytest.approx(plain, rel=0.05), "the levels still cover the same share"
    assert many.sum() > 3 * few.sum()


def test_spectrum_color_follows_the_pigment(tmp_path):
    for chroma, sign in ((0.8, 1), (-0.8, -1)):
        grain, _ = swings(tmp_path, chroma=chroma, hue=0)
        assert sign * np.corrcoef(grain["light"].ravel(), grain["chroma"].ravel())[0, 1] > 0.9
    free, _ = swings(tmp_path, chroma=0, hue=0.8)
    assert abs(np.corrcoef(free["light"].ravel(), free["chroma"].ravel())[0, 1]) < 0.3
    assert free["chroma"].std() > 0.4 * free["light"].std()


def test_spectrum_marks_stretch_along_a_direction(tmp_path):
    def reach(image, axis):  # how alike texels 4 apart are along an axis
        a, b = (image[:-4], image[4:]) if axis == 0 else (image[:, :-4], image[:, 4:])
        return np.corrcoef(a.ravel(), b.ravel())[0, 1]
    light, _ = swings(tmp_path, stretch=8, direction="x")
    assert reach(light["light"], 1) > 0.5 > 0.25 > reach(light["light"], 0)
    with pytest.raises(SystemExit, match="grain_dir.png"):
        swings(tmp_path, stretch=8)
    with pytest.raises(SystemExit, match="direction"):
        swings(tmp_path, stretch=8, direction="left")
    along = np.zeros((256, 256, 3), np.float32) + 0.5
    along[..., 2] = 1.0  # depth: down the image
    vtd_image.write_png16(tmp_path / "maps" / "grain_dir.png", along)
    grain, _ = swings(tmp_path, of="wood_varnished")
    assert reach(grain["light"], 0) > 0.5 > reach(grain["light"], 1), "varnished wood follows the grain by itself"


def test_spectrum_drifts_along_the_own_hue():
    color = np.repeat([[0.62, 0.5, 0.3]], 4000, axis=0).astype(np.float32)
    drift = np.random.default_rng(1).normal(0, 4, 4000).astype(np.float32)
    before, after = vtd_spectrum.to_lab(color[:1]), vtd_spectrum.to_lab(vtd_spectrum.shift_color(color, None, drift))
    moved = after - before
    assert np.abs(moved[:, 0]).max() < 0.05, "lightness stays"
    hue = np.degrees(np.arctan2(before[0, 2], before[0, 1]))
    along = moved[:, 1:] @ np.array([np.cos(np.radians(hue - 15)), np.sin(np.radians(hue - 15))])
    assert along.std() > 6 * (moved[:, 1:] @ np.array([-np.sin(np.radians(hue - 15)), np.cos(np.radians(hue - 15))])).std()
    grey = vtd_spectrum.to_lab(vtd_spectrum.shift_color(np.full((50, 3), 0.5, np.float32), None, np.full(50, -20.0, np.float32)))
    assert np.hypot(grey[:, 1], grey[:, 2]).max() < 1.0, "a grey stays grey"


def test_spectrum_says_which_rows_there_are(flat, tmp_path):
    with pytest.raises(SystemExit, match="brass"):
        compose(flat, [{**GREY, "detail": {"source": "spectrum"}}], tmp_path)
    with pytest.raises(SystemExit, match="8 numbers"):
        compose(flat, [{**GREY, "detail": {"source": "spectrum", "color": [1, 2]}}], tmp_path)


@pytest.mark.skipif(not vtd_fast.AVAILABLE, reason="needs numba")
@pytest.mark.parametrize("extra", [{}, {"uneven": 0}, {"stretch": 5, "direction": "up", "uneven": 0.7}])
def test_spectrum_is_the_same_without_numba(box, tmp_path, monkeypatch, extra):
    def made():
        maps, _, _ = compose(box, [{**GREY, "detail": {"source": "spectrum", "of": "cardboard", "seed": 2, **extra}}], tmp_path, 192)
        return maps
    fast = made()
    monkeypatch.setattr(vtd_fast, "AVAILABLE", False)
    slow = made()
    for channel in fast:
        assert np.allclose(fast[channel], slow[channel], atol=1e-6), channel


# ------------------------------------------------------------------ new mask sources
def masks(maps: Path, work: Path, size: int = 128, **recipe):
    return lc.build_context({"maps": str(maps), "layers": [], **recipe}, work, work, size)[0]


@pytest.mark.parametrize("share", [0.01, 0.1, 0.4])
def test_dissolve_covers_the_share_it_is_asked_for(box, tmp_path, share):
    ctx = masks(box, tmp_path, 192)
    driver = {"weight": 2.0, "mask": {"source": "map:curvature", "levels": [0.55, 0.6]}}
    for spec in ({}, {"drivers": [driver]}):
        mask = ctx.evaluate({"source": "dissolve", "share": share, "size_m": 0.03, **spec})
        assert (mask[ctx.labels() > 0] > 0.5).mean() == pytest.approx(share, rel=0.08)
    edges = ctx.evaluate(driver["mask"]) > 0.5
    assert mask[edges].mean() > 2 * mask[(ctx.labels() > 0) & ~edges].mean(), "more marks where the driver is"


@pytest.mark.parametrize("weight", [12.0, 40.0, -30.0])
def test_dissolve_takes_drivers_of_any_weight(box, tmp_path, weight):
    # A field beyond 8 was clipped, its cut lay outside, and the mask came out empty.
    ctx = masks(box, tmp_path, 192)
    driver = {"weight": weight, "mask": {"source": "map:position", "channel": "g", "wobble": 0}}
    mask, up = ctx.evaluate({"source": "dissolve", "share": 0.1, "size_m": 0.03, "drivers": [driver]}), ctx.position()[0][..., 1]
    here = ctx.labels() > 0
    assert (mask[here] > 0.5).mean() == pytest.approx(0.1, rel=0.1)
    marked = up[here & (mask > 0.5)].mean()
    assert marked > 0.7 if weight > 0 else marked < 0.3


def test_a_noise_along_the_grain_draws_no_bars_where_the_grain_map_turns(tmp_path):
    # The grain of a wide panel turned over a few centimeters beside its edge: the noise ran together into parallel bars.
    maps = plate(tmp_path / "maps", 192, 0.384)
    turn = np.radians(np.interp(np.arange(192), (90, 100, 110), (0, 45, 90)))  # over 4 cm
    grain = np.zeros((192, 192, 3), np.float32)
    grain[..., 0], grain[..., 2] = np.cos(turn), np.sin(turn)
    Image.fromarray(((grain + 1) * 127.5).round().astype(np.uint8)).save(maps / "grain_dir.png")
    ctx = masks(maps, tmp_path, 192)
    index = np.arange(192 * 192)
    points = vtd_spectrum.squashed(ctx.meters().reshape(-1, 3), 2.0, "grain", ctx, index, True).reshape(192, 192, 3)
    step = np.linalg.norm(np.diff(points, axis=1), axis=2) / 0.002  # how far the noise moves from texel to texel, 1 = as on the surface
    assert np.percentile(step, 99.9) > 1.2 and (step > 1.2).mean() < 0.06, "it jumps at a few joints and keeps its size between them"


def test_a_line_is_as_wide_as_it_says_and_runs_over_the_edge_of_a_box(box, tmp_path):
    ctx = masks(box, tmp_path, 192)
    line = {"source": "line", "points": [[0.5, 1.0, 0.5], [1.0, 1.0, 0.5], [1.0, 0.5, 0.5]], "width_m": 0.06}
    mask, places, here = ctx.evaluate(line), ctx.position()[0], ctx.labels() > 0
    inside = here & (mask > 0.5)
    assert np.ptp(places[inside][:, 2]) * 0.3 == pytest.approx(0.06, abs=0.008)
    x, up = places[..., 0], places[..., 1]
    assert (inside & (up > 0.99) & (x < 0.9)).any() and (inside & (x > 0.99) & (up < 0.7)).any(), "the top and the side"
    thin = ctx.evaluate({**line, "width_m": [0.0, 0.06, 0.06]}) > 0.5
    assert thin.sum() < 0.9 * inside.sum()
    dot = here & (ctx.evaluate({**line, "points": [[1.0, 0.5, 0.5]], "width_m": 0.1}) > 0.5)
    assert np.linalg.norm((places[dot] - [1.0, 0.5, 0.5]) * 0.3, axis=1).max() < 0.054
    torn = ctx.evaluate({**line, "ragged": 1.0}) > 0.5
    assert 0.02 < (torn ^ (mask > 0.5))[here].sum() / inside.sum() < 0.8
    with pytest.raises(SystemExit, match="points"):
        ctx.evaluate({"source": "line"})


def test_flakes_lie_along_a_direction_and_have_straight_walls(tmp_path):
    ctx = masks(plate(tmp_path / "maps", 256, 0.256), tmp_path, 256)
    flakes = {"source": "dissolve", "share": 0.2, "size_m": 0.05, "keep": 0.5, "uneven": 0, "seed": 2}
    walls = lambda m: (float(np.abs(np.diff(m, axis=1)).mean()), float(np.abs(np.diff(m, axis=0)).mean()))  # across x, across depth
    plain, long = (ctx.evaluate({**flakes, **keys}) for keys in ({}, {"stretch": 4, "direction": "x"}))
    assert 0.75 < walls(plain)[0] / walls(plain)[1] < 1.33 and walls(long)[1] > 1.8 * walls(long)[0]
    faceted = ctx.evaluate({**flakes, "stretch": 4, "direction": "x", "facet_m": 0.012})
    assert (faceted > 0.5).mean() == pytest.approx(0.2, abs=0.01)
    field = np.random.default_rng(1).normal(size=256 * 256).astype(np.float32)
    flat = ctx.faceted(field, 0.012, 3, (4, "x"))
    assert flat.mean() == pytest.approx(field.mean(), abs=1e-3) and 300 < len(np.unique(flat)) < 700, "one value per cell of 12 mm, 455 of them"
    with pytest.raises(SystemExit, match="grain_dir.png"):
        ctx.evaluate({**flakes, "stretch": 4})


def test_dissolve_counts_its_share_on_the_layers_own_part(box, tmp_path):
    chips = {"name": "chips", "effect": "chips", "only": {"class": "paint"}, "fill": {"basecolor": [0, 0, 0]},
             "mask": {"source": "dissolve", "share": 0.2, "size_m": 0.02}, "crisp": 0}
    amounts = {}
    for wear in ("light", "medium", "heavy"):
        maps, ctx, _ = compose(box, [{**GREY, "fill": {"basecolor": [1, 1, 1]}}, chips], tmp_path, 192, wear=wear)
        paint = ctx.regions.select({"class": "paint"}) > 0
        assert 0.1 < paint[ctx.labels() > 0].mean() < 1.0
        amounts[wear] = float((maps["basecolor"][paint & (ctx.labels() > 0)][:, 0] < 0.5).mean())
    assert amounts["medium"] == pytest.approx(0.2, abs=0.02)
    assert amounts["light"] == pytest.approx(0.1, abs=0.02) and amounts["heavy"] == pytest.approx(0.53, abs=0.05)


def test_random_gives_one_value_per_thing(box, tmp_path):
    ctx = masks(box, tmp_path, 192)
    labels = ctx.labels()
    for per, groups in (("island", labels), ("part", ctx.regions.ids)):
        field = ctx.evaluate({"source": "random", "per": per, "seed": 3})
        values = [np.unique(field[(groups == g) & (labels > 0)]) for g in np.unique(groups[labels > 0])]
        assert all(len(v) == 1 for v in values) and len({float(v[0]) for v in values}) == len(values), per
    faces = ctx.evaluate({"source": "random", "per": "face", "seed": 3})
    normals = np.rint(ctx.world_normals()[labels > 0]).astype(int)
    body = ctx.regions.ids[labels > 0] == 1
    tones = [faces[labels > 0][body & (normals == n).all(1)] for n in np.unique(normals[body], axis=0)]
    assert max(t.std() for t in tones) < 0.12 < np.std([t.mean() for t in tones]), "even on a face, different between faces"
    assert not np.array_equal(faces, ctx.evaluate({"source": "random", "per": "face", "seed": 4}))


def test_sky_reaches_open_places_only(tmp_path):
    """A floor half under a roof: the normal faces up everywhere, the sky does not."""
    size = 128
    folder = tmp_path / "maps"
    folder.mkdir()
    v, u = (np.mgrid[0:size, 0:size] + 0.5) / size
    position, normal, island = np.zeros((size, size, 3)), np.zeros((size, size, 3)), np.zeros((size, size, 3), np.uint8)
    left, right = u < 0.5, u >= 0.5
    position[left] = np.stack([u * 2, np.full_like(u, 0.05), v], 2)[left]  # the floor, a square meter
    position[right] = np.stack([(u - 0.5), np.full_like(u, 0.25), v], 2)[right]  # a low roof over its half x < 0.5
    normal[:] = UP
    island[left, 0], island[right, 0] = 1, 2
    vtd_image.write_png16(folder / "position.png", position.astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", (normal * 0.5 + 0.5).astype(np.float32))
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [1.0, 1.0, 1.0]}))
    sky = masks(folder, tmp_path, size).evaluate({"source": "map:sky"})
    x = position[..., 0]
    assert sky[left & (x > 0.85)].mean() > 0.9 and sky[left & (x > 0.2) & (x < 0.3)].mean() < 0.1
    assert sky[right & (x > 0.1) & (x < 0.4)].mean() > 0.9, "the roof itself is open"


def test_form_maps_are_made_once_and_again_when_the_bake_changes(box, tmp_path):
    maps = tmp_path / "maps"
    shutil.copytree(box, maps)
    ctx = masks(maps, tmp_path, 192)
    for name in vtd_form.MAPS:
        ctx.evaluate({"source": f"map:{name}"})
        assert (maps / f"{name}.png").is_file()
    wide = ctx.evaluate({"source": "map:curvature_wide"})
    labels, edge = ctx.labels(), vtd_image.read_float(maps / "curvature.png", False) > 0.6
    assert wide[(labels > 0) & edge].mean() > 0.6 and abs(np.median(wide[labels > 0]) - 0.5) < 0.05
    before = (maps / "sky.png").stat().st_mtime_ns
    vtd_form.ensure(maps, "sky")
    assert (maps / "sky.png").stat().st_mtime_ns == before
    normals = vtd_image.read_float(maps / "world_space_normals.png", True)
    vtd_image.write_png16(maps / "world_space_normals.png", normals[..., ::-1])
    vtd_form.ensure(maps, "sky")
    assert (maps / "sky.png").stat().st_mtime_ns != before
    Image.fromarray(np.full((8, 8), 200, np.uint8)).save(maps / "shelter.png")
    (maps / vtd_form.NOTE).unlink()
    assert vtd_form.ensure(maps, "shelter").stat().st_size < 200, "a map from elsewhere is left alone"


def box_surface(sides, spacing: float) -> tuple:
    """Points on the six faces of a box and the way each looks."""
    points, normals = [], []
    for axis in range(3):
        others = [np.arange(0.5 * spacing, sides[a], spacing) for a in range(3) if a != axis]
        flat = np.stack(np.meshgrid(*others, indexing="ij"), -1).reshape(-1, 2)
        for end in (0, 1):
            points.append(np.insert(flat, axis, end * sides[axis], axis=1))
            normals.append(np.repeat(np.eye(3)[axis:axis + 1] * (2 * end - 1), len(flat), 0))
    return np.concatenate(points), np.concatenate(normals).astype(np.float32)


@pytest.mark.parametrize("sides, radius", [((0.5, 0.3, 0.2), 0.02), ((9.0, 3.0, 3.0), 0.03), ((40.0, 12.0, 15.0), 0.03)])
def test_the_wide_curvature_of_a_large_object_needs_no_more_memory(monkeypatch, sides, radius):
    # A 9 m machine took 150 s and 6 GB at 256 px: the cells of the grid grew with the object's volume.
    grids, blur = [], vtd_form._box3
    monkeypatch.setattr(vtd_form, "_box3", lambda grid, r: grids.append(grid.size) or blur(grid, r))
    points, normals = box_surface(sides, max(sides) / 120)
    wide = vtd_form.curvature_wide(points, normals, radius)
    assert 0 < max(grids) <= vtd_form.MOST_CELLS and len(grids) == 2 * 4 * 6, "one volume at a time, six ways to look"
    inset = np.sort(np.minimum(points, np.array(sides) - points), 1)[:, 1]  # from a point to the nearest edge of its face
    assert wide[inset < max(sides) / 200].mean() > 0.1, "an edge bulges"
    assert np.abs(wide[inset > 0.12 * max(sides)]).max(initial=0.0) < 0.02, "a face is flat"


def test_a_small_texture_of_a_large_object_has_no_fine_curvature(tmp_path):
    synthetic_maps.build(tmp_path / "maps", 128, (9.0, 3.0, 3.0), 0.04)
    asked = []
    real = vtd_form.curvature_wide
    try:
        vtd_form.curvature_wide = lambda points, normals, radius: asked.append(radius) or real(points, normals, radius)
        vtd_form.make("curvature_wide", tmp_path / "maps")
    finally:
        vtd_form.curvature_wide = real
    assert asked[0] == pytest.approx(3 * vtd_form.Bake(tmp_path / "maps").ctx.texel_m()) and asked[0] > 0.1


def test_a_volume_is_blurred_alike_without_numba(monkeypatch):
    grid = np.zeros((14, 9, 11), np.float32)
    grid[4:-4, 3:-3, 4:-4] = np.random.default_rng(0).random((6, 3, 3))
    fast = vtd_form._box3(grid, 2)
    monkeypatch.setattr(vtd_fast, "AVAILABLE", False)
    assert np.allclose(fast, vtd_form._box3(grid, 2), atol=1e-7) and fast.sum() == pytest.approx(grid.sum(), rel=1e-5)


def test_runs_go_down_the_surface(tmp_path):
    maps = plate(tmp_path / "maps", 192, 0.192, normal=SIDE)
    ctx = masks(maps, tmp_path, 192)
    top = {"source": "map:position", "channel": "g", "wobble": 0, "levels": [0.89, 0.9]}
    drops = ctx.evaluate({"source": "runs", "from": {**top, "ops": [{"op": "multiply", "source": "map:position", "channel": "g", "wobble": 0,
                                                                    "invert": True, "levels": [0.08, 0.09]}]},
                          "count": 12, "length": 0.1, "width": 0.006, "seed": 1})
    height = ctx.position()[0][..., 1]
    assert (drops > 0.3).sum() > 100
    assert drops[height > 0.94].max() < 0.05 and drops[height < 0.3].max() < 0.05, "from the start down, no longer than asked"
    columns = np.flatnonzero((drops > 0.3).any(0))
    assert (drops > 0.3).sum(0)[columns].max() > 40, "along gravity, not across"
    level = masks(plate(tmp_path / "level", 96), tmp_path, 96)  # nothing runs on a level plate
    assert (level.evaluate({"source": "runs", "from": {"source": "map:island", "levels": [0, 0.001]}, "count": 5}) > 0.3).mean() < 0.05
    with pytest.raises(SystemExit, match="from"):
        ctx.evaluate({"source": "runs"})


def test_rest_thins_the_marks_and_keeps_the_grain(flat, tmp_path):
    marks = {"name": "stains", "effect": "stains", "soften": False, "crisp": 0, "fill": {"basecolor": [0.2, 0.2, 0.2]},
             "mask": {"source": "noise", "size_m": 0.01, "octaves": 2, "levels": [0.4, 0.9]}}
    grain = {**GREY, "detail": {"source": "grunge", "name": "texel_grain", "roughness": 0.2}}
    rest = {"name": "rest", "rest": {"share": 0.5, "size_m": 0.05, "fine": 0.0, "mid": 0.0, "thin": 0.7}}
    plain, _, _ = compose(flat, [grain, marks], tmp_path / "a")
    calm, ctx, _ = compose(flat, [grain, marks, rest], tmp_path / "b")
    zone = ctx.evaluate({"source": "rest"})
    inside, outside = zone > 0.95, zone < 0.02
    assert inside.mean() > 0.2 and outside.mean() > 0.2
    dirt = lambda maps, where: float((0.5 - maps["basecolor"][..., 0][where]).mean())
    assert dirt(calm, inside) < 0.5 * dirt(plain, inside)
    assert dirt(calm, outside) == pytest.approx(dirt(plain, outside), rel=0.02)
    assert np.array_equal(calm["roughness"], plain["roughness"]), "nothing is blurred"


def test_torn_edges_keep_the_coverage_and_the_grain(flat, tmp_path):
    ctx = masks(flat, tmp_path)
    ramp = {"source": "map:position", "channel": "r", "wobble": 0, "levels": [0.4, 0.6]}
    smooth = ctx.evaluate(ramp)
    torn = ctx.evaluate({**ramp, "soften": {"style": "torn", "width": 96 * 16, "keep": 0}})  # 96 of a 2048 map
    assert torn.mean() == pytest.approx(smooth.mean(), abs=0.04)
    assert np.abs(np.diff(torn, axis=0)).mean() > 4 * np.abs(np.diff(smooth, axis=0)).mean(), "broken along the edge"
    with pytest.raises(SystemExit, match="torn"):
        ctx.evaluate({**ramp, "soften": {"style": "ripped"}})


def test_a_preset_names_its_own_fade():
    # A line of a few texels under the 96 px of the recipe swelled into blotches unless every layer asked for less.
    layer = lambda mask, **more: {"name": "x", "effect": "dirt", "mask": mask, **more}  # noqa: E731
    lines, film, recipe = {"source": "preset", "name": "cavity_dirt"}, {"source": "preset", "name": "ground_dirt"}, {"style": "torn", "width": 80}
    assert lc.dirt_soften(layer(lines), recipe) == {"style": "torn", "width": 12, "tear": 0.35}
    assert lc.dirt_soften(layer({"source": lines, "levels": [0.1, 0.9]}), recipe)["width"] == 12, "also inside another mask"
    assert lc.dirt_soften(layer(film), recipe)["width"] == 80
    assert lc.dirt_soften(layer(lines, soften={"style": "torn", "width": 30}), recipe)["width"] == 30, "the layer has the last word"
    assert lc.dirt_soften(layer(lines, soften=False), recipe) is None and lc.dirt_soften(layer(lines), False) is None


def test_a_preset_that_softens_itself_is_not_softened_twice(monkeypatch):
    entry = {"spec": {"source": "noise", "soften": {"width": 20}}}
    monkeypatch.setattr(lc, "library_entry", lambda kind, name, params: (entry, {}))
    assert lc.has_soften({"source": "preset", "name": "any"}) and lc.has_soften({"source": "noise", "ops": [{"op": "max", "source": "preset", "name": "any"}]})
    assert lc.dirt_soften({"name": "x", "effect": "dirt", "mask": {"source": "preset", "name": "any"}}, True) is None
    entry["spec"].pop("soften")
    assert not lc.has_soften({"source": "preset", "name": "any"})


@pytest.mark.parametrize("path", sorted((ROOT / "library/masks").glob("*.json")), ids=lambda p: p.stem)
def test_no_value_of_a_parameter_turns_a_mask_round(path):
    # "reach": 0.8 on rim_dirt passed the other end of its levels: the dirt moved from the rim to the middle.
    entry = json.loads(path.read_text(encoding="utf-8"))

    def levels(spec):
        if isinstance(spec, dict):
            yield from [spec["levels"]] if isinstance(spec.get("levels"), list) else []
        for value in spec.values() if isinstance(spec, dict) else spec if isinstance(spec, list) else ():
            yield from levels(value)
    for pair in levels(entry["spec"]):
        named = [v[1:] if isinstance(v, str) else None for v in pair]
        if (named[0] is None) == (named[1] is None):
            continue  # two numbers, or two parameters that are set together
        about = entry["params"][named[0] or named[1]]
        rises = [(value < pair[1]) if named[0] else (pair[0] < value) for value in (about["default"], about.get("min", about["default"]), about.get("max", about["default"]))]
        assert len(set(rises)) == 1, (pair, about)


def test_detail_where_and_drift(flat, tmp_path):
    half = {"source": "map:position", "channel": "r", "wobble": 0, "levels": [0.499, 0.501]}
    base = {**GREY, "fill": {"basecolor": [0.6, 0.5, 0.3], "roughness": 0.5, "height": 0.5},
            "detail": [{"source": "grunge", "name": "texel_grain", "seed": 1, "drift": 6, "height": 0.02, "where": half}]}
    maps, _, _ = compose(flat, [base], tmp_path)
    left, right = maps["basecolor"][:, 4:60], maps["basecolor"][:, 68:124]
    assert left.std(axis=(0, 1)).max() < 1e-4 and right[..., 2].std() > 0.01
    assert maps["height"][:, 4:60].std() < 1e-6 < maps["height"][:, 68:124].std()


@pytest.mark.parametrize("name", ["creases", "wrinkles"])
def test_folds_are_signed_relief(name):
    size, texel = 256, 0.001
    v, u = np.mgrid[0:size, 0:size] * texel
    meters = np.stack([u, np.zeros_like(u), v], axis=2).astype(np.float32) + 0.1
    field = vtd_grunge.generate(name, meters, np.ones((size, size), bool), {"seed": 2, "density": 1.0},
                                normals=np.broadcast_to(np.float32(UP), meters.shape))
    assert field.mean() == pytest.approx(0.5, abs=0.02)
    assert field.min() < 0.3 and 0.52 < field.max() < 0.95, "a valley with lower shoulders"


@pytest.mark.parametrize("name", ["spots", "speckle", "splatter"])
def test_irregular_marks_keep_their_amount(name):
    size, texel = 384, 0.0012
    v, u = np.mgrid[0:size, 0:size] * texel
    meters = np.stack([u, np.zeros_like(u), v], axis=2).astype(np.float32) + 0.1
    normals, whole = np.broadcast_to(np.float32(UP), meters.shape), np.ones((size, size), bool)
    draw = lambda **keys: np.mean([vtd_grunge.generate(name, meters, whole, {"seed": s, **keys}, normals=normals).mean() for s in range(4)])
    assert draw(irregular=0.8) == pytest.approx(draw(), rel=0.3)


def test_streaks_along_the_grain_stay_whole_with_an_8_bit_map():
    """Fine streaks on a slanted board far from the origin, whose grain map wavers from texel to texel."""
    size, texel = 128, 0.0005
    grain = np.array((0.1, 0.99, 0.05)) / np.linalg.norm((0.1, 0.99, 0.05))
    side = np.cross(grain, (0.0, 0.0, 1.0))
    side /= np.linalg.norm(side)
    rows, cols = np.mgrid[0:size, 0:size]
    meters = (np.array((0.4, 0.3, 0.2)) + rows[..., None] * texel * grain + cols[..., None] * texel * side).astype(np.float32)
    wavers = grain + np.random.default_rng(1).normal(0.0, 0.004, (size, size, 3))
    wavers = np.round((wavers / np.linalg.norm(wavers, axis=2, keepdims=True) * 0.5 + 0.5) * 255) / 255 * 2 - 1
    face = np.broadcast_to(np.cross(grain, side), (size, size, 3))
    field = vtd_grunge.generate("peel", meters, np.ones((size, size), bool), {
        "direction": "grain", "size": 0.12, "stretch": 45, "octaves": 2, "bend": 0, "seed": 3,
        "grain": wavers.astype(np.float32)}, normals=face.astype(np.float32), style="natural")
    along, across = np.abs(np.diff(field, axis=0)).mean(), np.abs(np.diff(field, axis=1)).mean()
    assert along < 0.1 * across


def test_boards_keep_their_own_direction():
    a, b = np.array((0.02, 0.999, 0.01)), np.array((0.95, 0.0, 0.31))
    grain = np.repeat(np.float32([a / np.linalg.norm(a), -b / np.linalg.norm(b)]), 500, 0)
    grain = np.concatenate([grain, np.zeros((5, 3), np.float32)])
    other = np.broadcast_to(np.float32((0.0, 0.0, 1.0)), grain.shape)
    out = vtd_grunge.board_directions(grain, other)
    assert np.abs((out[:1000] * grain[:1000]).sum(1)).min() > 0.9999
    assert (out[1000:] == other[1000:]).all()
