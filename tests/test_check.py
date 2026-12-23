"""vtd_check.py helpers."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import vtd_check  # noqa: E402


def test_streak_direction_tells_rings_from_runs():
    # Check 28 (rule 50): horizontal rings and bands send the color detail's gradient up the
    # object, vertical runs and drips across it.
    n = 128
    rows, cols = np.mgrid[0:n, 0:n].astype(np.float32)
    pos = np.zeros((n, n, 3), np.float32)
    pos[..., 0] = cols * 0.001  # u runs around the object
    pos[..., 1] = rows * 0.001  # v runs up
    sel = np.ones((n, n), bool)
    sel[:12], sel[-12:], sel[:, :12], sel[:, -12:] = False, False, False, False
    rings = 50.0 + 6.0 * np.sin(rows * 0.9)
    runs = 50.0 + 6.0 * np.sin(cols * 0.9)
    assert vtd_check.streak_direction(rings, pos, sel) > 0.8
    assert vtd_check.streak_direction(runs, pos, sel) < 0.2
    assert vtd_check.streak_direction(np.full((n, n), 50.0, np.float32), pos, sel) is None


def test_fine_detail_tells_drawn_detail_from_blur():
    # Check 29 (rule 51): the old cardboard put its variation in soft clouds; the scanned kraft
    # keeps it in fibre and flecks under 9 texels.
    import vtd_reference
    rng = np.random.default_rng(1)
    n = 128
    sel = np.zeros((n, n), bool)
    sel[16:-16, 16:-16] = True
    sharp = 60.0 + rng.normal(0, 3.0, (n, n)).astype(np.float32)
    clouds = vtd_reference.box(vtd_reference.box(sharp, 6), 6) * 4.0 - 180.0  # same amplitude, blurred
    assert vtd_check.fine_detail(sharp, sel) > 2.5
    assert vtd_check.fine_detail(clouds, sel) < 0.6 * vtd_check.fine_detail(sharp, sel)



def test_sheltered_gloss_reads_satin_faces_and_matte_gaps():
    # Check 30 (rule 52): the ottoman's leather is 0.40 on the open faces and 0.74 in the gaps
    # between the tiers; the plastic stand-in was 0.40 everywhere.
    n = 256
    rows = np.mgrid[0:n, 0:n][0]
    ao = np.where(rows < n // 2, 1.0, 0.2).astype(np.float32)
    sel = np.ones((n, n), bool)
    ref = np.where(rows < n // 2, 0.4, 0.74).astype(np.float32)
    flat = np.full((n, n), 0.4, np.float32)
    assert abs(vtd_check.sheltered_gloss(ref, ao, sel) - 0.34) < 1e-3
    assert abs(vtd_check.sheltered_gloss(flat, ao, sel)) < 1e-3
    assert vtd_check.sheltered_gloss(ref, np.ones_like(ao), sel) is None   # nothing sheltered: no verdict
