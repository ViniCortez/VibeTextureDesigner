# Leather and fabric

Classes `leather` and `fabric`, material `leather`. Rule 52 (Poly Haven `Ottoman_01`, 22/12), rule 58 for folds.
Parameters: `library/materials/README.md`. Worked example: `examples/ottoman`.

```json
{"object": "leather ottoman", "condition": "light",
 "parts": [{"name": "leather", "material": "leather", "color": "#2d2623", "roughness": 0.4},
           {"name": "bottom", "textures": "scan:plywood", "class": "wood", "tile": 1.8, "where": {"islands": [30]}}],
 "stitches": [{"islands": [2, 3, 4, 5], "inset_mm": 5, "along": ["x", "depth"], "color": "#7a6e68", "width_mm": 1.0, "roughness": 0.42}]}
```

## The grain is a network of crevices

- Slightly raised cells with narrow crevices between them. The crevices are **paler** (the finish cracks
  open there) and rougher: 2-3 texels wide at 2K, about 12 % of the surface. Cells are rounded and uneven
  in size, never a grid.
- Color detail under 9 texels is 2.4 L* on a hide of L* 15, and the large tone hardly moves (0.4 over 30
  texels). Big clouds of tone are wrong.
- Keep the crevices broken and faint in color, so that they stop along their length. A pale outline
  round every cell matched the statistics and still rendered as crackle glaze.
- The relief is real but small: strongest at one texel, falling after. Too much at 2-8 texels looks like
  stone.

## Gloss follows use

The hide is 0.40 where it is seen, sat on and wiped, and 0.74 in the gaps between the tiers and under the
overhangs, with the same color. The material's `sheltered` layer does it, so the build does not add it
again. Check 30: sheltered minus open within 0.12 of the reference's (the plastic stand-in: 0.00
against +0.34). When the large gloss follows the shape more than the reference's (check 34), lower
`exposure`.

## A dark color in a photo is mostly sheen

Every non-metal adds a colorless sheen of 4-5 %, and on a dark hide that is most of the light. The original
(#2c2521) rendered as #433f3d; taking that color made the leather 14 delta E too light. `vtd_prop.py palette`
prints `albedo ~` for clusters under L* 45 (`--sheen`, default 0.03): #2d2623 here. The same holds for any black
plastic, rubber or cloth. Highlights of a dark satin surface stay under L* 72, so it is not matte.

## Folds and creases (rule 58)

A cushion has wide soft folds and side creases, and calm between them; in low light a hide without them
looks inflated. The condition draws `folds`. With the original's normal map they are already in the
base normal and stay off.

## Seams carry thread

- `"stitches"`: rows of dashed thread along island borders (`"islands"`, `"inset_mm"`, `"along"` for the long sides
  only) or across a panel (`"band"`). `"stitch_mm"` 6-7, `"gap_mm"` 3, `"width_mm"` 1.0.
- The thread is a grey #7a6e68 at roughness 0.42. A white one read as a decorative contrast stitch.
- Welts and piping rub paler (`edge_wear`).

## What is under the upholstery

A board is wood in a leather wrap: a wood scan for the board, and a leather part for the band round its edge with
`"where": {"islands": [30], "and": {"map": {"name": "island_edge", "above": 0.72}}}`. The build writes `island_edge.png` before
the parts, so a part can use it. Small feet are plastic or painted wood, not leather.

## Fabric

There is no fabric material. Use a scan with `"class": "fabric"` (`scan:denim_fabric` is 0.1 m wide, `scan:fabric_pattern_05` 0.5,
`scan:dirty_carpet` 0.6), the weave at its real size, and the same rules: matte, faded where light falls, paler
where rubbed, no scratches.
