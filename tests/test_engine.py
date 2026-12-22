"""Tests of the compositing engine: what a layer does to every channel, scans, noise, the gutter,
input and output files, the cache. In process and at small sizes, so the whole file takes seconds.

Run from the repo root:  python -m pytest tests -q
"""

from __future__ import annotations

import json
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
import vtd_grunge  # noqa: E402
import vtd_image  # noqa: E402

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
             "fill": {"height": 0.3, "roughness": 0.9}, "mask": {"source": "map:position", "channel": "r", "wobble": 0, "levels": [0.499, 0.501]}}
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


def test_relief_of_a_fill_is_its_step(flat, tmp_path):
    def step(**keys):
        layer = {"name": "crust", "effect": "base", "fill": {"height": 0.7}, **keys}
        return float(compose(flat, [GREY, layer], tmp_path / str(len(keys)), recipe=1)[0]["height"][64, 64])
    assert step() == pytest.approx(0.7, abs=1e-3) and step(relief=0.25) == pytest.approx(0.55, abs=1e-3)


def test_the_grain_of_a_film_stays_out_of_the_height(flat, tmp_path):
    film = {"name": "dirt", "effect": "dirt", "fill": {"basecolor": [0.2, 0.15, 0.1]},
            "detail": {"source": "grunge", "name": "texel_grain", "color": 0.3, "height": 0.05}}
    height = lambda layer, name: float(compose(flat, [GREY, layer], tmp_path / name)[0]["height"].std())
    assert height(film, "a") == 0.0
    assert height({**film, "relief": 1.0}, "b") > 0.01, "a relief on the layer asks for it"
    assert height({**film, "fill": {**film["fill"], "height": 0.5}}, "c") > 0.01, "so does a height"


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
