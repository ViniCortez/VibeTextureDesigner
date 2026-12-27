<p align="center">
  <img src="docs/brand/banner.png" alt="VibeTextureDesigner" width="100%">
</p>

<p align="center">
  <b>Agent-first PBR texturing. Describe the object's story, get game-ready textures.</b><br>
  Built by a texture and material artist with more than 10 years of professional experience
  texturing assets for games.
</p>

<p align="center">
  <a href="https://x.com/vinicortezart"><img src="https://img.shields.io/badge/X-%40vinicortezart-black?logo=x" alt="X: @vinicortezart"></a>
  <a href="https://www.linkedin.com/in/vini-cortez-342981143/"><img src="https://img.shields.io/badge/LinkedIn-Vini%20Cortez-0A66C2?logo=linkedin" alt="LinkedIn: Vini Cortez"></a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/Rust-1.85%2B-orange.svg" alt="Rust 1.85+">
  <img src="https://img.shields.io/badge/Python-3.11%2B-blue.svg" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Blender-4.2%2B-e87d0d.svg" alt="Blender 4.2+">
  <img src="https://img.shields.io/badge/scans-CC0-lightgrey.svg" alt="CC0 scans">
</p>

<p align="center">
  <img src="docs/media/jerrycan.gif" width="24%" alt="Jerrycan">
  <img src="docs/media/road_barrier.gif" width="24%" alt="Concrete road barrier">
  <img src="docs/media/wooden_crate.gif" width="24%" alt="Wooden crate">
  <img src="docs/media/oil_drum.gif" width="24%" alt="Oil drum">
</p>

VibeTextureDesigner lets an AI coding agent (or you) texture a 3D model from one sentence, from a photo, or against the
textures the asset already has. A short brief says what the object is made of and what happened to it; the tool turns
that into layers of scanned and procedural materials, placed by the mesh itself: its edges, creases, sheltered corners,
faces that look at the sky, and the places hands touch. Everything runs headless, from the bake to 4K maps, checks and a
turntable.

```json
{"object": "used green steel jerrycan"}
```

is already a whole brief. Every part, color, mark and place can be said more exactly:

```json
{"object": "old green steel jerrycan with a bare steel cap, stood outside", "condition": "worn",
 "parts": [
   {"name": "body", "material": "steel_painted", "color": "#3f5a38", "roughness": 0.45},
   {"name": "cap", "material": "steel_bare", "color": "#8a8680", "roughness": 0.45,
    "where": {"islands": {"max_share": 1.3, "center": {"x": [0, 0.2], "up": [0.85, 1]}}}}],
 "wear": {"chips": 0.6, "rust_spots": 0, "grime": {"amount": 1.2, "where": {"up": [0.0, 0.5]}}},
 "decals": [{"text": "20 L", "color": "#d9d2bd", "at": [0.5, 0.45, 0.0], "normal": [0, 0, -1], "size_m": 0.07, "font": "stencil"}]}
```

## Why it looks real

The rules behind it come from years of texturing game assets by hand and from measuring finished ones. They are written down
for agents in [`skills/`](skills/README.md), numbered, and most of them are checked by a tool:

- **Every mark has a cause.** Wear goes where hands grip and where the object scraped the ground, dirt settles where water
  and dust collect, rust runs down from the parts that rust. No even noise over the whole surface.
- **Detail at every size.** Grain is measured on real assets, from single texels to a hand's width, in color, gloss and
  relief together, so close-ups are crisp and nothing looks airbrushed.
- **Gloss follows the shape.** Sheltered corners are darker and duller, touched places smoother, the foot dustier.
- **Wear is a share of the surface.** A used object has about 1 % of chips, whatever its size, and most of its edges stay whole.
- **Dirt thins out, it is not blurred.** Its edge breaks into crumbs at full detail.
- **Time changes color.** Sun, oxide and age shift the paint that is there instead of covering it with a new one.
- **Calm places.** Marks gather in a few spots and leave the eye somewhere to rest.
- **Only what a fingernail feels is relief.** Scratches, dirt and dust live in color and gloss.

## How close it comes

Eleven builds of seven Poly Haven props, measured with `tools/vtd_look.py` (0 is a flat fill, 100 the original):

| | Character: the same kind of surface | Match: the same marks in the same places |
|---|---|---|
| from the original's own maps (7 builds) | 57 to 76 | 40 to 54 |
| from a photo (4 builds) | 43 to 56 | 26 to 39 |

The stool, the jerrycan and the console come closest, the ceramic pot is the weakest. What still differs, prop by prop, is in
[measuring.md](skills/vtd-texturing/references/measuring.md).

VibeTextureDesigner is trained on finished CC0 assets: it textures one from a photo or from its own maps, and `tools/vtd_look.py`
and `tools/vtd_check.py` compare the result with the original, place by place. `tools/vtd_regress.py` rebuilds all trained props after
every change. The numbers never replace the look: `tools/vtd_compare.py review` puts both sides under the same light, the worst places first.

## The examples

