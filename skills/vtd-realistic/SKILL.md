---
name: vtd-realistic
description: Use for photorealistic texturing with VibeTextureDesigner (or any PBR texturing) - calibrating roughness, albedo, metalness, microsurface normals, grunge, dirt, rust, wear and dust so the asset looks like the real object or matches a reference. Load together with vtd-texturing. Not for stylized looks.
---

# Realistic texturing

Goal: the asset must read as the real object, made of real materials, with the history a
real one would have. Nothing may look procedural, uniform, or "applied". Every value and
every mask has a physical reason. Use vtd-texturing for the commands; this skill decides
what to put in the recipe.

## 1. Before texturing: understand the object

Write a short brief (5-10 lines) before the first recipe:
- What it is made of, layer by layer (e.g. hot-rolled steel, primer, enamel paint).
- How it is made (seams, welds, rolled rims, casting, injection molding, machining marks).
- Age and environment (new / used / abandoned; indoor, outdoor, wet, dusty, industrial).
- How it is used and handled: where hands, feet, tools, ground and other objects touch it.
- Orientation in the world: which faces point up (dust, water, sun), down (splash dirt).

### References are mandatory

Never texture from memory. Before the first recipe, search the web for references of
**the exact object the user asked for** (not a generic material), in the condition and
environment the user described, even when the user sent a reference of their own. Real
photos show how the texture behaves naturally on that object: where it wears, where dirt
stops, how color varies across one surface. That behavior is what the texture must copy.

