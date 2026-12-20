# Gaming console

Poly Haven's CC0 [`gaming_console`](https://polyhaven.com/a/gaming_console) (a matte black
seventh-generation console, 31 710 polygons, 6402 UV islands), retextured from `brief.json` and
measured against its own Poly Haven textures. A clean console, lightly used indoors: a glossy
black shell, satin grey sides and front strip, matte black vents and ports, a polished chrome
`MEDIM` logo and chrome icons, rubber feet. No chips and no rust; the use is a fine dust and
hand-smudge film in the color of the glossy shell (stronger on the front), dirt along the top
of the sides under the shell's lip and dark vent openings.

Result against the original (`vtd_reference.py compare`): weighted score 10.5 for the first
brief, 6.9 now; microsurface gap 0.36 -> 0.09. Clean colors within 0.3-1.0 delta E on the shell,
sides and black parts (shell `#272726` vs `#262626`, sides `#3e3d3c` vs `#3c3b3a`, black `#161616`
vs `#161616`), roughness within 0.05. All 110 `vtd_check` checks pass with the reference.
`vtd_compare.py review` still lists critical differences, see "What still differs".

## Steps

```bash
# 1. model and the 2K maps (api.polyhaven.com/files/gaming_console: the glTF with its
#    textures, and the Diffuse, Rough, Metal and nor_gl maps as PNG), converted into ref/
blender -b --factory-startup -P ../../tools/blender/convert_textures.py -- <maps> ref

# 2. bake on the model's own UVs; the thin vents and ports saturate the curvature at the
#    default distance (rule 45), so bake curvature with a short probe
blender -b --factory-startup -P ../../tools/blender/bake_mesh_maps.py -- --mesh model/gaming_console_2k.gltf \
    --out maps --size 2048 --bevel-radius 0.002 --island --ao-distance 0.05 --curvature-distance 0.0015 --samples 64

# 3. regions from the original, its shape detail, and the part masks (run ids again before
#    make_masks.py whenever vtd_prop.py build has rewritten maps/material_id.png)
python ../../tools/vtd_reference.py ids ref maps --swatches swatches.json
python make_masks.py .
python ../../tools/vtd_reference.py clean-normal ref/normal.png clean_normal.png --threshold 0.12
python ../../tools/vtd_reference.py detail-curvature clean_normal.png maps

# 4. recipe, textures, checks and the visual review
python ../../tools/vtd_prop.py build brief.json maps --out recipe.json
python ../../tools/layer_composite.py recipe.json --out tex --save-masks
python ../../tools/vtd_check.py recipe.json tex --maps maps --ref ref
python ../../tools/vtd_reference.py compare ref tex maps
python ../../tools/vtd_compare.py review --mesh model/gaming_console_2k.gltf --tex tex --ref ref --maps maps --recipe recipe.json --out compare
```

Run the commands from the work folder that holds `model/`, `ref/` and `maps/` (the paths of the
masks in `brief.json` are relative to it). Without a Blender install, `pip install bpy==4.5.*`
(Python 3.11) gives the same module; run the scripts with that Python and use `--engine cycles`.

## What this test taught VTD (rules 40-45 in skills/vtd-texturing)

- **40. Every part gets its own base layer.** A part named `chrome` was read as the class chrome
  and covered no texel; the logo rendered as the plastic under it. `vtd_prop.py` selects parts by
  name now; `vtd_check` fails a base layer that covers nothing.
- **41. Recess shading only darkens.** The `occlusion` fill of `#2b2724` lightened and warmed the
  black plastic in every recess (dE 2.2, now 0.0). It blends with `darken` now, and layers marked
  `"shading": true` (the dark inside of the vents) are judged as shading, not dirt.
- **42. Small inlays per texel, split by lightness.** The logo and the icons are 0.9 % of the
  texels and lost the island vote; they come from the original's metallic map, split into the
  polished logo (`#eeeeed`, roughness 0.2) and the grey and dark metal around the ports. One
  swatch for all of them made the logo dull grey; `vtd_check` now compares the light end of every
  metal part with the reference.
- **43. Glossy black plastic shows its use in the color.** The original's shell roughness is one
  even 0.27; the dust and smudges are in the basecolor (+4 L* on the top, +7 L* on the front).
- **44. Side-panel dirt has a cause.** A smudge layer over the grey sides drew brown clouds the
  original never had; the original darkens only along the top of the sides, under the shell.
- **45. Thin parts saturate the curvature bake** (39 % of the texels black or white at 6 mm,
  28 % at 1.5 mm, all on the thin parts).

Also: the `crease` mask source (and `vtd_check`, which uses it) took over 40 minutes on this
mesh's 6402 islands; `island_mean` now finds every island's box in one pass.

## Round 2 (20/12): dirt soft and placed, never a hard part

Vini's feedback on the first version: the original's dirt is softer and sits where it makes sense,
VTD's was spread at random and had hard mask edges (he marked the bottom of the front
compartment). Rules 46-47:

- The hard jagged edge on the compartment wall was a part split through the original's dirt
  (`vtd_reference.py ids` split glossy and matte black plastic per texel). Same-class splits now
  join the island's majority; the new check 25 (no hard edge where the original is soft) failed
  the first version on 9 islands, the compartment wall worst at 3.3 %, and passes now.
- The front's random dark `smudges` grime is gone. Dust gathers on the lips of the openings
  (`crease` source times a fine `dust` grunge), the open face keeps a faint film, the vent holes
  are crisp dots only on the grey side panels, and the rough `edge_dust` frame on the glossy
  panels is gone.
- Same scale as round 1 (regions from the new ids): weighted score 7.0 -> 7.5, all 108 checks
  pass. The small rise is the grey side panels, whose dark vent rows were partly drawn by the
  hard recess shading that is now gone.

## What still differs

- The front is a little grainier than the original's soft film, and the top of the open
  compartment flap carries a dust grain the original does not have.
- Vent grids: the original draws the rows of vent holes lighter and patterned in color and
  roughness on the side pieces; VTD only darkens the holes.
- The original's top shell carries a few swirl-shaped wipe marks; VTD's dust film is even.
- The power ring's light (the original's emissive map) is not made or rendered by VTD.
