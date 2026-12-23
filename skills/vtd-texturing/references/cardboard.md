# Cardboard, tape and paper

Class `paper`, materials `cardboard` and `packing_tape`. Rules 51 and 58 (Poly Haven `cardboard_box_01`, 21/12).
Parameters: `library/materials/README.md`. Worked example: `examples/cardboard_box`.

```json
{"object": "old cardboard shipping box", "condition": "used",
 "parts": [{"name": "kraft", "material": "cardboard", "color": "#a78a60", "roughness": 0.6},
           {"name": "tape", "material": "packing_tape", "color": "#9d8459", "roughness": 0.45,
            "where": {"band": {"axis": "x", "at": 0.5, "width_m": 0.05, "along": {"axis": "up", "min": 0.8, "max": 1.0}}}},
           {"name": "strap", "material": "packing_tape", "color": "#b2b0a6", "roughness": 0.55, "params": {"wrinkles": 0, "air": 0},
            "where": {"band": {"axis": "up", "at": 0.48, "width_m": 0.013, "ragged_m": 0.0002}}}]}
```

## Kraft: an even board, its detail drawn small

- On the scan it is L* 60 (#a58d5f on the sides) with a spread of 3.6 under 9 texels: paper mottle of 2-15 mm,
  pale and dark fibre flecks (about 3 % each), grain down to the texel, and only a faint large tone.
- Big soft clouds and long fibre streaks read as a smeared, dirty, felt-like board. Dark speckle at strong
  contrast reads as sandstone, **even when the statistics match**. Check 29: the color detail under 9
  texels reaches 0.6 of the reference's (the old material 0.54).
- Satin, not chalk: roughness 0.56-0.62, and even (within 0.01 on one face).
- **Light fades the faces turned up**: chroma 19 on top, 26-29 on the sides, and 1-2 L* paler. Take the clean
  color from the sides, not from the median of the whole box.
- Each face has a shade of its own (one side 5 L* darker and redder). `exposure` draws a little of it.

## Relief is creases, not bumps (rule 58)

A box seen in low light has a few long creases parallel to its edges, short wrinkles packed along the
edges, crushed corners, and calm between. Ours was covered in small round bumps of the same energy
and read as felt, though every number of check 32 fit. So look at `low_light.jpg`.

- The condition draws `creases` and `wrinkles` (more with age). They stay off when the brief gives a `base_normal`,
  because the original's normal map already has them.
- Folds are thin and warm-dark; at a width of 4 texels they read as smudges, at 2 as folds.

## Edges: paler, greyer, frayed

Convex edges are crushed: paler, rougher, greyer, with many pale and dark crumbs. `edge_wear` draws them, on
rounded corners too. A baked curvature of 2-4 mm does not see a rounded corner at all; that is what
`map:curvature_wide` is for.

## Tape and straps are parts with a hard outline

- They are sheets lying on the board, not dirt, so a crisp outline is right (only dirt fades). Tape: #9b8562,
  3.5 L* below the board, roughness 0.41-0.49, the board's cockle showing through.
- `"band"` lays a strip across the object in 3D: straight along its length, with a slight waver and torn ends.
  `ragged_m` near 0 for plastic. A torn seam is a dark narrow band.
- With the original's textures take tape, strap and tear from it: roughness under 0.5, pale long runs of low
  chroma, L* under 32.

## Wear

No chips, no scratches, no metal, no rust but run-off from something above. Stains and dirt soak in, so
their edges are soft; water leaves a darker rim. Printed marks are decals under the wear.
