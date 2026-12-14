"""Convert a downloaded texture set (EXR, JPG, PNG) to PNG maps that the VTD tools read.

Poly Haven and many asset stores ship roughness, metallic and normal maps as EXR. Pillow
can't read EXR, so this reads every image through Blender with no color transform and
writes 16-bit PNGs named the way VTD expects:

  /tmp/bpyenv/bin/python tools/blender/convert_textures.py -- <source dir> <out dir>

  portable_generator_diff_2k.jpg    -> basecolor.png
  portable_generator_rough_2k.exr   -> roughness.png
  portable_generator_metal_2k.exr   -> metallic.png
  portable_generator_nor_gl_2k.exr  -> normal.png  (OpenGL; nor_dx is flipped to OpenGL)
  portable_generator_alpha_2k.png   -> opacity.png

Values are copied as stored: basecolor stays sRGB, data maps stay linear. Files that do
not match a known channel are skipped and listed.
"""

from __future__ import annotations

import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np

CHANNELS = [
    ("normal", ("nor_gl", "normal_gl", "nor_dx", "normal_dx", "normal", "nrm")),
    ("roughness", ("rough", "roughness")),
    ("metallic", ("metal", "metalness", "metallic")),
    ("opacity", ("alpha", "opacity")),
    ("basecolor", ("diff", "diffuse", "albedo", "basecolor", "base_color", "color", "col")),
]
EXTS = {".exr", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}


def channel_of(stem: str) -> str | None:
    """The map a file holds, read from the end of its name: asset names often contain a
    channel word themselves (metal_toolbox_diff_2k is a color map, not a metal map)."""
    parts = [p for p in stem.lower().replace("-", "_").split("_") if p]
    for token in reversed(_ordered(parts)):
        for channel, names in CHANNELS:
            if token in names:
                return channel
    return None


def _ordered(parts: list) -> list:
    """Single words and word pairs (nor_gl, base_color) in reading order, pairs after their first word."""
    out = []
    for i, part in enumerate(parts):
        out.append(part)
        if i + 1 < len(parts):
            out.append(f"{part}_{parts[i + 1]}")
    return out


def save_png16(path: Path, pixels: np.ndarray, channels: int) -> None:
    from PIL import Image  # Blender's Python ships without Pillow on some builds

    data = np.clip(pixels, 0.0, 1.0)
    if channels == 1:
        Image.fromarray((data[..., 0] * 65535 + 0.5).astype(np.uint16)).save(path)
        return
    try:
        import imageio.v3 as iio  # 16-bit RGB when available

        iio.imwrite(path, (data[..., :3] * 65535 + 0.5).astype(np.uint16))
    except ImportError:
        Image.fromarray((data[..., :3] * 255 + 0.5).astype(np.uint8)).save(path)


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) != 2:
        raise SystemExit(__doc__)
    src, dst = Path(argv[0]), Path(argv[1])
    dst.mkdir(parents=True, exist_ok=True)
    skipped = []
    for path in sorted(src.iterdir()):
        if path.suffix.lower() not in EXTS:
            continue
        channel = channel_of(path.stem)
        if channel is None:
            skipped.append(path.name)
            continue
        img = bpy.data.images.load(str(path))
        img.colorspace_settings.name = "Non-Color"  # raw stored values, no transform
        w, h = img.size
        pixels = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(pixels)
        pixels = pixels.reshape(h, w, 4)[::-1]
        if channel == "normal" and "dx" in path.stem.lower():
            pixels[..., 1] = 1.0 - pixels[..., 1]
        gray = channel in ("roughness", "metallic", "opacity")
        if channel == "opacity" and img.channels == 4 and np.ptp(pixels[..., :3]) == 0:
            pixels[..., 0] = pixels[..., 3]
        save_png16(dst / f"{channel}.png", pixels, 1 if gray else 3)
        print(f"{path.name} -> {channel}.png ({w}x{h})")
        if gray and channel != "opacity" and float(np.ptp(pixels[..., 0])) < 1e-3:
            # Poly Haven's ammo_box download: metal and roughness were flat white (10 KB EXRs),
            # so the "original" rendered as a black, fully metallic, fully matte box.
            print(f"WARNING {path.name}: the whole map is {pixels[0, 0, 0]:.3f}. A flat {channel} map is "
                  f"almost always a broken or placeholder file: re-download it before comparing; "
                  f"vtd_reference.py compare leaves it out of the score")
    if skipped:
        print("skipped (unknown channel):", ", ".join(skipped))


if __name__ == "__main__":
    main()
