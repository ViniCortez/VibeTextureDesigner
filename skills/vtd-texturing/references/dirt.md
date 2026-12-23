# Dirt, dust, stains and mud

For every prop with dirt on it, whatever it is made of. Rules 1, 9, 16, 24, 27, 35, 37, 38, 41, 44, 46, 47.
This is what the owner has corrected most often, so check it first.

> "the original's dirt is much softer and placed where it makes sense; yours is spread at random and
> the dirt mask is still far too hard, I have said it many times" (Vini, 20/12, gaming console)

## Every mark has a cause (rules 9, 27, 47)

Before a dirt layer, say in one line what put it there: water, use, contact, a hand, dust that settled.
A mark without a cause goes. Then place it by that cause, never by a noise over a whole face.

| effect in the brief | where it goes by itself |
|---|---|
| `grime` | a thin line along the creases and a film in the deep corners |
| `rim_dirt` | rims and corners of faces that look up; the middle stays cleaner |
| `ground_dirt` | the lowest 30 % of the height, at most 35 cm |
| `dust` | a film on what lies open to the sky, thicker in corners; color only |
| `stains` | a few dried pools on top, thin runs from the edge above |
| `drips` | rusty runs below edges and chips, on steel |

- With a reference, copy the place: `"wear": {"grime": {"amount": 0.8, "where": {"up": [0.55, 0.8], "cavity": true}}}`. The LPG
  tank's grime sits on its shoulder, not in a low band (15/12). Check 8 compares the profile by height.
- On the console the lips of the openings are lighter, not darker (+1.3 L* where the occlusion is
  0.7-0.85): dust the cloth does not reach. Keep the open faces to one faint, even film and leave the rest calm. Do not add a
  noisy dust layer on top of what the builder already places in the gaps: two of them made the front look dirty at random.
- Its grey sides darken only under the lip of the shell: 1-4 L* below, 7-11 L* in the top fifth. A
  height band (`map:position` g, levels [0.8, 0.98]) broken by fine noise matched the profile (r 0.84); `smudges` over the whole side drew
  brown camouflage (r -0.9, rule 44).
- Corrosion pits come in patches, polished scuffs run in varied directions, scratches are lighter than
  the surface and faint: about half of what looks right on its own (rule 27).

## Tops: dirt at the rims, the middle rubbed lighter (rule 24)

Random cloudy stains on the rack's shelves were "completely wrong" (Vini, 16/12). Rims and inner corners
hold the dirt (8-9 L* darker on the original), things slid across keep the middle clean. Ground dirt
stays in the lowest 20-40 cm, stains are faint, and nothing is drawn that the photo does not show.
Check 18: the rim is darker than the middle, or at least not lighter.

## The fade: soft, and never a blur (rule 37)

> "dirt masks are too hard; they should often be softer, but that does not mean blurring them, or if
> you blur, the detail has to come back" (Vini, 17/12)

- On the original boots the mud fades over about 35 texels of a 2K map, with clumps and grain inside
  the fade. VTD's masks stopped within 2 to 6.
- Every dirt, dust and stain layer is softened by itself. The build uses the torn style: the edge frays
  into tongues, islands and crumbs, so the amount thins out instead of the strength. Its `width` is in
  pixels of a 2048 map: 10-12 for grime, drips and stains, 140 for rims, 64 for ground dirt; 96 when a
  layer names none. Wider where the real thing fades over centimeters.
- The recipe's `crisp` noise is added at 0.3 of its strength inside a fade; at full strength it was salt and pepper.
- Never soften with `blur` alone: it leaves 0.01-0.08 of the fine detail, where 0.12 is the least and the
  boots have 0.33.
- Keep a hard outline only where the real thing has one: splash dots, chalk writing, drips with a dried
  rim: `"edge": "crisp"`. Crisp is for dots and marks, not for areas (rule 46).
- A thin mask needs a narrow fade, or its lines swell into blotches: `"soften": {"style": "torn", "width": 10}`. The presets of thin
  lines do it by themselves; a layer of your own on `crease` or `map:curvature` does not. On the jerrycan the ribs' dirt
  had become dark smears centimeters wide.

## Creases: a faint thin line, not a filled groove (rules 29, 38)

> "the cavity dirt is placed wrong and far too marked; the original is much softer and correctly
> placed" (Vini, 18/12, jerrycan, with red lines along the foot of each stamped groove, the outline of the
> stamped square and the lower fold)

- On the original the dirt is a soft line, 10-12 texels wide at 2K, on the step where a groove wall meets
  the panel: both sides of each arm of the X and all round the square. It darkens the paint there by
  only 3-5 %.
- Blurred curvature or occlusion cannot draw it: once blurred, the groove floor is as concave as the
  crease, and the whole channel fills with dark blotches (floor 0.99-1.04 of the line; the crease
  source 0.06; the limit is 0.6).
- `grime` draws it (preset `cavity_dirt`). For a layer of your own drive it with the preset `creases`, not with
  the bare `crease` source, which also outlines wide bends: it put a row of smudges down every leg of
  the stool. Keep the opacity round 0.3-0.5.
