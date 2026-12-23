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
      What library/object_types.json suggests for an object with no reference: type, parts, materials,
      colors and condition, from a sentence in English or Portuguese ("used green steel jerrycan",
      "geladeira velha").

  python tools/vtd_prop.py build <brief.json> <maps dir> --out <recipe.json>
      Writes material_id.png + material_ids.json (the parts) into the maps folder and a
      recipe for layer_composite.py: one base layer per part, its exposure and the wear of the
      brief's condition (library/conditions.json) and text decals. Every misspelt or unusable key is
      named in one line, with the nearest valid one.

A brief can be one sentence: {"object": "used green steel jerrycan"}. The whole object is then one part.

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
(library/conditions.json); it follows the material unless "class" says otherwise. On a scan "color"
and "roughness" shift its average; "metallic" works on any part, and a fill of class metal is metallic 1.

Look: "look": 2 is the default since December 2026: grain at every size (library/spectra.json), wear by share of the
surface, color and gloss that follow the form. "look": 1 gives the recipe older briefs always gave.
Condition: clean, light, used, worn, heavy, or a usual word for one ("new", "old", "rusty", "usado", "velho").
Seed: "seed" is a number of its own for each "object" by default, so no two props share their stains; 0 keeps the
library's own seeds. A part can have a "seed" too.
Exposure: "exposure": 1 (default; 0 off; also per part, and per term {"shelter": 1, "touch": 0.5, "ground": 0, "face": 1}):
sheltered places darker and rougher, faces that look up and rounded places smoother, the foot duller, each side
a little apart in tone. Use {"ground": 0} for what hangs on a wall. "occlusion" and "interior" are taken into account.

