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

- On the scan it is L* 60 (#a58d5f on the sides): paper mottle, pale and dark fibre flecks, grain down to the texel.
- **Calm board, small detail.** Judge the typical 5 cm of an open face, not the whole part: dents and folds raise the average,
  and a material tuned to it looks dirty. On the scan an open face varies by 0.8 L* at the finest size, 0.5-0.7 L* at 5-17
  texels and 0.2-0.6 L* above. Check 29: the color detail under 9 texels reaches 0.6 of the reference's.
- Big soft clouds and long fibre streaks read as a smeared, dirty, felt-like board. Dark speckle at strong
  contrast reads as sandstone, **even when the statistics match**.
- **Warm is not dark.** Kraft is warmer here and yellower there at the same lightness. Patches that are darker and more orange
  at once read as rust.
- **Kraft color from a photo.** Take about 0.02 (linear) off each channel first: sheen makes kraft paler, greyer and redder.
- **Satin, not chalk.** Roughness 0.56-0.62; tooth and faint flutes are the material's, creases and wrinkles are wear layers.
- **Light fades the faces turned up**: chroma 19 on top, 26-29 on the sides, and 1-2 L* paler. Take the clean
  color from the sides, not from the median of the whole box.
- **Each side has its own tone** (one side 5 L* darker and redder). `exposure` draws a little of it. For the rest one soft
  `fade` layer per side, by world normal, faded out before the corner with the position map; without that the corner shows a
  hard line and a dent takes the tone of the next side.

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
`map:curvature_wide` is for. Where a rim was crushed most the top paper is torn off (`rim_torn`: crumpled grey
pulp, a step lower) and the board is open in the middle of the worst tears (`rim_hole`).

**The damage a photo shows is part of the object.** A torn corner, a gap between the flaps, a crack, loose shreds
of tape: the condition cannot know them, and without them the render looks cleaner than the photo. Trace each with
the mask source `line` (points in 0-1 of the box, one width per point), widest where it gapes:

```json
{"name": "gap", "effect": "wear", "rules": false, "intensity": false, "soften": false, "fill": {"basecolor": "#14110e", "roughness": 0.95},
 "mask": {"source": "line", "points": [[0.55, 0.97, 0.09], [0.53, 0.86, 0.5], [0.51, 0.93, 0.9]], "width_m": [0.003, 0.02, 0.003], "ragged": 0.2}}
```

A tear is two of them: crumpled paper (an `adjust` with `relief`, `step_mm` -0.5 and a `detail` of noise 1 cm wide and
long along the edge) and a narrower one, nearly black, cut by a noise so that ridges of paper stand in it. The gap
between two flaps is nearly black down to its walls: brown walls read as a groove.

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

## A printed label, and the can under it (rule 74)

Food and paint cans, jars, bottles, crates. The picture's outline is the shape of the paper and its colors are the ink; white is bare paper.

```json
{"object": "rusty paint can", "condition": "worn",
 "parts": [{"name": "body", "material": "tin_rusted"},
           {"name": "rim", "material": "tin_rusted", "params": {"chalk": 0.3}, "where": {"islands": [2]}},
           {"name": "label", "material": "paper_label", "params": {"stain": 0.45},
            "label": {"image": "label.png", "at": [0.94, 0.36, 0.72], "wrap": [0.5, 0, 0.5], "size_m": [0.31, 0.10]}}]}
```

- **The picture:** draw it with its words, flat and new, at twice the texels it gets. Read place and size from the photo, or `vtd_decals.py locate` on a texel of its middle. A torn
  top layer shows the white inside of the paper: paint the tear white in the picture, with a ragged edge, and rust stains it like the rest.
- **The passage, measured on an old can.** From the outline of a stain outward: L* 74 and b* 21 at it, white (L* 86, b* 7) 2 mm away. Inward: 66 with b* 28 after 0.7 mm, 61 and a*
  7 after 1.2, 52 with a* 12 after 3. The yellowest place (b* 32 to 39) is at L* 64 to 76, twice as yellow as brown mixed with white.
- **Ink.** Blue over a stain goes from L* 41, b* -19 to L* 40, b* 2: olive, no lighter and no browner. Black stays black. White letters are bare paper and go orange.
- **Gloss.** Paper 0.44, stained 0.33, ink 0.31: the varnish of the label is still there. Matte stains read as dirt lying on it.
- **Where it comes from:** the can rusts from the edges of the paper inward (`creep`) and in patches a few centimeters wide, with round spots of 3 to 8 mm around them. A coarse hand-drawn mask of
  the patches in the photo is enough for `stain_where`; a second picture as `{"source": "decal", ...}` with the same place carries it.
- **The can:** `tin_rusted`. What is left of the tin is lacy (32 % of the sheet, L* 54 to 69), the rust between 42; ochre where they meet. Rolled rims are crusted pale where they stand proud.
- **With the original's textures:** `cockle` 0 and `crumbs` 0, `stain_where`, `tin_where` and `chalk_where` made from its color and metallic, `follow` 9. Leave the print out of the
  stain mask (fill it from the paper beside it), or every word becomes a stain.
- What fills an open can, a pot or a planter is `soil` (stone.md).
