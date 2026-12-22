"""Map files shared by every tool: what a texture is called, how it is written, how it is padded.

Numpy only, so the scripts that run inside Blender can use it too (Blender's Python often comes
without Pillow).
"""

from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path

import numpy as np

MARGIN_PX = 16  # padding grown around every UV island
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".exr")

# The words a map name can end with, one table for fetching, converting and finding maps.
NAMES = {
    "basecolor": ("basecolor", "base_color", "albedo", "diff", "diffuse", "color", "col", "col_01", "col_1", "col1"),
    "roughness": ("roughness", "rough"),
    "metallic": ("metallic", "metalness", "metal"),
    "normal": ("normal", "nor_gl", "normal_gl", "normalgl", "nor", "nrm"),
    "normal_dx": ("nor_dx", "normal_dx", "normaldx"),
    "height": ("height", "displacement", "disp"),
    "ao": ("ao", "ambientocclusion", "ambient_occlusion", "occlusion"),
    "opacity": ("opacity", "alpha"),
    "arm": ("arm", "orm", "occlusionroughnessmetallic"),  # packed: occlusion red, roughness green, metallic blue
}
PACKED = {"ao": 0, "roughness": 1, "metallic": 2}  # which channel of an "arm" map holds what
_WORDS = {word: (channel, rank) for channel, words in NAMES.items() for rank, word in enumerate(words)}
_OTHER = ("spec", "specular", "gloss", "glossiness", "bump", "emission", "emissive", "translucent", "anisotropy",
          "id", "mask", "preview", "thumbnail", "photo", "render", "sheet")  # not one of ours: no map
_SIZE = re.compile(r"\d+k?|v\d+|\d+bit|jpg|png|exr|gl|dx")  # what may follow the map word


def name_match(name: str) -> tuple | None:
    """(channel, how common its word is), read from the end of a file name: an asset's own name
    often holds a map word (metal_jerrycan_ao_2k is occlusion, rough_wood_diff_2k is a color map).
    The first word counts only when it is the whole name (rough_wood.jpg is a picture of wood)."""
    words = [w for w in re.split(r"[^a-z0-9]+", str(name).lower()) if w]
    for i in range(len(words) - 1, -1, -1):
        pair = "_".join(words[max(i - 1, 0):i + 1])
        first = max(i - 1, 0) if pair in _WORDS else i
        word = pair if pair in _WORDS else words[i]
        if word in _OTHER:
            return None
        if word in _WORDS and (first > 0 or all(_SIZE.fullmatch(w) for w in words[i + 1:])):
            return _WORDS[word]
    return None


def channel_of(name: str) -> str | None:
    match = name_match(name)
    return match[0] if match else None


def find_map(folder: Path, channel: str) -> Path | None:
    """The file that holds one map: its plain name first (basecolor.png), then names ending in it."""
    best = None
    for path in sorted(Path(folder).iterdir()):
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        if path.stem.lower() == channel:
            return path
        match = name_match(path.stem)
        if match and match[0] in ((channel, "normal_dx") if channel == "normal" else (channel,)):
            rank = (match[0] != channel, match[1])  # an OpenGL normal map before a DirectX one
            if best is None or rank < best[0]:
                best = (rank, path)
    return best[1] if best else None


def write_png16(path: Path, pixels: np.ndarray, gray: bool = False) -> None:
    """RGB 16-bit PNG from float 0-1 pixels (rows top to bottom); a gray image fills all three
    channels, or stays one channel with gray=True. vtd_reference.read_image reads both back at
    full precision, the compositor the RGB ones."""
    if pixels.ndim == 2 and not gray:
        pixels = np.repeat(pixels[..., None], 3, axis=2)
    data = (np.clip(pixels, 0.0, 1.0) * 65535.0 + 0.5).astype(">u2")
    height, width = data.shape[:2]
    raw = b"".join(b"\x00" + row.tobytes() for row in data)

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 16, 0 if gray else 2, 0, 0, 0)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def grow(pixels: np.ndarray, filled: np.ndarray, margin: int = MARGIN_PX, nearest: bool = False) -> np.ndarray:
    """UV padding: a copy of pixels where every filled area is grown by `margin` texels into the
    empty ones, each new texel the mean of its filled neighbours (nearest=True copies one of them:
    ids must never blend). Texels further out keep what they had. Wraps round the image, as a
    texture does. The mesh's own texels never change."""
    out = np.array(pixels, np.float32)
    filled = np.array(filled, bool)
    h, w = filled.shape
    shifts = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]
    for _ in range(margin):
        near = np.zeros((h, w), bool)
        for shift in shifts:
            near |= np.roll(filled, shift, axis=(0, 1))
        ys, xs = np.nonzero(near & ~filled)
        if not len(ys):
            break
        total, count = np.zeros((len(ys),) + out.shape[2:], np.float32), np.zeros(len(ys), np.float32)
        for dy, dx in shifts:
            sy, sx = (ys - dy) % h, (xs - dx) % w
            use = filled[sy, sx] & (count == 0) if nearest else filled[sy, sx]
            total[use] += out[sy[use], sx[use]]
            count[use] += 1
        out[ys, xs] = (total.T / count).T
        filled[ys, xs] = True
    return out
