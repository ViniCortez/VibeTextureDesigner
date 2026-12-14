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
/tmp/bpyenv/bin/python tools/blender/bake_mesh_maps.py -- --mesh fire_alarm_2k.fbx --out fa/maps --island --samples 12
python tools/vtd_prop.py islands fa/maps --out fa/islands
/tmp/bpyenv/bin/python tools/blender/render_preview.py -- --mesh fire_alarm_2k.fbx --textures fa/islands \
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
