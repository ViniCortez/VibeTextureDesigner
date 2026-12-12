# Concrete road barrier

A precast barrier that has stood by a road for years (see `story` in `recipe.json`):
crumbled top and bottom edges from being moved by crane and forklift, exposed aggregate,
hairline cracks, a band of road grime and spray at the base, rain runs, and rust bleeding
from the lifting loops on top.

The model is Poly Haven's CC0 `concrete_road_barrier_02`, used for geometry only; the
concrete itself comes from two scanned materials (`granular_concrete`, `concrete_wall_003`).

1. Model: `python ../../tools/fetch_material.py model polyhaven:concrete_road_barrier_02 --out model`
2. Prepare: `blender -b --factory-startup -P ../../tools/blender/prep_mesh.py -- model/concrete_road_barrier_02.gltf road_barrier.blend`
3. Bake (a wide curvature radius reads the crumbled edges):
   `blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh road_barrier.blend --out maps --curvature-distance 0.04`
4. Composite: `python ../../tools/layer_composite.py recipe.json --out tex`
5. Check: `vtd tiling check tex/basecolor.png`
6. Preview: `blender -b --factory-startup -P ../../tools/blender/render_preview.py -- --mesh road_barrier.blend --textures tex --out render/final --turntable 48`