- The line goes on all along the crease; noise makes it fainter here and there, it does not cut it. Cut to stretches with a torn edge it read as
  smudges above every rib of a drum, whose original has one soft band (23/12). So this fade tears little: `"tear": 0.35`.
- Keep the gloss of a crease line near that of the surface round it: a step in roughness shows as a bright line.
- Letters stamped beside a rib are not the rib. The old way to keep them clean (rule 29) was a curvature
  band ([0.488, 0.45] after a 3 px blur) whose thin shapes a second blur (10 px, levels [0.7, 0.95]) erased.
- Check 21 compares groove floor and line, check 22 how much the creases darken (0.4-2.5 times the
  reference's).

## Dirt is never a part, and never has a hard outline (rule 46)

- The console's compartment wall had a jagged dark outline because `ids` split one plastic from another
  through the original's dirt. An island now splits per texel only where the material class changes;
  VTD draws the dirt. A real two-tone part of one class needs its own mask.
- A small icon on a plate can come out of `ids` as a blob of another material. Cover it with a small part: the wrong
  region's mask and a `"position"` box (`eject_plate` in the console brief).
- Check 25: inside a UV island no one-texel step of 6 L* or 0.12 roughness where the original has none
  within 3 texels, at most 1 % of an island, and no long outline. The compartment wall had 3.3 %.

## Recess shading is shading (rules 16, 41)

- `"occlusion": 0.2` to 0.35 darkens deep recesses (up to 0.6 where the photo shows it). It is a smooth
  field: no crisp grain, no softening, and an occlusion map of 48 samples or more. It blends with
  `darken`: a plain fill of `#2b2724` had lightened and warmed the console's black plastic (#161616) by 2.2
  delta E in every recess.
- From 0.5 up it replaces the shelter tint of `exposure`; below that the two share the work.
- Mark the dark inside of vents and holes `"shading": true`; vent holes as dots take `"edge": "crisp"`.
- Undersides that nothing cleans: `"underside": true` (ceramic.md).

## Mud on footwear and small props (rule 35, rubber boots)

- It sits in the lowest 10-25 %: caked on the sole and toe, a low film fading out by about 30 %, a few
  dots. Many crisp pale spots read as chipped paint.
- Caked mud: a `height` source full at 0.06 and zero at 0.13, averaged with noise, then multiplied by a hard
  height cap at 0.12-0.18. An average alone lets the noise's peaks through, and pale flecks appear on
  the shaft. Raise it with a fill height of 0.52.
- Film: opacity 0.4, near the mud's color. Dry crust is lighter, wet core darker: give the mud a grain, a
  flat fill reads as plastic.
- Glossy rubber: dust at 0.15, no water stains; on gloss their matte spots read as pale blotches.
- Worked example: `examples/rubber_boots_mud`.

## A dirt pass over finished textures

The textures are fine and only have to get dirty: keep them as the base and add nothing but the dirt. In a brief:

```json
{"object": "old wooden bucket with iron hoops, muddy", "condition": "worn", "exposure": 0, "rest": false, "bevel": false,
 "parts": [{"name": "boards", "textures": "ref", "class": "wood"},
           {"name": "hoops", "textures": "ref", "class": "metal", "where": {"mask": "metal.png"}}],
 "wear": {"tarnish": 0, "fade": 0, "handling": 0, "edge_wear": 0, "chips": 0, "rust_edges": 0, "scratches": 0,
          "ground_dirt": 2, "grime": 1.5, "dust": 1.5}}
```

- `ref` is the folder with the finished maps (PNG, full path), in the mesh's own UVs: no `tile`, no `uv_rotate`. It gets no grain (rule 34).
- Those three switches leave it whole. With them every texel without dirt is the original's; `rest` smooths 11 % of its color and 19 % of
  its gloss, `exposure` tints it, and a `bevel` or `base_normal` adds relief to a normal map that has it already.
- **Metal is a part of its own.** One part of class `wood` or `plastic` over everything takes the metal away: the hoops became grey clay.
- Set all ageing to 0 and turn up what makes it dirty. Rubber boots need more than that: see the mud above.

For dirt with a source of its own write layers (`examples/dirty_stove`):

- Find the source in the original itself: its `basecolor.png` inverted and levelled, times an up-facing mask at the right height, finds a
  stove's hot plates. Nest the levelled image as the source, because ops run before invert and levels.
- Rings and crust round the heat, splatter thrown from it, grease run over the edges, a film where
  steam and fingers reach, grime where hands close, dust only a few centimeters above a mopped floor.
- Subtract the source from every layer round it, or the film paints over the plates.
- A film changes gloss more than color (opacity 0.15-0.2, near the base color). Big noise patches on a
  white surface read as camouflage, never as grease.
- `rim_dirt` on a cooktop: `"reach": 0.8` for a thin band (its highest useful value); 0.45 is for shelves. Glass gets its own film with
  `"rules": false`.
- In a recipe written by hand the base is `{"name": "original", "textures": "ref", "effect": "base"}`.
- With the clean and the dirty original, `vtd_check.py --ref <dirty> --ref-clean <clean>` compares the fade itself.
