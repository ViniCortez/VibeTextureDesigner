# Painted metal

Enamel, powder coat and car paint over steel. Class `paint`, material `steel_painted`. Rules 4, 5, 20, 21, 23, 25,
26, 28, 30, 39, 56. Dirt is in dirt.md, paint on wood in wood.md.

```json
{"object": "used green steel jerrycan", "condition": "used",
 "parts": [{"name": "body", "material": "steel_painted", "color": "#3f5a38", "roughness": 0.45}]}
```

`steel_painted` is clean factory enamel: one color, a faint orange peel (`orange_peel` 0.3; 0 flat, 1 thick powder
coat), gloss within 0.06 of `roughness`. Everything old comes from the condition: aged grain, shelter and touch,
rubbed edges, chips, scratches, dirt.

## Chips: torn paint, a small share, a soft neighborhood (rules 4, 56)

Measured on Poly Haven originals (tool chest and welding cart, five panels; ring profiles round the metal):

- **How much.** Chips cover 0.7-2.8 % of real painted metal. Most are crumbs of 2-3 mm; half of the
  chipped area is in chips over 3.5-12 mm, the largest are 6-35 mm. They sit in clusters and scrapes, often
  away from the edges. `chips` draws 0.8 % when used, 2.5 % worn, 6 % heavy; a number in `"wear"`
  multiplies that. The stack before December painted 8.7 % of a used can in brown slabs up to 63 mm.
- **Outline.** Ragged at every size, with islands of paint left inside. Round grunge spots read as
  stickers. The amount is cut from a noise with crumbs of every size (`dissolve`), pulled to edges, corners
  and the foot.
- **A transition, not a cut.** Metallic fades over 2-10 mm past the chip as grains of metal in crumbling
  paint; the paint within 5-15 mm is darker and greyer, sometimes rougher. That is the `halo` of the
  default chips. Two keys go further: `"halo": {"fringe": 0.5, "granular": true}`. A blur instead of grains reads
  as a smudge.
- **A small step.** The slope at the chip's edge is about twice the flat paint's: `"height_offset": -0.006`, never
  a carved trench.
