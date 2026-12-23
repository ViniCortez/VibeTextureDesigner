# Portable generator: rebuilding a finished asset's textures

A test of how close VTD gets to a hand-made texture set. The model is Poly Haven's
[Portable Generator](https://polyhaven.com/a/portable_generator) (CC0, 2K textures): a
yellow EN2500 generator with chipped paint, an oily engine and a dark steel frame. VTD
rebuilds its basecolor, roughness, metallic and normal maps from the mesh and a recipe, and
`tools/vtd_reference.py compare` measures the gap, region by region.

The model and textures are not in the repository. Download the 2K FBX from Poly Haven and
unzip it; the steps below assume `gen/` as the work folder and the zip unpacked in
`gen/src/`.

## What is taken from the original, and what is made

| | Source |
|---|---|
| Which part is paint, frame, engine, rubber... (`material_id.png`) | read from the original maps (`vtd_reference.py ids`), because the FBX has one material for everything |
| Shape detail: bolts, ribs, vents, embossed EN2500 (`base_normal`) | the original normal map with its shallow wear flattened (`clean-normal`) |
| Printed art: stickers, stencils, gauge face (`labels/`) | cut out of the original basecolor (`labels`, boxes in `boxes.json`) |
| Base colors, roughness and metallic of every part | VTD materials and fills (`build_recipe.py`) |
| All wear: chips, scratches, rust, grime, oil, dust, ground dirt | VTD masks and presets |

The last two rows are the test. The first three are what a texture artist would get from the
model anyway (a material split, a high-poly bake, the art files).

## Steps

```bash
# 1. maps from the mesh, plus one id per UV island (island.png)
blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- --mesh gen/src/portable_generator_2k.fbx \
    --out gen/maps --size 2048 --island --samples 12

# 2. the original textures as PNG (EXR roughness, metallic and normal)
blender -b --factory-startup -P tools/blender/convert_textures.py -- gen/src/textures gen/ref

# 3. material regions from the original, each UV island taking its majority swatch;
#    the glass material slot from the bake is kept as it is
python tools/vtd_reference.py ids gen/ref gen/maps --swatches examples/polyhaven_generator/swatches.json \
    --island-share 0.85 --speck 8 --keep "*glass*" --preview gen/regions.png

# 4. shape detail from the original normal map, into curvature and occlusion too
python tools/vtd_reference.py clean-normal gen/ref/normal.png gen/clean_normal.png --threshold 0.12
python tools/vtd_reference.py detail-curvature gen/clean_normal.png gen/maps

# 5. printed art
python tools/vtd_reference.py labels gen/ref --boxes examples/polyhaven_generator/boxes.json --out gen/labels

# 6. recipes and textures
python examples/polyhaven_generator/build_recipe.py gen
python tools/layer_composite.py gen/recipes/vtd.json --out gen/out/vtd

# 7. how close it is
python tools/vtd_reference.py compare gen/ref gen/out/vtd gen/maps
```

## Result

The weighted gap went from 43 (first recipe, default VTD settings) to 13.7. In the last run
the clean colors of the large regions are within 2 to 6 delta E of the original. Roughness is
within 0.08 and metallic within 0.06, except a tiny red part.

| Region | Share | Original | VTD | delta E |
|---|---|---|---|---|
| engine | 36 % | `#423a2e` | `#393126` | 4.3 |
| yellow paint | 19 % | `#927225` | `#937429` | 1.7 |
| frame | 16 % | `#34312e` | `#38332d` | 3.4 |
| black plastic | 12 % | `#33312e` | `#39322d` | 4.1 |
| grey sheet | 8 % | `#716c69` | `#78746f` | 3.0 |

The `bump` column of `compare` measures fine relief in the normal map (how much each texel
tilts away from its neighbours). The first version had twice the original's relief on the
black plastic and almost three times on the rubber, and its scratches were cut into the
normal map. With the microsurface defaults (`library/microsurface.json`) the gap went from
0.60 to 0.31: black plastic 4.55 to 2.17 (original 1.98), rubber 4.13 to 2.54 (1.50), and
the scratches are only lighter, glossier lines in color and roughness.

What still differs: the original's wear is painted by hand and follows the story of each
part (a scrape where the handle rubs, oil under the filler cap). VTD's comes from
curvature, cavities and noise, so it is evenly spread and a little busier on the bright steel
and aluminum.

## What this test taught VTD

- **Fill colors are sRGB.** A fill's `basecolor` and a library material's `color` are the
  color as you see it (a hex code from a swatch), not linear. Converting them to linear made
  every region about twice too dark.
- **Smooth stays smooth.** Scratches of use, polished edges, grime, dust and oil never
  reach the normal map: they are roughness and color. Paint, molded plastic and machined
  metal carry very little relief (0.15 to 0.25 of what the library materials draw); only rust
  scale, concrete and the like are really rough. This is now the compositor's default
  (`library/microsurface.json`), and `normal_strength` also scales a layer's height relief,
  so a smooth paint no longer comes out hammered at 2K.
- **Used metals are dull.** The original's engine, frame and steel parts sit at metallic
  0.4 to 0.7, never 1. A dark film fill first and the metal material at 40 to 70 % opacity
  on top matches that; bare metal at full strength looks brand new.
- **Grime needs a brake on bright flat parts.** Cavity dirt on a vented panel turns
  blotchy; `"except"` keeps it to the real recesses.
- **Labels go under the wear and out of it.** Art layers sit below the chips and grime, and
  each wear layer subtracts the label mask so a sticker is not chipped to bare metal.
- **Low-poly meshes need the normal map's detail.** Without `detail-curvature`, edge wear
  never finds the bolts and ribs that exist only in the normal map.
