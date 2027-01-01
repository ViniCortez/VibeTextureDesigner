# Leather and fabric

Classes and materials `leather` and `fabric`. Rule 52 (Poly Haven `Ottoman_01`, 22/12), rule 58 for folds, rule 60 for cloth, rule 76 for old leather, rule 79 for coated cloth and rope (last section).
Parameters: `library/materials/README.md`. Worked example: `examples/ottoman`.

```json
{"object": "leather ottoman", "condition": "light",
 "parts": [{"name": "leather", "material": "leather", "color": "#2d2623", "roughness": 0.4, "params": {"grain": 1.0, "grain_size": 0.005}},
           {"name": "bottom", "textures": "scan:plywood", "class": "wood", "tile": 1.8, "where": {"islands": [30]}}],
 "stitches": [{"islands": [2, 3, 4, 5], "inset_mm": 5, "along": ["x", "depth"], "color": "#7a6e68", "width_mm": 1.0, "roughness": 0.42}]}
```

## Smooth or pebbled? Look before you choose

Most leather is a finished, nearly smooth hide: chairs, most sofas, bags, belts, shoes. That is the material as it comes (`grain` 0.35): the net of
crevices can be felt and hardly seen. A pebbled hide is a choice, read it from the photo:

| in the photo | `"params"` |
|---|---|
| broad soft highlights, no pattern until you are a hand's width away | nothing, or `"grain": 0.2` for nappa and polished calf |
| highlights broken into fine sparkle, cells of 2-3 mm on a bag | `"grain": 0.6, "grain_size": 0.0025` |
| cells of 4-6 mm that show from across the room: tumbled upholstery (Ottoman_01) | `"grain": 1.0, "grain_size": 0.005` |

What makes a smooth hide leather is the rest: soft tone (`tone`), satin where it is used and matte in the gaps, and welts rubbed paler (`edge_wear`). The
full net on a dining chair whose original is smooth read as crackle glaze (23/12).

## The grain is a network of crevices

- **The grain is one connected net.** Rounded cells of uneven size, 4-5 mm, with fine crevices between them, longer along the
  pull of the hide. `pebble` draws it and `leather` uses it: `grain_size`, `grain_stretch`, `grain`. The crevices are paler than a dark hide and darker than a light one; the material works that out.
  They are cut with `depth_mm`, because relief made from height is two texels wide and looked like bark.
- Color detail under 9 texels is 2.4 L* on a hide of L* 15, and the large tone hardly moves (0.4 over 30
  texels). Big clouds of tone are wrong.
- Keep the crevices faint in color. A strong pale outline round every cell matched the statistics and still
  rendered as crackle glaze. So their color goes with the square of `grain`, the relief with `grain`.
- The relief is real but small: strongest at one texel, falling after. Too much at 2-8 texels looks like
  stone.

## Gloss follows use

The hide is 0.40 where it is seen, sat on and wiped, and 0.74 in the gaps between the tiers and under the
overhangs, with the same color. The material's `sheltered` layer does it, so the build does not add it
again. Check 30: sheltered minus open within 0.12 of the reference's (the plastic stand-in: 0.00
against +0.34). When the large gloss follows the shape more than the reference's (check 34), lower
`exposure`.

## A dark color in a photo is mostly sheen

