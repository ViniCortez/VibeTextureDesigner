# Brass pot (automatic training round, 20/12)

Poly Haven's CC0 [`brass_pot_01`](https://polyhaven.com/a/brass_pot_01): an aged brass cooking
pot, 30 cm, with a lid and a dark turned wooden knob (12 UV islands). Textured twice and scored
against its own Poly Haven textures:

- **Photo only** (`brief_photo.json`): the mesh plus one render of the original as the photo; no
  original map was read. Colors from `vtd_prop.py palette --metal`, parts from the island sheet.
- **Original textures as the target** (`brief_reference.json`): the original's regions
  (`vtd_reference.py ids` with `swatches.json`), its shape detail (`clean-normal`,
  `detail-curvature`) and its per-face colors.

| | First brief, main before this round | Now |
|---|---|---|
| Photo only | 37.1 | 8.5 |
| Original textures as the target | 28.1 | 8.1 |

Score: `vtd_reference.py compare ref tex maps_ref --covered` (island texels only, see rule 49;
with the old ruler, gutter included: 30.7 and 24.8 before). `vtd_check` with `--ref` and
`--save-masks`: 47 of 48 pass in both modes (the knob's eye-rest variation is the one left).
`vtd_compare.py review`: 151 critical lines for the first photo-only version, 56 for the final
original-textures version.

## Steps

```bash
# model and 2K maps from api.polyhaven.com/files/brass_pot_01 (gltf 2k; Diffuse, Rough, Metal, nor_gl as PNG)
blender -b --factory-startup -P ../../tools/blender/convert_textures.py -- src ref
# thin walls saturate the default curvature (75 % at 12 mm): 2 mm; the far AO finds the inside (rule 49)
blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh model/brass_pot_01_2k.gltf \
    --out maps --size 2048 --bevel-radius 0.0015 --island --ao-distance 0.05 --curvature-distance 0.002 \
    --ao-far 0.3 --samples 48
# the ruler: regions from the original (a copy of maps)
python ../../tools/vtd_reference.py ids ref maps_ref --swatches swatches.json
# photo only
python ../../tools/vtd_prop.py palette photo.png --metal
python ../../tools/vtd_prop.py build brief_photo.json maps_photo --out recipe_photo.json
# original textures as the target (recipe next to clean_normal.png)
python ../../tools/vtd_reference.py clean-normal ref/normal.png clean_normal.png --threshold 0.12
python ../../tools/vtd_reference.py detail-curvature clean_normal.png maps_B
python ../../tools/vtd_prop.py build brief_reference.json maps_B --out recipe.json
python ../../tools/layer_composite.py recipe.json --out tex --save-masks
python ../../tools/vtd_check.py recipe.json tex --maps maps_B --ref ref
python ../../tools/vtd_reference.py compare ref tex maps_ref --covered
```

Islands 8-12 are the knob. On a CPU-only machine the 64-sample curvature bake took over 25 minutes;
`--samples 12` for curvature (the normal map adds the detail) and 48 for the occlusion are enough.

## What this round taught VTD (rules 48-49 in skills/vtd-texturing)

- **The brass material aged wrong.** Its tarnish was object-scale noise: olive-brown camouflage
  blotches on every face, long bright scratches and round dark dots. Now a two-tone warm/pale
  mottle, a fine tarnish film, short dark oxidation flecks in clusters, faint scratches and
  optional verdigris along the creases (large-scale L* std on a test box 4.8 -> 1.8, a test holds it).
- **UV padding follows the part.** The knob sat in a gutter of brass (metallic 1); parts now grow
  into the gutter from the nearest island. Check 26.
- **A metal's photo color is a reflection.** `palette --metal`: #d4976c vs the original #c59368.
- **The inside ages apart.** Inside walls, floor and lid underside are 15 L* darker than the
  polished outside and darkest low down; `--ao-far` + `"interior"`. Check 27.
- **The gutter is not part of the score.** `compare --covered`, and vtd_check's color, grime and
  relief checks read the island texels only.

## What still differs

- The polished rims read too pale and whitish in the render (the original's rim band is pale but
  keeps its brass color and shows its embossing); a softer rim at 0.25 opacity looked better but
  lost 6 points, so it stays open.
- Fewer small dark and pale flecks on the lower body than the original, and the lower body has
  less fine detail (vtd_compare 05_highpass, 0.4x).
- The embossed flowers on the lid and the green rings in the grooves exist only in the
  original-textures mode (they come from its normal map); photo only has no grooves to trace.
