# Jerrycan

Poly Haven's CC0 `metal_jerrycan`, retextured from a short brief (`brief.json`) and measured
against its own Poly Haven textures. A red 20 l steel can whose enamel aged outdoors without
ever wearing through to the steel: glossy orange-red paint under a torn, matte film of dirt,
thin dark lines in the pressed ribs, seams and letters, a few pale scuffs beside the edges.

The layers of the brief, from below (rules 38, 39 and 47):
- `film` and `film flakes`: the same dirt twice, from one noise with patches of 30 cm. The soft
  layer carries the tone, the `dissolve` (crisp flakes of 4-5 mm) the torn look and the gloss.
- `ribs`: the grooves. A mask of thin lines, so it names a narrow `soften` (width 8). With the
  recipe's own fade it had swollen into dark smears, centimeters wide, and the clean paint
  between two smears counted (and looked) like a pale cloud: that was most of the 5.5 %.
- `edge grime`, then `scuff haze` and `scuffs`: one patch mask for both (noise of 11 cm, cut high,
  times the outer part of each panel, times walls, away from shelter). Its seed is one of eighty,
  the one whose patches lie most where the original's do.
Pale clouds: 1.9 % of the paint, the original 2.5 %. Two thirds of them are still not where the original has its own.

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

No Blender install? `pip install bpy==4.2.*` (Python 3.11) gives the same `bpy` module; run the
scripts with that Python instead of `blender -b -P`. Eevee needs a display, so use
`--engine cycles` there.
