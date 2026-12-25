# Mesh and baked maps

Open this before the first bake of a mesh, for thin walls, vessels, vehicles and texture sets, and
whenever a mask lands in the wrong place. Rules 12, 15, 45 and part of 48.

## The mesh

- One UV layout inside 0-1, islands padded, texel density as even as possible. `mesh_info.json`
  gives `uv_coverage` and, under `uv_outside`, the islands that leave the square; those get no texels of their own.
- **Two skins on one island.** The inside and the outside of a drum, a box or a cup, and mirrored halves, often share their
  texels. The bake then gave each texel whichever face came last: normals and occlusion in a checkerboard. Now the face that sees more
  sky keeps the texels and the other shows them too; the baker says so, and `mesh_info.json` has `uv_stacked`. Both skins look alike, so what differs
  between them (`interior`) needs UVs of its own.
- Real size in meters. Presets, noise and marks keep their size in meters, so a wrong scale gives
  wrong chips and dirt.
- Bevels where the real object has them (1-5 mm on metal, more on cast and molded parts). Wear only
  appears on edges that exist in the geometry or in the baked bevels.
- Parts that are separate in reality (lids, caps, handles) can share one UV set.
- glTF import shares one mesh between identical parts: make each part's mesh single-user before you
  write per-part attributes, or several parts get one id.
- `tools/blender/prep_mesh.py` joins the parts of any model, merges vertices and packs one layout with
  even density: `blender -b --factory-startup -P tools/blender/prep_mesh.py -- in.glb out.blend`.

## The bake

**Size first.** `--only coverage` takes seconds, and `mesh_info.json` then says how big the object is (`bbox_size_m`) and how big a texel is
(`meters_per_px`). The other distances follow from those two, and a wrong scale shows here and not after the bake.

```
blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- --mesh <asset> --out <job>/maps --size 2048 --only coverage
```