Where: {"islands": [..]} or {"islands": {"max_share", "center": {"x": [lo, hi] or a list of
ranges, "up", "depth"}, "except": [..]}}, {"position": ...}, {"mask": file}, {"map":
{"name": "part_kind", "channel": "g"}} (a baked attribute above 0.5), {"band": {"axis": "x" | "up" |
"depth" | [x, up, depth], "at": 0.5 or "at_m", "width_m": 0.05, "along": {"axis": "up", "min": 0.8,
"max": 1.0}}} (a strip across the object: packing tape, a strap, a torn seam; a list for several),
and "and": [where, ...] to intersect (the TV's speaker grille is island 6 inside a box).
Images and texture folders a brief names are looked for beside the recipe, then beside the brief, then in the current folder.

Wear (copy it from the reference, effect by effect; the condition is only the start):
  "wear": {"chips": 0.6, "rust_spots": 0, "fine_scratches": {"amount": 0.6, "off": ["screen"]},
           "grime": {"amount": 0.8, "where": {"up": [0.3, 0.85], "cavity": true}, "color": "#3a3a2e"}}
  The numbers multiply what the condition draws: 0 drops an effect, 2 doubles it (chips, rust, edge wear, scratches: the share of the
  surface; the rest: the strength), and an effect the condition lacks starts from that of a used object. "on"/"off" name parts,
  a part's own "wear": {"grime": 0.3} multiplies on top. Effects: dents, creases, wrinkles, folds, tarnish, fade, handling, edge_wear, chips,
  rust_edges, rust_spots, scratches, stains, drips, rim_dirt, grime, ground_dirt, dust. Only steel and iron rust. "effect_relief": {"rust": 1.4} gives an effect
  more microsurface (pitted rust). "crisp" (default 0.6) breaks soft transitions with crisp
  noise so nothing reads blurred.
Imperfections (roughness-only marks, library/imperfections.json), per part:
  "imperfections": {"edge_dust": 1, "smudges": 0.6, "fingerprints": 0.5, "specks": 0.8}
Finish: "smooth" | "satin" | "textured" | "rough" or a number (scales the grain's height).
Extra "layers": raw recipe layers appended last (e.g. grime placed from the reference).
Sheltered faces: "interior" (inside a vessel, box, lid or handle loop: far occlusion; metal,
chrome and ceramic parts by default; true ages the part's own color, "color" says what it becomes) and "underside" (faces turned down under an overhang, like a
lid's flange: world normal times the far occlusion, darken only), each {"color", "amount", "only"}.
"""
from __future__ import annotations

import argparse
import colorsys
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_brief  # noqa: E402
import vtd_look1  # noqa: E402
import vtd_recipe  # noqa: E402
import vtd_wear  # noqa: E402
from vtd_brief import FINISH, LIBRARY, MATERIAL_CLASS, SCAN_KEYS, part_class, part_only, resolve, shade, srgb  # noqa: E402, F401
from vtd_reference import box, gray, hex_srgb, island_ids, read_image, srgb_to_lab, srgb_to_linear, to_hex, write_png16  # noqa: E402

FONTS = {"bold": "DejaVuSans-Bold.ttf", "condensed": "DejaVuSans-Bold.ttf", "stencil": "DejaVuSans-Bold.ttf",
         "regular": "DejaVuSans.ttf", "serif": "DejaVuSerif-Bold.ttf", "mono": "DejaVuSansMono-Bold.ttf"}
FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/TTF"),
             Path("/Library/Fonts"), Path("C:/Windows/Fonts")]
DOOR_M = 0.3  # a standing board wider than this is a door or a panel with a frame round it
IMAGES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp", ".tga")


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
    found = vtd_brief.describe(args.description)
    if not found:
        types = vtd_brief.library("object_types")["types"]
        print("no match; say what it is and what it is made of. Known: " + ", ".join(types))
        return
    print(json.dumps(found, indent=1, ensure_ascii=False))


# ---------------------------------------------------------------- parts, straps, stitches, decals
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
    import vtd_morph as ndi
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
            mask |= gray(read_image(Path(value), size)) > 0.5
        elif key == "map":  # a baked attribute: {"map": "part_kind", "channel": "g"} (crate brackets)
            spec = {"name": value} if isinstance(value, str) else value
            data = read_image(maps / f"{spec['name']}.png", size)
            data = data if data.ndim == 2 else data[..., "rgb".index(spec.get("channel", "r"))]
            mask |= data > float(spec.get("above", 0.5))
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
    return save_decal(image, f"arrow_{spec.get('points', 'up')}", out)


def save_decal(image: Image.Image, words: str, out: Path) -> str:
    """Writes a drawn decal under a name of its words and its picture: one word in two colors is two files."""
    words = "".join(c if c.isalnum() else "_" for c in words.lower())[:40]
    name = out / f"decal_{words}_{hashlib.sha1(repr(image.size).encode() + image.tobytes()).hexdigest()[:6]}.png"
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
    return save_decal(image, spec["text"], out)


def find_font(kind: str) -> str:
    for folder in FONT_DIRS:
        if (folder / FONTS.get(kind, kind)).is_file():
            return str(folder / FONTS.get(kind, kind))
    raise SystemExit(f"font {kind!r} not found; install DejaVu fonts or pass a .ttf path")


def texel_mm(maps: Path, size: int) -> float | None:
    info = maps / "mesh_info.json"
    if not info.is_file():
        return None
    data = json.loads(info.read_text(encoding="utf-8"))
    if "meters_per_px" not in data:
        return None
    return float(data["meters_per_px"]) * 1000.0 * data.get("bake_size", size) / size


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


def grain_dir_map(maps: Path, size: int, part_ids: np.ndarray) -> None:
    """grain_dir.png: per texel, the direction of the wood grain (unit vector in the x, up, depth
    frame of position.png, stored as (v + 1) / 2). Each UV island of a wooden piece is a board
    or a panel, and its grain runs along its longest side: the principal axis of the island's
    3D texels. A near-square island (a door panel) takes the up axis on a standing face and
    the object's longest horizontal axis on a lying one. Masks read it with
    `"direction": "grain"` (grunges peel, fibers, scratches): paint peels along the grain,
    vertical on stiles, horizontal on rails. The parts of the brief split it, so every build draws it anew."""
    ids = island_ids(maps, size)
    pos = read_image(maps / "position.png", size)[..., :3].astype(np.float64)
    info = json.loads((maps / "mesh_info.json").read_text(encoding="utf-8")) if (maps / "mesh_info.json").is_file() else {}
    extent = np.asarray(info.get("bbox_size_m", [1.0, 1.0, 1.0]), np.float64)
    meters = pos * extent
    wn = read_image(maps / "world_space_normals.png", size)[..., :3] * 2 - 1 \
        if (maps / "world_space_normals.png").is_file() else None
    flat_axis = np.array([1.0, 0, 0]) if extent[0] >= extent[2] else np.array([0, 0, 1.0])
    grain, door = np.zeros(ids.shape + (3,), np.float32), np.zeros(ids.shape, bool)
    pu, pv = np.gradient(meters, axis=1), np.gradient(meters, axis=0)
    vv, uu = np.mgrid[0:size, 0:size]
    # One UV island can fold over several faces (a side panel and the top in one piece), each
    # its own board: split islands by the dominant axis of the world normal.
    seg = ids.astype(np.int64) * 8
    if wn is not None:
        ax = np.abs(wn).argmax(-1)
        sgn = np.take_along_axis(wn, ax[..., None], -1)[..., 0] > 0
        seg = np.where(ids > 0, seg + ax * 2 + sgn, 0)
    seg = np.where(seg > 0, seg * 64 + part_ids, 0)  # and by part: a painted panel and a varnished board can share one
    # The texels of every piece in one sort: a mask of the whole map per piece took 108 s on the gaming console (6400 islands).
    flat = seg.ravel()
    order = np.argsort(flat, kind="stable")
    pieces = np.split(order, np.flatnonzero(np.diff(flat[order])) + 1)
    for piece in pieces:
        if flat[piece[0]] <= 0 or len(piece) < 64:
            continue
        sel = np.unravel_index(piece, seg.shape)
        pts = meters[sel]
        w, v = np.linalg.eigh(np.cov((pts - pts.mean(0)).T))
        n = wn[sel].mean(0) if wn is not None else v[:, 0]
        n /= max(np.linalg.norm(n), 1e-9)
        thick, short, _ = np.sqrt(12.0 * np.maximum(w, 0.0))  # the sides of a board with this spread
        door[sel] = abs(n[1]) < 0.7 and short > DOOR_M and thick < 0.08 * short
        # First choice: the island's long side in UV. Artists lay a board out along its grain,
        # and one island can wrap several faces (a drawer front with its edges), which blurs
        # the 3D principal axis; the UV layout does not.
        uvp = np.stack([uu[sel], vv[sel]], -1).astype(np.float64)
        wu, vu = np.linalg.eigh(np.cov((uvp - uvp.mean(0)).T))
        if wu[1] >= 4.0 * wu[0]:
            au, av = vu[:, 1]
            t3 = pu[sel] * au + pv[sel] * av
            t3 = t3[np.linalg.norm(t3, axis=-1) < 0.05]  # drop UV seams
            if len(t3) > 16:
                axis = t3.mean(0)
                if np.linalg.norm(axis) > 1e-9:
                    axis /= np.linalg.norm(axis)
                    grain[sel] = axis * np.sign(axis[np.argmax(np.abs(axis))])
                    continue
        axis = v[:, 2]
        if w[2] < 2.25 * w[1]:  # no clear long side: a panel
            axis = np.array([0, 1.0, 0]) if abs(n[1]) < 0.7 else flat_axis
            axis = axis - n * (n @ axis)
            axis /= max(np.linalg.norm(axis), 1e-9)
        grain[sel] = axis * np.sign(axis[np.argmax(np.abs(axis))])
    # Near a door's edge the grain runs along the edge: one UV island is often a whole door
    # (two stiles and two rails round a panel), and the rails' grain is horizontal. A single board
    # keeps its grain to its end: turned there, it drew a chevron. The island edge field
    # (island_edge.png) gives the direction to the nearest border in UV; its tangent, carried to
    # 3D through the position map's UV derivatives, is the local grain.
    if door.any():
        edge = gray(read_image(maps / "island_edge.png", size))
        soft = box(box(edge, 6), 6)
        gy, gx = np.gradient(soft)
        same = (ids == np.roll(ids, 1, 1)) & (ids == np.roll(ids, -1, 1)) & (ids == np.roll(ids, 1, 0)) & (ids == np.roll(ids, -1, 0))
        t3 = pv * gx[..., None] - pu * gy[..., None]
        ln = np.linalg.norm(t3, axis=-1)
        ok = same & door & (ln > 1e-9) & (np.hypot(gx, gy) > 1e-4)
        t3 = t3 / np.maximum(ln, 1e-12)[..., None]
        t3 *= np.sign(np.take_along_axis(t3, np.abs(t3).argmax(-1)[..., None], -1))
        w = np.clip((edge - 0.55) / 0.25, 0.0, 1.0)[..., None] * ok[..., None]
        mixed = (1 - w) * grain + w * t3
        grain = (mixed / np.maximum(np.linalg.norm(mixed, axis=-1, keepdims=True), 1e-9)).astype(np.float32)
    Image.fromarray(((grain + 1) * 127.5).clip(0, 255).astype(np.uint8)).save(maps / "grain_dir.png")


# ---------------------------------------------------------------- the pieces of a recipe
def read_brief(path: str) -> dict:
    """The brief, completed from its "object" when it names no parts, with one line for everything in it that is wrong."""
    brief = vtd_recipe.load(Path(path))
    if not isinstance(brief, dict):
        raise SystemExit(f"{path}: a brief is a JSON object")
    brief, filled = vtd_brief.complete(brief)
    for line in filled:
        print(f"  {line}")
    errors, warnings = vtd_brief.check(brief)
    for line in warnings:
        print(f"WARNING {line}", file=sys.stderr)
    if errors:
        raise SystemExit("\n".join(f"ERROR {line}" for line in errors))
    return brief


def find_files(brief: dict, folders: list) -> dict:
    """The brief with every image and texture folder it names found: beside the recipe first (where layer_composite.py
    looks), then beside the brief, then in the current folder. What is not beside the recipe gets its full path, and so
    does the "mask" of a "where", which only this build reads."""
    lost = []

    def found(name: str, always: bool) -> str:
        for folder in folders:
            if (folder / name).exists():
                return str((folder / name).resolve()) if always or folder != folders[0] else name
        if always:
            lost.append(name)
        return name  # vtd_recipe.py names the others

    def walk(data, key: str = "", where: bool = False):
        if isinstance(data, dict):
            return {k: walk(v, k, where or k in ("where", "and")) for k, v in data.items()}
        if isinstance(data, list):
            return [walk(v, key, where) for v in data]
        if not isinstance(data, str) or data.startswith(("scan:", "map:", "layer:", "stack:")):
            return data
        image = where and key == "mask" or key in ("mask", "source", "image", "base_normal", "file") and Path(data).suffix.lower() in IMAGES
        return found(data, where) if image or key == "textures" else data
    brief = walk(brief)
    if lost:
        raise SystemExit("\n".join(f"ERROR no file {name}: looked in {', '.join(map(str, dict.fromkeys(folders)))}" for name in lost))
    return brief


def missing_islands(where, ids: np.ndarray) -> list:
    """Island numbers a "where" names that the mesh does not have."""
    if isinstance(where, list):
        return [i for w in where for i in missing_islands(w, ids)]
    if not isinstance(where, dict):
        return []
    named = where.get("islands")
    out = [int(i) for i in named if not (ids == int(i)).any()] if isinstance(named, list) else []
    return out + missing_islands(where.get("and"), ids)


def paint_parts(brief: dict, maps: Path, size: int, source: str, class_of) -> dict:
    """material_id.png and material_ids.json from the parts (later parts win), with the baked ids backed up once.
    Returns the cache of island ids for the masks that need them."""
    parts = brief["parts"]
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
        color, cls = vtd_wear.color_of(part), class_of(part)
        fill = part.get("fill") or {}
        entries.append({"id": i + 1, "object": "brief", "slot": 0, "material": part["name"],
                        "class": cls, "color": [round(float(v), 4) for v in srgb_to_linear(hex_srgb(color))],
                        "metallic": float(part.get("metallic", fill.get("metallic", 1.0 if cls in ("metal", "chrome") else 0.0))),
                        "roughness": vtd_wear.roughness_of(part), "alpha": 1.0, "transmission": 0.0,
                        "swatch": color})
        if "ids" in cache:
            lost = missing_islands(part.get("where"), cache["ids"])
            if lost:
                print(f"WARNING part \"{part['name']}\": the mesh has no island {', '.join(map(str, lost[:12]))}{'...' if len(lost) > 12 else ''} "
                      f"(they go from 1 to {int(cache['ids'].max())}; vtd_prop.py islands shows them)", file=sys.stderr)
    padded = pad_part_ids(ids, maps, size, cache)
    if padded:
        print(f"  UV padding: {100.0 * padded:.1f} % of the texels (gutter) take the part of the nearest island")
    pixels = np.zeros((size, size, 3), np.float32)
    pixels[..., 0] = ids / 255.0
    write_png16(maps / "material_id.png", pixels)
    (maps / "material_ids.json").write_text(json.dumps(
        {"encoding": "material_id.png red = id / 255", "source": f"vtd_prop.py build {source}",
         "entries": entries}, indent=1), encoding="utf-8")
    for e in entries:
        share = 100.0 * (ids == e["id"]).mean()
        print(f"  {e['id']:3d} {e['material']:<16} {e['class']:<8} {share:5.1f} %")
        if share == 0.0:
            print(f"WARNING part \"{e['material']}\" covers nothing: its \"where\" finds no texel, or later parts took them all", file=sys.stderr)
    fold_edge_map(maps, size)
    if (maps / "position.png").is_file():
        grain_dir_map(maps, size, ids)
    return cache


def match_scan(part: dict, layer: dict, base: Path) -> None:
    """"color" and "roughness" on a scanned part: a tint and a shift that bring the scan's average to them. They were ignored."""
    want_color, want_rough = "color" in part and "tint" not in part, "roughness" in part and "roughness_remap" not in part
    if not (want_color or want_rough):
        return
    source = str(part["textures"])
    try:
        import vtd_scans
        folder = vtd_scans.ensure(source[5:], part.get("scan_res")) if source.startswith("scan:") else base / source
        mean = {}
        for channel in ("basecolor", "roughness"):
            files = sorted(folder.glob(f"{channel}.*"))
            if files:
                mean[channel] = np.asarray(Image.open(files[0]).convert("RGB").resize((64, 64), Image.BOX), np.float64).mean((0, 1)) / 255.0
    except (Exception, SystemExit) as error:  # noqa: BLE001  offline: the compositor will say more
        print(f"WARNING part \"{part['name']}\": {source} could not be read ({str(error)[:80]}), it keeps its own color and roughness", file=sys.stderr)
        return
    if want_color and "basecolor" in mean:
        layer["tint"] = [round(float(np.clip(a / max(b, 0.02), 0.1, 4.0)), 3) for a, b in zip(hex_srgb(part["color"]), mean["basecolor"])]
    if want_rough and "roughness" in mean:
        low = round(float(part["roughness"]) - float(mean["roughness"].mean()), 3)
        layer["roughness_remap"] = [low, round(low + 1.0, 3)]


def base_layers(brief: dict, look: int, condition: str, seeds: dict, base: Path) -> list:
    """One layer per part: its material, scan or fill, with the grain a real surface has."""
    layers = []
    for number, part in enumerate(brief["parts"]):
        layer = {"name": part["name"], "only": part_only(part["name"]), "effect": "base"}
        name = part.get("material", "plastic")
        if "fill" in part:
            layer["fill"] = {k: resolve(v, None) for k, v in part["fill"].items()}
            if look > 1:
                layer["fill"].setdefault("basecolor", srgb(vtd_wear.color_of(part)))
                layer["fill"].setdefault("roughness", vtd_wear.roughness_of(part))
                layer["fill"].setdefault("metallic", float(part.get("metallic", 1.0 if part_class(part) in ("metal", "chrome") else 0.0)))
        elif "textures" in part:
            # A scanned texture set (library/scans.json, e.g. "scan:rough_wood") as the part's
            # base: raw wood and cast iron read real from a scan, and the brief's wear stack still
            # goes on top. The scan keys (tile, uv_rotate, part_offset, part_variation, tint,
            # saturation, roughness_remap, detile, scan_res) pass through to layer_composite.
            layer.update({k: v for k, v in part.items() if k in SCAN_KEYS})
            if look > 1:
                match_scan(part, layer, base)
        else:
            params = dict(part.get("params", {}))
            if "color" in part:
                params["color"] = srgb(part["color"])
            if "roughness" in part:
                params["roughness"] = part["roughness"]
            if look == 1:
                if name == "steel_painted" and float(part.get("roughness", 0)) >= 0.65:
                    # Matte old paint is even: Poly Haven's rack paint has a 10-90 % roughness spread of 0.06-0.09
                    params.setdefault("gloss_patches", 0.08)
                    params.setdefault("dull_patches", 0.08)
            else:
                takes = vtd_brief.material(name).get("params", {})
                for key, value in {**vtd_brief.library("conditions")["calm"].get(name, {}), "seed": seeds[part["name"]]}.items():
                    if key in takes and value:
                        params.setdefault(key, value)
                    elif key in takes and key != "seed":
                        params.setdefault(key, 0)
            layer.update(material=name, params=params)
        if "relief" in part:  # per part multiplier on the material's relief (0 = flat, like a smooth tyre)
            layer["_relief"] = float(part["relief"])
        # Grain: a surface without it reads as low-res and plastic-smooth. Poly Haven's originals carry about as much
        # detail in every size from one texel to a hundred, in color, gloss and relief together.
        if look == 1:
            detail = vtd_look1.grain(part, brief, 40 + number)
        else:
            detail = vtd_wear.grain(part, brief, condition, seeds[part["name"]] + 40, vtd_wear.strengths(part, brief, condition)["face"])
        if detail:
            layer["detail"] = detail
        layers.append(layer)
        if look > 1 and "metallic" in part and "fill" not in part:
            layers.append({"name": f"{part['name']} metallic", "only": part_only(part["name"]), "effect": "base", "fill": {"metallic": float(part["metallic"])}})
    return layers


def stitch_layers(brief: dict, maps: Path, size: int, cache: dict) -> list:
    """Thread along the seams (rule 52). Part of the object, under the wear: a crisp raised thread over a
    faint pulled groove in the hide on each side."""
    layers = []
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
    return layers


def decal_layers(brief: dict, folder: Path) -> tuple[list, list]:
    """(layers of the printed words and signs, mask ops that keep the wear off those with "under_wear": false).
    folder: the recipe's; drawn words go to its decals/."""
    layers, protect, decal_dir = [], [], folder / "decals"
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
            image = Image.open(folder / spec["image"])
            ys, xs = np.nonzero(np.asarray(image)[..., 3] > 127)
            glyph_w, glyph_h = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
            if "text" in d:
                glyph_h = cap_height_px(d)
            spec["size_m"] = [round(image.size[0] * float(d["text_m"][0]) / glyph_w, 5),
                              round(image.size[1] * float(d["text_m"][1]) / glyph_h, 5)]
        elif "cap_m" in d and "text" in d:
            # Letter height measured on the reference (e.g. 10 mm): the width follows from the font,
            # so the words land at the reference's size instead of a guessed overall width.
            spec["size_m"] = round(Image.open(folder / spec["image"]).size[0] * float(d["cap_m"]) / cap_height_px(d), 5)
        spec.setdefault("roughness", d.get("roughness", 0.45))
        layers.append({"name": "decal " + (d.get("text") or d.get("shape") or Path(spec["image"]).stem)[:20], "decal": spec,
                       "opacity": d.get("opacity", 0.95)})
        if not d.get("under_wear", True):
            protect.append({"op": "subtract", "source": {"source": "decal", **spec}})
    return layers, protect


def occlusion_layers(brief: dict) -> list:
    if not brief.get("occlusion"):
        return []
    # Deep recesses (inner walls, the inside of a box) read darker in most texture sets.
    # It is shading, not a stain: no crisp grain on its edge, which turned the fire alarm's
    # recess around the lever into dark red blotches (round 4). The AO bake's own noise is
    # the fine variation; bake it with --samples 64 or more so it is not speckle. The AO is
    # already a smooth field, so the dirt softening (rule 37) stays off.
    # Blended with "darken": recess shading never lightens a part. A plain fill of #2b2724
    # turned the gaming console's black plastic (#161616) lighter and warmer in every recess
    # (dE 2.2 on the black parts, 19/12). On parts lighter than #2b2724 nothing changes.
    return [{"name": "occlusion", "effect": "dirt", "shading": True, "crisp": 0, "soften": False, "fill": {"basecolor": srgb("#2b2724")},
             "blend": {"basecolor": "darken"},
             "opacity": float(brief["occlusion"]),
             "mask": {"source": "map:ambient_occlusion", "invert": True, "levels": [0.35, 0.8]}}]


def underside_layers(brief: dict, maps: Path) -> list:
    underside = brief.get("underside")
    if not underside:
        return []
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
    return [layer]


def own_layers(brief: dict) -> list:
    """The brief's raw recipe layers; hex colors read as sRGB."""
    layers = []
    for extra in brief.get("layers", []):
        extra = json.loads(json.dumps(extra))
        if "fill" in extra:
            extra["fill"] = {k: resolve(v, None) for k, v in extra["fill"].items()}
        color = (extra.get("params") or {}).get("color")
        if isinstance(color, str) and color.startswith("#"):
            # library materials take "color" as sRGB 0-1 (steel_bare's F0 0.77), not linear:
            # a linear value made the drum's bare hoops read as dark iron (16/12)
            extra["params"]["color"] = [round(int(color[i:i + 2], 16) / 255.0, 4) for i in (1, 3, 5)]
        layers.append(extra)
    return layers


def rest_layers(brief: dict, look: int, seed: int) -> list:
    """Rest zones ("eye rest"): calm areas between the busy ones, so detail gathers at edges, cavities and contact zones instead of
    the same noise everywhere (Vini, 16/12; on all six Poly Haven props the originals' detail density varies two to four times
    more across a part than VTD's did). Look 1 fades everything to its local average there; the originals keep their grain and
    have fewer marks, which is what look 2 does. "rest": false turns it off; a dict sets share, size_m, fine, mid, thin."""
    rest = brief.get("rest", {})
    if rest is False:
        return []
    calm = {"share": 0.35} if look == 1 else {"share": 0.35, "fine": 0.15, "mid": 0.45, "thin": 0.6, **({"seed": seed} if seed else {})}
    return [{"name": "rest", "rest": {**calm, **(rest if isinstance(rest, dict) else {})}}]


# ---------------------------------------------------------------- build
def cmd_build(args) -> None:
    maps = Path(args.maps).resolve()
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    brief = find_files(read_brief(args.brief), [out.parent, Path(args.brief).resolve().parent, Path.cwd()])
    size, look = int(brief.get("size", 2048)), int(brief.get("look", 2))
    if look not in (1, 2):
        raise SystemExit(f"brief: \"look\" is 2 (the default) or 1 (props built before the review of December 2026), got {look}")
    parts, condition, seed = brief["parts"], vtd_brief.condition(brief), vtd_brief.seed_of(brief)
    cache = paint_parts(brief, maps, size, args.brief, part_class if look > 1 else vtd_look1.part_class)
    seeds = {p["name"]: int(p["seed"]) if p.get("seed") is not None else vtd_brief.part_seed(seed, p["name"]) for p in parts}

    layers = base_layers(brief, look, condition, seeds, out.parent) + stitch_layers(brief, maps, size, cache)
    printed, protect = decal_layers(brief, out.parent)
    layers += printed
    inside = brief.get("interior")
    if inside and not (maps / "ambient_occlusion_far.png").is_file():
        raise SystemExit("\"interior\" needs ambient_occlusion_far.png: bake with --ao-far <object size in m>")
    if look == 1:
        wear, levels = vtd_look1.wear(brief, parts, condition, protect)
        layers += wear + vtd_look1.imperfections(parts) + rest_layers(brief, 1, 0) + occlusion_layers(brief)
        if inside:
            layers += vtd_look1.interior(inside if isinstance(inside, dict) else {}, parts)
    else:
        levels = {}
        # The object's own normal map has its dents, creases and folds already.
        wear, notes = vtd_wear.wear(brief, parts, condition, seed, protect, features="base_normal" not in brief)
        for line in notes:
            print(f"WARNING wear, {line}", file=sys.stderr)
        layers += vtd_wear.interior(brief, parts) + vtd_wear.exposure(brief, parts, condition, seed) + wear
        layers += vtd_wear.imperfections(parts, seeds) + rest_layers(brief, 2, seed) + occlusion_layers(brief)
    layers += underside_layers(brief, maps) + own_layers(brief)
    if look == 1:
        vtd_look1.pin(layers)

    recipe = {"size": size, "maps": str(maps), "physical_scale": True,
              "wear": {"default": "medium", **levels}, "crisp": float(brief.get("crisp", 0.6)),
              "story": brief.get("object", ""), "layers": layers}
    if look > 1:  # noise with every size in it, the same on every side of the object, and torn dirt edges
        recipe.update(noise_style="natural", noise_detail=0.9, noise_space="isotropic", dirt_soften={"style": "torn"})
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
    micro = {m: e["relief"] for m, e in vtd_brief.library("microsurface")["materials"].items()}
    if look == 1:
        micro.update({m: e["relief"] for m, e in vtd_look1.load()["materials"].items()})
    mats = {p.get("material") for p in parts if p.get("material")} | {"steel_bare", "iron_rusted"}
    recipe["microsurface"] = {"materials": {m: round(micro[m] * relief, 3) for m in sorted(mats) if m in micro}}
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
    for kind, lines in zip(("ERROR", "WARNING"), vtd_recipe.check(recipe, out.parent)):
        for line in lines:
            print(f"{kind} recipe, {line}", file=sys.stderr)
    print(f"recipe {out}: {len(layers)} layers, condition {condition}, look {look}" + (f", seed {seed}" if look > 1 else "")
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
