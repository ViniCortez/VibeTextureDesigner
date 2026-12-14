# Props from one photo: five Poly Haven props

A training set for the path most requests take: a mesh and a reference photo, no textures to
copy from. Each prop was textured from its photo with `tools/vtd_prop.py`, then scored with
`vtd_reference.py compare` against the original Poly Haven textures (which the brief never
read). The briefs in this folder are the final versions.

| Prop | Photo only (first brief) | After one correction | Biggest remaining gap |
|---|---|---|---|
| Fire alarm | 107.9 | 44.9 | the original's body carries 60 % worn texels (grime, shading); raised letters' sides |
| Welding cart | 62.6 | 48.1 | the frame's worn share (55 % in the original, 6 % here); brass too dark |
| Small LPG tank | 34.1 | 32.7 | body 1 delta E from the original; valve painted, not metal |
| Ammo box | 112.2 | 96.7 | the original marks every texel metallic (about 50 points alone) and is brown all over |
| Television | 45.7 | 24.7 | front frame worn to metal in the original |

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
- **Some originals are not physical.** The ammo can's metallic map is 1 everywhere, so its
  paint renders as dark metal; VTD keeps paint non-metallic and loses about 50 points there.
