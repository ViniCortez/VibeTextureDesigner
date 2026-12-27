"""What a mold repeats round an axis (rule 70): strokes, a tread and a side wall drawn in space, old rubber, letters on a circle, check 48.
The body is a wheel 0.6 m across and 0.16 m wide: the upper half of its map is the tread, the lower half one side wall."""
import json
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import layer_composite  # noqa: E402
import vtd_check  # noqa: E402
import vtd_decals  # noqa: E402
import vtd_image  # noqa: E402
import vtd_molded  # noqa: E402
import vtd_recipe  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_spectrum  # noqa: E402

N, WIDE, RADIUS, RIM = 1024, 0.16, 0.3, 0.19
EXTENT = np.array([2 * RADIUS, 2 * RADIUS, WIDE])
ROWS, U = (np.mgrid[0:N, 0:N] + 0.5) / N
TREAD = ROWS < 0.5
ANGLE, RUN = 2 * np.pi * U, np.where(TREAD, ROWS, ROWS - 0.5) * 2
REACH = np.where(TREAD, RADIUS, RIM + RUN * (RADIUS - RIM))
PLACES = np.stack([RADIUS + REACH * np.cos(ANGLE), RADIUS + REACH * np.sin(ANGLE), np.where(TREAD, RUN * WIDE, WIDE)], 2)
NORMALS = np.where(TREAD[..., None], np.stack([np.cos(ANGLE), np.sin(ANGLE), 0 * U], 2), (0.0, 0.0, 1.0))
FLAT = np.ones((N, N), bool)


def rolled_out():
    return vtd_molded.unroll(PLACES[FLAT], NORMALS[FLAT], *vtd_molded.frame(EXTENT))


def carved(pattern):
    grooves, ribs = vtd_molded.carve(rolled_out(), vtd_molded.strokes(pattern), 0.001, 0.001)
    return grooves.reshape(N, N), ribs.reshape(N, N)


def runs(row):
    """How many times a line round the axis enters a groove, across the seam too."""
    on = row > 0.5
    return int((on & ~np.roll(on, 1)).sum())


