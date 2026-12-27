# Roadmap: Substance Painter and Designer level, and past them

Written 2026-12-17, brought up to date 2026-12-23.

Painter is a painting tool: the artist decides where each mark goes. Designer is a graph tool: the artist builds the material
node by node. VTD is neither: an agent reads a story, a photo or the original textures, writes a brief and measures itself
against a reference. So the goal is not to copy their interfaces. It is to have the same power underneath (layers, anchors,
bakers, filters) and to win where they do not reach: placement by cause, measurement against a reference, rules that do not
regress, many props with one story, and control by language.

## Where VTD stands

An honest table: "yes" means that it is there and used on the trained props.

| Feature | Painter | Designer | VTD |
|---|---|---|---|
| A usable material in minutes, by hand or by words | smart materials | (sbsar) | **one sentence** (`{"object": "used green steel jerrycan"}`), or a brief |
| Library | thousands of materials with Adobe's assets | the same | small: 22 materials, 48 scans, 19 mask presets, 19 grunges |
| Painting by hand | yes | no | no: places are named in words, by part, height, box or mask |
| Layer stack with masks | yes | (graph) | yes (JSON recipe) |
| Blend modes per channel, height blend | yes | yes | yes (`blend`, `height_blend`) |
| Anchors (a mask reads another layer) | yes | n/a | yes (`layer:<name>`, `stack:<channel>`) |
| Layer folders | yes | n/a | no |
| Mask generators | yes | yes | yes, by share of the surface (`dissolve`), in 3D, so nothing breaks at a seam |
| Marks that run down the real surface | no | no | yes (`runs`), across UV islands |
| Color and gloss that follow the shape | by hand or generators | by hand | yes, on every prop (`exposure`) |
| Grain measured on real surfaces, one texel to a hand | no | by hand | yes (`library/spectra.json`, 33 surfaces) |
| Values per part, face or board | (UV or ID masks) | flood fill | yes (`random`) |
| Filters | many | many | blur, warp, levels, gamma, torn softening, HSL and contrast shifts. No slope blur, sharpen or curves |
| Tile sampler, shape splatter (rivets, grilles, weave) | alphas and stamps | yes | no |
| Node graph, pixel processor | no | yes | no: masks are trees, presets take parameters |
| Bakers | high to low normal, AO, curvature, thickness, position, ID, bent normals | yes | position, normals, ID, UV islands, near and far AO, near and wide curvature, rounded edges, sky, shelter. No high to low, no thickness |
| Decals in 3D | yes | no | yes, text and signs too |
| Photo to material | no (Sampler) | no (Sampler) | partly: colors, gloss hints and parts are read, marks are placed by eye |
| Score against an original | no | no | yes: character and match per channel, worst places on a board |
| Rules that do not regress | no | no | yes: 63 rules, 42 numbered checks, 7 props rebuilt after a change |
| Real size in meters | partly | yes | yes |
| 16-bit maps | yes | yes | yes |
| Export presets (Unreal, Unity, glTF), UDIM | yes | yes | no: PBR maps and a packed ORM |
| Live viewport | yes | yes | no: renders and GIFs |
| Speed | real time | seconds | under 2 minutes for a 2K set on one core, bake apart |

Against the original textures of the trained props:

- From the original's maps: character 57 to 76 of 100, match 40 to 54. Best the painted stool and the jerrycan, weakest the ceramic pot.
- From a photo: character 43 to 56, match 26 to 39. Best the brass pot, weakest the ceramic pot. The table is in
  `skills/vtd-texturing/references/measuring.md`.

## Done

- **P0** (17/12): anchors, blend modes per channel, height blend.
- **Fields that ageing needs** (22/12): shelter, sky visibility, wide curvature, a tone per face, distance to island edges and folds, drops that
  run down the surface, random values per part.
- **Wear by share of the surface**, torn dirt edges, grain at every size, calm that thins marks and keeps the grain (22-23/12).
- **One sentence is a brief**, in English and Portuguese, and every misspelt key is named (23/12).
- **Regression runs** (`tools/vtd_regress.py`) and a measurement that agrees with the eye (`tools/vtd_look.py`) (22/12).
- The compositor needs no Rust binary and reads and writes 16 bits. The commands are written for Linux, macOS and Windows; this
  version has only been run on Linux.

## Next, by what the eye gains

1. **Relief of features in photo-only mode.** Dents, folds, creases and crushed corners decide whether board, leather and sheet look real. They are drawn by
   rule now and are still weaker than the originals'.
2. **Shapes that repeat with variation**: rivets, bolts, grille holes, pebbles in mud. Cloth has its weave. The one big gap against Designer.
3. **Surfaces that are missing**: velvet, carpet and printed cloth, wood with knots and cathedral grain, zinc with straight crystals, glazes of two colors.
4. **Marks read from the photo**: where the wear and the dirt sit, not only the colors, scored in a render with the photo's light.
5. **High to low normal, thickness and bent normals** in the bake.
6. **Export presets**: Unreal (ORM, DirectX normal), Unity mask map, glTF, 8 or 16 bits, file names, UDIM.
7. **Change by words or by marking**: "more dirt on the left handle", or a scribble on a render that becomes a mask.
8. **A live viewport** in the browser with the brief's keys as sliders.

## Beside the main road: stylized (experimental)

Realistic is what VTD is for. A hand-painted style runs beside it since 27/12, opt-in (`"style": "painted"`, `tools/vtd_paint.py`). Before it can
drop the word experimental: light that does not come from one fixed side, lettering that survives the brush, painted chips and cracks with a shape of their
own, and checks with numbers for it, as the realistic side has.
9. **Filters**: slope blur, directional warp, sharpen, curves.
10. **Saved looks**: a finished brief as a named preset with parameters (what a smart material is).

## Past Painter and Designer

- **Ageing over time**: rain on the real geometry, dust by the open sky and wiped where touched, sun by direction, rust born in chips and growing with
  moisture. The fields are there; a clock is not.
- **One story for a whole scene**: many props with the same dirt, sun and scale, and the likeness measured.
- **Every mark can explain itself**: each layer of the default wear already carries its cause (`why`); a report per prop does not exist yet.

Poly Haven training goes on beside this and measures every new feature.
