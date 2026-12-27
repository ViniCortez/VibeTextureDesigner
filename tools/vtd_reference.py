"""Match an existing texture set: retexture a finished asset with VTD, or check VTD against it.

A finished asset (a Poly Haven model, a client's old textures) already says which part is
painted, bare metal or rubber, what the clean colors are and how worn it is. This tool reads
that from its maps so a VTD recipe can rebuild them procedurally and be measured against them.

  python tools/vtd_reference.py ids <reference dir> <maps dir> --swatches swatches.json
      material_id.png + material_ids.json from the reference: every texel goes to the nearest
      swatch (color, metallic, roughness), then every UV island takes its majority swatch,
      so worn specks (a chip showing metal on yellow paint, a smear of dirt) never become
      a region of their own. Islands without a clear majority keep a per-texel map with the
      specks voted away. The swatch's "class" (paint, metal, rubber, ...) is written to the
      json, so material rules and "only"/"except" work as with a baked id map. Needs
      island.png in the maps folder: bake it with bake_mesh_maps.py --island.
      Ids that already exist and match --keep (e.g. "*glass*", a separate material slot)
      keep their texels.

  python tools/vtd_reference.py measure <texture dir> <maps dir> [--covered]
      per region: clean color (median), roughness (median and 10-90 % spread), metallic, how
      much of the region is worn (texels far from its clean color) and how much the color
      varies. JSON with --json.

  python tools/vtd_reference.py compare <reference dir> <result dir> <maps dir> [--covered]
      measure both and print the differences per region: color distance (CIE76 delta E of
      the clean colors), roughness, metallic, worn share and variation. The weighted total
      at the end is kept for the history of the training rounds only: it weighs medians and
      shares, so a noise field with the original's histogram scores 0 and a flat fill can beat
      a good texture. tools/vtd_look.py decides.

  python tools/vtd_reference.py pad <maps dir> [--out <dir>] [--margin 16]
      UV padding and coverage.png for maps baked before 22/12, without baking again: the baker
      left single-object bakes unpadded, so island.png > 0 tells the mesh's texels. Every baked
      map grows 16 texels into the gutter, as bake_mesh_maps.py does now. With --out the folder
      is copied first, else its maps are changed in place.

  python tools/vtd_reference.py detail-curvature <normal map> <maps dir> [--gain 4]
      curvature (and a little cavity occlusion) from a tangent-space normal map, added to the
      baked curvature.png and ambient_occlusion.png. A low-poly mesh with a normal map baked
      from a high-poly carries its bolts, ribs, embossed letters and panel lines only in the
      normal map; without this, edge wear and cavity dirt never find them. The mesh-only
      maps are kept as curvature_mesh.png and ambient_occlusion_mesh.png.

  python tools/vtd_reference.py clean-normal <normal map> <out.png> [--threshold 0.1] [--wider 16 --maps <maps dir>]
      the reference's normal map with its shallow slopes flattened: dents, scratches, chip
      edges and surface grain go, bolts, ribs, vents, panel lines and embossed letters stay
      (they tilt the normal much more). Use it as the recipe's "base_normal" and as the
      input of detail-curvature, so the old wear neither shows through nor steers the new.
      On rough stone the grain is as steep as the form: --wider N keeps what is wider than N texels.

  python tools/vtd_reference.py labels <reference dir> --boxes boxes.json --out <dir>
      cuts printed art (stickers, stencilled names, gauge faces) out of the reference into a
      texture folder and a mask, for a "textures" layer under the wear: the boxes (pixels of
      the reference, [x0, y0, x1, y1], drawn a few texels larger than the art) say where to
      look, and inside each box only the texels that differ from the surface around the art
      (the median of the box's outer ring) are kept.

Texture folders hold basecolor (or diff/albedo/color), roughness (rough), metallic (metal,
metalness) and normal (nor_gl) as PNG or JPG. Convert EXR maps first with
tools/blender/convert_textures.py.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vtd_image import read_png16_rgb  # noqa: E402
from vtd_maps import MARGIN_PX, PACKED, find_map, grow, name_match, write_png16  # noqa: E402

try:
    from numba import njit
except ImportError:  # the numpy versions below give the same result, slower
    njit = None

CHANNELS = ("basecolor", "roughness", "metallic", "normal")


# ---------------------------------------------------------------- io
def read_map(folder: Path, channel: str, size: int | None = None) -> np.ndarray | None:
    """One map of a texture folder (data maps as one channel), also out of a packed
    occlusion-roughness-metallic image when it has no file of its own."""
    path = find_map(folder, channel)
    if path is not None:
        data = read_image(path, size)
        return data if channel in ("basecolor", "normal") else gray(data)
    packed = find_map(folder, "arm") if channel in PACKED else None
    return None if packed is None else read_image(packed, size)[..., PACKED[channel]]


def read_image(path: Path, size: int | None = None) -> np.ndarray:
    """Float 0-1 image, RGB or gray, 16-bit PNGs at full precision."""
    data = read_png16_rgb(path) if path.suffix.lower() == ".png" else None
    if data is None:
        image = Image.open(path)
        if image.mode.startswith("I;16") or image.mode == "I":
            data = np.asarray(image, np.float32) / 65535.0
        else:
            data = np.asarray(image.convert("RGB"), np.float32) / 255.0
    if size and data.shape[0] != size:
        channels = [data] if data.ndim == 2 else [data[..., c] for c in range(data.shape[2])]
        resized = [np.asarray(Image.fromarray(c.astype(np.float32)).resize((size, size), Image.BILINEAR))
                   for c in channels]
        data = resized[0] if data.ndim == 2 else np.stack(resized, axis=2)
    return data.astype(np.float32)


def gray(data: np.ndarray) -> np.ndarray:
    return data if data.ndim == 2 else data[..., 0]


IGNORED: set = set()  # (folder, channel) of reference maps left out as broken


def flat_white(data: np.ndarray | None) -> bool:
    return data is not None and float(np.min(data)) > 0.98


def broken_maps(maps: dict) -> list:
    """The maps of a set that are broken or placeholder downloads: white everywhere (Poly Haven's
    ammo_box: metal and roughness both). A white metallic map alone is an object all of metal."""
    if not flat_white(maps.get("roughness")):
        return []
    return ["roughness"] + (["metallic"] if flat_white(maps.get("metallic")) else [])


def load_set(folder: Path, size: int) -> dict:
    out = {c: data for c in CHANNELS if (data := read_map(folder, c, size)) is not None}
    if "basecolor" not in out:
        raise SystemExit(f"no basecolor map in {folder}")
    if out["basecolor"].ndim == 2:
        out["basecolor"] = np.repeat(out["basecolor"][..., None], 3, axis=2)
    for channel in broken_maps(out):
        # Scoring against it would charge every texel; leave it out, as if the map were missing.
        print(f"WARNING {folder}: flat white {channel} map ignored (broken or placeholder file)", file=sys.stderr)
        IGNORED.add((str(folder), channel))
        del out[channel]
    out.setdefault("roughness", np.full((size, size), 0.5, np.float32))
    out.setdefault("metallic", np.zeros((size, size), np.float32))
    return out


def write_gray8(path: Path, data: np.ndarray) -> None:
    Image.fromarray((np.clip(data, 0, 1) * 255 + 0.5).astype(np.uint8)).save(path)


# ---------------------------------------------------------------- color
def hex_srgb(value: str) -> np.ndarray:
    value = value.lstrip("#")
    return np.array([int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4)], np.float32)


def to_hex(srgb) -> str:
    return "#" + "".join(f"{int(round(float(np.clip(c, 0, 1)) * 255)):02x}" for c in srgb)


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def srgb_to_lab(c: np.ndarray) -> np.ndarray:
    lin = srgb_to_linear(np.clip(c, 0, 1))
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]], np.float32)
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883], np.float32)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


# ---------------------------------------------------------------- filters
if njit is not None:
    @njit(cache=True)
    def _box(data, radius):
        """Running sums, clamped at the image border. Summed in double precision from the values
        themselves (never from rounded differences), so a mask of 0 and 1 comes out exactly 0
        where it is empty and `box(mask, r) > 0` holds."""
        h, w = data.shape
        width = 2 * radius + 1
        rows, out = np.empty((h, w), np.float32), np.empty((h, w), np.float32)
        for y in range(h):
            total = 0.0
            for i in range(-radius, radius + 1):
                total += np.float64(data[y, min(max(i, 0), w - 1)])
            for x in range(w):
                rows[y, x] = total / width
                total += np.float64(data[y, min(x + radius + 1, w - 1)])
                total -= np.float64(data[y, max(x - radius, 0)])
        totals = np.zeros(w, np.float64)
        for i in range(-radius, radius + 1):
            y = min(max(i, 0), h - 1)
            for x in range(w):
                totals[x] += np.float64(rows[y, x])
        for y in range(h):
            add, drop = min(y + radius + 1, h - 1), max(y - radius, 0)
            for x in range(w):
                out[y, x] = totals[x] / width
                totals[x] += np.float64(rows[add, x])
                totals[x] -= np.float64(rows[drop, x])
        return out


    @njit(cache=True)
    def _lines(sx, sy, steps, along):
        h, w = sx.shape
        out = np.zeros((h, w), np.float32)
        count = steps.shape[1]
        for d in range(steps.shape[0]):
            tx, ty = along[d, 0], along[d, 1]
            for y in range(h):
                for x in range(w):
                    total = 0.0
                    for i in range(count):
                        yy = min(max(y + steps[d, i, 1], 0), h - 1)
                        xx = min(max(x + steps[d, i, 0], 0), w - 1)
                        total += tx * sy[yy, xx] - ty * sx[yy, xx]
                    total = abs(total) / count
                    if total > out[y, x]:
                        out[y, x] = total
        return out


def lines(slope: np.ndarray, length: int = 17, directions: int = 12) -> np.ndarray:
    """How much of a straight groove or ridge runs through every texel of a slope map (size, size, 2;
    the red and green of a normal map, -1 to 1): the slope across a line, averaged over `length` texels
    along it, in the direction where that is largest. Grain cancels out along a line, a scratch does not."""
    slope = slope - box(slope, 6)  # bevels and dents are wider than a scratch
    sx, sy = np.ascontiguousarray(slope[..., 0]), np.ascontiguousarray(-slope[..., 1])  # image rows run down
    angle = np.arange(directions) * np.pi / directions
    along = np.stack([np.cos(angle), np.sin(angle)], -1).astype(np.float32)
    reach = np.arange(length) - length // 2
    steps = np.rint(reach[None, :, None] * along[:, None]).astype(np.int64)
    if njit is not None:
        return _lines(sx, sy, steps, along)
    out = np.zeros(sx.shape, np.float32)
    for (tx, ty), path in zip(along, steps):
        across, total = tx * sy - ty * sx, np.zeros(sx.shape, np.float32)
        for dx, dy in path:
            total += np.roll(across, (-dy, -dx), (0, 1))
        out = np.maximum(out, np.abs(total) / length)
    return out


def pale_lines(light: np.ndarray, sel: np.ndarray, least: float = 1.5, times: float = 2.0, reach: int = 20, side: int = 5) -> np.ndarray:
    """The texels of sel on a long, straight, pale line: over 2 * reach texels it is `least` L* lighter than the lines `side`
    texels to its left and right, `times` as much as the tone varies around it, and lit for most of its length. Dashes count;
    natural scratches are shorter, bent or fainter."""
    pad = reach + side + 2
    light, on = np.pad(light.astype(np.float32), pad), np.pad(sel, pad)
    above = light - box(light, 6)
    rough = box(np.where(on, np.abs(light - box(light, 3)), 0).astype(np.float32), 24) / np.maximum(box(on.astype(np.float32), 24), 1e-3)
    here = np.flatnonzero(on & (above > np.maximum(1.0, rough)))
    found, wide, flat, on = np.zeros(light.size, bool), light.shape[1], light.ravel(), on.ravel()
    for angle in np.arange(24) * np.pi / 24:
        x, y = np.cos(angle), np.sin(angle)
        across = int(round(side * x)) * wide - int(round(side * y))
        n, lit, left, right = (np.zeros(len(here), np.float32) for _ in range(4))
        for step in range(-reach, reach + 1, 2):
            at = here + int(np.floor(step * y + 0.5)) * wide + int(np.floor(step * x + 0.5))
            ok = on[at] & on[at + across] & on[at - across]
            a, b = flat[at] - flat[at + across], flat[at] - flat[at - across]
            n += ok
            left += np.where(ok, a, 0)
            right += np.where(ok, b, 0)
            lit += ok & (a > 0.7) & (b > 0.7)
        strong = np.minimum(left, right) / np.maximum(n, 1)
        found[here[(n > 0.7 * reach) & (strong > np.maximum(least, times * rough.ravel()[here])) & (lit > 0.65 * n)]] = True
    return found.reshape(light.shape)[pad:-pad, pad:-pad]


def box(data: np.ndarray, radius: int) -> np.ndarray:
    """Mean over (2 * radius + 1) squared texels, the border texels repeated outside the image."""
    if radius < 1:
        return data
    if njit is not None:
        if data.ndim == 3:
            return np.stack([_box(np.ascontiguousarray(data[..., c], np.float32), int(radius))
                             for c in range(data.shape[2])], -1)
        return _box(np.ascontiguousarray(data, np.float32), int(radius))
    out = data.astype(np.float32)
    for axis in (0, 1):
        pad = [(0, 0)] * out.ndim
        pad[axis] = (radius + 1, radius)
        c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis, dtype=np.float64)
        w = 2 * radius + 1
        out = ((np.take(c, range(w, c.shape[axis]), axis=axis)
                - np.take(c, range(0, c.shape[axis] - w), axis=axis)) / w).astype(np.float32)
    return out


WARNED = set()


def coverage(maps: Path, size: int) -> np.ndarray | None:
    """The texels that lie on the mesh, True, against the gutter between the UV islands, which only
    holds padding: coverage.png, else island.png (0 in the gutter; bakes of several objects before
    22/12 padded it too), else position.png, which includes the padding. Measure on these only."""
    if (maps / "coverage.png").is_file():
        return gray(read_image(maps / "coverage.png", size)) > 0.5
    if (maps / "island.png").is_file():
        mesh = island_ids(maps, size) > 0
        if mesh.mean() > 0.98 and maps not in WARNED:  # the console, 22/12: a third of what was measured was gutter
            WARNED.add(maps)
            print(f"WARNING {maps}: island.png fills the whole texture. If the UVs leave a gutter, it is measured with the mesh: "
                  "write a coverage.png with bake_mesh_maps.py --only coverage (seconds)", file=sys.stderr)
        return mesh
    if (maps / "position.png").is_file():
        return read_image(maps / "position.png", size)[..., :3].sum(-1) > 0
    return None


def island_ids(maps: Path, size: int) -> np.ndarray:
    path = maps / "island.png"
    if not path.is_file():
        raise SystemExit(f"{path} missing: bake it with bake_mesh_maps.py --island")
    data = read_image(path)
    ids = np.rint(data[..., 0] * 255).astype(np.int64) + 256 * np.rint(data[..., 1] * 255).astype(np.int64)
    if ids.shape[0] != size:
        pick = ((np.arange(size) + 0.5) * ids.shape[0] / size).astype(np.int64)
        ids = ids[pick][:, pick]
    return ids


def material_ids(maps: Path, size: int):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from vtd_regions import load_ids
    meta = maps / "material_ids.json"
    if not meta.is_file():
        raise SystemExit(f"{meta} missing (bake_mesh_maps.py or vtd_reference.py ids)")
    entries = json.loads(meta.read_text(encoding="utf-8"))["entries"]
    return load_ids(maps / "material_id.png", size, [e["id"] for e in entries]), entries


# ---------------------------------------------------------------- ids
def cmd_ids(args) -> None:
    swatches = json.loads(Path(args.swatches).read_text(encoding="utf-8"))
    swatches = {k: v for k, v in swatches.items() if not k.startswith("_")}
    names = list(swatches)
    classes = [swatches[n].get("class", "unknown") if float(swatches[n].get("metallic", 0.0)) < 0.5 else "metal"
               for n in names]
    ref = load_set(Path(args.reference), args.size)
    size = args.size
    islands = island_ids(Path(args.maps), size)

    lab = srgb_to_lab(ref["basecolor"])
    cost = np.empty((len(names), size, size), np.float32)
    for i, name in enumerate(names):
        sw = swatches[name]
        d = np.linalg.norm(lab - srgb_to_lab(hex_srgb(sw["basecolor"])), axis=-1) / 100.0
        d += args.metal_weight * np.abs(ref["metallic"] - float(sw.get("metallic", 0.0)))
        if "roughness" in sw:
            d += args.rough_weight * np.abs(ref["roughness"] - float(sw["roughness"]))
        cost[i] = d
    label = cost.argmin(0)

    # Specks voted away inside each island, then islands with a clear winner take it whole.
    votes = np.stack([box((label == i).astype(np.float32), args.speck) for i in range(len(names))])
    smooth = votes.argmax(0)
    flat_island = islands.ravel()
    order = np.argsort(flat_island, kind="stable")
    bounds = np.flatnonzero(np.diff(flat_island[order])) + 1
    out = smooth.ravel().copy()
    whole = 0
    for group in np.split(order, bounds):
        if flat_island[group[0]] == 0 or len(group) == 0:
            continue
        counts = np.bincount(label.ravel()[group], minlength=len(names))
        top = counts.argmax()
        if counts[top] >= args.island_share * len(group):
            out[group] = top
            whole += 1
        elif args.split == "class" and len(group) >= args.split_min:
            # Inside one island, split per texel only where the material class changes (paint and
            # rubber, plastic and metal). Two swatches of one class inside one island are one
            # material with dirt or wear on it: split per texel, the dirt became a part of its own
            # with a jagged hard outline (the gaming console's compartment wall and eject strip,
            # 20/12: "the dirt mask is far too hard"). Those texels join the island's majority of
            # their class; VTD draws the dirt. A real two-tone part of one class (the console's
            # power-button rings) gets its own mask from the original. Islands under split_min
            # texels (vent fins, tiny trims) keep their split: there it is a tone of the geometry.
            sub = out[group]
            out[group] = np.where(np.asarray(classes)[sub] == classes[top], top, sub)
    out = out.reshape(size, size)

    maps = Path(args.maps)
    keep_ids, keep_entries = None, []
    if (maps / "material_ids.json").is_file():
        for name, backup in (("material_id.png", "material_id_mesh.png"),
                             ("material_ids.json", "material_ids_mesh.json")):
            if not (maps / backup).exists():  # the baked map, kept once (a rerun reads it back)
                shutil.copy(maps / name, maps / backup)
        from vtd_regions import load_ids
        old_entries = json.loads((maps / "material_ids_mesh.json").read_text(encoding="utf-8"))["entries"]
        old_ids = load_ids(maps / "material_id_mesh.png", size, [e["id"] for e in old_entries])
        if args.keep:
            keep_entries = [e for e in old_entries
                            if any(fnmatch.fnmatchcase(e.get("material", "").lower(), k.lower())
                                   or fnmatch.fnmatchcase(e.get("object", "").lower(), k.lower()) for k in args.keep)]
            keep_ids = np.isin(old_ids, [e["id"] for e in keep_entries])
    entries, ids = [], np.zeros((size, size), np.int32)
    for i, name in enumerate(names):
        sw = swatches[name]
        srgb = hex_srgb(sw["basecolor"])
        entries.append({"id": i + 1, "object": "reference", "slot": 0, "material": name,
                        "class": sw.get("class", "unknown"), "color": [round(float(v), 4) for v in srgb_to_linear(srgb)],
                        "metallic": float(sw.get("metallic", 0.0)), "roughness": float(sw.get("roughness", 0.5)),
                        "alpha": 1.0, "transmission": 0.0, "swatch": sw["basecolor"]})
        ids[out == i] = i + 1
    for j, entry in enumerate(keep_entries):
        new_id = len(names) + j + 1
        old = dict(entry, id=new_id)
        from vtd_regions import classify
        old.setdefault("class", classify(old)[0])
        entries.append(old)
        ids[keep_ids & (old_ids == entry["id"])] = new_id
    covered = islands > 0
    if ids.max() > 255:
        raise SystemExit("more than 255 regions")
    pixels = np.zeros((size, size, 3), np.float32)
    pixels[..., 0] = ids / 255.0
    write_png16(maps / "material_id.png", pixels)
    (maps / "material_ids.json").write_text(json.dumps(
        {"encoding": "material_id.png red = id / 255", "source": f"vtd_reference.py ids {args.reference}",
         "entries": entries}, indent=1), encoding="utf-8")
    total = max(1, int(covered.sum()))
    print(f"{whole} islands took one swatch whole")
    for e in entries:
        print(f"  {e['id']:3d} {e['material']:<22} {e.get('class', ''):<8} {100.0 * (ids == e['id'])[covered].sum() / total:5.1f} %")
    if args.preview:
        # Distinct colors (not the swatches: dark swatches look alike), legend printed above.
        palette = ["#e6194b", "#3cb44b", "#ffe119", "#4363d8", "#f58231", "#911eb4", "#46f0f0", "#f032e6",
                   "#bcf60c", "#fabebe", "#008080", "#e6beff", "#9a6324", "#fffac8", "#800000", "#aaffc3"]
        colors = np.vstack([[0, 0, 0]] + [hex_srgb(palette[i % len(palette)]) for i in range(len(entries))])
        Image.fromarray((colors[ids] * 255).astype(np.uint8)).save(args.preview)
        print("preview: " + ", ".join(f"{e['material']} {palette[i % len(palette)]}" for i, e in enumerate(entries)))


# ---------------------------------------------------------------- measure / compare
def region_names(entries: list) -> dict:
    """id -> name of every region: the material's, with its object when two parts share a material
    (a console's body and its lid)."""
    names = [e["material"] for e in entries]
    return {e["id"]: e["material"] if names.count(e["material"]) == 1 else f"{e.get('object', '')}/{e['material']}"
            for e in entries}


def covered_ids(ids: np.ndarray, maps: Path, size: int) -> np.ndarray:
    """Region ids with -1 in the gutter (rule 49): it holds padding, smeared or grown from the
    nearest island, and it was 24 % of the brass pot's texture. Its smeared pale rays in the
    original pulled the brass region's median toward the outside's color while VTD's padding grew
    the inside's, so a result with every face within 3 L* of the original scored a 13 delta E gap."""
    mesh = coverage(maps, size)
    if mesh is None:
        raise SystemExit(f"{maps}: no coverage.png, island.png or position.png to tell the mesh from the gutter")
    return np.where(mesh, ids, -1)


def region_stats(tex: dict, ids: np.ndarray, entries: list, worn_delta: float) -> dict:
    lab = srgb_to_lab(tex["basecolor"])
    bump = microsurface(tex.get("normal"))
    stats, names = {}, region_names(entries)
    for e in entries:
        sel = ids == e["id"]
        if sel.sum() < 64:
            continue
        region_lab = lab[sel]
        clean_lab = np.median(region_lab, axis=0)
        clean_rgb = np.median(tex["basecolor"][sel], axis=0)
        dist = np.linalg.norm(region_lab - clean_lab, axis=1)
        metal = tex["metallic"][sel]
        worn = (dist > worn_delta) | (np.abs(metal - np.median(metal)) > 0.35)
        rough = tex["roughness"][sel]
        stats[names[e["id"]]] = {
            "class": e.get("class", ""), "share": float(sel.mean()),
            "clean": to_hex(clean_rgb), "clean_lab": [round(float(v), 2) for v in clean_lab],
            "roughness": [round(float(np.percentile(rough, p)), 3) for p in (10, 50, 90)],
            "metallic": round(float(metal.mean()), 3),
            "worn": round(float(worn.mean()), 3),
            "variation": round(float(np.percentile(dist, 75)), 2),
        }
        if bump is not None:
            stats[names[e["id"]]]["bump"] = round(float(np.median(bump[sel])), 2)
    return stats


def microsurface(normal: np.ndarray | None) -> np.ndarray | None:
    """Fine surface relief per texel (x100): how far the normal tilts away from its own
    3-texel average. Grain, orange peel, scratches and pitting raise it; the shape detail of
    the model (panel bends, bolts, ribs) is smooth at that scale and barely counts."""
    if normal is None:
        return None
    xy = normal[..., :2] * 2.0 - 1.0
    hf = xy - np.stack([box(xy[..., c], 1) for c in (0, 1)], axis=-1)
    return np.linalg.norm(hf, axis=-1) * 100.0


def cmd_measure(args) -> None:
    tex = load_set(Path(args.textures), args.size)
    ids, entries = material_ids(Path(args.maps), args.size)
    if args.covered:
        ids = covered_ids(ids, Path(args.maps), args.size)
    stats = region_stats(tex, ids, entries, args.worn_delta)
    if args.json:
        print(json.dumps(stats, indent=1))
        return
    print(f"{'region':<22} {'share':>6} {'clean':>8} {'rough 10/50/90':>16} {'metal':>6} {'worn':>6} {'var':>5}")
    for name, s in stats.items():
        r = "/".join(f"{v:.2f}" for v in s["roughness"])
        print(f"{name:<22} {100 * s['share']:5.1f}% {s['clean']:>8} {r:>16} {s['metallic']:6.2f} {s['worn']:6.2f} {s['variation']:5.1f}")


def cmd_compare(args) -> None:
    size = args.size
    ids, entries = material_ids(Path(args.maps), size)
    if args.covered:
        ids = covered_ids(ids, Path(args.maps), size)
    ref = region_stats(load_set(Path(args.reference), size), ids, entries, args.worn_delta)
    res = region_stats(load_set(Path(args.result), size), ids, entries, args.worn_delta)
    rows, total, weight, bump_gap = [], 0.0, 0.0, 0.0
    for name, a in ref.items():
        b = res.get(name)
        if not b:
            continue
        de = float(np.linalg.norm(np.array(a["clean_lab"]) - np.array(b["clean_lab"])))
        skip = {c for f, c in IGNORED if f == str(Path(args.reference))}
        dr = 0.0 if "roughness" in skip else b["roughness"][1] - a["roughness"][1]
        dm = 0.0 if "metallic" in skip else b["metallic"] - a["metallic"]
        dw = b["worn"] - a["worn"]
        dv = b["variation"] - a["variation"]
        # One number per region: 1 delta E ~ 0.02 roughness ~ 0.02 metallic ~ 1 % worn texels.
        score = de + 50 * abs(dr) + 50 * abs(dm) + 100 * abs(dw) + 0.5 * abs(dv)
        total += score * a["share"]
        weight += a["share"]
        rows.append((name, a, b, de, dr, dm, dw, dv, score))
        if "bump" in a and "bump" in b:
            bump_gap += abs(b["bump"] - a["bump"]) * a["share"]
    if args.json:
        print(json.dumps({"regions": {r[0]: {"reference": r[1], "result": r[2], "delta_e": round(r[3], 2),
                                             "roughness": round(r[4], 3), "metallic": round(r[5], 3),
                                             "worn": round(r[6], 3), "variation": round(r[7], 2),
                                             "score": round(r[8], 2)} for r in rows},
                          "total": round(total / max(weight, 1e-9), 2),
                          "microsurface_gap": round(bump_gap / max(weight, 1e-9), 2)}, indent=1))
        return
    print(f"{'region':<22} {'share':>6} {'ref':>8} {'vtd':>8} {'dE':>5} {'rough':>6} {'metal':>6} "
          f"{'worn ref/vtd':>13} {'var ref/vtd':>12} {'bump ref/vtd':>13} {'score':>6}")
    for name, a, b, de, dr, dm, dw, dv, score in sorted(rows, key=lambda r: -r[1]["share"]):
        print(f"{name:<22} {100 * a['share']:5.1f}% {a['clean']:>8} {b['clean']:>8} {de:5.1f} {dr:+6.2f} {dm:+6.2f} "
              f"{a['worn']:6.2f}/{b['worn']:.2f} {a['variation']:5.1f}/{b['variation']:<5.1f} "
              f"{a.get('bump', 0):6.2f}/{b.get('bump', 0):<6.2f} {score:6.1f}")
    print(f"weighted score {total / max(weight, 1e-9):.1f} (0 = same clean colors, roughness, metallic and wear share; "
          f"kept for the history, blind to structure: vtd_look.py decides)")
    skipped = sorted(c for f, c in IGNORED if f == str(Path(args.reference)))
    if skipped:
        print(f"left out of the score (flat white in the reference, broken file): {', '.join(skipped)}")
    if bump_gap:
        print(f"microsurface gap {bump_gap / max(weight, 1e-9):.2f} (fine normal relief, x100; 0 = as smooth or as rough as the reference)")


# ---------------------------------------------------------------- padding
AVERAGED = ("position", "world_space_normals", "curvature", "ambient_occlusion", "ambient_occlusion_far", "bevel_normal")


def cmd_pad(args) -> None:
    maps = Path(args.maps)
    if args.out:
        out = Path(args.out)
        if out.resolve() != maps.resolve():
            shutil.copytree(maps, out, dirs_exist_ok=True)
        maps = out
    if not (maps / "island.png").is_file():
        raise SystemExit(f"{maps / 'island.png'} missing: bake it with bake_mesh_maps.py --island")
    size = read_image(maps / "island.png").shape[0]
    ids = read_image(maps / "island.png")
    known = (maps / "coverage.png").is_file()
    mesh = coverage(maps, size)
    share = float(mesh.mean())
    info = json.loads((maps / "mesh_info.json").read_text(encoding="utf-8")) if (maps / "mesh_info.json").is_file() else {}
    expected = info.get("uv_coverage")
    if not known and expected is not None and share > 1.02 * expected + 0.005:
        raise SystemExit(f"{maps}: island.png covers {share:.1%} of the texture but the UVs only {expected:.1%}, so it is "
                         f"padded already and does not tell the mesh from the gutter. Bake the coverage alone "
                         f"(seconds): bake_mesh_maps.py --mesh <mesh> --out {maps} --size {size} --only coverage, then pad again")
    changed = []
    for path in sorted(maps.glob("*.png")):
        data = read_png16_rgb(path) if path.stem not in ("island", "coverage") else None
        if data is None or data.shape[0] != size:
            continue  # what the baker wrote is 16-bit RGB; 8-bit files are masks other tools derived
        write_png16(path, grow(data, mesh, args.margin, nearest=path.stem.removesuffix("_mesh") not in AVERAGED))
        changed.append(path.stem)
    if (ids[..., :2].sum(-1) > 0)[~mesh].any():  # an older bake padded the ids too: back to the mesh's own texels
        write_png16(maps / "island.png", ids * mesh[..., None])
        for name in ("island_edge.png", "fold_edge.png", "grain_dir.png"):  # derived from them; the build writes them again
            (maps / name).unlink(missing_ok=True)
        changed.append("island (cut back to the mesh)")
    write_png16(maps / "coverage.png", mesh.astype(np.float32))
    if info:
        (maps / "mesh_info.json").write_text(json.dumps({**info, "uv_coverage": round(share, 5)}, indent=1), encoding="utf-8")
    print(f"{maps}: coverage.png written, {share:.1%} of the texels lie on the mesh; padded by {args.margin} texels: {', '.join(changed)}")


# ---------------------------------------------------------------- detail curvature
def cmd_detail_curvature(args) -> None:
    maps = Path(args.maps)
    curv_path = maps / "curvature.png"
    if not curv_path.is_file():
        raise SystemExit(f"{curv_path} missing: bake the mesh maps first")
    mesh_curv = maps / "curvature_mesh.png"
    mesh_ao = maps / "ambient_occlusion_mesh.png"
    if not mesh_curv.exists():
        shutil.copy(curv_path, mesh_curv)
    if (maps / "ambient_occlusion.png").is_file() and not mesh_ao.exists():
        shutil.copy(maps / "ambient_occlusion.png", mesh_ao)
    for old in ("curvature_plain.png", "ambient_occlusion_plain.png"):  # what vtd_prop.py's beads were drawn over
        (maps / old).unlink(missing_ok=True)
    base = read_image(mesh_curv)
    size = base.shape[0]
    n = read_image(Path(args.normal), size)[..., :3] * 2.0 - 1.0
    if args.directx:
        n[..., 1] = -n[..., 1]
    nx, ny = n[..., 0], n[..., 1]
    # Divergence of the surface slope: > 0 on bumps (convex), < 0 in grooves. Rows run down
    # while OpenGL green points up the texture, hence the minus on the vertical term.
    texel_scale = size / 2048.0
    detail = np.zeros((size, size), np.float32)
    for radius, w in ((1, 0.5), (2, 0.3), (4, 0.2)):
        r = max(1, int(round(radius * texel_scale)))
        sx, sy = box(nx, r), box(ny, r)
        div = (np.roll(sx, -r, 1) - np.roll(sx, r, 1) - (np.roll(sy, -r, 0) - np.roll(sy, r, 0))) / (2.0 * r)
        detail += w * div * radius  # wider scales see gentler slopes: weight them up
    # A normal map changes direction abruptly at island borders: ignore those jumps.
    edge = np.abs(np.roll(n[..., 2], 1, 0) - n[..., 2]) + np.abs(np.roll(n[..., 2], 1, 1) - n[..., 2])
    detail[box((edge > 0.6).astype(np.float32), 2) > 0] = 0.0
    # Soft threshold: faint slope changes (surface grain, old wear) add nothing.
    detail = np.sign(detail) * np.maximum(np.abs(detail) - args.threshold, 0.0)
    detail = np.clip(detail * args.gain, -0.5, 0.5)
    base = gray(base)
    curvature = np.clip(base + detail, 0.0, 1.0)
    write_png16(curv_path, curvature)
    write_png16(maps / "curvature_detail.png", 0.5 + detail)
    print(f"curvature.png: mesh curvature + normal-map detail (gain {args.gain}); "
          f"{100 * (np.abs(detail) > 0.1).mean():.1f} % of texels changed noticeably")
    if mesh_ao.exists() and args.cavity > 0:
        ao = gray(read_image(mesh_ao, size))
        cavity = np.clip(-box(detail, max(1, int(round(3 * texel_scale)))) * 2.0, 0.0, 1.0)
        write_png16(maps / "ambient_occlusion.png", np.clip(ao * (1.0 - args.cavity * cavity), 0.0, 1.0))
        print(f"ambient_occlusion.png: mesh occlusion darkened in normal-map grooves (cavity {args.cavity})")


# ---------------------------------------------------------------- clean normal
def cmd_clean_normal(args) -> None:
    rgb = read_image(Path(args.normal))[..., :3]
    n = rgb * 2.0 - 1.0
    xy = n[..., :2]
    if args.wider:
        # Grain as steep as the form (cast stone, bark, scale) passes any threshold: only its size tells it apart.
        # Slopes are averaged, inside the UV islands, so what is narrower cancels out and what is wider stays.
        inside = coverage(Path(args.maps), n.shape[0]) if args.maps else None
        weight = np.ones(n.shape[:2], np.float32) if inside is None else inside.astype(np.float32)
        slope, r = xy / np.maximum(n[..., 2:3], 0.1) * weight[..., None], max(1, int(round(args.wider * n.shape[0] / 4096)))
        for _ in range(2):
            slope = np.stack([box(slope[..., k], r) for k in (0, 1)], axis=-1)
            weight = box(weight, r)
        slope = slope / np.maximum(weight[..., None], 1e-3) * (weight[..., None] > 1e-3)
        xy = slope / np.sqrt(1.0 + np.sum(slope * slope, axis=-1, keepdims=True))
    m = np.linalg.norm(xy, axis=-1, keepdims=True)
    t = args.threshold if args.threshold is not None else (0.01 if args.wider else 0.1)
    # Soft knee: below t the tilt goes to 0, above 2t it is kept as is. A groove is one shape with two walls: when each
    # texel went by its own tilt, the gentler wall came and went along the groove and its dirt line broke into dashes
    # (Poly Haven's brass pot). So a slope goes by the steepest one within 3 texels, at most 3 times its own.
    near = box(m[..., 0], 1)  # a lone texel of noise is no slope
    reach = max(1, int(round(3 * near.shape[0] / 2048)))
    for _ in range(reach):
        near = np.maximum.reduce([near, *(np.roll(near, step, axis) for axis in (0, 1) for step in (1, -1))])
    near = np.maximum(np.minimum(box(near, reach)[..., None], 3.0 * m), m)
    keep = np.clip((near - t) / t, 0.0, 1.0) ** 2
    xy = xy * keep
    z = np.sqrt(np.clip(1.0 - np.sum(xy * xy, axis=-1, keepdims=True), 0.0, 1.0))
    out = np.concatenate([xy, z], axis=-1)
    out = out / np.maximum(np.linalg.norm(out, axis=-1, keepdims=True), 1e-6)
    write_png16(Path(args.out), out * 0.5 + 0.5)
    print(f"{args.out}: {100 * (near[..., 0] > 2 * t).mean():.1f} % of texels keep their full tilt, "
          f"{100 * (near[..., 0] < t).mean():.1f} % flattened")


# ---------------------------------------------------------------- pieces
def cmd_pieces(args) -> None:
    import vtd_pieces

    maps, out = Path(args.maps), Path(args.out)
    info = json.loads((maps / "mesh_info.json").read_text(encoding="utf-8"))
    normal = read_image(Path(args.normal))[..., :3] * 2.0 - 1.0
    if args.directx:
        normal[..., 1] *= -1.0
    size = normal.shape[0]
    width = args.width / (info["meters_per_px"] * info["bake_size"] / size)
    if width < 5:
        raise SystemExit(f"pieces: {args.width} m is {width:.1f} texels of this texture: too narrow to find")
    islands = island_ids(maps, size) * coverage(maps, size)
    light = srgb_to_lab(read_image(Path(args.colors), size)[..., :3])[..., 0] if args.colors else None
    found = vtd_pieces.read(normal, islands.astype(np.int32), width, light, args.groove, seed=args.seed)
    out.mkdir(parents=True, exist_ok=True)
    for name in ("tone", "specks", "gaps", "streaks"):
        write_gray8(out / f"{name}.png", found[name])
    area = np.bincount(found["pieces"].ravel())[1:]
    print(f"pieces: {len(area)} pieces, half of them over {np.median(area) * (args.width / width) ** 2 * 1e4:.2f} cm2, grooves on "
          f"{100 * (found['gaps'][islands > 0] > 0.5).mean():.1f} % -> {out}")


# ---------------------------------------------------------------- labels
def cmd_labels(args) -> None:
    ref_dir = Path(args.reference)
    probe = read_image(find_map(ref_dir, "basecolor"))
    size = probe.shape[0]
    ref = load_set(ref_dir, size)
    boxes = json.loads(Path(args.boxes).read_text(encoding="utf-8"))
    boxes = boxes.get("boxes", boxes) if isinstance(boxes, dict) else boxes
    lab = srgb_to_lab(ref["basecolor"])
    mask = np.zeros((size, size), np.float32)
    for b in boxes:
        x0, y0, x1, y1 = (int(round(v * size / args.box_size)) for v in (b[:4] if isinstance(b, list) else b["box"]))
        part_lab = lab[y0:y1, x0:x1]
        # The surface the art is printed on: the median of the box's outer ring (draw the box
        # a few texels larger than the sticker). Whatever differs from it is the art.
        ring = np.ones(part_lab.shape[:2], bool)
        ring[3:-3, 3:-3] = False
        surface = np.median(part_lab[ring], axis=0)
        part = np.linalg.norm(part_lab - surface, axis=-1) > args.delta
        if args.skip_metal:  # leave out bare-metal chips (but metal name plates go too)
            part &= ref["metallic"][y0:y1, x0:x1] < 0.5
        mask[y0:y1, x0:x1] = np.maximum(mask[y0:y1, x0:x1], part)
    # Close the letters' small gaps, then soften by one texel.
    mask = (box(mask, 2) > 0.3).astype(np.float32)
    mask = (box(mask, 2) > 0.7).astype(np.float32)
    mask = box(mask, 1)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    Image.fromarray((np.clip(ref["basecolor"], 0, 1) * 255 + 0.5).astype(np.uint8)).save(out / "basecolor.png")
    write_gray8(out / "roughness.png", ref["roughness"])
    write_gray8(out / "metallic.png", ref["metallic"])
    write_gray8(out / "mask.png", mask)
    print(f"labels: {100 * (mask > 0.5).mean():.2f} % of the texture kept from the reference -> {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ids", help="material id map from a reference texture set")
    p.add_argument("reference")
    p.add_argument("maps")
    p.add_argument("--swatches", required=True, help='{"yellow_paint": {"class": "paint", "basecolor": "#9a7726", '
                                                     '"metallic": 0, "roughness": 0.35}, ...}')
    p.add_argument("--size", type=int, default=2048)
    p.add_argument("--island-share", type=float, default=0.55, help="majority that makes an island one region")
    p.add_argument("--split", choices=("class", "any"), default="class",
                   help="islands without a clear majority split per texel only between material classes "
                        "(default), or between any two swatches (before 20/12)")
    p.add_argument("--split-min", type=int, default=2000,
                   help="islands from this many texels merge same-class splits (smaller ones keep them)")
    p.add_argument("--speck", type=int, default=6, help="radius (px) of the vote that removes worn specks")
    p.add_argument("--metal-weight", type=float, default=0.6)
    p.add_argument("--rough-weight", type=float, default=0.15)
    p.add_argument("--keep", action="append", default=[], help="existing material/object patterns to keep")
    p.add_argument("--preview", help="write a color preview of the regions")
    p.set_defaults(func=cmd_ids)

    for name, func in (("measure", cmd_measure), ("compare", cmd_compare)):
        p = sub.add_parser(name)
        if name == "measure":
            p.add_argument("textures")
        else:
            p.add_argument("reference")
            p.add_argument("result")
        p.add_argument("maps")
        p.add_argument("--size", type=int, default=1024)
        p.add_argument("--worn-delta", type=float, default=15.0, help="delta E from the clean color that counts as worn")
        p.add_argument("--covered", action="store_true",
                       help="only the texels on the mesh (coverage.png or island.png); the gutter is padding")
        p.add_argument("--json", action="store_true")
        p.set_defaults(func=func)

    p = sub.add_parser("pad", help="UV padding and coverage.png for maps baked without them")
    p.add_argument("maps")
    p.add_argument("--out", help="write a padded copy of the folder here (default: change it in place)")
    p.add_argument("--margin", type=int, default=MARGIN_PX, help="texels to grow every island by")
    p.set_defaults(func=cmd_pad)

    p = sub.add_parser("detail-curvature")
    p.add_argument("normal")
    p.add_argument("maps")
    p.add_argument("--gain", type=float, default=4.0)
    p.add_argument("--cavity", type=float, default=0.35, help="how much grooves darken the occlusion (0 = leave it)")
    p.add_argument("--directx", action="store_true", help="the normal map is DirectX (green down)")
    p.add_argument("--threshold", type=float, default=0.03, help="detail below this is ignored")
    p.set_defaults(func=cmd_detail_curvature)

    p = sub.add_parser("clean-normal")
    p.add_argument("normal")
    p.add_argument("out")
    p.add_argument("--threshold", type=float, help="tilt (0-1) under which a slope is flattened (default 0.1, 0.01 with --wider)")
    p.add_argument("--wider", type=float, default=0.0, help="keep only shapes wider than this many texels of a 2048 map: rough stone, where grain is as steep as the form")
    p.add_argument("--maps", help="the baked maps folder: --wider then never averages over the border of a UV island")
    p.set_defaults(func=cmd_clean_normal)

    p = sub.add_parser("pieces", help="the strips, bricks or tiles an original normal shows, as masks (vtd_pieces.py)")
    p.add_argument("normal")
    p.add_argument("maps")
    p.add_argument("--width", type=float, required=True, help="of one piece in meters")
    p.add_argument("--colors", help="the original's base color: tone and specks of every piece follow it; without, they are random")
    p.add_argument("--groove", type=float, default=1.0, help="lower when pieces run together, higher when they are cut up")
    p.add_argument("--directx", action="store_true", help="the normal map is DirectX (green down)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_pieces)

    p = sub.add_parser("labels")
    p.add_argument("reference")
    p.add_argument("--boxes", required=True)
    p.add_argument("--box-size", type=int, default=2048, help="texture size the box pixels refer to")
    p.add_argument("--delta", type=float, default=18.0)
    p.add_argument("--skip-metal", action="store_true", help="leave metallic texels out of the art")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_labels)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
