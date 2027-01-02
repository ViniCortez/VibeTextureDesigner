"""vtd_prop.py: briefs for props with only a photo or a description."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import vtd_prop  # noqa: E402
import vtd_reference  # noqa: E402
from vtd_maps import write_png16  # noqa: E402


def test_every_wear_layer_names_a_known_effect_and_class():
    import vtd_brief
    import vtd_regions
    lib = json.loads((TOOLS.parent / "library" / "conditions.json").read_text())
    for name, rows in lib["effects"].items():
        for row in rows:
            assert row["effect"] in vtd_regions.EFFECTS and set(row.get("classes", [])) <= set(vtd_regions.CLASSES), name
    for name, condition in lib["conditions"].items():
        assert set(condition["wear"]) <= set(lib["effects"]), name
    own = {"wood_aged", "iron_forged", "marble", "steel_rusting", "zinc_weathered", "stone_weathered", "bronze", "wicker", "cane_bound", "rubber_aged", "tree_bark", "rock", "rubber_dipped", "tin_rusted", "paper_label", "soil", "gilding", "chipboard", "leather_worn", "concrete_painted", "plastic_aged", "cloth_coated", "rope", "wood_oiled"}  # materials with an exposure of their own, unlike their class's
    assert set(lib["exposure"]) - own == set(lib["ages"]) | {"glass", "lens"} == set(vtd_regions.CLASSES)
    assert own <= set(vtd_brief.materials())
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


def test_a_wide_gutter_is_padded_to_its_end(tmp_path):
    # It grew by one texel a round, 4096 rounds at most: an oil drum of 4096 px was still in it after eleven minutes.
    isl = np.zeros((4, 10000), np.int64)
    isl[1:3, :8], isl[1:3, 9980:9990] = 1, 2
    ids = np.where(isl == 2, 3, 2).astype(np.int32)
    ids[isl == 1] = 1
    (tmp_path / "island.png").write_bytes(b"")
    vtd_prop.pad_part_ids(ids, tmp_path, 10000, {"ids": isl})
    assert ids[0, 4900] == 1 and ids[3, 5100] == 3 and ids[0, -1] == 3, "each texel takes the nearest island, however far"
    ids = np.where(isl == 1, 0, 2).astype(np.int32)  # an island no part has: the gutter takes the nearest one that has
    vtd_prop.pad_part_ids(ids, tmp_path, 10000, {"ids": isl})
    assert (ids[isl == 1] == 0).all() and ids[0, 20] == 2


def folded_board(folder: Path, n: int, baked: int) -> float:
    """fold_edge.png of one island of 1 m with a fold down its middle, and how wide its band is, in m."""
    pos, facing = np.zeros((n, n, 3), np.float32), np.full((n, n, 3), (0.5, 0.5, 1.0), np.float32)
    rows, cols = np.mgrid[0:n, 0:n]
    pos[:] = np.stack([cols / n, 1 - rows / n, np.full((n, n), 0.5)], -1)
    facing[:, n // 2:] = (1.0, 0.5, 0.5)
    ids = np.zeros((n, n, 3), np.uint8)
    ids[2:-2, 2:-2, 0] = 1
    write_png16(folder / "position.png", pos)
    write_png16(folder / "world_space_normals.png", facing)
    Image.fromarray(ids).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [1, 1, 0.1], "bake_size": baked, "meters_per_px": 1.0 / baked}))
    vtd_prop.fold_edge_map(folder, n)
    band = np.asarray(Image.open(folder / "fold_edge.png"))
    assert band.shape == (n, n)
    return float((band[n // 2] > 127).mean())


def test_the_band_of_a_fold_is_as_wide_in_meters_at_every_size(tmp_path):
    # The texels in 4 cm were multiplied by 2048 / size: a build at a quarter of the size drew a band 16 times too wide.
    # And a second build in the same folder drew nothing: the map of the first one stayed.
    wide = [folded_board(tmp_path, n, baked) for n, baked in ((512, 512), (1024, 1024), (512, 2048))]
    assert max(wide) < 1.15 * min(wide), wide
    assert 0.06 < wide[0] < 0.13, wide


def test_a_grey_16_bit_image_is_a_mask_like_any_other(tmp_path):
    # Its first column was read as the whole picture: the boards of a bucket got 4 % of the texels in place of 91 %.
    gray = np.zeros((32, 32), np.uint16)
    gray[:, 8:] = 65535
    Image.fromarray(gray).save(tmp_path / "boards.png")
    Image.fromarray((gray > 0).astype(np.uint8) * 255).save(tmp_path / "grey8.png")
    for where in ({"mask": str(tmp_path / "boards.png")}, {"mask": str(tmp_path / "grey8.png")}, {"map": "boards"}, {"map": {"name": "boards", "channel": "g"}}):
        assert np.array_equal(vtd_prop.part_mask(where, tmp_path, 32, {}), gray > 0), where


def test_images_are_found_beside_the_recipe_the_brief_or_here(tmp_path):
    recipe, brief, here = (tmp_path / n for n in ("work", "briefs", "here"))
    for folder, names in ((recipe, ["both.png", "own.png"]), (brief, ["both.png", "mask.png", "scan"]), (here, ["old.png"])):
        folder.mkdir()
        for name in names:
            (folder / name).write_bytes(b"") if "." in name else (folder / name).mkdir()
    found = vtd_prop.find_files({
        "base_normal": {"file": "own.png", "smooth": 2}, "decals": [{"image": "mask.png"}],
        "parts": [{"name": "a", "where": {"mask": "both.png", "and": [{"mask": "old.png"}]}}, {"name": "b", "textures": "scan"},
                  {"name": "c", "textures": "scan:rough_wood"}],
        "layers": [{"name": "x", "mask": {"source": "map:sky", "ops": [{"op": "max", "source": "mask.png"}]}}, {"name": "y", "mask": "noise"}]},
        [recipe, brief, here])
    assert found["base_normal"] == {"file": "own.png", "smooth": 2}, "beside the recipe, as layer_composite.py looks for it"
    assert found["parts"][0]["where"] == {"mask": str(recipe / "both.png"), "and": [{"mask": str(here / "old.png")}]}
    assert found["parts"][1]["textures"] == str(brief / "scan") and found["parts"][2]["textures"] == "scan:rough_wood"
    assert found["decals"][0]["image"] == found["layers"][0]["mask"]["ops"][0]["source"] == str(brief / "mask.png")
    assert found["layers"][1]["mask"] == "noise"
    with pytest.raises(SystemExit, match="no file gone.png: looked in .*work, .*briefs"):
        vtd_prop.find_files({"parts": [{"name": "a", "where": {"mask": "gone.png"}}]}, [recipe, brief])


def test_a_board_keeps_its_grain_to_its_end_and_a_door_has_rails(tmp_path):
    # The grain turned along the edge at the end of every board, which drew a chevron on the staves of a bucket.
    n = 256
    pos, facing, ids = np.zeros((n, n, 3), np.float32), np.full((n, n, 3), (0.5, 0.5, 1.0), np.float32), np.zeros((n, n), np.uint8)
    rows, cols = np.mgrid[0:n, 0:n]
    for number, (left, wide) in enumerate(((16, 24), (80, 140)), 1):  # on 1 m: a board of 9 cm and a door of 55 cm, both 86 cm tall
        s = np.s_[18:n - 18, left:left + wide]
        ids[s] = number
        pos[s] = np.stack([cols / n, 1 - rows / n, np.full((n, n), 0.5)], -1)[s]
    write_png16(tmp_path / "position.png", pos)
    write_png16(tmp_path / "world_space_normals.png", facing)
    Image.fromarray(np.stack([ids, ids * 0, ids * 0], -1)).save(tmp_path / "island.png")
    (tmp_path / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [1.0, 1.0, 0.1]}))
    Image.new("RGB", (n, n)).save(tmp_path / "grain_dir.png")  # left there by a build with other parts
    vtd_prop.island_edge_map(tmp_path, n)
    vtd_prop.grain_dir_map(tmp_path, n, np.zeros((n, n), np.int32))
    grain = np.asarray(Image.open(tmp_path / "grain_dir.png"), np.float32) / 127.5 - 1
    assert (grain[ids == 1][:, 1] > 0.98).all(), "up and down to its end"
    assert grain[n // 2, 90, 1] > 0.98 and grain[20, 150, 0] > 0.9, "a door: stiles up, rails across"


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


def test_the_albedo_keeps_the_hue_of_a_dark_color():
    # Green and blue of a dark brown stool were both cut at 28, and the brown came out wine red: #473024 gave #331c1c for #422918.
    lab = lambda c: vtd_reference.srgb_to_lab(np.asarray(c)[None])[0]  # noqa: E731
    for photo, true, most in (("#473024", "#422918", 4), ("#3f2a21", "#422918", 6), ("#2b5087", "#2a437c", 5), ("#433f3d", "#2c2521", 4)):
        off = np.linalg.norm(lab(vtd_prop.sheen_free(vtd_reference.hex_srgb(photo))) - lab(vtd_reference.hex_srgb(true)))
        assert off < most, f"{photo}: {off:.1f} delta E"


def test_the_palette_does_not_call_a_soft_light_matte(tmp_path, capsys):
    # A barrel of roughness 0.36 and a jug of 0.48 read as "matte, roughness 0.7+": the light had no highlight for anything.
    picture = np.full((300, 300, 3), 0.15, np.float32)
    picture[60:240, 60:150], picture[60:240, 150:240] = (0.28, 0.42, 0.53), (0.6, 0.3, 0.2)
    def hints(name):
        Image.fromarray((picture * 255).astype(np.uint8)).save(tmp_path / name)
        vtd_prop.cmd_palette(argparse.Namespace(photo=str(tmp_path / name), k=3, texture=False, metal=False, sheen=0.03))
        return capsys.readouterr().out
    assert "matte" not in hints("soft.png") and "cannot tell: no highlight on anything" in hints("soft.png")
    picture[80:220:8, 180:210] = 0.98  # strips of light on one of them
    lit = hints("hard.png")
    assert "glossy" in lit and "matte" in lit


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


def quilt(folder, n=256, deep=0.03):
    """A cushion 256 mm wide seen from the front, one island, with a slit across the middle that is folded in: both of its sides
    lie on the same height."""
    import vtd_reference
    rows, cols = np.mgrid[0:n, 0:n].astype(np.float32)
    away = np.abs(rows - n / 2)
    slit = np.clip(1.0 - away / 24.0, 0.0, 1.0)  # 24 texels of cloth on each side run inwards, not down
    up = np.where(away < 24, 0.5, 0.5 - np.sign(rows - n / 2) * (away - 24) / n)
    pos = np.stack([(cols + 0.5) / n, up, 0.9 - slit * deep / 0.1], axis=2)
    folder.mkdir(exist_ok=True)
    vtd_reference.write_png16(folder / "position.png", pos.astype(np.float32))
    island = np.zeros((n, n, 3), np.uint8)
    island[..., 0] = 1
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [0.256, 0.256, 0.1], "meters_per_px": 0.001, "bake_size": n}))
    return folder


def test_a_row_from_point_to_point_is_one_thin_line(tmp_path):
    maps = quilt(tmp_path / "maps", deep=0.0)
    row = vtd_prop.stitch_mask({"points": [[0.2, 0.8, 0.9], [0.6, 0.8, 0.9], [0.6, 0.65, 0.9]], "facing": "depth", "stitch_mm": 6, "gap_mm": 2}, maps, 256, {})
    ys, xs = np.nonzero(row > 0.5)
    assert xs.min() == pytest.approx(51, abs=3) and xs.max() == pytest.approx(153, abs=3)
    level = row[:, 60:140] > 0.5
    assert level.any(axis=0).mean() == pytest.approx(0.75, abs=0.1), "6 mm of thread, 2 mm of gap"
    assert 1 <= np.count_nonzero(level.any(axis=1)) <= 3


def test_the_thread_of_a_quilted_seam_lies_in_the_bottom_of_the_slit_once(tmp_path):
    # Rule 60: seen from the front both sides of the slit lie on the line, and the row came out twice.
    maps = quilt(tmp_path / "maps")
    spec = {"points": [[0.1, 0.5, 0.9], [0.9, 0.5, 0.9]], "facing": "depth"}
    cache: dict = {}
    row = vtd_prop.stitch_mask({**spec, "pull_mm": 6}, maps, 256, cache)[:, 40:216] > 0.5
    lines = np.flatnonzero(row.any(axis=1))
    assert len(lines) <= 3 and abs(lines.mean() - 128) < 2, lines
    pull = cache["pull"][:, 128]
    assert np.argmax(pull) == pytest.approx(128, abs=2) and pull[0] < 0.05, "deepest at the thread, gone at the edge of the panel"
    assert np.abs(np.diff(cache["pull"], axis=0)).max() < 0.12, "no step where the pull ends"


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


def test_every_printed_word_has_a_file_of_its_own(tmp_path):
    # Two signs without letters, or one word in two colors, were written to the same file: both showed the last one.
    words = [{"text": "\u2602"}, {"text": "\u21c8"}, {"text": "OPEN", "color": "#ffffff"}, {"text": "OPEN", "color": "#000000"},
             {"shape": "arrow", "color": "#ffffff"}, {"shape": "arrow", "color": "#000000"}]
    layers, _ = vtd_prop.decal_layers({"decals": [{**word, "at": [0.5, 0.5, 0.5], "size_m": 0.05} for word in words]}, tmp_path)
    assert len({Path(layer["decal"]["image"]).read_bytes() for layer in layers}) == len(words)
