"""vtd_regions.py: the class of a material slot from its name."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vtd_regions  # noqa: E402


@pytest.mark.parametrize("name, cls", [
    ("armchair", "fabric"), ("light_grey_plastic", "plastic"), ("pintura", "paint"), ("latao", "metal"), ("TailLamp", "lens"), ("Headlights", "lens"),
    ("M_Hydraulic_Hose", "rubber"), ("parafusos", "metal"), ("product", "unknown"), ("Concrete_01", "stone"), ("light_wood", "wood"), ("lights", "lens"),
    ("Vidro_Frente", "glass"), ("BodyPaint", "paint"), ("papelão", "paper"), ("couro_marrom", "leather")])
def test_slot_names_match_by_whole_words(name, cls):
    assert vtd_regions.classify({"material": name})[0] == cls


def test_every_class_has_rules():
    assert set(vtd_regions.load_rules()) == set(vtd_regions.CLASSES)
