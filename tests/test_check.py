"""vtd_check.py: its helpers, and the whole run on a small made-up prop (measured_prop.py)."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import measured_prop as mp  # noqa: E402
import vtd_check  # noqa: E402


@pytest.fixture(scope="module")
def prop(tmp_path_factory):
    return mp.Prop(tmp_path_factory.mktemp("prop"))


def check(prop, out: Path, ref: bool = True, recipe: dict | None = None, maps: Path | None = None):
    return vtd_check.run(recipe or prop.recipe, out, maps or prop.maps, prop.ref if ref else None, size=mp.N)


def failed(rep) -> list:
    return [r["rule"] for r in rep.rows if r["status"] == "FAIL"]


def why_skipped(rep) -> dict:
    return {(r["rule"], r["part"]): r["why"] for r in rep.rows if r["status"] == "skip"}


# ---------------------------------------------------------------- nothing passes in silence
def test_missing_masks_fail(prop):
    # Finding 6 of the 22/12 review: without --save-masks the check printed "0 failed", for a good
    # texture and for a flat fill.
    out = prop.result("same", masks=False)
    shutil.rmtree(out / "masks", ignore_errors=True)
    rep = check(prop, out)
    assert failed(rep) == ["every layer's mask is saved"]
    assert "--save-masks" in rep.text()
    skipped = why_skipped(rep)
    assert skipped["dirt fades out, not cut", ""] == "no saved masks"
    # The parts are still judged, by the regions of the bake that carry their names.
    assert any(r["rule"] == "part color like the reference" and r["detail"].startswith("shell") for r in rep.rows)


def test_a_layer_without_a_mask_is_named(prop):
    out = prop.result("same")
    recipe = json.loads(json.dumps(prop.recipe))
    recipe["layers"].append({"name": "late_dirt", "effect": "dirt", "mask": "noise"})
    rep = check(prop, out, recipe=recipe)
    assert failed(rep) == ["every layer's mask is saved"]
    assert "late_dirt" in rep.text()


def test_missing_maps_fail(prop, tmp_path):
    out = prop.result("same")
    assert "the baked maps are there" in failed(check(prop, out, maps=tmp_path / "nowhere"))
    bare = tmp_path / "bare"
    shutil.copytree(prop.maps, bare)
    (bare / "curvature.png").unlink()
    rep = check(prop, out, maps=bare)
    assert failed(rep) == ["the baked maps are there"] and "curvature.png" in rep.text()
    assert why_skipped(rep)["edge contrast is subtle", ""] == "no curvature.png in the baked maps"
    (tmp_path / "empty").mkdir()
    shutil.copytree(out / "masks", tmp_path / "empty/masks")
    assert "the result's maps are there" in failed(check(prop, tmp_path / "empty"))


def test_skipped_checks_are_listed_and_counted(prop):
    out = prop.result("same")
    rep = check(prop, out, ref=False)
    skipped = why_skipped(rep)
    assert skipped["part color like the reference", ""] == "needs --ref"
    text = rep.text()
    assert f"{rep.count('skip')} not checked" in text.splitlines()[-1]
    assert f"of {len(rep.rows) - rep.count('skip')}" in text.splitlines()[-1]
    # A part too small to measure is named with its size, not dropped.
    recipe = json.loads(json.dumps(prop.recipe))
    recipe["layers"].insert(0, {"name": "screw", "effect": "base", "class": "metal"})
    tiny = np.zeros((mp.N, mp.N), np.uint8)
    tiny[40:80, 40:80] = 255
    mp.Image.fromarray(tiny).save(out / "masks/screw.png")
    rep = check(prop, out, recipe=recipe)
    assert why_skipped(rep)["part color like the reference", "screw (1600)"] == "under 4000 texels"
    (out / "masks/screw.png").unlink()


def test_a_smaller_result_is_said_to_be_enlarged(prop, tmp_path):
    small = {k: np.asarray(v[::2, ::2]) for k, v in prop.good.items()}
    out = mp.save(tmp_path / "small", small)
    shutil.copytree(prop.result("same") / "masks", out / "masks")
    rep = check(prop, out)
    assert "256 px" in why_skipped(rep)["result and original at one size", ""]


def test_the_recipes_maps_are_found_from_its_own_folder(prop, tmp_path, monkeypatch, capsys):
    # As the compositor finds them, whatever folder the check is run from.
    out = prop.result("same")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(vtd_check, "SIZE", mp.N)
    monkeypatch.setattr(sys, "argv", ["vtd_check.py", str(prop.path), str(out), "--ref", str(prop.ref)])
    with pytest.raises(SystemExit) as end:
        vtd_check.main()
    assert end.value.code == 0
    assert "0 failed of" in capsys.readouterr().out


def test_a_raw_recipe_is_judged_by_the_regions_of_the_bake(prop):
    out = prop.result("same")
    rep = check(prop, out, recipe={"maps": "maps", "layers": [{"name": "dust", "mask": "noise"}]})
    assert not failed(rep)
    assert "material_id.png" in why_skipped(rep)["the recipe marks its parts", ""]
    parts = {r["detail"].split(":")[0] for r in rep.rows if r["rule"] == "part color like the reference"}
    assert parts == {"shell", "grip"}


def test_an_object_all_of_metal_is_not_a_broken_map(prop, tmp_path):
    # Metallic 1 everywhere is a brass pot; roughness 1 everywhere is a broken download.
    metal = {**prop.good, "metallic": np.ones((mp.N, mp.N), np.float32)}
    ref, out = mp.save(tmp_path / "ref", metal), mp.save(tmp_path / "out", metal)
    shutil.copytree(prop.result("same") / "masks", out / "masks")
    rep = vtd_check.run(prop.recipe, out, prop.maps, ref, size=mp.N)
    assert not failed(rep)
    assert any(r["rule"] == "metallic like the reference" for r in rep.rows)
    mp.save(ref, {"roughness": np.ones((mp.N, mp.N), np.float32)})
    rep = vtd_check.run(prop.recipe, out, prop.maps, ref, size=mp.N)
    assert "no flat-white maps" in failed(rep)
    assert "white everywhere" in why_skipped(rep)["roughness level like the reference", ""]


def test_the_report_is_grouped_by_topic(prop):
    rep = check(prop, prop.result("flat"))
    lines = rep.text().splitlines()
    gloss = next(line.split() for line in lines if line.startswith("gloss"))
    assert int(gloss[1]) == sum(r["topic"] == "gloss" and r["status"] == "FAIL" for r in rep.rows) > 0
    fails = [line for line in lines if line.startswith("FAIL")]
    assert len(fails) == rep.failed() and all("(check " in line for line in fails)
    assert not any(line.startswith("ok") for line in lines)
    assert sum(line.startswith("ok") for line in rep.text(everything=True).splitlines()) == rep.count("ok")


# ---------------------------------------------------------------- measures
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
