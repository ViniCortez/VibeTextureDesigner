# Leather ottoman (automatic training round, 22/12)

Poly Haven's CC0 [`Ottoman_01`](https://polyhaven.com/a/Ottoman_01): a footstool of three stacked
cushioned tiers, 88 x 62 x 62 cm, in dark brown pebble-grain upholstery leather, with stitched
seams, short black feet and a wooden board underneath whose edges are wrapped in the leather.
VTD had no leather; this round added the `leather` material and class, the `pebble` grunge,
stitches along seams, a sheen-free albedo in `vtd_prop.py palette` and check 30 (rule 52 in
skills/vtd-texturing). Textured twice and scored against its own Poly Haven textures:

- **Photo only** (`brief_photo.json`): the mesh plus renders of the original under the neutral
  HDRI (hero and top) as the photos; the leather color from palette's `albedo ~` column, the
  seams placed from the photo, the bottom board (never in the photo) a plywood scan.
- **Original textures as the target** (`brief_reference.json`): the original's shape detail
  (`clean-normal`, `detail-curvature`), its colors and its stitches (`stitch_mask_ref.png`).

| | Before this round (plastic stand-in) | Now |
|---|---|---|
| Photo only | 20.7 | 4.3 |
| Original textures as the target | 7.1 | 3.4 |

Score: `vtd_reference.py compare ref tex maps_ref --covered` with the regions of `ref_masks.py`
(leather on the open faces, leather in the gaps, wood, feet). "Before" is the same brief with the
code of the branch this round started from: the leather as `plastic` (what `defaults` gave), in
the photo-only case with the palette's color (#433f3d) and gloss hint (matte, 0.7).
`vtd_check` with `--ref`: photo only 4 failed of 81 (12 before), original textures 3 of 80 (7
before); what is left is on the black feet (1 % of the texture, whose reference detail is JPEG
noise), on the bottom board the photos never show and on pale clouds where the board meets
its leather wrap.

## Steps

```bash
# model and 2K maps from api.polyhaven.com/files/Ottoman_01 (gltf 2k; Diffuse, Rough, Metal, nor_gl as PNG; metal is all 0)
blender -b --factory-startup -P ../../tools/blender/convert_textures.py -- src ref
blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh model/Ottoman_01_2k.gltf \
    --out maps --size 2048 --island --bevel-radius 0.003 --curvature-distance 0.004 --samples 12 \
    --only curvature --only position --only world_space_normals --only bevel_normal
blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh model/Ottoman_01_2k.gltf \
    --out maps --size 2048 --island --ao-distance 0.08 --ao-far 1.0 --samples 48 \
    --only ambient_occlusion --only ambient_occlusion_far --only island --only material_id
cp -r maps maps_ref && cp -r maps maps_photo && cp -r maps maps_B
python ../../examples/ottoman/ref_masks.py ref maps_ref        # the ruler and the original's stitches
python ../../tools/vtd_prop.py palette photo/orig_hero.png      # albedo ~#2d2623 for the leather
python ../../tools/vtd_prop.py build brief_photo.json maps_photo --out recipe_photo.json
python ../../tools/vtd_reference.py clean-normal ref/normal.png clean_normal.png --threshold 0.12
python ../../tools/vtd_reference.py detail-curvature clean_normal.png maps_B
cp maps_ref/stitch_mask_ref.png .
python ../../tools/vtd_prop.py build brief_reference.json maps_B --out recipe.json
python ../../tools/layer_composite.py recipe.json --out tex --save-masks
python ../../tools/vtd_check.py recipe.json tex --maps maps_B --ref ref
python ../../tools/vtd_reference.py compare ref tex maps_ref --covered
```

Islands: 1 the top, 2-5 the top cushion's sides (stitched along both long edges), 10, 11, 16, 20
and 22-25 the sides of the two lower tiers, 6-9, 12-15, 17-19, 21 and 26-29 the ledges and
undersides between the tiers, 30 the bottom board with its leather wrap, 49-54 the feet.

## What this round taught VTD (rule 52)

- **A leather material.** `leather`, class `leather` (no chips, no rust, no metal; wear, scuffs,
  fade, dirt as leather gets them); `defaults` knows `leather_furniture`.
- **The grain is a crevice network**, paler and rougher than the raised cells: the `pebble`
  grunge. Large tone stays almost flat.
- **Gloss follows exposure**: satin (0.40) where it is seen and touched, matte (0.74) in the gaps;
  check 30.
- **A dark color in a photo is mostly sheen**: palette's `albedo ~` takes the +0.03 linear sheen
  off (#433f3d -> #2d2623, original #2c2521).
- **Stitches** along island borders or across a panel, dashed in 3D.

## What still differs

- The original's normal map carries a strong one-texel grain (1-texel band 12 against 1.5 for
  VTD): a height map turned into a normal by central differences cannot put that much detail at
  one texel without overshooting the 2-8 texel bands, so VTD's grain is a little softer up close.
- Photo only: the mesh is smooth without the original's normal map, so the side panels miss its
  creases and the light gathers in one bright glint on the rounded corners.
- Photo only: the seams on the top are placed by eye from the photo; the bottom board is a guess
  (plywood), since no photo shows it.
- The leather corner tabs on the bottom board are not drawn.
