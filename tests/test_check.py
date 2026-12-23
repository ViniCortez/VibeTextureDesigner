"""vtd_check.py: its helpers, and the whole run on a small made-up prop (measured_prop.py)."""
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
import vtd_check  # noqa: E402


@pytest.fixture(scope="module")
def prop(tmp_path_factory):
    return mp.Prop(tmp_path_factory.mktemp("prop"))


def check(prop, out: Path, ref: bool = True, recipe: dict | None = None, maps: Path | None = None):
    return vtd_check.run(recipe or prop.recipe, out, maps or prop.maps, prop.ref if ref else None, size=mp.N)


REPORTS = {}


def judged(prop, kind: str, ref: bool = True):
    """The report on one version of the prop, made once: several tests read the same one."""
    if (kind, ref) not in REPORTS:
        REPORTS[kind, ref] = check(prop, prop.result(kind), ref)
    return REPORTS[kind, ref]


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


def absent(prop, tmp_path):
    """(what is missing, the arguments of vtd_check.run) for every input a run reads, one at a time, and for what an agent forgets."""
    out, recipe = prop.result("same"), prop.recipe
    for kind, folder in (("maps", prop.maps), ("ref", prop.ref), ("out", out), ("masks", out / "masks")):
        for file in sorted(p for p in folder.iterdir() if p.is_file()):
            copy = tmp_path / kind
            shutil.rmtree(copy, ignore_errors=True)
            shutil.copytree(out if kind == "masks" else folder, copy)
            (copy / "masks" / file.name if kind == "masks" else copy / file.name).unlink()
            yield f"{kind}/{file.name}", (recipe, copy if kind in ("out", "masks") else out, copy if kind == "maps" else prop.maps, copy if kind == "ref" else prop.ref)
    empty = tmp_path / "empty"
    empty.mkdir()
    yield "all baked maps", (recipe, out, empty, prop.ref)
    yield "the baked maps' folder", (recipe, out, tmp_path / "nowhere", prop.ref)
    yield "all of the result", (recipe, empty, prop.maps, prop.ref)
    yield "all of the reference", (recipe, out, prop.maps, empty)
    yield "everything", (recipe, empty, empty, empty)
    yield "the recipe's layers", ({"layers": []}, out, prop.maps, prop.ref)
    other = json.loads(json.dumps(recipe))
    for layer in other["layers"]:
        layer["name"] = "other " + layer["name"]
    yield "the masks of these parts", (other, out, prop.maps, prop.ref)


