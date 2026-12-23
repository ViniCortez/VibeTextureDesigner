"""Contact sheet of library materials, on an object under light, with an original beside them.

  python tools/material_sheet.py steel_bare iron_rusted --out output/library_test/material_sheet.jpg
  python tools/material_sheet.py                      # every material in library/materials
  python tools/material_sheet.py plastic='{"texture": 0.1}' plastic='{"texture": 1}'   # param variants
  python tools/material_sheet.py steel_painted --original scans/blue_metal_plate:2.5 --before ../old_checkout
  python tools/material_sheet.py steel_bare --scale 0.35     # on a 10 cm object (6: 2 m)

Each entry is composited as the one layer of a recipe on the swatch of tools/vtd_swatch.py, a rounded box and a
cylinder, and gives two rows: the object whole in daylight and in low light, 12 cm of a corner in both, 12 cm of
the cylinder; then color, roughness and normal texel for texel and the whole color and roughness maps. Judge
the whole first (does it read as the material? do patches repeat? do marks have a direction?), then the
corner (sharp? relief you could feel?), then the maps. The percentiles of the gloss are printed.

  --original FOLDER:METERS[:X,Y,W,H]  a texture set of the real thing, METERS wide, laid on the same object at
              its real size, first in the sheet. The four numbers pick a clean place of an object's own map
              (0-1). Add "^" after the meters when the grain runs up the image.
  --before DIR  another checkout of this repo: its version of each material comes above the new one
  --scale 1     size of the object: 0.35 is 10 cm, 1 is 30 cm, 6 is 2 m

The older flat sheet (basecolor | roughness | metallic | height | shaded | studio, on a square of the map) comes with
--flat, and with --maps FOLDER --bbox X UP DEPTH or --crop 0.25 (zoom on the centre).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
import vtd_swatch  # noqa: E402
from vtd_image import to_8bit  # noqa: E402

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


# ---------------------------------------------------------------- on an object
SHOTS = (("whole", "day"), ("whole", "low"), ("close", "day"), ("close", "low"), ("round", "day"))


def banner(text: str, width: int) -> Image.Image:
    image = Image.new("RGB", (width, 18), (20, 20, 20))
    ImageDraw.Draw(image).text((4, 3), text, fill=(235, 235, 235))
    return image


def texel_tiles(maps: dict, width: int, height: int) -> np.ndarray:
    """Color, roughness (contrast x2 around its median) and normal (x3) of the front, one texel per pixel; then
    the whole color and roughness maps."""
    size = maps["basecolor"].shape[0]
    start = int(size * 0.03)
    grey = lambda a: np.repeat(a[..., None], 3, 2) if a.ndim == 2 else a
    cut = {k: maps[k][start:start + height, start:start + width] for k in ("basecolor", "roughness", "normal")}
    flat = np.float32((0.5, 0.5, 1.0))
    tiles = [cut["basecolor"], (cut["roughness"] - np.median(cut["roughness"])) * 2.0 + 0.5, (cut["normal"] - flat) * 3.0 + flat]
    whole = [Image.fromarray(to_8bit(grey(maps[k]))).crop((0, 0, size, size * height // width)).resize((width, height), Image.LANCZOS)
             for k in ("basecolor", "roughness")]
    return np.concatenate([np.clip(grey(t), 0.0, 1.0) for t in tiles] + [np.asarray(t, np.float32) / 255.0 for t in whole], 1)


def lit_rows(text: str, maps: dict, width: int) -> list:
    """The two rows of one texture set, under a line that names it."""
    low, mid, high = np.percentile(maps["roughness"][maps["basecolor"].any(2)], (2, 50, 98))  # black: beside the islands
    seen = np.concatenate([vtd_swatch.render(maps, view, light, width) for view, light in SHOTS], 1)
    tiles = texel_tiles(maps, width, seen.shape[0])
    return [banner(f"{text}   roughness {low:.2f} {mid:.2f} {high:.2f}   [whole: day, low | corner: day, low | round]", seen.shape[1]),
            Image.fromarray(to_8bit(seen)), Image.fromarray(to_8bit(tiles))]


def composite(code: Path, name: str, params: dict, maps: Path, size: int, folder: Path) -> dict:
    """The maps of one material on a maps folder, with the tools and the library of a checkout."""
    folder.mkdir(parents=True, exist_ok=True)
    recipe = folder / "recipe.json"
    layer = {"name": "material", "material": name, **({"params": params} if params else {})}
    recipe.write_text(json.dumps({"size": size, "maps": str(maps.resolve()), "layers": [layer]}, indent=1), encoding="utf-8")
    command = [sys.executable, str(code / "tools" / "layer_composite.py"), str(recipe), "--out", str(folder)]
    if '"--vtd"' in Path(command[1]).read_text(encoding="utf-8"):  # before December 2026 a binary packed the ORM map
        command += ["--vtd", shutil.which("true") or "true"]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"{name}: composite failed ({code})\n{result.stderr[-1500:]}")
    return vtd_swatch.load_maps(folder)


def original(text: str, size: int, scale: float) -> dict:
    """The texture set of --original on the swatch."""
    match = re.fullmatch(r"(.+?):([\d.]+)(\^?)(?::([\d.,]+))?", text)
    crop = [float(v) for v in match[4].split(",")] if match and match[4] else None
    if not match or (crop and len(crop) != 4):
        raise SystemExit(f"--original {text!r}: use FOLDER:METERS or FOLDER:METERS:X,Y,W,H")
    return vtd_swatch.wrap(vtd_swatch.load_maps(Path(match[1])), float(match[2]), size, scale, crop, bool(match[3]))


def lit_sheet(args, entries: list) -> Image.Image:
    work = args.out.parent / (args.out.stem + "_work")
    size, width = args.size or 2048, args.tile or 400
    maps = work / f"swatch_{size}_{args.scale:g}"
    if not (maps / "mesh_info.json").is_file():
        vtd_swatch.write_maps(maps, size, args.scale)
    rows = []
    for text in args.original:
        rows += lit_rows(f"ORIGINAL {text}", original(text, size, args.scale), width)
    for index, text in enumerate(entries):
        name, params = parse_entry(text)
        tag = name + (" " + json.dumps(params) if params else "")
        for code, word in ([(args.before, "BEFORE")] if args.before else []) + [(ROOT, "NOW" if args.before else "")]:
            start = time.time()
            made = composite(code, name, params, maps, size, work / f"{index}_{name}{word}")
            print(f"{word:7s}{tag:46s} roughness 2/50/98 % {np.percentile(made['roughness'], (2, 50, 98)).round(3)}  {time.time() - start:.1f}s")
            rows += lit_rows(f"{word} {tag}".strip(), made, width)
    return stack(rows)


def stack(rows: list) -> Image.Image:
    sheet = Image.new("RGB", (max(r.width for r in rows), sum(r.height for r in rows)))
    y = 0
    for row in rows:
        sheet.paste(row, (0, y))
        y += row.height
    return sheet


def flat_sheet(args, entries: list) -> Image.Image:
    args.size, args.tile = args.size or 1024, args.tile or 320
    args.maps = args.maps or str(ROOT / "output/library_test/material_swatch_maps")
    if Path(args.maps).name == "material_swatch_maps":
        ensure_swatch_maps(Path(args.maps))
    work = args.out.parent / (args.out.stem + "_work")
    rows = []
    for index, text in enumerate(entries):
        name, params = parse_entry(text)
        label = f"{name}#{index}" if params else name
        row, stats = build_row(label, params, args, work / re.sub(r"[^\w#-]", "_", label))
        tag = name + (" " + json.dumps(params) if params else "")
        print(f"{tag:46s} rough p1/50/99 {stats['rough']}  metal {stats['metal']}  {stats['seconds']}s")
        rows += [banner(f"{tag}   rough {stats['rough']} metal {stats['metal']}   [{COLUMNS}]", row.width), row]
    return stack(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("entries", nargs="*", help="material id, or id=<json params>; default: all")
    parser.add_argument("--out", type=Path, default=ROOT / "output/library_test/material_sheet.jpg")
    parser.add_argument("--original", action="append", default=[], metavar="FOLDER:METERS[:X,Y,W,H]")
    parser.add_argument("--before", type=Path, metavar="DIR", help="another checkout to compare with")
    parser.add_argument("--scale", type=float, default=1.0, help="size of the object (1: a 30 cm box)")
    parser.add_argument("--size", type=int, help="composite resolution (2048; flat sheet 1024)")
    parser.add_argument("--tile", type=int, help="pixels of each column in the sheet (400; flat sheet 320)")
    parser.add_argument("--flat", action="store_true", help="the older sheet: squares of the maps")
    parser.add_argument("--maps", help="maps folder of a baked mesh (flat sheet)")
    parser.add_argument("--bbox", type=float, nargs=3, default=[1.0, 0.05, 1.0], help="of --maps, meters")
    parser.add_argument("--crop", type=float, default=1.0, help="shade only the centre fraction of the maps (flat sheet)")
    args = parser.parse_args()
    entries = args.entries or ([] if args.original else sorted(p.stem for p in LIBRARY.glob("*.json")))
    flat = args.flat or args.maps or args.crop < 1.0
    if flat and (args.original or args.before):
        raise SystemExit("--original and --before need the object, not --flat, --maps or --crop")
    sheet = (flat_sheet if flat else lit_sheet)(args, entries)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(args.out, quality=88)
    print(f"sheet -> {args.out}  ({sheet.width}x{sheet.height})")


if __name__ == "__main__":
    main()
