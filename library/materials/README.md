# Procedural material library

Each `<id>.json` is a layer stack (fills blended through noise/grunge masks) that
`tools/layer_composite.py` composites into basecolor, roughness, metallic and height; the normal is
derived from the height. Use one as a recipe layer:
`{"name": "frame", "material": "steel_painted", "params": {"color": [0.1, 0.3, 0.2]}}`.

Colors are sRGB-encoded (the PNG convention). Metal reflectance is given as linear F0 from published
tables and stored encoded (linear 0.56 -> 0.77). Non-metal albedo stays inside sRGB 30-240.
Every material also has a `seed` param.

## What a material is

The CLEAN surface, new to lightly aged, and nothing else: chips, scratches from use, dust, grime and rust runs
belong to the wear layers of a recipe. Params that add age inside a material ("wear", "scuffs", "patina",
"cracks", ...) exist for old recipes and special cases and start at 0 or close to it.

The materials below were rebuilt against Poly Haven originals and share one build:

- one base color, with a hair of tone and gloss per face (`random`), then the features that have a cause or a
  direction (orange peel, finishing lines, growth bands, spangle, pores), sizes in meters (`size_m`), so they
  look the same on a 10 cm and a 2 m object
- last a layer called "grain": a `spectrum` detail with the row of `library/spectra.json` measured on the
  originals. **The fine grain is therefore already inside.** Do not add a mottle, a texel grain or another
  material row on top; a second `{"source": "spectrum"}` with the material's own row adds next to nothing,
  because it only fills what is missing. To make a surface older, add an older row on top of it, not at full
  strength (on green paint that reads as moss). A used one:
  `"detail": {"source": "spectrum", "of": "paint_aged", "from": "paint_new", "age": {"color": 0.2, "roughness": 0.45, "normal": 0.3}, "mottle": 0.5}`
  on a steel_painted layer, `"rubber"`, `"concrete"`, `"steel"` on theirs. A brief does this by its `condition`.
- every tone is worked out from `color` (tints and shifts, no fixed greys), so any color works
- no scratch has relief: they are lines in the gloss, at most 5 L* paler
- `library/microsurface.json` scales the relief of a whole material (paint 0.25, plastic 0.15, ...). Heights in
  these files are drawn that much deeper, so the normal map ends up as measured. Change a number there and the
  material gets flatter or rougher than its original.

`python tools/material_sheet.py <id>` shows a material on a box and a cylinder in two lights;
`--original FOLDER:METERS` puts the real thing above it. tests/test_materials.py checks color, gloss and the
detail at every size against the row.

