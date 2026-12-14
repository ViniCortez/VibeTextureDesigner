"""Texture a prop from a short brief: for a reference photo only, or no reference at all.

When an asset comes with finished textures, vtd_reference.py reads the regions and the
wear from them. Most requests have less: a mesh and a photo, or a mesh and a sentence.
This tool covers that path in four commands.

  python tools/vtd_prop.py islands <maps dir> --out <dir> [--min-share 0.003]
      Paints every UV island a distinct color with its number, plus islands.json (share of
      the texture, center in 0-1 of the bounding box [x, up, depth]). Render the folder
      with render_preview.py --textures <dir> to see which number is which part, then name
      the parts in the brief. Uses island.png (bake_mesh_maps.py --island).

  python tools/vtd_prop.py palette <photo> [--k 8]
      Dominant colors of a reference photo, background left out, as sRGB hex with their
      share. Product renders are often lit warm or cool: compare a known neutral (white
      text, a grey part) and correct the hex by eye before using it.

  python tools/vtd_prop.py defaults "<object type or description>"
      What library/object_types.json suggests for an object with no reference: parts,
      materials, colors and condition.

  python tools/vtd_prop.py build <brief.json> <maps dir> --out <recipe.json>
      Writes material_id.png + material_ids.json (the parts) into the maps folder and a
      recipe for layer_composite.py: one base layer per part, the wear stack of the
      brief's condition (library/conditions.json) and text decals.

The brief (sRGB hex colors; "where" is checked in order, later parts win):

  {"object": "fire alarm call point", "condition": "light",
   "parts": [
     {"name": "body", "material": "plastic", "color": "#b3201c", "roughness": 0.25},
     {"name": "panel", "material": "plastic", "color": "#e6e3da", "where": {"islands": [4, 7]}},
     {"name": "lever", "material": "steel_bare", "where": {"position": {"axis": "up", "max": 0.2}}},
     {"name": "screen", "fill": {"basecolor": "#101312", "roughness": 0.05}, "class": "glass",
      "where": {"mask": "screen.png"}}],
   "decals": [{"text": "FIRE ALARM", "color": "#f2efe6", "at": [0.5, 0.86, 0.0],
               "normal": [0, 0, -1], "size_m": 0.07, "font": "bold"}],
   "skip": ["ground_dirt"], "tweak": {"grime": {"opacity": 0.2}},
   "relief": 1.0}

"where" defaults to every texel no earlier part took. "material" is a library material
(steel_painted, plastic, rubber, steel_bare, brass, aluminum, wood_varnished, ...) whose
params get "color", "roughness" and any "params"; "fill" is a plain fill. The class of a
part (paint, metal, plastic, rubber, glass, wood, ...) decides which wear it takes
(library/material_rules.json); it follows the material unless "class" says otherwise.
"""
from __future__ import annotations

import argparse
import colorsys
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vtd_reference import hex_srgb, island_ids, read_image, srgb_to_lab, srgb_to_linear, to_hex, write_png16  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LIBRARY = ROOT / "library"
MATERIAL_CLASS = {"steel_painted": "paint", "plaster_painted": "paint", "plastic": "plastic",
                  "rubber": "rubber", "steel_bare": "metal", "steel_galvanized": "metal",
                  "aluminum": "metal", "brass": "metal", "copper": "metal", "iron_rusted": "metal",
                  "chrome": "chrome", "wood_varnished": "wood", "cardboard": "fabric", "concrete": "unknown"}
FONTS = {"bold": "DejaVuSans-Bold.ttf", "condensed": "DejaVuSans-Bold.ttf", "stencil": "DejaVuSans-Bold.ttf",
         "regular": "DejaVuSans.ttf", "serif": "DejaVuSerif-Bold.ttf", "mono": "DejaVuSansMono-Bold.ttf"}
FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/TTF"),
             Path("/Library/Fonts"), Path("C:/Windows/Fonts")]


