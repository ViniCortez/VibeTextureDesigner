# Weathered wooden crate

A shipping crate with a use story (see `story` in `recipe.json`): grime and polish where
hands lift it by the top edges and lid cleats, scraped bottom edges from being dragged, a damp
base, rain runs, a sun-greyed lid, and rust bleeding from the nails and brackets. Built from
scanned wood and rusted steel on a model made with [Sculta](https://github.com/wrong-nebula/sculta).

1. Model: `sculta eval --strict --scene --out crate.glb crate.sculta`
2. Prepare (merge, per-part ids, grain-aligned UVs):
   `blender -b --factory-startup -P prep_crate.py -- crate.glb crate.blend`
3. Bake: `blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh crate.blend
   --out maps --attribute part_id --attribute part_kind --curvature-distance 0.004 --ao-distance 0.15`
4. Composite: `python ../../tools/layer_composite.py recipe.json --out tex`
   (its `scan:rough_wood` and `scan:rusty_metal_04` layers download the Poly Haven scans into
   the local cache on first use, see `library/scans.json`)
5. Preview: `blender -b --factory-startup -P ../../tools/blender/render_preview.py -- --mesh crate.blend --textures tex --out render/crate`

`part_kind` holds R = wood, G = steel bracket, B = nail head; `part_id` a random value per part.

