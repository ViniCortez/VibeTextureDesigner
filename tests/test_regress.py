"""vtd_regress.py: a real run on a small made-up prop that is baked already, and how it judges a change."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "tools")]
import measured_prop as mp  # noqa: E402
import vtd_regress  # noqa: E402

VTD = [ROOT / "target" / kind / name for kind in ("release", "debug") for name in ("vtd", "vtd.exe")]


def numbers(color: float = 50.0, failed: tuple = (), ran: tuple = ("a: x", "b", "c")) -> dict:
    return {**{s: {"all": color, "color": color, "gloss": 40.0, "relief": 30.0} for s in vtd_regress.SCORES},
            "failed": list(failed), "ran": list(ran), "old_score": 7.0, "seconds": 3}


def test_a_drop_a_new_fail_and_a_check_that_is_gone_are_worse():
    old = numbers(failed=("b",))
    assert vtd_regress.differences(numbers(failed=("b",)), old, 2.0) == ([], [])
    assert vtd_regress.differences(numbers(48.5, ("b",)), old, 2.0) == ([], [])  # inside the tolerance
    worse, better = vtd_regress.differences(numbers(45, ("a: x",), ("a: x", "b")), old, 2.0)
    assert worse == ["character of the color 50 -> 45", "match of the color 50 -> 45", "now fails: a: x", "no longer checked: c"]
    assert better == ["now passes: b"]
    # A failing check that stops running did not get better.
    assert vtd_regress.differences(numbers(ran=("a: x", "c")), old, 2.0) == (["no longer checked: b"], [])


def test_the_manifest_names_what_exists():
    manifest = json.loads((ROOT / "examples/regress.json").read_text())
    for prop, spec in manifest.items():
        if prop.startswith("_"):
            continue
        folder = ROOT / "examples" / prop
        assert list(folder.glob("brief*.json")), prop
        assert "ruler" in spec or "swatches" in spec or (folder / "swatches.json").is_file(), prop
        for line in [spec[k] for k in ("ruler",) if k in spec] + spec.get("after", []):
            assert (ROOT / line.split()[0]).is_file(), line
        assert set(spec) <= {"asset", "bake", "ruler", "swatches", "parts", "detail", "after", "copy", "size"}, prop


@pytest.mark.skipif(not any(p.is_file() for p in VTD), reason="the vtd binary is not built")
def test_a_whole_run_stores_a_baseline_and_sees_a_regression(tmp_path, capsys):
    prop = mp.Prop(tmp_path / "baked/toy", 256)
    shutil.rmtree(tmp_path / "baked/toy/same", ignore_errors=True)
    home = tmp_path / "examples/toy"
    home.mkdir(parents=True)
    (tmp_path / "examples/regress.json").write_text(json.dumps({"_doc": "a note", "toy": {"asset": "toy", "bake": [], "parts": True}}))
    swatch = {name: {"class": p[0], "basecolor": "#%02x%02x%02x" % tuple(round(255 * c) for c in p[1]), "metallic": 0, "roughness": p[2]}
              for name, p in mp.PARTS.items()}
    (home / "swatches.json").write_text(json.dumps(swatch))
    (home / "brief.json").write_text(json.dumps({"object": "a painted box with a leather grip", "condition": "new", "size": 256, "parts": [
        {"name": "shell", "material": "plastic", "color": "#85361f", "roughness": 0.35, "class": "plastic"},
        {"name": "grip", "material": "leather", "color": "#36302e", "roughness": 0.55, "class": "leather"}]}))
    run = ["--manifest", str(tmp_path / "examples/regress.json"), "--work", str(tmp_path / "work"), "--size", "256", "--baked", str(tmp_path / "baked")]
    assert vtd_regress.main(run) == 0  # no baseline yet: nothing to be worse than
    out = capsys.readouterr().out
    assert "new     toy brief" in out and "worst_places.jpg" in out
    assert "no numbers are stored for them at 256 px" in out and "nothing got worse" not in out
    store = home / "baseline.json"
    assert not store.exists()  # only --accept writes it
    assert vtd_regress.main([*run, "--accept"]) == 0
    base = json.loads(store.read_text())
    assert set(base) == {"brief@256"} and base["brief@256"]["ran"]
    # The stored prop was better, and had a check this one does not run any more.
    base["brief@256"]["character"]["color"] += 10
    base["brief@256"]["ran"].append("a check that is gone")
    kept = store.read_text()
    assert vtd_regress.main(run) == 0 and "nothing got worse" in capsys.readouterr().out
    store.write_text(json.dumps(base))
    assert vtd_regress.main(run) == 1
    out = capsys.readouterr().out
    assert "WORSE" in out and "character of the color" in out and "no longer checked: a check that is gone" in out
    assert not (tmp_path / "work/toy/tex_brief/work").exists()  # the compositor's caches are not kept
    assert prop.ref.is_dir()
