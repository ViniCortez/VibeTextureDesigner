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

Against the original textures (`vtd_reference.py compare`): weighted score 35.1. It was 8.7
with the groove band; the score's wear-share term counted those dark fills as matching the
original's worn share, so the number went up while the placement got right. 40 of 41
`vtd_check` checks pass with the reference; the one left is "eye rest" (detail variation 0.18
vs 0.28 on the body). Clean color dE 3.8, roughness median -0.07, no bare metal.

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
7. Preview: `blender -b --factory-startup -P ../../tools/blender/render_preview.py -- --mesh model/metal_jerrycan.gltf --textures tex --out render/final --engine cycles --turntable 48`

The crease dirt is rule 38 in `skills/vtd-texturing/SKILL.md`: `{"source": "crease", "width": 3}`
broken with noise (levels [0, 0.45]), a short `soften` (width 12) and opacity 0.58; the AO
`occlusion` layer stays at 0.2.

No Blender install? `pip install bpy==4.2.*` (Python 3.11) gives the same `bpy` module; run the
scripts with that Python instead of `blender -b -P`. Eevee needs a display, so use
`--engine cycles` there.
