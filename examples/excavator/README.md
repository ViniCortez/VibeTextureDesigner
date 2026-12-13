# Excavator (large, multi-material)

A procedural ~9 m excavator, modelled in the repository, used to test what large machines
need: real-world scale (centimeter chips and about a meter of ground mud on a 9 m body),
automatic material regions (yellow paint, steel tracks and teeth, rubber hoses, chrome
piston rods, cab glass, red lamps) and the per-material rules (no chips, rust or metallic on
rubber and glass). `recipe.json` lays each material's base with `"only"` and puts one shared
wear stack on top, at the default `"wear": "light"`.

1. Model: `blender -b --factory-startup -P build_excavator.py -- excavator_parts.blend`
2. Join and UV: `blender -b --factory-startup -P ../../tools/blender/prep_mesh.py -- excavator_parts.blend excavator.blend`
3. Bake (writes the material id map and mesh_info.json too):
   `blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh excavator.blend --out maps --size 1024`
4. Composite: `python ../../tools/layer_composite.py recipe.json --out tex`
   (`--preview 512` for a quick per-layer sheet; try `"wear": "medium"` or `"heavy"`)
5. Preview: `blender -b --factory-startup -P ../../tools/blender/render_preview.py -- --mesh excavator.blend --textures tex --out render/v1`

Before and after this pipeline, with the same layer stack: [`docs/excavator`](../../docs/excavator).