| | What it shows |
|---|---|
| [**Jerrycan**](examples/jerrycan) | Aged red enamel that never wears through to steel: rust flecks, soft dirt along the pressed ribs, pale scuffs where it is handled |
| [**Gaming console**](examples/gaming_console) | Glossy black plastic whose use shows in the color, dust at the lips of the openings, a polished logo read from the original |
| [**Painted stool**](examples/painted_stool) | Paint that leaves wood in torn flakes along the grain, where feet and hands reach |
| [**Brass pot**](examples/brass_pot), [**ceramic pot**](examples/ceramic_pot) | Bare metal that ages by itself, an inside darker than the outside; glaze runs, pools and stains from above |
| [**Cardboard box**](examples/cardboard_box), [**leather ottoman**](examples/ottoman) | Creases and crushed edges, tape and strap as parts; grain, folds and stitched seams |
| [**Rubber boots**](examples/rubber_boots_mud), [**dirty stove**](examples/dirty_stove) | Mud and grease added to textures that stay as they are |
| [**Props from one photo**](examples/props_from_photo) | Fire alarm, welding cart, gas bottle, ammo can, television, cabinet and a worn metal rack from a single photo each |
| [**Generator**](examples/polyhaven_generator), [**toolbox**](examples/polyhaven_toolbox) | A finished asset rebuilt: regions, shape detail and printed art from the original, all colors and wear new |
| [**Road barrier**](examples/road_barrier), [**wooden crate**](examples/wooden_crate) | Scanned concrete and wood with a story: crumbled edges, road grime, rust that bleeds from loops and nails |
| [**Oil drum**](examples/oil_drum) | Only the procedural library: thin broken steel on the hoops it rolled on, oil round the bung |
| [**Excavator**](examples/excavator) | A 9 m machine: chips stay centimeters, rubber, glass and chrome keep their own rules |

