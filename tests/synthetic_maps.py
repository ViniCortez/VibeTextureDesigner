"""Synthetic mesh maps for tests and quick experiments, without Blender.

Builds the maps bake_mesh_maps.py would write for a box standing on the ground, unwrapped
as six islands (3 x 2 atlas): world_space_normals, position, curvature,
ambient_occlusion, material_id plus material_ids.json and mesh_info.json. The front face
(-depth side) carries a "hose" strip (rubber) and a "tail lamp" square (lens); the rest is
painted body.

  python tests/synthetic_maps.py <out_dir> [--size 512] [--dims 9 3 3]

dims are meters in the maps' order [x, up, depth].
"""

from __future__ import annotations

import argparse
import json
import struct
import zlib
from pathlib import Path

import numpy as np


def write_png16(path: Path, pixels: np.ndarray) -> None:
    data = (np.clip(pixels, 0.0, 1.0) * 65535.0 + 0.5).astype(">u2")
    height, width, _ = data.shape
    raw = b"".join(b"\x00" + row.tobytes() for row in data)

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 16, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


# Faces as (normal, origin corner, axis s, axis t) in the maps' [x, up, depth] frame, unit box.
FACES = [
    ("front", (0, 0, -1), (0, 0, 0), (1, 0, 0), (0, 1, 0)),
    ("back", (0, 0, 1), (1, 0, 1), (-1, 0, 0), (0, 1, 0)),
    ("left", (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, 1, 0)),
    ("right", (1, 0, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0)),
    ("top", (0, 1, 0), (0, 1, 0), (1, 0, 0), (0, 0, 1)),
    ("bottom", (0, -1, 0), (0, 0, 1), (1, 0, 0), (0, 0, -1)),
]

MATERIALS = [
    {"id": 1, "object": "Body", "material": "M_Paint_Yellow"},
    {"id": 2, "object": "Hose_Left", "material": "M_Hydraulic_Hose"},
    {"id": 3, "object": "TailLamp", "material": "M_Lamp_Red"},
]


def add_islands(out: Path) -> None:
    """island.png (one id per face) and a far occlusion, for vtd_prop.py: `bake_mesh_maps.py --island --ao-far`."""
    from PIL import Image
    covered = np.asarray(Image.open(out / "material_id.png").convert("RGB"))[..., 0] > 0
    size = covered.shape[0]
    rows, cols = np.mgrid[0:size, 0:size]
    ids = np.zeros((size, size, 3), np.uint8)
    ids[..., 0] = np.where(covered, 1 + np.minimum(cols // (size // 3), 2) + 3 * np.minimum(rows // (size // 2), 1), 0)
    Image.fromarray(ids).save(out / "island.png")
    (out / "ambient_occlusion_far.png").write_bytes((out / "ambient_occlusion.png").read_bytes())


def build(out: Path, size: int = 512, dims=(1.0, 1.0, 1.0), bevel: float = 0.01) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    dims = np.asarray(dims, np.float64)
    position = np.zeros((size, size, 3), np.float64)
    normal = np.full((size, size, 3), 0.5)
    curvature = np.full((size, size), 0.5)
    ao = np.ones((size, size))
    material = np.zeros((size, size))
    cell = size // 3
    rows = size // 2
    pad = max(2, size // 64)
    for index, (name, n, origin, s_axis, t_axis) in enumerate(FACES):
        n, origin = np.asarray(n, float), np.asarray(origin, float)
        s_axis, t_axis = np.asarray(s_axis, float), np.asarray(t_axis, float)
        s_len, t_len = float(np.abs(s_axis * dims).sum()), float(np.abs(t_axis * dims).sum())
        col, row = index % 3, index // 3
        avail_w, avail_h = cell - 2 * pad, rows - 2 * pad
        scale = min(avail_w / s_len, avail_h / t_len)  # px per meter, keeps the aspect
        w, h = max(2, int(s_len * scale)), max(2, int(t_len * scale))
        x0, y0 = col * cell + pad, row * rows + pad
        ys, xs = np.mgrid[0:h, 0:w]
        s = (xs + 0.5) / w
        t = 1.0 - (ys + 0.5) / h  # image rows go down, t goes up
        p = origin[None, None] + s[..., None] * s_axis + t[..., None] * t_axis
        position[y0:y0 + h, x0:x0 + w] = p
        normal[y0:y0 + h, x0:x0 + w] = 0.5 + 0.5 * n
        edge = np.minimum.reduce([s * s_len, (1 - s) * s_len, t * t_len, (1 - t) * t_len])
        curvature[y0:y0 + h, x0:x0 + w] = 0.5 + 0.45 * np.exp(-edge / bevel)
        up = p[..., 1] * dims[1]
        occlusion = 1.0 - 0.5 * np.exp(-up / 0.3) if name != "bottom" else np.full_like(up, 0.15)
        ao[y0:y0 + h, x0:x0 + w] = occlusion
        ids = np.ones((h, w))
        if name == "front":
            hose = (np.abs(p[..., 1] - 0.5) < 0.04) & (p[..., 0] > 0.1) & (p[..., 0] < 0.9)
            lamp = (np.abs(p[..., 0] - 0.85) < 0.05) & (np.abs(p[..., 1] - 0.8) < 0.05)
            ids[hose] = 2
            ids[lamp] = 3
        material[y0:y0 + h, x0:x0 + w] = ids
    valid = material > 0
    position[~valid] = 0.0
    write_png16(out / "position.png", position)
    write_png16(out / "world_space_normals.png", normal)
    write_png16(out / "curvature.png", np.repeat(curvature[..., None], 3, axis=2))
    write_png16(out / "ambient_occlusion.png", np.repeat(ao[..., None], 3, axis=2))
    write_png16(out / "material_id.png", np.stack([material / 255.0, np.zeros_like(material), np.zeros_like(material)], axis=2))
    (out / "material_ids.json").write_text(json.dumps({"encoding": "r = id / 255", "entries": MATERIALS}, indent=1))
    info = {"bbox_size_m": [float(d) for d in dims], "bbox_min_m": [0.0, 0.0, 0.0], "ground_m": 0.0,
            "bake_size": size, "frame": "x, up, depth"}
    (out / "mesh_info.json").write_text(json.dumps(info, indent=1))
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--size", type=int, default=512)
    parser.add_argument("--dims", type=float, nargs=3, default=(1.0, 1.0, 1.0))
    args = parser.parse_args()
    print(json.dumps(build(args.out, args.size, args.dims)))
