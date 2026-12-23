"""Tests for tools/vtd_compare.py (rule 39: pale spots, amount and position).

Run from the repo root:  python -m pytest tests -q   (numpy and Pillow only)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]

import measured_prop as mp  # noqa: E402
import vtd_compare as vc  # noqa: E402

S = 400


def painted_object(seed: int, pale=None) -> np.ndarray:
    """A flat orange 'object' (a rounded square) on a dark grey background, with fine grain
    and optional pale marks: pale(yy, xx) -> bool mask."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:S, 0:S]
    img = np.full((S, S, 3), 0.18, np.float32)
    obj = (np.abs(yy - S / 2) < 150) & (np.abs(xx - S / 2) < 150)
    paint = np.array([0.62, 0.22, 0.12], np.float32) * (1 + 0.04 * rng.standard_normal((S, S, 1)))
    img = np.where(obj[..., None], paint, img)
    if pale is not None:
        m = pale(yy, xx) & obj
        img = np.where(m[..., None], np.array([0.85, 0.7, 0.62], np.float32), img)
    return np.clip(img, 0, 1)


def save(path: Path, img: np.ndarray) -> Path:
    Image.fromarray((img * 255).astype(np.uint8)).save(path)
    return path


def rim_flecks(yy, xx):
    """Small crisp flecks near the object's border, like the jerrycan's chalky rims."""
    rng = np.random.default_rng(3)
    border = (np.abs(np.abs(yy - S / 2) - 140) < 8) | (np.abs(np.abs(xx - S / 2) - 140) < 8)
    return border & (rng.random((S, S)) < 0.25)


def centre_clouds(yy, xx):
    """Large soft pale clouds in the middle of the panel, where the reference has none."""
    return ((yy - 170) ** 2 + (xx - 180) ** 2 < 26 ** 2) | ((yy - 240) ** 2 + (xx - 230) ** 2 < 22 ** 2)


def test_same_image_has_no_critical_difference(tmp_path):
    ref = save(tmp_path / "ref.png", painted_object(1, rim_flecks))
    res = save(tmp_path / "res.png", painted_object(2, rim_flecks))
    rep = vc.compare_render(res, ref, tmp_path / "same")
    assert not [d for d in rep["differences"] if d["severity"] == "critical"], rep["differences"][:3]
    for name in ("01_board", "02_saturation", "03_median", "05_highpass", "06_pale", "07_dark", "09_regions"):
        assert (tmp_path / "same" / f"{name}.jpg").is_file()
    assert (tmp_path / "same" / "report.md").read_text().startswith("# Render comparison")


def test_pale_clouds_in_the_wrong_place_are_critical(tmp_path):
    ref = save(tmp_path / "ref.png", painted_object(1, rim_flecks))
    res = save(tmp_path / "res.png", painted_object(2, centre_clouds))
    rep = vc.compare_render(res, ref, tmp_path / "wrong")
    crit = [d for d in rep["differences"] if d["severity"] == "critical"]
    assert crit, "pale clouds in the centre must be a critical difference"
    assert any("pale" in d["what"] for d in crit)
    p = rep["placement"]["pale_cloud"]
    assert p is not None and p["misplaced"] > 0.5
    assert json.loads((tmp_path / "wrong" / "report.json").read_text())["verdict"].startswith("critical")


def test_a_result_made_from_a_photo_is_not_judged_by_places(tmp_path):
    # Every photo-only build ended in "critical differences: not done": nobody can put a fleck where only the original's maps have it.
    def elsewhere(yy, xx):  # as many, in two rings on the open panel
        ring = np.maximum(np.abs(yy - S / 2), np.abs(xx - S / 2))
        return ((np.abs(ring - 60) < 8) | (np.abs(ring - 90) < 8)) & (np.random.default_rng(3).random((S, S)) < 0.25)
    ref = save(tmp_path / "ref.png", painted_object(1, rim_flecks))
    res = save(tmp_path / "res.png", painted_object(2, elsewhere))
    judge = lambda name, **more: vc.compare_render(res, ref, tmp_path / name, **more)["differences"]  # noqa: E731
    assert any(d["severity"] == "critical" and "pale" in d["what"] for d in judge("by place"))
    fair = judge("by amount", photo_only=True)
    assert not [d for d in fair if d["severity"] == "critical"] and {d["region"] for d in fair} <= {"whole object"}, fair[:3]
    assert "not by their places" in (tmp_path / "by amount/report.md").read_text()
    res = save(tmp_path / "res.png", painted_object(2, centre_clouds))  # clouds in place of flecks are still wrong
    assert any(d["severity"] == "critical" and "pale clouds" in d["what"] for d in judge("clouds", photo_only=True))


def round_dots(yy, xx):
    """White-ish round dots of 3 px on the panel: salt."""
    rng = np.random.default_rng(5)
    cy, cx = rng.integers(70, 330, 60), rng.integers(70, 330, 60)
    m = np.zeros((S, S), bool)
    for y, x in zip(cy, cx):
        m |= (yy - y) ** 2 + (xx - x) ** 2 <= 4
    return m


def thin_scratches(yy, xx):
    """Thin straight scratches of the same total area: what worn paint shows."""
    rng = np.random.default_rng(6)
    m = np.zeros((S, S), bool)
    for _ in range(20):
        y, x, ang = rng.integers(80, 320), rng.integers(80, 320), rng.uniform(0, np.pi)
        t = np.arange(-14, 15)
        ys = np.clip((y + t * np.sin(ang)).astype(int), 0, S - 1)
        xs = np.clip((x + t * np.cos(ang)).astype(int), 0, S - 1)
        m[ys, xs] = True
    return m