| id | look | params (default) | physical values |
|---|---|---|---|
| steel_painted | factory enamel: even color, faint orange peel, torn gloss patches | color, roughness 0.38, orange_peel 0.3 (0 flat .. 1 powder coat), gloss_patches 0.1, dull_patches 0.08, wear 0 | metallic 0, gloss +-0.06 around `roughness` |
| plastic | molded skin: one even color, gloss drifts in patches | color, roughness 0.32, texture 0.06 (0 polished, 0.4 matte grain, 1 pebbled grip), dull 0.06, smudge 0, scuffs 0 | color within 1 L*, gloss +-0.08 |
| steel_bare | new sheet: fine finishing lines level around walls and pipes, along x on top, hairlines | color, roughness 0.28, brushed 0.35, scratches 0.15 | F0 linear 0.56-0.58, metallic 1, almost no relief. The lines are 2 mm and finer: they vanish where a texel is over 1 mm |
| iron_rusted | brown rust, dusty and dark places, torn dark scale, bumps and clustered pits | color, roughness 0.82, scale 0.7, bare_metal 0 | Lab 28/16/23 on rust_coarse_01; real relief |
| cast_iron | the rough skin a casting takes from the sand, dark; brown all over once it stands outdoors, with no outline | color, roughness 0.6, skin 0.8 (1 raw casting, 0.5 a pan, 0.1 machined or walked flat), rust 0 (share turned brown; a brief sets it by its condition), rust_color | metallic 0.6 bare, 0.15 rusted; the only metal with strong fine relief: 0.135 of tilt at one texel on water_manhole_cover |
| iron_forged | wrought iron in its black oxide skin: hoops, hinges, nails, handles, chains; satin and even in gloss, soft hollows of the hammer, a faint red where the skin is thin (rule 62) | color #5f5550, roughness 0.56, hammer 0.4, red 0.4 | never `steel_bare` with a dark color: that gets mirror spots where hands rub it |
| rubber | even matte black with a fine skin | color, roughness 0.75, wear 0 | L* 13, roughness 0.75 on rubber_tiles, 0.46 on boots |
| rubber_aged | rubber after years outside: a torn grey-brown film over black, pale crumbs in it, and the grooves a mold repeats round the axis, dark and dull at the floor (rule 70) | color #0f0e0b, bloom_color #2b2824, roughness 0.76, bloom 0.6 (share under the film), bloom_size 0.05 m, bloom_where, film 1 (0.5 a side wall), torn 0.86, polish 1, dust 0.05, dust_color, pattern none (`road`, `ribs`, `blocks`, `sidewall`, a list, or strokes of your own), axis short, grooves_from, groove_color, depth_mm 1.3 (0 with the original's normal), cracks 0.3 | film L* 17 to 21 at roughness 0.60, torn places L* 4 at 0.72, grooves L* 3 at 1.0 |
| wood_varnished | straight grain: growth bands, fine streaks, short pores, varnish | color, roughness 0.45, varnish 0.6, figure 0.4, streaks 0.35, fibers 0.22, tone 0.06, direction 0 | set `"direction": "grain"` on every real prop (needs grain_dir.png, which vtd_prop.py writes); degrees suit flat boxes only and break up on turned legs. The gloss is `roughness` pulled 0.55 x `varnish` toward 0.18 |
| wood_aged | old bare or oiled boards, clean: every board a little apart in tone, a cloudy drift along it, short open grain in color and relief, a satin polish and no varnish (rule 62) | color, roughness 0.52, boards 0.5, clouds 0.5, streaks 0.3, pores 0.4, direction 0 | set `"direction": "grain"` as above; oiled oak #72482a at 0.52, dry pine #9a7a55 at 0.7 |
| tree_bark | a trunk, a log, a branch, a stump: brown bark in plates with cracks along the limb, torn off down to streaked bare wood, grey weathered wood, black fungus crust, moss, lichen; everything follows the limb round its bends (rule 71) | color #65523a, wood_color #977550, roughness 0.77, plate 0.04 m, crack 0.002 m, bark_mm 3.5 (0 with the original's normal), bare 0.4 (0 a living tree), bare_where, follow 2.5, pale 0.05, pale_where, crust 0.06, crust_where, moss 0.12, moss_where, lichen 0.02, lichen_where, relief 1 (0 with the original's normal) | bark L* 34, bare wood 45, crust 16, bleached wood 60; roughness 0.77, a little duller where it is dark |
| concrete | pale even paste, soft undulation, blow holes in clusters | color, roughness 0.82, pores 0.7, cracks 0 | L* 57-60; relief 1:1 |
| stone_weathered | stone, cast stone and concrete after decades outdoors: open grain, pale where rain washes it and dark below, clouds of green algae and black crust that thin out grain by grain, dots of white and yellow lichen (rule 67) | color #9f9384, roughness 0.98, weather 1 (24 L* between a top and an underside), algae 0.35 and crust 0.25 (shares), algae_where, crust_where, follow 1 (4 to 8 to keep to a mask made from an original), lichen 0.02, relief 0.04 | L* 44 below to 68 above, olive a* -5 b* 22 where it is green; the condition sets algae, crust and lichen in a brief |
| wicker | woven strips of bamboo, cane, palm or bark: every piece that shows between two crossings has its own tone, streaks run along it, it dives under its neighbor into a darker gap (rule 69) | color #b38554, roughness 0.42, strip 0.01 m, pattern twill (plain, herringbone, basket), direction, turn, gap 0.06, uneven 0.4, pieces 1, dark 0.14 and pale 0.1 (shares of the pieces), specks 0.18, streaks 1, shade 0.8, relief 1; tone_from, specks_from, gaps_from, streaks_from for the masks of `vtd_reference.py pieces` | pale pieces 0.36, dark ones 0.5, gaps 0.5; strips stand out by 1 mm, fibers by 0.1 |
| cane_bound | a rim, handle or pole with a strip wound round it, turn after turn along lines you trace (rule 69) | color #cca875, wrap_color #744524, roughness 0.5, lines, every 0.008 m, cover 0.36, lean 1, flat true (the edge of a sheet; false for a pole), uneven 0.4, turns_from, relief 1 | each turn a small cord, a soft shade beside it |
| bronze | cast bronze with an aged skin: smooth brown metal, a dull and finely pitted grey-green patina in the hollows and in soft clouds over open faces, greener crumbs in it, golden metal where hands have rubbed it (rule 68) | color #40342d, roughness 0.21 (the bare metal), patina 0.5, patina_where, follow 1 (5 for a mask made from the original), patina_color, verdigris 0.2, verdigris_color, size 0.4, rubbed 0.03, rubbed_where (`line` points along the places hands reach), rubbed_color #81725c, black 0.08 | bare metal metallic 1, roughness 0.21; under the patina 0.25 and 0.38, with 5 to 7 times the fine relief; no scratches, no paint-like tint |
| steel_rusting | bare sheet steel that rusts away: dull blue-grey metal, rust in round spots with a smoother brown heart, a rough orange rim, a thin light line in it and a warm stain round it, their net once they have met, dark red fire scale at one end (rules 64, 65) | color, roughness 0.42, metallic 0.33, rust 0.35, rust_color, rim_color, line_color, size 0.024, rim 2.4 (mm), gather 1, burnt 0, burnt_color, burnt_zone, bare 0, bare_zone, gaps 0.09, rust_where, burnt_where | rust L* 48, chroma 32, roughness 0.55 to 0.77; `rust` is the share of the surface; the condition sets it in a brief |
| marble | polished stone, clean: warm grey white in soft clouds, a few blue-grey veins, tiny brown grains and pale crystals, a hard polish (rule 63) | color, roughness 0.22, clouds 0.5, veins 0.4, vein_size 0.16, vein_tint, grains 0.4 | L* 66, b* 7 when old; `veins` 0 for statuary marble, 1 for Carrara; black marble: a dark color and `vein_tint` over 1 |
| plaster_painted | wall paint over rounded bumps | color, roughness 0.7, texture 0.6 (0 smooth, 0.3 rolled, 1 stucco), cracks 0, specks 0 | roughness 0.6-0.9 |
| steel_galvanized | zinc: patches of 1-4 cm with their own gloss and grey, jagged, no line around | color, roughness 0.4, spangle 0.5, aging 0.1 | F0 linear ~0.5, roughness 0.3 (new duct) to 0.55 (bucket) |
| zinc_weathered | zinc after years outdoors: smooth blue-grey metal, chalky oxide in clouds of specks, brown-grey grime at the foot, on rims and in joints that thins out like a spray, small flakes (rule 66) | color #909397, roughness 0.28, metallic 0.74, bloom 0.4 (share of oxide), bloom_size 0.04, grime 0.15 (share), grime_color, grime_where, flakes 0.008 | oxide 5 L* paler and 0.6 rougher, grime L* 37 at roughness 1; the condition sets bloom, grime and flakes in a brief |
| copper | rose to brown metal, faint lines | color, roughness 0.26, tarnish 0.3, brushed 0.2, scratches 0.15, patina 0 | F0 polished (0.98, 0.82, 0.76) encoded |
| aluminum | pale satin metal, rolling lines | color, roughness 0.34, brushed 0.35, oxidation 0.1, scratches 0.15 | F0 linear ~0.9 |
| brass | aged brass: copper to beige drift, soft crumbs, pits, wiping lines, bright rims, verdigris in grooves (rule 48) | color, roughness 0.24, tone 0.5, tarnish 0.3, flecks 0.3, pits 0.25, polish 0.5, lines 0.35, dents 0.4, scratches 0.15, verdigris 0 | F0 linear (0.91, 0.78, 0.42) new; an old pot about #d2a374, roughness 0.19 |
| ceramic_glazed | glaze that changes with its thickness, haze with crisp flakes from above, optional second glaze, band, lip, drips, crawl, lustre, raw clay (rule 50) | color (the clean, calm tone), roughness 0.45, tone 0.35, rings 0.25, flow 0.3, pool 0.4, breaks 0.35, stains 0.4, flakes 0.25; bands, lip, reactive, drips, crawl, lustre, unglazed, grit 0 | relief 0.1; rough 0.3 on rims to 0.8 in hollows |
| terracotta | fired clay without a glaze, clean: warm red that drifts from firing, soft lumps, pits, level rings of the potter's fingers, strong where the object hides itself (rule 61) | color, roughness 0.7, firing 0.4, rings 0.5, ring_size 0.013, rings_inside 1, lumps 0.5, pits 0.3 | pot #9b604d (L* 47) at 0.51, its rim #a16a46 at 0.73; roof tiles 0.85; `rings` and `rings_inside` 0 for pressed or cast clay |
| leather | finished hide: smooth as it comes (`grain` 0.35: chairs, sofas, bags, shoes), up to the pebbled net of fine crevices round uneven cells, paler than a dark hide and darker than a light one; satin on the open faces, matte in the gaps (`sheltered`, by AO) (rule 52) | color, roughness 0.4, grain 0.35 (1 pebbled), grain_size 0.004, grain_stretch 1.8, crevice_tint 1, tone 0.3, sheltered 1; rubs, wrinkles, wear 0 | albedo #2b2420 (L* 15) on the ottoman, rough 0.36-0.44 open, 0.74 in gaps |
| fabric | woven cloth: one dye, matte, threads along the UV axes and nothing between them and the folds; matte and a shade darker where the object hides itself (`sheltered`) (rule 60) | color, roughness 0.8, thread 0.0008, pattern plain (twill, herringbone, basket), direction uv (grain), turn 0, ribs 0.6, weave 1, shade 0.6, uneven 0.4, two_tone 0, weft_color, tone 0.25, sheltered 0.75 | linen #968f85, cotton #848070, orange nylon #e4633f; rough 0.72-0.88, coated 0.5-0.6 |
| cardboard | kraft board: calm, warmer here and yellower there, fine fibres, tooth and faint flutes; folds, crushed and torn edges are wear layers (rule 51) | color, roughness 0.6, fiber 0.5, tone 0.4, corrugation 0.35; fade, scuffs, wrinkles, creases, peel, stains 0 | albedo about #a58d5f (L* 60), rough 0.56-0.62 |
| packing_tape | brown packing tape: a touch darker, warmer and glossier than its board, the paper showing through, folds, trapped air; also a plastic strap with wrinkles 0 (rule 51) | color, roughness 0.45, show 0.7, wrinkles 0.5, air 0.25 | #9b8562 at 0.41-0.49 |
