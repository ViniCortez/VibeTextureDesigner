# Roadmap: Substance Painter and Designer level, and past them

Written 2026-12-17 from what VTD has today and what Painter and Designer offer.

Painter is a painting tool: the artist decides where each mark goes. Designer is a graph tool:
the artist builds the material node by node. VTD is neither: an agent reads a story, a photo or
the original textures, writes a recipe and measures itself against a reference. So the goal is
not to copy their interfaces. It is to have the same power underneath (nodes, layers, anchors,
bakers) and to win where they do not reach: placement by cause (use, rain, dust), automatic
measurement against a reference, rules that do not regress, batches of props with one story,
and control by language.

## Where VTD stands

| Feature | Painter | Designer | VTD |
|---|---|---|---|
| Layer stack with masks | yes | (graph) | yes (JSON recipe) |
| Blend modes per channel | yes | yes | **yes** (`blend`, this branch) |
| Anchors (a mask reads another layer) | yes | n/a | **yes** (`layer:<name>`, `stack:<channel>`) |
| Height blend | yes | yes | **yes** (`height_blend`) |
| Layer folders | yes | n/a | no |
| Mask generators | yes | yes | 15 presets + baked-map sources |
| Smart materials and masks | yes | (sbsar) | partly: 12 procedural materials, presets, conditions |
| Filters (slope blur, directional warp, sharpen, HSL, curves) | yes | yes | blur, warp, breakup, levels, gamma, soften |
| Node graph with exposed parameters | no | yes | partly: masks are trees, presets take params |
| Atomic nodes (tile sampler, flood fill, distance, histogram scan) | n/a | yes | no |
| Pixel processor | n/a | yes | no |
| Bakers | high to low normal, AO, curvature, thickness, position, ID | yes | AO, curvature, normals, position, ID |
| Projected decals | yes | no | yes (text becomes a decal) |
| Photo to material | no | Sampler | partly: colors and parts from a photo |
| Score against a reference | no | no | yes, per region, with checks |
| Rules that do not regress | no | no | yes, 37 rules with checks |
| Real-world scale | partly | no | yes |
| Export presets | yes | yes | packed ORM only |
| UDIM | yes | n/a | no |
| Live viewport | yes | yes | renders and GIFs |

## Priorities

### P0: the base that unlocks the rest
1. **Anchors** (`"source": "layer:<name>"`, `"stack:height"`...). Done.
2. **Blend modes per channel** (`"blend": {"basecolor": "multiply", "roughness": "add"}`). Done.
3. **Height blend** (`"height_blend": {"level", "contrast", "offset", "invert"}`). Done.
4. **Missing filters**: slope blur, directional warp, sharpen, curves, HSL per layer, histogram scan.

### P1: graphs and library
5. **Reusable graphs**: masks and materials as named graphs with inputs, outputs, exposed
   parameters, a cache per node and a preview sheet. A smart material is such a graph
   (material + wear + dirt + parameters).
6. **Designer nodes**: tile sampler / shape splatter (rivets, bolts, grille holes, pebbles in
   mud), flood fill (random value per board, tile or part), distance, a safe pixel processor
   (numeric expressions in the recipe).
7. **More bakers**: high to low normal, thickness, height, bent normals, **sky visibility**
   (rain, sun and dust follow it) and **distance to the island or part edge**.

### P2: production
8. **Export presets**: UE5 (ORM, DirectX normal), Unity HDRP mask map, URP, glTF, Godot,
   8/16 bit, file name templates, UDIM.
9. **Live viewport** in the browser (three.js) with exposed parameters as sliders.
10. **Paint by instruction or by marking**: "more dirt on the left handle" becomes a mask from
    3D position and part names; a scribble on a render is projected onto the model.

### Past Painter and Designer
11. **Ageing over time**: rain running down the real geometry, dust settling by sky
    visibility and wiped where touched, sun fading by orientation, rust born in chips and
    growing with moisture. Painter and Designer imitate; VTD can simulate.
12. **Photo to full material**: roughness, wear and dirt placement read from photos, scored
    against the photo in a render with the same light.
13. **One story for a whole scene**: many props with the same dirt, sun and scale, with the
    consistency measured.
14. **Explain every mark**: each stain carries its cause, so it can be reviewed and changed by text.
15. **Regression runs**: every example rebuilt and scored on every change.

## Build order
- Done: 1 to 3, with tests. Next for them: a Poly Haven prop where they give a measured gain
  (a first try on the wooden crate showed its thin edge islands need item 7's edge distance first).
- Next: 4 and 7 (sky visibility and edge distance), which ageing (11) needs.
- Then: 5 and 6, export (8), viewport (9).
- Poly Haven training continues alongside and measures every new feature.
