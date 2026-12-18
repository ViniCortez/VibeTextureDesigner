# Jerrycan

Poly Haven's CC0 `metal_jerrycan`, retextured from a short brief (`brief.json`) and measured
against its own Poly Haven textures. A red 20 l steel can whose enamel aged outdoors without
ever wearing through to the steel: clusters of fine rust flecks and flat rust stains in the
paint, faint dirt lines along the creases of the pressed X and square, pale chalky specks,
dust on top, and the centimeter-scale gloss variation of weathered paint.

Since 18/12 the groove dirt is the rule 38 `crease_dirt` layer: a thin soft line on the foot of
each stamped groove wall, both sides of the X arms and all round the square, as on the
original. The earlier `groove_rust` band filled the whole channel in dark blotches (vtd_check:
groove floor 0.99 of the crease line; now 0.06), and the dirt darkens the paint on the creases
by 7.6 % against the original's 5.3 % (it was 1 %, i.e. off the creases).

Since 18/12 (rule 39) the pale marks follow the original too. The chalk used to be a dense
speckle at 22 % opacity over a large color mottle, and together they read as soft pale clouds
all over the panel faces: 6.7 % of the paint against the original's 2.7 %, three quarters of
them where the original has none, and almost no crisp flecks (0.1 % vs 0.8 %). Now the part's
color is even (`"mottle": 0`), the pale marks are a few scuff patches (`chalk_patches`) on the
rims, on faces turned up, away from the ground and out of the occlusion, the small pale
marks are short faint scuffs in a pale tint of the paint (`chalk_flecks`, grunge `scratches`)
only inside those patches and on the crests of the stamped ribs (`rib_scratches`), and the
cavities get a smooth brown `cavity_grime`. A first version used round near-white `speckle`
dots: the amount matched (0.9 % vs 0.8 %), but in the render they made rows of white dots
along the edges that read as salt, so `vtd_compare` now also measures the flecks' shape and
how much color they lose. `tools/vtd_compare.py maps` (skill `vtd-render-compare`): pale
flecks 0.8 % (ref 0.8), pale clouds 2.3 % (ref 2.7), clouds where the original has none 49 %
(was 74).

Against the original textures (`vtd_reference.py compare`): weighted score 27.0 (35.1 before
rule 39; 8.7 with the old groove band, whose dark fills the wear-share term counted as matching
the original's worn share). All 50 `vtd_check` checks pass with the reference, "eye rest"
included. Clean color dE 1.1, roughness median -0.01, no bare metal.

1. Model and textures:
   `python ../../tools/fetch_material.py model polyhaven:metal_jerrycan --out model`
   and the 2K maps (diffuse, rough, metal, nor_gl) converted into `ref/` with
   `blender -b --factory-startup -P ../../tools/blender/convert_textures.py -- <maps> ref`
2. Bake on the model's own UVs, so the maps line up with the reference:
   `blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh model/metal_jerrycan.gltf --out maps --size 2048 --bevel-radius 0.0015 --island --ao-distance 0.05`
3. Read the reference: one region (`swatches.json`), its ribs and letters kept, its old wear left out:
   `python ../../tools/vtd_reference.py ids ref maps --swatches swatches.json`
   `python ../../tools/vtd_reference.py clean-normal ref/normal.png clean_normal.png --threshold 0.12`
   `python ../../tools/vtd_reference.py detail-curvature clean_normal.png maps`
4. Recipe: `python ../../tools/vtd_prop.py build brief.json maps --out recipe.json`
5. Composite: `python ../../tools/layer_composite.py recipe.json --out tex --save-masks`
6. Check: `python ../../tools/vtd_check.py recipe.json tex --maps maps --ref ref`
   and compare: `python ../../tools/vtd_reference.py compare ref tex maps`
7. Look at it next to the original, same camera and light, and read the boards before calling it done:
   `python ../../tools/vtd_compare.py review --mesh model/metal_jerrycan.gltf --tex tex --ref ref --maps maps --recipe recipe.json --out compare`
8. Preview: `blender -b --factory-startup -P ../../tools/blender/render_preview.py -- --mesh model/metal_jerrycan.gltf --textures tex --out render/final --engine cycles --turntable 48`

The crease dirt is rule 38 in `skills/vtd-texturing/SKILL.md`: `{"source": "crease", "width": 3}`
broken with noise (levels [0, 0.45]), a short `soften` (width 12) and opacity 0.58; the AO
`occlusion` layer stays at 0.2.

No Blender install? `pip install bpy==4.2.*` (Python 3.11) gives the same `bpy` module; run the
scripts with that Python instead of `blender -b -P`. Eevee needs a display, so use
`--engine cycles` there.
