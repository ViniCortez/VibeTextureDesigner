"""Contact sheet of library materials: one row per material.

  python tools/material_sheet.py steel_bare iron_rusted --out output/library_test/material_sheet.jpg
  python tools/material_sheet.py                      # every material in library/materials
  python tools/material_sheet.py plastic='{"gloss": 0.9}' plastic='{"gloss": 0.1}'   # param variants
  python tools/material_sheet.py --maps output/crate/maps --bbox 0.6486 0.4625 0.4986 --size 1024
  python tools/material_sheet.py --crop 0.25          # zoom on the centre quarter (microdetail)

Each entry builds a recipe with that single material as one layer on a maps folder, composites it
with layer_composite.py, shades it with preview_flat.py and stacks the rows, labelled, into one JPG:
basecolor | roughness | metallic | height | shaded (flat key light) | studio
(soft-box reflections, to judge metals). Roughness and metallic 1/50/99 percentiles
are printed per material, with the compositing time.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
LIBRARY = ROOT / "library" / "materials"
COLUMNS = "basecolor | roughness | metallic | height | shaded | studio"


def write_png16_rgb(path: Path, data: np.ndarray) -> None:
    """Unfiltered 16-bit RGB PNG (the layout bake_mesh_maps writes; PIL cannot write it)."""
    import struct
    import zlib
    h, w = data.shape[:2]
    raw = (np.clip(data, 0, 1) * 65535 + 0.5).astype(">u2").reshape(h, w * 3).tobytes()
    rows = b"".join(b"\x00" + raw[y * w * 6:(y + 1) * w * 6] for y in range(h))

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def ensure_swatch_maps(folder: Path, size: int = 2048) -> None:
    """Flat 1 m swatch maps with a 16-bit position map (make_swatch_maps writes 8-bit position,
    which quantizes fine noise into blocks)."""
    if (folder / "position.png").is_file():
        return
    subprocess.run([sys.executable, str(TOOLS / "make_swatch_maps.py"), str(folder), "--size", str(size)],
                   check=True, capture_output=True)
    v, u = np.meshgrid((np.arange(size) + 0.5) / size, (np.arange(size) + 0.5) / size, indexing="ij")
    write_png16_rgb(folder / "position.png", np.stack([u, np.full_like(u, 0.5), v], axis=2))


def parse_entry(text: str) -> tuple[str, dict]:
    name, _, params = text.partition("=")
    return name, (json.loads(params) if params else {})


def percentiles(path: Path) -> list[float]:
    data = np.asarray(Image.open(path).convert("L"), np.float32) / 255.0
    return [round(float(v), 2) for v in np.percentile(data, (1, 50, 99))]


def crop_maps(src: Path, dst: Path, fraction: float) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for name in ("basecolor", "roughness", "metallic", "height", "normal"):
        image = Image.open(src / f"{name}.png")
        w, h = image.size
        cw, ch = int(w * fraction), int(h * fraction)
        x0, y0 = (w - cw) // 2, (h - ch) // 2
        image.crop((x0, y0, x0 + cw, y0 + ch)).save(dst / f"{name}.png")


def studio_shading(folder: Path, size: int) -> Image.Image:
    """View from above under a small studio rig (two soft boxes, sky gradient). Unlike the
    single-light flat preview it shows what metals look like: mirror-like areas pick up the
    soft boxes where the normal and roughness allow it, and rough areas blur into a haze."""
    def load(name, color):
        image = Image.open(folder / f"{name}.png").convert("RGB" if color else "L").resize((size, size), Image.LANCZOS)
        return np.asarray(image, np.float32) / 255.0
    base, rough, metal = load("basecolor", True) ** 2.2, load("roughness", False), load("metallic", False)[..., None]
    n = load("normal", True) * 2 - 1
    n[..., 1] *= -1
    n /= np.linalg.norm(n, axis=2, keepdims=True) + 1e-6
    nz = np.clip(n[..., 2:3], 0.0, 1.0)
    reflect = np.concatenate([2 * nz * n[..., :2], 2 * nz * nz - 1], axis=2)
    width = (0.006 + rough[..., None] ** 2 * 0.55)

    def box(direction, power):
        d = np.asarray(direction, np.float32)
        d /= np.linalg.norm(d)
        return power * (0.05 / (width + 0.01)) * np.exp(-(1 - np.clip(reflect @ d, -1, 1)[..., None]) / width)

    env = 0.10 + 0.30 * np.clip(reflect[..., 2:3], 0, 1) ** 2 + 0.12 * (1 - np.abs(reflect[..., 2:3]))
    env = env + box((-0.40, -0.45, 0.80), 7.0) + box((0.55, 0.25, 0.45), 2.5) + box((0.0, 0.7, 0.3), 1.2)
    f0 = 0.04 * (1 - metal) + base * metal
    fresnel = f0 + (1 - f0) * (1 - nz) ** 5
    key = np.asarray([-0.40, -0.45, 0.80], np.float32)
    key /= np.linalg.norm(key)
    diffuse = base * (1 - metal) * (0.22 + 0.9 * np.clip(n @ key, 0, 1)[..., None])
    color = diffuse + fresnel * env
    color = color / (1 + color)
    return Image.fromarray((np.clip(color * 1.35, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8))


def build_row(label: str, params: dict, args, folder: Path) -> tuple[Image.Image, dict]:
    folder.mkdir(parents=True, exist_ok=True)
    name = label.split("#")[0]
    layer = {"name": "material", "material": name}
    if params:
        layer["params"] = params
    recipe = {"size": args.size, "maps": str(Path(args.maps).resolve()), "bbox_size": list(args.bbox),
              "layers": [layer]}
    recipe_path = folder / "recipe.json"
    recipe_path.write_text(json.dumps(recipe, indent=1), encoding="utf-8")
    start = time.time()
    result = subprocess.run([sys.executable, str(TOOLS / "layer_composite.py"), str(recipe_path), "--out", str(folder)],
                            capture_output=True, text=True)
    elapsed = time.time() - start
    if result.returncode != 0:
        raise SystemExit(f"{label}: composite failed\n{result.stderr[-1500:]}")
    shade_src = folder
    if args.crop < 1.0:
        shade_src = folder / "crop"
        crop_maps(folder, shade_src, args.crop)
    row_path = folder / "row.jpg"
    subprocess.run([sys.executable, str(TOOLS / "preview_flat.py"), str(shade_src), str(row_path),
                    "--size", str(args.tile)], check=True, capture_output=True)
    stats = {"rough": percentiles(folder / "roughness.png"), "metal": percentiles(folder / "metallic.png"),
             "seconds": round(elapsed, 1)}
    flat = Image.open(row_path).convert("RGB")
    row = Image.new("RGB", (flat.width + args.tile, flat.height))
    row.paste(flat, (0, 0))
    row.paste(studio_shading(shade_src, args.tile), (flat.width, 0))
    return row, stats


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("entries", nargs="*", help="material id, or id=<json params>; default: all")
    parser.add_argument("--out", type=Path, default=ROOT / "output/library_test/material_sheet.jpg")
    parser.add_argument("--maps", default=str(ROOT / "output/library_test/material_swatch_maps"),
                        help="maps folder; the default flat swatch is generated on first use")
    parser.add_argument("--bbox", type=float, nargs=3, default=[1.0, 0.05, 1.0])
    parser.add_argument("--size", type=int, default=1024, help="composite resolution")
    parser.add_argument("--tile", type=int, default=320, help="pixels of each column in the sheet")
    parser.add_argument("--crop", type=float, default=1.0, help="shade only the centre fraction of the maps")
    args = parser.parse_args()

    if Path(args.maps).name == "material_swatch_maps":
        ensure_swatch_maps(Path(args.maps))
    entries = args.entries or sorted(p.stem for p in LIBRARY.glob("*.json"))
    work = args.out.parent / (args.out.stem + "_work")
    rows = []
    for index, text in enumerate(entries):
        name, params = parse_entry(text)
        label = f"{name}#{index}" if params else name
        row, stats = build_row(label, params, args, work / re.sub(r"[^\w#-]", "_", label))
        tag = name + (" " + json.dumps(params) if params else "")
        print(f"{tag:46s} rough p1/50/99 {stats['rough']}  metal {stats['metal']}  {stats['seconds']}s")
        banner = Image.new("RGB", (row.width, 18), (20, 20, 20))
        draw = ImageDraw.Draw(banner)
        draw.text((4, 3), f"{tag}   rough {stats['rough']} metal {stats['metal']}   [{COLUMNS}]", fill=(235, 235, 235))
        rows.append((banner, row))
    sheet = Image.new("RGB", (rows[0][1].width, sum(b.height + r.height for b, r in rows)))
    y = 0
    for banner, row in rows:
        sheet.paste(banner, (0, y))
        sheet.paste(row, (0, y + banner.height))
        y += banner.height + row.height
    args.out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(args.out, quality=88)
    print(f"sheet -> {args.out}  ({sheet.width}x{sheet.height})")


if __name__ == "__main__":
    main()
