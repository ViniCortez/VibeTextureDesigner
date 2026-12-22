"""The small measuring and fetching tools: file names, 16-bit maps, missing maps, palettes, token counts."""
from __future__ import annotations

import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import fetch_material  # noqa: E402
import map_stats  # noqa: E402
import token_report  # noqa: E402
import turntable_gif  # noqa: E402
from vtd_maps import write_png16  # noqa: E402


# ---------------------------------------------------------------- fetch_material
def image(value: int = 90, fmt: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (4, 4), (value,) * 3).save(out, fmt)
    return out.getvalue()


@pytest.fixture
def polyhaven(monkeypatch):
    """The answers of api.polyhaven.com for one asset, and the urls that were downloaded."""
    def variants(name, formats=("jpg", "png", "exr")):
        return {res: {f: {"url": f"https://dl.polyhaven.org/{name}_{res}.{f}"} for f in formats} for res in ("16k", "1k", "2k", "4k")}
    files = {"Diffuse": variants("metal_pot_diff"), "Rough": variants("metal_pot_rough"), "Metal": variants("metal_pot_metal"),
             "nor_dx": variants("metal_pot_nor_dx"), "nor_gl": variants("metal_pot_nor_gl"), "AO": variants("metal_pot_ao"),
             "arm": variants("metal_pot_arm"), "Displacement": variants("metal_pot_disp"), "spec": variants("metal_pot_spec"),
             "gltf": {"2k": {}}, "blend": {"2k": {}}}
    urls = []
    monkeypatch.setattr(fetch_material, "get_json", lambda url: files if "/files/" in url else {"dimensions": [500, 500]})
    monkeypatch.setattr(fetch_material, "get_bytes", lambda url: (urls.append(url), image())[1])
    return files, urls


def test_the_originals_of_a_model_come_with_their_metallic_map_as_png(polyhaven, tmp_path):
    # It had no key for metallic maps, and "metal_pot_ao" or "rough_wood_diff" would be read by the asset's name.
    files, urls = polyhaven
    got = fetch_material.get_polyhaven("metal_pot", "2k", tmp_path, tuple(fetch_material.NAMES), "png")["maps"]
    assert {k: v["original"] for k, v in got.items()} == {
        "basecolor": "metal_pot_diff_2k.png", "roughness": "metal_pot_rough_2k.png", "metallic": "metal_pot_metal_2k.png",
        "normal": "metal_pot_nor_gl_2k.png", "ao": "metal_pot_ao_2k.png", "height": "metal_pot_disp_2k.png"}
    assert (tmp_path / "metallic.png").is_file() and not list(tmp_path.glob("arm*"))
    # Without a metallic map of its own, the packed one is kept: it holds it.
    del files["Metal"]
    assert "arm" in fetch_material.get_polyhaven("metal_pot", "2k", tmp_path, tuple(fetch_material.NAMES), "png")["maps"]


def test_a_scan_layer_gets_the_same_files_as_before(polyhaven, tmp_path):
    # vtd_scans calls it this way: a cached scan and a new one must look the same.
    got = fetch_material.get_polyhaven("metal_pot", "2k", tmp_path)["maps"]
    assert {k: Path(v["file"]).suffix for k, v in got.items()} == {
        "basecolor": ".jpg", "roughness": ".jpg", "normal": ".jpg", "ao": ".jpg", "height": ".png"}


def test_the_closest_resolution_is_taken():
    have = {k: k for k in ("16k", "1k", "2k", "4k")}
    assert [fetch_material.closest(have, r) for r in ("2k", "8K", "4k")] == ["2k", "4k", "4k"]
    assert fetch_material.closest({"4k": 4, "2k": 2}, "1k") == 2  # nothing that small: the smallest there is


