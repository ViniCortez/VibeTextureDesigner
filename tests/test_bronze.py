"""Aged bronze (rule 68): the patina changes color, gloss, metal and relief together, gold lies only where hands go, check 46.
The body is a wall 0.4 m wide: its left half bulges, its right half is hollow."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import vtd_brief  # noqa: E402
import vtd_check  # noqa: E402
import vtd_image  # noqa: E402
import vtd_morph  # noqa: E402
import vtd_reference  # noqa: E402
import vtd_spectrum  # noqa: E402

N, METERS = 512, 0.4
EVERY = np.ones((N, N), bool)
OUT, HOLLOW = np.s_[:, 30:N // 2 - 40], np.s_[:, N // 2 + 40:-30]


@pytest.fixture(scope="module")
def body(tmp_path_factory):
    folder = tmp_path_factory.mktemp("body")
    rows, u = (np.mgrid[0:N, 0:N] + 0.5) / N
    vtd_image.write_png16(folder / "position.png", np.stack([u, 1.0 - rows, 0.5 + 0.0 * u], axis=2).astype(np.float32))
    vtd_image.write_png16(folder / "world_space_normals.png", np.full((N, N, 3), (0.5, 0.5, 1.0), np.float32))
    bend = vtd_morph.gaussian_filter(np.where(u < 0.5, 190.0, 66.0).astype(np.float32), 12).astype(np.uint8)
    for name, value in (("curvature", np.full((N, N), 128, np.uint8)), ("curvature_wide", bend), ("ambient_occlusion", np.full((N, N), 255, np.uint8)),
                        ("ambient_occlusion_far", np.full((N, N), 255, np.uint8))):
        Image.fromarray(value).save(folder / f"{name}.png")
    island = np.zeros((N, N, 3), np.uint8)
    island[..., 0] = 1
    Image.fromarray(island).save(folder / "island.png")
    (folder / "mesh_info.json").write_text(json.dumps({"bbox_size_m": [METERS, METERS, METERS], "meters_per_px": METERS / N, "bake_size": N}))
    return folder


def bronze(body, work, condition="worn", material="bronze", **params):
    maps = work / "maps"
    maps.mkdir()
    for file in body.iterdir():
        (maps / file.name).write_bytes(file.read_bytes())
    (work / "brief.json").write_text(json.dumps({"object": "old plaque", "seed": 7, "size": N, "condition": condition,
                                                 "parts": [{"name": "body", "material": material, "params": params}]}))
    for script, args in (("vtd_prop.py", ("build", work / "brief.json", maps, "--out", work / "recipe.json")),
                         ("layer_composite.py", (work / "recipe.json", "--out", work / "out"))):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / script), *map(str, args)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-2000:]
    color = np.asarray(Image.open(work / "out/basecolor.png").convert("RGB"), np.float32) / 255.0
    rough, metal = (vtd_reference.gray(vtd_reference.read_image(work / f"out/{c}.png", N)) for c in ("roughness", "metallic"))
    xy = vtd_reference.read_image(work / "out/normal.png", N)[..., :2] * 2 - 1
    tilt = np.linalg.norm(xy - np.stack([vtd_morph.gaussian_filter(xy[..., k].astype(np.float32), 2.0) for k in (0, 1)], 2), axis=-1)
    return {"lab": vtd_spectrum.to_lab(color), "rough": rough, "metal": metal, "tilt": tilt}


@pytest.fixture(scope="module")
def old(body, tmp_path_factory):
    return bronze(body, tmp_path_factory.mktemp("old"), rubbed=0)


@pytest.fixture(scope="module")
def handled(body, tmp_path_factory):
    where = {"source": "line", "points": [[0.25, 0.9, 0.5], [0.25, 0.6, 0.5]], "width_m": 0.03, "soft_m": 0.02}
    return bronze(body, tmp_path_factory.mktemp("handled"), rubbed=0.05, rubbed_where=where)


def test_patina_sits_in_hollows(old):
    assert old["metal"][OUT].mean() > old["metal"][HOLLOW].mean() + 0.2
    assert old["lab"][HOLLOW][..., 1].mean() < old["lab"][OUT][..., 1].mean() - 0.8, "greener"


def test_every_channel_changes_with_it(old):
    film, bare, dull, pits = vtd_check.patina(old["metal"], old["rough"], old["tilt"], EVERY, 2)
    assert film > 0.1 and bare > 0.1
    assert dull > 0.07 and pits > 2


def test_its_border_is_no_line(old):
    step = np.abs(np.diff(old["metal"], axis=1))
    assert np.percentile(step, 99) < 0.12, "the metal fades"


def test_gold_lies_only_where_hands_go(handled):
    gold = vtd_morph.gaussian_filter(handled["lab"][..., 2], 3.0) > 11
    rows, u = (np.mgrid[0:N, 0:N] + 0.5) / N
    near = (abs(u - 0.25) < 0.16) & (rows < 0.52)
    assert gold.sum() > 0.01 * N * N
    assert (gold & ~near).sum() < 0.02 * gold.sum()
    assert handled["metal"][gold].mean() > 0.9 and handled["rough"][gold].mean() < 0.27


def test_a_new_casting_is_bare(body, tmp_path):
    clean = bronze(body, tmp_path, condition="clean")
    assert (clean["metal"] > 0.85).mean() > 0.8
    calm = vtd_brief.library("conditions")["calm"]["bronze"]
    for key, row in calm.items():
        values = [row[c] for c in ("clean", "light", "used", "worn", "heavy")]
        assert values == sorted(values) and values[0] < 0.05, key


def test_patina_keeps_to_a_mask(body, tmp_path):
    side = np.zeros((N, N), np.uint8)
    side[:N // 2] = 255
    Image.fromarray(side).save(tmp_path / "side.png")
    metal = bronze(body, tmp_path, patina_where={"source": "side.png"}, follow=5, rubbed=0)["metal"]
    assert metal[:N // 2 - 20].mean() < metal[N // 2 + 20:].mean() - 0.3


@pytest.mark.parametrize("text, material", [("old bronze statue", "bronze"), ("bronze plaque with green patina", "bronze"), ("busto de bronze", "bronze"),
                                            ("brass lamp", "brass"), ("copper pot", "copper")])
def test_a_sentence_finds_it(text, material):
    assert vtd_brief.complete({"object": text})[0]["parts"][0]["material"] == material


# ---------------------------------------------------------------- check 46
def test_a_tint_is_no_patina(old):
    """The same picture with one gloss, or on metal that is metal everywhere."""
    film, bare, dull, pits = vtd_check.patina(old["metal"], np.full((N, N), 0.3, np.float32), np.full((N, N), 0.01, np.float32), EVERY, 2)
    assert dull == pytest.approx(0) and pits == pytest.approx(1)
    assert vtd_check.patina(np.ones((N, N), np.float32), old["rough"], old["tilt"], EVERY, 2)[2] is None


def test_the_tinted_brass_of_before_fails(body, tmp_path):
    brass = bronze(body, tmp_path, material="brass", color=[0.27, 0.247, 0.231], verdigris=0.8)
    assert vtd_check.patina(brass["metal"], brass["rough"], brass["tilt"], EVERY, 2)[0] < 0.025
