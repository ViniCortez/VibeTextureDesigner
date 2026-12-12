"""Turn the frames written by render_preview.py --turntable into a looping GIF.

  python tools/turntable_gif.py <prefix>_turntable <out.gif> [--fps 15] [--size 480]
"""

import argparse
from pathlib import Path

from PIL import Image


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
    # One shared palette keeps the colours steady from frame to frame.
    palette = frames[0].quantize(colors=255, method=Image.MEDIANCUT)
    gif = [f.quantize(palette=palette, dither=Image.FLOYDSTEINBERG) for f in frames]
    gif[0].save(args.out, save_all=True, append_images=gif[1:], duration=int(1000 / args.fps), loop=0,
                optimize=True)
    print(f"[turntable_gif] {len(gif)} frames -> {args.out} ({args.out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
