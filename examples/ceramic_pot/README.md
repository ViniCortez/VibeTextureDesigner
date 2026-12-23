# Glazed ceramic pot (automatic training round, 21/12)

Poly Haven's CC0 [`ceramic_pot`](https://polyhaven.com/a/ceramic_pot): a lidded stoneware pot,
66 cm across the handles, with an aged beige glaze on the body, a brown glazed neck, a lustre
glaze on the lid and knob, and a dark bottom (8 UV islands). VTD had no ceramic material; this
round added `ceramic_glazed` (rule 50 in skills/vtd-texturing). Textured twice and scored against
its own Poly Haven textures:

- **Photo only** (`brief_photo.json`): the mesh plus one render of the original under the neutral
  HDRI as the photo; colors from `vtd_prop.py palette`, parts from the island sheet.
- **Original textures as the target** (`brief_reference.json`): the original's shape detail
  (`clean-normal`, `detail-curvature`) and its colors, the body's from its calm lower band.

| | Main before this round (plastic stand-in) | Now |
|---|---|---|
| Photo only | 45.1 | 32.8 |
| Original textures as the target | 41.4 | 26.6 |

Score: `vtd_reference.py compare ref tex maps_ref --covered`, regions from `swatches.json`.
`vtd_check` with `--ref`: 71/71 (photo) and 85/85; the stand-in failed 10 of 77.
`vtd_compare.py review`: 125 critical lines for the stand-in, 80 now.

## Steps

```bash
# model and 2K maps from api.polyhaven.com/files/ceramic_pot (gltf 2k; Diffuse, Rough, Metal, nor_gl as PNG)
blender -b --factory-startup -P ../../tools/blender/convert_textures.py -- src ref
blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh model/ceramic_pot_2k.gltf \
    --out maps --size 2048 --island --bevel-radius 0.002 --curvature-distance 0.004 --samples 12 \
    --only curvature --only position --only world_space_normals --only bevel_normal
blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh model/ceramic_pot_2k.gltf \
    --out maps --size 2048 --island --ao-distance 0.08 --ao-far 0.7 --samples 48 \
    --only ambient_occlusion --only ambient_occlusion_far --only island --only material_id
python ../../tools/vtd_reference.py ids ref maps_ref --swatches swatches.json   # the ruler
python ../../tools/vtd_prop.py build brief_photo.json maps_photo --out recipe_photo.json
python ../../tools/vtd_reference.py clean-normal ref/normal.png clean_normal.png --threshold 0.12
python ../../tools/vtd_reference.py detail-curvature clean_normal.png maps_B
python ../../tools/vtd_prop.py build brief_reference.json maps_B --out recipe.json
python ../../tools/layer_composite.py recipe.json --out tex --save-masks
python ../../tools/vtd_check.py recipe.json tex --maps maps_B --ref ref
python ../../tools/vtd_reference.py compare ref tex maps_ref --covered
```

Islands: 2 body, 4 and 6 handles, 8 neck (with the lid flange's underside), 7 lid, 5 knob,
3 bottom, 1 foot ring.

## What this round taught VTD (rule 50)

- **A ceramic material.** `ceramic_glazed`, class `ceramic` (material_rules: no chips, no rust,
  metallic allowed for lustre). `defaults` weighs material words double, so a "glazed ceramic
  pot" is pottery and not brass cookware.
- **The glaze varies by how it flowed.** Fine vertical runs, darker pooling in the occluded steps
  (a horizontal ring at the foot of the neck), paler breaks on rims, throwing rings; relative
  tints, so a dark glaze keeps the same contrast as a pale one.
- **Stains come from above.** Seepage stains follow the part's own height
  (`"height"` with `"per": "part"`): the original's body is L* 62 low and 46 high.
- **Sheltered faces darken.** `"underside"` (the lid flange's underside, L* 11-18) and
  `"interior"` for ceramic parts (the inside of the handle loops, 20 L* darker).
- **Check 28:** the color detail runs the way the original's does (rings vs runs).

## What still differs

- The lid rim and the handle ends carry a reactive glaze with teal, orange and red speckles in the
  original; VTD has no multi-color speckle yet, so those read plain.
- The neck's large bands: the original is two-toned (a light band in the middle, dark at its foot
  and under the flange); VTD gets the foot ring and the flange but keeps the middle one tone
  (worn share 0.07 against 0.40).
- The bottom's black drip streaks (rarely seen) are missing; its score stays the worst region.
- Photo only: the photo's lighting makes the neck, lid and bottom 6-15 delta E lighter than the
  albedo.
