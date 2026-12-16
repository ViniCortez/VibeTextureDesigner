# Dirty electric stove: a dirt pass over existing textures

Poly Haven's `electric_stove` (white enamel, four solid plates, six knobs) made into a stove
after years of daily cooking and little cleaning. The original textures stay as the base; VTD
adds only the dirt. The textures and the model are not in the repo (Poly Haven, CC0).

## Real references (photos, not AI images)

- Vecteezy 34145961, dirty electric stove with fat on surface: burnt brown-orange rings 2-4 cm
  round each plate, darkest at the plate edge; yellow grease spots and splatter; rusty pits on the
  plates; brown grime at the front lip.
  https://www.vecteezy.com/photo/34145961-dirty-electric-stove-with-fat-on-surface
- Vecteezy 4389505, dirt and grease on a white stove: heavy splats and burnt crust at the plate,
  lighter halos, splatter spreading outward.
  https://www.vecteezy.com/photo/4389505-dirt-and-grease-on-the-white-stove
- Vecteezy 49643006, oily old stove switches: greasy sheen on knobs and panel, droplets, dust
  stuck in the grease, crusty plate rims.
  https://www.vecteezy.com/photo/49643006-unclean-oily-old-kitchen-stove-switches-isolated-on-horizontal-ratio-white-counter-background

## Steps

```
python tools/blender/convert_textures.py -- <stove>/textures examples/dirty_stove/tex
python tools/blender/bake_mesh_maps.py -- --mesh electric_stove_2k.fbx --out examples/dirty_stove/maps --size 2048 --samples 64 --cpu --island
python -c "import sys; sys.path.insert(0,'tools'); from pathlib import Path; import vtd_prop as v; m=Path('examples/dirty_stove/maps'); v.island_edge_map(m,2048); v.fold_edge_map(m,2048)"
python examples/dirty_stove/build_recipe.py examples/dirty_stove/recipe.json 2048
python tools/layer_composite.py examples/dirty_stove/recipe.json --out examples/dirty_stove/out
```

## Layers, each with its cause

| Layer | Cause | Mask |
|---|---|---|
| cooktop_film | steam and grease settle near the plates | plates grown 6 cm, calm zones, plates subtracted; mostly gloss |
| burnt_halo | spills burnt on hot enamel | ring 0-2 cm round the plates, broken |
| burnt_crust | spills carbonised at the plate edge | ring under 1 cm, dark, matte, slight relief |
| splatter, specks | drops thrown from pans | `splatter`/`speckle` grunge, densest near plates |
| plate_rust | water on hot cast iron | `pitting` on the plates only |
| lip_grime | grease packed where the cloth misses | `rim_dirt`, reach 0.8 (thin) |
| front_drips | grease run over the front edges | `leaks`, a few thin rivulets |
| door_splash | trays going in and out | small splatter on the lower door frame, not the glass |
| glass_film | grease on the door glass | `smudges` on the glass material only |
| panel_grease | steam and fingers on the knob panel | film with stuck dust specks |
| hand_grime, handle_grime | hands on knobs and grab bars | knobs only; front-most convex parts |
| floor_dirt | mopped kitchen floor | 1-7 cm above the floor only |

Plates are found from the original itself: the original `basecolor.png` (inverted, levels)
times an up-facing mask at the cooktop's height.

## Not done

- The door glass film is faint: the oven inside is black, so a thin film barely shows.
- Handle grime reads a little like worn paint at a distance; real hand grime is darker grey.
- No AI or stock-site images were downloaded; the references were looked at in a browser.
