# Oil drum

A 55-gallon drum made only from the procedural library (see `story` in `recipe.json`): paint
worn off the rolling hoops and rusted there, the top chime worn and greasy from being tipped
by hand, a rusted bottom chime and drag scrapes, oil spilled around the large bung and run
down one side, rust where water pooled in the lid recess, ground grime, rain runs and dust.

1. Model: `blender -b --factory-startup -P build_drum.py -- .` (writes `drum.blend`)
2. Bake: `blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh drum.blend --out maps`
3. Composite: `python ../../tools/layer_composite.py recipe.json --out tex`
4. Preview: `blender -b --factory-startup -P ../../tools/blender/render_preview.py -- --mesh drum.blend --textures tex --out render/final --turntable 48`