def srgb(h: str) -> list:
    return [round(float(v), 4) for v in hex_srgb(h)]


def shade(h: str, value: float, sat: float) -> str:
    """The same hue, value and saturation scaled (dark scratches, light worn edges)."""
    r, g, b = hex_srgb(h)
    hh, ss, vv = colorsys.rgb_to_hsv(r, g, b)
    return to_hex(colorsys.hsv_to_rgb(hh, min(1.0, ss * sat), min(1.0, vv * value)))


# ---------------------------------------------------------------- islands
def cmd_islands(args) -> None:
    maps = Path(args.maps)
    size = read_image(maps / "position.png").shape[0]
    ids = island_ids(maps, size)
    pos = read_image(maps / "position.png")[..., :3]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    flat = ids.ravel()
    covered = flat > 0
    total = max(1, int(covered.sum()))
    labels, counts = np.unique(flat[covered], return_counts=True)
    order = np.argsort(-counts)
    rows = np.repeat(np.arange(size), size)
    cols = np.tile(np.arange(size), size)
    info, color = [], np.zeros((int(flat.max()) + 1, 3), np.float32)
    for rank, k in enumerate(order):
        island = int(labels[k])
        hue = (rank * 0.618034) % 1.0
        color[island] = colorsys.hsv_to_rgb(hue, 0.55, 0.85 if rank % 2 else 0.65)
        sel = flat == island
        center = pos.reshape(-1, 3)[sel].mean(0)
        info.append({"island": island, "share": round(100.0 * counts[k] / total, 2),
                     "center": [round(float(v), 3) for v in center],
                     "uv": [int(cols[sel].mean()), int(rows[sel].mean())]})
    image = Image.fromarray((color[ids] * 255).astype(np.uint8))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(find_font("bold"), max(12, size // 70))
    shown = [i for i in info if i["share"] >= args.min_share * 100]
    for i in shown:
        draw.text(tuple(i["uv"]), str(i["island"]), fill=(255, 255, 255), font=font,
                  anchor="mm", stroke_width=max(2, size // 700), stroke_fill=(0, 0, 0))
    image.save(out / "basecolor.png")
    Image.new("L", (size, size), 150).save(out / "roughness.png")
    Image.new("L", (size, size), 0).save(out / "metallic.png")
    (out / "islands.json").write_text(json.dumps(
        {"frame": "center: 0-1 of the bounding box [x, up, depth]", "islands": info}, indent=1))
    print(f"{len(info)} islands, {len(shown)} numbered (>= {args.min_share * 100:.1f} % of the texels)")
    for i in shown[:args.top]:
        print(f"  {i['island']:5d} {i['share']:6.2f} %  center {i['center']}")


# ---------------------------------------------------------------- palette
def cmd_palette(args) -> None:
    rgb = np.asarray(Image.open(args.photo).convert("RGB"), np.float32) / 255.0
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    background = np.median(border, 0)
    lab = srgb_to_lab(rgb.reshape(-1, 3))
    keep = np.linalg.norm(lab - srgb_to_lab(background[None])[0], axis=1) > 12
    if args.texture:  # a texture has no background: its border is part of the asset
        keep[:] = True
    pixels, plab = rgb.reshape(-1, 3)[keep], lab[keep]
    if len(pixels) > 60000:
        pick = np.random.default_rng(0).choice(len(pixels), 60000, replace=False)
        pixels, plab = pixels[pick], plab[pick]
    rng = np.random.default_rng(1)
    centers = plab[rng.choice(len(plab), args.k, replace=False)]
    for _ in range(25):
        near = np.argmin(((plab[:, None] - centers[None]) ** 2).sum(-1), 1)
        centers = np.array([plab[near == c].mean(0) if (near == c).any() else centers[c] for c in range(args.k)])
    print(f"background {to_hex(background)} left out; {len(pixels)} pixels")
    shares = np.bincount(near, minlength=args.k) / len(near)
    for c in np.argsort(-shares):
        # Median in sRGB: the mean of a cluster is pulled by its highlights and shadows.
        col = np.median(pixels[near == c], 0)
        print(f"  {to_hex(col)}  {100 * shares[c]:5.1f} %  L {centers[c][0]:5.1f}")


# ---------------------------------------------------------------- defaults
def cmd_defaults(args) -> None:
    types = json.loads((LIBRARY / "object_types.json").read_text(encoding="utf-8"))["types"]
    words = set(args.description.lower().replace("-", " ").split())
    scored = sorted(((len(words & set(t["keywords"])), name) for name, t in types.items()), reverse=True)
    if not scored or scored[0][0] == 0:
        print("no match; closest generic: " + ", ".join(n for n in types if n.startswith("generic")))
        return
    best = types[scored[0][1]]
    print(json.dumps({"type": scored[0][1], **{k: v for k, v in best.items() if k != "keywords"}}, indent=1))


# ---------------------------------------------------------------- build
def part_class(part: dict) -> str:
    if "class" in part:
        return part["class"]
    return MATERIAL_CLASS.get(part.get("material", ""), "unknown")


def part_mask(where, maps: Path, size: int, ids_cache: dict) -> np.ndarray:
    if where in (None, "rest"):
        return np.ones((size, size), bool)
    mask = np.zeros((size, size), bool)
    for key, value in where.items():
        if key == "islands":
            if "ids" not in ids_cache:
                ids_cache["ids"] = island_ids(maps, size)
            if isinstance(value, dict):
                value = pick_islands(value, ids_cache, maps, size)
            mask |= np.isin(ids_cache["ids"], value)
        elif key == "position":
            pos = read_image(maps / "position.png", size)
            axis = {"x": 0, "up": 1, "depth": 2}[value.get("axis", "up")]
            band = (pos[..., axis] >= value.get("min", 0.0)) & (pos[..., axis] <= value.get("max", 1.0))
            mask |= band
        elif key == "mesh_material":  # a material slot of the mesh itself (bake_mesh_maps.py)
            from vtd_regions import load_ids
            meta = maps / ("material_ids_mesh.json" if (maps / "material_ids_mesh.json").is_file() else "material_ids.json")
            png = maps / ("material_id_mesh.png" if (maps / "material_id_mesh.png").is_file() else "material_id.png")
            entries = json.loads(meta.read_text(encoding="utf-8"))["entries"]
            baked = load_ids(png, size, [e["id"] for e in entries])
            names = [value] if isinstance(value, str) else value
            mask |= np.isin(baked, [e["id"] for e in entries if e.get("material") in names])
        elif key == "mask":
            mask |= read_image(Path(value), size)[..., 0] > 0.5
        else:
            raise SystemExit(f"unknown \"where\" key {key!r}: islands, position, mesh_material or mask")
    return mask


def pick_islands(rule: dict, cache: dict, maps: Path, size: int) -> list:
    """Islands by size and place: {"max_share": 0.4, "min_share": 0, "center": {"depth": [0.9, 1]}}.
    Raised letters, screws and rivets are many small islands: pick them all at once."""
    if "stats" not in cache:
        ids = cache["ids"].ravel()
        pos = read_image(maps / "position.png", size)[..., :3].reshape(-1, 3)
        n = int(ids.max()) + 1
        count = np.bincount(ids, minlength=n).astype(np.float64)
        centers = np.stack([np.bincount(ids, pos[:, a], minlength=n) for a in range(3)], 1) / np.maximum(count, 1)[:, None]
        cache["stats"] = (100.0 * count / max(1, (ids > 0).sum()), centers)
    share, centers = cache["stats"]
    ok = (share >= rule.get("min_share", 0.0)) & (share <= rule.get("max_share", 100.0))
    for axis, (lo, hi) in rule.get("center", {}).items():
        a = {"x": 0, "up": 1, "depth": 2}[axis]
        ok &= (centers[:, a] >= lo) & (centers[:, a] <= hi)
    ok[0] = False
    picked = [int(i) for i in np.nonzero(ok)[0] if i not in rule.get("except", [])]
    return picked + [int(i) for i in rule.get("plus", [])]


def text_decal(spec: dict, out: Path) -> str:
    """RGBA image of a line of stencilled or printed text (several lines with \\n)."""
    font = ImageFont.truetype(find_font(spec.get("font", "bold")), 160)
    lines = spec["text"].split("\n")
    probe = ImageDraw.Draw(Image.new("L", (8, 8)))
    boxes = [probe.textbbox((0, 0), line, font=font) for line in lines]
    width = max(b[2] - b[0] for b in boxes) + 40
    step = 190
    image = Image.new("RGBA", (width, step * len(lines) + 30), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    rgb = tuple(int(round(v * 255)) for v in hex_srgb(spec.get("color", "#f0f0f0")))
    for i, line in enumerate(lines):
        x = 20 if spec.get("align") == "left" else width / 2
        draw.text((x, 15 + i * step), line, font=font, fill=rgb + (255,), anchor="la" if x == 20 else "ma")
    if spec.get("stencil"):  # stencil bridges: thin gaps cut through every glyph
        arr = np.array(image)
        arr[:, ::max(2, width // 9)][..., 3] = 0
        image = Image.fromarray(arr)
    if spec.get("font", "bold") in ("condensed", "stencil"):  # narrow signage letters
        image = image.resize((max(1, int(image.width * 0.72)), image.height), Image.LANCZOS)
    name = out / ("decal_" + "".join(c if c.isalnum() else "_" for c in spec["text"].lower())[:40] + ".png")
    image.save(name)
    return str(name)


def find_font(kind: str) -> str:
    for folder in FONT_DIRS:
        if (folder / FONTS.get(kind, kind)).is_file():
            return str(folder / FONTS.get(kind, kind))
    raise SystemExit(f"font {kind!r} not found; install DejaVu fonts or pass a .ttf path")


# Fine relief of a surface, read from the reference (or the photo's highlights): Poly Haven's
# ammo can and TV paint are smooth (fine relief 0.1-0.3), the welding cart's tubes satin (1.0),
# the fire alarm and the LPG tank textured (1.8-3.3). Scales the grain's height only.
FINISH = {"smooth": 0.1, "satin": 1.0, "textured": 2.0, "rough": 3.5}


def texel_mm(maps: Path, size: int) -> float | None:
    info = maps / "mesh_info.json"
    if not info.is_file():
        return None
    data = json.loads(info.read_text(encoding="utf-8"))
    if "meters_per_px" not in data:
        return None
    return float(data["meters_per_px"]) * 1000.0 * data.get("bake_size", size) / size


def resolve(value, part_color: str | None):
    if isinstance(value, str) and value.startswith("{"):
        base = part_color or "#808080"
        return srgb(shade(base, 0.55, 0.6) if value == "{dark}" else shade(base, 1.25, 0.8))
    if isinstance(value, str) and value.startswith("#"):
        return srgb(value)
    return value


def cmd_build(args) -> None:
    brief = json.loads(Path(args.brief).read_text(encoding="utf-8"))
    maps = Path(args.maps).resolve()
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    size = int(brief.get("size", 2048))
    parts = brief["parts"]

    # Parts -> material ids (later parts win), backing up the baked ids once.
    for name, backup in (("material_id.png", "material_id_mesh.png"), ("material_ids.json", "material_ids_mesh.json")):
        if (maps / name).is_file() and not (maps / backup).exists():
            shutil.copy(maps / name, maps / backup)
    ids = np.zeros((size, size), np.int32)
    cache, entries = {}, []
    for i, part in enumerate(parts):
        ids[part_mask(part.get("where"), maps, size, cache)] = i + 1
        color = part.get("color") or part.get("fill", {}).get("basecolor", "#808080")
        entries.append({"id": i + 1, "object": "brief", "slot": 0, "material": part["name"],
                        "class": part_class(part), "color": [round(float(v), 4) for v in srgb_to_linear(hex_srgb(color))],
                        "metallic": float(part.get("metallic", 1.0 if part_class(part) in ("metal", "chrome") else 0.0)),
                        "roughness": float(part.get("roughness", 0.5)), "alpha": 1.0, "transmission": 0.0,
                        "swatch": color})
    pixels = np.zeros((size, size, 3), np.float32)
    pixels[..., 0] = ids / 255.0
    write_png16(maps / "material_id.png", pixels)
    (maps / "material_ids.json").write_text(json.dumps(
        {"encoding": "material_id.png red = id / 255", "source": f"vtd_prop.py build {args.brief}",
         "entries": entries}, indent=1), encoding="utf-8")
    for e in entries:
        print(f"  {e['id']:3d} {e['material']:<16} {e['class']:<8} {100.0 * (ids == e['id']).mean():5.1f} %")

    # Base layers.
    grains = {m: e["grain"] for m, e in json.loads((LIBRARY / "microsurface.json").read_text(
        encoding="utf-8"))["materials"].items() if isinstance(e, dict) and "grain" in e}
    layers = []
    for part in parts:
        layer = {"name": part["name"], "only": part["name"], "effect": "base"}
        if "fill" in part:
            layer["fill"] = {k: resolve(v, None) for k, v in part["fill"].items()}
        else:
            params = dict(part.get("params", {}))
            if "color" in part:
                params["color"] = srgb(part["color"])
            if "roughness" in part:
                params["roughness"] = part["roughness"]
            layer.update(material=part.get("material", "plastic"), params=params)
        # Grain: Poly Haven paint, plastic and metal carry 2-4x the fine color and roughness
        # variation of a clean procedural fill, and a fine relief (normal slope ~0.04 on flat
        # paint at 1 mm texels). Without it the surface reads as low-res and plastic-smooth.
        grain = grains.get(part.get("material", "plastic"))
        if grain and part.get("grain", 1.0):
            k = float(part.get("grain", 1.0)) * float(brief.get("grain", 1.0))
            finish = part.get("finish", brief.get("finish", "satin"))
            if finish not in FINISH:
                raise SystemExit(f"part {part['name']}: finish must be one of {', '.join(FINISH)}")
            grain = dict(grain, height=grain["height"] * FINISH[finish])
            seed = 40 + len(layers)
            layer["detail"] = {"source": "grunge", "name": "speckle", "density": 0.9, "clustering": 0.3,
                               "contrast": 0.8, "seed": seed, "blur": 1,
                               "ops": [{"op": "average", "source": "grunge", "name": "mottle", "scale": 0.25,
                                        "grain": 0.8, "seed": seed + 1}],
                               **{key: round(v * k, 4) for key, v in grain.items()}}
        layers.append(layer)

    decal_dir = out.parent / "decals"
    protect = []
    for d in brief.get("decals", []):
        decal_dir.mkdir(exist_ok=True)
        spec = {k: v for k, v in d.items() if k not in ("text", "color", "font", "stencil", "align", "opacity", "under_wear")}
        spec["image"] = d.get("image") or text_decal(d, decal_dir)
        spec.setdefault("roughness", d.get("roughness", 0.45))
        layers.append({"name": "decal " + d.get("text", Path(spec["image"]).stem)[:20], "decal": spec,
                       "opacity": d.get("opacity", 0.95)})
        if not d.get("under_wear", True):
            protect.append({"op": "subtract", "source": {"source": "decal", **spec}})

    # Wear stack of the condition.
    lib = json.loads((LIBRARY / "conditions.json").read_text(encoding="utf-8"))
    condition = lib["aliases"].get(brief.get("condition", "used"), brief.get("condition", "used"))
    skip, tweak = set(brief.get("skip", [])), brief.get("tweak", {})
    classes = {part_class(p) for p in parts}
    for template in lib["conditions"][condition]:
        if template["name"] in skip:
            continue
        layer = json.loads(json.dumps(template))
        layer.update(tweak.get(layer["name"], {}))
        allowed = layer.pop("classes", None)
        targets = [p for p in parts if allowed is None or part_class(p) in allowed]
        if allowed is not None and not (classes & set(allowed)):
            continue
        fill = layer.get("fill", {})
        per_part = any(isinstance(v, str) and v.startswith("{") for v in fill.values())
        if protect:
            layer["mask_ops"] = layer.get("mask_ops", []) + protect
        if "params" in layer and "color" in layer["params"]:
            layer["params"]["color"] = resolve(layer["params"]["color"], None)
        if per_part:
            for p in targets:
                copy = json.loads(json.dumps(layer))
                copy["name"] = f"{layer['name']} {p['name']}"
                copy["only"] = p["name"]
                color = p.get("color") or p.get("fill", {}).get("basecolor")
                copy["fill"] = {k: resolve(v, color) for k, v in fill.items()}
                layers.append(copy)
        else:
            if allowed is not None:
                layer["only"] = [p["name"] for p in targets]
            layer["fill"] = {k: resolve(v, None) for k, v in fill.items()} if fill else layer.get("fill")
            if layer["fill"] is None:
                layer.pop("fill")
            layers.append(layer)
    if brief.get("occlusion"):
        # Deep recesses (inner walls, the inside of a box) read darker in most texture sets.
        layers.append({"name": "occlusion", "effect": "dirt", "fill": {"basecolor": srgb("#2b2724")},
                       "opacity": float(brief["occlusion"]),
                       "mask": {"source": "map:ambient_occlusion", "invert": True, "levels": [0.35, 0.8]}})
    layers += brief.get("layers", [])

    recipe = {"size": size, "maps": str(maps), "physical_scale": True, "wear": "medium",
              "story": brief.get("object", ""), "layers": layers}
    if (maps / "ambient_occlusion.png").is_file():
        recipe["ambient_occlusion"] = str(maps / "ambient_occlusion.png")
    for key in ("base_normal", "material_rules"):
        if key in brief:
            recipe[key] = brief[key]
    # Relief: library values times the brief's "relief". Not scaled by texel size: the toolbox
    # (0.54 mm texels) wanted half, the fire alarm (0.13 mm) wanted more; it follows the
    # asset's author, so tune it against compare's bump column when there is a reference.
    relief = float(brief.get("relief", 1.0))
    mm = texel_mm(maps, size)
    micro = json.loads((LIBRARY / "microsurface.json").read_text(encoding="utf-8"))
    mats = {p.get("material") for p in parts if p.get("material")} | {"steel_bare", "iron_rusted"}
    recipe["microsurface"] = {"materials": {m: round(micro["materials"][m]["relief"] * relief, 3)
                                            for m in mats if m in micro.get("materials", {})}}
    out.write_text(json.dumps(recipe, indent=1), encoding="utf-8")
    print(f"recipe {out}: {len(layers)} layers, condition {condition}"
          + (f", relief x{relief:.2f} ({mm:.2f} mm texels)" if mm else ""))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("islands")
    p.add_argument("maps")
    p.add_argument("--out", required=True)
    p.add_argument("--min-share", type=float, default=0.003, help="number islands above this share (0-1)")
    p.add_argument("--top", type=int, default=25)
    p = sub.add_parser("palette")
    p.add_argument("photo")
    p.add_argument("--k", type=int, default=8)
    p.add_argument("--texture", action="store_true", help="the image is a texture (no background to leave out)")
    p = sub.add_parser("defaults")
    p.add_argument("description")
    p = sub.add_parser("build")
    p.add_argument("brief")
    p.add_argument("maps")
    p.add_argument("--out", required=True)
    args = ap.parse_args()
    {"islands": cmd_islands, "palette": cmd_palette, "defaults": cmd_defaults, "build": cmd_build}[args.cmd](args)


if __name__ == "__main__":
    main()