def test_round_dots_against_scratches_are_flagged(tmp_path):
    """Equal amounts of pale marks still differ when the result has round dots where the
    reference has scratches (the jerrycan's salt-like chalk dots)."""
    ref = save(tmp_path / "ref.png", painted_object(1, thin_scratches))
    res = save(tmp_path / "res.png", painted_object(2, round_dots))
    rep = vc.compare_render(res, ref, tmp_path / "dots")
    sh = rep["fleck_shape"]["pale_fleck"]
    assert sh["result"]["streak"] < sh["reference"]["streak"] - 0.08, sh
    assert any("round dots" in d["what"] for d in rep["differences"]), rep["differences"][:5]
    same = vc.compare_render(ref, ref, tmp_path / "same_scr")
    assert not any("round dots" in d["what"] or "too white" in d["what"] for d in same["differences"])


# ---------------------------------------------------------------- review
@pytest.fixture
def blender(monkeypatch):
    """Stands in for Blender: keeps the commands and, unless it is told to fail, draws the pictures."""
    class Blender:
        commands, draws = [], True

        def __call__(self, command, **_):
            self.commands.append([str(c) for c in command])
            option = dict(zip(command[7:], command[8:]))
            if self.draws:
                views = [option["--views"], *(f"orbit_{a}" for a in option["--orbit"].split(","))]
                for view in views + [f"{v}_low" for v in option["--low-light"].split(",")]:
                    save(Path(f"{option['--out']}_{view}.png"), painted_object(1, rim_flecks))
            return subprocess.CompletedProcess(command, 0)  # as Blender does, also when its script failed
    fake = Blender()
    fake.commands = []
    monkeypatch.setattr(vc.subprocess, "run", fake)
    return fake


def review(monkeypatch, out: Path, tex: Path, ref: Path, *more) -> str:
    monkeypatch.setattr(sys, "argv", ["vtd_compare.py", "review", "--mesh", "pot.glb", "--tex", str(tex), "--ref", str(ref),
                                      "--out", str(out), *map(str, more)])
    vc.main()
    return (out / "summary.md").read_text()


@pytest.mark.parametrize("asked, light", [([], ["--hdri", "neutral"]), (["--hdri", "courtyard"], ["--compare"]),
                                          (["--hdri", "roof.exr"], ["--compare", "--hdri", "roof.exr"])])
def test_a_review_renders_both_sides_with_one_command(tmp_path, monkeypatch, blender, asked, light):
    # Another light on one side reads as a difference of the textures. Neutral by default: until 22/12 the
    # review was lit by the courtyard, where black plastic is brown (rule 18).
    review(monkeypatch, tmp_path / "out", tmp_path / "mine", tmp_path / "orig", *asked)
    result, reference = blender.commands
    differs = [i for i, (a, b) in enumerate(zip(result, reference)) if a != b]
    assert len(result) == len(reference) and [result[i - 1] for i in differs] == ["--textures", "--out"]
    assert result[differs[0]] == str(tmp_path / "mine") and reference[differs[0]] == str(tmp_path / "orig")
    options = result[result.index("--"):]
    assert [o for o in options if o in ("--hdri", "--compare", "neutral", "roof.exr")] == light
    assert options[options.index("--low-light") + 1] == "hero,orbit_210"


def test_a_failed_render_is_no_pass(tmp_path, monkeypatch, blender):
    # Blender ends with 0 when its script fails: the review compared nothing and found no difference.
    renders = tmp_path / "out/renders"
    renders.mkdir(parents=True)
    save(renders / "result_hero.png", painted_object(1))  # left by an earlier version
    blender.draws = False
    with pytest.raises(SystemExit, match="result.log"):
        review(monkeypatch, tmp_path / "out", tmp_path, tmp_path)
    assert not (renders / "result_hero.png").exists() and "--textures" in (renders / "result.log").read_text()
    with pytest.raises(SystemExit, match="nothing to compare"):
        review(monkeypatch, tmp_path / "out", tmp_path, tmp_path, "--skip-render")


def test_the_summary_starts_with_the_scores_and_the_pictures_to_look_at(tmp_path, monkeypatch, blender, capsys):
    prop, out = mp.Prop(tmp_path / "prop", 256), tmp_path / "out"
    text = review(monkeypatch, out, prop.result("flat"), prop.ref, "--maps", prop.maps, "--size", 256)
    names = ("worst_places.jpg", "low_light.jpg", "all_sides.jpg")
    assert all(f"[{n}]({n})" in text and (out / n).is_file() for n in names)
    assert text.index(names[0]) < text.index("character: ") < text.index("| # | severity |")
    look = json.loads((out / "summary.json").read_text())["look"]
    assert abs(look["character"]) < 3 and "large tone" in (out / "look.txt").read_text()
    # Two sides, the original above the result: one title line, two rows of pictures.
    low, sides = (Image.open(out / n).size for n in names[1:])
    assert low[0] == 2 * 760 + 8 and sides[0] == 5 * 480 + 4 * 8
    # Renders made before the low light existed still work, and the summary says what is missing.
    for picture in (out / "renders").glob("*_low.png"):
        picture.unlink()
    text = review(monkeypatch, out, prop.result("flat"), prop.ref, "--skip-render")
    assert "Not made: low_light.jpg" in text and not (out / "low_light.jpg").exists() and "character: " not in text
    assert vc.PHOTO_ONLY not in text and vc.PHOTO_ONLY in review(monkeypatch, out, prop.result("flat"), prop.ref, "--skip-render", "--photo-only")
