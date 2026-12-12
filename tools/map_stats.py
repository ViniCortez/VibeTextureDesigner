"""Compare the statistics of two PBR texture sets (a reference and ours).

Usage: python tools/map_stats.py <reference_dir> <our_dir> [--size 1024]

Each folder holds basecolor, roughness and metallic maps (png or jpg). The script prints,
for the used UV area of each set: basecolor luminance mean/spread, roughness mean/spread,
the metallic fraction, the luminance/roughness correlation and the luminance detail energy
at three scales (fine, medium, large). Use it to calibrate a recipe against a real scanned
object of the same kind: aged objects show low colour contrast, almost no metallic and a
high, widely varying roughness, with most detail at fine scale.
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def load(folder: Path, name: str, mode: str, size: int):
    for ext in ("png", "jpg", "jpeg"):
        path = folder / f"{name}.{ext}"
        if path.exists():
            return np.asarray(Image.open(path).convert(mode).resize((size, size)), np.float32) / 255
    return None


def detail(lum, valid, scale, size):
    small = Image.fromarray((lum * 255).astype(np.uint8)).resize((size // scale,) * 2, Image.BOX)
    blur = np.asarray(small.resize((size, size), Image.BILINEAR), np.float32) / 255
    return float((lum - blur)[valid].std())


def stats(folder: Path, size: int) -> dict:
    color = load(folder, "basecolor", "RGB", size)
    rough = load(folder, "roughness", "L", size)
    metal = load(folder, "metallic", "L", size)
    if color is None or rough is None:
        raise SystemExit(f"{folder}: basecolor and roughness are required")
    lum = color @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    valid = lum > 0.02
    out = {
        "lum_mean": lum[valid].mean(), "lum_std": lum[valid].std(),
        "rough_mean": rough[valid].mean(), "rough_std": rough[valid].std(),
        "rough_p5": np.percentile(rough[valid], 5), "rough_p95": np.percentile(rough[valid], 95),
        "metal_frac": float((metal[valid] > 0.5).mean()) if metal is not None else 0.0,
        "corr_lum_rough": np.corrcoef(lum[valid], rough[valid])[0, 1],
    }
    for scale, label in ((4, "fine"), (16, "medium"), (64, "large")):
        out[f"detail_{label}"] = detail(lum, valid, scale, size)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reference", type=Path)
    parser.add_argument("ours", type=Path)
    parser.add_argument("--size", type=int, default=1024)
    args = parser.parse_args()
    ref, ours = stats(args.reference, args.size), stats(args.ours, args.size)
    print(f"{'stat':16} {'reference':>10} {'ours':>10} {'ratio':>7}")
    for key in ref:
        ratio = ours[key] / ref[key] if abs(ref[key]) > 1e-6 else float("nan")
        print(f"{key:16} {ref[key]:10.3f} {ours[key]:10.3f} {ratio:7.2f}")


if __name__ == "__main__":
    main()
