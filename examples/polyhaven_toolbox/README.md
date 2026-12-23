# Metal toolbox: rebuilding a finished asset's textures

Poly Haven's [Metal Toolbox](https://polyhaven.com/a/metal_toolbox) (CC0, 2K): olive-green
painted steel, edges chipped to rusty steel, long fine scratches, brass latches
and a "Steelbox Tools" badge. Same method as [`polyhaven_generator`](../polyhaven_generator):
regions, shape detail and the badge come from the original; colors and all wear are VTD's.
The model and textures are not in the repository.

## Steps

```bash
blender -b --factory-startup -P tools/blender/convert_textures.py -- tb/src/textures tb/ref
blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- --mesh tb/src/metal_toolbox_2k.fbx \
    --out tb/maps --size 2048 --island --samples 12
python tools/vtd_reference.py ids tb/ref tb/maps --swatches examples/polyhaven_toolbox/swatches.json \
    --island-share 0.85 --speck 8 --preview tb/regions.png
python tools/vtd_reference.py clean-normal tb/ref/normal.png tb/clean_normal.png --threshold 0.12
python tools/vtd_reference.py detail-curvature tb/clean_normal.png tb/maps
python tools/vtd_reference.py labels tb/ref --boxes examples/polyhaven_toolbox/boxes.json --out tb/labels
python examples/polyhaven_toolbox/build_recipe.py tb
python tools/layer_composite.py tb/recipes/vtd.json --out tb/out/vtd
python tools/vtd_reference.py compare tb/ref tb/out/vtd tb/maps
```

## Result

Weighted gap 7.1, microsurface gap 0.06. The green paint (96 % of the texels) is 1.8
delta E from the original, roughness within 0.01. Steel is 3.2 delta E off but less metallic
than the original (its oil film), brass 7.5 delta E (a little darker).

What still differs: the original's scratches are long, sweeping strokes; VTD's are shorter and
fewer. The `surface_scratches` preset drew almost nothing on this small box (coverage 0.1 %),
so the recipe uses the `scratches` grunge instead.

## What this test taught VTD

- **Name the map from the end of the file name.** `metal_toolbox_diff_2k.jpg` was read as a
  metallic map because the asset's own name starts with "metal". `convert_textures.py` now
  reads the channel word nearest the end.
- **Fine relief depends on texel size.** The same paint relief that matched the generator
  (1.2 mm texels) came out twice too bumpy here (0.54 mm texels): the height turns into
  steeper slopes on a denser map. Check `compare`'s `bump` column and lower the paint's relief
  with `"microsurface": {"materials": {"steel_painted": 0.12}}`.
- **Sheet metal broke the curvature bake.** The box's walls are about 1 mm thick, so the
  convex probe (12 mm) hit the other side of the wall and 93 % of the texels read as sharp
  edges. Every edge mask then covered the flat panels: the chips came out as round blobs all
  over the box. `bake_mesh_maps.py` now checks the curvature map and bakes it again with a
  probe 15 times shorter when most of it is saturated.
- **Chips stay on the edges and show dark old steel.** With a sane curvature map a tight band
  (`levels` 0.6-0.72, 2 px blur) and small spots keep the chips on corners and rims. Steel
  under paint chipped long ago is dark and dull, not bright metal.
- **Rust blooms are a strong statement.** `iron_rusted` keeps its own bright orange layers
  whatever color is passed, so `rust_spots` on flat panels read as large orange blotches the
  original never had. Leave blooms out unless the reference shows them.
