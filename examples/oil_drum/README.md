# Oil drum

A 55-gallon drum made only from the procedural library (see `object` in `brief.json`): rolled
on its hoops from truck to rack, tipped by hand by the top chime, stood for years on wet ground,
rained on, and spilled from the large bung while filling.

Rebuilt on 16/12 with `tools/vtd_prop.py` from `brief.json`, so it follows every feedback rule
in `skills/vtd-texturing/SKILL.md` and passes all 26 checks of `tools/vtd_check.py`:

- even satin blue paint whose life is in color and roughness (no orange peel, relief x0.5);
- bare steel only as thin broken lines on the hoop crests, where the drum touched the ground
  while rolling, and rust only where that bare steel stayed wet (the bottom chime, the lid rim);
- calm areas between the busy spots (`rest`), soft occlusion, dirt at the lid rim and the lowest
  14 cm, dust on the lid, oil around the large bung, plated bungs that stay clean metal.

The first version (in the git history) wore the hoops in large round blobs, carried orange peel
over the whole body and ran a straight oil line down one side.

1. Model: `blender -b --factory-startup -P build_drum.py -- .` (writes `drum.blend`)
2. Bake: `blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh drum.blend --out maps --size 2048`
   and the islands: `... bake_mesh_maps.py -- --mesh drum.blend --out maps --size 2048 --island --only island`
3. Recipe: `python ../../tools/vtd_prop.py build brief.json maps --out recipe.json`
   (writes the parts into `maps/material_id.png`: island 4 and 5 are the bungs)
4. Composite: `python ../../tools/layer_composite.py recipe.json --out tex`
5. Check: `python ../../tools/vtd_check.py recipe.json tex --maps maps`
6. Preview: `blender -b --factory-startup -P ../../tools/blender/render_preview.py -- --mesh drum.blend --textures tex --out render/final --engine cycles --turntable 48`
