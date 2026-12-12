"""Contact sheet of mask presets evaluated on a baked maps folder.

Usage: python tools/mask_sheet.py <maps_dir> <out.jpg> --bbox X UP DEPTH [--size 1024]
                                  [--presets edge_wear,cavity_dirt] [--cell 384] [--cols 4]
                                  [--set preset.param=value ...]

Each cell shows the mask in UV space (left) and the mask darkening the baked ambient occlusion
for context (right, mask in red). Coverage (mean mask over valid texels) is printed per preset.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import layer_composite as lc  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("maps")
    ap.add_argument("out")
    ap.add_argument("--bbox", nargs=3, type=float, required=True)
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--presets", default="")
    ap.add_argument("--cell", type=int, default=384)
    ap.add_argument("--cols", type=int, default=3)
    ap.add_argument("--no-context", action="store_true")
    ap.add_argument("--set", nargs="*", default=[], help="preset.param=value overrides")
    ap.add_argument("--work", default=None, help="cache folder (default: temp)")
    args = ap.parse_args()

    maps = Path(args.maps).resolve()
    work = Path(args.work) if args.work else Path(tempfile.gettempdir()) / "vtd_mask_sheet"
    work.mkdir(parents=True, exist_ok=True)
    ctx = lc.MaskContext(Path.cwd(), maps, args.size, work, args.bbox)
    _, valid = ctx.position()
    names = [n for n in args.presets.split(",") if n] or sorted(
        p.stem for p in (lc.LIBRARY / "masks").glob("*.json"))
    overrides: dict[str, dict] = {}
    for item in args.set:
        key, value = item.split("=", 1)
        preset, param = key.split(".", 1)
        overrides.setdefault(preset, {})[param] = float(value)

    ao_path = maps / "ambient_occlusion.png"
    ao = lc.resize(lc.load(ao_path, False), args.size) if ao_path.is_file() else np.ones((args.size,) * 2, np.float32)
    # Closed meshes bake AO ~0 on hidden inner faces; report coverage over the visible texels too.
    visible = valid & (ao > 0.02)
    cell, cols = args.cell, args.cols
    rows = (len(names) + cols - 1) // cols
    panels = 1 if args.no_context else 2
    sheet = Image.new("RGB", (cols * cell * panels, rows * (cell + 18)), (30, 30, 30))
    draw = ImageDraw.Draw(sheet)
    for i, name in enumerate(names):
        spec = {"source": "preset", "name": name}
        if name in overrides:
            spec["params"] = overrides[name]
        mask = ctx.evaluate(spec)
        cov = float(mask[valid].mean()) * 100
        vis = float(mask[visible].mean()) * 100
        print(f"{name:20s} coverage {cov:5.1f}%  visible {vis:5.1f}%  p50 {np.median(mask[valid]):.2f}  p95 {np.percentile(mask[valid], 95):.2f}")
        gray = Image.fromarray((mask * 255).astype(np.uint8)).resize((cell, cell), Image.BILINEAR)
        x0, y0 = (i % cols) * cell * panels, (i // cols) * (cell + 18)
        sheet.paste(gray.convert("RGB"), (x0, y0 + 18))
        if not args.no_context:
            base = np.repeat((0.25 + 0.75 * ao)[..., None], 3, axis=2)
            tint = np.array([0.85, 0.15, 0.05], np.float32)
            m = mask[..., None]
            comp = base * (1 - m) + tint * m
            comp[~valid] = 0.1
            img = Image.fromarray((np.clip(comp, 0, 1) * 255).astype(np.uint8)).resize((cell, cell), Image.BILINEAR)
            sheet.paste(img, (x0 + cell, y0 + 18))
        draw.text((x0 + 4, y0 + 3), f"{name}  {cov:.1f}% (vis {vis:.1f}%)", fill=(255, 255, 255))
    sheet.save(args.out, quality=88)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
