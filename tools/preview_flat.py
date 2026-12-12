"""Quick lit preview of composited maps on a flat surface, no 3D renderer needed.

  python tools/preview_flat.py <tex dir> <out.jpg> [--size 512]
Shows basecolor, roughness, metallic, height, and a shaded view (one key light, a soft sky
and a roughness-dependent highlight) side by side. For judging materials and masks fast.
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def load(path: Path, size: int, color: bool) -> np.ndarray:
    image = Image.open(path)
    image = image.convert("RGB") if color else image.convert("I;16") if image.mode.startswith("I") else image.convert("L")
    image = image.resize((size, size), Image.LANCZOS)
    data = np.asarray(image, np.float32)
    return data / (65535.0 if data.max() > 255 else 255.0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tex", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--size", type=int, default=512)
    args = parser.parse_args()
    n = args.size
    color = load(args.tex / "basecolor.png", n, True) ** 2.2
    rough = load(args.tex / "roughness.png", n, False)
    metal = load(args.tex / "metallic.png", n, False)
    height = load(args.tex / "height.png", n, False)
    normal = load(args.tex / "normal.png", n, True) * 2 - 1
    normal[..., 1] *= -1  # OpenGL green up -> image rows down
    normal /= np.linalg.norm(normal, axis=2, keepdims=True) + 1e-6
    light = np.array([-0.5, -0.6, 0.62]); light /= np.linalg.norm(light)
    view = np.array([0.0, 0.0, 1.0])
    half = light + view; half /= np.linalg.norm(half)
    ndl = np.clip(normal @ light, 0, 1)[..., None]
    ndh = np.clip(normal @ half, 0, 1)[..., None]
    alpha = np.clip(rough, 0.04, 1)[..., None] ** 2
    spec_power = 2.0 / alpha ** 2 - 2.0
    f0 = 0.04 * (1 - metal[..., None]) + color * metal[..., None]
    spec = f0 * (spec_power + 2) / 8 * ndh ** spec_power * ndl
    diffuse = color * (1 - metal[..., None]) * (ndl * 0.9 + 0.25)
    shaded = np.clip((diffuse + spec * 1.5 + f0 * 0.15) ** (1 / 2.2), 0, 1)
    gray = lambda a: np.repeat(a[..., None], 3, axis=2)
    tiles = [color ** (1 / 2.2), gray(rough), gray(metal), gray(height), shaded]
    sheet = np.concatenate(tiles, axis=1)
    Image.fromarray((sheet * 255).astype(np.uint8)).save(args.out, quality=90)
    print(f"[preview_flat] basecolor | roughness | metallic | height | shaded -> {args.out}")


if __name__ == "__main__":
    main()
