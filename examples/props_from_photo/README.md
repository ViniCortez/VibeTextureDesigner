# Props from one photo: five Poly Haven props

A training set for the path most requests take: a mesh and a reference photo, no textures to
copy from. Each prop was textured from its photo with `tools/vtd_prop.py`, then scored with
`vtd_reference.py compare` against the original Poly Haven textures (which the brief never
read). The briefs in this folder are the final versions.

| Prop | Photo only (first brief) | After one correction | Map comparison, 2K (fine relief gap before/after) | Biggest remaining gap |
|---|---|---|---|---|
| Fire alarm | 107.9 | 44.9 | 45.3 (1.44 / 0.77) | the original's body carries 60 % worn texels (grime, shading); raised letters' sides |
| Welding cart | 62.6 | 48.1 | 26.6 (0.59 / 0.26) | brass too dark; hoses share the frame's color |
| Small LPG tank | 34.1 | 32.7 | 22.0 (2.04 / 1.42) | the original's dented, textured body is still about twice our fine relief |
| Ammo box | 112.2 | 96.7 | 32.2 (0.25 / 0.90) | too much rust and too little olive paint; the original's metallic and roughness files are broken and left out (was 91.2 with them) |
| Television | 45.7 | 24.7 | 24.4 (0.07 / 0.09) | front frame worn to metal in the original |

Score: 0 = same clean colors, roughness, metallic and wear share; 1 delta E = 0.02 roughness =
1 % worn texels. The correction pass used one thing a photo-only job would not have: the
original's color per island, to find which islands the first brief had misread.

## Steps (fire alarm)

```
blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- --mesh fire_alarm_2k.fbx --out fa/maps --island --samples 12
python tools/vtd_prop.py islands fa/maps --out fa/islands
blender -b --factory-startup -P tools/blender/render_preview.py -- --mesh fire_alarm_2k.fbx --textures fa/islands \
    --out fa/isl --orbit 270 --views "" --samples 8
python tools/vtd_prop.py palette ref_photo.png
python tools/vtd_prop.py build examples/props_from_photo/fire_alarm.json fa/maps --out fa/recipe.json
python tools/layer_composite.py fa/recipe.json --out fa/out --size 1024
```

At 1024 the composite takes seconds, so iterate there and render or export at 2048.

## What the set taught VTD

