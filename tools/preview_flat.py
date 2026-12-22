"""Quick lit preview of composited maps on a flat surface, no 3D renderer needed.

  python tools/preview_flat.py <tex dir> <out.jpg> [--size 512]
Shows basecolor, roughness, metallic, height (when there is one: an original has none), and a
shaded view (one key light, a soft sky and a roughness-dependent highlight) side by side. For
judging materials and masks fast.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vtd_reference import read_map  # noqa: E402


def load(folder: Path, channel: str, size: int, missing: float) -> np.ndarray:
    data = read_map(folder, channel, size)
    return np.full((size, size), missing, np.float32) if data is None else data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tex", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--size", type=int, default=512)
    args = parser.parse_args()
    n = args.size
    color, normal, height = (read_map(args.tex, channel, n) for channel in ("basecolor", "normal", "height"))
    if color is None:
        raise SystemExit(f"no basecolor map in {args.tex}")
    color = (np.repeat(color[..., None], 3, axis=2) if color.ndim == 2 else color[..., :3]) ** 2.2
    rough, metal = load(args.tex, "roughness", n, 0.5), load(args.tex, "metallic", n, 0.0)
    normal = np.full((n, n, 3), (0.0, 0.0, 1.0), np.float32) if normal is None else normal[..., :3] * 2 - 1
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
    tiles = {"basecolor": color ** (1 / 2.2), "roughness": gray(rough), "metallic": gray(metal)}
    if height is not None:
        tiles["height"] = gray(height)
    tiles["shaded"] = shaded
    sheet = np.concatenate(list(tiles.values()), axis=1)
    Image.fromarray((np.clip(sheet, 0, 1) * 255 + 0.5).astype(np.uint8)).save(args.out, quality=90)
    print(f"[preview_flat] {' | '.join(tiles)} -> {args.out}")


if __name__ == "__main__":
    main()