The models come from [Poly Haven](https://polyhaven.com) (CC0) and are not in the repository; the crate, the drum and the
excavator are modelled in it. Each folder has its brief or recipe and the steps to rebuild it.

## A second style, experimental

VTD is made for realistic textures and that stays the default. An opt-in style, still **experimental**, repaints a finished set
with flat brush strokes that follow the form, warm light and cool shadow, painted edges, and gloss and relief from the same strokes.

```json
{"object": "used red steel cash box", "style": "painted"}
```

`tools/vtd_paint.py` does the same to textures you already have. How it works, its keys and its limits are in
[`vtd-stylized`](skills/vtd-stylized/SKILL.md).

## How it works

1. **Bake** the mesh in Blender: position, normals, curvature, near and far occlusion, UV islands, material ids and rounded
   edges, 16 bits (`tools/blender/bake_mesh_maps.py`).
2. **Brief to recipe**: `tools/vtd_prop.py` reads the brief, tells you which words it did not understand, and writes the layers.
3. **Composite**: `tools/layer_composite.py` paints basecolor, roughness, metallic, height, a 16-bit OpenGL normal map and a packed
   ORM map. `--preview 512` shows every layer in seconds.
4. **Look and check**: render, compare, fix the brief, again.

For full control write recipe layers by hand; `tools/vtd_recipe.py` checks them for misspelt and unused keys:

```json
{
 "size": 4096, "wear": "medium", "material_classes": {"*": "paint"},
 "look": 2, "noise_style": "natural", "noise_detail": 0.9, "noise_space": "isotropic",
 "story": "Carried by the handles, dragged on its base, left in the sun.",
 "layers": [
  {"name": "paint", "effect": "base", "material": "steel_painted", "params": {"color": "#4b5134"},
   "detail": {"source": "spectrum", "of": "paint_aged", "amount": {"color": 0.65, "roughness": 0.45, "normal": 0.25, "hue": 0.5}}},
  {"name": "sun_fade", "effect": "fade", "adjust": {"saturation": -0.4, "brightness": 0.035},
   "mask": {"source": "preset", "name": "sun_fade"}},
  {"name": "chips", "effect": "chips", "material": "steel_bare", "params": {"color": "#79736a"}, "height_offset": -0.006,
   "mask": {"source": "preset", "name": "edge_chips", "params": {"share": 0.02}}},
  {"name": "ground_grime", "effect": "dirt", "fill": {"basecolor": "#4a3f30", "roughness": 0.9}, "opacity": 0.5,
   "mask": {"source": "preset", "name": "ground_dirt"}}
 ]
}
```

Big assets with many materials (vehicles, machines) are handled for you:

- **Real size.** Presets and noise keep their size in meters, so a 9 m excavator gets centimeter chips and a meter of mud.
- **Material classes.** Names such as `hose`, `tyre`, `glass`, `chrome` (English or Portuguese) become classes, and
  [`library/material_rules.json`](library/material_rules.json) keeps chips, rust and metal off rubber and glass.
- **Texture sets** baked from one file share one 3D frame, so the ground is at the same height for all.
- **Decals.** Numbers, labels and logos are projected onto the mesh in 3D and age with the paint.

## Library

| | What | In a recipe |
|---|---|---|
| Scans | 48 scans of real surfaces (wood, metal, rust, concrete, plaster, brick, stone, ground, asphalt, tiles, roofing, fabric, leather), downloaded on first use and cached | `{"textures": "scan:rough_wood"}` |
| Materials | 22 procedural materials (bare, painted and galvanized steel, cast iron, forged iron, rusted iron, aluminum, copper, brass, rubber, plastic, varnished wood, old bare wood, concrete, marble, painted plaster, glazed ceramic, terracotta, leather, woven fabric, cardboard, packing tape) | `{"material": "steel_painted"}` |
| Mask presets | 19 mask presets for wear and dirt (edge wear, chips, flakes, handling, scratches, creases, rims, ground dirt, dust, water, drips, rust, sun fade, peeling paint) | `{"source": "preset", "name": "edge_wear"}` |
| Grunges | 19 grunges (spots, speckle, pitting, blotches, mottle, scratches, fibers, smudges, cracks, leaks, dust, splatter, peel, pebble, creases, wrinkles, folds, weave, texel grain) | `{"source": "grunge", "name": "leaks"}` |

See [`library/README.md`](library/README.md).

## Setup

Python 3.11+ and Blender 4.2+, on Linux, macOS or Windows. Rust 1.85+ only for the small image utilities, and
[just](https://github.com/casey/just) if you like short commands.

| | Linux and macOS | Windows (PowerShell) |
|---|---|---|
| Python environment | `just python-deps`, or `python3 -m venv .venv` and `.venv/bin/python -m pip install numpy pillow numba pytest` | `just python-deps`, or `python -m venv .venv` and `.venv\Scripts\python -m pip install numpy pillow numba pytest` |
| Tests | `.venv/bin/python -m pytest tests -q` | `.venv\Scripts\python -m pytest tests -q` |
| Blender | `blender` on the PATH | the folder of `blender.exe` on the PATH |
| Scans for offline work | `just fetch-scans` (about 700 MB) | the same |

numba is optional: without it everything still runs on numpy, several times slower (only the experimental painted style needs it). `cargo build --release` builds the `vtd` tool:
`vtd seamless fix`, `vtd tiling check`, `vtd pbr normal` and `vtd pbr pack-orm`.

The first prop, with `python` standing for the one in `.venv`:

```
blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- --mesh jerrycan.glb --out job/maps --size 2048 --bevel-radius 0.0015 --samples 64
python tools/vtd_prop.py build job/brief.json job/maps --out job/recipe.json
python tools/layer_composite.py job/recipe.json --out job/tex --save-masks
python tools/vtd_check.py job/recipe.json job/tex
blender -b --factory-startup -P tools/blender/render_preview.py -- --mesh jerrycan.glb --textures job/tex --out job/render/v1 --hdri neutral --low-light hero
```

## The tools

| tool | what it does |
|---|---|
| `tools/vtd_prop.py` | brief to recipe; `islands`, `palette` and `defaults` help to write the brief |
| `tools/layer_composite.py` | recipe to maps |
| `tools/vtd_compare.py` | renders a result and its original in the same light and shows where they differ |
| `tools/vtd_look.py` | two scores against an original: is it the same kind of surface, and are the marks where they were |
| `tools/vtd_check.py` | 42 numbered checks for the rules in the skill, with or without an original |
| `tools/vtd_regress.py` | rebuilds the trained props and says what a change made better or worse |
| `tools/vtd_reference.py` | reads regions, shape detail and printed art from finished textures |
| `tools/vtd_recipe.py`, `tools/vtd_decals.py`, `tools/vtd_form.py` | check a recipe; find a spot for a decal; maps of shelter, sky and rounded edges |
| `tools/vtd_paint.py` | experimental: paints a finished set over with brush strokes |
| `tools/vtd_scans.py`, `tools/fetch_material.py` | the scan library; other CC0 materials and models |
| `tools/material_sheet.py`, `tools/vtd_swatch.py`, `tools/mask_sheet.py`, `tools/grunge_sheet.py` | contact sheets of the library |
| `tools/token_report.py` | what a job cost in tokens |

## Using it with AI agents

[`skills/`](skills/README.md) holds agent skills (`SKILL.md` files). `vtd-texturing` is the whole job in order, with all rules in one
table and one page per material; `vtd-realistic` says what belongs on a surface and why; `vtd-render-compare` is the look every
result gets before anyone calls it done. `vtd-stylized` is the experimental painted style. Point your agent at them and describe the object.

## Credits

Scanned materials and the jerrycan and barrier models come from
[Poly Haven](https://polyhaven.com) (CC0) through its public API; they are not stored in
this repository. `tools/fetch_material.py` can also fetch CC0 materials from
[ambientCG](https://ambientcg.com).

## Author

Made by Vini Cortez at Cortez Productions. Follow the work on
[X (@vinicortezart)](https://x.com/vinicortezart) and
[LinkedIn](https://www.linkedin.com/in/vini-cortez-342981143/).

## License

MIT, see [`LICENSE`](LICENSE). Copyright (c) 2026 Cortez Productions. Downloaded scans and
models keep their own license (CC0).
