"""vtd_prop.py: briefs for props with only a photo or a description."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import vtd_prop  # noqa: E402


def test_every_condition_layer_names_a_known_effect():
    sys.path.insert(0, str(TOOLS))
    import vtd_regions
    lib = json.loads((TOOLS.parent / "library" / "conditions.json").read_text())
    for name, layers in lib["conditions"].items():
        for layer in layers:
            assert layer["effect"] in vtd_regions.EFFECTS, (name, layer["name"])
    assert set(lib["aliases"].values()) <= set(lib["conditions"])


def test_object_types_use_library_materials():
    lib = json.loads((TOOLS.parent / "library" / "object_types.json").read_text())
    materials = {p.stem for p in (TOOLS.parent / "library" / "materials").glob("*.json")}
    for name, kind in lib["types"].items():
        for part in kind["parts"]:
            assert "fill" in part or part["material"] in materials, (name, part["name"])


def test_pick_islands_by_share_and_center():
    ids = np.zeros((4, 4), np.int64)
    ids[:2, :2] = 1            # big island, 25 %
    ids[3, 3] = 2              # small island near the front
    ids[0, 3] = 3              # small island at the back
    cache = {"ids": ids, "stats": None}
    share = np.array([0, 25.0, 6.25, 6.25])
    centers = np.array([[0, 0, 0], [0.5, 0.5, 0.5], [0.5, 0.5, 0.95], [0.5, 0.5, 0.05]])
    cache["stats"] = (share, centers)
    picked = vtd_prop.pick_islands({"max_share": 10, "center": {"depth": [0.9, 1.0]}}, cache, Path("."), 4)
    assert picked == [2]


def test_shade_keeps_the_hue():
    dark = vtd_prop.shade("#b32a29", 0.55, 0.6)
    r, g, b = (int(dark[i:i + 2], 16) for i in (1, 3, 5))
    assert r > g and r > b and r < 0xb3
