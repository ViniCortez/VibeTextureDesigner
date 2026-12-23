"""Tests of the object materials are judged on (tools/vtd_swatch.py) and of its contact sheet.

Run from the repo root:  python -m pytest tests/test_swatch.py -q
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import vtd_swatch  # noqa: E402
from vtd_image import to_8bit  # noqa: E402


def plain(size: int = 128, **values) -> dict:
    out = {"basecolor": (0.5, 0.5, 0.5), "roughness": 0.5, "metallic": 0.0, "normal": (0.5, 0.5, 1.0), **values}
    return {k: np.broadcast_to(np.float32(v), (size, size) + np.shape(v)).copy() for k, v in out.items()}


def test_the_map_lies_on_the_shape():
    t = vtd_swatch.texels(256)
    on = t["island"] > 0
    box, tube = vtd_swatch._distance(t["point"][on])
    assert np.abs(np.minimum(np.abs(box), np.abs(tube))).max() < 1e-9
    assert np.allclose(np.linalg.norm(t["normal"][on], axis=1), 1.0)
    assert 0.5 < on.mean() < 0.9


def test_a_point_on_the_surface_finds_its_texel_again():
    t = vtd_swatch.texels(256)
    rows, cols = np.nonzero(t["island"] > 0)
    points = t["point"][rows, cols]
    box, tube = vtd_swatch._distance(points)
    u, v, _, _ = vtd_swatch._unwrap(points, np.abs(box) < np.abs(tube))
    assert np.percentile(np.hypot(u * 256 - 0.5 - cols, v * 256 - 0.5 - rows), 99) < 0.01


def test_gloss_and_relief_show_in_the_picture():
    matte, shiny = (vtd_swatch.render(plain(roughness=r), "round", "day", 96, fine=1) for r in (0.8, 0.15))
    assert shiny.max() > matte.max() + 0.05
    rough = plain()
    rough["normal"][..., 0] += np.random.default_rng(1).normal(0.0, 0.06, (128, 128)).astype(np.float32)
    flat, bumpy = (vtd_swatch.render(m, "close", "low", 96, fine=1) for m in (plain(), rough))
    assert np.abs(np.diff(bumpy, axis=1)).mean() > 1.5 * np.abs(np.diff(flat, axis=1)).mean()


def test_an_original_keeps_its_real_size():
    """Stripes 2 cm apart on a texture half a meter wide are 2 cm apart on the object."""
    x = (np.arange(500) + 0.5) / 500 * 0.5
    maps = plain(500)
    maps["roughness"] = np.repeat((0.5 + 0.4 * np.sin(2 * np.pi * x / 0.02))[None].astype(np.float32), 500, 0)
    on = vtd_swatch.wrap(maps, 0.5, 512)
    front = on["roughness"][40:100, 20:180].mean(0)
    crossings = np.count_nonzero(np.diff(np.sign(front - 0.5)) > 0)
    assert crossings == pytest.approx(160 * vtd_swatch.SIDE / 512 / 0.02, abs=1.01)


def test_the_sheet_shows_an_original_and_a_material(tmp_path):
    scan = tmp_path / "scan"
    scan.mkdir()
    Image.fromarray(to_8bit(plain(64)["basecolor"])).save(scan / "basecolor.png")
    out = tmp_path / "sheet.jpg"
    result = subprocess.run([sys.executable, str(ROOT / "tools/material_sheet.py"), "rubber", "--original", f"{scan}:0.5",
                             "--size", "128", "--tile", "64", "--out", str(out)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert Image.open(out).size == (5 * 64, 2 * (18 + 2 * 48))
