#!/usr/bin/env python3
"""vtd_border: what happens where two surfaces meet (rust and steel, a chip and its paint, a stain and the stone).

    python tools/vtd_border.py ref maps_ref                      the borders of a texture folder, per part
    python tools/vtd_border.py ref maps_ref --result textures    beside those of a build
    python tools/vtd_border.py folder --mm 0.49                  a flat scan, 0.49 mm per texel of a 2048 map

A real border is seldom a cut. Each side changes before it gets there, over 1-8 mm, in two ways:

  fade     it goes towards the other side: the steel beside rust is stained, the paint beside a chip has thinned
  line     it goes somewhere neither side is: rust is lighter and yellower in its last millimeters than in
           its heart, wet clay leaves a pale tide line

Per part the texels are split into the two tones that divide them best, and the mean color at 1, 2, ... texels
from the border is compared with the same patch farther in (9-30 texels). `fade` is the share of the way to the
other tone, `line` the rest of the change (L*, a*, b*). Rule 65 and check 43 use it.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_morph  # noqa: E402
from vtd_reference import material_ids, read_image, region_names, srgb_to_lab  # noqa: E402

RINGS = ((1, 2), (2, 3), (3, 4.5), (4.5, 7), (7, 10))  # texels of a 2048 map from the border
NEAR = slice(1, 3)  # the rings that tell a border with a transition from a cut
WEIGHT = np.array([0.6, 1.0, 1.0], np.float32)  # shade counts less than hue: most parts hold light and shadow


def two_tones(lab: np.ndarray, sel: np.ndarray) -> tuple | None:
    """(True on the more colored tone, both tones as (2, 3) L*a*b*, the grayer first); None where one tone is all there is."""
    smooth = np.stack([vtd_morph.gaussian_filter(lab[..., i].astype(np.float32), lab.shape[0] / 2048.0) for i in range(3)], -1) * WEIGHT
    points = smooth[sel]
    if len(points) < 1000:
        return None
    points = points[np.random.default_rng(0).choice(len(points), min(len(points), 40000), False)]
    order = np.argsort(points[:, 1:].sum(1))
    tones = np.stack([points[order[len(order) // 10]], points[order[-len(order) // 10]]])
    for _ in range(25):
        side = np.linalg.norm(points[:, None] - tones[None], axis=2).argmin(1)
        tones = np.stack([points[side == i].mean(0) if (side == i).any() else tones[i] for i in (0, 1)])
    if np.linalg.norm(tones[1] - tones[0]) < 9.0:
        return None
    colored = np.linalg.norm(smooth - tones[1], axis=-1) < np.linalg.norm(smooth - tones[0], axis=-1)
    return colored, tones / WEIGHT


def borders(lab: np.ndarray, sel: np.ndarray, valid: np.ndarray | None = None) -> dict:
    """{"colored" | "gray": (fade per ring, line per ring as (rings, 3), texels)} for both sides of the border between the two
    tones of a part; a side whose patches are all too thin to have an inside is left out."""
    valid, scale = np.ones(sel.shape, bool) if valid is None else valid, lab.shape[0] / 2048.0
    found = two_tones(lab, sel)
    if found is None:
        return {}
    colored, tones = found
    out, thick, blur = {}, max(1, round(3 * scale)), 9.0 * scale
    for name, here, away in (("colored", colored, tones[0] - tones[1]), ("gray", ~colored, tones[1] - tones[0])):
        gap = float(np.linalg.norm(away))
        away = away / gap
        side = vtd_morph.binary_opening(here & valid, thick)
        other = vtd_morph.binary_opening(~here & valid, max(1, round(2 * scale)))
        if not other.any():
            continue
        distance = vtd_morph.distance_transform_edt(~other) / scale
        side &= sel
        inner = side & (distance >= 9) & (distance < 30)
        if inner.sum() < 800 * scale * scale:
            continue
        weight = vtd_morph.gaussian_filter(inner.astype(np.float32), blur)
        near = side & (weight > 0.06)
        change = np.stack([lab[..., i] - vtd_morph.gaussian_filter((lab[..., i] * inner).astype(np.float32), blur) / np.maximum(weight, 1e-4)
                           for i in range(3)], -1)
        fades, lines = [], []
        for low, high in RINGS:
            ring = near & (distance >= low) & (distance < high)
            if ring.sum() < 200 * scale:
                fades, lines = fades + [np.nan], lines + [np.full(3, np.nan)]
                continue
            mean = change[ring].mean(0)
            along = max(float(mean @ away), 0.0)
            fades, lines = fades + [along / gap], lines + [mean - along * away]
        out[name] = (np.array(fades), np.array(lines), int((near & (distance < 10)).sum()))
    return out


def haze(lab: np.ndarray, sel: np.ndarray, valid: np.ndarray | None = None) -> tuple | None:
    """How a cloud of dirt or oxide ends (rule 66, check 44): (share of it that is neither one tone nor the other over a dozen texels,
    how strongly single specks of both stand there). An airbrushed cloud has the first alone, a torn outline neither."""
    valid, scale = np.ones(sel.shape, bool) if valid is None else valid, lab.shape[0] / 2048.0
    found = two_tones(lab, sel)
    if found is None:
        return None
    tones = found[1]
    away = tones[1] - tones[0]
    t = np.clip((lab - tones[0]) @ away / float(away @ away), 0.0, 1.0).astype(np.float32)
    mean = lambda width: vtd_morph.gaussian_filter(np.where(valid, t, 0.0).astype(np.float32), width) / np.maximum(  # noqa: E731
        vtd_morph.gaussian_filter(valid.astype(np.float32), width), 1e-3)
    wide = mean(6.0 * scale)
    passing, deep = sel & (wide > 0.25) & (wide < 0.75), sel & (wide >= 0.75)
    if passing.sum() < 2000 * scale * scale:
        return None
    return float(passing.sum() / (passing.sum() + deep.sum())), float((t - mean(max(1.5 * scale, 1.0)))[passing].std())


def describe(side: tuple) -> str:
    fades, lines, count = side
    return f"fade {' '.join(f'{v:4.2f}' for v in fades)}   line " + "  ".join(f"{l:+.1f} {a:+.1f} {b:+.1f}" for l, a, b in lines) + f"   ({count} texels)"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("maps", type=Path, nargs="?", help="baked maps: coverage.png and material_id.png")
    parser.add_argument("--result", type=Path, help="a build to measure beside it")
    parser.add_argument("--mm", type=float, help="millimeters per texel of a 2048 map (else from the maps)")
    parser.add_argument("--size", type=int, default=2048)
    args = parser.parse_args()
    from vtd_image import mesh_info
    parts, valid = {"all": np.ones((args.size, args.size), bool)}, None
    if args.maps:
        valid = read_image(args.maps / "coverage.png", args.size)[..., 0] > 0.5
        parts = {"all": valid}
        if (args.maps / "material_id.png").is_file():
            ids, entries = material_ids(args.maps, args.size)
            names = region_names(entries)
            parts = {names[e["id"]]: (ids == e["id"]) & valid for e in entries}
        args.mm = args.mm or 1000.0 * float((mesh_info(args.maps) or {}).get("meters_per_px", 0.0)) or None
    print("rings", " ".join(f"{(a + b) / 2 * (args.mm or 1):.1f}" for a, b in RINGS), "mm from the border" if args.mm else "texels from the border")
    for folder in [args.folder] + [args.result] * bool(args.result):
        path = next(p for p in (folder / "basecolor.png", folder / "basecolor.jpg") if p.is_file())
        lab = srgb_to_lab(read_image(path, args.size)[..., :3])
        for name, sel in parts.items():
            sides = borders(lab, sel, valid)
            print(f"{folder.name} {name}:" + (" one tone" if not sides else ""))
            if (cloud := haze(lab, sel, valid)) is not None:
                print(f"   {cloud[0]:.2f} of the marks lie between the two tones, with specks of {cloud[1]:.2f}")
            for side, found in sides.items():
                print(f"   {side:8s}{describe(found)}")


if __name__ == "__main__":
    main()
