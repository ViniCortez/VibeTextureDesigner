# Jerrycan

A military fuel can with a full use story (see `story` in `recipe.json`): paint worn through
on the three handles where hands grip, the handle tops polished by palms, a fuel run below the
spout, a scraped base from being dragged, chips on the rims, and a sun-faded top.

The model is Poly Haven's CC0 `metal_jerrycan`, used for geometry only.

1. Model: `python ../../tools/fetch_material.py model polyhaven:metal_jerrycan --out model`
2. Prepare (one mesh, packed UVs):
   `blender -b --factory-startup -P ../../tools/blender/prep_mesh.py -- model/metal_jerrycan.gltf jerrycan.blend`
3. Bake: `blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh jerrycan.blend --out maps`
4. Composite (4096², about 25 minutes the first time):
   `python ../../tools/layer_composite.py recipe.json --out tex`
5. Check: `vtd tiling check tex/basecolor.png`
6. Preview: `blender -b --factory-startup -P ../../tools/blender/render_preview.py -- --mesh jerrycan.blend --textures tex --out render/final --turntable 48`
