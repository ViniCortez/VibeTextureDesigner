"""Contact sheet of the grunge library on a baked maps folder (or a synthetic flat plane).

  python tools/grunge_sheet.py <maps dir | flat> <out.jpg> --bbox X Y Z [--size 1024]
         [--names spots scratches ...] [--cols 4] [--tile 512] [--param name.key=value ...]
Uses vtd_grunge.generate directly with position.png * bbox and prints timings.
"flat" builds an exact horizontal square plane at y = 0.5*bbox_y, "wall" a vertical one at z = 0.5*bbox_z
(float precision, no PNG), sized by --bbox.
"""

import argparse
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_grunge  # noqa: E402
from vtd_image import load_rgb  # noqa: E402


def load_meters(source: str, size: int, bbox):
    if source == "wall":
        v, u = np.meshgrid((np.arange(size) + 0.5) / size, (np.arange(size) + 0.5) / size, indexing="ij")
        meters = np.stack([u * bbox[0], (1.0 - v) * bbox[1], np.full_like(u, 0.5) * bbox[2]], -1).astype(np.float32)
        return meters, np.ones((size, size), bool)
    if source == "flat":
        v, u = np.meshgrid((np.arange(size) + 0.5) / size, (np.arange(size) + 0.5) / size, indexing="ij")
        meters = np.stack([u * bbox[0], np.full_like(u, 0.5) * bbox[1], v * bbox[2]], -1).astype(np.float32)
        return meters, np.ones((size, size), bool)
    position = load_rgb(Path(source) / "position.png", size)
    valid = position.sum(axis=2) > 1e-4
    return (position * np.asarray(bbox, np.float32)).astype(np.float32), valid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("maps")
    ap.add_argument("out", type=Path)
    ap.add_argument("--bbox", type=float, nargs=3, default=[1.0, 1.0, 1.0])
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--names", nargs="*")
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--tile", type=int, default=512)
    ap.add_argument("--crop", type=int, nargs=3, metavar=("X", "Y", "W"), help="show a 1:1 crop (pixels) instead of the whole map")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--param", action="append", default=[], help="name.key=value")
    args = ap.parse_args()

    meters, valid = load_meters(args.maps, args.size, args.bbox)
    names = args.names or sorted(vtd_grunge.REGISTRY)
    extra = {}
    for item in args.param:
        key, value = item.split("=", 1)
        name, param = key.split(".", 1)
        try:
            value = float(value)
        except ValueError:
            pass
        extra.setdefault(name, {})[param] = value
    t = args.tile
    rows = (len(names) + args.cols - 1) // args.cols
    sheet = Image.new("RGB", (args.cols * t, rows * t), (20, 20, 40))
    draw = ImageDraw.Draw(sheet)
    for i, name in enumerate(names):
        params = {"seed": args.seed, **extra.get(name, {})}
        start = time.time()
        field = vtd_grunge.generate(name, meters, valid, params)
        took = time.time() - start
        f = field[valid]
        print(f"{name:10s} {took:6.2f}s  mean {f.mean():.3f}  p50 {np.median(f):.3f}  p95 {np.percentile(f, 95):.3f}  max {f.max():.3f}  >0.5: {(f > 0.5).mean():.3f}")
        img = (np.where(valid, field, 0.0) * 255).astype(np.uint8)
        if args.crop:
            cx, cy, cw = args.crop
            tile = Image.fromarray(img[cy:cy + cw, cx:cx + cw]).resize((t, t), Image.NEAREST).convert("RGB")
        else:
            tile = Image.fromarray(img).resize((t, t), Image.LANCZOS).convert("RGB")
        x, y = (i % args.cols) * t, (i // args.cols) * t
        sheet.paste(tile, (x, y))
        draw.rectangle([x, y, x + 170, y + 14], fill=(0, 0, 0))
        draw.text((x + 3, y + 1), f"{name} {took:.1f}s", fill=(255, 255, 0))
    sheet.save(args.out, quality=92)
    print("saved", args.out)


if __name__ == "__main__":
    main()
