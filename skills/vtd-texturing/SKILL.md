---
name: vtd-texturing
description: Use when texturing a 3D model or making PBR textures with VibeTextureDesigner (vtd) - baking mesh maps, wear and dirt masks (edge wear, dirt, rust, scratches, dust), procedural grunges and materials from the vtd library, scanned CC0 materials, layering them into basecolor/roughness/metallic/normal/ORM maps, previewing in Blender (stills and a turntable GIF), and reporting the tokens the texturing used. Pair it with vtd-realistic for photoreal results (or a stylized skill for stylized ones).
---

# VibeTextureDesigner texturing pipeline

`vtd` is an agent-first CLI. Every command prints JSON; read it instead of guessing. Tools
under `tools/` chain `vtd` calls into a full texturing job. All paths below are relative to
the VibeTextureDesigner checkout.

## 0. Setup (once per machine)

`cargo build --release`, then `just python-deps` (numpy, pillow and numba in `.venv`; without numba the compositor still works on multi-threaded numpy, about 3-5x slower; it prints a warning).
Blender 4.2+ is needed for baking and previews (`blender -b --factory-startup -P ...`).

## 1. Start the token meter

Texturing cost is reported to the user at the end of every job. Modeling is excluded unless
the user asks for it.

```
python tools/token_report.py mark start --label texturing
```
Before any modeling or mesh fixing, `mark pause --label texturing` (and optionally
`mark start --label modeling`); `mark resume --label texturing` when back to texturing.
Mesh-map baking counts as texturing. Forgot a mark? Add it afterwards with `--at <ISO time>`.

Then gather references (mandatory, see vtd-realistic "References are mandatory"): the
user's, plus 8-15 web photos of the exact object requested, in the same condition, from
several searches (whole object, condition, material close-ups, each visible face). Every
layer of the recipe must point to something seen in them.

Keep the meter honest: pause it for anything that is not texturing of the requested
asset - modeling, fixing the mesh, changing tools or skills, unrelated questions - and
resume it when texturing continues. Reference search, baking, masks, recipe, previews and
render iterations count as texturing.

## 2. Mesh requirements

- One non-overlapping 0-1 UV layout, islands padded, texel density as even as possible
  (`uv_overlap_pct` 0). Masks and materials are laid out in that UV space.
- Real-world scale in meters, bevels/rounded edges where the real object has them:
  curvature-driven wear only appears on edges that exist in the geometry.
- Separate parts that are separate in reality (lids, caps, handles) can share one UV set.

## 3. Bake mesh maps

```
blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- --mesh <asset> --out <job>/maps --size 2048
```
Writes 16-bit `world_space_normals`, `position`, `curvature`, `ambient_occlusion` in the
Y-up convention the masks expect (GPU automatically; seconds, not minutes). Add
`--bevel-radius <m>` (about 6 texels: 0.8 mm on a 14 cm alarm, 3 mm on a TV) for
`bevel_normal.png`, the rounded edges a high-poly bake would give; `vtd_prop.py` uses it as
the base normal. Use `--samples 64` or more when the occlusion layer is on: a 12-sample AO is
speckle. Tune
`--curvature-distance` (default 0.012 m) to the bevel size of the asset and
`--ao-distance` to its scale. Check the maps visually before going on: curvature bright on
convex edges, dark in creases; down-facing faces purple in world normals.

Game-ready assets split into texture sets (`TS_Body`, `TS_Bucket`...): bake one maps folder
per set with `--material TS_Body` (every object using that material, one shared 3D frame).
When the set names say nothing about the physical material but the mesh carries a color-id
vertex color (one flat color per part), add `--id-attribute <name>`: each id color becomes its
own region, listed with its `id_color`, and recipes select it as `"only": "*#e7ad19"` or
classify it with `"material_classes": {"*Hoses*#3c3f42": "rubber", "#959799": "metal"}`.
Saturated red ids are taken as lenses and near-white neutral ids as chrome unless the recipe
says otherwise (a red safety latch is paint: override it).

The bake also writes `material_id.png` + `material_ids.json` (which material slot each texel
belongs to, with its base color, metallic, roughness, alpha) and `mesh_info.json` (bounding
box in meters, texel size). The compositor reads them: no `bbox_size` needed, and material
classes come for free. The position map spans the whole scene's bounds (`--bbox scene`,
default), so an asset split into several texture sets (`--object` per set) gets the same
"up" and the same ground for every set; bake every set from the same file.
Give materials meaningful names in the source file (`Hose`, `Tyre`, `Glass`, `Lamp_Red`,
`Chrome`, `Paint_Yellow`; Portuguese works too): the names drive the material classes.

## 4. Find assets

Base materials for natural surfaces (wood, stone, ground, worn metal) come from scans first:
the built-in scan library (`python tools/vtd_scans.py list`, 48 Poly Haven CC0 surfaces,
used as `{"textures": "scan:<id>"}` and cached on first use; `just fetch-scans` downloads
them all for offline work), then other CC0 scans via `tools/fetch_material.py`, then edited
photos; procedural library materials last. See vtd-realistic section 2. A downloaded folder
is layered with `{"textures": "<folder>"}` (basecolor, roughness, normal, height); delete
such one-off downloads once the final maps are composited. Never delete the scan cache.
Set `tile` from the object's size and the scan's real size (`size_m` in the list): a 1 m
scan on a 0.5 m board is `tile` 0.5.

