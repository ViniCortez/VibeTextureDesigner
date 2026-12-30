"""The Blender tools on small boxes: bake_mesh_maps.py and render_preview.py. Needs the bpy module or a
`blender` on PATH, else skipped."""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import vtd_maps  # noqa: E402
import vtd_reference as vr  # noqa: E402

SIZE = 128
if importlib.util.find_spec("bpy"):
    BLENDER = [sys.executable]
elif shutil.which("blender"):
    BLENDER = [shutil.which("blender"), "-b", "--factory-startup", "-P"]
else:
    pytest.skip("no Blender here", allow_module_level=True)


def write_box(path: Path, wall: float | None = None, outside: bool = False) -> None:
    """A 40 x 30 x 20 cm box, each face its own UV island; with `wall` a second shell inside it."""
    points, uvs, faces = [], [], []

    def shell(low, high, inward, slot):
        base = len(points)
        points.extend((x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2]))
        for i, corners in enumerate([(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]):
            columns, rows, k = (3, 2, slot + i) if wall is None else (4, 3, slot + i)
            u, v = (k % columns) / columns + 0.05, (k // columns) / rows + 0.05
            w, h = 1 / columns - 0.1, 1 / rows - 0.1
            if outside and i == 5:
                u += 1.0
            first = len(uvs)
            uvs.extend([(u, v), (u + w, v), (u + w, v + h), (u, v + h)])
            face = [f"{base + c + 1}/{first + j + 1}" for j, c in enumerate(corners)]
            faces.append(face[::-1] if inward else face)

    size = (0.4, 0.3, 0.2)
    shell((0, 0, 0), size, False, 0)
    if wall:
        shell((wall,) * 3, tuple(s - wall for s in size), True, 6)
    path.write_text("\n".join(["v %f %f %f" % p for p in points] + ["vt %f %f" % t for t in uvs]
                              + ["f " + " ".join(f) for f in faces]) + "\n")


def write_cup(path: Path) -> None:
    """A square cup of 0.3 m, open at the top, whose inner skin lies on the texels of the outer one."""
    points, uvs, faces = [], [], []
    for inner, half in ((False, 0.15), (True, 0.14)):
        low = 0.01 if inner else 0.0
        corners = [(-half, -half), (half, -half), (half, half), (-half, half)]
        base = len(points)
        points += [(x, low, -y) for x, y in corners] + [(x, 0.3, -y) for x, y in corners]
        for i, face in enumerate([(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (3, 2, 1, 0)]):
            u, v, first = (i % 3) / 3 + 0.03, (i // 3) / 2 + 0.03, len(uvs)
            uvs += [(u, v), (u + 0.27, v), (u + 0.27, v + 0.4), (u, v + 0.4)]
            face = [f"{base + c + 1}/{first + j + 1}" for j, c in enumerate(face)]
            faces.append(face[::-1] if inner else face)
    path.write_text("\n".join(["v %f %f %f" % p for p in points] + ["vt %f %f" % t for t in uvs] + ["f " + " ".join(f) for f in faces]) + "\n")


def blender(script: str, *args) -> str:
    done = subprocess.run([*BLENDER, str(ROOT / "tools/blender" / script), "--", *map(str, args)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    return done.stdout


def bake(mesh: Path, out: Path, *args: str) -> str:
    return blender("bake_mesh_maps.py", "--mesh", mesh, "--out", out, "--size", SIZE, "--samples", 4, "--cpu", *args)


@pytest.fixture(scope="module")
def box(tmp_path_factory):
    folder = tmp_path_factory.mktemp("bake")
    write_box(folder / "box.obj", outside=True)
    maps = folder / "maps"
    maps.mkdir()
    for old in ("curvature_mesh.png", "ambient_occlusion_mesh.png", "material_ids_mesh.json", "island_edge.png"):
        (maps / old).write_text("left by an older bake")
    return maps, bake(folder / "box.obj", maps, "--bevel-radius", "0.004")  # island.png comes without asking


def test_maps_are_padded_and_coverage_tells_the_mesh(box):
    maps, _ = box
    mesh = vr.coverage(maps, SIZE)
    assert abs(mesh.mean() - 5 * (1 / 3 - 0.1) * (1 / 2 - 0.1)) < 0.02  # the UVs of five faces; the sixth lies outside
    reach = vtd_maps.grow(mesh.astype(np.float32), mesh, vtd_maps.MARGIN_PX) > 0
    assert (reach & ~mesh).any()
    for name in ("position", "world_space_normals", "curvature", "ambient_occlusion", "material_id"):
        data = vr.read_image(maps / f"{name}.png").sum(-1)
        assert (data[mesh] > 0).mean() > 0.99, name
        assert (data[reach & ~mesh] > 0).mean() > 0.99, f"{name}: no UV padding"
    assert ((vr.island_ids(maps, SIZE) > 0) == mesh).all()  # ids are for counting: 0 in the gutter
    assert set(np.unique(np.rint(vr.read_image(maps / "material_id.png")[..., 0] * 255))) <= {0, 1}  # ids never blend


def test_a_new_bake_deletes_what_the_old_one_left(box):
    maps, _ = box
    left = [p.name for p in maps.iterdir() if p.stem.endswith("_mesh") or p.stem == "island_edge"]
    assert not left


def test_uvs_outside_the_square_are_reported(box):
    maps, log = box
    info = json.loads((maps / "mesh_info.json").read_text())
    assert info["uv_outside"]["islands"] == [6] and info["uv_outside"]["triangles"] == 2
    assert "island(s) 6" in log
    assert abs(info["uv_coverage"] - vr.coverage(maps, SIZE).mean()) < 1e-3
    assert 6 not in np.unique(vr.island_ids(maps, SIZE))


def test_two_skins_on_the_same_texels_are_baked_from_outside(tmp_path):
    write_cup(tmp_path / "cup.obj")
    log = bake(tmp_path / "cup.obj", tmp_path / "maps", "--only", "world_space_normals", "--only", "position", "--only", "ambient_occlusion")
    info = json.loads((tmp_path / "maps" / "mesh_info.json").read_text())
    assert info["uv_stacked"]["faces"] == 5 and abs(info["uv_stacked"]["share"] - 1.0) < 0.1 and "more sky" in log
    mesh = vr.coverage(tmp_path / "maps", SIZE)
    assert abs(info["uv_coverage"] - mesh.mean()) < 0.02
    place, way = (vr.read_image(tmp_path / "maps" / f"{k}.png")[mesh] for k in ("position", "world_space_normals"))
    outward = ((place[:, [0, 2]] - 0.5) * (way[:, [0, 2]] - 0.5)).sum(-1)
    side = np.abs(way[:, 1] - 0.5) < 0.1
    assert (outward[side] > 0).all() and (way[~side][:, 1] < 0.1).all(), "a texel shows the inside"
    assert np.median(vr.gray(vr.read_image(tmp_path / "maps" / "ambient_occlusion.png"))[mesh]) > 0.95


def test_parts_apart_are_not_stacked(box):
    assert "uv_stacked" not in json.loads((box[0] / "mesh_info.json").read_text())


def test_thin_walls_get_a_shorter_curvature_probe(tmp_path):
    # 2 mm walls: the default 12 mm probe reaches the other side and every texel reads as an edge.
    write_box(tmp_path / "thin.obj", wall=0.002)
    log = bake(tmp_path / "thin.obj", tmp_path / "maps", "--only", "curvature")
    assert "thin walls?" in log
    values = vr.gray(vr.read_image(tmp_path / "maps" / "curvature.png"))[vr.coverage(tmp_path / "maps", SIZE)]
    # The skins are taken apart, so the probe keeps its length: rims of 12 mm on both, and flat walls between them.
    assert ((values > 0.97) | (values < 0.03)).mean() < 0.2
    assert "taken apart for the curvature" in log and "trying" not in log
    assert 0.48 < np.median(values) < 0.52 and (np.abs(values - 0.5) < 0.04).mean() > 0.4


def test_coverage_alone_and_padding_an_old_folder(tmp_path):
    # Maps of an older bake: nothing in the gutter, or (several objects) the ids padded as well.
    write_box(tmp_path / "box.obj")
    maps = tmp_path / "maps"
    bake(tmp_path / "box.obj", maps, "--island")
    padded = {p.name: vr.read_image(p) for p in maps.glob("*.png")}
    mesh = vr.coverage(maps, SIZE)
    for name, data in padded.items():
        vr.write_png16(maps / name, data * mesh[..., None])
    (maps / "coverage.png").unlink()
    pad = lambda *args: subprocess.run([sys.executable, str(ROOT / "tools/vtd_reference.py"), "pad", *map(str, args)],  # noqa: E731
                                       capture_output=True, text=True)
    done = pad(maps, "--out", tmp_path / "again")
    assert done.returncode == 0, done.stderr
    for name, data in padded.items():
        assert np.abs(vr.read_image(tmp_path / "again" / name) - data).max() < 2e-5, name

    ids = vr.read_image(maps / "island.png")
    vr.write_png16(maps / "island.png", vtd_maps.grow(ids, mesh, nearest=True))
    refused = pad(maps)
    assert refused.returncode != 0 and "--only coverage" in refused.stderr
    bake(tmp_path / "box.obj", maps, "--only", "coverage")
    assert pad(maps).returncode == 0
    assert (vr.coverage(maps, SIZE) == mesh).all() and np.abs(vr.read_image(maps / "island.png") - ids).max() < 2e-5


# ---------------------------------------------------------------- render_preview
def render(folder: Path, *args) -> tuple:
    """(what it printed, {picture: pixels}) of one small render of the box."""
    log = blender("render_preview.py", "--mesh", folder / "box.obj", "--textures", folder, "--out", folder / "shot/box", "--engine", "cycles",
                  "--samples", 4, "--resolution", 64, "--views", "hero", "--hdri", "neutral", *args)
    return log, {p.stem: vr.read_image(p)[..., :3] for p in (folder / "shot").glob("*.png")}


def test_the_low_light_shows_gloss_and_turns_with_the_camera(tmp_path):
    write_box(tmp_path / "box.obj")
    stripes = np.where(np.indices((SIZE, SIZE)).sum(0) // 6 % 2, 0.25, 0.7).astype(np.float32)
    vr.write_png16(tmp_path / "basecolor.png", np.full((SIZE, SIZE, 3), 0.2, np.float32))
    even, striped = None, None
    for rough in (np.full_like(stripes, 0.45), stripes):
        vr.write_png16(tmp_path / "roughness.png", rough)
        _, shots = render(tmp_path, "--orbit", "40,220", "--low-light", "hero,orbit_40,orbit_220")
        even, striped = striped, shots
    assert set(even) == {f"box_{view}{low}" for view in ("hero", "orbit_40", "orbit_220") for low in ("", "_low")}
    gap = lambda a, b: float(np.abs(a - b).mean())  # noqa: E731
    assert gap(even["box_hero_low"], striped["box_hero_low"]) > 1.5 * gap(even["box_hero"], striped["box_hero"])
    # The box looks the same from opposite sides: in the low light, not under the sun, which stays where it is.
    turned = {low: gap(even[f"box_orbit_40{low}"], even[f"box_orbit_220{low}"]) for low in ("", "_low")}
    assert turned["_low"] < 0.3 * turned[""], turned


def test_only_a_broken_download_loses_its_white_metal_map(tmp_path):
    # Poly Haven's ammo box had roughness and metal white everywhere. A brass pot has only its metal map white.
    write_box(tmp_path / "box.obj")
    vr.write_png16(tmp_path / "pot_diff_2k.png", np.full((8, 8, 3), 0.5, np.float32))
    vr.write_png16(tmp_path / "metallic.png", np.ones((8, 8), np.float32))
    vr.write_png16(tmp_path / "roughness.png", np.full((8, 8), 0.4, np.float32))
    log, metal = render(tmp_path)
    assert "flat white" not in log
    vr.write_png16(tmp_path / "roughness.png", np.ones((8, 8), np.float32))
    log, broken = render(tmp_path)
    assert "flat white roughness" in log and "flat white metallic" in log
    assert np.abs(metal["box_hero"] - broken["box_hero"]).max() > 0.02


def test_vertices_split_for_nothing_do_not_cut_an_island(tmp_path):
    """An exported mesh may hold every triangle apart: the island map of one had 6694 islands where there are 7."""
    n, points, uvs, faces = 24, [], [], []
    for y in range(n):
        for x in range(n):
            for corners in (((0, 0), (1, 0), (1, 1)), ((0, 0), (1, 1), (0, 1))):
                faces.append(tuple(len(points) + k + 1 for k in range(3)))
                points += [((x + i) / n, 0.0, -(y + j) / n) for i, j in corners]
                uvs += [(0.02 + 0.46 * (x + i) / n + (0.5 if x >= n // 2 else 0.0), 0.02 + 0.96 * (y + j) / n) for i, j in corners]
    lines = [*("v %.6f %.6f %.6f" % p for p in points), *("vt %.6f %.6f" % t for t in uvs), "vn 0 1 0", *("f " + " ".join(f"{k}/{k}/1" for k in f) for f in faces)]
    (tmp_path / "torn.obj").write_text("\n".join(lines) + "\n")
    log = bake(tmp_path / "torn.obj", tmp_path / "maps", "--only", "island")
    assert "2 UV islands" in log, "the cut in the UVs stays, the split vertices are none"
