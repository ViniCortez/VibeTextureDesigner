"""Composite PBR material layers through masks into final texture maps.

A JSON recipe lists layers from bottom to top. Each layer is a library material, a set of
scanned/photo texture maps or a flat fill, optionally limited by a mask. Per layer, base
color, roughness, metallic, height and the material's own normal (microsurface) are
blended. The final normal combines the blended material normals with a normal derived from
the composite height (chips, layer edges) using reoriented normal mapping. An ORM texture
(ambient occlusion, roughness, metallic) is packed too.

Every key is checked before the run (tools/vtd_recipe.py): an unknown or ignored one gives a warning with
the nearest valid name, or stops the run with --strict. `python tools/vtd_recipe.py --keys` lists them all.

Recipe keys:
  size, ambient_occlusion, height_normal_strength (default 6.0)
  normal_bits                 16 (default) or 8, dithered: bits per channel of normal.png (see save_maps)
  base_normal                 the mesh's own tangent normal map (OpenGL; "base_normal_directx":
                              true for DirectX), e.g. baked from a high-poly: kept under every
                              layer, so retexturing a game-ready asset keeps its bolts and vents.
                              {"file": "ref/normal.png", "smooth": 4} keeps only what is wider than about
                              that many texels of a 2048 map: the folds of a hide or a cloth stay, the
                              grain, threads and scratches of the old texture go
  bbox_size                   [x, up, depth] meters of the baked mesh bounds. Optional when the
                              maps folder has mesh_info.json (bake_mesh_maps.py writes it).
  maps                        mesh map folder (position, world_space_normals, ...); needed by
                              "noise" masks. Default: "maps" next to the recipe.
  wear                        global wear intensity: "none" | "light" (default) | "medium" |
                              "heavy", or a number 0-1, or per effect {"default": "light",
                              "rust": "medium", "dirt": "heavy"}. "medium" leaves every mask as
                              authored (how recipes looked before this key existed); "light"
                              keeps only the strongest, most plausible wear. Layers are tagged
                              with an effect (chips, wear, rust, dirt, dust, fade, scratches,
                              stains) by their "effect" key or by the preset their mask uses;
                              a layer with "intensity": false is never scaled.
  microsurface                true (default): each top-level layer gets the relief that
                              library/microsurface.json gives its material or wear effect
                              (scratches, dirt, dust, stains, fade, polished wear: none, so they
                              are roughness and color only; paint 0.25, plastic 0.15, machined
                              steel 0.15, rust 0.6...). false keeps every layer's relief as
                              drawn; {"materials": {"plastic": 0.4}, "effects": {"chips": 1}}
                              overrides entries.
  look                        2: the mask presets of today; vtd_prop.py build writes it. 1, and a recipe with neither
                              "look" nor "noise_style": those from before December 2026 (vtd_look1.py)
  physical_scale              true (default): presets and noise keep their real size in meters
                              on any object. A preset tuned on a 1.6 m prop gets the same
                              centimeter-sized patches on a 9 m machine instead of patches 6x
                              bigger, and pixel radii follow the texel size, so 1K and 2K maps
                              look alike. Objects up to 1.6 m with 2.5 mm texels are unchanged.
                              Noise detail finer than two texels is dropped (no speckle).
  material_classes            {"M_Hose_01": "rubber", "*Hoses*#3c3f42": "rubber", "#dadddf":
                              "chrome", ...}: patterns (later ones win) over the material, the
                              object and, with a color-id bake, the id color; overrides the automatic material
                              classes (from material_id.png and material_ids.json, written by
                              bake_mesh_maps.py; see tools/vtd_regions.py for the classes)
  material_rules              per class and effect, overrides library/material_rules.json:
                              {"rubber": {"rust": 0, "dirt": 1}}. 0 = never, 1 = full, a
                              fraction, or "runoff" (only as residue next to a class that has
                              it, e.g. rust dust on a hose resting on rusty steel). {} disables
                              every rule. "metallic": false keeps a class non-metallic.
  ground_m                    height of the ground in meters from the bottom of the bounds
                              (default 0: the lowest point). Used by the "height" mask source.
  antialias                   true (default): mask "levels" never cut harder than the texel size,
                              so low resolution masks get smooth instead of stair-stepped edges.
  noise_style                 "classic" (default, how recipes looked before the key existed) or "natural":
                              gradient noise with every octave turned, so no patch, spot or leather cell
                              lines up with the axes, and rounder marks get irregular outlines. The values keep
                              their distribution: masks keep their coverage. A "noise" or "grunge" spec
                              can set its own.
  noise_detail                0-1 (default 0; 0.9 is a good value): every "noise" mask goes on below its own
                              octaves down to two texels, each at this share of the one before. Without it a
                              10 cm patch has nothing smaller than 25 texels in it and reads as a cloud.
                              Also per spec.
  noise_space                 "bounds" (default): "scale" counts cells across each side of the box, so a long
                              object gets long stains; "isotropic": across the longest side, so they stay round
  layers[]:
    name                      unique label
    material | textures | fill
                              material: id of a procedural material in library/materials/
                              (`"params": {...}` overrides its params; tint, saturation,
                              brightness, part_variation also apply)
                              textures: "scan:<id>" (library/scans.json, cached download;
                              "scan_res" picks 1k/2k/4k) or a folder of scanned/photo maps
                              named basecolor, roughness,
                              normal (OpenGL), height, ao (.png/.jpg), e.g. fetch_material.py output
                              fill: {"basecolor": [r,g,b] or "#rrggbb", "roughness": x, "metallic": x,
                              "height": x}. Beside an "adjust" both count: tint what is there and carve it
                              (a crease). A film (a wear layer without "height") leaves the relief below alone.
    uv_rotate                 textures: 0/90/180/270, turns the texture (and its normals) on the
                              UVs, e.g. so wood grain runs along U
    part_offset               textures: name of a per-part id map in the maps folder (bake with
                              --attribute part_id); every part reads the texture at its own random
                              offset, so no two boards share the same grain
    part_variation            {"map": "part_id", "brightness": 0.12, "saturation": 0.1,
                              "roughness": 0.05}: per-part random shifts (real boards never match)
    height_from_color         textures without height: build height from the color's detail
    strips                    textures of side-by-side planks (grain along the texture's V):
                              every board of the mesh gets one whole scanned plank, never a
                              gap or end joint across it. {"count": planks across the texture,
                              "first": U of the first gap (0-1), "texture_meters": width of the
                              texture, "uv_meters": meters per 0-1 UV, "face_map": per-face id
                              map, "part_map": per-part id map, "joint_threshold": 0.03,
                              "grain": "v" (default) or "u" when the planks run along the
                              texture's U, "edges": [plank gaps along the other axis, 0-1,
                              may pass 1 for a plank that wraps] instead of count/first,
                              "along_range": [lo, hi] usable stretch along the grain, in
                              the texture's own U or V, instead of joint detection}.
                              The mesh UVs must run along each board's grain (U = length).
    tile                      int or [u, v] repeats of the material over 0-1 UV
    detile                    true or {"seed": n, "rotate": bool, "cell": repeats}: stochastic
                              hex tiling, removes visible repetition of tiled materials. Use
                              rotate only for materials without direction (no brushing/grain).
    roughness_remap           [min, max]: rescales the material roughness into a physical range
    normal_strength           scales the layer's normal and height relief (0 = roughness and color only);
                              "relief" is the same key; on a fill with a "height" it is the share of the
                              step that is kept. Unset, library/microsurface.json decides
                              for top-level layers: wear effects such as scratches, dirt and stains
                              get none, smooth materials (paint, plastic, machined metal) a little
    height_offset             added to the layer height (negative = chipped below paint)
    step_mm                   how far the layer lies over the surface below it in millimeters, whatever the size of a
                              texel and the material's own height (-0.5: old paint stands that much over bare wood)
    height_edge               "soft" (default): height blends through a softened mask, so a
                              dirt or stain edge never draws a ridge in the normal map;
                              "sharp" for real steps (paint chips, cuts, scratches)
    opacity                   0-1
    only | except             material selection: a class ("rubber"), a material name pattern
                              ("M_Hose*"), a list, or {"class": [...], "name": [...]}. The layer
                              is hard clipped to (or kept off) those materials, so a lamp's
                              paint never leaks past the lamp's own mesh.
    effect                    wear category of the layer (see "wear"); "base" for a layer that
                              is a material, not wear. Presets set it automatically.
    rules                     false: ignore the per-material rules for this layer
    intensity                 false: ignore the global wear intensity for this layer
    rest                      a layer of its own, after the wear: {"share": 0.35, "fine": 0.15, "mid": 0.45,
                              "thin": 0.6}. Calm zones over about "share" of the surface ("size_m", "seed",
                              "interior", "flat" place them), where the eye rests. "fine" and "mid" (0-1) are
                              how much of the grain ("fine_px" 3) and of the small blotches ("mid_px" 14)
                              goes; "thin" (0-1) leaves out the weak marks of every wear layer there
                              instead of blurring them, which is what calm places of real surfaces look like.
                              The older "amount" (without "fine") blurs the grain away.
    thin                      false: the "thin" of the rest zones leaves this layer alone (broad shading)
    decal                     instead of material/textures/fill: an RGBA image projected in 3D
                              (see tools/vtd_decals.py for the keys). Wear above ages it.
    halo                      {"fringe_mm", "fringe", "granular", "width_mm", "adjust", "noise",
                              "lip_mm", "lip"}: soft transition around a hard-edged layer
                              (paint chips): the chip material crumbles out in grains, the
                              paint near it turns darker, greyer and rougher, and its edge
                              gets a small step. See apply_halo. Measured on Poly Haven maps.
    mask                      a mask spec (below), or a path with the legacy keys mask_invert,
                              mask_levels, mask_blur, mask_channel
    mask_ops                  [{"op": "multiply"|..., ...spec}] applied after the mask spec
    adjust                    {"saturation": -0.5, "brightness": 0.08, "contrast", "hue",
                              "tint": [r, g, b], "roughness": 0.15, "metallic"}: instead of
                              painting a colour, shifts what is already there inside the mask
                              (UV fading, chalking, yellowing, greying wood, darkening grime)
    detail                    {"source": "grunge", "name": "dust", ..., "color": 0.3,
                              "roughness": 0.1, "height": 0.02}: fine structure inside the
                              layer (grain of dirt, dust clumps, grime). Use it on every dirt,
                              dust and grime fill: a flat fill reads as blur up close.
                              A list of such dicts applies each in turn (color from a soft
                              mottle, roughness and height from per-texel grain). "drift": 2 moves the
                              color along its own hue (dE), "where": a mask spec fades the detail out.
                              "depth_mm": the source as real relief, 0-1 over that many millimeters, taken from
                              texel to texel straight into the normal map: a crevice one texel wide stays a fine
                              line (leather grain), where "height" makes it three to four texels wide.
                              {"source": "spectrum"} is the grain of a real surface in one entry: color,
                              gloss and relief from one seed, at every size, as measured on originals
                              (library/spectra.json, keys in tools/vtd_spectrum.py). Use it instead of a
                              mottle plus a texel grain on every base material.
    soften                    dirt, dust and stain layers ("effect" dirt, dust, stains, or their
                              presets) get a soft edge with detail by default (MaskContext.soften,
                              width 48 px of a 2048 map): real dirt fades out over a few
                              centimeters and keeps its grain in the fade (rule 37). A dict
                              {"width", "detail", "scale", "keep", "seed"} tunes it, false turns
                              it off. {"style": "torn"} frays the edge into tongues, islands and crumbs
                              instead of a cloudy fade ("width" 96, "size": largest tongue as a share of the
                              width 1.5, "tear" 0.7: share of that against the smooth ramp, "edge" 0.6: how
                              soft each crumb is, "uneven" 0.5: torn here, smooth there, "gain" 0.8).
                              "edge": "crisp" keeps a hard outline (splash dots, chalk
                              marks, drips with a dried rim). Top-level "dirt_soften" sets the
                              default for a whole recipe (false = off).
    blend                     how the layer lands on each channel (Painter's per-channel blend
                              modes). A mode for every channel ("multiply"), or a dict per
                              channel {"basecolor": "multiply", "roughness": "add", "height":
                              "add", "metallic": "none"}. Modes: normal (default, mix by the
                              mask), multiply, screen, overlay, soft_light, add, subtract
                              (add/subtract work around 0.5 for roughness, height and color:
                              a value of 0.5 changes nothing), darken, lighten, replace (the
                              layer's value wherever the mask is above 0) and none (the
                              channel is left alone; "channels": [...] keeps only the listed
                              channels, the others get none).
    height_blend              {"contrast": 0.7, "offset": 0.0} or {"level": 0.45, ...}: the
                              mask only keeps the texels where the layer stands above what is
                              below it (Designer's Height Blend). With "level" the layer is a
                              flat surface at that height (mud or water filling the low parts,
                              between treads and in dents); otherwise its own height is
                              compared with the stack's. contrast 0 = a soft 0.1 ramp, 1 = a
                              hard cut; offset raises the layer. Set "invert" to keep the
                              opposite side (dust sitting on the high parts).
    crisp                     0-1 (per layer, or top-level "crisp" for every layer of a recipe
                              built by vtd_prop.py; default 0): breaks every soft transition
                              of the mask with crisp noise (crisp_transition), so a gradient
                              never reads as blur. Layers inside library materials use
                              MATERIAL_CRISP. Grunges can follow the wood grain with
                              "direction": "grain" (maps/grain_dir.png from vtd_prop.py) or "limb" (along a trunk
                              or a branch, round its bends).

Mask spec (every key optional except the source):
  "source": path | "map:<name>" | "noise" | "grunge" | "preset" | "height" | "crease" | "material" | "decal"
             | "streaks" | "runs" | "dissolve" | "random" | "sky" | "rest" | "line" | "wound" | "near" | "molded" | "frieze" | "limb"
             | "stripes" | "layer:<name>" | "stack:<channel>" | another spec
             ("mask" is accepted as an alias of "source"). "map:curvature" reads
             <maps>/curvature.png from the recipe's maps folder. Four maps of the form are worked out from
             the others when a recipe first asks for them (tools/vtd_form.py): "map:shelter" (places hands,
             rain and cloths do not reach), "map:curvature_wide" (dents and bulges centimeters
             across), "map:sky" (open to the sky, whatever the normal says) and "map:face_tone".
  grunge only: "name" (see `python tools/vtd_grunge.py`), "scale", "seed" and the grunge's
              own params. Evaluated in 3D meters on the position map: no tiling, no seams.
  preset only: "name" of library/masks/<name>.json and "params": {...}.
  noise only: "scale": float or [x, up, depth] cells across the object (in physical mode:
              across a 1.6 m object, so features keep their size in meters), or "size_m":
              feature size in meters; "octaves" (5), "gain" (0.5), "seed", "noise_style",
              "noise_detail". Evaluated in 3D on the position map: no tiling, no seams.
  "height" source: 1 near the ground, fading upward. "range_m": [full, zero] meters above
              the ground, or "full"/"zero" as fractions of the object's height with
              "max_m" capping them in meters (ground dirt reaches ~1 m on a tall machine).
              "per": "part" (material regions) or "island" measures the band inside each part
              instead of the whole object: stains running down a pot's body from its rim
              (rule 50) take {"source": "height", "per": "part", "full": 0.15, "zero": 0.8,
              "invert": true}.
  "crease" source: thin lines along the creases of the relief (the foot of a stamped panel,
              both feet of a groove, a fold), found in the curvature map by a line test
              that drops dents and paint texture. "side": step (default: both sides of a
              stamped step, where dirt gathers) | concave (only the foot) | convex (the
              ridge, where paint wears) | both; "width" px of the soft
              line (6); "scale" (16), "length" (64), "texture" (2.0), "pre_blur" (3), "threshold". Use it
              for cavity dirt and crease wear instead of a blurred curvature or AO band
              (rule 38).
  "dissolve" source: marks whose amount is a share of the surface and whose places follow the form.
              {"share": 0.012, "size_m": 0.012, "drivers": [{"weight": 1.6, "mask": {...}}]}: a noise with
              crumbs of every size is cut where it leaves `share` of the texels the layer can reach; where
              a driver's mask is 1 the marks come `weight` standard deviations easier (from 1 %: +1 makes 9 %,
              +2 makes 37 %, -2 almost none). Chips, flecks and stains then cluster at edges and thin
              out by density, never by fading. The wear level scales the share (light 0.5, medium 1,
              heavy 2.6). "uneven" 0.5: how much they gather in places (0 scatters them like salt),
              "keep" 0.95 crumbly to 0.6 smooth, "soft" 0.15: width of the outline, "seed".
              "shape": "colonies" grows round marks from points until they meet, as rust does on bare steel;
              "inset_m" 0.002 draws the same marks that much smaller, so two layers make a rim and a heart.
              "shape": "spray" is a cloud that thins out into specks, for oxide, soot and settled grime:
              "specks" 0.5 of their strength, "specks_mm" 0.8 their size, with a "soft" of 2 to 3.
  "random" source: one value 0-1 for each "per": "face" (default, by the direction a place looks) |
              "island" | "board" (islands that go on in each other are one: no tone changes at a UV seam) |
              "panel" (what the grooves of the mesh part: the pieces of a cover that is sewn or laid together; "groove" 0.46: the
              curvature under which a place lies in one, "gap_m" 0.003: how wide a hole in a groove may be) |
              "part" (or the ids of a "map": "part_id"), "seed". For "detail": the faces of a
              real box never have quite the same shade or gloss.
  "line" source: a line you trace on the object, through "points" [[x, up, depth], ...] in 0-1 of the bounding
              box, "width_m" wide (0.01, or one width per point; one point is a dot): the open gap between two
              flaps, a tear, a cut, a drip seen in the photo. "ragged" 0-1 tears its outline (0), "soft_m" is the
              width of the outline (a texel; centimeters for a driver of "dissolve"), "seed".
  "wound" source: a strip wound round a line, as cane round the rim of a basket or cord round a handle: "lines", each a list
              of points as in "line" (first and last the same: a ring), "every_m" (0.008) from turn to turn, "cover" (0.35) the
              share the turns hide, "lean" (1) turns it climbs on its way round, "uneven" (0.4), "seed"; "flat": true for the rim of a sheet, not a pole. "output": "turns" (1 on
              a turn), "relief" (each a small cord), "tone" (a value for every turn) or "streaks" (0-1, along strip and rim).
  "frieze" source: ornament that repeats along a molding or round a frame: {"source": "frieze", "of": {"pattern": "leaf_bead", "inner": [0.304,
              0.33], "width_m": 0.018}} (tools/vtd_frieze.py; ready ones in library/friezes.json). "output": "relief" (0 on the floor of
              the band, 1 on top; default), "tops" (1 on what stands proud) or "foot" (1 where dirt stays: round the bumps and in the two grooves beside the band)
  "molded" source: grooves and ribs that repeat around an axis, drawn in space: the tread and side walls of a tire, a roller, a
              knob. "pattern": a name of library/molded.json ("road", "ribs", "blocks", "sidewall"), a list of names, or strokes of
              your own (tools/vtd_molded.py). "output": "grooves" (1 in a groove), "ribs" (1 on what stands out) or "relief" (0.5 the
              surface, 0 the floor of a groove, 1 the top of a rib); "wall_mm" (1.5) the slope beside a groove, "axis" (short, the
              shortest side of the object), "center", and by hand, for a tire on its rim: "tread_m" half its width, "side_m" [inner,
              outer] radius of the side wall.
  "limb" source: a trunk, a branch, a root or a cable as if it were straight (tools/vtd_limb.py). "output": "along" (0 at one end, 1 at
              the other, round every bend) or "end" (1 on what faces along it: a cut, a break, a stub). The same straight form is what
              "direction": "limb" of a grunge, a "dissolve" or a spectrum follows: cracks, fibers and streaks that bend with the limb.
  "stripes" source: blocks or stripes painted by hand across the object, 1 on every second one: a road barrier, a kerb, a hazard edge, a
              pole. "along" "x" (default), "up", "depth" or a direction [1, 1, 0] (slanted stripes); their borders either as "edges": [0.24,
              0.48, 0.74], 0-1 of the bounding box along it, or as "every_m": 0.4 with "start_m" (0) and "share" (0.5: how much of a pair is
              1). "wander_mm" 4: how far the brush strayed from the line, "soft_mm" 1, "seed"; "output": "border" is 1 on the borders, "width_mm" (10) wide.
  "near" source: 1 where the surface touches what "of" (a mask spec) covers, 0 at "reach_m" (0.02) from it, measured
              in space over UV islands and parts and not through a board: the black an iron nail leaves in wood
              ({"source": "near", "of": {"source": "material", "class": ["metal"]}, "reach_m": 0.015}).
  "runs" source: drops that follow gravity over the real surface, across UV islands, from the places
              of "from" (a mask). "count" 40, "length" 0.12 and "width" 0.004 in meters, "meander" 0.3,
              "fade" 0.5, "bulb" 0.5 (the drop at the end), "seed". See tools/vtd_runs.py.
  "sky" source: how much of the open sky within "spread" (35) degrees of straight up reaches a place:
              where dust settles and rain and sun arrive; it stops under an overhang.
  "rest" source: the calm zones of the recipe's "rest" layer (or of its own "share", "size_m", ...).
  "material" source: 1 on the selected materials ("select": same as a layer's "only").
  "decal" source: the coverage of a decal spec (e.g. to keep dirt off a fresh sticker).
  "layer:<name>" source (an anchor): the final mask of an earlier layer of the same stack,
              after its intensity, material rules and crisp edge, so dirt can gather in the
              chips that were actually painted, rust can grow out of them and a stain can
              stop where a sticker is. "layer:<name>" must name a layer above this one.
  "stack:<channel>" source: the stack as it stands before this layer: "stack:height" (the
              height so far, 0-1), "stack:roughness", "stack:metallic", "stack:luminance"
              (basecolor brightness). E.g. dust on the high points of the chipped paint
              ({"source": "stack:height", "levels": [0.5, 0.6]}).
  "channel": "r"|"g"|"b"     e.g. "g" of world_space_normals = up-facing amount
  "warp": {"amount": a, "scale": s, "seed": n}   breaks the mask edge with 3D noise added
                             before the levels (a / 40 = value swing; 8-16 typical). It is
                             continuous across UV seams and only moves the soft edge.
  "wobble": 0.03             map:position only (default 0.03 = 3 % of the bounding box):
                             bends the position plane with 3D noise so region bands never
                             cut a straight line across tubes, rims and panels. 0 = off.
  "blur": px, "invert": bool, "levels": [low, high] ([high, low] reversed = a falling ramp), "gamma": g,
  "upper": 0.1 or "lower": 0.1 in place of "levels": the tenth with the highest or the lowest values, of a field that has one
                             value 0-1 for every piece ("random", grunge strips "piece"). A material parameter can set it.
  "grow": px                 spreads the mask out (rust creeping from chips)
  "breakup": {"amount": 0.35, "spread": 16, "scale": 20, "detail": 0.6, "seed": 0}
                             runs before the levels (spread in px of a 2048 map, scaled with size): spreads the mask into a gradient
                             around itself and shifts it with large + fine 3D noise, so wear
                             and dirt spread into the surface in places, retreat in others
                             and get a jagged border. Use it for every wear, chip and dirt
                             mask built from curvature or AO; a grunge multiplied on top
                             only cuts pieces out of a strip that still follows the edge.
  "edge_falloff": px         1 at the inside edge of the mask, fading to 0 px inward: dirt
                             and rust that collect where a flat panel meets a wall or a
                             fitting (drum lid against its rim, floor against walls)
  "border": px               keeps only a soft band along the mask's edge: tide lines of
                             dried puddles, rings of stains
  "band_mm": [from, to]      keeps the strip between two distances from the mask's outline, in millimeters:
                             [0.5, 2] a bright line inside the edge, [-5, 0] the stained strip outside it.
                             "band_soft_mm" (a texel) is how it fades on both sides, "band_rough" 0-1 (0.4) lets the
                             outline of the strip wander ("band_seed"). The transition every coat, rust and stain has (rule 65)
  "soften": {"width": 24, "detail": 0.6, "scale": 30, "keep": 1.0, "seed": 0}
                             runs last (width in px of a 2048 map): a soft fade around the mask
                             with grain inside the fade, never a plain blur. The fade is
                             centred on the old edge, thin lines keep their strength ("keep"),
                             and the inside keeps its own texture. Dirt layers get it by default.
                             "style": "torn" as in the layer's "soften".
  "ops": [{"op": ..., ...spec}]  combine fields BEFORE this spec's levels, e.g. noise
                             averaged with an edge_falloff so puddles form near the rim
  "source": "streaks": run-off below emitters (rust from nails and brackets, dirt from
              ledges), in 3D on the position map so "down" is the real down on every face.
              "from": spec of the emitter pixels (e.g. nail heads), "length", "width" (meters,
              the streak widens with distance), "depth" (max distance from the emitter's surface,
              meters), "falloff" (gamma along the length, 1.5), "grid" (emitter merge step, m),
              "erode" (px removed from the emitter mask border, default 2).
              Needs the recipe's "bbox_size": [x, up, depth] meters of the baked mesh.
Ops: multiply, max, min, subtract, add, screen, average.
Order: source, channel, ops, warp, blur, breakup, invert, levels, gamma, grow, edge_falloff, border, band_mm, soften.
Paths are relative to the recipe file.

Usage: python tools/layer_composite.py recipe.json --out <dir> [--size N] [--save-masks] [--strict]
           [--preview SIZE] [--until LAYER]
Environment: VTD_THREADS (default: the cores, at most 8), VTD_CACHE_MB (600, size of <out>/work kept),
VTD_DEBUG=1 (traceback instead of one line when a layer fails).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_grunge  # noqa: E402
import vtd_limb  # noqa: E402
import vtd_look1  # noqa: E402
import vtd_frieze  # noqa: E402
import vtd_molded  # noqa: E402
import vtd_fast  # noqa: E402
import vtd_morph  # noqa: E402
import vtd_scans  # noqa: E402
import vtd_regions  # noqa: E402
import vtd_runs  # noqa: E402
import vtd_decals  # noqa: E402
import vtd_form  # noqa: E402
import vtd_recipe  # noqa: E402
import vtd_spectrum  # noqa: E402

LIBRARY = Path(__file__).resolve().parent.parent / "library"
MATERIAL_CRISP = 0.5  # grain on the soft mask edges inside library materials (crisp_transition)
from vtd_image import (PNG_LEVEL, fbm3_values, file_name, hex_detile, mesh_info, pick_index, read_float, resize_plain, resize_tileable,  # noqa: E402
                       resize_within, sample_wrap, to_8bit, uv_grid, write_png16)

CHANNELS = ("basecolor", "roughness", "metallic", "height", "normal")


def log(message: str) -> None:
    print(f"[layer_composite] {message}", file=sys.stderr)


# ---------------------------------------------------------------- cache
ENGINE = ("layer_composite", "vtd_decals", "vtd_fast", "vtd_form", "vtd_frieze", "vtd_limb", "vtd_molded", "vtd_grunge", "vtd_image", "vtd_morph", "vtd_regions", "vtd_runs",
          "vtd_spectrum")
CACHE_LIMIT_MB = 600  # of the work folder; VTD_CACHE_MB changes it
_STAMPS: dict = {}


def file_stamp(path: Path) -> str:
    """Hash of a file's content ("none" when it is missing), worked out once per version of it."""
    try:
        info = path.stat()
    except OSError:
        return "none"
    key = (str(path), info.st_mtime_ns, info.st_size)
    if key not in _STAMPS:
        _STAMPS[key] = hashlib.sha1(path.read_bytes()).hexdigest()[:16]
    return _STAMPS[key]


