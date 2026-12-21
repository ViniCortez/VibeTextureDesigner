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

VibeTextureDesigner lets an AI coding agent (or you) texture a 3D model by writing a short
JSON recipe. Each layer is a scanned or procedural material placed by a mask that comes from
the mesh itself: its edges, cavities, up-facing surfaces, height, and the places hands touch.
Everything runs headless, from the mesh bake to the 4K maps and the turntable preview.

## Why it looks real

The rules behind it come from years of texturing game assets by hand, and are written down
for agents in [`skills/`](skills/README.md):

- **Every mark has a cause.** A recipe starts with the object's story: who used it, how it
  was carried, where it stood, what weather it saw. Wear goes where hands grip and where the
  object scraped the ground; dirt settles where water and dust collect; rust runs down from
  the parts that rust. No even noise spread over the whole surface.
- **Time changes colour.** Sun fade, chalking and yellowing are relative `adjust` layers that
  shift what is already painted, instead of painting a new flat colour on top.
- **Soft edges, sharp detail.** Wear and dirt masks fade out with gradients, and every dirt
  fill carries fine detail of its own, so close-ups stay crisp instead of blurry.
- **No straight lines the object does not explain.** Masks are evaluated in 3D, height bands
  are bent by 3D noise, blurs respect UV islands, and the compositor warns about any mask
  that would cut a straight line or a seam.
- **Calibrated against scans.** `tools/map_stats.py` compares the value ranges and detail of
  a result against a real scanned object, map by map.

## The examples

| | Story | Maps |
|---|---|---|
| **Jerrycan** | Poly Haven's red jerrycan rebuilt from a `vtd_prop.py` brief and measured against its own textures (all 50 checks pass, render compared view by view): aged enamel that never wears through to steel, rust flecks and flat rust stains, soft dirt traced along the pressed ribs, pale scuffs only where the original has them (rims and handled edges), a satin-to-dull weathered finish. | 2048², procedural paint and rust |
| **Concrete road barrier** | Roadside barrier: crumbled edges, road grime band at the base, rain runs, rust bleeding from the lifting loops | 4096², scanned concrete |
| **Wooden crate** | Shipping crate rebuilt from a brief (13 checks pass): grime and polish on the hand-holds, damp base, sun-greyed lid, blackened iron brackets with crusted rust on their edges, nails bleeding rust into the wood | 2048², scanned wood and scanned rusty iron |
| **Oil drum** | 55-gallon drum: bare steel in thin broken lines on the hoops it rolled on, rust where that steel stayed wet, oil around the bung, calm satin paint between. Rebuilt from a `vtd_prop.py` brief with every feedback rule (all 26 checks pass) | 4096², procedural paint and steel |
| **Portable generator** | Poly Haven's generator rebuilt to match its hand-made textures: chipped yellow tank, oily engine, dull steel frame; measured region by region against the original | 2048², regions and labels read from the original |
| **Metal toolbox** | Poly Haven's olive-green toolbox rebuilt to match its textures: edges chipped to rust, fine scratches, brass latches | 2048², regions and badge read from the original |
| **Props from one photo** | Five Poly Haven props (fire alarm, welding cart, gas bottle, ammo can, TV) textured from a single reference photo with `tools/vtd_prop.py`, scored against the originals | parts from numbered UV islands, text as 3D decals, wear from `library/conditions.json` |
| **Gaming console** | Poly Haven's black console rebuilt from a brief and measured against its own textures (all 108 checks pass): glossy shell with a fine dust film in its color, dust at the lips of the openings, dirt that is never a part and never has a hard outline the original lacks, a polished chrome logo read per texel from the original | 2048², regions, inlays and feet read from the original |
| **Worn metal rack, two ways** | Poly Haven's steel shelving textured twice: from its photo only (`worn_metal_rack_photo.json`, score 41.0) and from its original textures (`worn_metal_rack.json`, score 13.9, all 91 checks pass). The photo version read the colors right but missed what only the maps show: matte even paint (roughness 0.74), bare steel along the frame edges, shelves of oxidised steel that is not metallic, a tone per face, pits and polished scuffs | parts from UV islands, new `corrosion_pits`, `polished_scuffs`, `worn_metal_grain` imperfections |