With a GPU one command does it all in seconds; without one it falls back to the CPU by itself, and
curvature is the slow map (at 2048 px, 64 samples took over 25 minutes on a CPU). There bake twice, 6 and 2.5 minutes on four cores:
12 samples are enough for curvature, occlusion needs 48 to 64 (a 12-sample occlusion is speckle, and
showed as dark red blotches round the fire alarm's lever, rule 16).

```
blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- --mesh <asset> --out <job>/maps --size 2048 --bevel-radius 0.0015 --curvature-distance 0.004 --samples 12 --only curvature --only position --only world_space_normals --only bevel_normal --only island --only material_id
blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- --mesh <asset> --out <job>/maps --size 2048 --ao-distance 0.05 --ao-far 0.45 --samples 48 --only ambient_occlusion --only ambient_occlusion_far
```

| option | how to choose it | used on |
|---|---|---|
| `--curvature-distance` | 4 to 10 texels; it must be shorter than a thin wall is thick | 0.0015 console, 0.002 brass pot, 0.003 box, 0.004 ceramic and leather, 0.04 crumbled concrete barrier |
| `--bevel-radius` | 3 to 6 texels | 0.0008 on a 14 cm alarm, 0.0015-0.002 on 30-60 cm props, 0.003 on a TV and an ottoman |
| `--ao-distance` | the depth of the creases dirt sits in | 0.05-0.08 on props under a meter |
| `--ao-far` | the size of the object | 0.3 pot, 0.5 box, 0.7 lidded pot, 1.0 ottoman |

**Look at the maps before going on.** `curvature.png` is mostly mid grey, bright on convex edges, dark
in creases; faces that look down are purple in `world_space_normals.png`.

**Thin parts saturate the curvature (rule 45).** With 6 mm the console had 39 % of its texels pure black
or white (vents, ports, thin ribs), and every curvature mask would have spread over whole faces; with
1.5 mm, 28 %, all on the thin parts, and the big panels were mid grey again. The toolbox's 1 mm walls
read 93 % edge at the default 12 mm. When over 40 % of a map is clipped the baker first looks for walls thinner than the distance and
bakes their two skins as objects of their own, so a flat sheet is flat and its rims, folds and joints show at full width (0.7 mm
sheet: 88 % edge before; the old way out, a distance of 0.25 mm, left only hairlines). If that does not help it tries shorter distances.
When chips or edge wear cover flat faces, it is this map and not the mask.

**Bevels (rule 15).** `bevel_normal.png` is the rounded edge a high-poly bake would give. The build uses
it as the base normal unless the brief names a `base_normal`. Without it a molded part reads as cut
from cardboard.

**Without Blender**, `pip install bpy` (a Python of the version it asks for) runs the same scripts:
`python tools/blender/bake_mesh_maps.py -- --mesh ...`. Rendering without a display needs
`--engine cycles`.

## What is in the maps folder

| file | holds |
|---|---|
| `position`, `world_space_normals` | place (0-1 of the box: red x, green up, blue depth) and direction (green = faces up) |
| `curvature` | 0.5 flat, above convex, below concave |
| `ambient_occlusion`, `ambient_occlusion_far` | 1 open, 0 sheltered; the far one is 0 inside vessels, boxes and lids |
| `bevel_normal` | the rounded edges, with `--bevel-radius` |
| `coverage` | the texels on the mesh |
| `island` | one id per UV island (red plus 256 times green), 0 in the gutter |
| `material_id` + `material_ids.json` | the mesh's materials; `vtd_prop.py build` writes the brief's parts over it and keeps the baked one as `material_id_mesh.png` |
| `mesh_info.json` | box in meters, texel size, UV coverage |
| `island_edge`, `fold_edge`, `grain_dir` | written by the build: distance to island borders, folds inside an island, direction of the wood grain |
| `shelter`, `sky`, `curvature_wide`, `face_tone` | written by the compositor when a recipe first asks (`tools/vtd_form.py`): shelter, open sky, rounded edges of 4 to 30 mm, a tone per face |

**Measure on `coverage.png` only (rule 12).** All other maps are padded 16 texels into the gutter. The
gutter once halved every median and let the LPG tank ship with twice the original's fine relief; later
its smeared rays made a pot whose faces were all within 3 L* score 13 delta E. Maps baked before 22/12
have no padding: `python tools/vtd_reference.py pad <maps>`.

**A new bake deletes what was derived from the old one** (`curvature_mesh.png`, `grain_dir.png` and so on):
run `detail-curvature` and the build again after it.

**UV padding follows the part (rule 48).** The biggest part used to take the whole gutter, so the brass
pot's wooden knob sat in metal that bled into its edges once the texture was filtered. The build now
grows every part from the nearest island; check 26 holds it.

## Machines and assets with several texture sets

- One maps folder per set, `--material TS_Body` each time, always from the same file: the position map
  spans the whole scene (`--bbox scene`), so "up" and the ground mean the same in every set.
- Material names drive the classes (`Hose`, `Tyre`, `Glass`, `Lamp_Red`, `Chrome`, `Paint_Yellow`; Portuguese
  works too). Whole words count. Names like `Material.001` are `unknown` and get every effect: name
  them, or set `material_classes` in the recipe. `python tools/vtd_regions.py <maps>` prints what was found.
- When names say nothing but the mesh carries a color-id vertex color, add `--id-attribute <name>`: each
  color becomes a region, selected as `"only": "*#e7ad19"` or classed with
  `"material_classes": {"*Hoses*#3c3f42": "rubber", "#959799": "metal"}`. Saturated red ids are read as lenses and
  near-white neutral ones as chrome: override a red safety latch.
- Per-part values (a random grey per board, a part kind) bake with `--attribute part_id`.
- Composite one recipe per set, each with its own `maps`; they can run side by side. For the preview give `--textures` a
  folder with one subfolder per material name.
- There is no thickness map: light through thin leaves, wax or skin is out of reach.