Every non-metal adds a colorless sheen of 4-5 %, and on a dark hide that is most of the light. The original
(#2c2521) rendered as #433f3d; taking that color made the leather 14 delta E too light. `vtd_prop.py palette`
prints `albedo ~` for clusters under L* 45 (`--sheen`, default 0.03): #2d2623 here. The same holds for any black
plastic, rubber or cloth. Highlights of a dark satin surface stay under L* 72, so it is not matte.

## Folds and creases (rule 58)

A cushion has wide soft folds and side creases, and calm between them; in low light a hide without them
looks inflated. **Folds and rubs are wear**: wide soft folds, pale rubbed streaks and worn welts come from the wear layers
(`folds`, `edge_wear`). In photo-only mode they are plausible, not in the original's places. With the original's normal map they are
already in the base normal and stay off.

## Seams carry thread

- `"stitches"`: rows of dashed thread along island borders (`"islands"`, `"inset_mm"`, `"along"` for the long sides
  only) or across a panel (`"band"`). `"stitch_mm"` 6-7, `"gap_mm"` 3, `"width_mm"` 1.0.
- The thread is a grey #7a6e68 at roughness 0.42. A white one read as a decorative contrast stitch.
- Copying the seams of an original from its mask: the stitch is 2 texels wide, so narrow the mask (`"blur": 1.5`, `"levels": [0.72, 0.86]`), color
  it nearly black and cut it 6 mm deep. A wide one shows as a row of outlined boxes.
- Welts and piping rub paler (`edge_wear`).

## What is under the upholstery

A board is wood in a leather wrap: a wood scan for the board, and a leather part for the band round its edge with
`"where": {"islands": [30], "and": {"map": {"name": "island_edge", "above": 0.72}}}`. The build writes `island_edge.png` before
the parts, so a part can use it. Small feet are plastic or painted wood, not leather.

## Fabric (rule 60)

Material and class `fabric`. Measured on six real cloths: coated nylon, webbing, linen, upholstery, felt and cotton.

```json
{"object": "orange padded cloth", "condition": "worn",
 "parts": [{"name": "cloth", "material": "fabric", "color": "#e4633f", "roughness": 0.55, "params": {"thread": 0.0031, "ribs": 0.9, "weave": 0.4, "shade": 0.25}},
           {"name": "straps", "material": "fabric", "color": "#d8d4c6", "roughness": 0.95,
            "params": {"pattern": "herringbone", "direction": "grain", "thread": 0.0018, "weave": 1.3}, "where": {"islands": [9, 11]}}],
 "stitches": [{"points": [[0.94, 0.61, 0.63], [0.61, 0.62, 0.65]], "facing": "depth", "pull_mm": 6}]}
```

- **The threads are the relief.** Straight along the UV axes, because a cloth is cut flat, 2.6-4.6 texels apart on a 2K map, tilt 0.03-0.25 at
  one or two texels and almost none from there to the folds. General grain on top reads as leather or paper.
- **What to ask for:** `weave` 0.4 coated nylon, 1 linen, 1.3 webbing, 2-3 sacking. `pattern` `twill` for denim and caps, `herringbone` with
  `"direction": "grain"` for straps. `ribs` 0.9 tight, 0.3 loose. `shade` 0.25 dyed in the piece, 1.2 raw yarn.
- **Gloss:** raw cloth 0.72-0.88, coated 0.5-0.6. The sides that face each other, the folds and what lies under a strap were never wiped: 0.85,
  over a hand's width. The material does it (`sheltered`, on the form map `enclosed`).
- **Sun takes the chroma and leaves the lightness:** 66 at the seams, 55 in the middle of a panel, the same L*. The seams, where the
  cloth is double, keep the dye.
- **Damp** marks 9-14 % of an old one: 2.5 L* darker, rougher by 0.1, torn, never brown. Dirt is a darker, greyer cloth whose threads still
  show, not a film.
- **Seams between points:** `"points"` are read from a picture, 0-1 of the box as x, up, depth; `"facing"` is the side you read them from. A box
  round a strap's end needs three or four. `"closed": true` goes back to the first.
- **Quilted seams:** `"pull_mm"` (5-6 on padded cloth) draws the padding in, with short puckers. The mesh usually has part of the valley, so
  9 mm on top of it rendered as a black slit. The thread is laid in the bottom of the slit (`valley`), or it shows twice.
- Not there: pile, fur, lace, prints. Knitwear has a material of its own (next section). Scans for them, with `"class": "fabric"` (`scan:dirty_carpet` is 0.6 m wide, `scan:fabric_pattern_05` 0.5).

## Knitted cloth and dipped rubber (rule 73)

Sweaters, socks, beanies, scarves, cuffs: `knit`. Cloth with a coat of rubber (work gloves, tool grips, boots, dry bags): `rubber_dipped` over it. "Work gloves" gives both.

```json
{"object": "work gloves", "condition": "worn",
 "parts": [{"name": "cloth", "material": "knit", "color": "#4ba985", "roughness": 0.42,
            "params": {"pattern": "purl", "loop": 0.002, "direction": [0.3, -0.1, 0.95], "dust": 0.09, "mud": 0.03}},
           {"name": "cuff", "material": "knit", "color": "#4ba985", "roughness": 0.42, "params": {"pattern": "cord", "loop": 0.0023, "direction": [0.3, -0.1, 0.95]},
            "where": {"position": {"axis": "depth", "max": 0.25}}},
           {"name": "palm", "material": "rubber_dipped", "params": {"earth": 0.07}, "where": {"mask": "palm.png"}, "soak": true}]}
```

Measured on a used pair:

- **Loops, counted.** A row every 2.0 to 2.3 mm. The back of a glove shows the inside of the knit (`purl`): short bumps, each row half a stitch
  beside the last. The cuff is `cord`: a round cord on every row and thin zigzag yarn between them. The face of a sweater is `plain`, a stretching hem `rib`.
- **The holes make it.** Crowns L* 65, holes 31 to 37, soft at their rim by a texel. Without them it is a striped cloth. With the original's normal the relief is
  there and the holes are not: give their mask in `holes_from`, or it reads as pale and flat.
- **One way for the whole piece.** `direction` is where the columns run, as [x, up, depth]. Along UV, two halves of one sleeve met at a corner.
- **A thin coat.** Grid of 1.2 mm in the relief, 5 texels, felt only at one or two of them. Plain rubber with grain looks molded.
- **The border goes round the loops.** A coarse mask of the palm is enough. `"soak": true` moves its border by a loop or two: the coat fills the holes first and the
  crowns last. A clean line looks cut with scissors, a noisy one torn.
- **Earth is a net.** It is rubbed into the grooves and wiped off the threads: pale lines (L* 30 to 48, b* 8 to 15) round dark squares, in patches a centimeter wide that
  thin out, with hardly any film between. On the cloth it is crumbs on the crowns and round dried drops one loop wide.
- **Brown stains** sit in the forks of the fingers (1 % of the coat, L* 40, b* 17 to 23), where wet earth stayed. Pale hairs and curled scrapes cling to the rubber, in color only.
- **With the original's textures**: `knit` 0, `grid` 0, `holes_from`, `earth_where` and `stain_where` made from its color, `follow` 9.

## Old leather whose finish is gone

Material `leather_worn`, class leather: a ball, boots, a satchel, a saddle, a tool belt. `leather` with a worn condition stays a finished hide: one skin, satin, with a net of cells.

- **Measured on old sewn leather.** Hide L* 54, a* 9.6, b* 19.6; roughness 0.79 and only 0.78 to 0.82 anywhere, always duller where darker (`dull_dark`, `glossy_pale`). Do not give it glossy spots.
- **Panels.** Each is cut from another place of the hide: L* 1.9 apart (standard deviation) and a* 0.8, about as much as the clouds inside one. The material finds the panels by the grooves of the mesh
  (`"per": "panel"`), so no mask is needed; `panels` 0 for one hide.
- **Seams.** In half a millimeter from the groove 56 % is torn, at 2 mm 16 %, from 4 mm on nothing: lobes of 2 to 5 mm that hang together, L* 42.5, a* 10.7, b* 17. Some seams are torn all along,
  others not at all. Only the groove itself is dark (L* 40), broken every few millimeters by the thread.
- **Scuffs** (grunge `scuffs`): pale, 5 to 30 mm long, side by side, in color and a trace of gloss. Nothing of them in the normal.
- **Relief.** Fine tooth of 1 to 4 texels, a third of it left at 8; no cells. The lips of the seams are pulled in and frayed (`pull`), within 1.5 mm.
- **With the original's textures** `pull` 0, `tooth` 0.95 over a cleaned normal, and masks read from its color: `torn_where` (what is 4 L* darker than its surroundings and still red) with `follow` 12,
  `panel_tone` and `panel_hue` (the mean of each panel).
- **Boots, bags.** Darker `color` and a `torn_color` 10 L* under it, `scuffs` 0.6 on toes and corners, roughness 0.65 where it is greased now and then. Mud is a part or a layer of its own.

## Coated cloth that has worn, straps and rope (rule 79)

Tarpaulins, tents, boat covers, bags, hoses: `cloth_coated`. `fabric` is for raw cloth, `rubber_dipped` for the palm of a glove.

```json
{"object": "old round cover of coated canvas with straps and a rope", "condition": "worn",
 "parts": [{"name": "cover", "material": "cloth_coated", "params": {"color": [0.6, 0.07, 0.04], "direction": "bend", "print": 1, "print_where": {"source": "decal", "image": "words.png", "at": [0.5, 0.5, 0.9], "normal": [0, 0, 1], "size_m": 0.8, "depth_m": 0.1}}},
           {"name": "straps", "material": "cloth_coated", "color": "#767575", "params": {"worn": 0.3, "peel": 0, "crowns": 0.1, "covered": 0, "stain": 0.1, "weave": 0.55, "wrinkles": 1, "soft": 2.4}, "where": {"islands": [1, 2]}},
           {"name": "rope", "material": "rope", "params": {"strands": 6, "lay": 0.0038}, "where": {"islands": [3]}}],
 "stitches": [{"islands": [4, 5], "inset_mm": 1.5, "pull_mm": 3.5}, {"islands": [1, 2], "inset_mm": 7, "pull_mm": 2}]}
```

Measured on red coated canvas:

- **One line of color.** From the full red (L* 31, a* 53, b* 40) to the worn cloth (L* 61, a* 10, b* 2); half of it has gone a quarter of the way, a tenth half of it. Chroma spans 33, and a quarter of that lies within 3 mm.
- **The threads first.** In the deep red a thin pale grid, 3.8 mm wide, broken, each thread with a strength of its own. It follows the cut: along the bow of a ring, so `"direction": "bend"`. On the threads the color goes only
  part of the way (`thin_color`), in the clouds all of it (`worn_color`).
- **Gloss is another map.** 0.31 nearly everywhere, 0.5 in a few torn patches that do not follow the pale ones.
- **Beside a strap** it is 5 L* darker for 2 cm (`covered`); under it, rubbed to the cloth (`under`), which nobody sees unless the strap slips.
- **Seams** draw the cloth in, with short puckers across them: `"stitches"` with `pull_mm` 3.5 along the borders of the islands.
- **Straps** are the same skin in grey, crushed: folds of 1 to 3 cm and short creases, tilt 0.35 in the middle (`wrinkles` 1). Two rows of stitches along each side, dark soft stains.
- **Rope.** A groove every 8 texels at a slant, 35 L* darker than the strand; `strands` is how many grooves one turn meets and sets the slant. The UVs cut it open, and whole strands make the cut close.
- **With the original's textures**: `follow` 9, `soft` 7, `worn_where` from its color blurred by no more than 0.6 texel, which carries the grid, so `crowns` 0.3; `dull_where` from its roughness; `weave`, `creases` and `wrinkles` 0, because its normal has them.
