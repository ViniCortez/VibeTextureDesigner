# Procedural material library

Each `<id>.json` is a layer stack (fills blended through noise/grunge masks) that
`tools/layer_composite.py` composites into basecolor, roughness, metallic and height; the normal is
derived from the height. Use one as a recipe layer:
`{"name": "frame", "material": "steel_painted", "params": {"color": [0.1, 0.3, 0.2]}}`.

Colors are sRGB-encoded (the PNG convention). Metal reflectance is given as linear F0 from published
tables and stored encoded (linear 0.56 -> 0.77). Non-metal albedo stays inside sRGB 30-240.
Every material also has a `seed` param. Noise masks are placed on the 0-1 position map, so their
feature size scales with the object's `bbox_size`; the values are tuned for objects around 0.5-1 m.
Preview any of them with `python tools/material_sheet.py <id> [--crop 0.3]`.

| id | look | main params | physical values |
|---|---|---|---|
| steel_bare | brushed/machined steel, polish clouds, fine scratches | color, roughness 0.28, brushed 0.6 | F0 linear 0.56-0.58, metallic 1, rough 0.2-0.5 |
| steel_painted | glossy enamel, orange peel; optional built-in chips and edge wear | color, roughness 0.38, wear 0 (0..1) | paint metallic 0 rough 0.24-0.51; chips steel metallic 1 rough 0.42 |
| steel_galvanized | zinc spangle crystals, oxide haze, clustered pits | color, roughness 0.38, aging 0.4 | zinc F0 ~0.6 linear, metallic 0.94-1, rough 0.27-0.64 |
| iron_rusted | orange-brown rust, dark scale, pits, metal flecks | color, roughness 0.82, bare_metal 0.5 | non-metal, rough 0.55-0.94, flecks metallic 1 |
| aluminum | bright mill finish, rolling lines, oxide haze | color, roughness 0.3, oxidation 0.3 | F0 linear 0.91, metallic 1, rough 0.29-0.5 |
| copper | warm metal, tarnish, verdigris patina | color, roughness 0.26, patina 0.4 | F0 linear (0.95, 0.64, 0.54), rough 0.2-0.62 |
| brass | aged brass: two-tone warm/pale mottle, fine tarnish, short oxidation flecks, faint scratches, optional verdigris in creases (rule 48) | color, roughness 0.24, tarnish 0.3, tone 0.35, flecks 0.5, scratches 0.25, verdigris 0 | F0 linear (0.91, 0.78, 0.42) by default; aged pink-beige brass is about #c59368 |
| ceramic_glazed | glazed stoneware or earthenware aged by gravity: fine vertical runs, pooling in steps, paler breaks on rims, throwing rings, grey-olive stains from above (per-part height), crazing, iron specks, optional metallic lustre (rule 50) | color, roughness 0.45, flow 0.5, pool 0.4, breaks 0.35, rings 0.25, stains 0.4, stain_low 0.15, stain_high 0.8, lustre 0, unglazed 0, grit 0 | glaze relief 0.1 (glass), rough 0.15-0.75; lustre metallic 0.25-0.55 |
| leather | finished hide: a network of paler, rougher crevices between slightly raised cells (`pebble` grunge), satin on the open faces and matte in the gaps (`sheltered`, by AO), soft creases a touch darker, welts rubbed paler (rule 52) | color, roughness 0.4, grain 1, grain_size 0.004, crevice_tint 1.5, sheltered 1, wrinkles 0.4, wear 0.25, rubs 0.3 | albedo #2b2420 (L* 15) on the ottoman, rough 0.36-0.44 open, 0.74 in gaps |
| rubber | molded matte black rubber, worn smooth and dusty patches | color, roughness 0.82, wear 0.5 | albedo ~sRGB 33, rough 0.66-0.86 |
| plastic | molded polymer, gloss variation, scuffs | color, roughness 0.32, scuffs 0.5 | albedo sRGB 51-158, rough 0.19-0.62 |
| concrete | cast concrete, mottling, aggregate, pores, hairline cracks | color, pores 0.8, cracks 0.5 | albedo ~sRGB 130, rough 0.78-0.97 |
| plaster_painted | satin paint on plaster, roller stipple, uneven sheen | color, roughness 0.62, texture 0.8 | albedo ~sRGB 195, rough 0.43-0.76 |
| cardboard | kraft board: fine paper mottle, fibre flecks and texel grain (no big clouds), faded tops, crushed paler edges, darker folds, wrinkles, optional torn liner and water marks (rule 51) | color, roughness 0.6, fiber 0.5, tone 0.3, fade 0.5, scuffs 0.6, creases 0.4, wrinkles 0.5, peel 0, stains 0, corrugation 0.35 | albedo ~#a58d5f (L* 60), rough 0.56-0.62 |
| packing_tape | brown packing tape on board: a touch darker and glossier, the board's cockle showing through, wrinkles, trapped air; also a plastic strap with wrinkles 0 (rule 51) | color, roughness 0.45, show 0.7, wrinkles 0.5, air 0.25 | #9b8562 at 0.41-0.49 |
