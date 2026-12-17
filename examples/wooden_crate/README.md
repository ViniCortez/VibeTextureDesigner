# Weathered wooden crate

A shipping crate with a use story (`object` in `brief.json`): grime and polish where hands lift
it by the top edges and lid cleats, a scraped and damp bottom, rain runs, a sun-greyed lid, dark
iron corner brackets with crusted rust on their edges, and rust bleeding from the nails into
the wood. Built from scanned wood (`scan:rough_wood`) and scanned rusty iron
(`scan:rusty_metal_04`) as part bases, with VTD's wear on top.

1. Model: `blender -b --factory-startup -P build_crate.py -- crate.glb`
   (or, with [Sculta](https://github.com/wrong-nebula/sculta), `sculta eval --strict --scene --out crate.glb crate.sculta`;
   both give the same parts and names)
2. Prepare (merge, per-part ids, grain-aligned UVs):
   `blender -b --factory-startup -P prep_crate.py -- crate.glb crate.blend`
3. Bake: `blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh crate.blend
   --out maps --attribute part_id --attribute part_kind --curvature-distance 0.004 --ao-distance 0.15`
4. Recipe: `python ../../tools/vtd_prop.py build brief.json maps --out recipe.json`
5. Composite: `python ../../tools/layer_composite.py recipe.json --out tex --save-masks`
   (the scans download from Poly Haven into the local cache on first use, see `library/scans.json`)
6. Check: `python ../../tools/vtd_check.py recipe.json tex --maps maps` (13 checks pass; the
   per-texel noise check skips the two scanned parts, whose grain is the photo's own)
7. Preview: `blender -b --factory-startup -P ../../tools/blender/render_preview.py -- --mesh crate.blend --textures tex --out render/crate --engine cycles`

`part_kind` holds R = wood, G = iron bracket, B = nail head; `part_id` a random value per part.
The brief picks the brackets and nails with `"where": {"map": {"name": "part_kind", "channel": "g"}}`.

What changed from the first version (December 2026): the brackets were bright metallic steel
with grey camouflage blotches; they are now blackened iron from a rust scan, with rust that has
relief on their edges and worn metal only at the corners. Rust stays on the iron
(`"material_rules": {"wood": {"rust": 0}}`): run-off rust spread as orange clouds a quarter of
a meter down the boards, so the wood only gets streaks under the nails and brackets. Sun
bleaching on a scanned base greys and lightens the scan instead of covering it with a tan fill.
