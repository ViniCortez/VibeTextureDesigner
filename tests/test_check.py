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
