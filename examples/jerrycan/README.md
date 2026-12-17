# Jerrycan

Poly Haven's CC0 `metal_jerrycan`, retextured from a short brief (`brief.json`) and measured
against its own Poly Haven textures. A red 20 l steel can whose enamel aged outdoors without
ever wearing through to the steel: clusters of fine rust flecks and flat rust stains in the
paint, dark rust lines in the pressed ribs and the welded seam, pale chalky specks, dust on
top, and the centimeter-scale gloss variation of weathered paint.

Against the original textures (`vtd_reference.py compare`): weighted score 8.7 (the old
olive-green recipe scored 73.7), clean color dE 2.8, roughness median -0.02, no bare metal,
and all 40 `vtd_check` checks pass with the reference, including the rule 37 dirt edges:
rust stains, rim dirt and chalk fade out with grain instead of a 2-6 px cut.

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

The rib rust (`groove_rust`) is the rule 29 recipe in `skills/vtd-texturing/SKILL.md`: the rib
band from curvature, thin shapes erased with a second blur and a high level so the embossed
"20L" stays red, and a faint crease line on top.

No Blender install? `pip install bpy==4.2.*` (Python 3.11) gives the same `bpy` module; run the
scripts with that Python instead of `blender -b -P`. Eevee needs a display, so use
`--engine cycles` there.
