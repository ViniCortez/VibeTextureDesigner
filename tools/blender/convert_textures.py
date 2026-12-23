"""Convert a downloaded texture set (EXR, JPG, PNG, TIFF) to PNG maps that the VTD tools read.

Poly Haven and many asset stores ship roughness, metallic and normal maps as EXR. Pillow
can't read EXR, so this reads every image through Blender with no color transform and
writes 16-bit PNGs named the way VTD expects:

  blender -b --factory-startup -P tools/blender/convert_textures.py -- <source dir> <out dir>
  (or, with the bpy module: python tools/blender/convert_textures.py -- <source dir> <out dir>)

  portable_generator_diff_2k.jpg    -> basecolor.png
  portable_generator_rough_2k.exr   -> roughness.png
  portable_generator_metal_2k.exr   -> metallic.png
  portable_generator_nor_gl_2k.exr  -> normal.png  (OpenGL; nor_dx only when there is no nor_gl, flipped)
  portable_generator_ao_2k.exr      -> ao.png
  portable_generator_disp_2k.png    -> height.png
  portable_generator_alpha_2k.png   -> opacity.png
  portable_generator_arm_2k.jpg     -> ao.png, roughness.png and metallic.png, those with no file of their own

Values are copied as stored: basecolor stays sRGB, data maps stay linear. Files that do
not match a known channel are skipped and listed. Names: see vtd_maps.NAMES.
"""

from __future__ import annotations

import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vtd_maps import IMAGE_EXT, PACKED, channel_of, write_png16  # noqa: E402


def load(path: Path) -> tuple[np.ndarray, int]:
    img = bpy.data.images.load(str(path))
    img.colorspace_settings.name = "Non-Color"  # raw stored values, no transform
    w, h = img.size
    pixels = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(pixels)
    channels = img.channels
    bpy.data.images.remove(img)
    return pixels.reshape(h, w, 4)[::-1].copy(), channels


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) != 2:
        raise SystemExit(__doc__)
    src, dst = Path(argv[0]), Path(argv[1])
    dst.mkdir(parents=True, exist_ok=True)
    found, skipped, white = {}, [], set()
    for path in sorted(p for p in src.iterdir() if p.suffix.lower() in IMAGE_EXT):
        channel = channel_of(path.stem)
        if channel is None or channel in found:
            skipped.append(path.name)
        else:
            found[channel] = path
    if "normal" in found and "normal_dx" in found:
        skipped.append(found.pop("normal_dx").name)

    def save(channel: str, data: np.ndarray, source: str) -> None:
        write_png16(dst / f"{channel}.png", data, gray=data.ndim == 2)
        print(f"{source} -> {channel}.png ({data.shape[1]}x{data.shape[0]})")
        if float(data.min()) > 0.98:
            white.add(channel)

    for channel, path in found.items():
        pixels, channels = load(path)
        if channel == "arm":
            for name, index in PACKED.items():
                if name not in found:
                    save(name, pixels[..., index], path.name)
        elif channel in ("normal", "normal_dx"):
            if channel == "normal_dx":
                pixels[..., 1] = 1.0 - pixels[..., 1]
            save("normal", pixels[..., :3], path.name)
        elif channel == "basecolor":
            save(channel, pixels[..., :3], path.name)
        else:
            alpha = channel == "opacity" and channels == 4 and np.ptp(pixels[..., :3]) == 0
            save(channel, pixels[..., 3 if alpha else 0], path.name)
    if "roughness" in white:
        # Poly Haven's ammo_box download: metal and roughness were flat white (10 KB EXRs), so the
        # "original" rendered as a black, fully metallic, fully matte box. A metallic map that is
        # white on its own is an object all of metal, and one that is black an object without any.
        maps = " and ".join(sorted(white & {"roughness", "metallic"}))
        print(f"WARNING: {maps} white everywhere: almost always a broken or placeholder file. Re-download it "
              f"before comparing; vtd_reference.py, vtd_check.py and render_preview.py leave it out")
    if skipped:
        print("skipped (unknown or second map of its kind):", ", ".join(skipped))


if __name__ == "__main__":
    main()
