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