Mask order is source, channel, ops, warp, blur, breakup, invert, levels. `invert` therefore also
inverts what the ops multiplied in: to keep "crevices × noise", make the noise the source
and put the inverted AO in an op (`{"op": "multiply", "source": "<ao>", "invert": true,
"levels": [0.55, 0.85]}`). Inverting AO × noise gives camouflage blotches everywhere.
Reversed levels (`[0.37, 0.34]`) are a falling ramp, so a band is a nested source with `levels
[lo, lo+d]` times an op with `levels [hi, hi-d]` (before 16/12 a reversed pair was a hard step at
the first value, which put the drum's hoop wear on the top chime).

glTF import shares one mesh between identical parts: make every part's mesh single-user
before writing per-part or per-island attributes, or several parts share one id.


## 5. The vtd library

Everything below is evaluated in 3D on the baked position map, so nothing tiles and nothing
breaks at UV seams.

- **Grunges** (`python tools/vtd_grunge.py` lists them): procedural fields such as spots,
  speckle, blotches, scratches, leaks, cracks, pitting, fibers, mottle, splatter, dust,
  smudges. Use as a mask source: `{"source": "grunge", "name": "scratches", "scale": 1.0,
  "seed": 3}`. `python tools/grunge_sheet.py` shows them on a maps folder.
- **Mask presets** (`library/masks/README.md`): ready wear and dirt masks such as edge wear,
  cavity dirt, ground dirt, top dust, drips, rust, water stains, scratches, sun fade,
  handling wear. Use as `{"source": "preset", "name": "edge_wear", "params": {...}}`;
  `levels`, `invert` and `ops` next to it still apply. `tools/mask_sheet.py` previews them.
- **Materials** (`library/materials/README.md`): basic procedural PBR materials (bare,
  painted and galvanized steel, rusted iron, aluminum, copper, brass, rubber, plastic,
  concrete, plaster, ...). Use as a layer: `{"name": "body", "material": "steel_painted",
  "params": {"color": [0.1, 0.25, 0.15]}}`. `tools/material_sheet.py` previews them.

Natural materials (wood, stone, soil) still come from CC0 scans first (section 4).
Every surface needs roughness variation: metals show sharp highlights where worn
(roughness 0.2-0.4, metallic 1), rust and dirt are rough non-metals, damp or handled spots
are smoother. A recipe with a narrow roughness range renders flat and matte.

Bake options: `--island` also writes `island.png` (one id per UV island, red = id % 256,
green = id // 256), which `vtd_reference.py ids` needs; `--only curvature --only position`
bakes just those maps; `--samples` (default 96) sets the curvature and AO samples (12 is
plenty for a test run on CPU, where 96 at 2K takes over 20 minutes).

### Retexturing an asset that already has textures

When the job is to rebuild or match a finished texture set (a Poly Haven model, a client's
old textures), read the regions and the shape detail from it with `tools/vtd_reference.py`
and make only the colors and the wear with VTD. Steps and a full worked example:
`examples/polyhaven_generator/README.md`. In short: convert the textures to PNG
(`tools/blender/convert_textures.py`), `ids` (regions from swatches, island by island),
`clean-normal` + `detail-curvature` (bolts and ribs that exist only in the normal map),
`labels` (printed art kept from the original, under the wear), then tune the recipe until
`compare` stops dropping. Hard-won rules:
- Fill `basecolor` and material `color` params are sRGB, as a hex swatch reads.
- Used metal is dull: dark film fill first, the metal material at 40-70 % opacity on top.
- Every wear layer subtracts the label mask (`mask_ops` subtract with its path).
- Fine relief depends on texel size: small props at 2K (about 0.5 mm texels) need about half
  the paint relief of a 1 mm prop. Compare the `bump` column and set
  `"microsurface": {"materials": {"steel_painted": 0.12}}` when the result is bumpier.
- Old chips show dark, dull steel (a dark `steel_bare` or `iron_rusted`), not bright metal.
- Chips or edge wear spread over flat faces mean a bad curvature map, not a bad mask: check
  that most of `curvature.png` is mid grey. Thin-walled meshes (sheet metal) saturate it;
  `bake_mesh_maps.py` now rebakes with a shorter probe, or pass `--curvature-distance 0.0008`.
- Worked examples: `examples/polyhaven_generator`, `examples/polyhaven_toolbox`.
- `"base_normal": "<clean normal>"` carries the original's shape detail into the output.

### Dirtying an asset that already has textures (a dirt pass)

When the textures are fine and the job is a dirty or aged version (a clean stove made greasy),
keep the original as the base and add only the dirt. Worked example: `examples/dirty_stove`.
- Base layer: `{"name": "original", "textures": "<converted folder>", "effect": "base"}`
  (tile 1, no uv_rotate: it samples the original in the mesh's own UVs).
- Find where dirt comes from in the original itself: a path mask on the original
  `basecolor.png` (inverted, levels) times an up-facing, top-height mask finds the hot plates.
  Nest the levelled image as the source: ops run before invert and levels.
- Every mark needs a cause (rule 27): rings and crust round the heat source (grow minus the
  source), splatter thrown from it (grown mask times a `splatter` grunge), grease run over
  edges (`leaks`, a few thin ones), film where steam and fingers reach, grime where hands
  close, dust only a few cm above the floor in a kitchen (mopped), not the 20-40 cm of a shed.
- Subtract the source from every layer around it, or the film and splatter paint over the
  plates themselves.
- No clouds: a film changes gloss more than color (opacity 0.15-0.2, near the base color).
  Big noise patches over a white surface read as camouflage, never as grease.
- `rim_dirt` on a cooktop: `"reach": 0.8` for a thin band; 0.45 is for shelves.
- `"only"`/`"except"` by object or material name keep splatter off glass; glass has its own film
  (`"rules": false`, glass gets no dirt by the material rules).

### A prop from one photo, or from a description only

Most requests bring a mesh and a photo, or a mesh and a sentence. `tools/vtd_prop.py` turns a
short brief (parts, colors, condition, text) into the recipe. Worked examples, with scores
against the original textures: `examples/props_from_photo/README.md`.

1. Bake with `--island`. `vtd_prop.py islands <maps> --out <dir>` paints each UV island with its
   number; render that folder with `render_preview.py --textures <dir>` from the photo's side
   and the back. The printed list gives each island's share and center (0-1 of the box), which
   tells front from back and top from bottom without a render.
2. Name the parts: one per material the photo shows. The biggest part is `"rest"`; the others
   take `{"islands": [..]}`, or a rule for many small islands at once (raised letters, rivets):
   `{"islands": {"max_share": 0.45, "center": {"depth": [0.86, 1]}}}`. Read each big island's
   role from the sheet, not from its size: on the TV the biggest front island was the frame,
   not the screen; on the fire alarm the island beside the white panel was red frame.
3. Colors: `vtd_prop.py palette <photo>` gives the photo's dominant colors (for bare metal add
   `--metal`: its dominant clusters are reflections, rule 48). Use them almost as
   they are: on these renders the photo's main cluster was within 1 to 4 delta E of the
   original albedo (fire alarm red, gas bottle red, TV case). Do not brighten a dark photo:
   the ammo can's dark olive read right, and "correcting" it lighter cost 4 points.
4. Condition: `clean`, `light`, `used`, `worn` or `heavy` (library/conditions.json), picked by
   counting chipped edges, rust and grime in the photo. Then control each effect with
   `"wear"`: `{"chips": 0.6, "rust_spots": 0, "grime": {"amount": 0.8, "where": {"up": [0.3,
   0.85]}, "color": "#3a3a2e"}, "fine_scratches": {"amount": 0.6, "off": ["screen"]}}`. 0 drops
   the effect, 1 is as the condition draws it, 2 heavy; `on`/`off` name parts, `where` keeps it
   in a band of the object (`up`, `x`, `depth`, 0-1 of the box, `"cavity": true` for recesses).
   A part opts out with its own `"wear": {"grime": 0}`. Copy each effect from what the photo
   shows, not from the condition: the TV was dusty, never rusty.
   `"effect_relief": {"rust": 1.4}` gives an effect more microsurface (pitted rust).
   Roughness-only marks go per part: `"imperfections": {"edge_dust": 1, "smudges": 0.5}`
   (library/imperfections.json: edge_dust, smudges, fingerprints, specks, hairline_scratches,
   water_spots). Glass, screens and glossy plastic get most of their character there.
5. Text: transcribe it from the photo into `"decals"` with `at` (0-1 of the box), `normal`
   (the face it is on) and `size_m`; the decal lands on the right island however the UVs are
   cut. Raised letters are geometry: give them a part, not a decal. With the original's
   textures, measure each word and use `"text_m": [width, cap height]` and `at` from
   `vtd_decals.py locate`; molded print takes `"height": 0.1, "bevel_px": 2`; arrows are
   `"shape": "arrow", "points": "down"`.
6. `"occlusion": 0.3-0.6` darkens deep recesses (inner walls, the inside of a frame), which
   most texture sets show. `"relief"` scales the library's fine relief; it follows the
   asset's author, not texel size (0.5 on the toolbox, 8 on the fire alarm), so leave it at 1
   unless a reference says otherwise.
7. No reference at all: `vtd_prop.py defaults "<description>"` prints the parts, materials,
   colors and condition library/object_types.json suggests for that kind of object; the
   request's own words win over them.

Glossy plastic: give `plastic` a roughness of about 0.1; its own variation and the wear
layers bring it to the 0.15-0.3 a glossy original reads.

Finish: `"finish": "smooth" | "satin" | "textured" | "rough"` (brief or part) scales the fine
relief of the base material's grain. It is a separate call from the color: on Poly Haven the
ammo can and the TV are smooth (fine relief 0.1-0.3), the welding cart's tubes satin (1.0), the
fire alarm and the LPG tank textured (1.8-3.3). In a photo: crisp, unbroken highlights =
smooth; highlights broken into a fine sparkle = textured.

#### How worn paint really looks (measured on Poly Haven maps)

Compared map against map, at a chip edge and on a flat area (`tools/vtd_reference.py compare`
plus ring profiles around the exposed metal):

- **Exposed metal is torn paint, not round spots.** The worn zone has a fractal, ragged outline
  with islands of paint left inside it. Build it from curvature times a multi-octave noise
  (gain about 0.6), warped, then broken with a fine breakup; round grunge spots read as
  stickers. On the welding cart this alone took the frame from 72 to 33.
- **The edge is a transition, not a cut.** Metallic fades over 2 to 10 mm past the chip as
  grains of metal in crumbling paint (`"halo": {"fringe": ..., "granular": true}`), and the
  paint within 5 to 15 mm of it is darker and greyer, sometimes rougher (`"halo": {"adjust"}`).
  A smooth blur instead of grains reads as a smudge.
- **The step is small.** The chip edge is a mild step in the normal map (ring slope about twice
  the flat paint), not a carved trench: height_offset about -0.006.
- **Flat paint is never flat, and its detail is crisp.** Poly Haven paint, plastic and metal
  carry their fine relief and roughness at 1 texel (normal 1-texel band about 3-4 x100 on
  painted bodies, roughness 0.7-1.3), while the basecolor has almost no per-texel noise
  (0.1-0.3) and varies at 9-24 px and up. vtd_prop's grain follows that: color from a mottle,
  roughness and height from an unblurred speckle. A blurred speckle puts the relief at 2-8
  texels, which reads as orange peel, blur and low-res (Vini, 15/12).
- **Exposed steel is mid grey with a varied metallic** (0.4-0.9), lighter than the "dark dull
  steel" of old rusty chips: read it from the photo.
- **Compare at 2048.** Scores and renders at 1024 hide all of the above.

#### Feedback rules (never regress)

Every rule Vini has given is a check in `tools/vtd_check.py`. Run it on every prop after
compositing (`python3 tools/vtd_check.py <recipe> <out> --ref <original>` when there is one)
and fix each FAIL before rendering. The rule, then the check that holds it:

1. Scratches, wear, dirt, dust, stains and fade carry no normal-map relief; they live in
   roughness and color (14/12). Check: recipe relief 0 for those effects, and the normal tilt
   inside each film layer is no higher than around it.
2. Microsurface per material and condition, never one texture for all (14/12). Check: per part,
   the normal 2-8 texel bands are no stronger than the reference's (or than the 1-texel band
   without one), so smooth parts stay smooth and nothing reads as orange peel.
3. No visible blur (15/12). A soft transition is a gradient broken by crisp noise
   (`crisp_transition` in layer_composite.py, `"crisp"` in the recipe). Check: per-texel
   basecolor noise under its limit, and the relief crisp as in rule 2.
4. Paint wear is torn, with a darker, crumbling halo (14/12). Check: covered by the chip layer
   itself (halo + breakup); the damage share is checked in rule 5.
5. Damage comes from the reference, not from the condition (15/12: the TV got rust it never had).
   Check: rust-colored share per part at most 1.5 times the reference's plus 1 %; an effect the
   brief sets to 0 has an empty mask.
6. Rust has microsurface (15/12, ammo box). Check: normal tilt inside rust higher than around it.
7. Metal stays metal under dirt (15/12, cart hubcaps). Check: parts of class metal keep a mean
   metallic of 0.5 or more.
8. Screens and glossy parts carry roughness-only imperfections, dust heavier at the edges
   (15/12, TV screen). Check: roughness spread on glass, and the edge rougher than the centre
   when the reference is.
9. Grime is placed like the reference, not a generic low band (15/12, LPG tank). Check: the
   height profile of darkening per part correlates with the reference's.
10. Color from the reference (15/12, ammo box). Check: median dE per part.
11. A broken reference map (all white) is ignored and reported, never trusted (14/12). Check:
    no flat-white roughness or metallic, in the output or the reference.

12. Measure relief on covered texels only (15/12). UV gutters are flat in both maps and halve
    every median, which once let the LPG tank ship with twice the reference's fine relief.
    `vtd_check.py --maps <baked>` restricts to covered texels away from island borders.
13. Roughness per part like the reference, level and spread (15/12, fire alarm lever: 0.35 and
    blotchy where the original is an even 0.14). Read it from the original's roughness map
    per part, never guess it from a photo. Glossy molded plastic is one even sheen: plastic
    `dull` and `smudge` near 0, `scuffs` 0. Check: median within 0.08, 10-90 % spread at most
    1.6 times the reference's.
14. Every printed mark of the reference is there (15/12: the lever's arrow under PULL DOWN was
    missing). Measure each word's width and letter height on the original and place it with a
    decal `"text_m": [width, cap height]`; signs that are not text use `"shape": "arrow"`.
    Check: colored thin strokes per part at least 60 % of the reference's.
15. Molded relief is there: bevels on every hard edge and embossed print (15/12: the lever's
    letters and edges were flat, so it read as cardboard). Bake `--bevel-radius` (about 6
    texels; vtd_prop picks up `bevel_normal.png` as the base normal) and give molded print a
    decal `"height"` with `"bevel_px": 2`. Check: normal 2-8 texel bands at least 40 % of the
    reference's. Perforations (the TV's speaker grille) are not covered yet.