def test_ambientcg_archives_are_read_by_the_shared_names(monkeypatch, tmp_path):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        for name in ("Metal049_2K-PNG_Color", "Metal049_2K-PNG_NormalDX", "Metal049_2K-PNG_NormalGL", "Metal049_2K-PNG_Metalness",
                     "Metal049_2K-PNG_Roughness", "Metal049_2K-PNG_AmbientOcclusion"):
            z.writestr(f"{name}.png", image())
        z.writestr("Metal049.png", image())  # the preview
    asked = []
    monkeypatch.setattr(fetch_material, "get_bytes", lambda url: (asked.append(url), archive.getvalue())[1])
    monkeypatch.setattr(fetch_material, "get_json", lambda url: {})
    got = fetch_material.get_ambientcg("Metal049", "2k", tmp_path, "png")["maps"]
    assert asked == ["https://ambientcg.com/get?file=Metal049_2K-PNG.zip"]
    assert {k: v["original"].split("_")[-1] for k, v in got.items()} == {
        "basecolor": "Color.png", "normal": "NormalGL.png", "metallic": "Metalness.png", "roughness": "Roughness.png", "ao": "AmbientOcclusion.png"}


# ---------------------------------------------------------------- looking at maps
def test_map_stats_reads_16_bit_roughness(tmp_path):
    # The converter writes 16-bit maps: read as 8-bit they were 1.0 everywhere.
    n = 64
    Image.fromarray(np.full((n, n, 3), 120, np.uint8)).save(tmp_path / "basecolor.png")
    ramp = np.linspace(0.2, 0.8, n * n, dtype=np.float32).reshape(n, n)
    write_png16(tmp_path / "roughness.png", ramp)
    s = map_stats.stats(tmp_path, n)
    assert abs(s["rough_mean"] - 0.5) < 0.01 and s["rough_std"] > 0.15
    assert abs(s["lum_mean"] - 120 / 255) < 0.01 and s["metal_frac"] == 0


def test_preview_flat_does_not_need_a_height_map(tmp_path):
    n = 32
    Image.fromarray(np.full((n, n, 3), 120, np.uint8)).save(tmp_path / "pot_diff_2k.jpg")
    write_png16(tmp_path / "roughness.png", np.full((n, n), 0.4, np.float32))
    done = subprocess.run([sys.executable, str(TOOLS / "preview_flat.py"), str(tmp_path), str(tmp_path / "out.png"), "--size", str(n)],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert "height" not in done.stdout
    sheet = np.asarray(Image.open(tmp_path / "out.png").convert("RGB"))
    assert sheet.shape == (n, 4 * n, 3) and abs(int(sheet[16, n + 16, 0]) - 102) <= 1  # roughness 0.4


def test_a_turntable_keeps_the_colors_of_every_side():
    # The palette came from the first frame: a red label at the back turned grey.
    front, back = Image.new("RGB", (64, 64), (90, 90, 90)), Image.new("RGB", (64, 64), (90, 90, 90))
    back.paste((200, 20, 20), (16, 16, 48, 48))
    palette = turntable_gif.shared_palette([front, back])
    seen = np.asarray(back.quantize(palette=palette, dither=Image.NONE).convert("RGB")).astype(int)
    assert np.abs(seen[32, 32] - (200, 20, 20)).max() <= 8 and np.abs(seen[2, 2] - 90).max() <= 8


# ---------------------------------------------------------------- tokens
def test_token_report_counts_a_split_answer_once_and_whole(tmp_path, monkeypatch, capsys):
    # One answer is written over several lines, the first with the usage of its first words.
    lines = [{"type": "assistant", "timestamp": "2026-12-22T10:00:0%dZ" % i, "message": {"id": "msg_1", "usage": {
        "input_tokens": 10, "output_tokens": tokens}}} for i, tokens in enumerate((3, 400, 812))]
    lines.append({"type": "assistant", "timestamp": "2026-12-22T10:00:05Z", "message": {"id": "msg_2", "usage": {"input_tokens": 5, "output_tokens": 7}}})
    path = tmp_path / "session.jsonl"
    path.write_text("\n".join(map(json.dumps, lines)))
    span = [(token_report.parse_time("2026-12-22T09:59:00Z"), token_report.parse_time("2026-12-22T10:01:00Z"))]
    monkeypatch.setattr(token_report, "intervals", lambda label: span)
    token_report.report("texturing", path, False)
    out = json.loads(capsys.readouterr().out)
    assert out["model_calls"] == 2 and out["tokens"]["output_tokens"] == 819 and out["tokens"]["input_tokens"] == 15