def code_stamp() -> str:
    """Hash of the engine's own code: a mask or material stored by other code is never read."""
    if "code" not in _STAMPS:
        here = Path(__file__).resolve().parent
        _STAMPS["code"] = "".join(file_stamp(here / f"{name}.py") for name in ENGINE)
    return _STAMPS["code"]


def load_cache(path: Path, read):
    """read(path), or None when there is no such file or it is broken (a run killed while saving)."""
    try:
        data = read(path)
        os.utime(path)  # recently used: trim_cache drops the others first
        return data
    except Exception:
        return None


def save_cache(path: Path, write) -> None:
    """write(file) under a temporary name first, so the final name never holds half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        with open(part, "wb") as file:
            write(file)
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def trim_cache(work: Path) -> None:
    """Deletes the least recently used masks and materials beyond CACHE_LIMIT_MB."""
    limit = float(os.environ.get("VTD_CACHE_MB", CACHE_LIMIT_MB)) * 1e6
    files = [(f.stat().st_mtime_ns, f.stat().st_size, f) for pattern in ("*.npy", "*.npz", "*.part") for f in work.glob(pattern)]
    total = sum(size for _, size, _ in files)
    for _, size, file in sorted(files):
        if total <= limit:
            break
        file.unlink(missing_ok=True)
        total -= size


# ---------------------------------------------------------------- image helpers
def load(path: Path, color: bool, channel: str | None = None) -> np.ndarray:
    """An image as 0-1 floats, 16-bit files at full precision (position thresholds need it)."""
    if channel:
        if channel not in ("r", "g", "b"):
            raise SystemExit(f"channel {channel!r}: use r, g or b")
        return read_float(path, True)[..., "rgb".index(channel)].copy()  # a view would keep all three
    return read_float(path, color)


resize = resize_plain


def _box_blur_axis(data: np.ndarray, radius: int, edge: float, axis: int) -> np.ndarray:
    """Edge-clamped running mean along one axis (cumulative sums, sliced views); "edge" weighs one
    more texel on each side, so the width is not limited to whole texels."""
    pad = [(0, 0), (0, 0)]
    pad[axis] = (radius + 2, radius + 1)
    padded = np.pad(data, pad, mode="edge")
    n = data.shape[axis]
    take = lambda array, start: array[start:start + n] if axis == 0 else array[:, start:start + n]
    cumsum = np.cumsum(padded, axis=axis, dtype=np.float64)
    total = take(cumsum, 2 * radius + 2) - take(cumsum, 1)
    if edge > 0.0:
        total = total + edge * (take(padded, 1).astype(np.float64) + take(padded, 2 * radius + 3))
    return (total / (2 * radius + 1 + 2.0 * edge)).astype(np.float32)


def box_blur(data: np.ndarray, radius: int, edge: float = 0.0) -> np.ndarray:
    if radius < 1 and edge <= 0.0:
        return data
    if vtd_fast.AVAILABLE and data.ndim == 2:
        return vtd_fast.box_blur(data, radius, edge)
    return _box_blur_axis(_box_blur_axis(np.asarray(data, np.float32), radius, edge, 0), radius, edge, 1)


def blur_widths(pixels: float, unit: float = 1.0) -> tuple[int, float]:
    """(whole radius, edge weight) of the box blur that, run three times, gives a "blur": pixels.

    A third of the pixels is the radius r of each box; three of them spread like a Gaussian of
    sigma sqrt(r (r + 1)). Whole radii only made "blur" 1 to 5 the same blur and "blur": 2 four
    times wider at 1K than at 4K; "unit" (texels of this map per texel of a 2048 map) keeps the
    width the same on the surface at every size."""
    r = max(float(pixels), 0.0) / 3.0
    variance = r * (r + unit) / 3.0
    whole = int((np.sqrt(1.0 + 12.0 * variance) - 1.0) / 2.0 + 1e-9)
    spread = whole * (whole + 1) * (2 * whole + 1) / 3.0
    edge = (spread - variance * (2 * whole + 1)) / (2.0 * (variance - (whole + 1) ** 2))
    return whole, float(edge) if edge > 1e-6 else 0.0


def soft_blur(mask: np.ndarray, pixels: float) -> np.ndarray:
    """Three box blurs approximate a Gaussian."""
    whole, edge = blur_widths(pixels)
    for _ in range(3):
        mask = box_blur(mask, whole, edge)
    return mask


def run_bounds(labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """First and last column of the run of equal labels each texel sits in; -1 where the label is 0."""
    h, w = labels.shape
    step = labels[:, 1:] != labels[:, :-1]
    index = np.arange(w, dtype=np.int32)
    first = np.where(np.concatenate([np.ones((h, 1), bool), step], axis=1), index, 0)
    last = np.where(np.concatenate([step, np.ones((h, 1), bool)], axis=1), index, w - 1)
    first = np.maximum.accumulate(first, axis=1).astype(np.int32)
    last = np.minimum.accumulate(last[:, ::-1], axis=1)[:, ::-1].astype(np.int32)
    first[labels == 0] = -1
    return first, last


def _blur_runs(data: np.ndarray, first: np.ndarray, last: np.ndarray, radius: int, edge: float) -> np.ndarray:
    """Row blur inside runs of equal labels (numpy twin of vtd_fast.blur_runs)."""
    h, w = data.shape
    sums = np.concatenate([np.zeros((h, 1)), np.cumsum(data, axis=1, dtype=np.float64)], axis=1)
    index = np.arange(w)[None, :]
    start = np.maximum(first, 0)
    lo, hi = np.maximum(index - radius, start), np.minimum(index + radius, last)
    total = np.take_along_axis(sums, hi + 1, 1) - np.take_along_axis(sums, lo, 1)
    weight = (hi - lo + 1).astype(np.float64)
    if edge > 0.0:
        for column, inside in ((index + radius + 1, index + radius + 1 <= last), (index - radius - 1, index - radius - 1 >= start)):
            value = np.take_along_axis(data, np.clip(column, 0, w - 1) + np.zeros((h, 1), np.int64), 1)
            total = total + edge * np.where(inside, value, 0.0)
            weight = weight + edge * inside
    return np.where(first < 0, data, total / weight).astype(np.float32)


def local_max(mask: np.ndarray, pixels: float) -> np.ndarray:
    """Smooth local maximum over about `pixels`: block max, one block of dilation, blur."""
    block = max(1, int(pixels))
    h, w = mask.shape
    hp, wp = -(-h // block) * block, -(-w // block) * block
    padded = np.pad(mask, ((0, hp - h), (0, wp - w)), mode="edge")
    pooled = padded.reshape(hp // block, block, wp // block, block).max(axis=(1, 3))
    around = np.pad(pooled, 1, mode="edge")
    grown = np.maximum.reduce([around[1 + dy:around.shape[0] - 1 + dy, 1 + dx:around.shape[1] - 1 + dx]
                               for dy in (-1, 0, 1) for dx in (-1, 0, 1)])
    up = np.repeat(np.repeat(grown, block, 0), block, 1)[:h, :w]
    return np.maximum(soft_blur(up, block), mask).astype(np.float32)


def four_neighbour_max(data: np.ndarray) -> np.ndarray:
    around = np.pad(data, 1, mode="edge")
    return np.maximum.reduce([data, around[:-2, 1:-1], around[2:, 1:-1], around[1:-1, :-2], around[1:-1, 2:]])


def line_sums(field: np.ndarray, dy: int, dx: int, steps: int) -> np.ndarray:
    """field[y - k dy, x - k dx] summed over k = 1..steps, 0 outside the image."""
    if vtd_fast.AVAILABLE:
        return vtd_fast.line_sums(field, dy, dx, steps)
    h, w = field.shape

    def shifted(k):
        out = np.zeros((h, w), np.float64)
        y0, y1, x0, x1 = max(k * dy, 0), min(h + k * dy, h), max(k * dx, 0), min(w + k * dx, w)
        if y1 > y0 and x1 > x0:
            out[y0:y1, x0:x1] = field[y0 - k * dy:y1 - k * dy, x0 - k * dx:x1 - k * dx]
        return out
    return sum(shifted(k) for k in range(1, steps + 1))


def grow_within(line: np.ndarray, limit: np.ndarray, steps: int) -> np.ndarray:
    """`steps` rounds of "take the largest of the four neighbours, never more than limit"."""
    if vtd_fast.AVAILABLE:
        return vtd_fast.grow_within(line, limit, steps)
    grown = line
    for _ in range(steps):
        wider = np.maximum(grown, np.minimum(four_neighbour_max(grown), limit))
        if np.array_equal(wider, grown):
            break
        grown = wider
    return grown


def grow(mask: np.ndarray, pixels: float) -> np.ndarray:
    """Soft dilation: blur, then boost the falloff."""
    return np.clip(np.maximum(mask, soft_blur(mask, pixels) * 2.5), 0.0, 1.0)


def remap(mask: np.ndarray, invert: bool, levels) -> np.ndarray:
    if invert:
        mask = 1.0 - mask
    low, high = levels or (0.0, 1.0)
    if high < low:  # reversed levels [0.6, 0.4]: a falling ramp (1 below 0.4, 0 above 0.6)
        return np.clip((low - mask) / max(low - high, 1e-5), 0.0, 1.0)
    return np.clip((mask - low) / max(high - low, 1e-5), 0.0, 1.0)


# ---------------------------------------------------------------- normals
def decode_normal(rgb: np.ndarray) -> np.ndarray:
    n = rgb * 2.0 - 1.0
    return n / np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-6)


def encode_normal(n: np.ndarray) -> np.ndarray:
    n = n / np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-6)
    return np.clip(n * 0.5 + 0.5, 0.0, 1.0)


def normal_from_height(height: np.ndarray, strength: float) -> np.ndarray:
    """OpenGL tangent-space normal (green up), wrapping at the borders."""
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    n = np.stack([-dx, dy, np.ones_like(height)], axis=2)
    return n / np.linalg.norm(n, axis=2, keepdims=True)


def fine_normal(relief: np.ndarray, labels: np.ndarray | None) -> np.ndarray:
    """Tangent-space normal of a relief in texels, from each texel to the next one.

    normal_from_height looks two texels apart, so a line of one texel comes out three or four wide and
    a grain of one texel hardly at all. This one takes the mean of two neighbouring steps, which puts the
    relief half a texel off its color and keeps it sharp. Nothing crosses from one UV island into another."""
    right, down = np.roll(relief, -1, 1) - relief, np.roll(relief, -1, 0) - relief
    below, beside = np.roll(right, -1, 0), np.roll(down, -1, 1)
    if labels is not None:
        same = [labels == np.roll(labels, -1, axis) for axis in (0, 1)]
        right, down = right * same[1], down * same[0]
        below, beside = np.where(same[0], below, right), np.where(same[1], beside, down)
        # the step beside this one can still end on another island
        corner = labels == np.roll(np.roll(labels, -1, 0), -1, 1)
        below, beside = np.where(corner, below, right), np.where(corner, beside, down)
    n = np.stack([-0.5 * (right + below), 0.5 * (down + beside), np.ones_like(relief)], axis=2)
    return (n / np.linalg.norm(n, axis=2, keepdims=True)).astype(np.float32)


def to_opengl(normal: np.ndarray, height: np.ndarray | None, name: str) -> np.ndarray:
    """Flip green when the material normal is DirectX, detected against its own height."""
    if height is None:
        return normal
    reference = normal_from_height(height, 1.0)
    correlation = float(np.mean(reference[..., 1] * normal[..., 1]))
    if correlation < 0:
        log(f"{name}: material normal looks DirectX; flipping green")
        normal = normal.copy()
        normal[..., 1] *= -1.0
    return normal


def scale_normal(n: np.ndarray, strength: float) -> np.ndarray:
    if vtd_fast.AVAILABLE and n.ndim == 3:
        return vtd_fast.scale_normal(n, np.float32(strength))
    scaled = n.copy()
    scaled[..., :2] *= strength
    return scaled / np.linalg.norm(scaled, axis=2, keepdims=True)


def rnm(base: np.ndarray, detail: np.ndarray) -> np.ndarray:
    """Reoriented normal mapping: detail applied on top of base."""
    # A base normal facing away from the surface (z <= 0, a bad bake texel) would divide by 0.
    base = np.concatenate([base[..., :2], np.maximum(base[..., 2:3], 0.05)], axis=2)
    base = base / np.linalg.norm(base, axis=2, keepdims=True)
    t = base + np.array([0.0, 0.0, 1.0], np.float32)
    u = detail * np.array([-1.0, -1.0, 1.0], np.float32)
    r = t * np.sum(t * u, axis=2, keepdims=True) / t[..., 2:3] - u
    return r / np.linalg.norm(r, axis=2, keepdims=True)


# ---------------------------------------------------------------- masks
# Mask presets and library materials were tuned on props up to about this size (the
# examples: 0.45-1.6 m). Larger objects get their noise and pixel radii converted so that
# features keep their real size instead of growing with the object.
REFERENCE_SIZE_M = 1.6
# Pixel radii (blur, grow, spread, ...) were tuned at about this texel size on a 2048 map.
REFERENCE_TEXEL_M = 0.0025


class MaskContext:
    def __init__(self, base: Path, maps: Path, size: int, work: Path, extent=(1.0, 1.0, 1.0),
                 physical: bool = False, px_scale: float = 1.0, ground_m: float = 0.0,
                 regions=None, antialias: bool = True):
        self.base, self.maps, self.size, self.work = base, maps, size, work
        self.extent = [float(v) for v in extent]
        self.physical = bool(physical)
        self.px_scale = float(px_scale)  # < 1 when previewing a recipe at a smaller size
        self.ground_m = float(ground_m)
        self.regions = regions
        self.antialias = antialias
        self.height_strength = 6.0  # the recipe's height_normal_strength
        self.base_normal = None  # (path, DirectX or not, texels to smooth over)
        # The look of procedural noise; a recipe's noise_style, noise_detail and noise_space set them.
        self.noise_style, self.noise_detail, self.isotropic = "classic", 0.0, False
        # Noise "scale" is cells across the bounding box: on a 9 m machine scale 6 made 1.5 m
        # blotches (and stretched them, 9 m x 3 m). Physical mode multiplies the cells per
        # axis so a cell keeps the size it has on a REFERENCE_SIZE_M prop.
        self.noise_gain = np.maximum(1.0, np.asarray(self.extent) / REFERENCE_SIZE_M) if self.physical \
            else np.ones(3)
        # Set for each layer: the texels it can reach, and how much the wear level scales a "share".
        self.scope, self.share_gain = None, 1.0
        self.where = ()  # the layer at work, inside the layer that holds its material
        self.rest = None  # the recipe's rest layer: where the eye rests ("source": "rest")
        self._labels = {}
        self._maps = {}
        self._runs = None
        self._position = None
        self._valid = None
        self._px_factor = None

    # ------------------------------------------------------------ baked maps
    def labels(self, size: int | None = None) -> np.ndarray | None:
        """The UV island every texel belongs to, at this map's size or another: 0 off the mesh, the
        number vtd_prop.py islands prints otherwise (1 when the bake has no island map). None when
        the maps know nothing of the mesh (a tileable sheet).

        What is on the mesh: coverage.png, the texels the baker really hit; else island.png; else
        the position map. A bake that grows its maps into the gutter grows island.png too, so
        only coverage.png tells the padding from the surface."""
        size = size or self.size
        if None not in self._labels:
            self._labels[None] = self._native_labels()
        native = self._labels[None]
        if native is None or native.shape[0] == size:
            return native
        if size not in self._labels:
            pick = pick_index(native.shape[0], size)
            self._labels[size] = native[pick][:, pick]
        return self._labels[size]

    def _native_labels(self) -> np.ndarray | None:
        coverage, island, position = (self.maps / f"{name}.png" for name in ("coverage", "island", "position"))
        ids = covered = None
        if island.is_file():
            rgb = np.rint(read_float(island, True) * 255.0).astype(np.int32)
            ids = rgb[..., 0] + 256 * rgb[..., 1] + 65536 * rgb[..., 2]
        if coverage.is_file():
            covered = read_float(coverage, False) > 0.5
        elif ids is not None:
            covered = ids > 0
        elif position.is_file():
            covered = read_float(position, True).sum(axis=2) > 1e-4
        if covered is None:
            return None
        if ids is None:
            return covered.astype(np.int32)
        if ids.shape != covered.shape:
            pick = pick_index(ids.shape[0], covered.shape[0])
            ids = ids[pick][:, pick]
        return np.where(covered, np.maximum(ids, 1), 0).astype(np.int32)

    def island_ids(self):
        """labels(), or None when the bake has no island map (the islands are not known)."""
        return self.labels() if (self.maps / "island.png").is_file() else None

    def baked(self, name: str, channel: str | None = None) -> np.ndarray:
        """One channel of a map of the maps folder ("curvature", "ambient_occlusion"...) at this
        size. Resizing never mixes two UV islands or an island with the empty space around it."""
        key = (name, channel)
        if key in self._maps:
            self._maps[key] = self._maps.pop(key)  # most recently used last
            return self._maps[key]
        path = self.map_path(name)
        if not path.is_file():
            known = ", ".join(sorted({f.stem for f in self.maps.glob("*.png")} | set(vtd_form.MAPS))) or "none"
            raise SystemExit(f"\"map:{name}\" needs {path} (maps there: {known})")
        self._maps[key] = self._fit(load(path, False, channel))
        while len(self._maps) > 8:
            self._maps.pop(next(iter(self._maps)))
        return self._maps[key]

    def map_path(self, name: str) -> Path:
        """File of a map; the maps of the form (vtd_form.MAPS) are made first when they are missing."""
        return vtd_form.ensure(self.maps, name, self.work) if name in vtd_form.MAPS else self.maps / f"{name}.png"

    def _fit(self, data: np.ndarray) -> np.ndarray:
        if data.shape[0] == self.size:
            return data
        labels = self.labels(data.shape[0])
        return resize(data, self.size) if labels is None else resize_within(data, labels, self.size)

    def picked(self, name: str) -> np.ndarray:
        """A map of ids (part_id, face_id) at this size: the nearest texel's id, never a mix."""
        path = self.maps / f"{name}.png"
        if not path.is_file():
            raise SystemExit(f"{path} missing: bake it with bake_mesh_maps.py --attribute {name}")
        ids = read_float(path, True)[..., 0]
        pick = pick_index(ids.shape[0], self.size)
        return ids if ids.shape[0] == self.size else ids[pick][:, pick]

    def position(self) -> tuple[np.ndarray, np.ndarray]:
        """(position map, texels on the mesh)."""
        if self._position is None:
            path = self.maps / "position.png"
            if not path.is_file():
                raise SystemExit(f"noise masks need {path} (bake_mesh_maps.py output)")
            self._position = self._fit(read_float(path, True))
            self._valid = self.labels() > 0
        return self._position, self._valid

    def points(self) -> np.ndarray:
        """Positions (N, 3) of the texels on the mesh, 0-1 of the box."""
        if getattr(self, "_points", None) is None:
            position, valid = self.position()
            points = np.ascontiguousarray(position[valid])
            if self.size > 2048:  # 200 MB at 4096: worked out again each time
                return points
            self._points = points
        return self._points

    def meters(self) -> np.ndarray:
        if getattr(self, "_meters", None) is None:
            meters = self.position()[0] * np.asarray(self.extent, np.float32)
            if self.size > 2048:
                return meters
            self._meters = meters
        return self._meters

    def world_normals(self) -> np.ndarray | None:
        """Baked world normals (h, w, 3) in the maps' x, up, depth frame, unit length; None when
        they were not baked."""
        if not hasattr(self, "_normals"):
            path = self.maps / "world_space_normals.png"
            self._normals = None
            if path.is_file():
                n = self._fit(read_float(path, True)) * 2.0 - 1.0
                self._normals = (n / np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-6)).astype(np.float32)
        return self._normals

    def limb(self) -> tuple:
        """(places, normals, way), each (h, w, 3): the object as a limb laid out straight, x along it (vtd_limb.straighten), and the
        direction along it in the world. What the directions called "limb" read."""
        if getattr(self, "_limb", None) is None:
            valid, normals = self.position()[1], self.world_normals()
            if normals is None:
                raise SystemExit(f"direction 'limb' needs {self.maps / 'world_space_normals.png'}")
            path = self.work / f"limb_{self.key(['limb', *(self.stamp(name) for name in ('coverage', 'position', 'world_space_normals'))])}.npy"
            stored = load_cache(path, lambda file: np.load(file))
            if stored is None or stored.shape != (int(valid.sum()), 9):
                laid = vtd_limb.straighten(self.meters()[valid], normals[valid])
                stored = np.concatenate([laid["places"], laid["normals"], laid["way"]], 1).astype(np.float32)
                save_cache(path, lambda file: np.save(file, stored))
            whole = np.zeros((*valid.shape, 9), np.float32)
            whole[valid] = stored
            self._limb = (whole[..., :3], whole[..., 3:6], whole[..., 6:])
        return self._limb

    def mesh_normal(self) -> np.ndarray | None:
        """The recipe's base_normal, the mesh's own tangent normal map (baked from a high-poly: bolts,
        vents, embossed letters) that lies under everything the layers add; None without one."""
        if self.base_normal is None:
            return None
        if getattr(self, "_mesh_normal", None) is None:
            path, directx, smooth = self.base_normal
            if not path.is_file():
                raise SystemExit(f"base_normal: no file {path}")
            normal = decode_normal(self._fit(read_float(path, True)))
            if directx:
                normal[..., 1] *= -1.0
            if smooth > 0:  # slopes add up like heights do, normals do not; a thread's sides stand almost upright
                slope = np.clip(normal[..., :2] / np.maximum(normal[..., 2:3], 0.05), -1.0, 1.0)
                slope = np.stack([self.island_blur(slope[..., c], smooth) for c in (0, 1)], axis=2)
                normal = np.concatenate([slope, np.ones_like(slope[..., :1])], axis=2)
                normal /= np.linalg.norm(normal, axis=2, keepdims=True)
            self._mesh_normal = normal.astype(np.float32)
        return self._mesh_normal

    # ------------------------------------------------------------ cache
    def cached(self, kind: str, params, reads: tuple, make) -> np.ndarray:
        """make(), a 0-1 mask, kept in the work folder under a name made of everything it depends
        on: its parameters, this map's size and scale, the content of the baked maps it reads and
        the engine's own code. A stored mask is rounded to 16 bits, and so is a fresh one, so a
        second run gives the same picture to the last texel."""
        key = self.key([kind, params, *(self.stamp(name) for name in ("coverage", "island", *reads))])
        path = self.work / f"{kind}_{key}.npy"
        labels = self.labels()
        covered = None if labels is None else labels > 0
        stored = load_cache(path, lambda file: np.load(file))
        if stored is None or stored.size != (covered.sum() if covered is not None else self.size ** 2):
            data = np.clip(make(), 0.0, 1.0)  # an image, or the values of the covered texels alone
            stored = np.rint((data[covered] if covered is not None and data.ndim == 2 else data.ravel()) * 65535.0).astype(np.uint16)
            save_cache(path, lambda file: np.save(file, stored))
        values = stored.astype(np.float32) / np.float32(65535.0)
        if covered is None:
            return values.reshape(self.size, self.size)
        out = np.zeros((self.size, self.size), np.float32)
        out[covered] = values
        return out

    def key(self, parts) -> str:
        parts = [parts, self.size, self.extent, self.physical, round(self.px_factor(), 6), self.antialias, self.ground_m,
                 self.noise_style, self.noise_detail, self.isotropic, code_stamp()]
        return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]

    def stamp(self, name: str) -> str:
        """Hash of a map file's content (not its date: a rebuilt but identical map changes nothing)."""
        return file_stamp(self.map_path(name))

    # ------------------------------------------------------------ scale
    def texel_m(self) -> float:
        """Median 3D distance between neighbouring texels of the same island (meters)."""
        if getattr(self, "_texel", None) is None:
            self._texel = self._measure_texel()
        return self._texel

    def nominal_texel(self) -> float:
        """Texel size on a 2048 map of this mesh, measured on the maps as baked: the same number at
        every output size, so noises counted in texels fall on the same places at 1K, 2K and 4K."""
        if getattr(self, "_nominal", None) is None:
            path = self.maps / "position.png"
            native = Image.open(path).size[0] if path.is_file() else self.size
            if native == self.size:
                texel = self.texel_m()
            else:
                texel = self._measure_texel(read_float(path, True) * np.asarray(self.extent, np.float32), self.labels(native))
            self._nominal = max(texel, 1e-9) * native / 2048.0
        return self._nominal

    def lattice_texel(self) -> float:
        """The same for the grunges, which measure a texel as a mean (vtd_grunge.mean_texel)."""
        if getattr(self, "_lattice", None) is None:
            native = Image.open(self.maps / "position.png").size[0]
            if native == self.size:
                meters, valid = self.meters(), self.position()[1]
            else:
                meters = read_float(self.maps / "position.png", True) * np.asarray(self.extent, np.float32)
                valid = self.labels(native) > 0
            self._lattice = vtd_grunge.mean_texel(meters, valid) * native / 2048.0
        return self._lattice

    def _measure_texel(self, meters=None, labels=None) -> float:
        meters = self.meters() if meters is None else meters
        labels = self.labels() if labels is None else labels
        d = []
        for axis in (0, 1):
            step = np.linalg.norm(np.diff(meters, axis=axis), axis=2)
            a = labels[1:] if axis == 0 else labels[:, 1:]
            b = labels[:-1] if axis == 0 else labels[:, :-1]
            d.append(step[(a == b) & (a > 0)])
        d = np.concatenate(d)
        d = d[d > 0]
        return float(np.median(d)) if d.size else 0.0

    def px_factor(self) -> float:
        """Multiplier for pixel radii: the preview scale, times (physical mode) the ratio of the
        reference texel size to this map's, so a blur covers the same centimeters."""
        if self._px_factor is None:
            factor = self.px_scale
            if self.physical and (self.maps / "position.png").is_file():
                texel = self.nominal_texel()
                if texel > REFERENCE_TEXEL_M:
                    factor *= REFERENCE_TEXEL_M / texel
                    log(f"physical scale: {texel * 1000:.1f} mm per texel (at 2048): pixel radii x {factor:.2f}")
            self._px_factor = factor
        return self._px_factor

    def px(self, value) -> float:
        """A pixel radius from a recipe, converted to this map (see px_factor)."""
        return max(float(value or 0), 0.0) * self.px_factor()

    def px_2k(self, value) -> float:
        """A radius given in px of a 2048 map (breakup, soften, crease), converted to this one."""
        return max(float(value or 0), 0.0) * self.size / 2048.0 * self.px_factor() / self.px_scale

    def noise_scale(self, spec: dict) -> list:
        """Cells across the bounding box for a noise spec: "scale" (cells, converted in
        physical mode) or "size_m" (feature size in meters, per axis or one number)."""
        if spec.get("size_m") is not None:
            size_m = np.broadcast_to(np.asarray(spec["size_m"], np.float64), (3,))
            return [float(v) for v in np.asarray(self.extent) / np.maximum(size_m, 1e-4)]
        scale = np.broadcast_to(np.asarray(spec.get("scale", 4.0), np.float64), (3,))
        if self.isotropic:  # cells across the longest side: a 3:1 object gets round stains, not 3:1 ones
            extent = np.asarray(self.extent, np.float64)
            return [float(v) for v in scale * extent / extent.max() * np.max(self.noise_gain)]
        return [float(v) for v in scale * self.noise_gain]

    def island_blur(self, mask: np.ndarray, pixels: float) -> np.ndarray:
        """Blur that stays inside each UV island.

        A plain UV-space blur mixes in the empty space around an island, so every mask fades (or,
        inverted, rises) towards the border and shows a hard line at the UV seam; and it mixes in
        the neighbour, which sits somewhere else on the mesh (at 48 px it moved a mask by more than
        0.05 on 34 % of the gaming console). Each pass averages only the run of texels of the
        same island."""
        whole, edge = blur_widths(pixels, self.size / 2048.0)
        labels = self.labels()
        if labels is None or (whole < 1 and edge <= 0.0):
            for _ in range(3):
                mask = box_blur(mask, whole, edge)
            return np.array(mask, np.float32)
        if self._runs is None:
            top, bottom = run_bounds(labels.T)
            self._runs = (*run_bounds(labels), np.ascontiguousarray(top.T), np.ascontiguousarray(bottom.T))
        first, last, top, bottom = self._runs
        out = np.ascontiguousarray(mask, np.float32)
        for _ in range(3):
            if vtd_fast.AVAILABLE:
                out = vtd_fast.blur_runs(out, first, last, top, bottom, whole, edge)
            else:
                out = _blur_runs(_blur_runs(out, first, last, whole, edge).T, top.T, bottom.T, whole, edge).T
        return out

    def noise(self, spec: dict) -> np.ndarray:
        """Fractal 3D noise on the position map, 0-1, the same values on both sides of a UV seam.

        The classic look stops after the spec's own octaves: a 10 cm patch then has nothing smaller
        than 25 to 50 texels in it, a cloud. "noise_detail" goes on down to two texels, each octave
        at that share of the one before, as scanned surfaces do (they carry about the same energy at
        every size). "noise_style": "natural" takes gradient noise instead of value noise. Both
        keep the values' distribution, so a mask's levels still cover the same share."""
        style = spec.get("noise_style", self.noise_style)
        keep = float(spec.get("noise_detail", self.noise_detail) or 0.0)
        cells = self.noise_scale(spec)
        octaves, gain, seed = int(spec.get("octaves", 5)), float(spec.get("gain", 0.5)), int(spec.get("seed", 0))
        if style == "natural" or keep > 0:
            make = lambda: self._full_noise(cells, octaves, gain, seed, keep, style)
        else:
            resolved = self.resolvable_octaves(spec, cells)
            octaves = resolved

            def make():
                points = self.points()
                if resolved == 0:
                    return np.full(len(points), 0.5, np.float32)  # finer than a texel: its average
                return fbm3_values(points, cells, resolved, gain, seed)
        return self.cached("noise", [cells, octaves, gain, seed, keep, style], ("position",), make)

    def _full_noise(self, cells: list, octaves: int, gain: float, seed: int, keep: float, style: str) -> np.ndarray:
        points = self.points()
        texel = max(self.texel_m(), 1e-9)
        cell = float(np.min(np.asarray(self.extent) / np.maximum(cells, 1e-6)))  # meters, the finest axis
        amps, amp = [], 1.0
        for k in range(16):
            if cell / 2.0 ** k < 2.0 * texel or (k >= octaves and keep <= 0):
                break
            amps.append(amp)
            amp *= gain if k + 1 < octaves else keep
        if not amps:  # finer than two texels: its average
            return np.full(len(points), 0.5, np.float32)
        own = amps[:octaves]
        field = vtd_grunge.styled(style, vtd_grunge.weighted_fbm, points, cells, own, seed) * np.float32(sum(own))
        if len(amps) > len(own):
            # What the spec's own octaves lack gathers in places: a stain is frayed here and smooth there.
            field = field + vtd_spectrum.finer(points * np.asarray(cells, np.float32), len(own),
                                               np.array(amps[len(own):]) * vtd_grunge.OCTAVE_SD, seed + 977)
        return vtd_grunge.match_distribution(field, vtd_grunge.classic_quantiles(max(1, min(octaves, 8)), gain))

    def resolvable_octaves(self, spec: dict, scale) -> int:
        """Octaves of a noise that the texture can show. When physical scale makes the noise
        finer than about four texels (a 1.6 m prop's micro grain on a 9 m machine at 1K), those
        octaves only add salt-and-pepper aliasing or blobs a texel or two wide that read as
        pixelated paint up close, so they are dropped; with none left the noise is replaced by
        its average. Off for objects at or under the reference size, so
        small props keep their look exactly."""
        octaves = int(spec.get("octaves", 5))
        if not self.physical or (float(np.max(self.noise_gain)) <= 1.0 and spec.get("size_m") is None):
            return octaves
        texel = self.texel_m()
        if texel <= 0.0:
            return octaves
        cells = np.broadcast_to(np.asarray(scale if scale is not None else 4.0, np.float64), (3,))
        finest_cell = float(np.min(np.asarray(self.extent, np.float64) / np.maximum(cells, 1e-6)))
        keep = 0
        while keep < octaves and finest_cell / (2.0 ** keep) >= 4.0 * texel:
            keep += 1
        return keep

    def grunge(self, spec: dict) -> np.ndarray:
        """Procedural grunge from the library (tools/vtd_grunge.py), evaluated in meters."""
        params = {k: v for k, v in spec.items() if k not in POST_KEYS and k not in ("source", "mask", "op", "noise_style")}
        style = spec.get("noise_style", self.noise_style)
        grain = params.get("direction") == "grain" and params.get("name") not in ("weave", "knit", "timber")  # which finds the length of an island itself

        limb = params.get("direction") == "limb"

        def make():
            _, valid = self.position()
            own = dict(params)
            name = own.pop("name")
            if limb:  # drawn on the straight limb, its grain along x
                places, normals, _ = self.limb()
                own.update(direction="grain", grain=np.broadcast_to(np.array([1.0, 0.0, 0.0], np.float32), places.shape))
                data = vtd_grunge.generate(name, places, valid, own, normals=normals, style=style, lattice=self.lattice_texel())
                return np.where(valid, data, 0.0)
            if grain:
                # Per-texel wood grain (vtd_prop.grain_dir_map): boards peel and wear along it.
                path = self.maps / "grain_dir.png"
                if not path.is_file():
                    raise SystemExit(f"direction 'grain' needs {path} (vtd_prop.py build writes it)")
                own["grain"] = self._fit(read_float(path, True)) * 2.0 - 1.0
            data = vtd_grunge.generate(name, self.meters(), valid, own, normals=self.world_normals(), style=style,
                                       lattice=self.lattice_texel(), labels=self.labels() if name in ("weave", "knit", "twist", "timber") else None)
            return np.where(valid, data, 0.0)
        if "name" not in params:
            raise SystemExit(f"a grunge mask needs a \"name\": {', '.join(sorted(vtd_grunge.REGISTRY))}")
        return self.cached("grunge", [params, style], ("position", "world_space_normals") + (("grain_dir",) if grain else ()), make)

    def area(self) -> np.ndarray:
        """The texels on the mesh that the current layer can reach."""
        return self.scope if self.scope is not None else self.position()[1]

    def dissolve(self, spec: dict) -> np.ndarray:
        """Marks whose amount is a share of the surface and whose density follows the form.

        {"source": "dissolve", "share": 0.012, "size_m": 0.012, "drivers": [{"weight": 1.6, "mask": {...}}]}

        A noise with crumbs of every size is cut at the level that leaves `share` of the texels the
        layer can reach (its "only" parts), after every driver has raised or lowered it. Where a driver
        is 1 the marks come `weight` standard deviations easier: from a share of 1 %, weight 1 makes it
        9 % there, 2 makes 37 %, -2 hardly leaves any. Clusters, crumbs around them and clean stretches come
        out of one cut, so an edge thins out by density, not by opacity, and the amount no longer
        depends on the object. The recipe's "wear" level scales the share (light 0.5, heavy 2.6).

        size_m: size of the clumps; keep: strength of each finer octave (0.95 crumbly, 0.6 smooth outlines);
        uneven: how much the marks gather in places (0.5; 0 scatters the crumbs like salt); soft: width of
        the outline (0.15; wider is softer); seed.
        stretch: how many times longer than wide the clumps are along "direction" (the "grain" of the boards,
        maps/grain_dir.png of vtd_prop.py, "limb", or "up", "x", "depth"); size_m is then their length. facet_m: a coat
        breaks into flakes, so half of the field is evened out over cells of this size, and the outline runs along
        their walls, straight for a stretch and with sharp corners.
        shape "colonies": round marks that grow from points and meet (rust on bare steel, mold, lichen), size_m across
        the largest, instead of the noise. uneven is then how much they gather over a hand's width, soft is their
        border in millimeters, and inset_m draws the same marks smaller by that width: the difference is their rim.
        shape "spray": a cloud that thins out into specks (oxide on zinc, grime blown or splashed on, soot, overspray): the
        slow noise alone, keep 0.5, and over it specks of `specks_mm` (0.8) and finer, `specks` (0.5) standard deviations of it,
        with nothing between the two sizes. A wide soft (1 to 2.5) then turns a border into a haze of dots; crumbs
        there draw torn islands."""
        share = float(spec.get("share", 0.01)) * self.share_gain
        valid, scope = self.position()[1], self.area()
        out = np.zeros(valid.shape, np.float32)
        if share <= 0.0 or not scope.any():
            return out
        seed, along = int(spec.get("seed", 0)), (float(spec.get("stretch", 1.0)), spec.get("direction", "grain"))
        shape = one_of(spec, "shape", ("crumbs", "colonies", "spray"))
        round_marks = shape == "colonies"
        if round_marks:
            out, met, spread = self.colonies(float(spec.get("size_m", 0.016)), seed, float(spec.get("uneven", 0.5)))
        elif shape == "spray":
            out = self.crumbs(spec.get("size_m", 0.05), float(spec.get("keep", 0.5)), seed, 0.0, along)
            if (dots := float(spec.get("specks", 0.5))) > 0.0:
                size = max(0.001 * float(spec.get("specks_mm", 0.8)), 2.3 * self.texel_m())  # at 2.0 a flat wall is read at the noise's zeros
                out = (out + dots * self.crumbs(size, 1.0, seed + 7, 0.0)) / math.hypot(1.0, dots)
        else:
            out = self.crumbs(spec.get("size_m", 0.012), float(spec.get("keep", 0.95)), seed, float(spec.get("uneven", 0.5)), along)
        for driver in spec.get("drivers") or []:
            out += float(driver.get("weight", 1.0)) * self.evaluate(
                driver.get("mask") or {k: v for k, v in driver.items() if k != "weight"})
        if spec.get("facet_m"):
            out[valid] = 0.5 * (out[valid] + self.faceted(out[valid], float(spec["facet_m"]), seed + 1, along))
        cut = float(np.quantile(out[scope], 1.0 - min(share, 1.0)))
        half = 0.5 * max(float(spec.get("soft", 0.15)), 1e-3)
        if round_marks:
            half, inset = 0.5 * max(0.001 * float(spec.get("soft", 0.15)), self.texel_m()) / spread, float(spec.get("inset_m", 0.0)) / spread
            if inset:
                out, cut = np.minimum(out - cut, met), inset
        wide = max(16.0, 2.0 * float(np.abs(out[scope]).max()) + 2.0 * half)  # into the 0-1 that levels() works in
        out = np.clip(out / wide + 0.5, 0.0, 1.0)
        return np.where(valid, self.levels(out, False, [(cut - half) / wide + 0.5, (cut + half) / wide + 0.5]), 0.0).astype(np.float32)

    def colonies(self, size: float, seed: int, uneven: float) -> tuple:
        """(depth inside marks that grow from points, distance from the line where two of them met, both in standard
        deviations of the first; what one of those is in meters): vtd_grunge.colonies, the first raised here and
        lowered there by a slow noise, `uneven` standard deviations of it."""
        valid, made = self.position()[1], []

        def make(which):
            if not made:
                points = np.ascontiguousarray(self.meters()[valid], np.float32)
                parts = vtd_fast.run_all([lambda at=at: vtd_grunge.colonies(points[at:at + 262144], size, seed) for at in range(0, len(points), 262144)])
                made.append(np.concatenate(parts, axis=1) if parts else np.zeros((2, 0), np.float32))
            return made[0][which] / (4.0 * size) + 0.5
        out, met = ((self.cached(kind, [size, seed], ("position",), lambda which=which: make(which)) - 0.5) * 4.0 * size
                    for which, kind in enumerate(("colonies", "colonies_met")))
        spread = max(float(out[valid].std()), 1e-9) if valid.any() else 1.0
        out /= spread
        if uneven:
            out += uneven * self.crumbs(8.0 * size, 0.6, seed + 5, 0.0)
        return out, met / spread, spread

    def crumbs(self, size_m, keep: float, seed: int, uneven: float = 0.5, along: tuple = (1.0, "grain")) -> np.ndarray:
        """Noise with every size from size_m down to two texels, each octave at `keep` of the one before,
        with its values in a normal distribution (mean 0, spread 1): any cut has a known share.
        along: (how many times longer the marks are, in which direction)."""
        stretch, direction = along

        def make():
            points = self.points()
            size = np.broadcast_to(np.asarray(size_m, np.float64), (3,)) / stretch
            octaves = 1 + int(np.floor(np.log2(max(float(size.min()) / (2.0 * max(self.texel_m(), 1e-9)), 1.0)) + 1e-6))
            if not len(points):
                return points[:, 0]
            if direction == "limb":
                points = self.limb()[0][self.position()[1]] / np.asarray(size, np.float32) / np.array([stretch, 1.0, 1.0], np.float32)
            else:
                points = points * np.asarray(np.asarray(self.extent) / size, np.float32)
            if stretch != 1.0 and direction != "limb":
                points = vtd_spectrum.squashed(points, stretch, direction, self, np.flatnonzero(self.position()[1].ravel()), True)
            field = vtd_spectrum.finer(points, 0, [max(keep, 0.01) ** k for k in range(octaves)], seed, uneven)
            return vtd_grunge.standard_normal(field) / 16.0 + 0.5
        stored = self.cached("crumbs", [np.asarray(size_m, np.float64).tolist(), keep, seed, uneven, stretch, direction],
                             ("position",) + (("world_space_normals",) if direction == "limb" else ("grain_dir",) * (stretch != 1.0)), make)
        return (stored - 0.5) * 16.0

    def faceted(self, values: np.ndarray, cell: float, seed: int, along: tuple) -> np.ndarray:
        """The mean of the values (one per texel of the mesh) over cells about `cell` meters wide that lie in the
        surface, longer in the direction of `along`. A cell ends at an edge of the object."""
        normals, valid = self.world_normals(), self.position()[1]
        if normals is None:
            raise SystemExit(f"\"facet_m\" needs {self.maps / 'world_space_normals.png'}")
        normals, pulls = normals[valid], ()
        if along[0] != 1.0:
            pulls = (vtd_spectrum.directions(along[1], self, np.flatnonzero(valid.ravel()), True),)
        site = vtd_grunge.surface_cells(self.meters()[valid], normals, cell, seed, pulls=pulls, stretch=2.0)["site_id"].astype(np.int64)
        side = np.abs(normals).argmax(1)
        side = side * 2 + (np.take_along_axis(normals, side[:, None], 1)[:, 0] > 0)
        _, group = np.unique(site * 8 + side, return_inverse=True)
        return (np.bincount(group, values) / np.bincount(group))[group].astype(np.float32)

    def random(self, spec: dict) -> np.ndarray:
        """{"source": "random", "per": "face" | "island" | "board" | "panel" | "part", "seed": 0}: one value for each, 0-1.

        The faces of a real box never have quite the same shade: give a layer's "detail" this source
        with a small "color", "roughness" or "drift". per "face" goes by the direction a place
        faces, so nothing changes at a UV seam; "part" by material region, or by the ids of another map
        with "map": "part_id". The values are spread evenly, in random order."""
        per, seed = one_of(spec, "per", ("face", "island", "board", "panel", "part")), int(spec.get("seed", 0))
        if per == "face" and "map" not in spec:
            def make():
                normals, valid = self.world_normals(), self.position()[1]
                if normals is None:
                    raise SystemExit(f"\"random\" per face needs {self.maps / 'world_space_normals.png'}")
                out = np.zeros(valid.shape, np.float32)
                parts = self.regions.ids[valid] if self.regions is not None else None
                out[valid] = vtd_form.face_tone(normals[valid], parts, seed)
                return out
            return self.cached("random", [per, seed], ("world_space_normals", "material_id", "position"), make)
        if "map" in spec:
            ids = np.rint(self.picked(spec["map"]) * 65535.0).astype(np.int64)
        elif per == "part" and self.regions is not None:
            ids = self.regions.ids
        elif per == "board" and self.labels() is not None and self.world_normals() is not None:
            valid = self.labels() > 0
            ids = vtd_form.boards(self.labels(), self.meters()[valid].astype(np.float64), self.world_normals()[valid], self.texel_m())
        elif per == "panel" and self.labels() is not None and self.world_normals() is not None and (self.maps / "curvature.png").is_file():
            ids = self.panels(float(spec.get("groove", 0.46)), float(spec.get("gap_m", 0.003)))
        else:
            ids = self.labels() if per in ("island", "board", "panel") else None
        if ids is None:
            return np.full((self.size, self.size), 0.5, np.float32)
        known, inverse = np.unique(ids, return_inverse=True)
        order = np.random.default_rng(seed + 17).permutation(len(known))
        return ((order + 0.5) / len(known)).astype(np.float32)[inverse].reshape(ids.shape)

    def panels(self, groove: float, gap: float) -> np.ndarray:
        """The number of the panel every texel belongs to: what the grooves of the mesh (curvature.png under `groove`) part."""
        def make():
            valid = self.labels() > 0
            deep = (self.baked("curvature", "r") < groove) & valid
            return (1.0 / 65535.0) * vtd_form.panels(self.labels(), deep, self.meters()[valid].astype(np.float64), self.world_normals()[valid], self.texel_m(), gap)
        return np.rint(self.cached("panels", [groove, gap], ("curvature", "world_space_normals", "position"), make) * 65535.0).astype(np.int64)

    def along_limb(self, spec: dict) -> np.ndarray:
        """{"source": "limb", "output": "along" | "end"}."""
        output, valid = one_of(spec, "output", ("along", "end")), self.position()[1]
        places, normals, _ = self.limb()
        out = np.zeros(valid.shape, np.float32)
        if valid.any():
            along = places[..., 0][valid]
            out[valid] = np.abs(normals[..., 0][valid]) if output == "end" else (along - along.min()) / max(float(np.ptp(along)), 1e-9)
        return out

    def near(self, spec: dict) -> np.ndarray:
        """{"source": "near", "of": mask spec, "reach_m": 0.02}: how near a place lies to what "of" covers."""
        if "of" not in spec:
            raise SystemExit('"near" needs "of": the mask of what it is near to')
        valid, normals = self.position()[1], self.world_normals()
        if self.regions is None and isinstance(spec["of"], dict) and spec["of"].get("source") == "material":
            return np.zeros(valid.shape, np.float32)  # one material alone: there is nothing it could be near to
        source = (self.evaluate(spec["of"]) > 0.5) & valid
        out = np.zeros(valid.shape, np.float32)
        reach = float(spec.get("reach_m", 0.02))
        if source.any() and reach > 0:
            meters = self.meters()
            out[valid] = vtd_form.nearness(meters[valid], None if normals is None else normals[valid], meters[source], reach, self.texel_m())
        return out

    def sky(self, spec: dict) -> np.ndarray:
        """{"source": "sky", "spread": 35}: how much of the open sky within `spread` degrees of straight
        up reaches a place: rain, sun and settling dust stop under an overhang, whatever the normal says."""
        spread = float(spec.get("spread", 35.0))
        if spread == 35.0:
            return self.baked("sky")

        def make():
            bake = vtd_form.Bake(self.maps)
            return self._fit(bake.image(vtd_form.sky(bake, spread)))
        return self.cached("sky", [spread], ("position", "world_space_normals"), make)

    def line(self, spec: dict) -> np.ndarray:
        """{"source": "line", "points": [[x, up, depth], ...], "width_m": 0.01}: 1 within half the width of the line
        through the points, measured in space, so it crosses UV seams. The other keys are in the module's docstring."""
        points = np.asarray(spec.get("points", []), np.float32).reshape(-1, 3) * np.asarray(self.extent, np.float32)
        if not len(points):
            raise SystemExit('"line" needs "points": [[x, up, depth], ...], each 0-1 of the bounding box')
        half = 0.5 * np.broadcast_to(np.asarray(spec.get("width_m", 0.01), np.float32), (len(points),))
        valid = self.position()[1]
        short = vtd_form.along_line(self.meters()[valid], points, half)[0]
        if spec.get("ragged"):
            wide = float(2.0 * half.mean())
            short += float(spec["ragged"]) * 0.25 * wide * self.crumbs(wide, 0.65, int(spec.get("seed", 0)), 0.0)[valid]
        out = np.zeros(valid.shape, np.float32)
        out[valid] = np.clip(0.5 - short / max(float(spec.get("soft_m", 0.0)), 1.5 * self.texel_m(), 1e-6), 0.0, 1.0)
        return out

    def stripes(self, spec: dict) -> np.ndarray:
        """{"source": "stripes", "along": "x", "edges": [0.25, 0.5, 0.75]} or {"every_m": 0.4}: painted blocks, straight in space, with
        the unsteady border of a brush. The other keys are in the module's docstring."""
        along, output = spec.get("along", "x"), one_of(spec, "output", ("fill", "border"))
        axes = ("x", "up", "depth")
        if isinstance(along, str) and along not in axes:
            raise SystemExit(f'"stripes" run "along" x, up, depth or a direction [x, up, depth], not {along!r}')
        way = np.asarray(np.eye(3)[axes.index(along)] if isinstance(along, str) else along, np.float32).reshape(3)
        way = way / max(float(np.linalg.norm(way)), 1e-9)
        valid, out = self.position()[1], np.zeros(self.position()[1].shape, np.float32)
        if not valid.any():
            return out
        reach = np.asarray(self.extent, np.float32) * way
        low, length = float(np.minimum(reach, 0).sum()), float(np.abs(reach).sum())
        place = self.meters()[valid] @ way - low
        wander, seed = float(spec.get("wander_mm", 4.0)) / 1000.0, int(spec.get("seed", 0))
        if wander > 0:
            for size, octaves, share in ((0.22, 2, 2.6), (0.03, 4, 0.5)):
                bend = self.noise({"size_m": size, "octaves": octaves, "gain": 0.5, "noise_style": "natural", "noise_detail": 0, "seed": seed + octaves})
                place = place + (bend[valid] - 0.5) * 2.0 * share * wander
        if spec.get("edges"):
            edges = np.sort(np.asarray(spec["edges"], np.float32)) * length
        elif spec.get("every_m"):
            every, share = float(spec["every_m"]), float(spec.get("share", 0.5))
            first = float(spec.get("start_m", 0.0)) % (2.0 * every)
            pairs = first + 2.0 * every * np.arange(-1, int(length / (2.0 * every)) + 2)
            edges = np.sort(np.concatenate([pairs, pairs + 2.0 * every * share]))
        else:
            raise SystemExit('"stripes" need "edges": [0-1 along them, ...] or "every_m": the width of one')
        side = np.searchsorted(edges, place)
        short = np.minimum(np.abs(place - edges[np.clip(side - 1, 0, len(edges) - 1)]), np.abs(edges[np.clip(side, 0, len(edges) - 1)] - place))
        soft = max(float(spec.get("soft_mm", 1.0)) / 1000.0, 1.5 * self.texel_m())
        if output == "border":
            out[valid] = np.clip(0.5 + (0.0005 * float(spec.get("width_mm", 10.0)) - short) / soft, 0.0, 1.0)
        else:
            out[valid] = np.clip(0.5 + np.where(side % 2 == 1, short, -short) / soft, 0.0, 1.0)
        return out

    def wound(self, spec: dict) -> np.ndarray:
        """{"source": "wound", "lines": [[[x, up, depth], ...], ...], "every_m": 0.008}: the turns of a strip that is wound
        round a rim or a handle. The other keys are in the module's docstring."""
        lines = spec.get("lines") or ([spec["points"]] if spec.get("points") else [])
        output = one_of(spec, "output", ("turns", "relief", "tone", "streaks"))
        if not lines:
            raise SystemExit('"wound" needs "lines": [[[x, up, depth], ...], ...], each 0-1 of the bounding box')
        valid = self.position()[1]
        places, seed = self.meters()[valid], int(spec.get("seed", 0))
        best, value = np.full(len(places), np.inf, np.float32), np.zeros(len(places), np.float32)
        every = max(float(spec.get("every_m", 0.008)), 5.0 * self.texel_m())
        for number, line in enumerate(lines):
            points = np.asarray(line, np.float32).reshape(-1, 3) * np.asarray(self.extent, np.float32)
            half = np.full(len(points), 0.5 * float(spec.get("width_m", 0.02)), np.float32)
            short, across, own, run = vtd_form.wound(places, points, half, every, float(spec.get("cover", 0.35)), float(spec.get("lean", 1)),
                                                     float(spec.get("uneven", 0.4)), seed + 17 * number, bool(spec.get("flat", False)))
            if output == "turns":
                soft = np.clip(1.5 * self.texel_m() / (0.5 * every * max(float(spec.get("cover", 0.35)), 0.02)), 0.05, 1.5)
                new = np.clip(0.5 + (1.0 - across) / soft, 0.0, 1.0)
            elif output == "relief":  # a small round cord on the rim, and the rim itself a little lower beside it
                new = np.sqrt(np.clip(1.0 - np.minimum(across, 1.0) ** 2, 0.0, 1.0))
            elif output == "tone":
                new = own
            else:  # along the turns on a turn, along the rim between them
                fine = np.where(across < 1.0, 5.0 * across, 0.0)
                q = np.stack([fine, np.where(across < 1.0, 97.0 * own, run / (4.0 * every)), np.where(across < 1.0, 0.0, 1.0) * short / (0.12 * every)], -1)
                new = vtd_grunge.noise3(q.astype(np.float32), seed + 5)
            nearer = short < best
            best[nearer], value[nearer] = short[nearer], new[nearer]
        out = np.zeros(valid.shape, np.float32)
        out[valid] = value
        return out

    def molded(self, spec: dict) -> np.ndarray:
        """{"source": "molded", "pattern": "road"}: what a mold repeats around an axis. The other keys are in the module's docstring."""
        output, drawn = one_of(spec, "output", ("grooves", "relief", "ribs")), vtd_molded.strokes(spec.get("pattern"))
        valid, normals = self.position()[1], self.world_normals()
        flat = 0.5 if output == "relief" else 0.0
        if not drawn:
            return np.full(valid.shape, flat, np.float32)
        if normals is None:
            raise SystemExit('"molded" needs world_space_normals.png in the maps folder')

        def make():
            center, axis = vtd_molded.frame(self.extent, spec.get("axis", "short"), spec.get("center", (0.5, 0.5, 0.5)))
            where = vtd_molded.unroll(self.meters()[valid], normals[valid], center, axis, spec.get("tread_m"), spec.get("side_m"))
            grooves, ribs = vtd_molded.carve(where, drawn, 0.001 * float(spec.get("wall_mm", 1.5)), self.texel_m())
            out = np.full(valid.shape, flat, np.float32)
            out[valid] = {"grooves": grooves, "ribs": ribs, "relief": 0.5 - 0.5 * grooves + 0.5 * ribs * (grooves < 0.5)}[output]
            return out
        keys = [spec.get(k) for k in ("axis", "center", "tread_m", "side_m", "wall_mm")]
        return self.cached("molded", [output, vtd_molded.strokes_key(drawn), keys], ("position", "world_space_normals"), make)

    def frieze(self, spec: dict) -> np.ndarray:
        """{"source": "frieze", "of": {"pattern": "leaf_bead", ...}}: ornament along a molding; nothing where "of" is none."""
        output, drawn = one_of(spec, "output", ("relief", "tops", "foot")), vtd_frieze.read(spec.get("of"))
        valid, normals = self.position()[1], self.world_normals()
        if drawn is None:
            return np.zeros(valid.shape, np.float32)
        if normals is None:
            raise SystemExit('"frieze" needs world_space_normals.png in the maps folder')

        def make():
            height, foot = vtd_frieze.carve(self.meters()[valid], normals[valid], self.extent, drawn)
            out = np.zeros(valid.shape, np.float32)
            out[valid] = {"relief": height, "tops": vtd_grunge.smoothstep(0.55, 0.9, height), "foot": foot}[output]
            return out
        return self.cached("frieze", [output, drawn], ("position", "world_space_normals"), make)

    def calm(self, spec: dict | None = None) -> np.ndarray:
        """{"source": "rest"}: 1 in the rest zones of the recipe (its rest layer's keys, or this spec's own)."""
        own = {k: v for k, v in (spec or {}).items() if k in REST_AREA_KEYS}
        options = {**(self.rest or {}), **own}
        key = json.dumps({k: options[k] for k in REST_AREA_KEYS if k in options}, sort_keys=True)
        if getattr(self, "_calm", (None,))[0] != key:
            self._calm = (key, rest_mask(options, self))
        return self._calm[1].copy()

    def thin(self, mask: np.ndarray) -> np.ndarray:
        """Fewer marks in the rest zones: the weak ones go, the strong ones shrink, none is blurred."""
        amount = float((self.rest or {}).get("thin", 0.0))
        if amount <= 0.0 or float(mask.max(initial=0.0)) <= 0.0:
            return mask
        level = min(amount, 0.95) * self.calm()
        return (np.maximum(mask - level, 0.0) / (1.0 - level)).astype(np.float32)

    def runs(self, spec: dict) -> np.ndarray:
        """Drops that follow gravity over the surface from the places of "from" (tools/vtd_runs.py)."""
        if "from" not in spec:
            raise SystemExit("a \"runs\" mask needs \"from\": the mask of the places the drops start at")
        start, valid = self.evaluate(spec["from"]), self.position()[1]
        options = {k: spec[k] for k in vtd_runs.KEYS if k in spec and k != "from"}

        def make():
            normals = self.world_normals()
            if normals is None:
                raise SystemExit(f"\"runs\" needs {self.maps / 'world_space_normals.png'} (bake_mesh_maps.py output)")
            out = np.zeros(valid.shape, np.float32)
            out[valid] = vtd_runs.draw(self.meters()[valid], normals[valid], start[valid], max(self.texel_m(), 1e-9), options)
            return out
        source = hashlib.sha1(to_8bit(start).tobytes()).hexdigest()
        return self.cached("runs", [options, source], ("position", "world_space_normals"), make)

    def streaks(self, spec: dict) -> np.ndarray:
        # Erode the emitters: texels on island borders mix neighbouring parts' values and
        # would create emitters where there are none.
        emit = (self.evaluate(spec["from"]) > 0.95).astype(np.float32)
        erode = self.px(spec.get("erode", 2))
        if erode:
            emit = 1.0 - np.clip(np.maximum(1.0 - emit, self.island_blur(1.0 - emit, erode) * 2.5), 0.0, 1.0)
        emit = (emit > 0.5) & self.position()[1]
        # The emitters themselves are part of the cache's name: they may come from another layer.
        params = [{k: spec.get(k) for k in ("length", "width", "depth", "falloff", "grid")},
                  hashlib.sha1(np.packbits(emit).tobytes()).hexdigest()]
        return self.cached("streaks", params, ("position",), lambda: self._streaks(spec, emit))

    def _streaks(self, spec: dict, emit: np.ndarray) -> np.ndarray:
        _, valid = self.position()
        meters = self.meters()
        # Above 2048 px the run-off is computed on every n-th texel and scaled up: it is a
        # soft mask, and the per-emitter search grows with the texel count.
        step = max(1, int(np.ceil(self.size / 2048)))
        emit, valid, meters = emit[::step, ::step], valid[::step, ::step], meters[::step, ::step]
        side = valid.shape[0]
        grid = float(spec.get("grid", 0.006))
        points = np.unique(np.round(meters[emit] / grid), axis=0) * grid
        length = float(spec.get("length", 0.12))
        width = float(spec.get("width", 0.006))
        depth = float(spec.get("depth", 0.01))
        falloff = float(spec.get("falloff", 1.5))
        flat = np.flatnonzero(valid.ravel())
        coords = meters.reshape(-1, 3)[flat]
        out = np.zeros(side * side, np.float32)
        # The texels in upright shafts as wide as a streak reaches: an emitter only looks into its own and the eight round it.
        # Those of a whole slab across the object took six minutes for the 46000 nails and bracket edges of a crate.
        reach = max(6.0 * width, depth)
        low = coords.min(0) - reach if len(coords) else np.zeros(3)
        deep = int((np.ptp(coords[:, 2]) if len(coords) else 0) / reach) + 4
        shaft = lambda p: ((p[:, 0] - low[0]) / reach).astype(np.int64) * deep + ((p[:, 2] - low[2]) / reach).astype(np.int64)  # noqa: E731
        keys = shaft(coords)
        order = np.argsort(keys, kind="stable")
        flat, coords, keys = flat[order], coords[order], keys[order]
        homes = shaft(points)
        for home in np.unique(homes):
            near = np.concatenate([np.arange(*np.searchsorted(keys, [home + row * deep - 1, home + row * deep + 2])) for row in (-1, 0, 1)])
            spots, texels = coords[near], flat[near]
            for point in points[homes == home]:
                down = point[1] - spots[:, 1]
                # Horizontal distance in both x and z: with x alone, a face that faces +-x has
                # one x everywhere and the run-off fills it as a wide block with a straight top.
                across = np.hypot(spots[:, 0] - point[0], spots[:, 2] - point[2])
                hit = np.flatnonzero((across < reach) & (down > -width) & (down < length))
                if not len(hit):
                    continue
                along = np.clip(down[hit] / length, 0.0, 1.0)
                value = np.exp(-(across[hit] / (width * (1.0 + along))) ** 2) * (1.0 - along) ** falloff
                out[texels[hit]] = np.maximum(out[texels[hit]], value.astype(np.float32))  # each texel once
        log(f"streaks: {len(points)} emitter points")
        out = out.reshape(side, side)
        if step > 1:
            out = np.repeat(np.repeat(out, step, axis=0), step, axis=1)[:self.size, :self.size]
            out = resize(out, self.size) if out.shape[0] != self.size else out
            # A coarse texel on a UV island border also covers texels of the neighbouring
            # island, which sits somewhere else on the mesh: keep a value only where the
            # coarse texel lies at the same 3D spot, or blocks with straight edges appear.
            full = self.meters()
            coarse = np.repeat(np.repeat(full[::step, ::step], step, axis=0), step, axis=1)[:self.size, :self.size]
            out *= np.linalg.norm(full - coarse, axis=2) < max(2.0 * width, 0.005)
        return out

    def breakup(self, mask: np.ndarray, options) -> np.ndarray:
        """Real wear and dirt do not stop at a line that follows the edge: they spread into the
        surface in some places and retreat in others, with a jagged border. Spread the mask
        into a gradient around itself, then shift it with large plus fine 3D noise before the
        levels, so the threshold (not a multiply on top) breaks the shape. The noise acts only
        near the mask ("reach"), so no specks appear far from it."""
        options = options if isinstance(options, dict) else {}
        amount = float(options.get("amount", 0.35))
        spread = self.px_2k(options.get("spread", 8))
        scale = float(options.get("scale", 20))
        seed = int(options.get("seed", 0))
        mask = np.clip(mask, 0.0, 1.0)
        if spread:
            mask = np.maximum(mask, np.clip(self.island_blur(mask, spread) * 1.6, 0.0, 1.0))
        reach = np.clip(self.island_blur(mask, max(spread, 1.0) * 2) * 3.0, 0.0, 1.0)
        big = self.noise({"scale": scale, "octaves": 4, "gain": 0.5, "seed": seed + 101})
        fine = self.noise({"scale": scale * 6, "octaves": 3, "gain": 0.55, "seed": seed + 102})
        shift = (big - 0.5) + (fine - 0.5) * float(options.get("detail", 0.6))
        shift = np.clip(shift / (shift.std() * 1.5 + 1e-6), -1.0, 1.0)
        return np.clip(mask + shift * amount * reach, 0.0, 1.0)

    def soften(self, mask: np.ndarray, options) -> np.ndarray:
        """Vini (round 1 of the Poly Haven training): dirt masks were too hard, but softer must
        not mean blurred, and a blur needs its detail brought back. Measured on the Poly Haven
        rubber boots, mud fades out over ~35 texels of a 2K map with clumps and grain inside
        the fade, where the VTD mask stopped within 4 texels.

        The mask is blurred around its edge (the fade is centred on the old outline, so the
        coverage stays about the same), thin features are lifted back to their old strength
        ("keep": a thin crevice line widens instead of fading away), the fade is broken up by
        large and fine 3D noise (clumps and grain, so it never reads as an airbrush), and
        deep inside the mask its own texture returns."""
        options = options if isinstance(options, dict) else {"width": options}
        torn = one_of(options, "style", ("cloudy", "torn")) == "torn"
        width = max(1.0, self.px_2k(options.get("width", TORN_SOFTEN["width"] if torn else 24)))
        detail = float(options.get("detail", 0.6))
        scale = float(options.get("scale", 30))
        keep = float(options.get("keep", 1.0))
        seed = int(options.get("seed", 0))
        mask = np.clip(mask, 0.0, 1.0).astype(np.float32)
        if float(mask.max(initial=0.0)) <= 0:
            return mask
        soft = self.island_blur(mask, width)
        if keep > 0:
            peak_mask, peak_soft = local_max(mask, width), local_max(soft, width)
            gain = peak_mask / np.maximum(peak_soft, 1e-3)
            soft = np.minimum(soft * (1.0 + keep * (gain - 1.0)), peak_mask)
        if torn:
            out = self._tear(soft, width, options)
            inner = np.clip((soft - 0.8) * 5.0, 0.0, 1.0)
            return (out * (1.0 - inner) + np.maximum(mask, out) * inner).astype(np.float32)
        big = self.noise({"scale": scale, "octaves": 3, "gain": 0.5, "seed": seed + 301})
        fine = self.noise({"scale": scale * 6, "octaves": 3, "gain": 0.6, "seed": seed + 302})
        grain = (big - 0.5) * 0.7 + (fine - 0.5)
        grain = np.clip(grain / (grain.std() * 1.5 + 1e-6), -1.0, 1.0)
        # Swing of min(soft, 1 - soft): relative in the faint tail (clumps that fade out), small
        # near the core (no holes inside the dirt), never clipped, so the coverage stays the same.
        out = np.clip(soft + grain * detail * 1.6 * np.minimum(soft, 1.0 - soft), 0.0, 1.0)
        inner = np.clip((soft - 0.75) * 4.0, 0.0, 1.0)
        return (out * (1.0 - inner) + mask * inner).astype(np.float32)

    def _tear(self, soft: np.ndarray, width: float, options: dict) -> np.ndarray:
        """The "torn" fade: the ramp decides how much of the surface is covered, not how strongly.

        A noise with every size from `size` (share of the width) down to two texels is cut by the ramp, so
        the dirt frays into tongues, islands and crumbs, as mud and rust do. "tear" (0-1) is the share of
        that against the smooth ramp under it, "edge" how soft each crumb is."""
        tear, edge = float(options.get("tear", 0.7)), float(options.get("edge", 0.6))
        size_m = float(options.get("size", 1.5)) * width * max(self.texel_m(), 1e-9)
        noise = self.crumbs(size_m, float(options.get("gain", 0.8)), int(options.get("seed", 0)) + 311, float(options.get("uneven", 0.5)))
        noise = vtd_grunge.share_below(noise)  # spread evenly over 0-1, so a ramp of 0.3 leaves 30 % covered
        half = edge * np.minimum(1.0, 4.0 * soft * (1.0 - soft)) + 1e-3
        crumbs = np.clip((soft - noise) / (2.0 * half) + 0.5, 0.0, 1.0)
        crumbs = crumbs * crumbs * (3.0 - 2.0 * crumbs)
        return ((1.0 - tear) * soft + tear * crumbs).astype(np.float32)

    def crease(self, spec: dict) -> np.ndarray:
        """Thin lines along the creases of the relief: the foot of a stamped panel, the
        corner where a groove floor meets its wall, the fold of a bent sheet.

        Vini (jerrycan, 18/12): cavity dirt filled the whole groove channel in broad
        blotches, while on the Poly Haven original the dirt is a thin soft line that traces
        each crease (both feet of a groove, the outline of the stamped square), much
        fainter. A cavity mask from blurred curvature or AO cannot draw that: the groove
        floor is as "concave" as the crease once blurred. This source finds the crease
        lines themselves:
          1. high-pass of the curvature map inside each UV island ("scale" px): the crease
             is much darker (concave) or brighter (convex) than its surroundings;
          2. line test: along the best of 16 directions both halves of a "length" px segment
             must carry the response (min of the two halves), minus the mean over all
             directions, so a crease line survives while dents, rust pits and paint
             texture (short, every direction) do not;
          3. textured areas are damped by how much they answer in every direction ("texture", 2.0);
          4. the line is widened to "width" px with a soft falloff that keeps its peak.
        Keys: "from" (map name, default curvature), "side" step (default: a ridge or foot
        line with a concave foot beside it, where dirt gathers) | concave | convex | both,
        "scale" (16), "length" (64), "texture" (2.0), "pre_blur" (3), "width" (6),
        "threshold" [low, high] in curvature units (default [0.016, 0.034]).
        Radii are px of a 2048 map (scaled like every other radius)."""
        params = {key: spec.get(key) for key in ("from", "side", "scale", "length", "texture",
                                                 "pre_blur", "width", "threshold")}
        source = params["from"] or "curvature"
        return self.cached("crease", params, (source,), lambda: self._crease(params, self.baked(source)))

    def _crease(self, params: dict, curvature: np.ndarray) -> np.ndarray:
        scale = lambda value: max(1, int(round(self.px_2k(value))))
        labels = self.labels()
        valid = np.ones(curvature.shape, bool) if labels is None else labels > 0
        radius = scale(params["scale"] or 16)
        pre_blur = params["pre_blur"] if params["pre_blur"] is not None else 3
        smooth = self.island_blur(curvature, scale(pre_blur)) if pre_blur > 0 else curvature
        local = self.island_blur(curvature, radius)
        side = params["side"] or "step"
        # Beside a wide rounded edge the flat surface is lower than its surroundings, and beside a wide hollow higher: that is
        # no fold. On a curvature map (0.5 is flat) a place must also turn that way itself.
        flat = 0.5 if (params["from"] or "curvature").startswith("curvature") else local
        inward = np.clip(np.minimum(local, flat) - smooth, 0.0, None) * valid
        outward = np.clip(smooth - np.maximum(local, flat), 0.0, None) * valid
        if side not in ("step", "concave", "convex", "both"):
            raise SystemExit(f"crease side {side!r}: use step, concave, convex or both")
        response = (inward if side == "concave" else outward if side == "convex" else inward + outward).astype(np.float32)
        half = max(2, scale(params["length"] or 64) // 2)
        # 16 directions (every ~11 degrees) and a response widened by one texel, so a line at
        # any angle (the diagonal arms of a stamped X) stays inside one of the test segments.
        directions = ((1, 0), (0, 1), (1, 1), (1, -1), (2, 1), (1, 2), (2, -1), (1, -2),
                      (3, 1), (1, 3), (3, -1), (1, -3), (3, 2), (2, 3), (3, -2), (2, -3))
        tolerant = np.ascontiguousarray(four_neighbour_max(response))

        def along(direction):
            dy, dx = direction
            steps = max(1, half // max(abs(dy), abs(dx)))
            return (np.minimum(line_sums(tolerant, dy, dx, steps), line_sums(tolerant, -dy, -dx, steps)) / steps).astype(np.float32)
        best, spread = np.zeros_like(response), np.zeros_like(response)
        for start in range(0, len(directions), 4):  # four at a time: sixteen full maps at once is 256 MB at 2048
            for one in vtd_fast.run_all([lambda d=d: along(d) for d in directions[start:start + 4]]):
                best = np.maximum(best, one)
                spread += one / len(directions)
        line = np.clip(best - spread, 0.0, None)
        texture = float(params["texture"] if params["texture"] is not None else 2.0)
        if texture:
            # Grain and dents answer in every direction, so their mean over the directions is
            # as high as their response; a lone crease answers in a few directions only. The
            # local density of that mean damps textured areas without dimming the crease.
            line = np.clip(line - texture * self.island_blur(spread, max(2, radius * 3 // 2)), 0.0, None)
        low, high = params["threshold"] or (0.016, 0.034)
        line = (np.clip((line - float(low)) / max(float(high) - float(low), 1e-5), 0.0, 1.0) * valid).astype(np.float32)
        # Hysteresis: the line test drops the corners of a stamped square (no straight segment
        # runs through them); the plain response closes them, but only next to a found line.
        # Geodesic growth: the found line spreads one texel at a time, only through texels
        # where the plain response is strong, so it follows the crease round the corner and
        # never jumps to the separate dents nearby.
        line = grow_within(line, (np.clip((response - 0.03) / 0.05, 0.0, 1.0) * 0.85).astype(np.float32), half)
        if side == "step":
            # A step (stamped panel, groove wall) bakes as a convex ridge beside a concave foot,
            # and the bake often resolves only one of the two on a given side; the dirt sits on
            # the step between them. A lone convex line (a rounded outer edge, a bevel) has no
            # foot next to it and is where paint wears, not where dirt gathers: drop it.
            foot = np.clip((inward - 0.012) / 0.02, 0.0, 1.0)
            line = line * np.clip(local_max(foot, max(2, radius // 2)) * 1.5, 0.0, 1.0)
        width = scale(params["width"] if params["width"] is not None else 6)
        if width > 1:
            peak = local_max(line, width * 2)
            wide = self.island_blur(line, width)
            line = np.minimum(wide * peak / np.maximum(local_max(wide, width * 2), 1e-3), peak) * valid
        return line.astype(np.float32)

    def stack_channel(self, name: str) -> np.ndarray:
        stack = getattr(self, "stack", None)
        if stack is None:
            raise SystemExit(f"mask source 'stack:{name}' only works inside a layer stack")
        if name == "luminance":
            color = stack["basecolor"]
            return np.clip(color @ np.asarray([0.2126, 0.7152, 0.0722], np.float32), 0.0, 1.0).astype(np.float32)
        if name not in ("height", "roughness", "metallic"):
            raise SystemExit(f"mask source 'stack:{name}': use height, roughness, metallic or luminance")
        return np.clip(stack[name], 0.0, 1.0).astype(np.float32).copy()

    def height(self, spec: dict) -> np.ndarray:
        """1 at the ground, fading to 0 higher up, in meters above the ground.

        {"source": "height", "range_m": [full, zero]}: 1 up to `full` meters, 0 from `zero`.
        {"source": "height", "full": 0.45, "zero": 1.0, "max_m": 1.0}: the same as fractions
        of the object's height, with `zero` capped at max_m meters (so a 3 m machine gets a
        splash band of at most a meter, while small props keep the fraction).
        The ground sits at the bottom of the bounding box unless the recipe sets "ground_m"
        (meters above the box bottom). The band is bent by 3D noise like map:position."""
        position, valid = self.position()
        g = position[..., 1]
        per = spec.get("per")
        if per in ("part", "island"):
            return self.part_height(spec, g, valid, per)
        wobble = spec.get("wobble", 0.03)
        if wobble:
            bend = (self.noise({"scale": 5, "octaves": 4, "gain": 0.55, "seed": 92}) - 0.5) * 2.0
            g = g + bend * float(wobble) / float(self.noise_gain[1])
        top = self.extent[1]
        h = g * top - self.ground_m
        if spec.get("range_m") is not None:
            full, zero = (float(v) for v in spec["range_m"])
        else:
            full, zero = float(spec.get("full", 0.45)) * top, float(spec.get("zero", 1.0)) * top
            if spec.get("max_m") is not None and zero > float(spec["max_m"]):
                ratio = float(spec["max_m"]) / zero
                full, zero = full * ratio, zero * ratio
        return np.clip((zero - h) / max(zero - full, 1e-5), 0.0, 1.0).astype(np.float32)

    def part_height(self, spec: dict, g: np.ndarray, valid: np.ndarray, per: str) -> np.ndarray:
        """{"source": "height", "per": "part" | "island", "full": 0.2, "zero": 0.9}: the height
        band measured inside each part (material region) or UV island instead of the whole
        object: 1 up to `full` of the part's own height, 0 from `zero`, bent by the same 3D
        noise. Wear that comes from above (seepage stains running down a pot's body from its
        rim and handles, Poly Haven ceramic_pot: body L* 62 and calm low, 46 and stained high)
        is placed per part; the object's height put the whole neck and lid in the stained top
        band. Without regions or islands it falls back to the object's height."""
        labels = self.regions.ids if per == "part" and self.regions is not None and self.regions.available else self.island_ids()
        if labels is None:
            return self.height({k: v for k, v in spec.items() if k != "per"})
        wobble = spec.get("wobble", 0.03)
        full, zero = float(spec.get("full", 0.45)), float(spec.get("zero", 1.0))
        # The 1 and 99 % heights of every part from one sort: a pass over the map per part took
        # minutes on an object with thousands of islands.
        ids, heights = labels[valid], g[valid]
        order = np.lexsort((heights, ids))
        starts = np.flatnonzero(np.diff(ids[order], prepend=np.min(ids, initial=0) - 1))
        counts = np.diff(starts, append=len(order))
        ranked = heights[order]

        def percentile(q):
            at = starts + q * (counts - 1)
            low = np.floor(at).astype(np.int64)
            return ranked[low] + (ranked[np.minimum(low + 1, starts + counts - 1)] - ranked[low]) * (at - low)
        low, high = percentile(0.01), percentile(0.99)
        part = np.empty(len(order), np.int64)
        part[order] = np.repeat(np.arange(len(starts)), counts)
        span = np.maximum(high - low, 1e-5)
        h = (heights - low[part]) / span[part]
        if wobble:
            bend = (self.noise({"scale": 5, "octaves": 4, "gain": 0.55, "seed": 92}) - 0.5) * 2.0
            h = h + bend[valid] * float(wobble) * 0.3 / span[part]
        out = np.zeros(g.shape, np.float32)
        out[valid] = np.clip((zero - h) / max(zero - full, 1e-5), 0.0, 1.0)
        return out

    def levels(self, mask: np.ndarray, invert: bool, levels) -> np.ndarray:
        """remap() with anti-aliasing: where the field changes faster per texel than the levels
        range, the range is widened to about 1.5 texels, so tight levels (hard chips, puddle
        outlines) get a smooth one-texel edge instead of jagged stair steps at 1K-2K."""
        if not levels or not self.antialias:
            return remap(mask, invert, levels)
        low, high = float(levels[0]), float(levels[1])
        falling = high < low  # reversed levels are a falling ramp: flip once more and mirror the range
        if falling:
            low, high = 1.0 - low, 1.0 - high
        half, center, labels = (high - low) / 2.0, (low + high) / 2.0, self.labels()
        if vtd_fast.AVAILABLE:
            return vtd_fast.levels(mask, labels, invert, falling, half, center)
        for _ in range(bool(invert) + falling):
            mask = 1.0 - mask
        gx = np.abs(np.roll(mask, -1, 1) - np.roll(mask, 1, 1)) * 0.5
        gy = np.abs(np.roll(mask, -1, 0) - np.roll(mask, 1, 0)) * 0.5
        if labels is not None:  # no widening across island borders (other parts)
            gx = np.where((labels > 0) & (labels == np.roll(labels, -1, 1)) & (labels == np.roll(labels, 1, 1)), gx, 0.0)
            gy = np.where((labels > 0) & (labels == np.roll(labels, -1, 0)) & (labels == np.roll(labels, 1, 0)), gy, 0.0)
        width = np.maximum(np.minimum(np.maximum(gx, gy), 0.25) * 0.75, max(half, 5e-6))
        return np.clip((mask - center) / (2.0 * width) + 0.5, 0.0, 1.0).astype(np.float32)

    def edge_band(self, mask: np.ndarray, spec: dict) -> np.ndarray:
        """1 between two distances from the outline of a mask (where it passes 0.5), in millimeters, positive inside.
        A UV seam is no outline: only a change between two texels of one island counts."""
        low, high = sorted(float(v) for v in spec["band_mm"])
        texel = 1000.0 / mm_px(self, 1000.0)
        on, labels = mask >= 0.5, self.labels()
        distance = np.zeros(mask.shape, np.float32)
        reach = int(max(abs(low), abs(high)) / texel * 1.5) + 4
        for side, sign in ((on, 1.0), (~on, -1.0)):
            start = np.zeros(mask.shape, bool)  # texels of the other side that touch this one within an island
            for axis, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
                beside = ~side & np.roll(side, step, axis)
                start |= beside if labels is None else beside & (labels > 0) & (labels == np.roll(labels, step, axis))
            away = vtd_morph.distance_transform_edt(~start) if start.any() else np.full(mask.shape, reach)
            distance = np.where(side, sign * (np.minimum(away, reach) - 0.5), distance)
        distance = self.island_blur(distance.astype(np.float32), 0.7) * texel
        rough = float(spec.get("band_rough", 0.4))
        if rough:
            swing = 0.25 * min(high - low, 6.0)  # millimeters; nothing at the outline itself, which stays the mask's
            wander = self.crumbs(0.016 * swing, 0.8, int(spec.get("band_seed", 0)) + 211)
            distance = distance + wander * rough * swing * np.clip(np.abs(distance) / (1.2 * swing), 0.0, 1.0)
        soft = max(float(spec.get("band_soft_mm", 0.0)), texel)
        return (np.clip((distance - low) / soft + 0.5, 0.0, 1.0) * np.clip((high - distance) / soft + 0.5, 0.0, 1.0)).astype(np.float32)

    def evaluate(self, spec) -> np.ndarray:
        if isinstance(spec, str):
            spec = {"source": spec}
        source = spec.get("source", spec.get("mask"))
        if isinstance(source, dict):
            mask = self.evaluate(source)
        elif source == "noise":
            mask = self.noise(spec)
        elif source == "streaks":
            mask = self.streaks(spec)
        elif source == "grunge":
            mask = self.grunge(spec)
        elif source == "preset":
            mask = self.evaluate(load_preset(spec))
        elif source == "height":
            mask = self.height(spec)
        elif source == "crease":
            mask = self.crease(spec)
        elif source == "material":
            if self.regions is None:
                raise SystemExit("material masks need material_id.png (bake_mesh_maps.py)")
            mask = self.regions.select(spec.get("select", {k: spec[k] for k in ("class", "name") if k in spec}))
        elif source == "dissolve":
            mask = self.dissolve(spec)
        elif source == "random":
            mask = self.random(spec)
        elif source == "sky":
            mask = self.sky(spec)
        elif source == "rest":
            mask = self.calm(spec)
        elif source == "line":
            mask = self.line(spec)
        elif source == "wound":
            mask = self.wound(spec)
        elif source == "molded":
            mask = self.molded(spec)
        elif source == "frieze":
            mask = self.frieze(spec)
        elif source == "limb":
            mask = self.along_limb(spec)
        elif source == "near":
            mask = self.near(spec)
        elif source == "stripes":
            mask = self.stripes(spec)
        elif source == "runs":
            mask = self.runs(spec)
        elif source == "decal":
            mask = vtd_decals.project(spec, self)[1]
        elif isinstance(source, str) and source.startswith("layer:"):
            anchors = getattr(self, "anchors", {})
            if source[6:] not in anchors:
                raise SystemExit(f"mask source {source!r}: no layer of that name above this one "
                                 f"(layers so far: {', '.join(anchors) or 'none'})")
            mask = anchors[source[6:]].copy()
        elif isinstance(source, str) and source.startswith("stack:"):
            mask = self.stack_channel(source[6:])
        elif isinstance(source, str) and source.startswith("map:"):
            mask = self.baked(source[4:], spec.get("channel"))
            if source == "map:position" and spec.get("wobble", 0.03):
                # A position band is a flat plane in 3D and cuts a ruler-straight line across
                # tubes and panels. Bending the plane with 3D noise keeps every region mask
                # organic, continuous across UV seams, and never adds mask elsewhere.
                amount = float(spec.get("wobble", 0.03))
                axis = max(0, "rgb".find(spec.get("channel") or "r"))
                amount /= float(self.noise_gain[axis])  # physical mode: the bend keeps its size in meters
                seed = 91 + "rgb".find(spec.get("channel") or "r")
                bend = (self.noise({"scale": 5, "octaves": 4, "gain": 0.55, "seed": seed}) - 0.5) * 2.0
                mask = mask + bend * amount
        elif isinstance(source, str):
            path = (self.base / source).resolve()
            if not path.is_file():
                raise SystemExit(f"mask source {source!r}: not a source this version knows, and there is no file {path}")
            mask = self._fit(load(path, False, spec.get("channel")))
        else:
            raise SystemExit(f"a mask needs a \"source\" (got {json.dumps(spec)[:120]})")
        for op in spec.get("ops") or []:
            mask = combine(mask, self.evaluate(op_spec(op)), op.get("op", "multiply"))
        if spec.get("warp"):
            # Breaks the mask edge with 3D noise added before the levels. A UV-space
            # displacement would sample other islands and cut the mask at every UV seam.
            # Only the soft edge moves (4 m (1 - m) is 0 inside and outside the mask), so
            # warp never creates mask where there was none.
            warp = spec["warp"]
            strength = float(warp.get("amount", 8)) / 40.0
            wobble = self.noise({"scale": warp.get("scale", 6), "octaves": 3, "seed": int(warp.get("seed", 7))})
            edge = 4.0 * np.clip(mask, 0, 1) * (1.0 - np.clip(mask, 0, 1))
            mask = mask + (wobble - 0.5) * 2.0 * strength * edge
        if spec.get("blur"):
            mask = self.island_blur(mask, self.px(spec["blur"]))
        if spec.get("breakup"):
            mask = self.breakup(mask, spec["breakup"])
        mask = self.levels(mask, bool(spec.get("invert")), share_levels(spec))
        if spec.get("gamma"):
            mask = np.power(mask, float(spec["gamma"]))
        if spec.get("grow"):
            mask = np.clip(np.maximum(mask, self.island_blur(mask, self.px(spec["grow"])) * 2.5), 0.0, 1.0)
        if spec.get("edge_falloff"):
            inside = mask
            mask = inside * np.clip((1.0 - self.island_blur(inside, self.px(spec["edge_falloff"]))) * 2.0, 0.0, 1.0)
        if spec.get("border"):
            band = self.island_blur(mask, self.px(spec["border"]))
            mask = np.clip(4.0 * band * (1.0 - band), 0.0, 1.0)
        if spec.get("band_mm"):
            mask = self.edge_band(mask, spec)
        if spec.get("soften"):
            mask = self.soften(mask, spec["soften"])
        return mask.astype(np.float32)


POST_KEYS = ("channel", "ops", "warp", "blur", "breakup", "invert", "levels", "upper", "lower", "gamma", "grow", "edge_falloff", "border", "band_mm", "band_soft_mm", "band_rough", "band_seed", "soften")


def lint_spec(spec, layer_name: str, warp_above: bool = False) -> list:
    """Finds mask mistakes: narrow map:position bands without warp (straight cuts), an inverted
    position with low levels (selects almost everything) and an invert that also flips the ops."""
    found = []
    if not isinstance(spec, dict):
        return found
    warped = warp_above or float((spec.get("warp") or {}).get("amount", 0)) >= 8
    source = spec.get("source", spec.get("mask"))
    levels = spec.get("levels")
    # An explicit "wobble": 0 marks an intended hard cut, such as the boundary between two parts.
    if source == "map:position" and levels and abs(levels[1] - levels[0]) < 0.1 and not warped \
            and "wobble" not in spec:
        found.append(f"{layer_name}: map:position band {levels} has no warp: it will cut a straight line")
    # "grow" runs after "levels", so it refills the gaps "breakup" just opened.
    if spec.get("breakup") and spec.get("grow"):
        found.append(f"{layer_name}: \"grow\" next to \"breakup\" closes the breaks again; "
                     "move grow into a nested source so breakup and levels come last")
    # "invert" runs before "levels": invert + levels [0.04, 0.1] keeps every value above 0.1
    # after the flip (g < 0.9), not the bottom 10 %.
    if source == "map:position" and spec.get("channel") == "g" and spec.get("invert") and levels \
            and max(levels) <= 0.15:
        found.append(f"{layer_name}: map:position \"invert\" runs before \"levels\" {levels}: this keeps "
                     f"{spec.get('channel', 'r')} < {1 - min(levels):.2f}; for the low end use "
                     f"levels [{1 - max(levels):.2f}, {1 - min(levels):.2f}]")
    if spec.get("invert") and spec.get("ops") and not isinstance(source, dict):
        found.append(f"{layer_name}: \"invert\" next to \"ops\" inverts the combined mask, not only "
                     f"{source}; nest the source ({{\"source\": {{..., \"invert\": true}}, \"ops\": [...]}})")
    if isinstance(source, dict):
        found += lint_spec(source, layer_name, warped)
    for op in spec.get("ops") or []:
        found += lint_spec(op, layer_name, warped)
    return found


def op_spec(op: dict) -> dict:
    return {key: value for key, value in op.items() if key != "op"}


def one_of(options: dict, key: str, choices: tuple) -> str:
    """options[key], which must be one of the choices; the first one when it is not set."""
    value = options.get(key) or choices[0]
    if value not in choices:
        raise SystemExit(f"\"{key}\": {value!r}: use {' or '.join(choices)}")
    return value


def share_levels(spec: dict):
    """The levels of a mask: its own, or those that keep the "upper" or "lower" share of a field with one value per piece."""
    for key in ("upper", "lower"):
        if key in spec:
            share = min(max(float(spec[key]), 0.0), 1.0)
            low, high = 1.0 - share * 1.02 + 0.0, 1.0 - share * 1.02 + 0.02
            return [low, high] if key == "upper" else [1.0 - low, 1.0 - high]
    return spec.get("levels")


def substitute(value, params: dict):
    """Replace "$name" strings anywhere in a library JSON value by params[name], and "$a*$b" by their product.
    A parameter that is a mask spec may name other parameters in turn."""
    if isinstance(value, str) and value.startswith("$"):
        names = value[1:].split("*$")
        if all(name in params for name in names):
            if len(names) == 1:
                value = params[names[0]]
                return substitute(value, {k: v for k, v in params.items() if k != names[0]}) if isinstance(value, dict) else value
            return math.prod(float(params[name]) for name in names)
    if isinstance(value, dict):
        return {k: substitute(v, params) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, params) for v in value]
    return value


def library_entry(kind: str, name: str, overrides: dict | None) -> tuple[dict, dict]:
    path = LIBRARY / kind / f"{name}.json"
    if not path.is_file():
        known = sorted(p.stem for p in (LIBRARY / kind).glob("*.json"))
        raise SystemExit(f"Unknown {kind[:-1]} {name!r}; library has: {', '.join(known)}")
    entry = json.loads(path.read_text(encoding="utf-8"))
    params = {key: info["default"] for key, info in entry.get("params", {}).items()}
    unknown = set(overrides or {}) - set(params)
    if unknown:
        raise SystemExit(f"{kind[:-1]} {name!r} has no params {sorted(unknown)}; known: {sorted(params)}")
    params.update(overrides or {})
    return entry, params


def load_preset(spec: dict) -> dict:
    """A mask preset from library/masks/<name>.json, with its params filled in. Keys of the
    calling spec other than source/name/params (levels, invert, ops...) still apply on top."""
    entry, params = library_entry("masks", spec["name"], spec.get("params"))
    return substitute(entry["spec"], params)


def specs(spec):
    """Every mask spec that draws a part of a mask: itself, its source and its ops, with the presets opened. The masks that
    only say where the marks of a "dissolve" come easier ("drivers") or where a run starts ("from") draw nothing."""
    if isinstance(spec, list):
        for one in spec:
            yield from specs(one)
        return
    if isinstance(spec, str):
        spec = {"source": spec}
    if not isinstance(spec, dict):
        return
    yield spec
    if spec.get("source") == "preset":
        yield from specs(load_preset(spec))
    for key in ("source", "mask", "ops"):
        if isinstance(spec.get(key), (dict, list)):
            yield from specs(spec[key])


def combine(mask: np.ndarray, other: np.ndarray, kind: str) -> np.ndarray:
    if kind == "multiply":
        mask = mask * other
    elif kind == "max":
        mask = np.maximum(mask, other)
    elif kind == "min":
        mask = np.minimum(mask, other)
    elif kind == "subtract":
        mask = mask - other
    elif kind == "add":
        mask = mask + other
    elif kind == "screen":
        mask = 1.0 - (1.0 - mask) * (1.0 - other)
    elif kind == "average":
        mask = (mask + other) * 0.5
    else:
        raise SystemExit(f"mask op {kind!r}: use multiply, max, min, subtract, add, screen or average")
    return np.clip(mask, 0.0, 1.0)


def legacy_spec(layer: dict) -> dict:
    mask = layer["mask"]
    if isinstance(mask, dict):
        return mask
    return {"source": mask, "invert": layer.get("mask_invert", False), "levels": layer.get("mask_levels"),
            "blur": layer.get("mask_blur"), "channel": layer.get("mask_channel")}


SOFT_EFFECTS = ("dirt", "dust", "stains")
DIRT_SOFTEN = {"width": 48, "detail": 0.6}
TORN_SOFTEN = {"width": 96, "style": "torn"}
SOFT_CRISP = 0.3  # share of the recipe's crisp left on softened dirt layers


def has_soften(spec) -> bool:
    return any("soften" in one for one in specs(spec))


def preset_soften(spec):
    """The "soften" that the file of a mask's preset asks for on dirt layers, None when it names none: a line of a few texels
    under the usual 48 or 96 px swells into blotches."""
    while isinstance(spec, dict) and isinstance(spec.get("source", spec.get("mask")), dict):
        spec = spec.get("source", spec.get("mask"))
    if not isinstance(spec, dict) or spec.get("source") != "preset":
        return None
    return library_entry("masks", spec["name"], spec.get("params"))[0].get("soften")


def dirt_soften(layer: dict, default) -> dict | None:
    """The soften options for a layer: dirt, dust and stains get a soft, grainy edge unless
    the layer keeps a crisp outline ("edge": "crisp"), sets "soften": false, or its mask
    already softens itself. A layer's own "soften" comes first, then its preset's, then the recipe's."""
    if layer.get("edge") == "crisp" or "mask" not in layer or vtd_regions.layer_effect(layer) not in SOFT_EFFECTS:
        return None
    if has_soften(layer["mask"]):
        return None
    own = layer.get("soften", default)
    if own is False or own is None:
        return None
    if "soften" not in layer:
        own = preset_soften(layer["mask"]) or own
    own = own if isinstance(own, dict) else {}
    options = {**(TORN_SOFTEN if own.get("style") == "torn" else DIRT_SOFTEN), **own}
    return options


def layer_mask(layer: dict, ctx: MaskContext, soften_default=True) -> np.ndarray:
    alpha = np.full((ctx.size, ctx.size), float(layer.get("opacity", 1.0)), np.float32)
    if "mask" not in layer:
        return alpha
    mask = ctx.evaluate(legacy_spec(layer))
    for op in layer.get("mask_ops") or []:
        mask = combine(mask, ctx.evaluate(op_spec(op)), op.get("op", "multiply"))
    options = dirt_soften(layer, soften_default)
    if options:
        mask = ctx.soften(mask, options)
    return alpha * mask


# ---------------------------------------------------------------- layers
def load_texture_set(folder: Path) -> dict:
    found = {}
    for channel in ("basecolor", "roughness", "normal", "height", "ao", "metallic"):
        files = [f for f in sorted(folder.glob(f"{channel}.*")) if f.suffix.lower() in (".png", ".jpg", ".jpeg")]
        if files:
            found[channel] = load(files[0], channel in ("basecolor", "normal"))
    if "basecolor" not in found:
        raise FileNotFoundError(f"{folder}: no basecolor.* image")
    return found


def rotate_vectors(normal: np.ndarray, degrees: int) -> np.ndarray:
    k = (int(degrees) // 90) % 4
    out = normal.copy()
    for _ in range(k):  # texture turned by 90 degrees on the UVs: turn its tangent xy too
        out[..., 0], out[..., 1] = -out[..., 1].copy(), out[..., 0].copy()
    return out


def hash01(values: np.ndarray, salt: float) -> np.ndarray:
    return np.modf(np.sin(values * 12.9898 + salt * 78.233) * 43758.5453)[0] % 1.0


def strip_joints(luminance: np.ndarray, edges: list[int], threshold: float) -> list[list[int]]:
    """Rows of dark end joints inside every plank strip (texture grain along rows)."""
    h = luminance.shape[0]
    joints = []
    for a, b in zip(edges[:-1], edges[1:]):
        inner = luminance[:, [x % luminance.shape[1] for x in range(a + 3, b - 2)]]
        row = inner.mean(axis=1)
        padded = np.r_[row[-15:], row, row[:15]]
        base_line = np.convolve(padded, np.ones(31) / 31, "same")[15:-15]
        dark = base_line - row
        joints.append([i for i in range(h) if dark[i] > threshold and dark[i] == dark[max(0, i - 8):i + 9].max()])
    return joints


def longest_run(joints: list[int], h: int) -> tuple[int, int]:
    """Start row and length of the longest stretch without joints (the texture wraps)."""
    if not joints:
        return 0, h
    cuts = sorted(joints)
    best = (cuts[-1], cuts[0] + h - cuts[-1])
    for a, b in zip(cuts[:-1], cuts[1:]):
        if b - a > best[1]:
            best = (a, b - a)
    return best


def sample_strips(layer: dict, raw: dict, folder: Path, size: int, ctx: MaskContext) -> dict:
    opts = layer["strips"]
    count = int(opts.get("count", 1))
    first = float(opts.get("first", 0.0))
    tex_m = float(opts["texture_meters"])
    uv_m = float(opts["uv_meters"])
    full = load_texture_set(folder)
    tex = int(np.ceil(tex_m * size / uv_m))  # one texel per output pixel
    data = {c: (decode_normal(resize_tileable(full[c], tex, tex)) if c == "normal" else resize_tileable(d, tex, tex))
            for c, d in full.items() if c != "ao"}
    if "normal" in data:
        data["normal"] = to_opengl(data["normal"], data.get("height"), layer["name"])
    color = full["basecolor"]
    if opts.get("grain", "v") == "u":  # planks run along the texture's U: turn it a quarter
        data = {c: (rotate_vectors(np.rot90(d).copy(), 90) if c == "normal" else np.rot90(d).copy())
                for c, d in data.items()}
        color = np.rot90(color).copy()
    luminance = resize(color, 1024).mean(axis=2)
    bounds = [float(e) for e in opts["edges"]] if "edges" in opts else [first + i / count for i in range(count + 1)]
    count = len(bounds) - 1
    edges = [int(round(e * 1024)) for e in bounds]
    if "along_range" in opts:  # usable stretch along the grain (skips posts or borders)
        lo, hi = (float(x) for x in opts["along_range"])
        if opts.get("grain", "v") == "u":
            lo, hi = 1.0 - hi, 1.0 - lo
        runs = [(lo * 1024, (hi - lo) * 1024)] * count
    else:
        joints = strip_joints(luminance, edges, float(opts.get("joint_threshold", 0.03)))
        runs = [longest_run(j, 1024) for j in joints]
    log(f"{layer['name']}: strip runs (rows of 1024) {[r[1] for r in runs]}")

    def ids_of(name):
        values = ctx.picked(name)
        return np.round(values * 65535).astype(np.int64)

    faces = ids_of(opts.get("face_map", "face_id")).ravel()
    parts = ctx.picked(opts.get("part_map", "part_id"))
    _, valid = ctx.position()
    v_img, u = np.meshgrid((np.arange(size) + 0.5) / size, (np.arange(size) + 0.5) / size, indexing="ij")
    u, v_img = u.ravel(), v_img.ravel()
    keys, inverse = np.unique(faces, return_inverse=True)
    weight = valid.ravel().astype(np.float64)
    counts = np.bincount(inverse, weights=weight, minlength=len(keys))
    v_mean = np.bincount(inverse, weights=v_img * weight, minlength=len(keys)) / np.maximum(counts, 1)
    u_min = np.full(len(keys), np.inf)
    np.minimum.at(u_min, inverse[weight > 0], u[weight > 0])
    u_min[~np.isfinite(u_min)] = 0.0
    along_m = (u - u_min[inverse]) * uv_m
    across_m = (v_img - v_mean[inverse]) * uv_m
    pick = hash01(parts.ravel(), 7.0)
    strip = np.minimum((pick * count).astype(np.int64), count - 1)
    centers = np.array([(a + b) / 2 for a, b in zip(bounds[:-1], bounds[1:])])
    run_start = np.array([r[0] / 1024.0 for r in runs])
    run_len = np.array([r[1] / 1024.0 for r in runs])
    board = 0.7 / tex_m  # longest board, in texture units
    slack = np.maximum(run_len - board, 0.0)
    start = run_start[strip] + hash01(parts.ravel(), 8.0) * slack[strip] + 0.01
    tx = centers[strip] + across_m / tex_m  # in widths of the texture
    ty = start + along_m / tex_m
    maps = {}
    for channel, image in data.items():
        sampled = sample_wrap(image, tx * image.shape[1] - 0.5, ty * image.shape[0] - 0.5, cubic=True)
        maps[channel] = sampled.reshape((size, size) + image.shape[2:])
    if "normal" in maps:
        n = maps["normal"]
        n = np.stack([-n[..., 1], -n[..., 0], n[..., 2]], axis=2)  # texture V runs along mesh U
        maps["normal"] = n / (np.linalg.norm(n, axis=2, keepdims=True) + 1e-8)
    if "metallic" not in maps:
        maps["metallic"] = np.zeros((size, size), np.float32)
    return maps


def render_textures(layer: dict, base: Path, work: Path, size: int, ctx: MaskContext) -> dict:
    source = layer["textures"]
    if source.startswith("scan:"):
        folder = vtd_scans.ensure(source[5:], layer.get("scan_res"))
    else:
        folder = (base / source).resolve()
    raw = load_texture_set(folder)
    tex_h, tex_w = raw["basecolor"].shape[:2]
    repeat = layer.get("tile", 1)
    repeat = [float(r) for r in repeat] if isinstance(repeat, (list, tuple)) else [float(repeat)] * 2
    if "normal" in raw:
        raw["normal"] = to_opengl(decode_normal(raw["normal"]), raw.get("height"), layer["name"])
    elif "height" in raw or layer.get("height_from_color"):
        height = raw.get("height")
        if height is None:
            lum = raw["basecolor"].mean(axis=2)
            height = np.clip(0.5 + (lum - soft_blur(lum, max(4, tex_h // 64))) * 2.0, 0, 1)
            raw["height"] = height
        raw["normal"] = normal_from_height(height, float(layer.get("height_normal", 4.0)) * tex_h / 1024.0)
    raw.pop("ao", None)
    # Shrink the scan to one of its texels per output texel, so sampling does not alias; each axis
    # on its own, or "tile": [4, 1] leaves one of them blurred.
    wide, high = (max(8, min(tex, int(round(size / max(r, 1e-3))))) for tex, r in ((tex_w, repeat[0]), (tex_h, repeat[1])))
    raw = {c: (decode_normal(resize_tileable(encode_normal(d), high, wide)) if c == "normal" else resize_tileable(d, high, wide))
           for c, d in raw.items()}
    if layer.get("strips"):
        maps = sample_strips(layer, raw, folder, size, ctx)
        return finish_texture_maps(layer, maps, ctx, size, None)
    # Snap the tile so that one output texel reads exactly one texel of the shrunk scan (the scale
    # moves by less than 2 %). At "tile": 1.8 the lookup drifted between texels and averaged them,
    # which lost half of the scan's finest relief and color. A tileable sheet (maps that know no
    # mesh) keeps a whole number of tiles, or its edges would stop matching.
    sheet = ctx.labels() is None

    def snap(r, target):
        close = abs(r * target / size - 1.0) < 0.02
        return size / target if close and not (sheet and r == int(r)) else r
    repeat = [snap(repeat[0], wide), snap(repeat[1], high)]
    rotate = int(layer.get("uv_rotate", 0))
    offset = None
    ids = None
    if layer.get("part_offset"):
        ids = ctx.picked(layer["part_offset"])
        offset = tuple(np.round(hash01(ids, salt) * 17.0 * target) / target for salt, target in ((1.0, wide), (2.0, high)))
    px, py = uv_grid(size, repeat, rotate, offset)
    detile = layer.get("detile")
    maps = {}
    for channel, data in raw.items():
        if detile:
            options = detile if isinstance(detile, dict) else {}
            maps[channel] = hex_detile(data, repeat, size, seed=int(options.get("seed", 0)),
                                       rotate=bool(options.get("rotate", False)),
                                       cell=float(options.get("cell", 1.0)), vector=channel == "normal",
                                       coords=(px, py))
        else:
            # texel centres sit at whole numbers
            sampled = sample_wrap(data, px * data.shape[1] - 0.5, py * data.shape[0] - 0.5, cubic=True)
            if channel == "normal":
                sampled /= np.linalg.norm(sampled, axis=2, keepdims=True) + 1e-8
            maps[channel] = sampled.astype(np.float32)
        if channel != "normal":
            maps[channel] = np.clip(maps[channel], 0.0, 1.0)
    if "normal" in maps and rotate:
        maps["normal"] = rotate_vectors(maps["normal"], rotate)
    return finish_texture_maps(layer, maps, ctx, size, ids)


def finish_texture_maps(layer: dict, maps: dict, ctx: MaskContext, size: int, ids) -> dict:
    variation = layer.get("part_variation")
    if variation:
        ids = ctx.picked(variation.get("map", "part_id")) if ids is None or variation.get("map") else ids
        shift = lambda salt: hash01(ids, salt) * 2.0 - 1.0
        color = maps["basecolor"]
        color = color * (1.0 + float(variation.get("brightness", 0.0)) * shift(3.0))[..., None]
        gray = color.mean(axis=2, keepdims=True)
        color = gray + (color - gray) * (1.0 + float(variation.get("saturation", 0.0)) * shift(4.0))[..., None]
        maps["basecolor"] = np.clip(color, 0, 1)
        if "roughness" in maps:
            maps["roughness"] = np.clip(maps["roughness"] + float(variation.get("roughness", 0.0)) * shift(5.0), 0, 1)
    if "tint" in layer:
        maps["basecolor"] = np.clip(maps["basecolor"] * np.asarray(layer["tint"], np.float32), 0, 1)
    if "saturation" in layer:
        gray = maps["basecolor"].mean(axis=2, keepdims=True)
        maps["basecolor"] = np.clip(gray + (maps["basecolor"] - gray) * float(layer["saturation"]), 0, 1)
    if "brightness" in layer:
        maps["basecolor"] = np.clip(maps["basecolor"] * float(layer["brightness"]), 0, 1)
    if "metallic" not in maps:
        maps["metallic"] = np.zeros((size, size), np.float32)
    return maps


def fill_color(value) -> np.ndarray:
    """A fill's color: [r, g, b] in sRGB 0-1, or "#rrggbb"."""
    if isinstance(value, str):
        try:
            digits = value.lstrip("#")
            return np.array([int(digits[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0
        except ValueError:
            raise SystemExit(f"color {value!r}: use [r, g, b] (0-1) or \"#rrggbb\"") from None
    color = np.asarray(value, np.float32)
    if color.shape not in ((3,), ()):
        raise SystemExit(f"color {value!r}: use [r, g, b] (0-1) or \"#rrggbb\"")
    return color


def fill_maps(fill: dict, size: int, flat: bool = True) -> dict:
    """The channels a fill names. flat: with a flat normal, which covers the relief below."""
    maps = {}
    for channel in ("basecolor", "roughness", "metallic", "height"):
        if channel in fill:
            value = fill_color(fill[channel]) if channel == "basecolor" else np.float32(fill[channel])
            shape = (size, size, 3) if channel == "basecolor" else (size, size)
            maps[channel] = np.broadcast_to(value, shape).copy()
    if flat:
        maps["normal"] = np.broadcast_to(np.array([0, 0, 1], np.float32), (size, size, 3)).copy()
    return maps


def mm_px(ctx: MaskContext, mm: float) -> float:
    """Pixels on this map for a width in millimeters (from the baked texel size)."""
    texel = ctx.texel_m() if (ctx.maps / "position.png").is_file() else 0.0
    if texel <= 0:
        return ctx.px(mm)  # no position map: treat as px of a 2048 map
    return max(1.0, float(mm) / 1000.0 / texel)


def apply_halo(result: dict, maps: dict, alpha: np.ndarray, keep, halo: dict, ctx: MaskContext,
               name: str) -> None:
    """Soft transition around a hard-edged layer (paint chips), measured on Poly Haven maps.

    Around a chip the paint does not stop at a line: it thins out, so the metal shows through
    a few millimeters past the chip (metallic and color fade out, not cut), and the paint near
    it is darker, greyer and often rougher (old, broken paint film) for 5 to 15 mm. Its edge
    is a small step in the normal map. halo = {
      "fringe_mm": 3, "fringe": 0.35       chip material bleeding out, fading to 0 (thin paint)
      "granular": true                      ...as crumbling grains of metal, not a blurred ring
      "width_mm": 10, "adjust": {...}       paint change near chips (adjust_maps keys)
      "strength": 1, "noise": 0.5, "noise_mm": 8, "seed": n   irregular, not an even ring
      "gain": 6                             how far the blurred chip mask counts as "near"
      "lip_mm": 1, "lip": 0.004             height raised just outside the chip (paint edge)
    }"""
    outside = 1.0 - np.clip(alpha, 0, 1)
    if keep is not None:
        outside = outside * keep
    amount = float(halo.get("noise", 0.5))
    if amount > 0:
        n = ctx.noise({"size_m": float(halo.get("noise_mm", 8)) / 1000.0, "octaves": 4, "gain": 0.55,
                       "seed": int(halo.get("seed", 31))})
        n = np.clip((n - 0.5) * 2.2 + 0.5, 0, 1)
        outside = outside * np.clip(1.0 - amount + amount * 2.0 * n, 0, 1.6)

    def ring(mm: float, gamma: float = 1.0) -> np.ndarray:
        spread = ctx.island_blur(alpha, mm_px(ctx, mm))
        return np.clip(spread * float(halo.get("gain", 6.0)), 0, 1) ** gamma * outside

    log_parts = []
    if halo.get("adjust"):
        a = np.clip(ring(float(halo.get("width_mm", 10)), 1.0) * float(halo.get("strength", 1.0)), 0, 1)
        changed = adjust_maps(result, halo["adjust"], ctx, a)
        for channel, data in changed.items():
            blend_in(result[channel], data, a.astype(np.float32))
        log_parts.append(f"halo {a.mean():.3f}")
    if halo.get("fringe"):
        spread = ctx.island_blur(alpha, mm_px(ctx, float(halo.get("fringe_mm", 3))))
        if halo.get("granular", True):
            # Paint crumbles into grains near a chip instead of fading like a blur: grains of
            # metal show through, more of them the closer to the chip (Poly Haven welding cart).
            seed = int(halo.get("seed", 31))
            n = ctx.noise({"size_m": 0.0025, "octaves": 2, "gain": 0.7, "seed": seed + 6})
            n = (n - n[n > 0].mean()) / max(float(n[n > 0].std()), 1e-3)  # zero mean, unit spread
            a = np.clip((spread * 2.5 - 0.55 + n * 0.25) * 4.0, 0, 1) * outside
        else:
            a = np.clip(spread * float(halo.get("gain", 6.0)), 0, 1) * outside
        a = np.clip(a * float(halo["fringe"]), 0, 1)
        for channel in ("basecolor", "roughness", "metallic"):
            if channel in maps:
                blend_in(result[channel], np.asarray(maps[channel], np.float32), a.astype(np.float32))
        log_parts.append(f"fringe {a.mean():.3f}")
    if halo.get("lip"):
        lip = ring(float(halo.get("lip_mm", 1.0)), 1.0)
        result["height"] += (lip * float(halo["lip"])).astype(np.float32)
        log_parts.append("lip")
    log(f"{name}: " + ", ".join(log_parts))


def part_mean(color: np.ndarray, ctx: MaskContext, weight: np.ndarray) -> np.ndarray:
    """Mean color of each part (material region) under a mask, as an image. Taken over the whole
    image, the empty space around the islands and the other parts pulled it: an even 0.10 part
    came out of "contrast": -0.5 as 0.21."""
    labels = ctx.labels()
    ids = ctx.regions.ids if ctx.regions is not None and ctx.regions.available else np.zeros(weight.shape, np.int32)
    ids = np.asarray(ids).ravel()
    w = (weight if labels is None else weight * (labels > 0)).astype(np.float64).ravel()
    total = np.bincount(ids, w)
    means = np.stack([np.bincount(ids, w * color[..., c].ravel()) for c in range(3)], axis=1) / np.maximum(total, 1e-9)[:, None]
    return means[ids].reshape(color.shape).astype(np.float32)


def adjust_maps(result: dict, adjust: dict, ctx: MaskContext, mask: np.ndarray) -> dict:
    """Relative change of what is already painted: ageing that shifts colour instead of covering it.

    adjust = {"saturation": -0.5 (fade) .. +, "brightness": +0.1, "contrast": -0.2,
              "hue": degrees, "tint": [r, g, b] (multiplied in, e.g. yellowing),
              "roughness": +0.15 (chalky) or -0.2 (polished), "metallic": delta}
    """
    color = result["basecolor"]
    if "hue" in adjust:
        angle = np.radians(float(adjust["hue"]))
        cos, sin = np.cos(angle), np.sin(angle)
        k = 1.0 / 3.0
        sq = np.sqrt(k)
        m = np.array([[cos + (1 - cos) * k, k * (1 - cos) - sq * sin, k * (1 - cos) + sq * sin],
                      [k * (1 - cos) + sq * sin, cos + k * (1 - cos), k * (1 - cos) - sq * sin],
                      [k * (1 - cos) - sq * sin, k * (1 - cos) + sq * sin, cos + k * (1 - cos)]], np.float32)
        color = color @ m.T
    if "saturation" in adjust:
        gray = (color @ np.array([0.2126, 0.7152, 0.0722], np.float32))[..., None]
        color = gray + (color - gray) * (1.0 + float(adjust["saturation"]))
    if "contrast" in adjust:
        mean = part_mean(color, ctx, mask)
        color = mean + (color - mean) * (1.0 + float(adjust["contrast"]))
    if "tint" in adjust:
        color = color * fill_color(adjust["tint"])
    if "brightness" in adjust:
        color = color + float(adjust["brightness"])
    maps = {"basecolor": np.clip(color, 0, 1)} if color is not result["basecolor"] else {}
    if "roughness" in adjust:
        maps["roughness"] = np.clip(result["roughness"] + float(adjust["roughness"]), 0, 1)
    if "metallic" in adjust:
        maps["metallic"] = np.clip(result["metallic"] + float(adjust["metallic"]), 0, 1)
    return maps


def crisp_field(ctx: MaskContext) -> np.ndarray:
    """Signed field in -1..1 with crumbs of every size from one texel to about 40, mean 0 and
    spread 0.42 over the texels on the mesh.

    Its sizes are texels: a crumb given in millimeters is lost where a texel is larger, and a soft edge
    then looks airbrushed."""
    cached = getattr(ctx, "_crisp_field", None)
    if cached is not None:
        return cached
    if getattr(ctx, "look", 2) == 1:
        ctx._crisp_field = vtd_look1.crisp_field(ctx)
        return ctx._crisp_field
    size = ctx.size
    position, valid = ctx.position()
    octaves = max(2, 5 + int(round(np.log2(size / 2048.0))))  # the largest crumbs keep their size on the surface
    field = np.zeros((size, size), np.float32)
    if valid.any():
        step = 1.0 / (38.4 * ctx.nominal_texel())  # cells per meter of the largest crumbs: 38 texels of a 2048 map
        crumbs = vtd_grunge.styled("natural", vtd_grunge.weighted_fbm, ctx.meters()[valid], step, [1.0] * octaves, 991)
        white = np.random.default_rng(1234).random(crumbs.shape[0], dtype=np.float32) - 0.5
        mixed = (crumbs - crumbs.mean()) / max(float(crumbs.std()), 1e-6) + white / 0.2887 / np.sqrt(octaves)
        field[valid] = np.clip(mixed / max(float(mixed.std()), 1e-6) * 0.42, -1.0, 1.0)
    ctx._crisp_field = field
    return field


def crisp_transition(alpha: np.ndarray, amount: float, ctx: MaskContext) -> np.ndarray:
    """Turns a soft (blurred) mask edge into a grainy gradient. Only the ramp changes
    (weight 4a(1-a): 0 where the mask is 0 or 1), so the average coverage stays the same but
    no smooth airbrushed band is left in the color or roughness. Vini's rule: blur can make
    the gradient, but something crisp must sit on top of it."""
    if amount <= 0 or float(alpha.max(initial=0.0)) <= 0:
        return alpha
    ramp = 4.0 * alpha * (1.0 - alpha)
    return np.clip(alpha + amount * ramp * crisp_field(ctx), 0.0, 1.0).astype(np.float32)


def moves_height(detail: dict, material: str | None) -> bool:
    if detail.get("source") == "spectrum":
        return bool(vtd_spectrum.resolve(detail, material)["normal"].any())
    return bool(detail.get("height"))


def cuts_normal(detail: dict) -> bool:
    return detail.get("source") != "spectrum" and bool(detail.get("depth_mm"))


def scale_height(detail: dict, share: float) -> dict:
    """The detail with its relief scaled."""
    if detail.get("source") != "spectrum":
        return {**detail, **{k: float(detail.get(k) or 0.0) * share for k in ("height", "depth_mm")}}
    amount = detail.get("amount", 1.0)
    amounts = dict(amount) if isinstance(amount, dict) else {c: amount for c in vtd_spectrum.CHANNELS}
    return {**detail, "amount": {**amounts, "normal": float(amounts.get("normal", 1.0)) * share}}


def apply_detail(maps: dict, detail: dict, ctx: MaskContext, area: np.ndarray | None = None, material: str | None = None) -> None:
    """Breaks a flat fill with fine structure: grain inside dirt, dust, grime and paint.

    detail = {"source": mask spec (usually a fine grunge such as dust, speckle or pitting),
              "color": brightness swing (0.3 = +-30 %), "roughness": swing, "height": swing,
              "drift": dE along the color's own hue, "depth_mm": relief of the whole range of the source
              in millimeters, straight into the normal map (fine_normal)}
    or {"source": "spectrum", ...} (tools/vtd_spectrum.py), which drives all of them from one seed.
    The source is centred on its own mean, so the layer keeps its average colour. "where" is a mask
    spec that fades the detail out where it is 0. area: the texels the layer can reach (all of
    the mesh when None).
    """
    labels = ctx.labels()
    on_mesh = np.ones((ctx.size, ctx.size), bool) if labels is None else labels > 0
    if detail.get("source") == "spectrum":
        where = ctx.evaluate(detail["where"]) if detail.get("where") else None
        vtd_spectrum.apply(maps, {k: v for k, v in detail.items() if k != "where"}, ctx, on_mesh if area is None else area,
                           material, where)
        return
    swings = {k: float(detail[k]) for k in DETAIL_SWINGS if detail.get(k)}
    if not swings:  # nothing would change: 13 of the 30 details of the gaming console were such
        return
    field = ctx.evaluate({k: v for k, v in detail.items() if k not in ("op", "where") and k not in DETAIL_SWINGS})
    # Centred on the texels on the mesh and 0 off it: the zeros of the empty space pulled the mean
    # down, which made every part 8 to 15 % paler, the more so the looser its UVs.
    mean = float(field[on_mesh].mean()) if on_mesh.any() else 0.5
    where = ctx.evaluate(detail["where"]) if detail.get("where") else 1.0
    if "normal" in maps and "depth_mm" in swings:
        deep = np.where(on_mesh, field - mean, 0.0) * where * np.float32(swings["depth_mm"] / 1000.0 / max(ctx.texel_m(), 1e-9))
        maps["normal"] = rnm(maps["normal"], fine_normal(deep.astype(np.float32), labels)).astype(np.float32)
    field = np.where(on_mesh, np.clip((field - mean) * 2.0, -1.0, 1.0), 0.0).astype(np.float32) * where
    if "basecolor" in maps and "color" in swings:
        maps["basecolor"] = np.clip(maps["basecolor"] * (1.0 + swings["color"] * field[..., None]), 0, 1)
    if "basecolor" in maps and "drift" in swings:
        color = maps["basecolor"].reshape(-1, 3)
        index = np.flatnonzero(on_mesh if area is None else area)
        color[index] = vtd_spectrum.shift_color(color[index], None, field.ravel()[index] * np.float32(swings["drift"]))
    if "roughness" in maps and "roughness" in swings:
        maps["roughness"] = np.clip(maps["roughness"] + swings["roughness"] * field, 0, 1)
    if "height" in swings:
        maps["height"] = maps["height"] + swings["height"] * field


DETAIL_SWINGS = ("color", "roughness", "height", "drift", "depth_mm")


def pack_channel(data: np.ndarray, on_mesh: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(16-bit values of the texels on the mesh, lowest and highest value per plane). A channel
    that is even stores its value only: most materials have a flat normal and one metallic."""
    values = np.asarray(data, np.float32)[on_mesh]
    values = values.reshape(len(values), -1)
    if not len(values):
        return np.zeros((0, values.shape[1]), np.uint16), np.zeros((2, values.shape[1]))
    span = np.stack([values.min(0), values.max(0)]).astype(np.float64)
    if (span[0] == span[1]).all():
        return np.zeros((0, values.shape[1]), np.uint16), span
    return np.rint((values - span[0]) / np.maximum(span[1] - span[0], 1e-12) * 65535.0).astype(np.uint16), span


def unpack_channel(stored: np.ndarray, span: np.ndarray, on_mesh: np.ndarray) -> np.ndarray:
    planes = span.shape[1]
    out = np.empty((*on_mesh.shape, planes), np.float32)
    out[:] = span[0]
    if len(stored):
        out[on_mesh] = stored.astype(np.float32) * ((span[1] - span[0]) / 65535.0).astype(np.float32) + span[0].astype(np.float32)
    return out if planes > 1 else out[..., 0]


def library_material(layer: dict, ctx: MaskContext, work: Path, size: int) -> tuple[dict, np.ndarray | None]:
    """A material from library/materials/<name>.json: its own layer stack, composited to maps.

    Also returns the dots and short marks the material draws crisp on purpose (its "edge": "crisp"
    layers: brass flecks, scratches). They are saved beside the layer's mask, so vtd_check's
    hard-edge check (25) judges them as marks, not as a hard dirt outline (rule 48: a material's
    flecks counted as 3 % of the brass pot's lid)."""
    entry, params = library_entry("materials", layer["material"], layer.get("params"))
    layers = substitute(entry["layers"], params)
    labels = ctx.labels()
    on_mesh = np.ones((size, size), bool) if labels is None else labels > 0
    # A material depends on its layers, the baked maps and the mask presets, not on the layer's mask:
    # keep it, so iterating on masks does not rebuild every material.
    made = vtd_form.notes(ctx.maps)  # worked out from the others, so they say nothing new
    reads = [f for f in sorted(ctx.maps.glob("*.png")) if f.stem not in made] + [ctx.maps / "material_ids.json"] \
        + sorted((LIBRARY / "masks").glob("*.json")) + [vtd_spectrum.TABLE]
    thin = {k: ctx.rest[k] for k in ("thin", *REST_AREA_KEYS) if k in ctx.rest} if (ctx.rest or {}).get("thin") else None
    # A "dissolve" inside the material counts its share on the parts that wear the material.
    scope = hashlib.sha1(np.packbits(ctx.area()).tobytes()).hexdigest() if any(uses_share(sub) for sub in layers) else None
    key = ctx.key([layers, thin, scope, [[f.name, file_stamp(f)] for f in reads]])
    path = work / f"material_{layer['material']}_{key}.npz"

    def read(file):
        with np.load(file) as data:
            return {name: data[name] for name in data.files}
    stored = load_cache(path, read)
    if stored is None:
        crisp = [sub["name"] for sub in layers if sub.get("edge") == "crisp"]
        marks = np.zeros((size, size), np.float32) if crisp else None

        def collect(sub, alpha, _result, _entry):
            if sub["name"] in crisp:
                np.maximum(marks, alpha, out=marks)
        ctx.share_gain, gain = 1.0, ctx.share_gain  # the wear level scales the layer, not its material
        maps, _ = composite_layers(layers, ctx, LIBRARY / "materials", work, size, None, on_layer=collect)  # no story rules inside a material
        ctx.share_gain = gain
        if crisp:
            maps = {**maps, "marks": marks}
        stored = {}
        for name, data in maps.items():
            stored[name], stored[f"{name}_span"] = pack_channel(data, on_mesh)
        save_cache(path, lambda file: np.savez(file, **stored))
    maps = {name: unpack_channel(data, stored[f"{name}_span"], on_mesh)
            for name, data in stored.items() if not name.endswith("_span")}
    return maps, maps.pop("marks", None)


def load_microsurface(setting) -> dict | None:
    """Relief per library material and per wear effect (library/microsurface.json), with a
    recipe's "microsurface" overrides. False turns the defaults off."""
    if setting is False:
        return None
    table = json.loads((LIBRARY / "microsurface.json").read_text(encoding="utf-8"))
    out = {"materials": {k: float(v["relief"]) for k, v in table["materials"].items()},
           "effects": {k: float(v["relief"]) for k, v in table["effects"].items()}}
    if isinstance(setting, dict):
        for group in ("materials", "effects"):
            out[group].update({k: float(v) for k, v in setting.get(group, {}).items()})
    return out


class Story:
    """Recipe-level wear settings for the top-level layer stack (not library materials).

    wear: "light" (default), "medium", "heavy", "none", a number 0-1, or a dict
          {"default": "light", "rust": "medium", ...} per effect. "medium" leaves masks as
          they are, which is how recipes written before this option looked.
    """

    def __init__(self, recipe: dict, regions):
        wear = recipe.get("wear", "light")
        if not isinstance(wear, dict):
            wear = {"default": wear}
        self.levels = {key: vtd_regions.intensity_value(value) for key, value in wear.items()}
        self.regions = regions
        self.micro = load_microsurface(recipe.get("microsurface", True))
        # "crisp": grain added to every soft wear-mask transition (crisp_transition). 0 = off.
        self.crisp = float(recipe.get("crisp", 0.0))

    def relief(self, layer: dict) -> float | None:
        """Default relief of a layer from library/microsurface.json (None = leave it as drawn)."""
        if self.micro is None or "fill" in layer or "adjust" in layer or "decal" in layer:
            return None
        effect = vtd_regions.layer_effect(layer)
        if effect not in ("base", "decal"):
            return self.micro["effects"].get(effect)
        if "material" in layer:
            return self.micro["materials"].get(layer["material"])
        return None  # scans are measured surfaces: their relief is real

    def film(self, effect: str) -> float:
        """Share of a wear layer's own detail relief the table lets through (1 without a table)."""
        return 1.0 if self.micro is None else self.micro["effects"].get(effect, 1.0)

    def level(self, effect: str) -> float:
        return self.levels.get(effect, self.levels.get("default", 0.25))


def selection(layer: dict, regions, size: int):
    """Hard clip of a layer to material regions ("only") or away from them ("except")."""
    keep = None
    if "only" in layer or "except" in layer:
        if regions is None or not regions.available:
            log(f"WARNING {layer['name']}: \"only\"/\"except\" need material_id.png (re-bake); ignored")
            return None
        if "only" in layer:
            keep = regions.select(layer["only"]).copy()
        if "except" in layer:
            out = 1.0 - regions.select(layer["except"])
            keep = out if keep is None else keep * out
    return keep


REST_AREA_KEYS = ("share", "size_m", "seed", "interior", "flat")


def rest_mask(spec: dict, ctx: "MaskContext") -> np.ndarray:
    """Where the eye rests: calm zones that keep the big color and tone but lose most of the
    fine detail (grain, pits, scratches, small grime). Artists keep detail at focal points
    (edges, cavities, contact zones) and leave open areas quiet; a texture with the same noise
    everywhere reads as generated (Vini, 16/12; Ayi Sanchez's hierarchy and "zones of
    intensity"). A low-frequency world-space noise picks about `share` of the surface,
    preferring island interiors away from folds and cavities."""
    valid = ctx.position()[1]
    longest = float(max(ctx.extent))
    size_m = float(spec.get("size_m", max(0.06, 0.3 * longest)))
    noise = ctx.noise({"size_m": size_m, "octaves": 3, "gain": 0.45, "seed": int(spec.get("seed", 911))})
    # A second, smaller scale so small parts (a valve, brass fittings, a thin frame) also get
    # calm and busy zones instead of falling wholly inside one big zone (16/12).
    small = ctx.noise({"size_m": max(0.02, size_m / 4), "octaves": 2, "gain": 0.5,
                       "seed": int(spec.get("seed", 911)) + 1})
    noise = 0.8 * noise + 0.2 * small
    calm = np.ones(noise.shape, np.float32)
    edge_file = ctx.maps / "island_edge.png"
    if spec.get("interior", True) and edge_file.is_file():
        border = ctx.baked("island_edge", "r")
        calm *= np.clip(1.0 - border * 1.2, 0, 1)
    curv_file = ctx.maps / "curvature.png"
    if spec.get("flat", True) and curv_file.is_file():
        curv = ctx.island_blur(np.abs(ctx.baked("curvature", "r") - 0.5), ctx.px(4))
        calm *= np.clip(1.0 - (curv - 0.03) / 0.09, 0, 1)
    score = noise * (0.5 + 0.5 * calm)
    share = float(spec.get("share", 0.35))
    values = score[valid]
    if values.size == 0:
        return np.zeros_like(score)
    hi = float(np.quantile(values, 1.0 - share * 0.6))
    lo = float(np.quantile(values, 1.0 - share * 1.4))
    rest = np.clip((score - lo) / max(hi - lo, 1e-4), 0, 1)
    rest = rest * rest * (3 - 2 * rest)
    return np.where(valid, rest, 0).astype(np.float32)


def apply_rest(result: dict, spec: dict, ctx: "MaskContext", keep: np.ndarray | None = None) -> np.ndarray:
    """Calm the fine detail inside the rest zones: each channel moves towards its own local
    average (island-aware), at two radii: texel noise (grain, pits, thin scratches) and small
    blotches. Big tones, part colors, metallic and decals placed later stay as they are.

    "fine" and "mid" (0-1) say how much of each goes, on their own: a calm place of a real surface
    keeps 70 to 90 % of its grain and loses marks, so "fine" stays low and "thin" does the work
    (MaskContext.thin, on every wear layer and on the crisp marks inside the materials). The older
    "amount" and "mid" (without "fine") blur the grain twice and leave a smeared patch; recipes that
    have them keep that look."""
    rest = ctx.calm(spec)
    if keep is not None:  # printed text, logos, chips and rust stay crisp wherever they sit
        rest = rest * (1.0 - np.clip(ctx.island_blur(keep, ctx.px(3)) * 3.0, 0, 1))
    split = "fine" in spec
    amount = float(spec["fine"] if split else spec.get("amount", 0.75))
    mid = float(spec.get("mid", 0.4))
    r1, r2 = ctx.px(spec.get("fine_px", 3)), ctx.px(spec.get("mid_px", 14))
    weight1, weight2 = rest * amount, rest * mid
    for channel in ("basecolor", "roughness", "height"):
        data = result[channel]
        planes = [data[..., i] for i in range(data.shape[2])] if data.ndim == 3 else [data]
        out = []
        for plane in planes:
            low1 = ctx.island_blur(plane, r1)
            low2 = ctx.island_blur(plane, r2)
            if split:
                plane = low2 + (low1 - low2) * (1.0 - weight2) + (plane - low1) * (1.0 - weight1)
            else:
                plane = plane + (low1 - plane) * weight1
                plane = plane + (low2 - plane) * weight2
            out.append(plane.astype(np.float32))
        result[channel] = np.stack(out, axis=2) if data.ndim == 3 else out[0]
    return rest


def composite_layers(layers: list, ctx: MaskContext, base: Path, work: Path, size: int, mask_dir=None,
                     story: Story | None = None, on_layer=None, until: str | None = None) -> tuple[dict, list]:
    result = {
        "basecolor": np.full((size, size, 3), 0.5, np.float32),
        "roughness": np.full((size, size), 0.5, np.float32),
        "metallic": np.zeros((size, size), np.float32),
        "height": np.full((size, size), 0.5, np.float32),
        "normal": np.broadcast_to(np.array([0, 0, 1], np.float32), (size, size, 3)).copy(),
    }
    report = []
    regions = story.regions if story else None
    saved_stack, saved_anchors = getattr(ctx, "stack", None), getattr(ctx, "anchors", None)
    ctx.stack, ctx.anchors = result, {}  # "stack:<channel>" and "layer:<name>" mask sources
    if story is not None:
        ctx.rest = next((layer["rest"] for layer in layers if isinstance(layer.get("rest"), dict)), None)
    try:
        report = _composite(layers, ctx, base, work, size, mask_dir, story, on_layer, until, result, report,
                            regions, None)
    finally:
        ctx.stack, ctx.anchors = saved_stack, saved_anchors
    if regions is not None:
        nonmetal = regions.nonmetal()
        if nonmetal is not None:  # rubber, glass, plastic... are never metal, whatever a layer painted
            result["metallic"] *= 1.0 - nonmetal
    return result, report


def layer_maps(layer: dict, result: dict, mask: np.ndarray, film: bool, ctx: MaskContext, base: Path, work: Path,
               size: int) -> tuple[dict, np.ndarray | None, np.ndarray | None]:
    """(channels, decal coverage, crisp marks) a layer would paint, before its mask."""
    if "decal" in layer:
        return (*vtd_decals.project(layer["decal"], ctx), None)
    if "material" in layer:
        maps, marks = library_material(layer, ctx, work, size)
        return finish_texture_maps(layer, maps, ctx, size, None), None, marks
    if "textures" in layer:
        return render_textures(layer, base, work, size, ctx), None, None
    fill = layer.get("fill") or {}
    # A film (dirt, dust, a stain) has no relief of its own and must not flatten the one below it: a
    # flat normal at 0.5 opacity took half of a scan's relief away under every dirty place.
    maps = {} if "adjust" not in layer else adjust_maps(result, layer["adjust"], ctx, mask)
    # Next to an "adjust" the fill keeps its own channels: tint what is below and carve at the
    # same time (leather crevices, cardboard wrinkles).
    maps.update(fill_maps(fill, size, flat="adjust" not in layer and ("height" in fill or not film)))
    return maps, None, None


def layer_relief(layer: dict, maps: dict, below: np.ndarray, story: Story | None, effect: str, ctx: MaskContext) -> float | None:
    """Scales the layer's own normal and height detail in place and returns the relief used.

    "normal_strength" (or "relief") wins; otherwise the microsurface table decides, so scratches,
    dirt and films stay out of the normal map and smooth materials stay smooth. The height turns
    into normal detail at the end, so it is scaled too: otherwise a flattened paint still comes
    out hammered from its height map."""
    relief = layer.get("normal_strength", layer.get("relief"))
    if relief is None and story is not None:
        relief = story.relief(layer)
    if relief is None:
        return None
    relief = float(relief)
    if relief <= 0.0:
        maps.pop("normal", None)
        maps.pop("height", None)
        return relief
    if "normal" in maps and "fill" not in layer:
        maps["normal"] = scale_normal(maps["normal"], relief)
    if "height" in maps:
        if "fill" in layer:  # one height: the step from the surface below is its relief
            maps["height"] = below + (maps["height"] - below) * relief
        else:
            labels = ctx.labels()
            on_mesh = maps["height"] if labels is None or not (labels > 0).any() else maps["height"][labels > 0]
            mean = float(np.mean(on_mesh))
            maps["height"] = mean + (maps["height"] - mean) * relief
    return relief


def strings(data):
    """Every text inside a JSON value."""
    if isinstance(data, str):
        yield data
    elif isinstance(data, (dict, list)):
        for value in data.values() if isinstance(data, dict) else data:
            yield from strings(value)


def _composite(layers, ctx, base, work, size, mask_dir, story, on_layer, until, result, report, regions,
               protected) -> list:
    labels = ctx.labels()
    on_mesh = None if labels is None or not (labels > 0).any() else labels > 0
    share = lambda a: float(a.mean() if on_mesh is None else a[on_mesh].mean())  # of the texels on the mesh

    def save_mask(name, mask):
        if mask_dir is not None:
            mask_dir.mkdir(parents=True, exist_ok=True)
            Image.fromarray(to_8bit(mask)).save(mask_dir / f"{file_name(name)}.png", compress_level=PNG_LEVEL)

    outer, read_later = ctx.where, {word[6:] for word in strings(layers) if word.startswith("layer:")}
    for number, layer in enumerate(layers):
        name = layer["name"]
        ctx.where = (*outer, name)  # an error says in which layer it happened
        if "rest" in layer:
            rest = apply_rest(result, layer["rest"], ctx, protected)
            save_mask(name, rest)
            report.append({"layer": name, "effect": "rest", "coverage": round(share(rest), 4)})
            log(f"{name}: rest zones {share(rest):.3f}")
            ctx.anchors[name] = np.asarray(rest, np.float32) if name in read_later else None
            continue
        for warning in lint_spec(layer.get("mask"), name):
            log(f"WARNING {warning}")
        effect = vtd_regions.layer_effect(layer) if story is not None else ""
        if float(layer.get("opacity", 1.0)) <= 0.0:
            # Paints nothing, so its mask is not worked out: a material's features that are switched off cost no time.
            nothing = np.zeros((size, size), np.float32)
            ctx.anchors[name] = nothing if name in read_later else None
            save_mask(name, nothing)
            report.append({"layer": name, **({"effect": effect} if story is not None else {}), "coverage": 0.0})
            if on_layer is not None:
                on_layer(layer, nothing, result, report[-1])
            if until is not None and name == until:
                break
            continue
        # Wear sits on a material; inside a library material (no story) everything above its first layer does.
        wear = effect not in ("base", "decal") if story is not None else number > 0 and "decal" not in layer
        entry = {"layer": name}
        keep = selection(layer, regions, size) if story is not None else None
        area = np.ones((size, size), bool) if on_mesh is None else on_mesh  # the texels the layer can reach
        area = area if keep is None else area & (keep > 0.0)
        saved_scope, saved_gain = ctx.scope, ctx.share_gain
        if story is not None:
            ctx.scope = area
            # The wear level scales the share of a "dissolve"; every other mask is worn down by apply_intensity.
            level = story.level(effect) if wear and layer.get("intensity", True) else 0.5
            ctx.share_gain = 2.0 ** ((level - 0.5) / 0.25) if level > 0.0 else 0.0
        alpha = layer_mask(layer, ctx, getattr(ctx, "dirt_soften", True) if story is not None else False)
        maps, decal_alpha, marks = layer_maps(layer, result, alpha, wear, ctx, base, work, size)
        if "roughness_remap" in layer and "roughness" in maps:
            low, high = layer["roughness_remap"]
            maps["roughness"] = low + maps["roughness"] * (high - low)
        relief = layer_relief(layer, maps, result["height"], story, effect, ctx)
        if relief is not None:
            entry["relief"] = relief
        own_height, material = "height" in maps, layer.get("material")
        add, offset = maps.pop("height_add", None), float(layer.get("height_offset", 0.0))
        if layer.get("step_mm"):  # in texels, over what one unit of height makes of them in normal_from_height
            offset += float(layer["step_mm"]) / 1000.0 / max(ctx.texel_m(), 1e-9) / (2.0 * ctx.height_strength * size / 1024.0)
            if own_height and (inside := alpha > 0.5).any():
                offset += float((result["height"][inside] - np.broadcast_to(maps["height"], alpha.shape)[inside]).mean())
        details = layer.get("detail") or []
        details = details if isinstance(details, list) else [details]
        if wear and story is not None and "height" not in (layer.get("fill") or {}):
            # The grain of a film is color and gloss: without this the detail of a scratch or dirt layer
            # reached the normal map behind the table's back.
            share_kept = story.film(effect) if "normal_strength" not in layer and "relief" not in layer else float(relief > 0.0)
            if share_kept != 1.0 and any(moves_height(d, material) or cuts_normal(d) for d in details):
                details = [scale_height(d, share_kept) for d in details]
                if not share_kept:
                    log(f"{name}: the height of its detail is left out ({effect} has no relief in library/microsurface.json; "
                        "a fill \"height\" or a \"relief\" on the layer keeps it)")
        if not own_height and (add is not None or offset or any(moves_height(d, material) for d in details)):
            maps["height"] = result["height"].copy()  # shifts the surface that is there
        if "normal" not in maps and any(cuts_normal(d) for d in details):
            maps["normal"] = result["normal"].copy()
        if add is not None:
            maps["height"] = maps["height"] + np.asarray(add, np.float32)
        if offset:
            maps["height"] = maps["height"] + offset
        for detail in details:
            apply_detail(maps, detail, ctx, area, material)
        if decal_alpha is not None:
            alpha = alpha * decal_alpha
            protected = alpha if protected is None else np.maximum(protected, alpha)
        stain = None
        if story is not None:
            entry["effect"] = effect
            if wear and layer.get("intensity", True) and not uses_share(layer):
                opacity = float(layer.get("opacity", 1.0))
                if opacity > 0 and abs(level - 0.5) > 1e-6:
                    seed = sum(map(ord, effect)) * 7  # one dropout pattern per effect: rust and chips co-occur
                    alpha = vtd_regions.apply_intensity(
                        alpha / opacity, level, lambda m, px: ctx.island_blur(m, ctx.px(px)),
                        lambda: ctx.noise({"size_m": 0.5, "octaves": 3, "gain": 0.5, "seed": 700 + seed})) * opacity
            if keep is not None:
                alpha = alpha * keep
            if wear and not layer.get("shading"):
                alpha = thinned(alpha, layer, ctx)
            allow = regions.allow(effect) if regions is not None and layer.get("rules", True) else None
            if allow is not None:
                full, runoff_to = allow
                alpha_full = alpha * full
                if runoff_to.any():
                    # Rust and the like reach rubber, glass, plastic... only as dust or a stain that
                    # ran off the neighbouring metal: color and roughness, never metal or relief.
                    if keep is not None:
                        runoff_to = runoff_to * keep
                    near = vtd_regions.runoff(alpha_full, runoff_to, ctx.meters(), ctx.position()[1])
                    stain = np.maximum(alpha_full, near * 0.55 * alpha.max(initial=0.0)).astype(np.float32)
                alpha = alpha_full.astype(np.float32)
        elif layer.get("edge") == "crisp":  # flecks and scratches of a material
            alpha = thinned(alpha, layer, ctx)
        if layer.get("height_blend"):
            alpha = alpha * height_blend(maps.get("height", result["height"]), result["height"], layer["height_blend"])
        # Inside a library material (story None) every layer above the first gets the same grain
        # on its soft edges: gloss and dull patches, tone blotches and orange peel were smooth
        # clouds, which read as blur on every painted part.
        if story is not None:
            crisp = layer.get("crisp", story.crisp)
            if "crisp" not in layer and (dirt_soften(layer, getattr(ctx, "dirt_soften", True)) or has_soften(layer.get("mask"))):
                # soften already puts clumps and grain in the fade: the full crisp dither on top
                # turned it into salt and pepper (boots, training round 1).
                crisp *= SOFT_CRISP
        else:
            crisp = layer.get("crisp", MATERIAL_CRISP)
        if crisp and wear:
            alpha = crisp_transition(alpha, float(crisp), ctx)
            if stain is not None:
                stain = np.maximum(alpha, crisp_transition(stain, float(crisp), ctx))
        if layer.get("height_edge") == "sharp" or effect in ("chips", "rust"):
            # Chips and rust keep their torn, crisp outline inside rest zones: rest calms noise, never damage.
            protected = alpha if protected is None else np.maximum(protected, alpha)
        ctx.anchors[name] = alpha if name in read_later else None  # a mask of a 4096 map is 64 MB, and most are never read again
        shown = alpha if stain is None else stain
        save_mask(name, shown)
        if marks is not None:
            save_mask(f"{name}.marks", marks * shown)
        # Height steps at a mask edge become a ridge line in the normal map. Unless the layer
        # asks for a crisp step (chips, scratches: "height_edge": "sharp"), its height is
        # blended through a softened copy of the mask.
        height_alpha = alpha
        if "height" in maps and layer.get("height_edge", "soft") != "sharp":
            height_alpha = ctx.island_blur(alpha, 3.0 * size / 2048.0)
        modes = blend_modes(layer)
        for channel, data in maps.items():
            a = height_alpha if channel == "height" else alpha
            if stain is not None and channel in ("basecolor", "roughness"):
                a = stain
            mode = modes.get(channel, "normal")
            if channel == "height" and not own_height:
                mode = "normal" if mode != "none" else mode  # no height of its own: keep the stack's
            if mode == "none":
                continue
            if mode != "normal":
                data = blend_value(result[channel], np.asarray(data, np.float32), mode, channel)
                if mode == "replace":
                    a = (a > 1e-3).astype(np.float32)
            blend_in(result[channel], np.asarray(data, np.float32), np.asarray(a, np.float32))
        if layer.get("halo") and float(alpha.max(initial=0.0)) > 0:
            apply_halo(result, maps, alpha, keep, layer["halo"], ctx, name)
        entry["coverage"] = round(share(alpha), 4)
        if stain is not None:
            entry["runoff_coverage"] = round(share(stain - alpha), 4)
        report.append(entry)
        log(f"{name}: coverage {share(alpha):.3f}" + (f" ({entry['effect']})" if "effect" in entry else ""))
        if entry.get("effect") == "base" and "only" in layer and entry["coverage"] == 0 and share(alpha) == 0:
            log(f"WARNING {name}: a base layer that covers nothing: no texel answers to its \"only\". vtd_prop.py build writes "
                "the parts of a brief into the maps folder (material_id.png); run it before this")
        if on_layer is not None:
            on_layer(layer, shown, result, entry)
        ctx.scope, ctx.share_gain = saved_scope, saved_gain
        if until is not None and name == until:
            break
    ctx.where = outer
    return report


def thinned(alpha: np.ndarray, layer: dict, ctx: MaskContext) -> np.ndarray:
    """The layer's mask with fewer marks in the rest zones ("thin": false on a layer leaves it out)."""
    opacity = float(layer.get("opacity", 1.0))
    if opacity <= 0.0 or not layer.get("thin", True):
        return alpha
    return ctx.thin(alpha / opacity) * opacity


def uses_share(layer: dict) -> bool:
    """Whether a "dissolve" source, here or in a preset, sets how much of the layer there is."""
    return any(spec.get("source") == "dissolve" for spec in specs([layer.get("mask"), layer.get("mask_ops")]))


def blend_in(result: np.ndarray, data: np.ndarray, alpha: np.ndarray) -> None:
    """result moves towards data by alpha, in place."""
    if vtd_fast.AVAILABLE:
        (vtd_fast.blend3d if data.ndim == 3 else vtd_fast.blend2d)(result, data, alpha)
    else:
        a = alpha[..., None].astype(np.float64) if data.ndim == 3 else alpha.astype(np.float64)
        result[...] = result * (1.0 - a) + data * a


BLEND_MODES = ("normal", "multiply", "screen", "overlay", "soft_light", "add", "subtract", "darken",
               "lighten", "replace", "none")


def blend_modes(layer: dict) -> dict:
    """{channel: mode} for a layer's "blend" and "channels" keys (unset channels: normal)."""
    blend = layer.get("blend", {})
    modes = {c: blend for c in CHANNELS} if isinstance(blend, str) else dict(blend)
    if "channels" in layer:
        for channel in CHANNELS:
            if channel not in layer["channels"]:
                modes[channel] = "none"
    for channel, mode in modes.items():
        if channel not in CHANNELS:
            raise SystemExit(f"layer {layer.get('name')}: blend names an unknown channel {channel!r}")
        if mode not in BLEND_MODES:
            raise SystemExit(f"layer {layer.get('name')}: unknown blend mode {mode!r} ({', '.join(BLEND_MODES)})")
        if channel == "normal" and mode not in ("normal", "none", "replace"):
            # normals are directions, not values: detail on top goes through height or RNM
            raise SystemExit(f"layer {layer.get('name')}: the normal channel takes normal, replace or none")
    return modes


def blend_value(below: np.ndarray, top: np.ndarray, mode: str, channel: str) -> np.ndarray:
    """What the layer would put on the channel at full mask, for a blend mode. The mask then
    mixes it in as usual, so every mode fades with the mask and the layer opacity."""
    if mode == "replace":
        return top
    if mode == "multiply":
        out = below * top
    elif mode == "screen":
        out = 1.0 - (1.0 - below) * (1.0 - top)
    elif mode == "overlay":
        out = np.where(below < 0.5, 2.0 * below * top, 1.0 - 2.0 * (1.0 - below) * (1.0 - top))
    elif mode == "soft_light":
        out = (1.0 - 2.0 * top) * below * below + 2.0 * top * below
    elif mode == "add":
        out = below + (top - 0.5)
    elif mode == "subtract":
        out = below - (top - 0.5)
    elif mode == "darken":
        out = np.minimum(below, top)
    elif mode == "lighten":
        out = np.maximum(below, top)
    else:
        raise ValueError(mode)
    low = 0.0 if channel != "height" else -np.inf  # height may leave 0-1 until it is normalized
    return np.clip(out, low, 1.0 if channel != "height" else np.inf).astype(np.float32)


def height_blend(top: np.ndarray, below: np.ndarray, options) -> np.ndarray:
    """0-1: where the layer's surface stands above the stack's (Designer's Height Blend).
    With "level", the layer is a flat surface at that height: mud or water filling the low
    parts. contrast 0 gives a soft ramp 0.1 high, 1 a hard cut."""
    options = options if isinstance(options, dict) else {}
    contrast = float(np.clip(options.get("contrast", 0.7), 0.0, 1.0))
    width = 0.1 * (1.0 - contrast) + 1e-3
    surface = float(options["level"]) if "level" in options else top
    diff = surface + float(options.get("offset", 0.0)) - below
    if options.get("invert"):
        diff = -diff
    return np.clip(diff / width + 0.5, 0.0, 1.0).astype(np.float32)


def pad_gutter(maps: dict, ctx: MaskContext) -> None:
    """Every texel off the mesh takes the values of the nearest one on it, like the margin of a bake.

    The layers paint the empty space around the UV islands too, with whatever their masks hold
    there. Filtering and mipmaps mix it into the seams: a painted edge beside a metal gutter
    read 0.5 metallic at a quarter of the size, a bright line along the edge in an engine."""
    labels = ctx.labels()
    if labels is None or (labels > 0).all() or not (labels > 0).any():
        return
    outside = labels == 0
    rows, cols = vtd_morph.distance_transform_edt(outside, return_distances=False, return_indices=True)
    rows, cols = rows[outside], cols[outside]
    for data in maps.values():
        data[outside] = data[rows, cols]


def finish(result: dict, recipe: dict, base: Path, ctx: MaskContext, size: int) -> dict:
    """The final maps: height clipped, normal combined, the gutter filled."""
    pad_gutter(result, ctx)
    height = np.clip(result["height"], 0, 1)
    detail = normal_from_height(height, float(recipe.get("height_normal_strength", 6.0)) * size / 1024.0)
    normal = rnm(result["normal"] / np.linalg.norm(result["normal"], axis=2, keepdims=True), detail)
    under = ctx.mesh_normal()
    if under is not None:
        normal = rnm(under, normal)
    maps = {**{c: np.clip(result[c], 0, 1) for c in ("basecolor", "roughness", "metallic")},
            "height": height, "normal": normal.astype(np.float32)}
    if recipe.get("ambient_occlusion"):
        path = (base / recipe["ambient_occlusion"]).resolve()
        maps["ao"] = np.array(ctx._fit(load(path, False, "r")))
    pad_gutter({k: maps[k] for k in ("normal", "ao") if k in maps}, ctx)
    return maps


def save_maps(maps: dict, out: Path, normal_bits: int = 16) -> None:
    """basecolor, roughness, metallic, orm (8 bits, rounded), height (16) and normal.

    The normal map is written with 16 bits. In 8 bits one step is larger than the change of slope
    between neighbouring texels on 81 to 92 % of the smooth originals, so a gentle bulge on a glossy
    part shows terraces; 16 bits have none and add no noise, and UE5 and Blender import them as they
    are (the engine compresses to BC5 either way). "normal_bits": 8 in the recipe is for tools
    that need 8: it is dithered, which trades the terraces for grain of half a step."""
    for channel in ("basecolor", "roughness", "metallic"):
        Image.fromarray(to_8bit(maps[channel])).save(out / f"{channel}.png", compress_level=PNG_LEVEL)
    Image.fromarray(np.rint(maps["height"] * 65535.0).astype(np.uint16)).save(out / "height.png", compress_level=PNG_LEVEL)
    normal = encode_normal(maps["normal"])
    if normal_bits == 8:
        dither = np.random.default_rng(8).random(normal.shape, np.float32)
        Image.fromarray(np.floor(normal * 255.0 + dither).clip(0, 255).astype(np.uint8)).save(out / "normal.png", compress_level=PNG_LEVEL)
    else:
        write_png16(out / "normal.png", normal)
    ao = maps["ao"] if "ao" in maps else np.ones_like(maps["roughness"])
    Image.fromarray(to_8bit(np.stack([ao, maps["roughness"], maps["metallic"]], axis=2))).save(out / "orm.png", compress_level=PNG_LEVEL)


def build_context(recipe: dict, base: Path, work: Path, size: int, px_scale: float = 1.0):
    """MaskContext, material regions and story settings for a recipe."""
    maps = (base / recipe.get("maps", "maps")).resolve()
    info = mesh_info(maps)
    extent = recipe.get("bbox_size") or info.get("bbox_size_m") or (1.0, 1.0, 1.0)
    physical = recipe.get("physical_scale", True)
    regions = vtd_regions.Regions(maps, size, recipe.get("material_classes"), recipe.get("material_rules"))
    ctx = MaskContext(base, maps, size, work, extent, physical=physical, px_scale=px_scale,
                      ground_m=float(recipe.get("ground_m", 0.0)), regions=regions if regions.available else None,
                      antialias=recipe.get("antialias", True))
    ctx.dirt_soften = recipe.get("dirt_soften", True)
    ctx.noise_style = one_of(recipe, "noise_style", ("classic", "natural"))
    ctx.isotropic = one_of(recipe, "noise_space", ("bounds", "isotropic")) == "isotropic"
    ctx.noise_detail = float(np.clip(float(recipe.get("noise_detail") or 0.0), 0.0, 1.0))
    ctx.look = int(recipe.get("look", 2))
    ctx.height_strength = float(recipe.get("height_normal_strength", 6.0))
    if recipe.get("base_normal"):
        own = recipe["base_normal"] if isinstance(recipe["base_normal"], dict) else {"file": recipe["base_normal"]}
        ctx.base_normal = ((base / str(own.get("file"))).resolve(), bool(recipe.get("base_normal_directx")), float(own.get("smooth", 0)))
    if regions.available:
        for row in regions.report():
            log(f"material {row['id']}: {row['material'] or row['object']}"
                f"{'/' + row['object'] if row.get('id_color') else ''}{row.get('id_color', '')} -> {row['class']} ({row['why']}), "
                f"{row['share'] * 100:.1f} % of the texels")
    return ctx, Story(recipe, ctx.regions)


def preview_sheet(frames: list, out: Path, thumb: int = 256) -> Path:
    """One row per layer: its mask, the basecolor so far and the roughness so far."""
    from PIL import ImageDraw
    label_h = 18
    sheet = Image.new("RGB", (thumb * 3, (thumb + label_h) * len(frames)), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    for row, (title, mask, color, rough) in enumerate(frames):
        y = row * (thumb + label_h)
        draw.text((4, y + 3), title, fill=(230, 230, 230))
        for col, image in enumerate((mask, color, rough)):
            sheet.paste(image.resize((thumb, thumb), Image.BILINEAR), (col * thumb, y + label_h))
    path = out / "preview_sheet.png"
    sheet.save(path)
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("recipe", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--vtd", default=None, help=argparse.SUPPRESS)  # the ORM map no longer needs the binary
    parser.add_argument("--save-masks", action="store_true", help="write each layer's final mask")
    parser.add_argument("--preview", type=int, metavar="SIZE",
                        help="fast look at a smaller size (e.g. 512): writes preview_sheet.png with every "
                             "layer's mask and the result after it; pixel radii are scaled to match")
    parser.add_argument("--until", metavar="LAYER", help="stop after this layer (with --preview: iterate on one layer)")
    parser.add_argument("--size", type=int, help="override the recipe size")
    parser.add_argument("--strict", action="store_true", help="stop on unknown and ignored keys instead of warning")
    args = parser.parse_args()

    recipe, kept = vtd_recipe.read(args.recipe)
    if kept:
        log(f"a recipe from before December 2026 (no \"look\"): {', '.join(kept)} drawn as then; \"look\": 2 takes the presets of today")
    base = args.recipe.resolve().parent
    errors, warnings = vtd_recipe.check(recipe, base)
    if args.strict:
        errors += warnings
    else:
        for line in warnings:
            log(f"WARNING {line}")
    names = [layer.get("name") for layer in recipe.get("layers") or [] if isinstance(layer, dict)] if isinstance(recipe, dict) else []
    if args.until is not None and args.until not in names:
        errors.append(f'--until: no layer "{args.until}"{vtd_recipe.nearest(args.until, names)}')
    if errors:
        raise SystemExit("\n".join(f"ERROR {line}" for line in errors))
    if not vtd_fast.AVAILABLE:
        log("numba is not installed: compositing runs on numpy (all cores, but several times slower); "
            "pip install numba")
    contexts: list = []
    try:
        print(json.dumps(run(args, recipe, base, contexts), indent=2))
    except (Exception, SystemExit) as error:  # one line that names the layer; a traceback only when asked for
        if os.environ.get("VTD_DEBUG"):
            raise
        where = f"layer \"{' > '.join(contexts[0].where)}\": " if contexts and contexts[0].where else ""
        what = str(error) if isinstance(error, SystemExit) else f"{type(error).__name__}: {error} (VTD_DEBUG=1 shows where)"
        raise SystemExit(f"ERROR {where}{what}") from None


def run(args, recipe: dict, base: Path, contexts: list) -> dict:
    """Composites the recipe, writes the maps and returns the report. contexts: takes the MaskContext, whose
    "where" tells the caller which layer was at work if it fails."""
    recipe_size = int(recipe.get("size", 2048))
    size = int(args.preview or args.size or recipe_size)
    work = args.out / "work"
    work.mkdir(parents=True, exist_ok=True)
    ctx, story = build_context(recipe, base, work, size, px_scale=size / recipe_size)
    contexts.append(ctx)
    log(f"object {ctx.extent} m, wear {recipe.get('wear', 'light')}, physical scale "
        f"{'on' if ctx.physical else 'off'}")

    mask_dir = args.out / "masks" if args.save_masks else None
    frames = []

    def keep_frame(layer, alpha, result, entry):
        if args.preview:
            def gray(a):
                return Image.fromarray(to_8bit(a)).convert("RGB")
            frames.append((f"{layer['name']}  [{entry.get('effect', '')}]  coverage {entry['coverage'] * 100:.1f} %",
                           gray(alpha), Image.fromarray(to_8bit(result["basecolor"])),
                           gray(result["roughness"])))

    result, report = composite_layers(recipe["layers"], ctx, base, work, size, mask_dir, story,
                                      on_layer=keep_frame, until=args.until)
    regions = ctx.regions.report() if ctx.regions is not None else []
    if args.preview:
        Image.fromarray(to_8bit(result["basecolor"])).save(args.out / "basecolor.png")
        return {"out": str(args.out), "size": size, "preview": str(preview_sheet(frames, args.out)), "layers": report,
                "materials": regions}
    save_maps(finish(result, recipe, base, ctx, size), args.out, int(recipe.get("normal_bits", 16)))
    trim_cache(work)
    return {"out": str(args.out), "size": size, "normal": "OpenGL", "layers": report, "materials": regions}


if __name__ == "__main__":
    main()
