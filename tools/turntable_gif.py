"""Turn the frames written by render_preview.py --turntable into a looping GIF.

  python tools/turntable_gif.py <prefix>_turntable <out.gif> [--fps 15] [--size 480]
"""

import argparse
from pathlib import Path

from PIL import Image


def shared_palette(frames: list) -> Image.Image:
    """One palette for the whole turn, taken from every frame: the colours stay steady, and a side that
    the first frame does not show (a red label at the back) keeps its own."""
    width, height = frames[0].size
    small = max(1, width // 4), max(1, height // 4)
    sheet = Image.new("RGB", (small[0], small[1] * len(frames)))
    for i, frame in enumerate(frames):
        sheet.paste(frame.resize(small, Image.NEAREST), (0, i * small[1]))
    return sheet.quantize(colors=255, method=Image.MEDIANCUT)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("frames", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--fps", type=float, default=15.0)
    parser.add_argument("--size", type=int, default=480)
    args = parser.parse_args()
    paths = sorted(args.frames.glob("*.png"))
    if not paths:
        raise SystemExit(f"no PNG frames in {args.frames}")
    frames = [Image.open(p).convert("RGB").resize((args.size, args.size), Image.LANCZOS) for p in paths]
    palette = shared_palette(frames)
    gif = [f.quantize(palette=palette, dither=Image.FLOYDSTEINBERG) for f in frames]
    gif[0].save(args.out, save_all=True, append_images=gif[1:], duration=int(1000 / args.fps), loop=0,
                optimize=True)
    print(f"[turntable_gif] {len(gif)} frames -> {args.out} ({args.out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
