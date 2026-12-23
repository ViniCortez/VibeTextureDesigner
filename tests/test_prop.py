"""vtd_prop.py: briefs for props with only a photo or a description."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import vtd_prop  # noqa: E402


def test_every_wear_layer_names_a_known_effect_and_class():
    import vtd_regions
    lib = json.loads((TOOLS.parent / "library" / "conditions.json").read_text())
    for name, rows in lib["effects"].items():
        for row in rows:
            assert row["effect"] in vtd_regions.EFFECTS and set(row.get("classes", [])) <= set(vtd_regions.CLASSES), name
    for name, condition in lib["conditions"].items():
        assert set(condition["wear"]) <= set(lib["effects"]), name
    assert set(lib["exposure"]) == set(lib["ages"]) | {"glass", "lens"} == set(vtd_regions.CLASSES)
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


def test_parts_pad_into_the_gutter_from_the_nearest_island(tmp_path):
    # Rule 48: the default part ("rest") used to keep the whole gutter, so a small wooden knob sat
    # in a gutter of brass. Every gutter texel now takes the part of the nearest island texel.
    isl = np.zeros((16, 16), np.int64)
    isl[2:6, 2:6] = 1    # big island (brass, part 1)
    isl[10:13, 10:13] = 2  # small island (knob, part 2)
    ids = np.ones((16, 16), np.int32)  # "rest" took every texel, gutter included
    ids[isl == 2] = 2
    (tmp_path / "island.png").write_bytes(b"")  # only its presence is read; the ids come from the cache
    changed = vtd_prop.pad_part_ids(ids, tmp_path, 16, {"ids": isl})
    assert changed > 0
    assert ids[14, 14] == 2 and ids[9, 11] == 2      # next to the knob: knob
    assert ids[0, 0] == 1 and ids[7, 3] == 1         # next to the brass: brass
    assert (ids[isl == 1] == 1).all() and (ids[isl == 2] == 2).all()  # islands untouched


def test_metal_f0_skips_reflections_and_highlights():
    # Rule 48: a polished metal's photo is mostly dark reflections; the F0 is the lit band.
    import vtd_reference
    rng = np.random.default_rng(0)
    dark = np.tile([[0.45, 0.22, 0.05]], (700, 1))        # reflections of the room
    lit = np.tile([[0.80, 0.58, 0.42]], (250, 1))          # the metal's own color
    white = np.tile([[0.98, 0.97, 0.96]], (50, 1))         # specular highlights
    px = np.clip(np.concatenate([dark, lit, white]) + rng.normal(0, 0.01, (1000, 3)), 0, 1)
    lab = vtd_reference.srgb_to_lab(px)
    f0 = vtd_reference.hex_srgb(vtd_prop.metal_f0(px, lab))
    assert np.abs(f0 - np.array([0.80, 0.58, 0.42])).max() < 0.05


def test_defaults_weigh_material_words():
    # Rule 50: "glazed ceramic pot with lid" shares "pot" and "lid" with cookware and was
    # textured as brass until material words counted double.
    import subprocess
    def kind(text):
        out = subprocess.run([sys.executable, str(TOOLS / "vtd_prop.py"), "defaults", text],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)["type"]
    assert kind("glazed ceramic pot with lid") == "pottery"
    assert kind("brass pot with lid") == "cookware"
    assert kind("cooking pot") == "cookware"


def test_band_follows_a_plane_across_the_object(tmp_path):
    # Rule 51: packing tape and straps are strips across the object, placed by a plane in 3D,
    # straight along their length and crisp at their sides (a sheet, not dirt).
    import vtd_reference
    n = 64
    rows, cols = np.mgrid[0:n, 0:n].astype(np.float32)
    pos = np.zeros((n, n, 3), np.float32)
    pos[..., 0] = (cols + 0.5) / n          # x runs along u
    pos[..., 1] = 1.0 - (rows + 0.5) / n    # up runs along v
    pos[..., 2] = 0.5
    vtd_reference.write_png16(tmp_path / "position.png", pos)
    (tmp_path / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [0.64, 0.64, 0.2]}))
    strap = vtd_prop.band_mask({"axis": "up", "at": 0.5, "width_m": 0.1, "ragged_m": 0}, tmp_path, n)
    hit_rows = np.nonzero(strap.any(1))[0]
    assert strap[hit_rows].all()                     # straight across the whole object
    assert 9 <= len(hit_rows) <= 11                   # 0.1 m of 0.64 m on 64 texels
    assert abs(hit_rows.mean() - (n - 1) / 2) < 1.0   # at half height
    tape = vtd_prop.band_mask({"axis": "x", "at": 0.25, "width_m": 0.08, "ragged_m": 0, "torn_m": 0,
                               "along": {"axis": "up", "min": 0.75}}, tmp_path, n)
    assert tape[:14].any() and not tape[20:].any()   # only near the top
    assert not tape[:, 32:].any()                     # only around x = 0.25
    edges = np.abs(np.diff(tape.astype(np.int8), axis=1)).sum()
    assert edges == 2 * tape.any(1).sum()             # one clean step at each side, no fade


def test_defaults_know_cardboard_boxes():
    # Rule 51: "cardboard box" used to come back as a painted steel toolbox.
    import subprocess
    def kind(text):
        out = subprocess.run([sys.executable, str(TOOLS / "vtd_prop.py"), "defaults", text],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)["type"]
    assert kind("old cardboard box with packing tape") == "cardboard_box"
    assert kind("metal toolbox") == "toolbox"
    assert kind("ammo box") == "ammo_box"


def test_cardboard_is_paper():
    import vtd_regions
    assert vtd_prop.MATERIAL_CLASS["cardboard"] == "paper"
    assert vtd_prop.MATERIAL_CLASS["packing_tape"] == "plastic"
    assert "paper" in vtd_regions.CLASSES
    rules = json.loads((TOOLS.parent / "library" / "material_rules.json").read_text())["classes"]
    assert rules["paper"]["chips"] == 0 and rules["paper"]["rust"] == "runoff" and rules["paper"]["metallic"] is False


def test_leather_is_its_own_class():
    # Rule 52: leather used to fall under "fabric" (no scratches, no class of its own) and had
    # no material; "leather ottoman" came back as generic plastic.
    import subprocess
    import vtd_regions
    assert vtd_prop.MATERIAL_CLASS["leather"] == "leather"
    assert "leather" in vtd_regions.CLASSES
    rules = json.loads((TOOLS.parent / "library" / "material_rules.json").read_text())["classes"]
    assert rules["leather"]["chips"] == 0 and rules["leather"]["metallic"] is False
    out = subprocess.run([sys.executable, str(TOOLS / "vtd_prop.py"), "defaults", "dark brown leather ottoman"],
                         capture_output=True, text=True, check=True).stdout
    assert json.loads(out)["type"] == "leather_furniture"


def test_palette_takes_the_sheen_off_dark_colors():
    # Rule 52: the ottoman's leather (#2c2521) rendered as #433f3d under the neutral HDRI, the
    # same +0.031 linear on every channel; the photo color made the photo-only version 14 dE off.
    import vtd_reference
    def lab(hexcol):
        return vtd_reference.srgb_to_lab(np.asarray(vtd_reference.hex_srgb(hexcol))[None])[0]
    dark = vtd_prop.sheen_free(vtd_reference.hex_srgb("#433f3d"))
    assert np.linalg.norm(vtd_reference.srgb_to_lab(dark[None])[0] - lab("#2c2521")) < 2.5
    light = vtd_prop.sheen_free(vtd_reference.hex_srgb("#c8b8a0"))
    assert np.linalg.norm(vtd_reference.srgb_to_lab(light[None])[0] - lab("#c8b8a0")) < 4.0  # a few % on light colors
    assert vtd_prop.sheen_free(np.zeros(3)).min() > 0.1  # never under sRGB 30


def test_stitches_are_dashed_along_the_seam(tmp_path):
    # Rule 52: a row of thread across a panel, dashed in 3D at the stitch length.
    import vtd_reference
    n = 128
    rows, cols = np.mgrid[0:n, 0:n].astype(np.float32)
    pos = np.zeros((n, n, 3), np.float32)
    pos[..., 0] = (cols + 0.5) / n
    pos[..., 1] = 1.0 - (rows + 0.5) / n
    pos[..., 2] = 0.5
    vtd_reference.write_png16(tmp_path / "position.png", pos)
    (tmp_path / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [0.128, 0.128, 0.05],
                                                          "meters_per_px": 0.001, "bake_size": n}))
    row = vtd_prop.stitch_mask({"band": {"axis": "up", "at": 0.5}, "stitch_mm": 6, "gap_mm": 3, "width_mm": 1.0},
                               tmp_path, n, {})
    hit = np.nonzero(row.max(1) > 0.5)[0]
    assert 1 <= len(hit) <= 2 and abs(hit.mean() - (n - 1) / 2) <= 1.0   # one thin row at half height
    line = row[hit].max(0) > 0.5
    runs = np.diff(np.flatnonzero(np.diff(np.r_[0, line.astype(np.int8), 0])))[::2]
    assert 12 <= len(runs) <= 16                       # 128 mm / 9 mm per stitch
    assert np.all((runs[1:-1] >= 5) & (runs[1:-1] <= 7))  # 6 mm stitches with clean gaps


def test_pebble_grain_is_a_crevice_network():
    # Rule 52: leather grain is a net of narrow crevices between flat, raised cells, not round dots or
    # clouds. On the ottoman's scan the crevices take about a fifth of the surface and join up everywhere:
    # tests/test_engine.py holds the net itself, this one the shares a recipe counts on.
    import vtd_grunge
    n = 192
    rows, cols = np.mgrid[0:n, 0:n].astype(np.float32)
    meters = np.stack([cols * 0.0009, rows * 0.0009, np.full_like(cols, 0.3)], -1).astype(np.float32)
    valid = np.ones((n, n), bool)
    crev = vtd_grunge.generate("pebble", meters, valid, {"size": 0.008, "seed": 1})
    cells = vtd_grunge.generate("pebble", meters, valid, {"size": 0.008, "seed": 1, "output": "cells"})
    assert 0.12 < (crev > 0.5).mean() < 0.32 and 0.25 < (crev > 0.15).mean() < 0.55
    assert (cells > 0.9).mean() > 0.3, "flat on top"
    assert np.corrcoef(crev.ravel(), cells.ravel())[0, 1] < -0.3   # domes sit between the crevices
