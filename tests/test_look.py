"""vtd_look.py on the made-up prop of measured_prop.py: a ruler that sees structure."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import measured_prop as mp  # noqa: E402
import vtd_look  # noqa: E402


@pytest.fixture(scope="module")
def prop(tmp_path_factory):
    return mp.Prop(tmp_path_factory.mktemp("look"))


@pytest.fixture(scope="module")
def look(prop):
    return vtd_look.Look(prop.ref, prop.maps, mp.N)


def test_the_original_scores_100_and_a_flat_fill_0(prop, look):
    same, flat = look(prop.result("same")), look(prop.result("flat"))
    for name in ("character", "match"):
        assert same[name] == pytest.approx(100, abs=0.01) and flat[name] == pytest.approx(0, abs=0.5)
    assert not same["places"]


def test_it_ranks_original_blur_noise_and_flat_as_the_eye_does(prop, look):
    # The score of vtd_reference.py compare gives the shuffled texels a perfect 0: same histogram.
    scores = {k: look(prop.result(k)) for k in ("same", "blur", "noise", "flat")}
    character = [scores[k]["character"] for k in ("same", "blur", "noise", "flat")]
    assert character == sorted(character, reverse=True) and min(-np.diff(character)) > 10
    assert scores["noise"]["match"] < 10
    from vtd_reference import covered_ids, load_set, material_ids, region_stats
    ids, entries = material_ids(prop.maps, mp.N)
    ids = covered_ids(ids, prop.maps, mp.N)
    a, b = (region_stats(load_set(d, mp.N), ids, entries, 12.0) for d in (prop.ref, prop.folder / "noise"))
    assert all(a[p]["clean"] == b[p]["clean"] and a[p]["roughness"] == b[p]["roughness"] for p in a)


@pytest.mark.parametrize("kind, channel, words", [
    ("recolor", "color", "dE off"), ("even gloss", "gloss", "gloss detail"), ("no relief", "relief", "fine relief"),
    ("double relief", "relief", "fine relief"), ("gloss clouds", "gloss", None), ("clouds", "color", None)])
def test_a_fault_costs_its_own_channel_and_is_named(prop, look, kind, channel, words):
    r = look(prop.result(kind))
    for c in vtd_look.CHANNELS:
        assert (r[c]["character"] < 80) == (c == channel), (c, r[c]["character"])
    lost = r[channel]["character_lost"]
    assert sum(lost.values()) == pytest.approx(100 - r[channel]["character"], abs=0.01)
    if words:
        assert words in r["places"][0]["what"]


def test_grain_missing_in_the_calm_places_is_named(prop, look):
    r = look(prop.result("calm blurred"))
    assert "calm places lose their grain" in vtd_look.report(r, look)
    assert "calm places lose their grain" not in vtd_look.report(look(prop.result("same")), look)


def test_command_line_writes_the_numbers_and_the_board(prop, tmp_path, monkeypatch, capsys):
    out = prop.result("blur")
    monkeypatch.setattr(sys, "argv", ["vtd_look.py", str(prop.ref), str(out), str(prop.maps), "--size", str(mp.N),
                                      "--json", str(tmp_path / "look.json"), "--board", str(tmp_path / "board")])
    vtd_look.main()
    text = capsys.readouterr().out
    assert text.splitlines()[0].startswith(str(out)) and "character" in text and "differs most" in text
    numbers = json.loads((tmp_path / "look.json").read_text())
    assert numbers["character"] < 90 and set(numbers["detail"]) == {"shell", "grip"}
    board = Image.open(tmp_path / "board/worst_places.jpg")
    assert board.width > 6 * 256 and board.height > 256


def test_what_the_maps_lack_is_said(prop, tmp_path):
    bare = tmp_path / "maps"
    bare.mkdir()
    for name in ("coverage.png", "island.png"):
        shutil.copy(prop.maps / name, bare)
    look = vtd_look.Look(prop.ref, bare, mp.N)
    r = look(prop.result("blur"))
    text = vtd_look.report(r, look)
    assert "not judged" in text and "material_id.png" in text and "ambient_occlusion.png" in text
    assert 0 < r["character"] < 100
