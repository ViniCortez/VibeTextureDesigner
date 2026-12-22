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
params get "color", "roughness" and any "params"; "fill" is a plain fill; "textures" a scanned
set ("scan:rough_wood", with "tile", "uv_rotate", "part_offset", "roughness_remap"... as in
layer_composite; give it a "class"). A "textures" folder (the object's own maps in its UVs) gets
no procedural grain unless the part sets "grain". "substrate" names what lies under a part's
paint ({"material": "wood_varnished", "color": "#7a5b46", ...}): chips show that material
instead of bare steel, and rust skips the part. The class of a
part (paint, metal, plastic, rubber, glass, wood, ...) decides which wear it takes
(library/material_rules.json); it follows the material unless "class" says otherwise.

Where: {"islands": [..]} or {"islands": {"max_share", "center": {"x": [lo, hi] or a list of
ranges, "up", "depth"}, "except": [..]}}, {"position": ...}, {"mask": file}, {"map":
{"name": "part_kind", "channel": "g"}} (a baked attribute above 0.5), {"band": {"axis": "x" | "up" |
"depth" | [x, up, depth], "at": 0.5 or "at_m", "width_m": 0.05, "along": {"axis": "up", "min": 0.8,
"max": 1.0}}} (a strip across the object: packing tape, a strap, a torn seam; a list for several),
and "and": [where, ...] to intersect (the TV's speaker grille is island 6 inside a box).

Wear (copy it from the reference, effect by effect; the condition is only the start):
  "wear": {"chips": 0.6, "rust_spots": 0, "fine_scratches": {"amount": 0.6, "off": ["screen"]},
           "grime": {"amount": 0.8, "where": {"up": [0.3, 0.85], "cavity": true}, "color": "#3a3a2e"}}
  0 drops the effect, 1 is as the condition draws it, 2 heavy; "on"/"off" name parts. A part
  opts out with its own "wear": {"grime": 0}. "effect_relief": {"rust": 1.4} gives an effect
  more microsurface (pitted rust). "crisp" (default 0.6) breaks soft transitions with crisp
  noise so nothing reads blurred.
Imperfections (roughness-only marks, library/imperfections.json), per part:
  "imperfections": {"edge_dust": 1, "smudges": 0.6, "fingerprints": 0.5, "specks": 0.8}
Finish: "smooth" | "satin" | "textured" | "rough" or a number (scales the grain's height).
Extra "layers": raw recipe layers appended last (e.g. grime placed from the reference).
Sheltered faces: "interior" (inside a vessel, box, lid or handle loop: far occlusion; metal,
chrome and ceramic parts by default) and "underside" (faces turned down under an overhang, like a
lid's flange: world normal times the far occlusion, darken only), each {"color", "amount", "only"}.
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
from vtd_reference import box, hex_srgb, island_ids, read_image, srgb_to_lab, srgb_to_linear, to_hex, write_png16  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LIBRARY = ROOT / "library"
MATERIAL_CLASS = {"steel_painted": "paint", "plaster_painted": "paint", "plastic": "plastic",
                  "rubber": "rubber", "steel_bare": "metal", "steel_galvanized": "metal",
                  "aluminum": "metal", "brass": "metal", "copper": "metal", "iron_rusted": "metal",
                  "chrome": "chrome", "wood_varnished": "wood", "cardboard": "paper", "packing_tape": "plastic", "concrete": "unknown",
                  "ceramic_glazed": "ceramic", "leather": "leather"}
# Keys of a scanned-texture part ("textures": "scan:<id>") that pass through to its layer.
SCAN_KEYS = ("textures", "tile", "uv_rotate", "part_offset", "part_variation", "tint", "saturation",
             "brightness", "roughness_remap", "detile", "scan_res", "strips", "height_from_color")
FONTS = {"bold": "DejaVuSans-Bold.ttf", "condensed": "DejaVuSans-Bold.ttf", "stencil": "DejaVuSans-Bold.ttf",
         "regular": "DejaVuSans.ttf", "serif": "DejaVuSerif-Bold.ttf", "mono": "DejaVuSansMono-Bold.ttf"}
FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/TTF"),
             Path("/Library/Fonts"), Path("C:/Windows/Fonts")]


def part_only(names) -> dict:
    """A layer's "only" for brief parts, always by name. A bare string that happens to be a class
    name ("chrome", "metal", "rubber", "glass", "plastic") selects the class instead: the gaming
    console's chrome logo, a part named "chrome" of class metal, came out with no texel at all."""
    return {"name": names}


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
    # Gloss hint: specular highlights are near-white, low-chroma texels much brighter than a
    # color and touching it. None means a matte surface (roughness 0.7+, even): the rack's paint
    # and its oxidised shelves showed none, and reading them as satin was the photo-only
    # version's biggest roughness error (16/12). Artists judge roughness from reflections, never
    # from the color's value.
    small = Image.open(args.photo).convert("RGB")
    small.thumbnail((700, 700))
    srgb = np.asarray(small, np.float32) / 255.0
    slab = srgb_to_lab(srgb.reshape(-1, 3)).reshape(srgb.shape)
    sback = np.linalg.norm(slab - srgb_to_lab(background[None])[0], axis=2) > 12
    if args.texture:
        sback[:] = True
    label = np.argmin(((slab[..., None, :] - centers[None, None]) ** 2).sum(-1), 2)
    chroma = np.hypot(slab[..., 1], slab[..., 2])
    for c in np.argsort(-shares):
        # Median in sRGB: the mean of a cluster is pulled by its highlights and shadows.
        col = np.median(pixels[near == c], 0)
        own = (label == c) & sback
        grown = box_any(own, 3)
        spec = grown & ~own & sback & (slab[..., 0] > max(centers[c][0] + 28, 72)) & (chroma < 12)
        share = min(spec.sum() / max(own.sum(), 1) * 100, 99.9)
        if centers[c][0] + 28 > 92:
            # A highlight on a light color is barely brighter than the color itself (the
            # alarm's white panel is glossy, 0.14, yet showed none): judge it by eye.
            hint = "too light to judge from highlights: look for reflections"
        elif own.sum() < 400:
            hint = "too few pixels to judge"
        elif centers[c][0] < 35 and share < 0.4:
            # A satin highlight on a dark color stays far under L* 72: the ottoman's leather
            # (roughness 0.40) showed none and read as "matte 0.7+" (rule 52).
            hint = "dark: highlights too faint to judge, look for reflections by eye"
        else:
            hint = ("no highlights: matte, roughness 0.7+ and even" if share < 0.4 else
                    "soft highlights: satin, roughness 0.4-0.6" if share < 2.5 else "sharp highlights: glossy, roughness 0.1-0.35")
        albedo = sheen_free(col, args.sheen)
        note = f"  albedo ~{to_hex(albedo)}" if centers[c][0] < 45 else ""
        print(f"  {to_hex(col)}  {100 * shares[c]:5.1f} %  L {centers[c][0]:5.1f}  highlights {share:4.1f} %  {hint}{note}")
    if args.metal:
        print(f"  bare metal base color (F0): {metal_f0(pixels, plab)}")


def sheen_free(col: np.ndarray, sheen: float = 0.03) -> np.ndarray:
    """A dark non-metal's albedo from its color in a photo (rule 52). Every dielectric reflects
    about 4-5 % of the light as a colorless sheen on top of its diffuse color; on a light color
    that is a few percent, on a dark one it is most of what the camera sees. The Poly Haven
    ottoman's leather (#2c2521, linear 0.022) rendered as #433f3d under the neutral HDRI: the
    same +0.031 in linear on all three channels, a white sheen, which made the photo-only
    version 14 delta E too light. Subtracting it in linear light gives the albedo. Assumes the
    photo is exposed so that a mid grey reads mid grey (the neutral render is); only clusters
    under L* 45 print it, where it matters."""
    lin = srgb_to_linear(np.asarray(col, np.float64))
    lin = np.clip(lin - float(sheen), 0.0115, 1.0)  # sRGB 30: the darkest real non-metal (charcoal ~50)
    return np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055)


def metal_f0(pixels: np.ndarray, plab: np.ndarray) -> str:
    """Base color (F0) of a bare metal from a photo of it (rule 48). A metal shows its color only
    where it reflects something bright; the rest of a product shot reflects the dark room, so the
    dominant clusters of a polished brass pot are dark orange-browns (#773c08, #552907) that are
    nobody's albedo. On Poly Haven's brass pot the median of the object's 70-92 % lightness band,
    with white specular highlights left out, gave #d4976c against the original's #c59368 (delta E
    5.4); the dominant cluster was 30+ away and the band 50-80 % 13.6."""
    chroma = np.hypot(plab[:, 1], plab[:, 2])
    ok = ~((plab[:, 0] > 85) & (chroma < 15))
    if ok.sum() < 100:
        ok[:] = True
    lo, hi = np.percentile(plab[ok, 0], [70, 92])
    band = ok & (plab[:, 0] >= lo) & (plab[:, 0] <= hi)
    return to_hex(np.median(pixels[band], 0))


def box_any(mask: np.ndarray, radius: int) -> np.ndarray:
    """True within `radius` px of a True texel (a square dilation)."""
    out = mask.copy()
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            out |= np.roll(np.roll(mask, dy, 0), dx, 1)
    return out


# ---------------------------------------------------------------- defaults
def cmd_defaults(args) -> None:
    types = json.loads((LIBRARY / "object_types.json").read_text(encoding="utf-8"))["types"]
    words = set(args.description.lower().replace("-", " ").split())
    # Material words count twice: "glazed ceramic pot with lid" shares "pot" and "lid" with
    # cookware, and was textured as brass until the material decided (rule 50).
    scored = sorted(((len(words & set(t["keywords"])) + len(words & set(t.get("strong", []))), name)
                     for name, t in types.items()), reverse=True)
    if not scored or scored[0][0] == 0:
        print("no match; closest generic: " + ", ".join(n for n in types if n.startswith("generic")))
        return
    best = types[scored[0][1]]
    print(json.dumps({"type": scored[0][1], **{k: v for k, v in best.items() if k not in ("keywords", "strong")}}, indent=1))


# ---------------------------------------------------------------- build
def part_class(part: dict) -> str:
    if "class" in part:
        return part["class"]
    return MATERIAL_CLASS.get(part.get("material", ""), "unknown")


def pad_part_ids(ids: np.ndarray, maps: Path, size: int, ids_cache: dict, max_steps: int = 4096) -> float:
    """UV padding for the parts (rule 48). The default part ("rest", no "where") also takes the
    gutter between the UV islands, so a small part kept the material of the big one all round
    it: on the Poly Haven brass pot the wooden knob's islands sat in a gutter of brass, metallic
    1, which bleeds into the knob's edges as soon as the texture is mip-mapped or filtered (and
    66 % of the knob's region read as metal against the original). Every texel outside the
    islands now takes the part of the nearest island texel, the way a bake's margin grows each
    island outward. Needs island.png (bake --island); returns the share of texels changed."""
    if not (maps / "island.png").is_file():
        return 0.0
    if "ids" not in ids_cache:
        ids_cache["ids"] = island_ids(maps, size)
    covered = ids_cache["ids"] > 0
    if covered.all() or not covered.any():
        return 0.0
    out = np.where(covered, ids, 0)
    todo = ~covered
    for _ in range(max_steps):
        if not todo.any():
            break
        grown = out.copy()
        for axis, shift in ((0, 1), (0, -1), (1, 1), (1, -1)):
            moved = np.roll(out, shift, axis=axis)
            # no wrap-around: the rolled-in edge row or column carries nothing
            edge = [slice(None), slice(None)]
            edge[axis] = slice(0, 1) if shift == 1 else slice(-1, None)
            moved[tuple(edge)] = 0
            take = (grown == 0) & (moved > 0)
            grown[take] = moved[take]
        new = todo & (grown > 0)
        if not new.any():
            break
        out[new] = grown[new]
        todo &= ~new
    changed = ~covered & (out > 0) & (out != ids)
    ids[~covered & (out > 0)] = out[~covered & (out > 0)]
    return float(changed.mean())



AXES = {"x": 0, "up": 1, "depth": 2}


def band_mask(spec: dict, maps: Path, size: int) -> np.ndarray:
    """A strip across the object, as a strap or a piece of packing tape lies on it: the texels
    within width_m / 2 of a plane across "axis" (at a fraction "at" of the bounding box, or
    "at_m" meters from its low corner), optionally only where a second axis ("along") is in
    [min, max] (fractions of the box), so a tape ends a few cm down the sides. Straight along its
    length like real tape, with a slight waver ("ragged_m", default 0.6 mm) and torn ends
    ("torn_m", default 6 mm), never a soft edge: tape is a sheet, not dirt (Poly Haven
    cardboard_box_01, rule 51). A strap around a box is one band across "up" at its height."""
    import vtd_grunge
    pos = read_image(maps / "position.png", size)[..., :3]
    info = json.loads((maps / "mesh_info.json").read_text(encoding="utf-8")) if (maps / "mesh_info.json").is_file() else {}
    dims = np.asarray(info.get("bbox_size_m", [1.0, 1.0, 1.0]), np.float64)
    valid = pos.max(-1) > 0
    out = np.zeros((size, size), bool)
    if not valid.any():
        return out
    m = pos[valid].astype(np.float64) * dims
    seed = int(spec.get("seed", 0))

    def coord(axis):
        if isinstance(axis, str):
            i = AXES[axis]
            return m[:, i], float(dims[i])
        v = np.asarray(axis, np.float64)
        v = v / max(np.linalg.norm(v), 1e-9)
        c = m @ v
        return c - c.min(), float(c.max() - c.min())

    def wobble(amp, freq, salt):
        if amp <= 0:
            return 0.0
        return (vtd_grunge.fbm(m.astype(np.float32), freq, 3, seed + salt, 0.6) - 0.5) * 2.0 * amp

    c, length = coord(spec.get("axis", "x"))
    center = float(spec["at_m"]) if "at_m" in spec else float(spec.get("at", 0.5)) * length
    half = 0.5 * float(spec.get("width_m", 0.048))
    ragged = float(spec.get("ragged_m", 0.0006))
    inside = np.abs(c - center) + wobble(ragged, 1.0 / 0.01, 1) < half
    along = spec.get("along")
    if along:
        c2, length2 = coord(along.get("axis", "up"))
        torn = float(along.get("torn_m", spec.get("torn_m", 0.006)))
        t = wobble(torn, 1.0 / 0.004, 2)
        lo, hi = float(along.get("min", 0.0)) * length2, float(along.get("max", 1.0)) * length2
        inside &= (c2 + t >= lo) & (c2 + t <= hi)
    out[valid] = inside
    return out

def stitch_mask(spec: dict, maps: Path, size: int, ids_cache: dict) -> np.ndarray:
    """A row of stitches (thread) along a seam: upholstery, bags, shoes, car seats (Poly Haven
    Ottoman_01, rule 52). The seam is either the border of UV islands ("islands": [..], the row
    "inset_mm" inside each island's edge, as topstitching runs beside a piping or welt seam) or
    a plane across the object ("band": {"axis", "at" or "at_m"}, as for tape), for a seam in the
    middle of a panel. "and" keeps it to part of the seam ({"position": {"axis": "up", "min":
    0.8}}: only the row along the top); "along": ["x", "depth"] keeps only the rows that run
    along those axes (the long sides of a strip, not its ends). The thread is dashed in 3D, "stitch_mm" long with
    "gap_mm" between stitches, "width_mm" wide (1-1.5 mm upholstery thread). Measured on the
    ottoman: 6-7 mm stitches, 3 mm gaps, 4-6 mm inside the piping seam. Returns 0-1 per texel."""
    from scipy import ndimage as ndi
    pos = read_image(maps / "position.png", size)[..., :3].astype(np.float64)
    info = json.loads((maps / "mesh_info.json").read_text(encoding="utf-8")) if (maps / "mesh_info.json").is_file() else {}
    dims = np.asarray(info.get("bbox_size_m", [1.0, 1.0, 1.0]), np.float64)
    valid = pos.max(-1) > 0
    m = pos * dims
    mm = texel_mm(maps, size) or 1.0
    if "islands" in spec:
        if "ids" not in ids_cache:
            ids_cache["ids"] = island_ids(maps, size)
        ids = ids_cache["ids"]
        inset = float(spec.get("inset_mm", 5.0)) / mm
        f = np.full((size, size), 1e3, np.float64)
        for i in spec["islands"]:
            inside = ids == int(i)
            if inside.any():
                d = ndi.distance_transform_edt(inside)
                f = np.where(inside, d - inset, f)
        f = np.where(ids > 0, f, 1e3)
    elif "band" in spec:
        band = spec["band"]
        i = AXES[band.get("axis", "x")]
        center = float(band["at_m"]) if "at_m" in band else float(band.get("at", 0.5)) * dims[i]
        f = np.where(valid, (m[..., i] - center) * 1000.0 / mm, 1e3)
    else:
        raise SystemExit("a stitch row needs \"islands\" or \"band\"")
    half = 0.5 * float(spec.get("width_mm", 1.3)) / mm
    line = np.clip(half - np.abs(f) + 0.5, 0.0, 1.0)
    # Direction of the seam in 3D: the UV tangent of the line (across the gradient of f),
    # carried through the position map. The stitches are dashed along the axis the seam runs on.
    fs = ndi.gaussian_filter(np.clip(f, -50, 50), 2.0)
    gy, gx = np.gradient(fs)
    dpy, dpx = np.gradient(m, axis=(0, 1))
    t3 = dpx * (-gy)[..., None] + dpy * gx[..., None]
    axis = np.argmax(np.abs(t3), -1)
    coord = np.take_along_axis(m, axis[..., None], -1)[..., 0] * 1000.0  # mm along the seam
    period = float(spec.get("stitch_mm", 6.5)) + float(spec.get("gap_mm", 3.0))
    duty = float(spec.get("stitch_mm", 6.5)) / period
    phase = np.mod(coord / period + 0.37 * int(spec.get("seed", 0)), 1.0)
    soft = max(mm / period, 1e-3)  # one texel of anti-aliasing, centred on each end of a stitch
    dash = np.clip(np.minimum(phase / soft, (duty - phase) / soft) + 0.5, 0.0, 1.0)
    out = line * dash * valid
    if "along" in spec:  # only the rows that run along these axes (not the island's short ends)
        keep = np.isin(axis, [AXES[a] for a in spec["along"]])
        out = out * ndi.binary_opening(keep, iterations=2)
    if "and" in spec:
        out = out * part_mask(spec["and"], maps, size, ids_cache)
    return out.astype(np.float32)


def part_mask(where, maps: Path, size: int, ids_cache: dict) -> np.ndarray:
    if where in (None, "rest"):
        return np.ones((size, size), bool)
    mask = np.zeros((size, size), bool)
    if set(where) == {"and"}:
        mask[:] = True
    for key, value in where.items():
        if key == "and":  # intersect: {"islands": [6], "and": {"position": {...}}}
            continue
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
        elif key == "band":  # straps and packing tape: a strip across the object (rule 51)
            for spec in (value if isinstance(value, list) else [value]):
                mask |= band_mask(spec, maps, size)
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
        elif key == "map":  # a baked attribute: {"map": "part_kind", "channel": "g"} (crate brackets)
            spec = {"name": value} if isinstance(value, str) else value
            data = read_image(maps / f"{spec['name']}.png", size)
            mask |= data[..., "rgb".index(spec.get("channel", "r"))] > float(spec.get("above", 0.5))
        else:
            raise SystemExit(f"unknown \"where\" key {key!r}: islands, position, band, mesh_material, map, mask or and")
    if "and" in where:
        for sub in (where["and"] if isinstance(where["and"], list) else [where["and"]]):
            mask &= part_mask(sub, maps, size, ids_cache)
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
    for axis, span in rule.get("center", {}).items():
        a = {"x": 0, "up": 1, "depth": 2}[axis]
        spans = span if isinstance(span[0], (list, tuple)) else [span]  # [[0, 0.14], [0.86, 1]]: both wheels
        inside = np.zeros_like(ok)
        for lo, hi in spans:
            inside |= (centers[:, a] >= lo) & (centers[:, a] <= hi)
        ok &= inside
    ok[0] = False
    picked = [int(i) for i in np.nonzero(ok)[0] if i not in rule.get("except", [])]
    return picked + [int(i) for i in rule.get("plus", [])]


def shape_decal(spec: dict, out: Path) -> str:
    """RGBA image of a printed sign: "shape": "arrow" ("points": up/down/left/right). The
    fire alarm's lever carries a molded arrow under PULL DOWN that a text decal never had."""
    rgb = tuple(int(round(v * 255)) for v in hex_srgb(spec.get("color", "#f0f0f0")))
    if spec["shape"] != "arrow":
        raise SystemExit(f"decal shape {spec['shape']!r}: only \"arrow\" is known")
    w, h = 200, 560  # pointing up; shaft 34% of the width, head 36% of the length
    image = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shaft = 0.17 * w
    head = 0.36 * h
    ImageDraw.Draw(image).polygon(
        [(w / 2, 0), (w, head), (w / 2 + shaft, head), (w / 2 + shaft, h), (w / 2 - shaft, h),
         (w / 2 - shaft, head), (0, head)], fill=rgb + (255,))
    turn = {"up": 0, "left": 90, "down": 180, "right": 270}[spec.get("points", "up")]
    image = image.rotate(turn, expand=True, resample=Image.BICUBIC)
    name = out / f"decal_arrow_{spec.get('points', 'up')}.png"
    image.save(name)
    return str(name)


def cap_height_px(spec: dict) -> float:
    """Height of a capital letter in the text decal's image (before any resize to meters)."""
    font = ImageFont.truetype(find_font(spec.get("font", "bold")), 160)
    box = font.getbbox("H")
    return float(box[3] - box[1])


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


def substrate_class(part: dict) -> str | None:
    """Class of what lies under a part's paint ("substrate": {"material": "wood_varnished", ...})."""
    sub = part.get("substrate")
    if not sub:
        return None
    return sub.get("class") or MATERIAL_CLASS.get(sub["material"], "other")


def where_ops(where: dict) -> list:
    """Mask ops that keep a wear effect inside a band of the object: {"up": [0.55, 0.8]} (0-1 of
    the bounding box, also "x" and "depth"), soft over "fade" (default 0.04) and wobbly, so the
    grime of the LPG tank's shoulder sits where the reference has it instead of everywhere."""
    ops, fade = [], float(where.get("fade", 0.04))
    for axis, channel in (("x", "r"), ("up", "g"), ("depth", "b")):
        if axis not in where:
            continue
        lo, hi = where[axis]
        if lo > 0:
            ops.append({"op": "multiply", "source": {"source": "map:position", "channel": channel,
                                                     "levels": [lo - fade, lo + fade]}})
        if hi < 1:
            ops.append({"op": "multiply", "source": {"source": "map:position", "channel": channel,
                                                     "levels": [1 - hi - fade, 1 - hi + fade], "invert": True}})
            # invert runs before the levels: 1 below hi, 0 above
    if where.get("cavity"):
        ops.append({"op": "multiply", "source": {"source": "map:ambient_occlusion", "invert": True,
                                                 "levels": [0.2, 0.7]}})
    return ops


def island_edge_map(maps: Path, size: int, reach: int = 96) -> None:
    """island_edge.png: 1 on the border of each UV island, fading to 0 `reach` px inside (2048
    map). Dust along a screen's frame, grime where a panel meets its rim: "map:island_edge"."""
    out = maps / "island_edge.png"
    if out.is_file():
        return
    ids = island_ids(maps, size)
    border = np.zeros(ids.shape, bool)
    for axis in (0, 1):
        for step in (1, -1):
            border |= ids != np.roll(ids, step, axis)
    border &= ids > 0
    reach = max(4, reach * size // 2048)
    dist = np.full(ids.shape, reach, np.float32)
    front = border.copy()
    dist[front] = 0
    for k in range(1, reach):
        grown = front.copy()
        for axis in (0, 1):
            for step in (1, -1):
                grown |= np.roll(front, step, axis) & (np.roll(ids, step, axis) == ids)
        new = grown & ~front & (ids > 0)
        dist[new] = k
        front = grown
    value = np.where(ids > 0, 1.0 - dist / reach, 0.0).astype(np.float32)
    Image.fromarray((value * 255).astype(np.uint8)).save(out)


def fold_edge_map(maps: Path, size: int, band_m: float = 0.04) -> None:
    """fold_edge.png: 1 on and near a fold of the surface (where the world normal turns inside
    a UV island), fading out over about band_m. island_edge only knows island borders, and an
    island usually wraps round the edge of a board, so a door's front edge is no border at all;
    the curvature bake can saturate on small separate objects. Masks read it as map:fold_edge."""
    out = maps / "fold_edge.png"
    if out.is_file() or not (maps / "world_space_normals.png").is_file():
        return
    ids = island_ids(maps, size)
    n = read_image(maps / "world_space_normals.png", size)[..., :3] * 2 - 1
    turn = np.zeros(ids.shape, np.float32)
    for axis in (0, 1):
        a, b = np.roll(n, 1, axis), np.roll(n, -1, axis)
        same = (np.roll(ids, 1, axis) == ids) & (np.roll(ids, -1, axis) == ids) & (ids > 0)
        turn = np.maximum(turn, np.where(same, np.linalg.norm(a - b, axis=-1), 0))
    fold = (turn > 0.25).astype(np.float32)
    info = json.loads((maps / "mesh_info.json").read_text(encoding="utf-8")) if (maps / "mesh_info.json").is_file() else {}
    r = max(2, int(round(band_m / float(info.get("meters_per_px", 0.002)) * 2048 / size)))
    near = (box(fold, r) > 1e-3).astype(np.float32)  # within r texels of a fold
    band = np.clip(box(near, max(1, r // 2)), 0, 1) * (ids > 0)
    Image.fromarray((band * 255).astype(np.uint8)).save(out)


def grain_dir_map(maps: Path, size: int, part_ids: np.ndarray | None = None) -> None:
    """grain_dir.png: per texel, the direction of the wood grain (unit vector in the x, up, depth
    frame of position.png, stored as (v + 1) / 2). Each UV island of a wooden piece is a board
    or a panel, and its grain runs along its longest side: the principal axis of the island's
    3D texels. A near-square island (a door panel) takes the up axis on a standing face and
    the object's longest horizontal axis on a lying one. Masks read it with
    `"direction": "grain"` (grunges peel, fibers, scratches): paint peels along the grain,
    vertical on stiles, horizontal on rails."""
    out = maps / "grain_dir.png"
    if out.is_file():
        return
    ids = island_ids(maps, size)
    pos = read_image(maps / "position.png", size)[..., :3].astype(np.float64)
    info = json.loads((maps / "mesh_info.json").read_text(encoding="utf-8")) if (maps / "mesh_info.json").is_file() else {}
    extent = np.asarray(info.get("bbox_size_m", [1.0, 1.0, 1.0]), np.float64)
    meters = pos * extent
    wn = read_image(maps / "world_space_normals.png", size)[..., :3] * 2 - 1 \
        if (maps / "world_space_normals.png").is_file() else None
    flat_axis = np.array([1.0, 0, 0]) if extent[0] >= extent[2] else np.array([0, 0, 1.0])
    grain = np.zeros(ids.shape + (3,), np.float32)
    pu_all, pv_all = np.gradient(meters, axis=1), np.gradient(meters, axis=0)
    vv, uu = np.mgrid[0:size, 0:size]
    # One UV island can fold over several faces (a side panel and the top in one piece), each
    # its own board: split islands by the dominant axis of the world normal.
    seg = ids.astype(np.int64) * 8
    if wn is not None:
        ax = np.abs(wn).argmax(-1)
        sgn = np.take_along_axis(wn, ax[..., None], -1)[..., 0] > 0
        seg = np.where(ids > 0, seg + ax * 2 + sgn, 0)
    if part_ids is not None:  # and by part: a painted panel and a varnished board can share one
        seg = np.where(seg > 0, seg * 64 + part_ids, 0)
    for i in np.unique(seg):
        if i <= 0:
            continue
        sel = seg == i
        pts = meters[sel]
        if len(pts) < 64:
            continue
        # First choice: the island's long side in UV. Artists lay a board out along its grain,
        # and one island can wrap several faces (a drawer front with its edges), which blurs
        # the 3D principal axis; the UV layout does not.
        uvp = np.stack([uu[sel], vv[sel]], -1).astype(np.float64)
        wu, vu = np.linalg.eigh(np.cov((uvp - uvp.mean(0)).T))
        if wu[1] >= 4.0 * wu[0]:
            au, av = vu[:, 1]
            t3 = pu_all[sel] * au + pv_all[sel] * av
            t3 = t3[np.linalg.norm(t3, axis=-1) < 0.05]  # drop UV seams
            if len(t3) > 16:
                axis = t3.mean(0)
                if np.linalg.norm(axis) > 1e-9:
                    axis /= np.linalg.norm(axis)
                    grain[sel] = axis * np.sign(axis[np.argmax(np.abs(axis))])
                    continue
        cov = np.cov((pts - pts.mean(0)).T)
        w, v = np.linalg.eigh(cov)
        axis = v[:, 2]
        if w[2] < 2.25 * w[1]:  # no clear long side: a panel
            n = wn[sel].mean(0) if wn is not None else v[:, 0]
            n /= max(np.linalg.norm(n), 1e-9)
            axis = np.array([0, 1.0, 0]) if abs(n[1]) < 0.7 else flat_axis
            axis = axis - n * (n @ axis)
            axis /= max(np.linalg.norm(axis), 1e-9)
        grain[sel] = axis * np.sign(axis[np.argmax(np.abs(axis))])
    # Near a board's edge the grain runs along the edge: one UV island is often a whole door
    # (two stiles and two rails round a panel), and the rails' grain is horizontal. The island
    # edge field (island_edge.png) gives the direction to the nearest border in UV; its
    # tangent, carried to 3D through the position map's UV derivatives, is the local grain.
    edge_file = maps / "island_edge.png"
    if edge_file.is_file():
        edge = read_image(edge_file, size)
        edge = edge[..., 0] if edge.ndim == 3 else edge
        soft = box(box(edge, 6), 6)
        gy, gx = np.gradient(soft)
        tu, tv = -gy, gx
        pu = np.gradient(meters, axis=1)
        pv = np.gradient(meters, axis=0)
        same = (ids == np.roll(ids, 1, 1)) & (ids == np.roll(ids, -1, 1)) & (ids == np.roll(ids, 1, 0)) & (ids == np.roll(ids, -1, 0))
        t3 = pu * tu[..., None] + pv * tv[..., None]
        ln = np.linalg.norm(t3, axis=-1)
        ok = same & (ids > 0) & (ln > 1e-9) & (np.hypot(gx, gy) > 1e-4)
        t3 = t3 / np.maximum(ln, 1e-12)[..., None]
        t3 *= np.sign(np.take_along_axis(t3, np.abs(t3).argmax(-1)[..., None], -1))
        w = np.clip((edge - 0.55) / 0.25, 0.0, 1.0)[..., None] * ok[..., None]
        mixed = (1 - w) * grain + w * t3
        grain = (mixed / np.maximum(np.linalg.norm(mixed, axis=-1, keepdims=True), 1e-9)).astype(np.float32)
    Image.fromarray(((grain + 1) * 127.5).clip(0, 255).astype(np.uint8)).save(out)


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
    # island_edge.png first: a part can be "where": {"map": {"name": "island_edge", "above": ..}}
    # (leather wrapped round the edge of a board, rule 52)
    island_edge_map(maps, size)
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
    padded = pad_part_ids(ids, maps, size, cache)
    if padded:
        print(f"  UV padding: {100.0 * padded:.1f} % of the texels (gutter) take the part of the nearest island")
    pixels = np.zeros((size, size, 3), np.float32)
    pixels[..., 0] = ids / 255.0
    write_png16(maps / "material_id.png", pixels)
    (maps / "material_ids.json").write_text(json.dumps(
        {"encoding": "material_id.png red = id / 255", "source": f"vtd_prop.py build {args.brief}",
         "entries": entries}, indent=1), encoding="utf-8")
    for e in entries:
        print(f"  {e['id']:3d} {e['material']:<16} {e['class']:<8} {100.0 * (ids == e['id']).mean():5.1f} %")

    island_edge_map(maps, size)
    fold_edge_map(maps, size)
    if (maps / "position.png").is_file():
        grain_dir_map(maps, size, ids)

    # Base layers.
    grains = {m: e["grain"] for m, e in json.loads((LIBRARY / "microsurface.json").read_text(
        encoding="utf-8"))["materials"].items() if isinstance(e, dict) and "grain" in e}
    layers = []
    for part in parts:
        layer = {"name": part["name"], "only": part_only(part["name"]), "effect": "base"}
        if "fill" in part:
            layer["fill"] = {k: resolve(v, None) for k, v in part["fill"].items()}
        elif "textures" in part:
            # A scanned texture set (library/scans.json, e.g. "scan:rough_wood") as the part's
            # base: raw wood and cast iron read real from a scan, and the brief's wear stack still
            # goes on top. The scan keys (tile, uv_rotate, part_offset, part_variation, tint,
            # saturation, roughness_remap, detile, scan_res) pass through to layer_composite.
            layer.update({k: v for k, v in part.items() if k in SCAN_KEYS})
        else:
            params = dict(part.get("params", {}))
            if "color" in part:
                params["color"] = srgb(part["color"])
            if "roughness" in part:
                params["roughness"] = part["roughness"]
            if part.get("material") == "steel_painted" and float(part.get("roughness", 0)) >= 0.65:
                # Matte old paint is even: Poly Haven's rack paint has a 10-90 % roughness spread of
                # 0.06-0.09; the material's gloss and dull patches made it 0.27 (16/12).
                params.setdefault("gloss_patches", 0.08)
                params.setdefault("dull_patches", 0.08)
            layer.update(material=part.get("material", "plastic"), params=params)
        if "relief" in part:  # per part multiplier on the material's relief (0 = flat, like a smooth tyre)
            layer["_relief"] = float(part["relief"])
        # Grain: Poly Haven paint, plastic and metal carry 2-4x the fine color and roughness
        # variation of a clean procedural fill, and a fine relief (normal slope ~0.04 on flat
        # paint at 1 mm texels). Without it the surface reads as low-res and plastic-smooth.
        grain = grains.get(part.get("material", "plastic"))
        if "textures" in part and not str(part["textures"]).startswith("scan:") and "grain" not in part:
            # The object's own texture set (a folder painted in its UV space, like a Poly Haven
            # prop's clean maps under a dirt pass) already carries its fine detail; a procedural
            # grain on top read as a green stipple over the smooth rubber boots (training, rule 34).
            grain = None
        if grain and part.get("grain", 1.0):
            k = float(part.get("grain", 1.0)) * float(brief.get("grain", 1.0))
            finish = part.get("finish", brief.get("finish", "satin"))
            if not isinstance(finish, (int, float)) and finish not in FINISH:
                raise SystemExit(f"part {part['name']}: finish must be a number or one of {', '.join(FINISH)}")
            grain = dict(grain, height=grain["height"] * (float(finish) if isinstance(finish, (int, float)) else FINISH[finish]))
            seed = 40 + len(layers)
            k_grain = {key: round(v * k, 4) for key, v in grain.items()}
            # Measured per band on the Poly Haven references (median per-texel change x100):
            # roughness and normal carry their fine detail at 1 texel (crisp: 0.7-1.3 and 3-4 on
            # paint), color hardly any (0.1-0.3) and its variation sits at 1-2 cm and larger.
            # A blurred speckle moved relief to 2-8 texels (orange peel, "low res"); a per-texel
            # speckle in color reads as salt-and-pepper noise. So: color from a soft mottle,
            # roughness and height from per-texel grain (texel_grain).
            layer["detail"] = [
                {"source": "grunge", "name": "mottle", "scale": float(part.get("mottle_scale", 0.25)), "grain": 0.8, "seed": seed + 1,
                 "color": round(k_grain.get("color", 0) * float(part.get("mottle", 1.0)), 4)},
                {"source": "grunge", "name": "texel_grain", "seed": seed,
                 "roughness": k_grain.get("roughness", 0)},
                {"source": "grunge", "name": "texel_grain", "seed": seed + 2,
                 "height": k_grain.get("height", 0)}]
        layers.append(layer)

    # Stitches: thread along the seams (rule 52). Part of the object, under the wear: a crisp
    # raised thread over a faint pulled groove in the hide on each side.
    for k, spec in enumerate(brief.get("stitches", [])):
        img = stitch_mask(spec, maps, size, cache)
        path = maps / f"stitch_{k}.png"
        Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(path)
        print(f"  stitches {k}: {100.0 * (img > 0.5).mean():.2f} % of the texels")
        layers.append({"name": f"stitch_groove {k}", "fill": {"height": 0.46}, "opacity": 0.6, "crisp": 0, "soften": False,
                       "mask": {"source": str(path), "blur": 2, "levels": [0.0, 0.35]}})
        layers.append({"name": f"stitches {k}", "edge": "crisp", "soften": False, "crisp": 0,
                       "fill": {"basecolor": srgb(spec.get("color", "#cfc8bb")), "roughness": float(spec.get("roughness", 0.55)),
                                "metallic": 0.0, "height": 0.56},
                       "opacity": float(spec.get("opacity", 1.0)), "mask": {"source": str(path)}})

    decal_dir = out.parent / "decals"
    protect = []
    for d in brief.get("decals", []):
        decal_dir.mkdir(exist_ok=True)
        spec = {k: v for k, v in d.items()
                if k not in ("text", "color", "font", "stencil", "align", "opacity", "under_wear",
                             "shape", "points", "cap_m", "text_m")}
        spec["image"] = d.get("image") or (shape_decal(d, decal_dir) if "shape" in d else text_decal(d, decal_dir))
        if "text_m" in d:
            # Width and letter height of the printed words measured on the reference: fits the
            # glyphs exactly, narrower or wider than the font (the alarm's lettering is condensed
            # well past DejaVu's condensed face).
            image = Image.open(spec["image"])
            ys, xs = np.nonzero(np.asarray(image)[..., 3] > 127)
            glyph_w, glyph_h = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
            if "text" in d:
                glyph_h = cap_height_px(d)
            spec["size_m"] = [round(image.size[0] * float(d["text_m"][0]) / glyph_w, 5),
                              round(image.size[1] * float(d["text_m"][1]) / glyph_h, 5)]
        elif "cap_m" in d and "text" in d:
            # Letter height measured on the reference (e.g. 10 mm): the width follows from the font,
            # so the words land at the reference's size instead of a guessed overall width.
            spec["size_m"] = round(Image.open(spec["image"]).size[0] * float(d["cap_m"]) / cap_height_px(d), 5)
        spec.setdefault("roughness", d.get("roughness", 0.45))
        layers.append({"name": "decal " + (d.get("text") or d.get("shape") or Path(spec["image"]).stem)[:20], "decal": spec,
                       "opacity": d.get("opacity", 0.95)})
        if not d.get("under_wear", True):
            protect.append({"op": "subtract", "source": {"source": "decal", **spec}})

    # Wear: what the reference shows, effect by effect. The condition only gives the starting
    # stack; the brief's "wear" turns each effect off (0), scales it, moves it ("where") or keeps
    # it off some parts ("off"), and a part's own "wear" can do the same for that part. An
    # effect the reference does not show must be 0: the TV had chips and rust it never had.
    lib = json.loads((LIBRARY / "conditions.json").read_text(encoding="utf-8"))
    condition = lib["aliases"].get(brief.get("condition", "used"), brief.get("condition", "used"))
    skip, tweak = set(brief.get("skip", [])), brief.get("tweak", {})
    wear = brief.get("wear", {})
    unknown = set(wear) - {t["name"] for t in lib["conditions"][condition]}
    if unknown:
        raise SystemExit(f"\"wear\" names {', '.join(sorted(unknown))}, not in condition {condition}: "
                         f"{', '.join(t['name'] for t in lib['conditions'][condition])}")
    levels = {}
    classes = {part_class(p) for p in parts}
    for template in lib["conditions"][condition]:
        if template["name"] in skip:
            continue
        spec = wear.get(template["name"], 1.0)
        spec = {"amount": spec} if isinstance(spec, (int, float)) else dict(spec)
        amount = float(spec.get("amount", 1.0))
        if amount <= 0:
            continue
        layer = json.loads(json.dumps(template))
        layer.update(tweak.get(layer["name"], {}))
        allowed = layer.pop("classes", None)
        off = set(spec.get("off", []))
        on = spec.get("on")
        targets = [p for p in parts if (allowed is None or part_class(p) in allowed)
                   and p["name"] not in off and (on is None or p["name"] in on)
                   and float(p.get("wear", {}).get(layer["name"], 1.0)) > 0]
        # Paint over wood (or plastic, plaster...): a part's "substrate" names what is under its
        # paint. Chips then open onto that material and no rust forms. The condition stack
        # assumed steel under every paint: the painted stool peeled to bare steel with rust
        # edges (17/12).
        if layer.get("effect") == "rust" or layer.get("material") == "iron_rusted":
            targets = [p for p in targets if substrate_class(p) in (None, "metal")]
        groups = [(layer, targets)]
        if layer.get("effect") == "chips" and "material" in layer:
            under = {}
            for p in targets:
                if substrate_class(p) not in (None, "metal"):
                    under.setdefault(json.dumps(p["substrate"], sort_keys=True), []).append(p)
            if under:
                groups = [(layer, [p for p in targets if substrate_class(p) in (None, "metal")])]
                for key, group in under.items():
                    sub = json.loads(key)
                    copy = json.loads(json.dumps(layer))
                    copy["name"] = f"{layer['name']} {'+'.join(q['name'] for q in group)}"
                    copy["material"] = sub["material"]
                    copy["params"] = {k: v for k, v in sub.items() if k not in ("material", "class")}
                    copy.pop("halo", None)  # a rust and primer halo belongs to steel
                    groups.append((copy, group))
        for layer, targets in groups:
            if not targets:
                continue
            restricted = allowed is not None or off or on is not None or len(targets) < len(parts)
            effect = layer.get("effect", "")
            if effect in ("chips", "rust"):
                # Hard-edged effects: fewer, smaller patches (story intensity), never translucent.
                levels[effect] = round(0.5 * min(amount, 2.0), 3)  # 1 = as drawn, 2 = heavy
            else:
                layer["opacity"] = round(float(layer.get("opacity", 1.0)) * amount, 4)
            if "color" in spec:
                if "fill" in layer:
                    layer.setdefault("fill", {})["basecolor"] = spec["color"]
                else:
                    layer.setdefault("params", {})["color"] = spec["color"]
            if "where" in spec:
                layer["mask_ops"] = layer.get("mask_ops", []) + where_ops(spec["where"])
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
                    copy["only"] = part_only(p["name"])
                    color = p.get("color") or p.get("fill", {}).get("basecolor")
                    copy["fill"] = {k: resolve(v, color) for k, v in fill.items()}
                    if "textures" in p and effect == "fade":
                        # A scanned base has its own colors: sun bleaching greys and lightens them.
                        # A fill of the part's nominal color washed the crate's grey boards tan.
                        copy.pop("fill")
                        copy["adjust"] = {"saturation": -0.5, "brightness": 0.06}
                    layers.append(copy)
            else:
                if restricted:
                    layer["only"] = part_only([p["name"] for p in targets])
                layer["fill"] = {k: resolve(v, None) for k, v in fill.items()} if fill else layer.get("fill")
                if layer["fill"] is None:
                    layer.pop("fill")
                layers.append(layer)

    # Imperfections: marks that live mostly in roughness (fingerprints, smudges, dust along a
    # screen's edges, fine hairline scratches, water spots), per part, from
    # library/imperfections.json. Glass, glossy plastic and polished metal show them first.
    imperfections = json.loads((LIBRARY / "imperfections.json").read_text(encoding="utf-8"))["kinds"]
    for p in parts:
        wanted = p.get("imperfections", {})
        if isinstance(wanted, list):
            wanted = {name: 1.0 for name in wanted}
        for name, amount in wanted.items():
            if name not in imperfections:
                raise SystemExit(f"part {p['name']}: unknown imperfection {name!r}: {', '.join(imperfections)}")
            layer = json.loads(json.dumps(imperfections[name]["layer"]))
            layer.update(name=f"{name} {p['name']}", only=part_only(p["name"]),
                         opacity=round(float(layer.get("opacity", 1.0)) * float(amount), 4))
            layers.append(layer)
    # Rest zones ("eye rest"): calm areas where the fine detail of everything above fades to
    # the local average, so detail gathers at edges, cavities and contact zones instead of the
    # same noise everywhere (Vini, 16/12; on all six Poly Haven props the originals' detail
    # density varies two to four times more across a part than VTD's did). "rest": false
    # turns it off; a dict sets share, amount, size_m.
    rest = brief.get("rest", {})
    if rest is not False:
        layers.append({"name": "rest", "rest": {"share": 0.35, **(rest if isinstance(rest, dict) else {})}})
    if brief.get("occlusion"):
        # Deep recesses (inner walls, the inside of a box) read darker in most texture sets.
        # It is shading, not a stain: no crisp grain on its edge, which turned the fire alarm's
        # recess around the lever into dark red blotches (round 4). The AO bake's own noise is
        # the fine variation; bake it with --samples 64 or more so it is not speckle. The AO is
        # already a smooth field, so the dirt softening (rule 37) stays off.
        # Blended with "darken": recess shading never lightens a part. A plain fill of #2b2724
        # turned the gaming console's black plastic (#161616) lighter and warmer in every recess
        # (dE 2.2 on the black parts, 19/12). On parts lighter than #2b2724 nothing changes.
        layers.append({"name": "occlusion", "effect": "dirt", "shading": True, "crisp": 0, "soften": False, "fill": {"basecolor": srgb("#2b2724")},
                       "blend": {"basecolor": "darken"},
                       "opacity": float(brief["occlusion"]),
                       "mask": {"source": "map:ambient_occlusion", "invert": True, "levels": [0.35, 0.8]}})
    interior = brief.get("interior")
    if interior:
        # Inside faces age apart from the outside (rule 49). On Poly Haven's brass pot the outside,
        # which gets polished and handled, is a light pink-beige (L* 65-77), while the inside walls,
        # the inside floor and the lid's underside, which nobody polishes and the heat tarnishes, are
        # one even darker brown (L* 46-61); inside each face the tone varies only +-6 L*. VTD drew
        # the same random tarnish clouds on every face. The far occlusion (bake --ao-far, about the
        # object's size) is 0 on those faces and 1 outside, so it finds them on any closed vessel,
        # box or case. A dict sets "color" (sRGB hex), "amount" (opacity, default 0.85), "levels"
        # and "only" (part names; default every part of class metal).
        if not (maps / "ambient_occlusion_far.png").is_file():
            raise SystemExit("\"interior\" needs ambient_occlusion_far.png: bake with --ao-far <object size in m>")
        spec = interior if isinstance(interior, dict) else {}
        only = spec.get("only") or [p["name"] for p in parts if part_class(p) in ("metal", "chrome", "ceramic")]
        layers.append({"name": "interior", "effect": "stains", "crisp": 0,
                       "only": part_only(only),
                       "fill": {"basecolor": srgb(spec.get("color", "#a57652")),
                                "roughness": float(spec.get("roughness", 0.24))},
                       "opacity": float(spec.get("amount", 0.85)),
                       "mask": {"source": "map:ambient_occlusion_far", "invert": True,
                                "levels": spec.get("levels", [0.15, 0.6])}})
        # The inside is darkest low down, where heat, food and standing water act longest: on the
        # brass pot the inside darkens by 8 L* in the lowest fifth and not at all near the rim.
        if float(spec.get("floor", 0.6)) > 0:
            layers.append({"name": "interior_floor", "effect": "stains", "crisp": 0,
                           "only": part_only(only),
                           "fill": {"basecolor": srgb(spec.get("floor_color", "#7c5238"))},
                           "opacity": float(spec.get("floor", 0.6)),
                           "mask": {"source": {"source": "map:ambient_occlusion_far", "invert": True,
                                               "levels": spec.get("levels", [0.15, 0.6])},
                                    "ops": [{"op": "multiply", "source": "map:position", "channel": "g",
                                             "invert": True, "levels": [0.35, 0.95]}]}})
    underside = brief.get("underside")
    if underside:
        # Faces turned to the ground under an overhang age dark (rule 50). On Poly Haven's
        # ceramic_pot the underside of the lid's flange is L* 11-18 against 38-42 on the neck right
        # below it, though the bake sees it as open (AO 0.92): no light, no cloth and no hand reaches
        # it, and grime, soot and the scan's own shadow stay. The baked occlusion cannot find it; the
        # world normal can. Darken-only shading like the occlusion layer. A dict sets "color" (sRGB
        # hex), "amount" (opacity, default 0.8), "levels" (on 1 - up-facing, default [0.62, 0.8]),
        # "shelter" (levels on 1 - the far occlusion, blurred, default [0.08, 0.22]: the handles' undersides,
        # open to the room, stay pale as in the original) and "only" (part names; default every part).
        spec = underside if isinstance(underside, dict) else {}
        layer = {"name": "underside", "effect": "dirt", "shading": True, "crisp": 0, "soften": False,
                 "fill": {"basecolor": srgb(spec.get("color", "#211911"))},
                 "blend": {"basecolor": "darken"},
                 "opacity": float(spec.get("amount", 0.8)),
                 "mask": {"source": "map:world_space_normals", "channel": "g", "invert": True, "blur": 8,
                          "levels": spec.get("levels", [0.62, 0.8])}}
        if (maps / "ambient_occlusion_far.png").is_file():
            # only where something shelters the face (the flange over the neck), not the open
            # undersides of handles or the foot standing on the table (both stay their own color)
            # blurred: a far-occlusion bake is grainy, and tight levels on it turned the grain into
            # one-texel steps under the flange (check 25, 1.3 % of the neck's island)
            layer["mask_ops"] = [{"op": "multiply", "source": "map:ambient_occlusion_far", "invert": True, "blur": 8,
                                  "levels": spec.get("shelter", [0.08, 0.22])}]
        if spec.get("only"):
            layer["only"] = part_only(spec["only"])
        layers.append(layer)
    for extra in brief.get("layers", []):  # raw recipe layers; hex colors in a fill read as sRGB
        extra = json.loads(json.dumps(extra))
        if "fill" in extra:
            extra["fill"] = {k: resolve(v, None) for k, v in extra["fill"].items()}
        color = (extra.get("params") or {}).get("color")
        if isinstance(color, str) and color.startswith("#"):
            # library materials take "color" as sRGB 0-1 (steel_bare's F0 0.77), not linear:
            # a linear value made the drum's bare hoops read as dark iron (16/12)
            extra["params"]["color"] = [round(int(color[i:i + 2], 16) / 255.0, 4) for i in (1, 3, 5)]
        layers.append(extra)

    recipe = {"size": size, "maps": str(maps), "physical_scale": True,
              "wear": {"default": "medium", **levels}, "crisp": float(brief.get("crisp", 0.6)),
              "story": brief.get("object", ""), "layers": layers}
    if (maps / "ambient_occlusion.png").is_file():
        recipe["ambient_occlusion"] = str(maps / "ambient_occlusion.png")
    for key in ("base_normal", "material_rules"):
        if key in brief:
            recipe[key] = brief[key]
    # Bevels: bake_mesh_maps --bevel-radius rounds every hard edge of the low-poly (raised
    # letters, panel and lever edges), the part of a Poly Haven normal map that comes from its
    # high-poly. Without it a molded part reads as cut from cardboard (fire alarm, round 4).
    if "base_normal" not in recipe and brief.get("bevel", True) and (maps / "bevel_normal.png").is_file():
        recipe["base_normal"] = str((maps / "bevel_normal.png").resolve())
    # Relief: library values times the brief's "relief". Not scaled by texel size: the toolbox
    # (0.54 mm texels) wanted half, the fire alarm (0.13 mm) wanted more; it follows the
    # asset's author, so tune it against compare's bump column when there is a reference.
    relief = float(brief.get("relief", 1.0))
    mm = texel_mm(maps, size)
    micro = json.loads((LIBRARY / "microsurface.json").read_text(encoding="utf-8"))
    mats = {p.get("material") for p in parts if p.get("material")} | {"steel_bare", "iron_rusted"}
    recipe["microsurface"] = {"materials": {m: round(micro["materials"][m]["relief"] * relief, 3)
                                            for m in mats if m in micro.get("materials", {})}}
    for layer in recipe["layers"]:
        if "_relief" in layer:  # part "relief" scales the table value the part would get anyway
            k = layer.pop("_relief")
            base = recipe["microsurface"]["materials"].get(layer.get("material"), relief)
            layer["normal_strength"] = round(base * k, 3)
    if brief.get("effect_relief"):
        # Relief of a wear effect where the reference shows it (the ammo can's rust is pitted
        # scale you could feel: "effect_relief": {"rust": 1.2}). Not scaled by "relief".
        recipe["microsurface"]["effects"] = {k: float(v) for k, v in brief["effect_relief"].items()}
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
    p.add_argument("--metal", action="store_true", help="also estimate a bare metal's base color (F0): the dominant clusters of a metal are reflections of the room")
    p.add_argument("--sheen", type=float, default=0.03, help="linear sheen a non-metal adds on top of its albedo in the photo (rule 52); dark clusters print the albedo without it")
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