- **What shows is mid grey** (#79736a, roughness 0.45, metallic 0.4-0.9). Under paint chipped long ago the
  steel is dark and dull, brown-grey at metallic 0.3-0.5: read it from the photo and give the chips a
  darker `steel_bare`, or let `rust_edges` fill them.
- `"substrate"` names what is under the paint when it is not steel (rule 32).

**Damage comes from the reference (rule 5).** The TV once got rust it never had. Copy each effect from what
the photo shows, effect by effect; a rusty prop is not a rule for the next one. Rust blooms on open
faces (`rust_spots`) are a strong statement: leave them out unless the reference has them.

## A used enamel is even, and marked (rules 27, 53, 58)

Measured on a used blue steel drum (barrel_03, 23/12), which came out as felt with a few chips:

- Its color is flat over a hand's width: 0.12 L* in patches of 2 to 5 cm, where an old can has 0.5. Only the finest grain and the gloss are those
  of used paint. The condition does it (`aging` in `library/conditions.json`); `"mottle"` on the part turns the patches further down or up.
- What makes it used is small marks. `scratches`: clusters of short ones side by side, 5 to 16 mm long, three quarters of them level
  because things slid past, pale grey where they reach the steel (0.2 % of the wall is over 20 L* paler), and a few long ones that cross.
- `rub_marks`: thin pale films in lacy patches, 3 L* paler, on 1 to 2 % of the wall, and brown smears that run level, 1 L* darker and warmer.
- Both are in color and gloss only. More of them: `"wear": {"scratches": 2, "rub_marks": 1.5}`. An amount grows in area first, then in strength, and
  the build says where it stops.

## Edges: thin, broken, subtle (rules 23, 25)

> "edges always too marked, a uniform line with no breakup" (Vini, 16/12, worn metal rack)

- `edge_wear` rubs 3.5 % of the surface when used (6.3 % worn, 9 % heavy) and leaves half of the edges alone
  (`gaps` 0.5). It thins into crumbs beside the edge and stays off sheltered ones. Rubbed paint is a little
  paler and greyer, not white.
- Check 16 wants at least a quarter of the convex edges bare of wear, check 17 a jump from face to edge near
  the reference's.
- Painted angle iron wears to bare steel along its folds, and bolts are bare (rule 20). On the rack the
  original's frame is even green with thin crisp lines of steel on the folds. VTD's second version hit the
  "worn share" number with round chips and wide edge wear, and the first, photo-only one was the better
  picture. Draw the shape: a thin layer on `map:curvature` levels [0.55, 0.72], broken, and accept the worse
  number (rule 25).

## Gloss (rules 26, 30, 54)

- Read it from the photo's highlights: soft = satin, 0.4-0.6; sharp = glossy, 0.1-0.35; none = matte, 0.7 and more, and even,
  but only where the same photo has highlights on something else. A soft light has none: a barrel of 0.36 looked matte in it.
  `palette` prints this hint per color, and says when it cannot tell.
- New and matte paint is even. The rack's paint spreads over 0.06-0.09 (10-90 %).
- Paint aged outdoors is not: one face of the jerrycan runs from 0.34 to 0.88 (5-95 %), at the scale of
  centimeters. Exposure (sheltered rough, rubbed smooth) and the aged grain carry most of it. If check
  10 still says "too even", add two `adjust` layers, roughness -0.28 and +0.25, on fine `mottle` masks (scale
  0.12-0.15). A large mottle (0.5) makes clouds that read as blur.

## Surface: crisp and never flat (rules 2, 3, 21, 53)

- Paint, plastic and metal of the originals carry their relief and gloss from texel to texel, and their
  color too: 0.4-2.8 (x100) on 13 originals. Until 22/12 this page said color has almost none, and the
  limit that came from it kept every photo-only texture soft. The grain is now measured (`paint_new`,
  `paint_aged` in `library/spectra.json`).
- A blurred speckle puts the relief at 2-8 texels, which reads as orange peel, blur and low-res (Vini, 15/12).
- Old paint is still nearly flat in the normal map (the rack: fine relief 0.13 on the paint, 0.62 on
  bare shelves). Its life is in color and gloss.
- `"finish"` scales the grain's relief: `smooth` (ammo can and TV, 0.1-0.3 measured), `satin` (cart tubes, 1.0),
  `textured` (fire alarm and LPG tank, 1.8-3.3), `rough`, or a number. In a photo a crisp, unbroken highlight is
  smooth; one broken into fine sparkle is textured.

## Enamel that ages without reaching the steel (rule 28, jerrycan)

- No bare metal at all: `"wear": {"chips": 0}`. It ages with clusters of fine rust flecks and flat rust stains in
  the paint, dark lines in the pressed ribs and welded seams, and pale chalky scuffs.
- Rust that blooms under intact paint is a flat stain: the original's flecks have the relief of the paint
  round them (1.01), its crusted groove rust 1.32 times that. Check 6 asks for the reference's.
- Pits go down: a `pitting` detail with a positive height stood up as pimples.

## Pale spots: as many as the original, and where it has them (rule 39, jerrycan)

> "you added many more white, pale spots than the original, and placed them completely wrong; you
> don't seem to analyse the final renders well" (Vini, 18/12)

- On the original they are rare and crisp: about 0.8 % of the paint in small chalky flecks, 2-3 % in soft pale
  areas, on the rims, the panel borders and the side strips. The open panels vary only in fine grain. None
  on the lowest fifth or on faces that look down.
- Aged outdoor paint is glossy, saturated paint under a torn matte film, not an even dull red. Draw the film twice from one
  noise (patches of 30 cm): a soft layer, and a `dissolve` of crisp flakes (share 0.3, 4-5 mm) that gathers in sheltered
  places. Gloss follows it: 0.42 clean, 0.9 on the film.
- Pale marks are scuffs: one patch mask (noise of 11 cm, levels [0.62, 0.8]) times the outer part of the panel
  (`map:island_edge`, levels [0.15, 0.55]) times walls, away from shelter. Under it a faint haze, in it a `dissolve` of 3-6 mm
  flecks (share 0.3 %). Never `scratches` for chalk: in the render they are white dashes along the edges. No height on rust or
  dirt flecks: they become pimples.
- **A pale cloud is often clean paint between two dark smears.** 5.5 % of the can was pale, most of it because the rib
  dirt had no narrow `soften` and spread centimeters over the panels. With `"soften": {"style": "torn", "width": 8}` on the ribs
  1.9 % were left (original 2.5 %). So look at what is dark round a cloud before you turn the pale layer down.
- Try other seeds for the patch mask and keep the one whose patches lie where the original's do.
- Checks 23 and 24 count pale, dark, glossy and dull spots per region. They cannot see everything: open the
  review's boards before you call it done.
