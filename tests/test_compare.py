"""Tests for tools/vtd_compare.py (rule 39: pale spots, amount and position).

Run from the repo root:  python -m pytest tests -q   (numpy and Pillow only)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import vtd_compare as vc  # noqa: E402

S = 400


def painted_object(seed: int, pale=None) -> np.ndarray:
    """A flat orange 'object' (a rounded square) on a dark grey background, with fine grain
    and optional pale marks: pale(yy, xx) -> bool mask."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:S, 0:S]
    img = np.full((S, S, 3), 0.18, np.float32)
    obj = (np.abs(yy - S / 2) < 150) & (np.abs(xx - S / 2) < 150)
    paint = np.array([0.62, 0.22, 0.12], np.float32) * (1 + 0.04 * rng.standard_normal((S, S, 1)))
    img = np.where(obj[..., None], paint, img)
    if pale is not None:
        m = pale(yy, xx) & obj
        img = np.where(m[..., None], np.array([0.85, 0.7, 0.62], np.float32), img)
    return np.clip(img, 0, 1)


def save(path: Path, img: np.ndarray) -> Path:
    Image.fromarray((img * 255).astype(np.uint8)).save(path)
    return path


def rim_flecks(yy, xx):
    """Small crisp flecks near the object's border, like the jerrycan's chalky rims."""
    rng = np.random.default_rng(3)
    border = (np.abs(np.abs(yy - S / 2) - 140) < 8) | (np.abs(np.abs(xx - S / 2) - 140) < 8)
    return border & (rng.random((S, S)) < 0.25)


def centre_clouds(yy, xx):
    """Large soft pale clouds in the middle of the panel, where the reference has none."""
    return ((yy - 170) ** 2 + (xx - 180) ** 2 < 26 ** 2) | ((yy - 240) ** 2 + (xx - 230) ** 2 < 22 ** 2)


def test_same_image_has_no_critical_difference(tmp_path):
    ref = save(tmp_path / "ref.png", painted_object(1, rim_flecks))
    res = save(tmp_path / "res.png", painted_object(2, rim_flecks))
    rep = vc.compare_render(res, ref, tmp_path / "same")
    assert not [d for d in rep["differences"] if d["severity"] == "critical"], rep["differences"][:3]
    for name in ("01_board", "02_saturation", "03_median", "05_highpass", "06_pale", "07_dark", "09_regions"):
        assert (tmp_path / "same" / f"{name}.jpg").is_file()
    assert (tmp_path / "same" / "report.md").read_text().startswith("# Render comparison")


def test_pale_clouds_in_the_wrong_place_are_critical(tmp_path):
    ref = save(tmp_path / "ref.png", painted_object(1, rim_flecks))
    res = save(tmp_path / "res.png", painted_object(2, centre_clouds))
    rep = vc.compare_render(res, ref, tmp_path / "wrong")
    crit = [d for d in rep["differences"] if d["severity"] == "critical"]
    assert crit, "pale clouds in the centre must be a critical difference"
    assert any("pale" in d["what"] for d in crit)
    p = rep["placement"]["pale_cloud"]
    assert p is not None and p["misplaced"] > 0.5
    assert json.loads((tmp_path / "wrong" / "report.json").read_text())["verdict"].startswith("critical")


def round_dots(yy, xx):
    """White-ish round dots of 3 px on the panel: salt."""
    rng = np.random.default_rng(5)
    cy, cx = rng.integers(70, 330, 60), rng.integers(70, 330, 60)
    m = np.zeros((S, S), bool)
    for y, x in zip(cy, cx):
        m |= (yy - y) ** 2 + (xx - x) ** 2 <= 4
    return m


def thin_scratches(yy, xx):
    """Thin straight scratches of the same total area: what worn paint shows."""
    rng = np.random.default_rng(6)
    m = np.zeros((S, S), bool)
    for _ in range(20):
        y, x, ang = rng.integers(80, 320), rng.integers(80, 320), rng.uniform(0, np.pi)
        t = np.arange(-14, 15)
        ys = np.clip((y + t * np.sin(ang)).astype(int), 0, S - 1)
        xs = np.clip((x + t * np.cos(ang)).astype(int), 0, S - 1)
        m[ys, xs] = True
    return m


def test_round_dots_against_scratches_are_flagged(tmp_path):
    """Equal amounts of pale marks still differ when the result has round dots where the
    reference has scratches (the jerrycan's salt-like chalk dots)."""
    ref = save(tmp_path / "ref.png", painted_object(1, thin_scratches))
    res = save(tmp_path / "res.png", painted_object(2, round_dots))
    rep = vc.compare_render(res, ref, tmp_path / "dots")
    sh = rep["fleck_shape"]["pale_fleck"]
    assert sh["result"]["streak"] < sh["reference"]["streak"] - 0.08, sh
    assert any("round dots" in d["what"] for d in rep["differences"]), rep["differences"][:5]
    same = vc.compare_render(ref, ref, tmp_path / "same_scr")
    assert not any("round dots" in d["what"] or "too white" in d["what"] for d in same["differences"])