- Gather 8-15 photos from several sources. Run 3-5 searches that each target something
  different: the whole object ("weathered wooden shipping crate"), its condition and
  environment ("old crate outdoors rain stained"), close-ups of each material ("grey
  weathered pine plank grain close up", "rusty nail head in wood"), and the faces the
  camera will see (top, sides, bottom edge, fittings).
- Prefer real photographs over renders, concept art and game assets: those repeat the
  look of other textures, not reality.
- Build a contact sheet, look at it, and keep it in the job folder (never in the
  repository: stock photos are watermarked and copyrighted). Use the references only to
  study the look; never copy pixels from them into textures.
- When the photos disagree, follow the condition the user asked for; when the user said
  nothing, pick the most common look in the set and say which one in the report.
- After each render, put it next to the contact sheet and list what still differs.

For each reference, describe it in the brief's terms, then list every visible effect
with its location, size and strength (e.g. "rust 1-2 cm wide along the top chime, drips up
to 10 cm below hoops"). Note where each effect is concentrated and where it is absent:
real dirt and rust gather in specific places and leave others clean. Sample colors from
evenly lit areas, not highlights or shadows. The user's reference wins over web
references, and both win over any default value below.

The model must be realistic too: real dimensions, real construction details, bevels on
every edge (real edges are never razor sharp; 1-5 mm on metal parts, larger on cast or
molded parts). Without bevels, curvature masks have nothing to grip and wear looks painted.

## 2. Base materials: scanned first, procedural last

Natural materials (wood, stone, concrete, bark, soil, fabric, leather, worn metal) only look
real from real data. The first attempt is always to find existing material textures; build a
material procedurally only when nothing suitable exists.

Order of attempts:
1. **The built-in scan library**: 48 Poly Haven (CC0) surface materials - wood, metal,
   rust, concrete, plaster, brick, stone, ground, asphalt, tiles, roofing, fabric, leather.
   `python tools/vtd_scans.py list [--category wood]` shows ids and real size in meters; a
   recipe layer uses one as `{"textures": "scan:<id>"}`. The first use downloads it into
   the local cache (`.cache/scans`), later jobs reuse it: never delete the cache.
2. **Other CC0 scans** when nothing in the list fits: ambientCG (ambientcg.com) and Poly
   Haven, `python tools/fetch_material.py search "<query>"` and `... get <source:id> --out <dir>`
   (writes basecolor/roughness/normal/height plus source.json with license and real size).
   Search the exact material and condition seen in the references ("weathered wood planks",
   "rusted iron"). Download 2-4 candidates at 2K and compare them with the reference contact
   sheet before picking. Delete these downloads once the final maps are composited; keep
   source.json (or a short note) so the job can be redone.
3. **Materials of other props**: textures of a similar CC0 or user-supplied asset often
   carry the right wear (board ends, nail rust, gap grime). Same license rules.
4. **Edited photos** when no PBR set fits: take several real photos of the material
   (license permitting), crop flat evenly lit areas, remove lighting (divide by a heavy blur),
   make them tileable (`vtd seamless fix`, check with `vtd seamless check`), build height
   from detail luminance and the normal with `vtd pbr normal`, and set roughness from the
   physical table below, varied by the height or a grunge.
5. **Procedural library materials** (`library/materials`, `{"material": "<id>"}`): for
   man-made, uniform surfaces (paint, plastic, powder coat, machined metal) or as a
   fallback, and for masks and variation.

Then edit the chosen textures to match the references: color grade (`tint`, `saturation`,
`brightness` in the recipe), roughness remap to the physical range, normal strength.
Wood grain must run along each board: lay UVs out with U along the board's long axis (see
`examples/wooden_crate/prep_crate.py`) and use `uv_rotate` if the texture's grain runs
the other way. Give each board its own look (offset, tint) through a per-part id map
(`bake_mesh_maps.py --attribute part_id`): real boards never match.

## 3. Physical value ranges

Base color is albedo: no lighting, no baked shadows, no specular highlights. Keep
non-metals inside 30-240 sRGB (charcoal ~50 is the darkest real material, fresh snow ~240
the brightest). Metals use their reflectance color, metallic = 1, and are never dark:

| Metal | Base color (sRGB, approx.) |
|---|---|
| Iron / steel | 196, 199, 200 |
| Aluminium | 232, 234, 234 |
| Copper | 250, 208, 192 |
| Gold | 255, 226, 155 |
| Brass | 246, 228, 173 |
| Chromium / nickel | 220, 223, 221 |

Metallic is binary: 1 for bare metal, 0 for paint, rust, dirt, dust, plastic, wood, stone.
Values between 0 and 1 only in thin transitions at mask edges. Rust and oxide are not metal.

Roughness by surface (0 mirror, 1 fully diffuse):

| Surface | Roughness |
|---|---|
| Polished metal, chrome | 0.05-0.2 |
| Bare steel worn smooth by contact (edges, handles) | 0.2-0.4 |
| Brushed metal | 0.3-0.45 |
| Raw / hot-rolled steel, cast iron | 0.45-0.7 |
| Rust | 0.75-0.95 |
| Gloss paint, car paint | 0.1-0.3 |
| Satin enamel (new) | 0.3-0.45 |
| Aged / weathered paint | 0.5-0.7 |
| Powder coat | 0.45-0.6 |
| Glossy plastic | 0.2-0.35 |
| Matte plastic | 0.5-0.7 |
| Rubber | 0.7-0.9 |
| Varnished wood | 0.25-0.45 |
| Raw wood | 0.6-0.85 |
| Concrete, stone | 0.7-0.95 |
| Finished leather (seen and touched faces) | 0.35-0.45 |
| Leather in gaps and folds nobody reaches | 0.7-0.8 |
| Fabric | 0.8-1.0 |
| Dust, dry dirt, mud | 0.85-1.0 |
| Wet surfaces, oil, grease | 0.05-0.25 |
| Glass | 0.0-0.05 |

Use `roughness_remap` on every material layer to land it inside its row. Real roughness is
never one value: keep 0.05-0.15 of variation from the material's own texture, and let
fingerprints, smudges and wear shift it locally.

## 4. Microsurface (normal and height)

- Scale first: set `tile` so the texture's features have real-world size. Measure the
  UV span of the asset in meters (circumference, length) and divide by the size of the
  material sample (most library materials represent about 1-2 m per tile). Scratches are
  0.1-1 mm wide, paint orange peel is a few mm, rust pits 1-5 mm.
- Paint over metal: very low normal strength (orange peel 0.15-0.3); paint hides the metal
  grain below it.
- Bare metal: directional grain for brushed or machined parts; smooth for worn contact areas.
- Rust: rough, raised, highest normal strength (0.8-1.2), slightly above the paint
  (`height_offset` +0.005..+0.02).
- Chipped paint: the exposed layer sits below (`height_offset` -0.02..-0.05) so the composite
  height gives a visible paint step on the chip border.
- Dirt and dust fills flatten detail: low or no own normal, small positive height.
- Check `height_normal_strength` on a close-up render: chip steps visible but no "embossed"
  look. Lit surfaces must not look wet or bumpy unless they are.

## 5. Wear, rust, dirt, dust: where and why

**Storytelling comes first: this is the most important rule of texturing.** Before writing
any layer, write down the object's history in 4-6 lines: how it is used and handled (where
hands grip, what it is dragged on, dropped on, strapped to, filled from), where it stands,
how old it is, the weather it sees. Every wear and dirt layer then answers one line of that
story and is confined to the place where that thing happens: worn paint on the handles it is
carried by, chips on the corners it is dropped on, scrapes on the base it is dragged on,
stains running down from the opening it is poured from, rust starting in those chips and in
seams, dust in recesses and on top. Large faces stay mostly intact. A wear or dirt pattern
spread evenly over the whole object (noise with a threshold, a material's built-in chips)
is wrong, however good it looks up close. Build region masks from the baked maps:
`map:position` (bounding box normalized: r = x, g = up, b = depth) cut into bands and boxes
with `levels` and `invert`, multiplied by curvature, AO and up/side-facing masks.

**Damage spreads and breaks; it never follows the edge as a band.** A curvature or AO mask
multiplied by a grunge only cuts pieces out of a strip that still traces the relief. Real
worn paint, chips, rust and packed dirt spread from the edge into the face in some stretches,
are absent in others, and end in a jagged, broken border. Shape every wear, rust and dirt
mask with `"breakup"` (it runs before `levels`): `{"amount": 0.8-1.0, "spread": 12-28 (px of a 2048 map),
"scale": 6-10}`, with `levels` around [0.6, 0.72] so whole stretches drop out. Example:
`{"source": {"source": "map:curvature", "levels": [0.5, 0.56], "blur": 3}, "ops": [region],
"breakup": {"amount": 1.0, "spread": 28, "scale": 8}, "levels": [0.6, 0.72]}`. Grunge
multiplied on top is still fine for texture inside a mask, never for its outline. Never put
`grow` in the same spec as `breakup`: grow runs after levels and closes the gaps again (a
continuous rust strip on the jerrycan base); grow in a nested source instead.

**Human handling is part of every story.** For any object people touch, list the contact
points and give each its own layer: where hands grip and carry (handles, lids, rims, hand
holds), what is opened and closed (caps, latches, doors, drawers), what is kicked, stepped
on, rolled or lifted (base corners, chimes, forklift slots, lifting eyes). Contact areas
show paint thinning to bare or oxidized material, polish (lower roughness) and darkened
hand grime, fading out softly from the most used spot. Examples: a fuel can wears on its
three handles and around the spout; a crate on its hand holes, lid edges and bottom
corners; a drum on its top chime and around the bung; a concrete barrier at its lifting
points and forklift slots.

**Plan every source of ageing, not only dirt.** Go through this checklist for each object
and keep every line that its story supports:

| Source | What it does | Where | How (layers) |
|---|---|---|---|
| Human handling | thinning, polish, hand grime | grips, rims, openings, lifted/kicked spots | region masks from position + curvature, soft falloff |
| Time and sun (UV) | colour shift: paint fades and loses saturation, chalks pale and rough; red/orange fade most; varnish and plastics yellow; wood greys; black goes brown-grey | faces that see the sky (up and sun side), strongest on top | `adjust` layer (saturation -0.3..-0.6, brightness +, roughness +) masked by up-facing normal + broad noise |
| Oxidation and patina | steel to rust, copper/brass to brown then green, aluminium to dull grey | chips, edges, seams, where water stays | rust/patina material masked by chips grown + cavity |
| Water | rain streaks under edges and openings, tide lines, mineral stains, wet-dry rings | below every ledge, hole and seam; bottoms | `leaks`, `border` of a stain mask |
| Environment | ground splash, mud, dust settling, soot, moss/lichen on shaded damp concrete or wood | lower band, up-facing ledges, recesses | ground/top/cavity presets with `detail` |
| Use-specific | fuel/oil spills under spouts, burns, paint drips, tape residue | at the cause | one layer per cause |

Colour shift is relative: fading changes the paint that is there, it does not paint a new
colour on top. Use an `adjust` layer for it, and fills only for deposits (dirt, dust, rust).

Wear and dirt edges are never a single hard cut: give each a soft falloff (`blur`, wide
`levels`, `warp`) plus breakup noise, and a transition layer around it (thinned paint,
dirt halo). Every dirt, dust and grime fill gets `detail` (a fine grunge such as `dust` or
`speckle`) so it keeps grain up close instead of reading as blur.

**No straight lines that the object does not explain.** Before calling a result done,
look at the close-up for straight cuts, bars and stripes. Known causes and fixes:
- A `map:position` band is a flat 3D plane. The compositor bends it with 3D noise by
  default (`wobble` 0.03); keep the band's `levels` wide (0.08+) and never set wobble 0.
- A mask that follows a crease exactly (thin concave or convex curvature band) draws a
  ruled line along the crease. Widen it with `grow` + `blur`, use `gamma` so it is dense in
  the crease and fades out, break it with noise, and keep its roughness close to the
  surface around it (a strong roughness step reads as a bright line).
- A streak grunge (`leaks`) cropped by a region mask leaves a few disconnected bars.
  Streaks must start at their cause (spout, ledge, hole, loop) and fade downward; use thin
  streaks, high density, haze and warp, and a wide soft region.
- A region meant for one part (handles) that also touches another part (spout clamp)
  prints its pattern there: exclude the other part with another position or part mask.
- A boundary between two parts (lifting loops above a concrete top) may be a hard cut on
  purpose: set `"wobble": 0` on that position band to say so.
- `"invert"` next to `"ops"` in the same spec inverts the combined mask, not only its
  source: a lower band multiplied by splatter turns into the whole surface with splatter
  holes. Nest the source: `{"source": {"source": "map:position", "invert": true, ...},
  "ops": [...]}`.
- `"invert"` runs before `"levels"`. For the bottom 8 % of an object use `"invert": true,
  "levels": [0.92, 0.985]`; `"levels": [0.04, 0.1]` with invert selects g < 0.9, almost
  the whole object. Check each layer's coverage with `--save-masks`: a "bottom chime"
  layer that covers 20 % of the texture is this mistake.
- Baked maps are 8-bit. Narrow `levels` on curvature or AO (a range under about 0.08)
  stretch a few gray steps to 0-1 and draw square blocks in a close-up: add `"blur": 3`
  on that map source (blur runs before levels).
- Thresholded noise and dot grunges make round discs, which read as bubbles in a close-up.
  Shapes of real flecks and motes are irregular: check the close-up for circles.
- The compositor warns (`WARNING ...`) about narrow position bands, an inverted position with low levels and an invert
  that flips the ops; fix every warning. `--save-masks` writes each layer's final mask to
  find which layer draws a defect.

**Calibrate against a real scanned object.** When a CC0 scanned model of the same kind exists
(Poly Haven models ship their own scanned textures), fetch its maps into `.cache/reference/<id>`
and compare: `python tools/map_stats.py .cache/reference/<id> <your textures>`. Aim for ratios
near 1 on `lum_std`, `rough_mean`, `rough_std` and the three `detail_*` scales. Lessons from an
aged painted steel can (verified against its scan):
- Colour contrast is low (luminance std about 0.03-0.05). Large light/dark blotches read as
  camouflage, not age; most visible detail is fine-scale.
- Metallic is almost zero everywhere. Paint worn through on an old object shows dark
  oxidized steel (dark grey-brown, metallic 0.3-0.5), not bright metal; polished bare metal
  appears only on small spots that are rubbed constantly.
- Roughness carries the age: high mean (about 0.7) with wide spread (std about 0.18), from
  hand-polished grime to chalky, dusty paint.
- Pressed lines and recesses are dark with packed dirt (concave curvature mask).
- A base library material must not carry dirt or wear of its own: those are story layers.

Every effect follows a cause. Place it only where the cause exists:

| Effect | Cause | Where | Mask approach |
|---|---|---|---|
| Edge wear | impacts, handling | convex edges at contact height: rims, corners, handles, ribs | preset `edge_wear` (or `edge_chips` for paint), levels so only the sharpest edges show |
| Scratches | sliding contact | large flat areas, oriented along use (horizontal on rolled objects) | preset `surface_scratches` (grunge `scratches`), low coverage |
| Rust | exposed metal + moisture | grows out of chips and scratches, in seams and crevices where water stays, under rims | preset `rust_edges` x grown edge-wear mask (`mask_ops` multiply with `grow`), `rust_spots` on flats, max with `drips` levelled to the strongest drips |
| Rust drips | water carrying oxide down | below rusty rims, bolts, seams; always vertical, downward | preset `drips` or the `streaks` source; never on up-facing surfaces |
| Cavity grime | dirt carried into recesses | AO-dark creases, inner corners, around bolts | preset `cavity_dirt` |
| Ground dirt | splashes from the floor | bottom 5-20 % of height on props, up to ~1 m on vehicles and machines, soft upward gradient, heaviest at the wheels/tracks | preset `ground_dirt` (`reach_m` caps it in meters), low opacity |
| Dust | settling particles | up-facing surfaces only, a thin film everywhere and thick against walls, rims and fittings; cleaner where touched | up-facing x patchy `noise` x AO with `edge_falloff` (100-200 px), `levels` with a negative low end keeps a thin film in the open |
| Standing water | rain on horizontal panels | recessed lids, trays, floors; water runs to the low side and against walls, so puddles hug the rim instead of floating in the middle | puddle field = `noise` (scale 2-3) `average`d with AO `edge_falloff` (~200 px) inside the spec's `ops`, then tight `levels`; faint sediment fill (opacity 0.2) broken by fine `noise`. Plain thresholded noise gives large flat "continents": wrong |
| Tide lines | puddles drying out | several faint, broken rings at older water levels, never one continuous dark line (that reads as a crack) | the same puddle field at two or three `levels`, each with `border` 4-8 px, opacity 0.2-0.35, x broken `noise` |
| Rust pits | paint failing under standing water | small clustered spots inside the puddle zone | puddle field `grow`n x fine `noise` (scale 30-40) with tight `levels` |
| Rust from standing water | paint failing where water stays longest | a band along the inside of rims and around fittings, ragged, creeping inward; the inner wall of a rim (between lid and lip) rusts too and must not stay clean | up-facing x AO `edge_falloff` 100-150 px x `warp` x `noise`; for the rim wall a band of position up (top 2-5 % of height) x side-facing x `noise` |
| Grease, oil | handling, filling, leaks | around caps, bungs, handles, valves; dark, glossy (roughness 0.2-0.4) | inverted AO of the fitting with `grow` and `warp` x `noise` |
| Sun bleach | UV light | up- and sun-facing paint, lighter and less saturated, uneven | up-facing x large `noise`, desaturated fill at low opacity |
| Rain streaks | runoff down vertical walls | below rims, hoops, edges; thin vertical lines | `noise` with scale [40-60, 1-2, 40-60] (stretched along up) x side-facing band of world normal g |
| Leaks, stains | liquids | below openings, vertical streaks | grunge `leaks`, preset `water_stains` |

Example (55-gallon drum, outdoor, moderate age, from photo references): `examples/oil_drum/recipe.json`.

Coverage targets (from the composite log `coverage`, on the used UV area):
- Light use: edge wear 1-4 %, scratches 1-3 %, rust 0-2 %, dirt 5-15 %.
- Moderate use: edge wear 4-10 %, scratches 3-6 %, rust 2-8 %, dirt 10-25 %.
- Heavy / abandoned: edge wear 10-25 %, rust 10-40 %, dirt 20-40 %.
More is not more realistic. Prefer fewer, well-placed effects. The recipe's `"wear"` level
does this globally: start at `"light"` (default) and raise it only when the story says
so (`"medium"` working machine, `"heavy"` wreck).

**Every material ages its own way.** One wear stack applied to the whole object is the
most common mistake on multi-material assets (painted body, rubber hoses, glass, lamps,
chrome rods). Bake with material ids, check the classes in the log, and let
`library/material_rules.json` hold each effect to the materials it happens on:
- Rubber (hoses, tyres, seals): never chipped, never rusted, never metallic. It gets dust,
  dirt, grey sun-faded patches and, where it rests on rusty steel, a little orange rust
  dust (run-off), not rust patches.
- Glass and lamp lenses: dust and grime in the corners, film on the low part, no chips, no
  rust, no paint; their paint never runs past the lens mesh (`"only": "lens"`).
- Chrome rods: clean and bright where the seal wipes them, dirt at the ends, no fading.
- Bare steel (tracks, teeth, buckets): polished by use on contact faces, rust in recesses,
  no paint chips (there is no paint).
- Paint: chips on edges hit by use, fading on top, ground dirt from the bottom.

**Scale is part of the story.** A 9 m machine is not a 1.6 m prop scaled up: chips stay a
few centimeters, mud reaches about a meter, dust settles on the top surfaces. Keep the
recipe's `physical_scale` on and never scale preset sizes by hand for a big object.

## 6. Breaking the procedural look

- Visible repetition is never acceptable, at any distance. Check every large flat area
  (lids, panels, floors) in the top and detail renders: the same blotch twice is a fail.
- Tiled materials (`tile` > 1) always get `detile` (stochastic hex tiling). Add
  `"rotate": true` for materials without direction (rust, concrete, grime); keep it off for
  brushed, rolled or grained surfaces.
- Large-scale variation (patches of dust, faded paint, puddles, streaks) comes from the
  `noise` and `grunge` mask sources: they are evaluated in 3D on the position map, so they
  never repeat and have no UV seams.
- Accumulation is concentrated, not uniform: build masks from a cause (AO with
  `edge_falloff`, up-facing, fittings) and break them with `warp`, `noise` and grunges. A
  mask that covers a flat area evenly is wrong.
- Check bare-metal edges after breaking them: a band of uniform bare steel is as wrong as
  a band of uniform rust. Wear leaves paint remnants and rust grows in it.
- Use different `seed` values per layer.
- No uniform bands or hard levels: soften transitions with `mask_blur` and wide
  `mask_levels`; real dirt fades out.
- Colors vary: dirt is not one brown, rust has dark and orange areas, paint fades unevenly.
  Use materials rather than flat fills where the surface is large and visible.
- Effects stack in time order: base material, then paint, then wear through paint, then
  rust in the wear, then dirt and dust on top of everything.

## 7. Validation (before handing over)

Render hero, top and detail views (render_preview.py) in neutral daylight and check:
1. Albedo: no non-metal below 30 or above 240 sRGB; metals bright; no baked lighting.
2. Metallic is 0/1; rust, dirt and paint are 0.
3. Roughness: each material inside its table row; highlights break up naturally.
4. Normal: lit from the expected side (not inverted), no seams, no blocky or stretched
   areas, scale of detail plausible in the detail view.
5. Each effect sits where its cause is (section 5); nothing floats on intact surfaces.
6. With a reference: render with a similar camera and light, compare side by side, list
   the differences and fix them (up to three passes).
7. Coverage within the target band for the requested age.
State in the report what was checked and what is still off.
