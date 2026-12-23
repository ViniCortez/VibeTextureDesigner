# Cardboard box (automatic training round, 21/12)

Poly Haven's CC0 [`cardboard_box_01`](https://polyhaven.com/a/cardboard_box_01): an old shipping
box, 39 x 34 x 52 cm, kraft board with crushed and wrinkled edges, brown packing tape on the
top (torn along the seam, which gapes open in a dark slit), a white plastic strap around the
middle and some printed handling marks. One UV island. VTD's old `cardboard` material had never
met a real box; this round rebuilt it and added `packing_tape`, the `paper` class and the
`band` region (rule 51 in skills/vtd-texturing). Textured twice and scored against its own
Poly Haven textures:

- **Photo only** (`brief_photo.json`): the mesh plus renders of the original under the neutral
  HDRI (front, top, back) as the photos; colors from `vtd_prop.py palette`, tape and strap placed with
  `"band"`. The open gap in the top, the torn corners, the cracks and the loose shreds of tape are traced from the
  photos point by point (mask source `"line"`), the marks on the side are text decals.
- **Original textures as the target** (`brief_reference.json`): the original's shape detail
  (`clean-normal`, `detail-curvature`) and its regions (tape, strap, tear, `ref_masks.py`).

| | Before this round | Now |
|---|---|---|
| Photo only | 32.1 | 11.0 |
| Original textures as the target | 22.8 | 5.8 |

Score: `vtd_reference.py compare ref tex maps_ref --covered` with the regions kraft, tape and
strap of `ref_masks.py`. "Before" is the same kind of brief with the code of the branch this
round started from (the old cardboard material, the tape as a plastic fill, no strap).

## Steps

```bash
# model and 2K maps from api.polyhaven.com/files/cardboard_box_01 (gltf 2k; Diffuse, Rough, nor_gl as PNG; no metal map: metallic 0)
blender -b --factory-startup -P ../../tools/blender/convert_textures.py -- src ref
blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh model/cardboard_box_01_2k.gltf \
    --out maps --size 2048 --island --bevel-radius 0.002 --curvature-distance 0.003 --samples 12 \
    --only curvature --only position --only world_space_normals --only bevel_normal
blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh model/cardboard_box_01_2k.gltf \
    --out maps --size 2048 --island --ao-distance 0.06 --ao-far 0.5 --samples 48 \
    --only ambient_occlusion --only ambient_occlusion_far --only island --only material_id
cp -r maps maps_ref && cp -r maps maps_photo && cp -r maps maps_B
python ../../examples/cardboard_box/ref_masks.py ref maps_ref          # the ruler and the tape, strap, tear masks
python ../../tools/vtd_prop.py build brief_photo.json maps_photo --out recipe_photo.json
python ../../tools/vtd_reference.py clean-normal ref/normal.png clean_normal.png --threshold 0.12
python ../../tools/vtd_reference.py detail-curvature clean_normal.png maps_B
python ../../tools/vtd_prop.py build brief_reference.json maps_B --out recipe.json
python ../../tools/layer_composite.py recipe.json --out tex --save-masks
python ../../tools/vtd_check.py recipe.json tex --maps maps_B --ref ref
python ../../tools/vtd_reference.py compare ref tex maps_ref --covered
```

## What this round taught VTD (rule 51)

- **Kraft is even, and its detail is small.** The scan is L* 60 with an L* std of 3.6 under 9
  texels: fine paper mottle, fibre flecks and per-texel grain. The old material drew big soft
  brown clouds and long streaks at roughness 0.9 and rendered as a smeared, felt-like board.
  Check 29 now asks every part to keep at least 0.6x the reference's detail under 9 texels
  (the old material: 0.54x).
- **Satin, faded on top.** Roughness 0.56-0.62; the faces turned up are greyer (chroma 19
  against 26-29 on the sides): `fade`. Take the clean color from the sides.
- **Tape and straps are parts with a hard outline**, placed with `"where": {"band": ...}`:
  a strip across the object from a plane in 3D. `packing_tape` is glossier (0.45) and a little
  darker than the board, with the board's cockle showing through. Only dirt fades.
- **`paper` class** for cardboard, carton and paper; `defaults` knows `cardboard_box`.

## What still differs

- The crushed edges: the original's rims carry many more pale and dark crumbs and are greyer
  (`vtd_compare`: the critical lines left in the texture are almost all on "edges and rims").
- The large tone: each face of the original has its own shade (the +x side 5 L* darker and
  redder); VTD keeps the sides one tone.
- Photo only: the mesh is smooth without the original's normal map (wrinkles, crushed corners),
  and tape, strap and tear are placed by eye, so the strap and tape regions score poorly where
  they miss the original's by a few cm (the strap is tilted on the real box).
- Printed handling marks are not drawn (the labels tool can cut them out of the original).
