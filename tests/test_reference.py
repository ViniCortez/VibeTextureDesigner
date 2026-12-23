"""Tests for tools/vtd_reference.py (retexturing a finished asset) on small synthetic data.

Run from the repo root:  python -m pytest tests -q   (numpy and Pillow only)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))

import vtd_reference  # noqa: E402
import vtd_regions  # noqa: E402

SIZE = 64
YELLOW = "#a07c2a"
STEEL = "#929090"


def test_lines_add_up_along_a_scratch_and_cancel_in_grain(monkeypatch):
    n = 96
    rng = np.random.default_rng(3)
    slope = rng.normal(0, 0.1, (n, n, 2)).astype(np.float32)
    plain = vtd_reference.lines(slope)
    slope[30:70, 48, 0] += 0.2   # a vertical groove: its two sides tilt left and right
    slope[30:70, 49, 0] -= 0.2
    cut = vtd_reference.lines(slope)
    assert cut[40:60, 48:50].min() > 0.13 > np.percentile(plain, 99.5)
    monkeypatch.setattr(vtd_reference, "njit", None)  # the numpy version gives the same, away from the border
    slow = vtd_reference.lines(slope)
    assert np.abs(slow - cut)[12:-12, 12:-12].max() < 1e-4


def run(*args: str) -> str:
    proc = subprocess.run([sys.executable, str(TOOLS / "vtd_reference.py"), *args],
                          capture_output=True, text=True, check=True)
    return proc.stdout


def save_rgb(path: Path, rgb: np.ndarray) -> None:
    Image.fromarray((np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)).save(path)


def save_gray(path: Path, data: np.ndarray) -> None:
    Image.fromarray((np.clip(data, 0, 1) * 255 + 0.5).astype(np.uint8)).save(path)


def reference(tmp_path: Path) -> tuple[Path, Path]:
    """Left half: yellow paint island with a few bare-metal chips. Right half: steel island."""
    ref, maps = tmp_path / "ref", tmp_path / "maps"
    ref.mkdir()
    maps.mkdir()
    color = np.zeros((SIZE, SIZE, 3), np.float32)
    color[:, : SIZE // 2] = vtd_reference.hex_srgb(YELLOW)
    color[:, SIZE // 2:] = vtd_reference.hex_srgb(STEEL)
    metal = np.zeros((SIZE, SIZE), np.float32)
    metal[:, SIZE // 2:] = 0.8
    chips = (slice(10, 13), slice(10, 13))  # steel showing through the paint
    color[chips] = vtd_reference.hex_srgb(STEEL)
    metal[chips] = 0.8
    save_rgb(ref / "basecolor.png", color)
    save_gray(ref / "metallic.png", metal)
    save_gray(ref / "roughness.png", np.full((SIZE, SIZE), 0.4))
    island = np.zeros((SIZE, SIZE, 3), np.float32)
    island[:, : SIZE // 2, 0] = 1 / 255
    island[:, SIZE // 2:, 0] = 2 / 255
    vtd_reference.write_png16(maps / "island.png", island)
    return ref, maps


def test_ids_give_each_island_its_majority_swatch(tmp_path):
    ref, maps = reference(tmp_path)
    swatches = tmp_path / "swatches.json"
    swatches.write_text(json.dumps({
        "_doc": "ignored",
        "yellow_paint": {"class": "paint", "basecolor": YELLOW, "metallic": 0.0},
        "steel": {"class": "metal", "basecolor": STEEL, "metallic": 0.8},
    }))
    run("ids", str(ref), str(maps), "--swatches", str(swatches), "--size", str(SIZE))
    meta = json.loads((maps / "material_ids.json").read_text())
    by_name = {e["material"]: e for e in meta["entries"]}
    assert by_name["yellow_paint"]["class"] == "paint"
    assert by_name["steel"]["class"] == "metal"
    ids = vtd_regions.load_ids(maps / "material_id.png", SIZE, [e["id"] for e in meta["entries"]])
    assert (ids[:, : SIZE // 2] == by_name["yellow_paint"]["id"]).all()  # the chips are not a region
    assert (ids[:, SIZE // 2:] == by_name["steel"]["id"]).all()


def test_classify_honours_the_class_in_the_json():
    entry = {"object": "reference", "material": "engine_grime", "class": "metal"}
    assert vtd_regions.classify(entry)[0] == "metal"
    assert vtd_regions.classify({"object": "x", "material": "engine_grime", "class": "nonsense"})[0] != "nonsense"


def test_labels_keep_the_art_and_not_the_surface(tmp_path):
    ref, _ = reference(tmp_path)
    color = np.asarray(Image.open(ref / "basecolor.png"), np.float32) / 255
    color[30:34, 6:24] = 0.1  # a dark stencilled word on the yellow paint
    save_rgb(ref / "basecolor.png", color)
    boxes = tmp_path / "boxes.json"
    boxes.write_text(json.dumps({"boxes": [[2, 26, 28, 38]]}))
    run("labels", str(ref), "--boxes", str(boxes), "--box-size", str(SIZE), "--out", str(tmp_path / "labels"))
    mask = np.asarray(Image.open(tmp_path / "labels" / "mask.png"), np.float32) / 255
    assert mask[31:33, 9:21].min() > 0.9
    assert mask[27, 4] < 0.1 and mask[50, 50] == 0  # paint around the word and outside the box


def test_clean_normal_flattens_dents_and_keeps_ribs(tmp_path):
    n = np.zeros((SIZE, SIZE, 3), np.float32)
    n[..., 2] = 1
    n[:, :20, 0] = 0.05   # shallow dent
    n[:, 40:, 0] = 0.5    # rib edge
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    vtd_reference.write_png16(tmp_path / "normal.png", n * 0.5 + 0.5)
    run("clean-normal", str(tmp_path / "normal.png"), str(tmp_path / "clean.png"), "--threshold", "0.1")
    out = vtd_reference.read_image(tmp_path / "clean.png") * 2 - 1
    assert abs(out[5, 5, 0]) < 0.01
    assert out[5, 50, 0] > 0.44  # unchanged (0.5 tilt, normalized)


def test_clean_normal_keeps_both_walls_of_a_groove(tmp_path):
    # Poly Haven's brass pot: one wall of the groove under the rim tilts 0.3, the other 0.14 to 0.24. The second one was
    # kept in some places and flattened in others, so the groove, and the verdigris in it, came out dashed.
    n = np.zeros((2048, 64, 3), np.float32)
    n[20:23, :, 1] = -0.3
    n[23:26, :, 1] = 0.19 + 0.05 * np.sin(np.arange(64) / 4.0)
    n[45:48, :, 1] = 0.05  # a faint dent far from it
    n[..., 2] = np.sqrt(1.0 - n[..., 1] ** 2)
    vtd_reference.write_png16(tmp_path / "normal.png", n * 0.5 + 0.5)
    run("clean-normal", str(tmp_path / "normal.png"), str(tmp_path / "clean.png"), "--threshold", "0.12")
    out = vtd_reference.read_image(tmp_path / "clean.png") * 2 - 1
    assert (out[23:26, :, 1] > 0.75 * n[23:26, :, 1]).all(), "the gentler wall stays whole along the groove"
    assert np.abs(out[45:48, :, 1]).max() < 0.01 and np.abs(out[34, :, 1]).max() < 0.01


def test_converter_reads_the_channel_from_the_end_of_the_name():
    import importlib.util
    import types
    sys.modules.setdefault("bpy", types.ModuleType("bpy"))
    spec = importlib.util.spec_from_file_location("convert_textures", TOOLS / "blender" / "convert_textures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.channel_of("metal_toolbox_diff_2k") == "basecolor"
    assert module.channel_of("metal_toolbox_metal_2k") == "metallic"
    assert module.channel_of("metal_toolbox_nor_gl_2k") == "normal"
    assert module.channel_of("portable_generator_spec_2k") is None


def test_file_names_are_read_from_their_end(tmp_path):
    # An asset's own name often holds a map word: worn_metal_rack's color map was read as metallic.
    import vtd_maps
    for name, channel in (("worn_metal_rack_diff_2k", "basecolor"), ("metal_jerrycan_ao_2k", "ao"),
                          ("worn_metal_rack_disp_2k", "height"), ("rough_wood_diff", "basecolor"),
                          ("rough_concrete_ao", "ao"), ("Ottoman_01_metallic_2k", "metallic"),
                          ("fire_alarm_arm_2k", "arm"), ("Wood049_2K-JPG_NormalGL", "normal"),
                          ("Wood049_2K-JPG_NormalDX", "normal_dx"), ("base_color", "basecolor"),
                          ("rough_wood", None), ("metal_jerrycan_spec_2k", None), ("material_id", None)):
        assert vtd_maps.channel_of(name) == channel, name
    for name in ("worn_metal_rack_diff_2k", "worn_metal_rack_nor_dx_2k", "worn_metal_rack_nor_gl_2k"):
        save_rgb(tmp_path / f"{name}.png", np.zeros((4, 4, 3)))
    find = lambda c: getattr(vtd_reference.find_map(tmp_path, c), "stem", None)  # noqa: E731
    assert find("metallic") is None and find("roughness") is None
    assert find("basecolor") == "worn_metal_rack_diff_2k" and find("normal") == "worn_metal_rack_nor_gl_2k"
    packed = np.zeros((4, 4, 3))
    packed[..., 1], packed[..., 2] = 0.6, 1.0
    save_rgb(tmp_path / "worn_metal_rack_arm_2k.png", packed)
    assert abs(vtd_reference.read_map(tmp_path, "roughness").mean() - 0.6) < 0.01
    assert vtd_reference.read_map(tmp_path, "metallic").mean() == 1.0


def test_coverage_is_the_mesh_without_the_gutter(tmp_path):
    mesh = np.zeros((SIZE, SIZE), np.float32)
    mesh[10:30, 10:30] = 1
    grown = np.zeros_like(mesh)
    grown[4:36, 4:36] = 1
    assert vtd_reference.coverage(tmp_path, SIZE) is None
    vtd_reference.write_png16(tmp_path / "position.png", grown)   # padded: the last resort
    assert vtd_reference.coverage(tmp_path, SIZE).sum() == grown.sum()
    vtd_reference.write_png16(tmp_path / "island.png", grown / 255)
    vtd_reference.write_png16(tmp_path / "coverage.png", mesh)    # wins over a padded island.png
    assert (vtd_reference.coverage(tmp_path, SIZE) == (mesh > 0)).all()


def test_an_island_map_without_a_gutter_is_said_to_tell_nothing(tmp_path, capsys):
    # The console, 22/12: its old bake padded the island ids too, so a third of what every tool measured
    # as the mesh was padding, and its old score read 6.7 where the mesh alone gives 1.3.
    vtd_reference.write_png16(tmp_path / "island.png", np.full((SIZE, SIZE), 1 / 255, np.float32))
    for _ in range(2):
        assert vtd_reference.coverage(tmp_path, SIZE).all()
    assert capsys.readouterr().err.count("--only coverage") == 1
    vtd_reference.write_png16(tmp_path / "coverage.png", np.ones((SIZE, SIZE), np.float32))
    vtd_reference.WARNED.clear()
    vtd_reference.coverage(tmp_path, SIZE)
    assert not capsys.readouterr().err  # said by the bake itself: every texel is on the mesh


def test_measure_covered_leaves_the_gutter_out(tmp_path):
    ref, maps = reference(tmp_path)
    vtd_reference.write_png16(maps / "material_id.png", np.full((SIZE, SIZE), 1 / 255, np.float32))
    (maps / "material_ids.json").write_text(json.dumps({"entries": [{"id": 1, "object": "a", "material": "paint"}]}))
    island = np.zeros((SIZE, SIZE, 3), np.float32)
    island[:, : SIZE // 2 - 8, 0] = 1 / 255      # the steel half is gutter
    vtd_reference.write_png16(maps / "island.png", island)
    whole = json.loads(run("measure", str(ref), str(maps), "--size", str(SIZE), "--json"))["paint"]
    mesh = json.loads(run("measure", str(ref), str(maps), "--size", str(SIZE), "--json", "--covered"))["paint"]
    assert whole["metallic"] > 0.3 and mesh["metallic"] < 0.02
    assert mesh["share"] < 0.5 and mesh["clean"] == YELLOW


def test_parts_that_share_a_material_are_scored_apart():
    # The console's body and lid share one material: only the lid, 1.8 % of it, was scored.
    tex = {"basecolor": np.zeros((SIZE, SIZE, 3), np.float32), "metallic": np.zeros((SIZE, SIZE), np.float32),
           "roughness": np.full((SIZE, SIZE), 0.5, np.float32)}
    ids = np.ones((SIZE, SIZE), int)
    ids[:, 40:], ids[40:] = 2, 3
    entries = [{"id": 1, "object": "body", "material": "shell"}, {"id": 2, "object": "lid", "material": "shell"},
               {"id": 3, "object": "body", "material": "feet"}]
    stats = vtd_reference.region_stats(tex, ids, entries, 15.0)
    assert set(stats) == {"body/shell", "lid/shell", "feet"}


def test_an_object_all_of_metal_is_not_a_broken_download(tmp_path):
    save_rgb(tmp_path / "basecolor.png", np.full((SIZE, SIZE, 3), 0.7))
    save_gray(tmp_path / "metallic.png", np.ones((SIZE, SIZE)))
    save_gray(tmp_path / "roughness.png", np.full((SIZE, SIZE), 0.3))
    assert vtd_reference.load_set(tmp_path, SIZE)["metallic"].min() == 1.0
    save_gray(tmp_path / "roughness.png", np.ones((SIZE, SIZE)))    # Poly Haven's ammo_box: both white
    broken = vtd_reference.load_set(tmp_path, SIZE)
    assert broken["metallic"].max() == 0.0 and broken["roughness"].max() == 0.5


def test_fast_box_matches_numpy_and_leaves_no_residue(monkeypatch):
    rng = np.random.default_rng(2)
    data, mask = rng.random((90, 70)).astype(np.float32), (rng.random((90, 70)) > 0.99).astype(np.float32)
    fast = {(name, r): vtd_reference.box(a, r) for name, a in (("data", data), ("mask", mask)) for r in (1, 3, 20, 60)}
    monkeypatch.setattr(vtd_reference, "njit", None)
    for (name, r), out in fast.items():
        assert np.abs(out - vtd_reference.box({"data": data, "mask": mask}[name], r)).max() < 1e-6, (name, r)
    ys, xs = np.nonzero(mask)
    far = np.ones(mask.shape, bool)
    for y, x in zip(ys, xs):
        far[max(y - 3, 0):y + 4, max(x - 3, 0):x + 4] = False
    assert (fast["mask", 3][far] == 0).all()    # `box(mask, r) > 0` means "a set texel within r"