# ---------------------------------------------------------------- the pattern
def test_the_wheel_is_read_from_its_form():
    where = rolled_out()
    on, across = where["on"].reshape(N, N), where["across"].reshape(N, N)
    assert (on[TREAD] == 1).all() and (on[~TREAD] == 2).all()
    assert across[2, 5] == pytest.approx(-1, abs=0.02) and across[N // 2 - 3, 5] == pytest.approx(1, abs=0.02)
    assert across[N // 2 + 3, 5] == pytest.approx(0, abs=0.02) and across[-3, 5] == pytest.approx(1, abs=0.02)


@pytest.mark.parametrize("times", (7, 30, 75))
def test_a_stroke_comes_as_often_as_it_says(times):
    grooves, _ = carved([{"points": [[0.4, 0.2], [0.7, 0.6]], "times": times, "width_mm": 5}])
    row = int(N / 4 * 1.4)  # across 0.4
    assert runs(grooves[row]) == times
    assert not grooves[: N // 4].any() and not grooves[N // 2:].any(), "one half of the tread, no side wall"


def test_a_ring_closes_and_a_mirror_shifts():
    ring, _ = carved([{"points": [[0, 0.4], [1, 0.4]], "width_mm": 6}])
    assert (ring[int(N / 4 * 1.4)] > 0.99).all()
    both, _ = carved([{"points": [[0.2, 0.3], [0.2, 0.5]], "times": 20, "width_mm": 6, "mirror": True}])
    low, high = both[int(N / 4 * 0.6)], both[int(N / 4 * 1.4)]
    assert runs(low) == runs(high) == 20 and (np.minimum(low, high) < 0.1).all(), "half a repeat further"


def test_width_scales_with_the_wheel():
    where = rolled_out()
    share = lambda w: float(vtd_molded.carve(w, vtd_molded.strokes([{"points": [[0, 0.4], [1, 0.4]], "width_mm": 8}]), 0.0005, 0.0005)[0].mean())  # noqa: E731
    small = {**where, "radius": where["radius"] / 10, "scale": where["scale"] / 10, "most": where["most"] / 10}
    small = vtd_molded.carve(small, vtd_molded.strokes([{"points": [[0, 0.4], [1, 0.4]], "width_mm": 8}]), 0.00005, 0.00005)[0].mean()
    assert float(small) == pytest.approx(share(where), rel=0.05)


def test_ribs_stand_out_and_depth_follows_the_points():
    grooves, ribs = carved([{"points": [[0, 0.5, 0.4], [1, 0.5, 0.4]], "on": "side", "width_mm": 8}, {"points": [[0, 0.8], [1, 0.8]], "on": "side", "raised": True}])
    assert grooves.max() == pytest.approx(0.4, abs=0.01) and ribs.max() > 0.99
    assert not grooves[TREAD].any() and not ribs[TREAD].any()


@pytest.mark.parametrize("name", vtd_molded.table())
def test_the_ready_patterns(name):
    grooves, ribs = carved(name)
    part = ~TREAD if name == "sidewall" else TREAD
    assert 0.03 < grooves[part].mean() < 0.45 and not (grooves + ribs)[~part].any()
    share, times = vtd_molded.repeats(grooves[FLAT] - ribs[FLAT], rolled_out())
    if name != "ribs":  # rings do not repeat
        assert share > 0.3, (share, times)


def test_a_wrong_pattern_says_so():
    with pytest.raises(SystemExit, match="road"):
        vtd_molded.strokes("rod")
    with pytest.raises(SystemExit, match="depht"):
        vtd_molded.strokes([{"points": [[0, 0]], "depht": 1}])
    assert vtd_molded.strokes("none") == [] and vtd_molded.strokes(None) == []


# ---------------------------------------------------------------- old rubber and check 48
@pytest.fixture(scope="module")
def wheel(tmp_path_factory):
    folder = tmp_path_factory.mktemp("wheel")
    vtd_image.write_png16(folder / "position.png", (PLACES / EXTENT).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", (NORMALS * 0.5 + 0.5).astype(np.float32))
    for name, value in (("curvature", 128), ("curvature_wide", 128), ("ambient_occlusion", 255), ("ambient_occlusion_far", 255)):
        Image.fromarray(np.full((N, N), value, np.uint8)).save(folder / f"{name}.png")
    island = np.zeros((N, N, 3), np.uint8)
    island[..., 0] = np.where(TREAD, 1, 2)
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": EXTENT.tolist(), "meters_per_px": 0.0011, "bake_size": N}))
    return folder


def build(wheel, work, brief):
    maps = work / "maps"
    maps.mkdir()
    for file in wheel.iterdir():
        (maps / file.name).write_bytes(file.read_bytes())
    (work / "brief.json").write_text(json.dumps({"seed": 7, "size": N, **brief}))
    for script, args in (("vtd_prop.py", ("build", work / "brief.json", maps, "--out", work / "recipe.json")),
                         ("layer_composite.py", (work / "recipe.json", "--out", work / "out", "--save-masks"))):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-2000:]
        assert "WARNING" not in done.stderr + done.stdout
    color = np.asarray(Image.open(work / "out/basecolor.png").convert("RGB"), np.float32) / 255.0
    return {"light": vtd_spectrum.to_lab(color)[..., 0], "rough": vtd_reference.gray(vtd_reference.read_image(work / "out/roughness.png", N)),
            "normal": vtd_reference.read_image(work / "out/normal.png", N)[..., :3] * 2 - 1, "out": work / "out", "maps": maps}


@pytest.fixture(scope="module")
def tire(wheel, tmp_path_factory):
    """One sentence is enough: the type of the object brings the pattern."""
    return build(wheel, tmp_path_factory.mktemp("tire"), {"object": "old tire", "condition": "worn"})


def test_the_floor_of_a_groove_is_dark_and_dull(tire):
    grooves, _ = carved(["road", "sidewall"])
    floor, top = (grooves > 0.95) & TREAD, (grooves < 0.01) & TREAD
    assert np.median(tire["light"][floor]) < 0.6 * np.median(tire["light"][top])
    assert np.median(tire["rough"][floor]) > 0.93 and np.median(tire["rough"][top]) < 0.8
    wall = (grooves > 0.2) & (grooves < 0.8) & TREAD
    tilt = np.linalg.norm(tire["normal"][..., :2], axis=2)
    assert np.median(tilt[wall]) > 3 * np.median(tilt[top]), "the walls are in the normal map"


def test_old_rubber_is_a_torn_film_over_black(tire):
    grooves, _ = carved("road")
    top = tire["light"][(grooves < 0.01) & TREAD]
    low, high = np.percentile(top, (5, 90))
    assert low < 7 and high > 14, (low, high)


def check(job_of, side_o, side_r):
    job = types.SimpleNamespace(rep=vtd_check.Report(), maps=job_of["maps"], covered=FLAT, px=lambda n: 1,
                                map=lambda name, channel: vtd_reference.read_image(job_of["maps"] / f"{name}.png", N),
                                lightness=lambda side: (side_o if side == "o" else side_r)["light"],
                                get=lambda side, channel: (side_o if side == "o" else side_r)["rough"])
    vtd_check.mold_repeats(job)
    return [row["status"] for row in job.rep.rows]


def test_check_48(tire, wheel, tmp_path):
    (tmp_path / "plain").mkdir()
    plain = build(wheel, tmp_path / "plain", {"object": "ring", "condition": "worn", "parts": [{"name": "ring", "material": "rubber"}]})
    assert check(tire, tire, tire) == ["ok", "ok"]
    assert check(tire, plain, tire) == ["FAIL", "FAIL"], "a smooth ring"
    assert check(tire, {**plain, "light": tire["light"]}, tire) == ["ok", "FAIL"], "grooves as glossy as the blocks"
    assert check(tire, tire, plain) == ["skip", "skip"], "nothing to repeat"


# ---------------------------------------------------------------- letters on a circle
def test_letters_follow_the_wheel(tmp_path):
    Image.fromarray(np.full((20, 200, 4), 255, np.uint8)).save(tmp_path / "bar.png")
    ctx = types.SimpleNamespace(base=tmp_path, maps=tmp_path, extent=EXTENT, position=lambda: ((PLACES / EXTENT).astype(np.float32), FLAT),
                                world_normals=lambda: NORMALS, texel_m=lambda: 0.001)
    radius = 0.25
    spec = {"image": "bar.png", "at": [0.5, 0.5 + radius / 0.6, 1.0], "around": [0.5, 0.5, 1.0], "normal": [0, 0, 1], "size_m": 0.3}
    _, alpha = vtd_decals.project(spec, ctx)
    on = alpha > 0.5
    assert np.abs(REACH[on] - radius).max() < 0.0165, "it keeps its distance from the middle"
    middle = np.degrees(ANGLE[on].mean())
    assert middle == pytest.approx(90, abs=1) and np.degrees(np.ptp(ANGLE[on])) == pytest.approx(np.degrees(0.3 / radius), abs=2)
    _, turned = vtd_decals.project({**spec, "turn": 40}, ctx)
    assert np.degrees(ANGLE[turned > 0.5].mean()) == pytest.approx(50, abs=1), "clockwise"
    with pytest.raises(SystemExit, match="radius"):
        vtd_decals.project({**spec, "at": [0.5, 0.5, 1.0]}, ctx)


def test_a_layer_named_with_a_slash_saves_its_mask():
    assert vtd_image.file_name("decal 165/80 R13") == "decal 165-80 R13"
    assert vtd_image.file_name("rust") == "rust"


def test_the_recipe_knows_the_new_words():
    assert {"around", "turn"} <= set(vtd_recipe.SOURCES["decal"])
    assert "molded" in vtd_recipe.SOURCES
