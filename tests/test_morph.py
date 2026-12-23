"""vtd_morph.py against brute force on small random masks."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vtd_morph as m  # noqa: E402

RNG = np.random.default_rng(4)
MASK = RNG.random((40, 52)) > 0.35


def test_distance_transform_matches_brute_force():
    ys, xs = np.nonzero(~MASK)
    gy, gx = np.mgrid[0:40, 0:52]
    brute = np.sqrt(((gy[..., None] - ys) ** 2 + (gx[..., None] - xs) ** 2).min(-1))
    assert np.allclose(m.distance_transform_edt(MASK), brute)
    distance, (row, col) = m.distance_transform_edt(MASK, return_indices=True)
    assert not MASK[row, col].any() and np.allclose(np.hypot(gy - row, gx - col), distance)


def test_steps_match_brute_force():
    few = RNG.random((40, 52)) > 0.97
    gy, gx = np.mgrid[0:40, 0:52]
    ys, xs = np.nonzero(few)
    brute = (abs(gy[..., None] - ys) + abs(gx[..., None] - xs)).min(-1)
    steps, index = m.steps_to(few)
    row, col = np.divmod(index, 52)
    assert np.array_equal(steps, brute) and few[row, col].all() and np.array_equal(abs(gy - row) + abs(gx - col), steps)
    assert (m.steps_to(np.zeros((6, 9), bool))[0] >= 15).all(), "nothing to lead to"


def test_label_matches_flood_fill():
    labels, count = m.label(MASK)
    seen, n = np.zeros(MASK.shape, int), 0
    for start in zip(*np.nonzero(MASK)):
        if seen[start]:
            continue
        n += 1
        stack = [start]
        seen[start] = n
        while stack:
            y, x = stack.pop()
            for a, b in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= a < 40 and 0 <= b < 52 and MASK[a, b] and not seen[a, b]:
                    seen[a, b] = n
                    stack.append((a, b))
    assert count == n and np.array_equal(labels, seen)
    for i, box in enumerate(m.find_objects(labels), 1):
        assert (labels[box] == i).sum() == (labels == i).sum()


def test_opening_closing_and_holes():
    ring = np.zeros((20, 20), bool)
    ring[4:15, 4:15] = True
    ring[7:12, 7:12] = False
    assert m.binary_fill_holes(ring)[9, 9] and m.binary_fill_holes(ring).sum() == 121
    assert m.binary_closing(ring, 3)[9, 9] and not m.binary_opening(ring, 2).any()
    flat = np.full((16, 16), 0.3, np.float32)
    assert np.allclose(m.gaussian_filter(flat, 2.0), 0.3) and np.allclose(m.uniform_filter(flat, 3), 0.3)
