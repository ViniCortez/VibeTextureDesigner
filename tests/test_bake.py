"""bake_mesh_maps.py on small boxes. Needs the bpy module or a `blender` on PATH, else skipped."""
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
SCRIPT = ROOT / "tools" / "blender" / "bake_mesh_maps.py"
if importlib.util.find_spec("bpy"):
    BLENDER = [sys.executable, str(SCRIPT), "--"]
elif shutil.which("blender"):
    BLENDER = [shutil.which("blender"), "-b", "--factory-startup", "-P", str(SCRIPT), "--"]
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


def bake(mesh: Path, out: Path, *args: str) -> str:
    done = subprocess.run([*BLENDER, "--mesh", str(mesh), "--out", str(out), "--size", str(SIZE), "--samples", "4",
                           "--cpu", *args], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    return done.stdout


@pytest.fixture(scope="module")
def box(tmp_path_factory):
    folder = tmp_path_factory.mktemp("bake")
    write_box(folder / "box.obj", outside=True)
    maps = folder / "maps"
    maps.mkdir()
    for old in ("curvature_mesh.png", "ambient_occlusion_mesh.png", "material_ids_mesh.json", "island_edge.png"):
        (maps / old).write_text("left by an older bake")
    return maps, bake(folder / "box.obj", maps, "--island", "--bevel-radius", "0.004")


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


def test_thin_walls_get_a_shorter_curvature_probe(tmp_path):
    # 2 mm walls: the default 12 mm probe reaches the other side and every texel reads as an edge.
    write_box(tmp_path / "thin.obj", wall=0.002)
    log = bake(tmp_path / "thin.obj", tmp_path / "maps", "--only", "curvature")
    assert "thin walls?" in log
    values = vr.gray(vr.read_image(tmp_path / "maps" / "curvature.png"))[vr.coverage(tmp_path / "maps", SIZE)]
    assert ((values > 0.97) | (values < 0.03)).mean() < 0.1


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
