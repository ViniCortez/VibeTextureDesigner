"""Write baked-map stand-ins for a flat square swatch, to preview masks and materials
without a mesh: position, world_space_normals (facing up), curvature (flat, with a raised
border), ambient_occlusion (darker toward the border) at the given size.

  python tools/make_swatch_maps.py <out dir> [--size 1024] [--meters 1.0]
The swatch spans --meters on x and depth; use "bbox_size": [m, 0.05, m] in the recipe.
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def save16(path: Path, data: np.ndarray) -> None:
    """Write a 16-bit PNG (grey or RGB); PIL cannot write 16-bit RGB, so RGB is encoded here."""
    data = np.clip(data, 0, 1)
    if data.ndim == 2:
        Image.fromarray((data * 65535).astype(np.uint16)).save(path)
        return
    import struct
    import zlib
    h, w, _ = data.shape
    rows = (data * 65535 + 0.5).astype(">u2").reshape(h, w * 3)
    raw = b"".join(b"\x00" + row.tobytes() for row in rows)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", w, h, 16, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--size", type=int, default=1024)
    parser.add_argument("--meters", type=float, default=1.0)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    n = args.size
    v, u = np.meshgrid((np.arange(n) + 0.5) / n, (np.arange(n) + 0.5) / n, indexing="ij")
    position = np.stack([u, np.full_like(u, 0.5), v], axis=2)
    save16(args.out / "position.png", position)
    normals = np.broadcast_to(np.array([0.5, 1.0, 0.5], np.float32), (n, n, 3))
    save16(args.out / "world_space_normals.png", normals)
    edge = np.minimum(np.minimum(u, 1 - u), np.minimum(v, 1 - v)) * args.meters
    curvature = 0.5 + 0.4 * np.exp(-(edge / 0.01) ** 2)
    save16(args.out / "curvature.png", np.repeat(curvature[..., None], 3, axis=2))
    ao = 1.0 - 0.6 * np.exp(-(edge / 0.06) ** 2)
    save16(args.out / "ambient_occlusion.png", np.repeat(ao[..., None], 3, axis=2))
    print(f"[make_swatch_maps] {n}px swatch maps -> {args.out}")


if __name__ == "__main__":
    main()