def test_whatever_is_missing_is_said_and_nothing_breaks(prop, tmp_path, monkeypatch):
    # The jerrycan's check ended in "'bool' object has no attribute 'sum'": no part had a mask or a region of its name.
    monkeypatch.setenv("VTD_DEBUG", "1")
    stands_in = ("maps/coverage.png", "maps/material_id.png", "maps/material_ids.json", "maps/mesh_info.json", "the recipe's layers")
    usual = vtd_check.run(prop.recipe, prop.result("same"), prop.maps, prop.ref, size=mp.N // 2).count("skip")
    for what, given in absent(prop, tmp_path):
        assert vtd_check.run(*given[:3], None, size=mp.N // 2).text(everything=True), what
        rep = vtd_check.run(*given, size=mp.N // 2)
        assert rep.text(), what
        assert what in stands_in or rep.count("FAIL") or rep.count("skip") > usual, f"nothing says that {what} is missing"
        if what == "the masks of these parts":
            assert {r["check"] for r in rep.rows} == set(vtd_check.numbers()), "a check that finds no part says so"


def test_a_check_that_breaks_fails_alone(prop, monkeypatch):
    monkeypatch.delenv("VTD_DEBUG", raising=False)

    def broken(job):
        raise ValueError("no such thing")
    checks = [({99: "a broken one"}, "files", (), broken), *vtd_check.CHECKS]
    monkeypatch.setattr(vtd_check, "CHECKS", checks)
    rep = check(prop, prop.result("same"))
    assert failed(rep) == ["a broken one"] and "no such thing" in rep.text() and len(rep.rows) > 20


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
    monkeypatch.setattr(sys, "argv", ["vtd_check.py", str(prop.path), str(out), "--ref", str(prop.ref), "--size", str(mp.N)])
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
    assert failed(rep) == ["no flat-white maps"]
    assert "white everywhere" in why_skipped(rep)["roughness level like the reference", ""]


def test_the_report_is_grouped_by_topic(prop):
    rep = judged(prop, "flat")
    lines = rep.text().splitlines()
    gloss = next(line.split() for line in lines if line.startswith("gloss"))
    assert int(gloss[1]) == sum(r["topic"] == "gloss" and r["status"] == "FAIL" for r in rep.rows) > 0
    fails = [line for line in lines if line.startswith("FAIL")]
    assert len(fails) == rep.failed() and all("(check " in line for line in fails)
    assert not any(line.startswith("ok") for line in lines)
    assert sum(line.startswith("ok") for line in rep.text(everything=True).splitlines()) == rep.count("ok")


# ---------------------------------------------------------------- a wrong texture fails, the original never does
def test_the_original_passes_with_and_without_a_reference(prop):
    # A limit the original fails is a wrong limit: until 22/12 the originals of Poly Haven failed 4-9
    # checks without --ref, and a flat fill none.
    assert failed(judged(prop, "same")) == [] == failed(judged(prop, "same", ref=False))


@pytest.mark.parametrize("kind, rule", [
    ("recolor", "part color like the reference"),
    ("even gloss", "roughness spread like the reference"),
    ("even gloss", "large tone follows the shape"),
    ("gloss clouds", "as many spots as the reference"),
    ("no relief", "fine relief like the reference"),
    ("double relief", "fine relief like the reference"),
    ("scratched relief", "fine relief like the reference"),
    ("scratched relief", "no scratches in the normal map"),
    ("blur", "fine detail drawn, not blurred"),
    ("salt", "no salt and pepper"),
    ("calm blurred", "calm places keep their grain"),
    ("even marks", "marks leave calm areas"),
    ("even marks", "large tone follows the shape"),
    ("noise", "marks leave calm areas"),
    ("clouds", "no more large tone than the reference"),
    ("clouds", "spots where the reference has them"),
    ("hard dirt", "no hard edge where the reference is soft"),
    ("hard dirt", "as many spots as the reference"),
    ("even edge line", "edge contrast like the reference"),
    ("flat", "roughness spread like the reference"),
    ("flat", "fine relief like the reference"),
])
def test_a_wrong_texture_fails_the_check_it_is_for(prop, kind, rule):
    assert rule in failed(judged(prop, kind))


@pytest.mark.parametrize("kind, rule", [
    ("flat", "every part has texel detail"),
    ("blur", "every part has texel detail"),
    ("noise", "no per-texel color noise"),
    ("even marks", "marks leave calm areas"),
    ("even edge line", "edge contrast is subtle"),
])
def test_a_wrong_texture_fails_without_a_reference_too(prop, kind, rule):
    assert rule in failed(judged(prop, kind, ref=False))


# ---------------------------------------------------------------- clouds and dashes, without a reference
def painted(folder, light, cls="paint", material=None):
    """A square plate of one part with this L*, as (recipe, textures, maps)."""
    from vtd_maps import write_png16
    n, maps, tex = len(light), folder / "maps", folder / "tex"
    maps.mkdir(parents=True), tex.mkdir()
    gray = np.clip(((light + 16) / 116) ** 3, 0, 1)
    write_png16(tex / "basecolor.png", np.repeat(np.where(gray > 0.0031308, 1.055 * gray ** (1 / 2.4) - 0.055, 12.92 * gray)[..., None], 3, -1).astype(np.float32))
    one = np.zeros((n, n, 3), np.uint8)
    one[..., 0] = 1
    Image.fromarray(one).save(maps / "material_id.png")
    Image.fromarray(one[..., 0] * 255).save(maps / "coverage.png")
    (maps / "material_ids.json").write_text(json.dumps({"entries": [{"id": 1, "object": "plate", "material": "plate", "class": cls}]}))
    return {"layers": [{"name": "plate", "effect": "base", **({"material": material} if material else {})}]}, tex, maps


def fails(folder, light, **kind):
    recipe, tex, maps = painted(folder, light, **kind)
    return {r["check"]: r for r in vtd_check.run(recipe, tex, maps, size=len(light), only=(36, 37)).rows}


def plate(n=1024):
    rng = np.random.default_rng(2)
    return rng, (40 + 0.5 * rng.normal(size=(n, n)) + 0.4 * mp.smooth(rng.normal(size=(n, n)), 1)).astype(np.float32)


def test_camouflage_fails_without_a_reference_and_worn_paint_does_not(tmp_path):
    # Soft clouds all over a barrel passed 29 checks of 29: the first complaint of all, and nothing saw it.
    rng, calm = plate()
    clouds = sum(w * mp.smooth(rng.normal(size=calm.shape), r) for w, r in ((2.0, 24), (1.2, 10)))
    worn = calm.copy()
    worn[700:] -= 12 * np.linspace(0, 1, 324)[:, None] ** 2 + 2 * mp.smooth(rng.normal(size=calm.shape), 3)[700:]  # a dirty foot
    worn[(mp.smooth(rng.normal(size=calm.shape), 4) > 2.4)] += 15  # chips
    shade = calm + 14 * np.sin(np.linspace(0, np.pi, 1024))[None]  # the tone of a round shape is no cloud
    status = {n: fails(tmp_path / n, light)[36]["status"] for n, light in (("calm", calm), ("worn", worn), ("shade", shade), ("clouds", calm + clouds))}
    assert status == {"calm": "ok", "worn": "ok", "shade": "ok", "clouds": "FAIL"}


def test_long_dashes_fail_and_short_scratches_do_not(tmp_path):
    rng, calm = plate()
    def strokes(count, length, dash, lift):
        out = calm.copy()
        for y, x, a in zip(rng.integers(120, 900, count), rng.integers(120, 900, count), rng.uniform(0, np.pi, count)):
            for t in range(length):
                if t % dash < 0.8 * dash:
                    out[int(y + t * np.sin(a) * 0.7):, int(x + t * np.cos(a) * 0.7):][:2, :2] += lift
        return out
    status = {n: fails(tmp_path / n, light)[37]["status"] for n, light in (("calm", calm), ("short", strokes(300, 9, 99, 12)), ("dashes", strokes(40, 100, 12, 4)))}
    assert status == {"calm": "ok", "short": "ok", "dashes": "FAIL"}


def test_what_cannot_be_judged_is_said(tmp_path):
    rng, calm = plate()
    clouds = calm + 2.5 * mp.smooth(rng.normal(size=calm.shape), 24)
    wood = fails(tmp_path / "wood", clouds, cls="wood")
    assert wood[36]["status"] == wood[37]["status"] == "skip" and "wood is patchy itself" in wood[36]["why"] and "lines of its own" in wood[37]["why"]
    assert "(max 40% for cast iron)" in fails(tmp_path / "iron", clouds, cls="metal", material="cast_iron")[36]["detail"]


def test_the_report_without_a_reference_does_not_promise_more_than_it_knows(prop):
    assert "0 failed does not say that it looks right" in judged(prop, "same", ref=False).text()
    assert "0 failed does not" not in judged(prop, "same").text()


def test_a_torn_fade_counts_as_far_as_its_crumbs_reach(tmp_path):
    # Every crumb is a core of its own: a fade 80 texels wide read as 5, and the better texture failed where a flat blur passed.
    rng, calm = plate()
    step = np.clip((np.arange(1024) - 480) / 40, 0, 1)[None].repeat(1024, 0)
    status = {}
    for name, mask in (("torn", rng.random(calm.shape) < step), ("cut", step >= 0.5)):
        recipe, tex, maps = painted(tmp_path / name, calm)
        shutil.copy(maps / "material_id.png", maps / "island.png")
        (tex / "masks").mkdir()
        for layer, data in (("plate", step >= 0), ("grime", mask)):
            Image.fromarray(data.astype(np.uint8) * 255).save(tex / "masks" / f"{layer}.png")
        recipe["layers"].append({"name": "grime", "effect": "dirt", "mask": {"source": "noise"}})
        status[name] = [r["status"] for r in vtd_check.run(recipe, tex, maps, size=1024, only=(19,)).rows]
    assert status == {"torn": ["ok"], "cut": ["FAIL"]}


def test_calm_grain_without_a_reference_is_judged_on_large_parts_only(prop, tmp_path, monkeypatch):
    # The brass pot's knob, small, is one flat coat of paint in the original.
    rule, small = "calm places keep their grain", f"under {vtd_check.LIMITS['calm_blocks']} blocks of 32 texels"
    assert small in {why for (name, _), why in why_skipped(judged(prop, "same", ref=False)).items() if name == rule}
    monkeypatch.setitem(vtd_check.LIMITS, "calm_blocks", 60)
    filled = {**prop.good, "basecolor": prop.good["basecolor"].copy()}
    shell = prop.plan["ids"] == 1
    shell[mp.N // 5:] = False  # its upper end filled with one color
    filled["basecolor"][shell] = np.median(prop.good["basecolor"][shell], 0)
    out = mp.save(tmp_path / "filled", filled)
    shutil.copytree(prop.result("same") / "masks", out / "masks")
    fails = [failed(vtd_check.run(prop.recipe, folder, prop.maps, size=mp.N, only=(15,))) for folder in (prop.result("same"), out)]
    assert fails[0] == [] and rule in fails[1]


def test_a_hard_outline_counts_by_its_length_on_a_large_island(prop, tmp_path):
    # A few brown blobs with a cut edge are under 1 % of a large island's texels and still an outline.
    maps = {k: v.copy() for k, v in prop.good.items()}
    rows, cols = np.mgrid[0:mp.N, 0:mp.N]
    ring = (rows - 120) ** 2 + (cols - 120) ** 2 < 24 ** 2
    maps["basecolor"][ring] *= 0.35
    out = mp.save(tmp_path / "blob", maps)
    shutil.copytree(prop.result("same") / "masks", out / "masks")
    row = next(r for r in check(prop, out).rows if r["rule"] == "no hard edge where the reference is soft")
    assert row["status"] == "FAIL" and "island 1: 0." in row["detail"]


def test_scratches_show_on_rough_leather_too(prop):
    # The leather's own grain is as strong as the scratches: the amount of relief says nothing there.
    rows = {(r["rule"], r["part"]): r["status"] for r in judged(prop, "scratched relief").rows}
    assert rows["fine relief like the reference", "grip"] == "ok"
    assert rows["no scratches in the normal map", "grip"] == "FAIL"
    rows = {(r["rule"], r["part"]): r["status"] for r in judged(prop, "double relief").rows}
    assert rows["no scratches in the normal map", "grip"] == "ok"  # more of the same grain is no scratch


def test_one_check_can_be_run_alone(prop):
    rep = vtd_check.run(prop.recipe, prop.result("salt"), prop.maps, prop.ref, size=mp.N, only=(31,))
    assert {r["rule"] for r in rep.rows} == {"no salt and pepper"} and rep.failed() == 2


@pytest.mark.parametrize("number", vtd_check.numbers())
def test_every_number_can_be_asked_for(prop, number):
    # 20, 22 and 24 are made on the way by the check before them: alone they ran nothing and printed "0 failed of 0".
    rep = vtd_check.run(prop.recipe, prop.result("same"), prop.maps, prop.ref, size=mp.N, only=(number,))
    assert {r["check"] for r in rep.rows} <= {number}
    assert rep.rows or rep.text().startswith("nothing to judge")
    if number in (20, 22, 24):
        assert rep.rows


def test_a_number_that_is_no_check_is_an_error(prop):
    with pytest.raises(SystemExit, match="no check 99: they go from 0 to"):
        vtd_check.run(prop.recipe, prop.result("same"), prop.maps, prop.ref, size=mp.N, only=(19, 99))


def test_a_fade_is_as_long_at_every_size(prop, tmp_path):
    # In pixels of the run, a fade that is long enough at 2048 failed at 512.
    out = tmp_path / "spot"
    shutil.copytree(prop.result("same"), out)
    rows, cols = np.mgrid[0:mp.N, 0:mp.N]
    spot = np.clip(1.5 - np.hypot(rows - 128, cols - 128) / 24, 0, 1)  # full to 12 texels, gone at 36: 96 of a 2048 map
    mp.Image.fromarray((spot * 255).astype(np.uint8)).save(out / "masks/dust.png")
    fades = []
    for size in (mp.N // 2, mp.N):
        row = vtd_check.run(prop.recipe, out, prop.maps, size=size, only=(19,)).rows[0]
        assert row["status"] == "ok"
        fades.append(float(row["detail"].split("fade ")[1].split(" px")[0]))
    assert fades == pytest.approx([0.4 * 96] * 2, rel=0.25)


def test_a_run_of_water_is_a_line_and_a_pool_is_not(prop, tmp_path):
    # No line under 24 texels can fade over 10. A layer that draws areas is judged whatever it is made of.
    out, recipe = tmp_path / "wet", json.loads(json.dumps(prop.recipe))
    shutil.copytree(prop.result("same"), out)
    recipe["layers"][-1]["mask"] = {"source": "preset", "name": "drips"}
    rows, cols = np.mgrid[0:mp.N, 0:mp.N]
    for pool, status in ((False, "skip"), (True, "FAIL")):
        mask = np.exp(-((cols % 40 - 20) / 1.5) ** 2) * (rows < 200) if not pool else ((rows - 120) ** 2 + (cols - 120) ** 2 < 60 ** 2) * 1.0
        mp.Image.fromarray((mask * 255).astype(np.uint8)).save(out / "masks/dust.png")
        assert [r["status"] for r in vtd_check.run(recipe, out, prop.maps, size=mp.N, only=(19,)).rows] == [status]


def test_a_preset_is_looked_into():
    # The default grime of every used prop is the preset "cavity_dirt": check 19 failed it and check 21 never judged it.
    grime = {"source": "preset", "name": "cavity_dirt", "params": {"seed": 7}}
    assert vtd_check.uses_source(grime, ("crease",)) and vtd_check.uses_source(grime, ("map:ambient_occlusion",))
    assert not vtd_check.uses_source({"source": "preset", "name": "top_dust"}, ("crease", "map:ambient_occlusion"))
    assert vtd_check.uses_source({"source": "noise", "ops": [{"op": "max", **grime}]}, ("crease",))
    drawn = {"source": "dissolve", "share": 0.1, "drivers": [{"weight": 1, "mask": "crease"}]}
    assert not vtd_check.uses_source(drawn, ("crease",)), "it only says where the marks come easier"


def test_clouds_are_measured_against_their_own_part():
    # Finding 4 of the 22/12 review: a dark part beside a light one counted as a cloud, so a fill without
    # a single mark had as many as the original.
    import vtd_compare as vc
    n = 256
    parts = np.ones((n, n), int)
    parts[:, n // 2:] = 2
    color = np.where(parts[..., None] == 1, 0.6, 0.15).astype(np.float32) * np.ones(3, np.float32)
    rough = np.where(parts == 1, 0.3, 0.8).astype(np.float32)
    mask = np.ones((n, n), bool)
    beside, own = vc.analyse(color, mask, n, rough), vc.analyse(color, mask, n, rough, parts)
    for kind in vc.SPOT_KINDS + vc.ROUGH_KINDS:
        assert beside[kind].mean() > 0.005 and not own[kind].any(), kind
    color[60:80, 60:80] += 0.2  # a real mark on the light part is still found
    assert vc.analyse(color, mask, n, rough, parts)["pale_fleck"][60:80, 60:80].any()


def test_scratches_in_a_material_file_must_not_have_a_height():
    # Rule 1: scratches live in color and roughness. vtd_check read the recipe's layers only.
    import layer_composite as lc
    layers = [{"name": "base", "material": "steel_bare"}]
    entry = {"params": {"scratches": {"default": 0.5}}, "layers": [
        {"name": "scratches", "fill": {"roughness": 0.3, "height": 0.4}, "opacity": "$scratches", "mask": "noise"}]}
    keep = lc.library_entry
    try:
        lc.library_entry = lambda kind, name, params: (entry, {"scratches": 0.5, **(params or {})})
        assert vtd_check.scratched_materials(layers) == ["steel_bare: scratches height 0.4"]
        assert not vtd_check.scratched_materials([{**layers[0], "params": {"scratches": 0}}])
        entry["layers"][0]["fill"].pop("height")
        assert not vtd_check.scratched_materials(layers)
        entry["layers"][0]["detail"] = {"source": "grunge", "name": "scratches", "roughness": 0.1, "depth_mm": 0.05}
        assert vtd_check.scratched_materials(layers) == ["steel_bare: scratches detail with relief"]
    finally:
        lc.library_entry = keep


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