- **Reading parts is the hard step, and the island sheet is how to do it.** Colors and
  condition came out close on the first try; every big miss was an island read wrong (the TV's
  biggest front island is the frame, not the screen; the fire alarm's island beside the white
  panel is red frame; the gas bottle's valve is painted dark, not brass). Number the islands,
  render them from the photo's side and from the back, and check each big one.
- **Many small islands are one part.** Raised letters, rivets and screws: select them together
  by size and place (`{"islands": {"max_share": 0.45, "center": {"depth": [0.86, 1]}}}`).
- **Trust the photo's colors.** The dominant cluster of a front-lit product render was within
  1 to 4 delta E of the albedo (fire alarm, gas bottle, TV case, both cylinders). Brightening
  the ammo can's dark olive made it worse.
- **Printed text is a decal, placed in 3D.** Transcribing the stencil and giving `at`, `normal`
  and `size_m` put "200 CARTRIGES" and "PULL DOWN" on the right island and the right spot at
  the first try, however the UVs were cut.
- **Recesses read dark.** Inner walls and the inside of frames are darker in every set here;
  the brief's `occlusion` (0.3 to 0.6) took the fire alarm from 108 to 50 with nothing else.
- **Relief follows the author, not the texel size.** The toolbox (0.54 mm texels) wanted half
  the library relief, the fire alarm (0.13 mm) three to eight times more. Matching the bump
  number exactly (8x) looked hammered in the render; 3x reads like the original's molded
  plastic. Default 1, tune with a reference.
- **Glossy plastic starts at roughness 0.1**: the material's own variation and the wear bring
  it to the 0.15-0.3 the original reads. The welding cart's paint and the ammo can are matte
  (0.55-0.8): read gloss from the photo's highlights.
- **Some downloads are broken.** The ammo can's metallic and roughness EXRs decode to 1.0
  everywhere (10 KB each, a placeholder), so the original rendered as black matte metal and
  cost about 60 points that were never VTD's. The tools now flag and leave out such maps;
  the ammo can scores 32.2 without them.

## Second pass: compared map against map

Vini's review: chip masks cut hard, no paint change near exposed metal, no gradient or noise
in edge wear, wrong microsurface, a low-res look. Comparing VTD's maps with Poly Haven's at a
chip edge and on flat paint (ring profiles around the exposed metal, per-region fine-detail
stats) showed why, and each finding is now a rule:

- **Exposed metal is torn paint.** Poly Haven's worn zones have a fractal, ragged outline with
  paint islands left inside; VTD drew round spots. The chips in library/conditions.json are now
  curvature times a multi-octave noise, warped and finely broken up. Welding cart 48 to 27.
- **A transition, not a cut.** Metallic fades 2 to 10 mm past the chip as grains of metal; the
  paint within 5 to 15 mm is darker and greyer. New layer key `halo` (tools/layer_composite.py).
- **Bare steel, not rust, on worn paint.** Worn chips now expose mid-grey steel; rust stays a
  layer of its own. LPG tank 38 to 22.
- **Flat surfaces are never flat.** The originals carry 2 to 4 times the fine color and
  roughness variation of a clean fill. vtd_prop now adds `grain` (library/microsurface.json) to
  every base material, and `"finish"` (smooth, satin, textured, rough) sets its relief.
- **Smooth objects stay smooth.** The TV and the ammo can are smooth in the original (fine
  relief 0.1-0.3): `"finish": "smooth"` and `"relief": 0.3`. TV fine relief gap 0.42 to 0.09.
- **Chips follow the object, not only the curvature.** The LPG collar's thin walls read as
  edge everywhere and came out bare; the original keeps it painted, so its brief keeps chips
  below 70 % of the height. A general "only edges sharper than their surroundings" rule broke
  the cart, whose thin tubes really are worn across, so this stays a per-object call.
- **Compare and render at 2048.** At 1024 none of the above shows.

## Comparison renders: same lighting

Renders of original and VTD now use `render_preview.py --compare` on both sides (courtyard HDRI
2.5, sun 1.2). The other four props were already lit alike (object brightness within 10 %); the
dark Poly Haven side was the ammo can's broken maps, not the light.

## Third pass: feedback that must never come back

Vini's third review (15/12): the fire alarm's microsurface got worse, the TV had rust it never
had, blur was visible, grime was in the wrong places (LPG), the ammo can's color and rust were
off, the cart's hubcaps were brown instead of grey metal, the masks over-damaged, and screens
need roughness-only imperfections. The main ask: feedback already given must never return.
So every rule is now an automatic check, `tools/vtd_check.py` (see the skill's "Feedback rules"):

```
python3 tools/vtd_check.py <recipe.json> <out> --maps <baked maps> --ref <original maps>
```

What changed in the tools:

- **Fine relief at 1 texel.** Measured per band (1, 2-3, 4-8, 9-24 texels), Poly Haven's relief
  sits at 1 texel; VTD's old speckle put it at 2-8 (orange peel, blur). New grunge
  `texel_grain`; per part numeric `"finish"`, `"relief"` (multiplier, 0 = flat) and `"mottle"`.
- **Damage only from the reference.** Per effect wear amounts (`"wear": {"rust_edges": 0}`),
  per part wear overrides. The TV now has dust and no rust.
- **Roughness-only imperfections** (library/imperfections.json): edge dust, smudges,
  fingerprints, specks, hairline scratches, water spots, per part with `"imperfections"`.
- **Grime by the reference's height profile** (`where` bands with `"and"`), fixed upper bound.
- **Metal parts the original paints flat go in as fills** (`class: metal`), so no brushed grain.

| Prop | Round 2 | Round 3 | Checks failed |
|---|---|---|---|
| TV | 24.4 | 16.3 | 1 of 44 (bezel color noise, marginal) |
| LPG tank | 22.0 | 24.5 | 0 of 29 |
| Welding cart | 26.6 | 29.0 | 3 of 50 (regulator islands mix brass and dials) |
| Fire alarm | 45.3 | 59.5 | 2 of 38 (letters noise marginal) |
| Ammo can | 32.2 | 37.6 | 5 of 22 (its Poly Haven maps are broken) |

The fire alarm's score went up while its relief now matches the original band by band: the
score is dominated by the original's 60 % "worn" shading. The ammo can follows the Poly Haven
photo (dark olive, rusty edges); its texture set is orange and its roughness and metallic are
all white, so its score against that set means little.

## Fourth pass: the fire alarm's lever, map by map

Vini (15/12): the PULL DOWN lever got worse. Read against the original's maps it had four
faults, each now a rule and a check (skill rules 13-17):

- **Roughness 0.35 and blotchy; the original is an even 0.14.** The plastic material's dull
  patches, smudges and scuffs are now params (`dull`, `smudge`, `scuffs`), near 0 for glossy
  molded parts. Check: roughness level and spread per part.
- **No arrow, letters the wrong size.** Decals take `"text_m": [width, cap height]` measured on
  the original and `"shape": "arrow"`. Check: colored printed marks per part.
- **Flat letters and edges.** `bake_mesh_maps.py --bevel-radius` bakes Cycles' Bevel node into
  `bevel_normal.png` (rounded hard edges, what a high-poly bake gives), used as the base normal;
  decals take `"height"` and `"bevel_px"` for embossed print. Check: molded relief per part.
- **Dark red blotches in the recess.** The occlusion layer had crisp grain on a 12-sample AO.
  Occlusion is now smooth shading (crisp 0) on a 64-sample AO, and the slot and the sides of the
  raised letters, dark grey in the original, are their own part. Check: occlusion crisp 0.

Lever: 21.3 -> 5.1. Fire alarm: 59.5 -> 50.1. The new checks, run on the whole set, also moved
the LPG tank (valve is dark rough plastic in the original, occlusion lighter: 24.5 -> 20.7) and
the cart (tyres, hubs and gauge glass roughness: 29.0 -> 28.2); the TV and the cabinet got bevels.

| Prop | Round 3 | Round 4 | Checks failed |
|---|---|---|---|
| Fire alarm | 59.5 | 50.1 | 2 of 57 (back grime profile; red faces inside mixed dark islands) |
| LPG tank | 24.5 | 20.7 | 0 of 33 |
| Welding cart | 29.0 | 28.2 | 3 of 65 (same as round 3) |
| TV | 16.3 | 16.2 | 2 of 60 (new: speaker grille perforations, frame bevels wider in the original) |
| Cabinet | 18.6 | 18.5 | 3 of 45 (same as round 3) |
| Ammo can | 37.6 | 37.6 | 7 of 25 (its Poly Haven maps are broken) |

## Painted wooden cabinet: paint peeling off wood

Poly Haven's painted_wooden_cabinet, brief `painted_wooden_cabinet.json`. Paint on wood peels
unlike paint on metal: a crisp edge, flakes stretched along the grain, peeling at board edges,
around hardware and on the plinth, panel centres clean. New pieces:

- `maps/grain_dir.png` (vtd_prop build): per board, the grain direction, from the long side of
  each island face in UV (split by face and by part), blended along board edges.
- `maps/fold_edge.png`: folds of the surface inside an island. An island wraps round the
  edge of a board, so island borders miss the front edges; the curvature bake saturated on
  the doors and drawers (separate small objects) and is off for this prop.
- Grunge `peel` (squashed fbm along the grain) and mask preset `peel_wood`.
- `wood_varnished`: `streaks` (long fine lines along the grain), `figure`, `fibers`, `tone`.
  `plaster_painted`: `cracks` and `specks` (cracks 0 for paint on wood).

Score 25.8 at the first try, 18.6 now; peeled share 15 % of the paint, like the original.
Not reproduced: the original's normal map carries a high-poly bake (panel bevels) that the
low-poly FBX alone cannot give, and its top's front edge is painted.

## Round 6: photo-only review, eye rest, subtle edges, shelf-top dirt

Feedback: photo-only still off, shelf-top stains wrong, the rack's green frame better in V1
than V2, edges always too marked, uniform lines with no breakup and no eye rest. New rules
22 to 27 in `skills/vtd-texturing/SKILL.md`, checks 15 to 18 in `tools/vtd_check.py`, and
`docs/texturing_concepts.md` (research notes with sources).

- Eye rest: a `rest` layer (two noise scales) calms wear and grime in about 35 % of each
  part; decals, chips and rust stay crisp. Check 15 compares calm-zone contrast to the original.
- Edge wear: thin, broken, AO-protected, opacity about 0.3 to 0.35. Checks 16 (gaps and
  variation along the edge) and 17 (edge contrast like the original, or subtle without one).
- Shelf tops: `rim_dirt` preset (dirt collects at the rims and corners), ground dirt reach
  20 to 40 cm, faint stains, weaker pits. Check 18.
- Green frame: V2 had been tuned toward the compare score with a wrong shape (wide bare
  patches). Rule 25: never chase the score with the wrong shape. V2 now has thin bare folds.
- Palette prints a gloss hint per cluster read from the photo's highlights (rule 26).

Rack at 2K: photo-only 41.0 -> 30.8 (1 of 38 checks fail), from textures 16.4 (4 of 109).
Earlier props, same photo briefs with the new tools, 1024 px (score, checks failed vs original):

| Prop | Before | After |
|---|---|---|
| Fire alarm | 43.6, 18 of 77 | 43.5, 12 of 77 |
| LPG tank | 22.5, 11 of 41 | 12.3, 6 of 41 |
| Ammo can | 31.0, 11 of 27 | 32.4, 9 of 26 |
| Welding cart | 26.9, 18 of 80 | 28.8, 10 of 77 |
| TV | 23.4, 20 of 72 | 23.4, 12 of 69 |

Still different: the briefs themselves were not re-read, so a wrong read (the ammo can's rust
share) stays wrong; eye rest on small metal parts (LPG valve, cart brass); roughness of very
light colours cannot be read from a photo; the compare score depends on the resolution.