The jerrycan and the barrier use CC0 models from [Poly Haven](https://polyhaven.com) for
geometry only (the jerrycan's own textures serve only as the reference to measure against);
every texture is made by the tool. The crate and the drum are modelled in the
repository. Each folder in [`examples/`](examples) has its recipe and the steps to rebuild it.

## How it works

1. **Bake mesh maps** in Blender: world-space normals, position, curvature, ambient
   occlusion and a material id map (`tools/blender/bake_mesh_maps.py`). Several texture
   sets baked from one file share one 3D frame, so the ground is in the same place for all
   (`--material TS_Body` bakes one set; `--id-attribute` splits parts by a color-id vertex
   color when the set names do not say what is paint, rubber or chrome).
2. **Write a recipe**: material layers from bottom to top, each limited by a mask, plus the
   object's story.
3. **Composite** with `tools/layer_composite.py`: basecolor, roughness, metallic, 16-bit
   height, OpenGL normal and a packed ORM map.
4. **Check**: `vtd tiling check` scores visible repetition, `tools/map_stats.py` compares
   against a scanned reference.
   To match an asset's existing textures, `tools/vtd_reference.py` reads its regions,
   shape detail and printed art, and `compare` scores the result against it region by region
   ([`examples/polyhaven_generator`](examples/polyhaven_generator)).
   With only a photo, or only a description, `tools/vtd_prop.py` builds the recipe from a
   short brief: parts on numbered UV islands, colors read from the photo, a wear condition and
   text decals ([`examples/props_from_photo`](examples/props_from_photo)).
   **Look, don't trust the score**: `tools/vtd_compare.py review` renders the result and the
   original with the same camera and light and compares them in several steps (saturation
   boost, median filter, pale and dark spot maps, high-pass, hue difference, regions of the
   bake), down to where each kind of mark sits, and ends with a ranked list of differences.
5. **Preview** with `tools/blender/render_preview.py`: hero, top and detail views plus a
   turntable GIF, rendered in real time with EEVEE. While tuning layers,
   `layer_composite.py --preview 512` writes a contact sheet of every layer's mask and its
   effect on color and roughness in seconds (`--until <layer>` stops early).

Big, multi-material assets (vehicles, machines, props over ~2 m) are handled for you:

- **Real-world scale.** Presets and noise keep their size in meters, so a 9 m excavator gets
  centimeter chips and a meter of ground dirt, not patches sized for a jerrycan.
- **Material regions.** The bake writes which material each texel belongs to; names such as
  `hose`, `tyre`, `glass`, `lamp`, `chrome` (English or Portuguese) become classes. Layers take
  `"only": "rubber"` or `"except": ["glass", "lens"]`, and the rules in
  [`library/material_rules.json`](library/material_rules.json) keep chips, rust and metallic off
  rubber, glass and plastic automatically (rubber next to rusty steel still gets rust dust).
- **Smooth stays smooth.** [`library/microsurface.json`](library/microsurface.json) says how much
  fine relief each material and each kind of wear really has: paint, plastic and machined metal
  get a little, rust and concrete a lot, and scratches, dirt, dust and stains none (they show in
  roughness and color only, as on a real object).
- **Global wear level.** `"wear": "light"` (default), `"medium"` or `"heavy"` scales every wear
  and dirt layer at once; `"medium"` is how presets looked before.
- **Decals.** A `"decal"` layer projects a PNG (numbers, warning labels, logos) onto the mesh in
  3D, wherever the UVs are; the wear layers above age it with the paint
  (`tools/vtd_decals.py locate` finds the spot from a pixel of the texture).

```json
{
 "size": 4096,
 "story": "Carried by the handles, dragged on its base, left in the sun.",
 "layers": [
  {"name": "paint", "material": "steel_painted", "params": {"color": [0.2, 0.235, 0.135]}},
  {"name": "sun_fade", "adjust": {"saturation": -0.4, "brightness": 0.035},
   "mask": {"source": "preset", "name": "sun_fade"}},
  {"name": "handles_worn", "fill": {"basecolor": [0.14, 0.13, 0.12], "metallic": 0.45},
   "mask": {"source": "map:curvature", "levels": [0.58, 0.68],
            "ops": [{"op": "multiply", "source": "map:position", "channel": "g", "levels": [0.86, 0.92]}]}},
  {"name": "ground_grime", "fill": {"basecolor": [0.24, 0.19, 0.13], "roughness": 0.9},
   "mask": {"source": "preset", "name": "ground_dirt"},
   "detail": {"source": "grunge", "name": "dust", "color": 0.35}}
 ]
}
```

## Library

| | What | In a recipe |
|---|---|---|
| Scans | 48 scanned surface materials (wood, metal, rust, concrete, plaster, brick, stone, ground, asphalt, tiles, roofing, fabric, leather), downloaded on first use and cached | `{"textures": "scan:rough_wood", "scan_res": "4k"}` |
| Materials | 12 procedural PBR materials (bare, painted and galvanized steel, rusted iron, aluminum, copper, brass, rubber, plastic, concrete, painted plaster, cardboard) | `{"material": "steel_painted"}` |
| Mask presets | 12 wear and dirt masks (edge wear, chips, cavity dirt, ground dirt, top dust, drips, rust, water stains, scratches, sun fade, handling wear) | `{"source": "preset", "name": "edge_wear"}` |
| Grunges | 12 procedural grunges (spots, speckle, pitting, blotches, mottle, scratches, fibers, smudges, cracks, leaks, dust, splatter) | `{"source": "grunge", "name": "leaks"}` |

See [`library/README.md`](library/README.md). Contact sheets: `tools/material_sheet.py`,
`tools/mask_sheet.py`, `tools/grunge_sheet.py`.

## Setup

Requirements: Rust 1.85+, Python 3.11+, Blender 4.2+ (baking and previews), and
[just](https://github.com/casey/just) (optional).

```
cargo build --release      # the vtd CLI: seamless tiling, tiling check, normal from height, ORM packing
just python-deps           # .venv with numpy, pillow and numba (fastest compositing; without
                           # numba it runs multi-threaded numpy, about 3-5x slower than numba)
python -m pytest tests -q  # compositor tests (numpy and pillow only)
just fetch-scans           # optional: download the whole scan library for offline work
```

## Using it with AI agents

[`skills/`](skills/README.md) holds agent skills (`SKILL.md` files). `vtd-texturing` teaches
the pipeline; `vtd-realistic` teaches how to make it look real: physical value ranges, the
storytelling rules for wear and dirt, colour change over time, and the visual checks to run
before calling a texture done; `vtd-render-compare` is the visual review every result goes
through before anyone calls it done. Point your agent at them and describe the object.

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