16. Recess shading is smooth shading, not a stain (15/12: dark red blotches around the lever).
    The occlusion layer gets no crisp grain, and AO is baked with 64 samples or more. Check:
    occlusion crisp 0 in the recipe.
17. Use the original's textures to find the parts before tuning anything: islands that are
    dark grey and rough in the original are a dark plastic, not the body color (the alarm's
    slot and the sides of the raised letters).

18. Judge color under neutral light (15/12, worn metal rack). The photo's colors were right
    the first time; "correcting" them by eye from a render under the courtyard HDRI (which
    turns olive gold and grey steel blue) made the score worse. Compare renders with
    `render_preview.py --hdri neutral` and keep the photo's sampled colors.
19. Metallic per part like the reference, level and share (15/12, rack). Old unpainted steel
    that shows crisp cast shadows in the photo is oxidised and **not** metallic (median
    0.05-0.15, 0-8 % texels past 0.5, metal only in rubbed grains: `worn_metal_grain`).
    Check 14: per part median within 0.15 and the share of texels past 0.5 within
    max(5 %, half the reference's). Check 4 (metal keeps metallic 0.5) runs only when there
    is no usable reference metallic.
20. Read each face as its own material (15/12, rack): a part darker on a lit face is another
    finish, not shadow (the rack's floor bars and shelf undersides are dark brown steel).
    Painted angle iron wears to bare steel along its folds and edges, bolts are bare; use
    `edge_wear` with a bare-steel color, not round chips spread over the faces.
21. Old paint and old sheet steel are nearly flat in the normal map (rack: bump 0.13 on the
    paint, 0.62 on the shelves). Their life is in color and roughness: `corrosion_pits`
    (patchy dark pits), `polished_scuffs` (short smooth scratches, directions varied) and
    `worn_metal_grain`. Thin sheet metal needs `--curvature-distance` near the sheet
    thickness, and the bake flattens bevel rays that hit the other side of the sheet.

22. Leave places for the eye to rest (16/12). Real wear and dirt sit in a few busy spots with
    calm areas between; uniform noise everywhere reads as CG. Every prop gets a `rest` layer
    (`vtd_prop.py` adds it before occlusion; brief `"rest": {"share": 0.35}` or `false`), which
    calms fine and mid detail in low-curvature zones picked by a large world noise. Chips, rust,
    sharp-height layers and decals stay crisp inside it. Check 15: per part, the variation of
    local detail density (coefficient of variation) at least 0.7 times the reference's
    (capped at 0.45), or 0.3 without one. Originals measured 0.34-0.97; ours were 0.14-0.34.
23. Edge wear is thin, broken and subtle (16/12: "edges always too marked, a uniform line with
    no breakup"). The `edge_wear` preset is curvature broken by two noises and an AO mask
    (occluded edges stay clean), at about 30-35 % opacity. Check 16: at least 25 % of the
    convex edge texels of the layer's parts have no wear, and the wear varies along the edge
    (CV 0.5 or more). Check 17: edge-to-face lightness contrast no more than 1.4 times the
    reference's plus 1 (6 L* without one).
24. Shelf and table tops: dirt at the rims and inner corners, the middle rubbed lighter
    (16/12: random cloudy stains on the rack shelves were "completely wrong"). Use
    `rim_dirt` (island edges of up-facing faces). `ground_dirt` reaches only the lowest
    20-40 cm (`reach_m` 0.35), stains are faint, and nothing the photo does not show
    (no drip streaks, no blotches). Check 18: on up-facing faces, the rim is darker than the
    middle like the reference (or at least not lighter without one).
25. Never chase a compare score with the wrong shape (16/12: the rack's green frame was better
    in the photo-only V1 than in V2). The original's frame is even green with bare steel as
    thin crisp lines on the convex folds; V2 matched the "worn share" number with round chips
    and wide edge wear, which is the wrong shape. Look at the original's maps first, then
    reproduce the shape (here a thin `bare_folds` layer on curvature 0.55-0.72 with breakup),
    and accept a worse number if the picture is right.
26. Read gloss from the photo's highlights (16/12). `vtd_prop.py palette` prints a hint per
    color: no highlights = matte (roughness 0.7+ and even), soft = satin (0.4-0.6), sharp =
    glossy (0.1-0.35). Matte paint is even: `steel_painted` with roughness 0.65 or more gets
    `gloss_patches` and `dull_patches` 0.08.
27. Scratches are lighter than the surface, not dark dashes, and faint (opacity about half of
    what looks right in isolation). Corrosion pits come in patches, polished scuffs run in
    varied directions. Every mark needs a cause (use, contact, water, dust settling); a mark
    without one is removed.
28. Aged enamel that never reaches the steel (the jerrycan, 17/12) has no bare-metal chips at
    all (`chips` 0): it ages with clusters of fine rust flecks and flat rust stains in the
    paint, dark rust lines in the pressed ribs and welded seams, and pale chalky specks.
    Rust that blooms under intact paint is a flat stain: give it the relief the reference
    shows (`vtd_check` compares with the reference's normal map), crusted rust stays rough.
29. Rust in pressed ribs follows the rib, not the embossed text beside it. Take the rib band
    from curvature (a reversed level just under the flat value, e.g. [0.488, 0.45] after a
    3 px blur), then erase thin shapes with a second blur and a high level (blur 10, levels
    [0.7, 0.95]): letters and numbers vanish, the wide rib survives. A thin crease line on top
    (curvature [0.42, 0.32] times AO [0.97, 0.9]) at low opacity keeps the letters only a
    little darker, as on the reference. Superseded for dirt and rust in grooves by rule 38:
    that band filled the whole groove channel; trace the crease with the `"crease"` source.
30. Weathered outdoor paint has a wide roughness spread at the centimeter scale (jerrycan:
    5-95 % from 0.34 to 0.88 on one face), not one even value. Add it with two `adjust`
    layers (roughness -0.28 and +0.25) on fine `mottle` masks (scale 0.12-0.15). Large mottle
    (0.5) makes cloudy patches that read as blur.

31. Old wood with iron hardware (the crate, 17/12): give each material its own scan as a part
    base ("textures": "scan:rough_wood" / "scan:rusty_metal_04" with a dark tint), not a
    procedural rust material over the iron, whose fixed orange reads as fresh paint. Keep rust
    on the iron (`"material_rules": {"wood": {"rust": 0}}`): run-off drew orange clouds 25 cm
    down every board. The wood gets rust only as thin streaks under nails and brackets. Age the
    rust with an adjust layer (saturation -0.5) and give it relief over the scan (effect_relief
    rust about 4). Fade on a scanned base is an adjust (greyer, lighter), never a fill of the
    part's nominal color. Big noise masks on wood (sun greying, damp) read as clouds: keep their
    noise fine (scale 30) and their opacity low, and lift the scan's own contrast instead.

32. Say what lies under the paint (Poly Haven painted wooden stool, 17/12). A painted part
    takes `"substrate": {"material": "wood_varnished", "color": "#7a5b46"}`; chips then show
    that wood instead of bare steel, and rust skips the part. Without it the "worn" condition
    put steel chips and orange rust on a wooden stool (score 51.8 -> 8.6 once fixed). For
    peeling paint on wood set `chips` and `edge_wear` to 0 and draw the peel as its own layer.

33. Peeling paint comes off in large patches with whole zones untouched, not as a thin bare line
    along every edge. Use the `peel_wood_patches` preset (peel grunge along the grain, a soft
    edge pull and a region noise that leaves areas painted); `peel_wood` stays for cabinets
    whose peel hugs the board edges.

36. Wear follows use. On the stool the bare wood sits on the feet, the foot rails and the seat
    with its rim; the middle of the legs stays painted (dark share per height band, ref:
    6 2 9 8 2 2 2 1 10 9). Multiply the peel field by a "use" mask (height bands: `max` of a
    low ramp, a top ramp with `"invert": true` and a `min` band for the rails; `levels`
    [-0.8, 1] keeps a floor elsewhere) inside the mask, before its final `levels`, so the
    threshold still cuts a crisp edge. Multiplying the finished mask by a soft ramp left
    half-transparent smeared paint. Written out in `examples/painted_stool/brief.json`. A
    `height` source always falls from 1 at the ground: an upward ramp needs `invert`.

34. An object's own texture set needs no grain. A part whose `"textures"` is a folder of maps in
    the mesh's UVs (a clean original under a dirt pass) gets no procedural grain; it drew a
    green stipple over the smooth rubber boots. Scans (`scan:...`) still get it; set `"grain"`
    on the part to force it either way.

35. Mud on footwear (Poly Haven rubber boots, clean -> dirty, 17/12) sits in the lowest 10-25 %
    of the height: caked on the sole and toe (`height` source full 0.06, zero 0.13, averaged
    with noise, then multiplied by a hard height cap at 0.12-0.18: an average alone lets the
    noise's peaks pass the levels and dropped pale mud flecks on the upper shaft), a soft low
    film fading up to about 0.3 (opacity 0.4, near the mud color) and sparse dots, not
    a crowd of crisp pale spots, which read as chipped paint. Caked mud varies in tone (dry
    crust lighter, wet core darker): give it a mottle detail; a flat fill read as plastic.
    `ground_dirt` uses fractions of the object's height and climbed half the boot; on small
    props draw ground mud with a `height` layer like this. Dust on glossy rubber stays low (0.15)
    and water stains 0: on gloss their matte spots read as pale blotches. A mud fill height is
    absolute (0.5 is the surface): 0.52 raises caked mud slightly, 0.3 dug a pit with hard rims.
    A soft film next to raised mud is judged only away from it (`vtd_check` films-relief).
37. Dirt fades out, and keeps its detail in the fade (Vini, 17/12: "dirt masks are too hard;
    they should often be softer, but that does not mean blurring them, or if you blur, the
    detail has to come back"). On the Poly Haven rubber boots the mud fades over ~35 texels of
    a 2K map with clumps and grain inside the fade; the VTD masks stopped within 2-6 texels.
    Every dirt, dust and stain layer now gets `"soften"` by default (layer_composite: width 48
    px of a 2048 map, detail 0.6): the mask is spread around its edge, thin lines keep their
    strength, the fade is broken up by large and fine 3D noise and the inside keeps its own
    texture. Never soften with `blur` alone. Keep a crisp outline only where the real thing
    has one: splash dots, chalk writing, drips with a dried rim (`"edge": "crisp"`). Shading
    that is already smooth (the AO `occlusion` layer) sets `"soften": false`. Softened layers
    take 0.3 of the recipe's `crisp` dither; the full dither on top turned the fade into salt
    and pepper. `vtd_check` measures the fade (min 10 px, or 0.4 of the reference's with
    `--ref-clean`) and the detail left in it (min 0.12; a plain blur scores 0.01-0.08).
38. Cavity dirt traces the creases, faintly; it never fills the groove (Vini, 18/12, jerrycan:
    "the cavity dirt is placed wrong and far too marked; the original is much softer and
    correctly placed", with red lines along the foot of each stamped groove, the outline of the
    stamped square and the lower fold). On the Poly Haven jerrycan the dirt is a thin soft line
    (about 10-12 texels wide at 2K) on the step where a groove wall meets the panel, on both
    sides of each X arm and all round the square, and it darkens the paint there by only 3-5 %.
    Blurred curvature or AO cannot draw that: once blurred, the groove floor is as concave as
    the crease, so the old `groove_rust` filled whole channels in dark blotches. Use the
    `"crease"` source (`{"source": "crease", "width": 3}`): it finds the crease lines in the
    curvature map (per UV island, so neighbours never mix), ignores dents and grain, closes
    corners, and by default (`"side": "step"`) keeps lines with a concave foot, which also
    catches creases the bake shows only as a ridge. Break it with noise (`ops` multiply, levels
    [0, 0.45]) and a short `"soften"` (width 12, detail 0.35); keep opacity around 0.5-0.6 and
    the AO `occlusion` layer at 0.2-0.35. `vtd_check` flags any curvature/AO dirt or rust layer
    whose groove floor (6-24 texels off the line) carries more than 0.6 of what the line carries
    (old groove fills: 0.99-1.04; crease source: 0.06) and, with `--ref`, compares how much the
    basecolor darkens on the crease lines with the reference (0.4-2.5x). Crease layers skip the
    rule-37 fade check: they are thin on purpose.
39. Pale spots: as many as the reference and where it has them; and look at every render with
    `vtd_compare.py` before reporting (Vini, 18/12, jerrycan: "you added many more white, pale
    spots than the original, and placed them completely wrong; you don't seem to analyse the
    final renders well"). On the Poly Haven jerrycan the pale marks are rare and crisp: about
    0.8 % of the paint in small chalky flecks and 2-3 % in soft pale areas, mostly on the rims,
    the panel borders and the side strips; the open panels vary only in a fine grain. VTD's
    version had 6.7 % of large pale clouds, three quarters of them in the panel centres, and
    0.1 % of flecks. Ablations on the jerrycan (UV, pale clouds): no chalk 4.4 %, no color
    mottle 4.0 %, neither 0.6 %. A dense speckle at low opacity (chalk at 22 %, clustered)
    averages into soft pale blots, and so does the part's large color `mottle`; the pale areas
    of a real can are scuffs on the parts that get handled, with crisp flecks inside them. So:
    - Keep the part's color even when the reference paint is even (`"mottle": 0`; the
      variation stays in the fine grain). `"mottle_scale"` multiplies the mottle's size, and a
      smaller mottle is not a fix: at 0.05 it still made 11 % of pale clouds.
    - Pale marks are a few soft scuff patches (`blotches`, `scale` 0.2, `density` 0.18,
      `softness` 0.3, opacity 0.2) multiplied by where they happen: the rims band
      (`map:curvature_mesh` levels [0.53, 0.6], `grow` 12), faces turned up
      (`map:world_space_normals` channel g, levels [0.35, 0.6]), away from the ground
      (`map:position` channel g, levels [0.12, 0.32]) and out of the occlusion
      (`map:ambient_occlusion_mesh` levels [0.6, 0.85]). The jerrycan's reference has no pale
      cloud on the bottom fifth or on downward faces.
    - Pale flecks only inside those patches, and as short faint scuffs, never dots: grunge
      `scratches` (`scale` 1.2, `density` 0.7, `length` 0.015, `width` 0.0014),
      `"edge": "crisp"`, opacity 0.5, a pale tint of the paint (`#d8a090` on red, not
      grey-white), multiplied by `layer:<patches>` (levels [0.05, 0.4], `grow` 4). The stamped
      ribs' crests get a few of the same on their own (`density` 0.7, opacity 0.45, multiplied
      by `map:curvature_mesh` levels [0.56, 0.64] with the same ground and occlusion limits).
      Round `speckle` dots in a near-white chalk color matched the reference's amount
      (0.9 % vs 0.8 %) and still looked wrong in the render: rows of white dots along the
      edges read as salt. Long white scratches (`length` 0.03) read as fresh gouges, and a
      `dust` grunge covered whole rims (17 % of pale clouds). `vtd_compare` now measures the
      flecks' shape (round dots vs streaks) and how much color they lose, so this shows up as
      a critical line, not only on close inspection.
    - Grime in the cavities is a smooth falloff of the occlusion (brown, rough, levels
      [0.8, 0.5], no noise multiply): a noise on it leaves clean gaps that read as pale clouds.
    Jerrycan, v21 -> new: pale flecks 0.1 -> 0.8 % (ref 0.8), pale clouds 6.7 -> 2.3 % (ref
    2.7), clouds where the reference has none 74 -> 49 %, weighted map score 35.1 -> 27.0.
    `vtd_check` (with `--ref` and `--maps`) fails when more than half of the result's pale
    flecks or pale clouds sit where the reference has none, or when a region of the bake
    (creases, edges and rims, cavities, open panels) has under 0.5x or over 2x the reference's
    share. They skip a reference whose pale clouds cover over 8 % of it: there pale is the main
    pattern (paint peeled to pale wood, a two-tone design), not marks. The checks cannot see everything: run `tools/vtd_compare.py review` (skill
    `vtd-render-compare`) and read its boards before calling a result done or showing it.

40. Every part gets its own base layer (Poly Haven gaming console, 19/12). A brief part named like
    a material class (`chrome`, `metal`, `rubber`, `glass`, `plastic`) used to select that class
    instead of itself: the console's chrome logo, a part named "chrome" of class metal, covered no
    texel and rendered as the plastic under it. `vtd_prop.py` now writes `"only": {"name": ...}`
    for every part. Check 0: every base layer of the recipe covers some texels.
41. Recess shading only darkens. The `occlusion` layer and any layer marked `"shading": true`
    (the dark inside of perforations and vents) blend their color with `"darken"`: a plain fill of
    `#2b2724` lightened and warmed the console's black plastic (`#161616`) in every recess
    (dE 2.2 on the black parts, now 0.0). Shading is not dirt, so the groove-floor check (rule 38)
    skips it. `"edge": "crisp"` is only for dots and short marks (vent holes, flecks, scratches):
    a crisp layer that draws areas gets the dirt-fade check anyway (rule 46). Check: "shading
    never lightens (recipe)".
42. Small inlays are read per texel and split by lightness. A logo or a row of icons is too small
    for the island vote of `vtd_reference.py ids` (the console's 0.9 % of metallic texels went to
    the plastic around them). Take them from the original's metallic map (threshold 0.5, open and
    close by 1 px) and split them by lightness: the polished `MEDIM` logo is `#eeeeed` at
    roughness 0.2, the metal at the edges of the ports and icons `#2e2e2d`. One swatch for both
    (`#7b7b79`) rendered the logo as dull grey. Check 14b: the light end (90th percentile L*) of
    every metal part within 8 L* of the reference's.
43. Glossy black plastic shows its use in the color, not in its gloss. On the console's shell the
    original's roughness is one even 0.27 (10-90 % 0.26-0.34), while its basecolor carries a fine
    dust and smudge film: a few L* on the top, up to 7 L* on the front, which faces the user and
    gets the hands. Make it `"channels": ["basecolor"]` layers of the `dust` grunge
    (`fineness` 0.85-0.9, `settle` 0) with a brightness adjust, the front one limited by the world
    normal (`map:world_space_normals` channel b for a front along +z). Large `smudges` patches
    read as pale clouds (vtd_compare: 2x the original's pale clouds on the top) and the plastic
    material's own gloss and dull patches broke the even sheen (roughness spread 0.20 vs 0.04):
    use a `fill` with `class: plastic` for a part whose original roughness is that even.
44. Dirt on satin side panels gathers where it has a cause, not as clouds over the face. A
    handled-grime layer of `smudges` across the console's grey sides drew brown camouflage
    patches the original never had; the original darkens only along the top of the sides, under
    the lip of the shell (darkening per height band 1-4 L* below, 7-11 L* in the top fifth). A
    height band (`map:position` g, levels [0.8, 0.98]) broken by fine noise draws it; check 8
    (grime placed like the reference) passes at r 0.84 against -0.9 for the clouds.
45. Thin parts saturate the curvature bake. With `--curvature-distance 0.006` 39 % of the
    console's texels were pure black or white (vents, ports, thin ribs), and curvature masks
    would have spread over whole faces. 0.0015 (about four texels at 0.34 mm) brought the big
    panels back to mid grey (28 % saturated, all on the thin parts). Look at `curvature.png`
    before any curvature mask; most of it must be mid grey.

46. Dirt is never a part, and a dirt mask never has a hard outline the original lacks (Vini, 20/12,
    gaming console: "the original's dirt is much softer and placed where it makes sense; yours is
    spread at random and the dirt mask is still far too hard, I have said it many times"). Two
    causes on the console, both fixed in the tools:
    - `vtd_reference.py ids` split an island per texel between two swatches of one class (glossy
      and matte black plastic): the original's dirt became a part of its own, with a jagged hard
      outline across the compartment wall. Now (`--split class`, default) an island of 2000
      texels or more splits per texel only where the material class changes; same-class texels
      join the island's majority and VTD draws the dirt. Small islands (vent fins) keep their
      tones. A real two-tone part of one class gets its own mask from the original.
    - The vent shading was marked `"edge": "crisp"` to pass the fade check while it drew dark
      areas in the recesses. Crisp is for dots and marks only; `vtd_check` now gives the fade
      check to any crisp layer whose texels sit in solid areas.
    Check 25: inside every UV island, no hard one-texel step (6 L* or 0.12 roughness) where the
    original has none within 3 texels, at most 1 % of an island (the console before: compartment
    wall 3.3 %, 9 islands over; after: 0). Dots and marks of crisp layers are left to the spot
    checks.
47. Place the dirt where it has a cause; never spread a grunge over a whole face. On the console's
    front the original is lighter, not darker, at the lips of the openings (+1.3 L* where the
    baked AO is 0.7-0.85, +0.5 on the open face): dust that the cloth does not reach. Draw it with
    the `crease` source (width 8) times a fine `dust` grunge, limited to the faces that face the
    room, softened (rule 37); keep the open faces to a faint even film. Random `smudges` grime
    over the front read as dirt "spread at random" (Vini, 20/12).

48. Bare metal is aged by its own material, never by big brown clouds (Poly Haven brass pot,
    20/12, automatic training round). The old `brass` material drew its tarnish as noise of
    object scale: olive-brown camouflage blotches over every face, long bright scratches and
    round dark dots (vtd_compare: 151 critical lines). Real aged brass is a low-contrast two-tone
    mottle (warm pink-copper and pale beige, `tone`), a fine tarnish film, short dark grey-olive
    oxidation flecks in loose clusters (never round dots: `flecks`), faint use scratches and,
    with `verdigris`, thin green-grey lines traced along the creases. Three more lessons came
    with it:
    - **UV padding follows the part.** The default part also took the gutter, so the wooden
      knob sat in a gutter of metallic brass that bleeds into its edges once the texture is
      filtered (66 % of the knob's region read as metal). `vtd_prop.py build` now grows every
      part into the gutter from the nearest island (needs `--island`). Check 26: the gutter of a
      non-metal part carries no metal.
    - **A metal's color is not the photo's dominant color.** A polished pot reflects the dark
      room, so its dominant clusters were #773c08 and #552907. `vtd_prop.py palette --metal`
      takes the 70-92 % lightness band without white highlights: #d4976c against the
      original's #c59368 (delta E 5.4).
    - **Library materials keep their marks as marks.** A material's crisp sub-layers (flecks,
      scratches) are saved as `masks/<layer>.marks.png` by `--save-masks`, and check 25 (hard
      edges) leaves them to the spot checks, as it does for top-level crisp layers.
    Score (`vtd_reference.py compare --covered`): photo only 37.1 -> 8.5, with the original's
    regions and normal 28.1 -> 8.1.
49. Inside faces age apart from the outside (brass pot, 20/12). The original's outside, which is
    polished and handled, is a light pink-beige (L* 65-77); the inside walls, the inside floor and
    the lid's underside, which nobody polishes and the heat tarnishes, are 15 L* darker, darkest
    low down (8 L* more in the lowest fifth), and inside one face the tone varies only +-6 L*.
    VTD drew the same random tarnish on every face. Bake `--ao-far <object size>`
    (`ambient_occlusion_far.png`: 0 inside a closed vessel, box or lid, 1 outside) and give the
    brief `"interior": true` (or `{"color", "amount", "floor", "floor_color", "only"}`): an even
    darker tone on the inside faces and a darker floor. Check 27: the outside-minus-inside
    lightness within 6 L* of the reference's. Two rulers changed with it: the UV gutter (24 % of
    this texture) is padding, so `vtd_reference.py compare --covered` and `vtd_check`'s color,
    grime-profile and relief checks read only the island texels (`island.png`); the smeared pale
    rays of the original's gutter had made a result with every face within 3 L* score a 13 delta E
    color gap. Recess shading (`"shading": true`) skips the dirt-fade check (it is the bake's
    smooth field, not a drawn mask), and a whole-face `ambient_occlusion_far` zone skips the
    groove-floor check. `vtd_prop.py defaults` knows `cookware` (brass or copper pot, wooden knob).

50. Glazed ceramic ages by gravity, and its stains come from above (Poly Haven ceramic_pot,
    21/12, automatic training round). VTD had no ceramic: `defaults` called the pot brass cookware,
    and a `plastic` stand-in drew white scratches, even mottle and five times the glaze's fine
    relief (score 41.4 against its own textures, 45.1 photo only). The new `ceramic_glazed`
    material (class `ceramic`) and what the original showed:
    - **The glaze varies by how it flowed in the firing.** Fine vertical runs (4 mm, `flow`),
      darker glossier pooling where it collects (`pool`: creases and the occluded step at the foot
      of a neck or under a rim, a horizontal ring), paler where it breaks thin over rims (`breaks`),
      faint throwing rings (`rings`). The large bands run around the pot; wide dark drip columns
      down the neck were wrong (the first try) even though the fine detail runs vertically.
      Every tone shift is a relative tint, never an absolute brightness: -0.14 of brightness on a
      dark brown glaze made one-texel steps (check 25) that a tint of 0.7 does not.
    - **Stains have a cause above them.** The body is L* 62 and calm in its lower fifth and 46-47
      and stained (std 8-9) in its upper half: spills from the rim, the lid and the hands at the
      handles run down and fade out. `stains` now multiply a `height` mask measured per part
      (`{"source": "height", "per": "part"}`, new in layer_composite), `stain_low`/`stain_high`
      set where they fade in. Spread over the whole body they read as the "random dirt" of rule 47.
    - **The clean color is the calm band, not the median.** A stained part's median (#947a51) is
      half stain; the swatch from its calm lower band (#a79065) matched the photo's main cluster
      (#a7916e) and lowered the score of the body from 25 to 10.
    - **A glaze is glass.** Microsurface relief 0.1; only throwing ridges (`ring_relief`, part
      `"relief"` 6-12) and grit or raw clay (`grit`, `unglazed`) reach the normal map.
    - **Lustre glazes are part metal.** The lid's lustre is metallic 0.23-0.57 with a quarter past
      0.5 and its metal texels lighter (L* 51 at the 90th percentile): `lustre` 0.7 (checks 14, 14b).
    - **Sheltered faces darken.** The underside of the lid's flange is L* 11-18 though the bake sees
      it open (AO 0.92): brief `"underside"` (down-facing times sheltered by the far occlusion,
      blurred, darken only). The inside of the handle loops is 20 L* darker than their outside:
      `"interior"` now covers ceramic parts as well as metal (check 27).
    Check 28: per part on walls, the share of the color detail's gradient that points up the
    object (high = rings and bands, low = vertical runs) within 0.15 of the reference's (neck: the
    plastic stand-in 0.38 against 0.23; now 0.23). `defaults` weighs material words double
    (`"strong"` in object_types.json): "glazed ceramic pot" is pottery, "brass pot" cookware.
    Score (`compare --covered`): photo only 45.1 -> 32.8, original textures as the target
    41.4 -> 26.6; vtd_check 71/71 and 85/85 (the stand-in: 10 failures of 77).

51. Kraft cardboard is an even board with its detail drawn small, and tape is a sheet, not dirt
    (Poly Haven cardboard_box_01, 21/12, automatic training round). The old `cardboard`
    material put its variation in big soft brown clouds and long fibre streaks at roughness 0.9:
    the render read as a smeared, dirty, felt-like board (score 22.8 against its own textures),
    and `defaults` called a cardboard box a painted steel toolbox. What the scan showed:
    - **The look is under 1 cm.** Kraft is L* 60 (#a58d5f on the sides) with an L* std of 3.6
      under 9 texels (paper mottle of 2-15 mm, pale and dark fibre flecks, about 3 % each) and
      only faint large tone. Draw it with a fine `mottle` (scale 0.025), `texel_grain` tints
      and sparse `speckle`; big `mottle` clouds and dark speckle at strong contrast read as
      dirt or sandstone in the render even when the statistics match. Check 29: per part, the
      color detail under 9 texels at least 0.6x the reference's (the old material 0.54x).
    - **Satin, not chalk.** Roughness 0.56-0.62 (microsurface table now 0.5-0.75), fine
      relief from per-texel grain (`texel_grain` height), not from cm-scale bumps.
    - **Light fades the faces turned up.** The top is chroma 19 against 26-29 on the sides and
      1-2 L* paler: `fade` (world normal up, broken by noise). Take the clean color from the
      sides, not the median of the whole box.
    - **Edges crush paler, folds darker.** `scuffs` on convex edges (paler, rougher, frayed
      fibres), `creases` thin and warm-dark on the crease lines (width 2: at 4 they read as
      smudges).
    - **Tape and straps are parts with a hard outline.** Packing tape (#9b8562, 3.5 L* below
      the board, roughness 0.45) and a white strap are sheets on the board: the new
      `packing_tape` material (class plastic) placed with `"where": {"band": ...}`, a strip
      across the object from a plane in 3D, straight along its length, a slight waver and torn
      ends. A torn seam is a dark narrow band. Their crisp outline is right; only dirt fades
      (rules 37, 46). With the original's textures, take tape, strap and tear from it (roughness
      under 0.5; pale low-chroma long runs; L* under 32), as for any region.
    - New class `paper` (cardboard, carton, kraft, paper): no chips, no rust but run-off,
      no metallic, edge wear, dirt, dust, fade and stains. `defaults` knows `cardboard_box`.
    Score (`compare --covered`, regions kraft, tape, strap): photo only 32.1 -> 11.0, original
    textures as the target 22.8 -> 5.8; vtd_check (with `--ref`) 76/76 against 9 failures of 57;
    `vtd_compare review` critical lines 114 -> 21 (original textures), 221 -> 136 (photo only).
    Still open: the crushed rims of the original carry many more pale and dark crumbs and are
    greyer; each face of the original has its own shade.

52. Leather is a hide with a grain, satin where it is used and matte where nobody reaches (Poly Haven
    Ottoman_01, 22/12, automatic training round). VTD had no leather: `defaults` called a leather
    ottoman generic plastic, `vtd_regions` filed leather under fabric, and the photo-only version scored
    20.7 (7.1 with the original's colors). The new `leather` material (class `leather`), the `pebble`
    grunge, stitches and what the original showed:
    - **The grain is a crevice network.** Up close leather is cells, slightly raised, with narrow
      crevices between them that are paler (the finish cracks open there) and rougher: on the scan
      the crevices are 2-3 texels wide and about 12 % of the surface, the color detail under 9 texels
      is L* 2.4 on a hide of L* 15, while the large tone hardly varies (L* std 0.4 over 30 texels).
      The `pebble` grunge draws it (`size` the cell in meters, `stretch` for hide that runs one way);
      big tone clouds are wrong. Keep the crevices broken and faint in color (`crevice_tint` 1.35,
      walls of varied strength that stop along their length): a pale outline round every cell
      matched the statistics and still rendered as a crackle glaze up close (first try); the rest
      of the color detail is a per-texel tone grain. Its fine relief is real but small: the crevices at height 0.45 and
      a texel grain, or the normal's 2-8 texel bands run past the reference's (check: relief crisp).
    - **Gloss follows exposure.** The leather is 0.40 on the faces that are seen, sat on and wiped and
      0.74 in the gaps between the tiers and under the overhangs (baked AO under 0.5), with the same
      color: the material's `sheltered` layer raises roughness by AO. Check 30: per part, sheltered
      minus open roughness within 0.12 of the reference's (the plastic stand-in: 0.00 against +0.34).
    - **A dark color in a photo is mostly sheen.** Every dielectric adds a colorless sheen of about
      4-5 %; on a dark hide that is most of the light. The original (#2c2521) rendered as #433f3d,
      the same +0.031 in linear on every channel, and taking the photo color made the leather 14
      delta E too light. `vtd_prop.py palette` now prints `albedo ~` for clusters under L* 45
      (`--sheen`, default 0.03): #2d2623 here. Its gloss hint no longer calls a dark satin color
      matte: satin highlights on a dark color stay under L* 72.
    - **Seams carry thread.** Brief `"stitches"`: rows of dashed thread along island borders
      (`"islands"`, `"inset_mm"`, `"along"` for the long sides only) or across a panel (`"band"`),
      `"stitch_mm"` 6-7, `"gap_mm"` 3, `"width_mm"` 1.0. The ottoman's thread is a grey #7a6e68 at
      roughness 0.42, not white: a white thread read as a decorative contrast stitch.
    - **A board under upholstery is wood in a leather wrap.** A wood scan (`scan:plywood`) for the
      board and a leather part for the band wrapped round its edge (`"where": {"islands": [..],
      "and": {"map": {"name": "island_edge", "above": 0.72}}}`); `island_edge.png` is now written
      before the parts so a part can use it.
    Score (`compare --covered`, regions open leather, leather in the gaps, wood, feet): photo only
    20.7 -> 4.3, original textures as the target 7.1 -> 3.4; vtd_check 4 and 3 failures (12 and 7
    before), on the small feet, the unseen bottom board and pale clouds at its edges.

See `docs/texturing_concepts.md` for the research behind 22-27 and the sources.

#### Fine relief: per texel, per part

Poly Haven paint, plastic and metal carry their fine relief at **1 texel** (median per-texel
normal change 3-4 x100 on painted metal) and color hardly at all. `vtd_prop.py` adds
`texel_grain` (white noise hashed on a 1-texel 3D lattice) for height and roughness and a soft
`mottle` for color. Tune per part with a numeric `"finish"` (height scale), `"relief"`
(multiplier on the material's relief, 0 = flat like a smooth tyre) and `"mottle"` (color
variation; 0.2 for a smooth chrome lock). Small polished metal parts that the original paints
flat go in as a `fill` with `class: metal`, not as `steel_bare`, whose brushed grain shows.

#### Paint on wood is not paint on metal

Painted metal wears into a darker, crumbling halo. Painted **wood** peels: the paint edge is
crisp, flakes run 3-10 times longer along the grain, islands of paint stay inside the bare
patches, and the softness comes from the torn outline and a few flecks, never from a
gradient. Use the `peel_wood` mask preset (grunge `peel` with `"direction": "grain"`, which
reads `maps/grain_dir.png`, written by `vtd_prop.py build` from each island's long axis and
the board edges). Peel concentrates on board edges, around hardware and on the plinth;
panel centres stay painted. Set `plaster_painted` `cracks` 0 for paint on wood (hairline
plaster cracks read as contour lines), and give old raw wood a stronger `figure` and
`fibers` on `wood_varnished`.

## 6. Layer materials into texture maps

Write a recipe (bottom layer first) and run:
```
.venv/Scripts/python tools/layer_composite.py <job>/recipe.json --out <job>/textures
```
Layer keys: `material` (library id) with `params`; `textures` (folder of scanned maps)
with `tile`, `detile` (always on when `tile` > 1: removes visible repetition), `uv_rotate`,
`part_offset`; or `fill` (flat basecolor/roughness/metallic/height, any subset). All take
`roughness_remap`, `normal_strength` (scales the layer's normal and height relief), `tint`, `saturation`, `brightness`, `opacity`.

`mask` is a mask spec, and `mask_ops` combine more specs (`multiply`/`max`/`min`/
`subtract`/`add`/`screen`). A spec has a `source` (image path, `"noise"`, a nested
spec, `"map:<name>"` for a baked map, `"grunge"`, `"preset"`, `"crease"` for thin lines along
the creases of the relief, rule 38) and optional `channel` ("g" of world_space_normals = up-facing), `warp`, `blur`,
`invert`, `levels`, `gamma`, `grow` (spread out from the mask), `edge_falloff` (collect
along the inside edge of a panel, where it meets a wall or fitting) and `border` (a ring
along the mask edge: tide lines, stain rings). A spec's own `ops` combine fields BEFORE its
levels (ops: multiply, max, min, subtract, add, screen, average), e.g. noise averaged with
an edge falloff, then thresholded, so puddles form against the rim.
`breakup` (`{"amount": 1.0, "spread": 16, "scale": 8, "seed": 0}`) shifts the field with 3D
noise before `levels`, so wear, rust and dirt spread into the face in some stretches and
vanish in others, with a jagged border. Use it on every curvature/AO-based damage mask:
a grunge multiplied on top only cuts holes in a strip that still follows the edge.
`grow`, `blur`, `edge_falloff`, `border` and `warp` work in UV pixels: values assume a
2048 map (scale them with `size`), and UV island borders count as edges, so they suit
panels whose island ends where the real edge is. On meshes cut into many small islands
(crates, kits, anything with per-face UVs) never `warp` or blur a mask that varies between
parts: it pulls values from the neighbouring island (bottom dirt appeared as patches on a
lid). Break such masks with `ops` (`average` with `noise`, then `levels`) instead.
The `streaks` source draws run-off below emitters (rust under nails and brackets, dirt under
ledges) in 3D, so "down" is right on every island; give the recipe `bbox_size` in meters,
emitters with `from` (e.g. a part-kind attribute map), and multiply the result by a
side-facing mask so it lands only on vertical faces. The `noise` source is 3D fractal noise on the
position map (`scale` as one number or [x, up, depth]; stretched along up it gives
vertical streaks): it never tiles. Run with `--save-masks` to write every layer's final
mask for checking. The full key list is in the tool's docstring;
`examples/oil_drum/recipe.json` and `examples/wooden_crate/recipe.json` are complete
worked examples.

Output: `basecolor`, `roughness`, `metallic`, `height` (16-bit), `normal` (OpenGL),
`orm` (AO/roughness/metallic packed for game engines). Material normals that come out
DirectX are detected and flipped automatically; the log says so. For DirectX targets
(Unreal), flip the green channel of `normal.png` at export.

The log prints each layer's `coverage` (mean mask). Use it to calibrate amounts.

**Layers that read other layers (Painter's anchors, blend modes, height blend).**
- `"source": "layer:<name>"` is the final mask of an earlier layer (after its intensity,
  material rules and crisp edge). Build masks from what the stack really painted: dirt only
  inside the chips (`"source": "layer:chips"`), a dark rim around them (the same with
  `"border": 6`), rust grown out of them (`"grow"`), a stain that stops at a sticker (`ops`
  `subtract` with `layer:sticker`). Never rebuild the chip mask a second time with the same
  noise: a different seed or level drifts away from the chips that were drawn.
- `"source": "stack:height"` (or `roughness`, `metallic`, `luminance`) is the stack so far:
  dust on the high points of a relief, grime in the low ones.
- `"blend"` per channel: `{"basecolor": "multiply", "roughness": "add", "metallic": "none"}`.
  Use `multiply` for grime that darkens what is there instead of painting one flat brown,
  `add` (around 0.5) to make a patch rougher or glossier without flattening its variation,
  `none` (or `"channels": [...]`) to keep a layer out of a channel. The normal channel takes
  only normal, replace or none.
- `"height_blend": {"level": 0.45, "contrast": 0.8}` keeps the layer only below that height
  of the stack (mud and water in the low parts, in treads and dents); without `level` the
  layer's own height is compared with the stack's (paint that sits on the high grain of
  wood); `"invert": true` keeps the high side.

**Big and multi-material assets.** Do not tune presets layer by layer for size; the
compositor handles it:
- `physical_scale` (on by default) keeps presets, noise and pixel radii at their real size
  in meters and at any resolution. The log prints the texel size and the radius factor.
- Material classes are printed at the start of the run (`material 3: M_Hose -> rubber`).
  Fix a wrong one with `"material_classes": {"M_Pipe_02": "metal"}`. Classes: paint, metal,
  chrome, rubber, glass, lens, plastic, wood, fabric, unknown.
- Lay each material's base with `"only": "<class>"` (rubber material on rubber, a red fill on
  `lens`, a dark glossy fill on `glass`); paint everything else first. Wear presets then
  follow `library/material_rules.json`: chips and rust stay off rubber and glass (rust only
  as run-off residue next to rusty steel), chrome does not fade, nothing non-metal turns
  metallic. Override per class with `material_rules`, or per layer with `"rules": false`.
- `"wear": "light"` is the default: the strongest, most plausible wear only. Use
  `"medium"` for a working machine and `"heavy"` for a wreck, or per effect
  (`{"default": "light", "dirt": "medium"}`). Set the level before tuning any preset.
- Decals: `{"name": "number", "decal": {"image": "decals/09.png", "at": [...], "normal": [...],
  "size_m": 0.6}}`, placed under the wear layers so they age with the paint. Get `at` and
  `normal` with `python tools/vtd_decals.py locate <maps> <x px> <y px>` from a pixel of a
  texture. Keys in `tools/vtd_decals.py`.
- Iterate fast: `layer_composite.py <recipe> --out <dir> --preview 512 [--until <layer>]`
  writes `preview_sheet.png` (mask, basecolor and roughness after every layer) in seconds.
- Several texture sets: run one composite per set (each with its own `maps`), in parallel
  processes when the machine has the cores; they share the 3D frame from the bake.

**Microsurface: smooth or rough?** Decide this before any wear. The normal map carries only
relief you could feel with a fingernail; everything else is roughness and color.
`library/microsurface.json` holds the defaults the compositor applies to every top-level
layer (`relief` scales a layer's own normal and height: 0 = roughness and color only):
- Smooth (relief 0.15-0.25): factory paint and powder coat, molded plastic, machined or
  brushed steel, aluminum, copper, brass. Gloss differences, orange peel, brushing and
  scuffs show as roughness, not bumps. Chrome and glass: none.
- Satin (0.2-0.35): molded rubber, galvanized zinc. Tread, ribs and knurling are mesh detail.
- Rough (0.6-1): rust scale, concrete, plaster texture, cardboard, wood grain, scans.
- Wear: scratches, polished edges, dirt, dust, stains and fade have no relief at all. A use
  scratch is a lighter, glossier line (fill with a lighter color and lower roughness);
  chips keep a shallow step (0.5); rust 0.6.
- Condition rarely adds relief: new, used, worn and weathered surfaces keep the material's
  relief and change roughness and color; only corrosion (scale, pits, blistered or flaking
  paint) adds real relief.
Set `"normal_strength"` (or `"relief"`) on a layer to override, `"microsurface": false` on the
recipe to keep every layer as drawn. `vtd_reference.py compare` prints a `bump` column (fine
normal relief per region) to check this against a reference.

Check repetition on every result: `vtd tiling check <textures>/basecolor.png` (and
`roughness.png`). `verdict` must be `no_repetition`; on `faint_repetition` or
`repetition_visible` (`period_px` gives the repeat offset) turn on `detile` (plus `rotate`
for materials without direction), lower `tile`, or break the layer with a grunge mask.

## 7. Preview and iterate

```
blender -b --factory-startup -P tools/blender/render_preview.py -- --mesh <asset> --textures <job>/textures --out <job>/render/v1 --samples 96 --resolution 1200 --turntable 36
python tools/turntable_gif.py <job>/render/v1_turntable <job>/render/v1_turntable.gif
```
Renders with EEVEE by default (real-time, a few seconds for all views); pass
`--engine cycles` only for a path-traced beauty shot. Renders `hero`, `top`, `detail` stills on a flat dark grey background (the HDRI still
lights the asset; `--background hdri` shows it) and, with `--turntable N`, N light frames
(512 px, 16 samples, denoised) of the asset turning once, made into a GIF. For several
texture sets, give `--textures` a folder with one subfolder per material name
(`<dir>/TS_Body/basecolor.png`...); a set whose name contains "glass" renders as glass.
`--orbit 35,145,215,325 --orbit-height 0.28 --lens 40 --width 1400 --margin 0.8` adds views
from around the asset. The whole run
takes about two minutes on a GPU; keep it light, it is for judging textures, not beauty
shots. Look at the stills and the GIF before changing anything, list what looks wrong
(roughness and highlights show best in the GIF), change the recipe, and re-run steps 6-7
(masks are cached).

**Side by side with an original.** Use `tools/vtd_compare.py review` (skill
`vtd-render-compare`, rule 39): it renders both sides with the same settings, makes the enhanced
boards (saturation, median, pale and dark spots, high-pass, hue difference, regions) and ranks
the differences; read every board before reporting. By hand: render both with `--compare` (brighter HDRI 2.5, softer sun
1.2, same for both sides) and the same `--orbit`, so lighting never decides the comparison. If
one side comes out near-black, check its maps before the lights: a roughness or metallic map
that is white everywhere is a broken download (Poly Haven's ammo can arrived that way and
rendered as black matte metal). `render_preview.py`, `vtd_reference.py compare` and
`convert_textures.py` now warn about such maps; render and score leave them out, and the user
should re-download that file.

## 8. Single-image utilities

- Make any image tileable: `vtd seamless fix in.png out.png`; verify with `vtd seamless check`.
- Score visible repetition of any map: `vtd tiling check map.png` (score 0..1, verdict, repeat offset).
- `vtd pbr normal height.png normal.png`, `vtd pbr pack-orm --roughness ... --output orm.png`.
- Quick flat preview of a texture folder without a 3D render: `python tools/preview_flat.py
  <textures> out.jpg`.

## 9. Report

Finish with `python tools/token_report.py mark stop --label texturing` and
`python tools/token_report.py report --label texturing`. Tell the user the texturing cost:
`output_tokens`, `fresh_input` and `cache_read_input_tokens`, plus model calls and minutes.
Report modeling tokens (`--label modeling`) only when asked. Also hand over the preview
renders and the texture folder path.

## Known limits

- The thickness map is not baked.
- `grow`, `blur`, `warp`, `edge_falloff` and `border` work in UV pixels (see section 6);
  with `physical_scale` they are converted to the same centimeters at any texel size.
- Material classes come from names and a few material values; unnamed or generic
  materials (`Material.001`) are `unknown` and get every effect. Name them or set
  `material_classes`.
