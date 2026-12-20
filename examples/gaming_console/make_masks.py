"""Part masks of the Poly Haven gaming console, read from its original textures.

    python examples/gaming_console/make_masks.py <work dir>

<work dir> holds ref/ (the original maps as PNG, convert_textures.py) and maps/ after
`vtd_reference.py ids ref maps --swatches examples/gaming_console/swatches.json`. Writes the
mask_*.png files that brief.json names:

- one mask per region of the reference ids (gloss_shell, satin_grey, dark_matte, black_matte);
- the small inlays the island vote swallows (rule 42): every texel the original marks metallic,
  split by lightness into the polished logo (chrome_bright), mid and light grey metal (metal_mid,
  metal_mid_hi) and the dark rims around them (metal_dark);
- the rubber feet: dark, rough squares inside the glossy shell;
- the grey rings of the power button, a two-tone island that went to one region.

Needs numpy, pillow and scipy (only this script; the tools do not).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from vtd_reference import island_ids  # noqa: E402


def save(mask: np.ndarray, path: Path) -> None:
    Image.fromarray((mask * 255).astype(np.uint8)).save(path)


def main() -> None:
    work = Path(sys.argv[1])
    ref, maps = work / "ref", work / "maps"
    rgb = np.asarray(Image.open(ref / "basecolor.png").convert("RGB"))
    lum = np.asarray(Image.open(ref / "basecolor.png").convert("L")).astype(np.float32)
    rough = np.asarray(Image.open(ref / "roughness.png")).astype(np.float32) / 65535
    metal = np.asarray(Image.open(ref / "metallic.png")).astype(np.float32) / 65535

    ids = np.asarray(Image.open(maps / "material_id.png"))
    ids = ids[..., 0] if ids.ndim == 3 else ids
    for entry in json.loads((maps / "material_ids.json").read_text(encoding="utf-8"))["entries"]:
        save(ids == entry["id"], work / f"mask_{entry['material']}.png")

    # Inlays: metallic texels, opened and closed by one texel, split by lightness.
    chrome = nd.binary_opening(nd.binary_closing(metal > 0.5, iterations=1), iterations=1)
    light = nd.uniform_filter(lum / 255.0, 3)
    bright = nd.binary_closing(chrome & (light > 0.6), iterations=1) & chrome
    rest = chrome & ~bright
    mid = rest & (light > 0.2)
    save(chrome, work / "mask_chrome.png")
    save(bright, work / "mask_chrome_bright.png")
    save(rest & ~mid, work / "mask_metal_dark.png")
    save(mid & (light > 0.38), work / "mask_metal_mid_hi.png")
    save(mid & ~(light > 0.38), work / "mask_metal_mid.png")

    # Rubber feet: dark, rough squares (300-3000 texels, sides within 1.5x) inside the glossy shell.
    gloss = np.asarray(Image.open(work / "mask_gloss_shell.png")) > 127
    feet = (lum <= 26) & (rough > 0.7) & gloss
    labels, count = nd.label(feet)
    keep = []
    for index, box_ in enumerate(nd.find_objects(labels), 1):
        h, w = box_[0].stop - box_[0].start, box_[1].stop - box_[1].start
        area = int((labels[box_] == index).sum())
        if 300 < area < 3000 and max(h, w) <= 1.5 * min(h, w):
            keep.append(index)
    save(nd.binary_closing(np.isin(labels, keep), iterations=2), work / "mask_feet.png")

    # Power button: the grey rings of its island (the island at the button's centre texel).
    islands = island_ids(maps, rgb.shape[0])
    button = islands == islands[1440, 1680]
    rings = nd.binary_opening(button & (nd.uniform_filter(lum, 3) > 42) & ~chrome, iterations=1)
    save(rings, work / "mask_button_rings.png")
    for name in ("chrome_bright", "metal_mid", "metal_mid_hi", "metal_dark", "feet", "button_rings"):
        m = np.asarray(Image.open(work / f"mask_{name}.png")) > 127
        print(f"mask_{name}.png: {m.mean() * 100:.2f} % of the texels")


if __name__ == "__main__":
    main()
