# Look, then measure

Open this when you judge a result, when a check fails, or before you change a material, mask or rule.
Rules 22, 25, 39, 54, 55, 57, 58 and all the check numbers.

> "you don't seem to analyse the final renders well" (Vini, 18/12)

## The order

1. **The pictures.** `vtd_compare.py review` (skill `vtd-render-compare`): `worst_places.jpg`, `low_light.jpg`, `all_sides.jpg` first, the
   original beside or above. Without an original: `render_preview.py` with `--hdri neutral --low-light hero`. Ask three
   things: where does my eye stop, what has no cause, what is missing?
2. **What the eye sees, in numbers.** `vtd_look.py <ref> <tex> <maps_ref> --board <dir>`.
3. **The rules.** `vtd_check.py <recipe> <tex> --ref <ref>`.
4. Change one thing, and look again. A number that gets better while the picture gets worse is wrong (rule 25).

Work at 2048. A smaller texture is enlarged for the measuring and can fail for that alone. `--size 512` measures it as it is, for a
quick look: distances are counted in texels of a 2048 map at every size, but fine grain is not there to be judged.

## vtd_look: 100 = the original, 0 = every part filled flat

- **character**: is it the same kind of surface, wherever the marks are? Read it in both modes. Below 0 is
  worse than drawing nothing.
- **match**: are the marks where the original's are? Only for original textures: a photo cannot tell where
  every stain sits.
- `points lost` says which column to work on: `part` (a whole region off), `by place` (shelter, edges, creases, sides, height),
  `large tone`, `detail` (which scale, or the wrong kind: lines, cells, noise), `busy/calm`.
- `detail, times the original at 1 2 4 ... 128 texels`: 0.4 on the left is blurred or missing grain, over 1.5 on
  the left is salt, over 1.5 on the right is clouds.
- The weighted score of `vtd_reference.py compare` is kept only as the history of older rounds. It weighs
  medians: noise with the right histogram scores 0 and a flat fill beats a good texture (rule 57). The ottoman
  scored a near-perfect 3.8 there and kept 22 of 100 here.

## vtd_check: what holds which rule

Composite with `--save-masks`. Missing masks or maps fail. **Read the `--` lines**: they say what was not checked
and why. `--only 32` runs one check while you fix it (every number can be run alone, and says so when it finds nothing to judge),
`--all` shows what passed. Run all of them before you report.
Several checks print two lines (a level and a spread, a recipe and a map).

| check | fails when | rule | try first |
|---|---|---|---|
| 0 | a part's base layer covers nothing | 40 | its `where`, a later part that took it all, a layer that picks it by class |
| 1 | a mask or map is missing, or roughness or metallic is white everywhere | 11 | `--save-masks`; fetch the map again |
| 2 | a scratch, film or dirt layer has relief, in the recipe, in a library material, or in the normal map (over 1.25 times what is round it, unless the original is rougher there too) | 1, 59 | remove its `height`; on a clean surface it can be a crease under the film |
| 3 | relief at 2-8 texels over 1.6 times the reference's (none: over 2.3 times its own finest); color per texel over 2.5 times (none: over 3.0 x100) | 2, 3 | `"relief"` or `"finish"` down; no blur on anything with a height |
| 4 | a metal part's mean metallic is under 0.5 (only without a reference map) | 7 | dirt that is too opaque; `"class": "metal"` on oxidised steel belongs to check 14 |
| 5 | an effect set to 0 still shows, or rust over 1.5 times the reference's plus 1 % | 5, 56 | `"wear": {"rust_edges": 0}`, or a smaller number |
| 6 | rust is not rougher in relief than what is round it, or below the reference's ratio | 6, 28 | `"effect_relief": {"rust": 1.4}`; a stain without rust belongs to `stains` |
| 7 | glass has one even gloss, or its edge is not duller where the reference's is | 8 | `imperfections`: `edge_dust`, `smudges` |
| 8 | darkening by height follows the reference less than 0.3 | 9, 36, 44 | `where` of the effect: `up`, `cavity` |
| 9 | a part's color is over 6 delta E off | 10 | the clean color from the calm area; how much of the part the dirt covers |
| 10 | roughness median off by over 0.08; its 10-90 % spread under half or over 1.6 times the reference's | 13, 30, 43 | `roughness`; then `exposure`, then patches of the material |
| 11 | colored print under 60 % of the reference's | 14 | a missing or too small decal |
| 12 | relief at 2-8 texels under 40 % of the reference's | 15, 58 | `--bevel-radius`, `base_normal`, decal `height`, `creases` and `wrinkles` |
| 13 | the occlusion layer has grain or lightens | 16, 41 | `"shading": true`, blend `darken`, no `crisp` |
| 14 | metallic median off by over 0.15, share of metal texels off, or its light end over 8 L* off | 19, 42 | `metallic` on the part; polished and dull metal as two parts |
| 15 | the calmest places have lost their grain, or the marks are as many everywhere | 22, 55 | `rest` too strong, something blurred; or fewer marks, gathered |
| 16 | under a quarter of the convex edges is bare, or the wear is even along them | 23 | `gaps` up, `share` down |
| 17 | the jump from face to edge is over 1.4 times the reference's plus 1 L* (none: over 6 must be broken, never over 20) | 23 | less `edge_wear`, a color nearer the paint |
| 18 | the rims of faces that look up are lighter than their middle | 24 | `rim_dirt` up, `stains` down |
| 19 | dirt stops within 10 texels at 2K | 37 | `soften` width up; `"edge": "crisp"` only for dots and marks |
| 20 | the fade has no detail left (under 0.12) | 37 | a blur on the mask |
| 21 | the groove floor carries over 0.6 of what its crease carries | 38 | preset `creases` instead of an occlusion band |
| 22 | creases darken outside 0.4-2.5 times the reference | 38 | opacity of `grime` |
| 23 | over half of a kind of spot sits where the reference has none | 39, 47 | the place of the marks, not their number |
| 24 | spots per region outside 0.5-2 times the reference's | 39 | that region: rims, creases, cavities, open panels |
| 25 | hard one-texel steps the reference lacks, over 1 % of an island or long; an island whose original is specks all over (steps on 10 % of it) is judged by their number (1.6 times) | 46, 66 | a fill with a hard mask, a part cut through dirt, a mask with levels too close |
| 26 | the gutter of a non-metal part carries metal | 48 | bake `island`, build again |
| 27 | inside minus outside lightness off by over 6 L* | 49 | `interior` color or amount; `--ao-far` |
| 28 | color detail runs another way than the reference's (off by over 0.15) | 50 | direction of streaks, brushing, throwing rings |
| 29 | color detail under 9 texels below 0.6 of the reference's | 51, 53 | a missing grain, a blur, too large a noise |
| 30 | sheltered minus open roughness off by over 0.12 | 52, 54 | `exposure` `shelter`, or the material's own |
| 31 | single texels stand out: over twice the reference's (none: over 0.6 % of a part) | 3, 48 | per-texel noise, crisp dots, "ants" |
| 32 | slope at 1-2 texels outside 0.5-1.5 times the reference's | 2, 53 | `finish`; the grain's `normal` amount |
| 33 | without a reference: a part does not change from texel to texel | 53 | a flat fill without grain |
| 54 | each part of leather whose original is worn along the seams (over 5 % of the strip 0.6 to 3 mm from the mesh's grooves is 6 L* darker than the open hide): the build has under 0.4 or over 2.5 times as much there, or its hue is over 2.5 off (torn grain +1.1 a*, -2.4 b* from the hide; a grime layer -3.0 a*) | 76 | `torn` and `torn_color` of `leather_worn`; no grime over it |
| 55 | all parts that are paint on stone (`concrete_painted`, `plaster_painted`), where the original's coat has gone somewhere (under 90 % left at one of five heights): the share still in the coat's color is over 0.15 apart, averaged over the five | 77 | `concrete_painted` with `bare`, `bare_where`; not chips or dirt on a wall paint |
| 56 | all plastic parts, where the original's gloss lies over 0.4 apart (15 to 85 %): a build reaches under 0.6 of that, or its dull share is over 0.15 off, averaged over five heights | 78 | `plastic_aged` with `mud`, `mud_where`; not more `scuffs` or dirt layers on `plastic` |
| 57 | each cloth part whose original spans 14 or more in chroma (10 to 90 %), out of what a strap covers: a build spans under 0.6 of that, or under 0.55 of it within 3 mm | 79 | `cloth_coated` in place of `fabric`; more `worn`, `wear`, `crowns` |
| 58 | each part of bare wood whose original runs from pale to dark (25 L* from 5 to 95 %) and is more colored in between (chroma 3 or more above the straight line from one end to the other): a build spans under 0.6 of that lightness, or has under 0.4 of that extra color | 80 | `wood_oiled` with `soak`, `amber`, `gold`; not a brown dirt over pale wood |
| 34 | large tone of color or gloss follows height, shelter, edges and sides under half as much as the reference's, or spreads over 1.6 times | 47, 54 | `exposure`; clouds that hide the shape |
| 35 | lines in the normal map that the reference does not have, over 1 % of a part | 1 | a scratch with height, a broken bevel bake |
| 36 | without a reference: soft blobs of 16-64 texels without fine detail in them, on more of a part than its class allows (paint 55 %, plastic 53, metal 45, cast iron 40, leather 60; originals 0-44) | 47 | what draws large patches: `mottle`, `exposure`, a stain with one size of noise. A cause for each mark |
| 37 | without a reference: long, straight, pale strokes on over 0.3 % of paint, 0.5 % of plastic or leather | 27 | `scratches` of today; a grunge of your own with shorter, fainter marks |
| 38 | under 30 % of the fine relief of a cloth lies on threads at one regular distance (or half of the reference's share) | 60 | `"material": "fabric"`; `weave` up; `thread` at the size of the original |
| 39 | on the parts of the class clay the gloss follows the red of the clay by less than 0.3 (or 0.7 of the reference's) | 61 | `"material": "terracotta"`; stains as tints that also change the roughness, never a dark fill |
| 40 | old bare wood where something nearly touches it (AO under 0.65) is less than 4 L* darker or 0.1 rougher than the open wood, or greyer for its lightness (under 0.95 of its color) | 62 | `"material": "wood_aged"`; no dirt fill over it; bake the occlusion at 0.05-0.1 m |
| 41 | polished stone where it is sheltered (AO under 0.65) is less than 3 L* darker or 0.05 rougher than the open stone, or not warmer (under 1.2 times as colored for its lightness) | 63 | `"material": "marble"`; no dirt fill over it; bake the occlusion at 0.05-0.1 m |
| 42 | rust on bare sheet whose gloss does not follow its color (rough where it is orange, smoother where it is brown: a correlation of 0.4, or 0.6 of the original's), or that is over 2 times as bumpy as the steel round it | 64 | `"material": "steel_rusting"`; no `iron_rusted` on thin sheet |
| 43 | a side of a border that does not change at 2-4 texels from it (2048 map) where the original's does: under a quarter of its fade towards the other tone, or, on metal, under 0.35 of its line (rust 1.5-6.8 in L\*a\*b\*) | 65 | `band_mm` on the layer's mask (recipe.md); `python tools/vtd_border.py ref maps_ref --result textures` shows both sides in millimeters |
| 44 | on metal and paint, where at least 0.35 of the original's marks lie between its two tones (over 12 texels) with specks of 0.12 or more there: under 0.6 times either | 66 | `"shape": "spray"`, a wider `soft`, `specks` |
| 45 | on stone whose original is 10 L* paler where it sees the sky than where it does not, and drifts in hue by 2.5 or more over 24 texels: under half of either | 67 | `stone_weathered`; its `weather`, `algae` and `crust` |
| 46 | on metal whose original is covered in places (metallic under 0.45) and bare in others (over 0.85), the covered ones duller by 0.05 and with 1.5x the fine relief: under half of either, or hardly any of one of the two | 68 | `bronze`; its `patina` and `rubbed` |
| 47 | on parts whose original is cut up by sharp grooves (0.115 and more; woven strips lay at 0.12 to 0.22, fourteen other props at 0.11 and less; cloth is left out) and whose color steps 1.15 times as much across them as elsewhere: under half of either | 69 | `wicker` with the right `strip`; with the original's normal, the masks of `vtd_reference.py pieces` |
| 48 | the whole object, where 20 % or more of the fine change of the original's color or gloss comes back a whole number of times round the shortest axis (0.28 and 0.63 on a tread; 0.00 to 0.09 on sixteen other props): under half of the original's share (never more than 20 % asked) | 70 | `rubber_aged` with a `pattern`, or a mask `molded`; with the original's normal a mask of its grooves in `grooves_from` |
| 49 | each part of the class wood on an object at least 4 times as long as thick, where 56 % or more of the original's color detail changes across the limb (50 % = no direction; an old trunk 63 %): under half of the original's lead over 50 % | 71 | `tree_bark`, or `"direction": "limb"` on the grunges, dissolves and spectra of the part |
| 50 | each part of the class stone whose original is broken (bends by 0.062 a texel or more at 1024): the sharpest tenth of its texels holds less of all bending than halfway from even noise (19.6 %) to the original (broken rock 25 %) | 72 | `rock`, or the grunge `fracture` in the relief instead of noise; in a photo's version the chips lie elsewhere, their edges count |
| 51 | each part of the class rubber or plastic whose original has a grid in its fine relief (30 % of it and more on two crossing lines; a dipped palm 48 %, thirteen other surfaces 20 % and less): under half of the original's share | 73 | `rubber_dipped`, or the grunge `weave` in the relief of what coats a cloth |
| 52 | each part of the class paper with a brown stain and white left (3 % of each): what lies halfway between them in lightness is less than 4 b* yellower than a plain mix of the two would be, or than half of the original's lead (an old label 16) | 74 | `stain` of `paper_label`, or rings of `band_mm` round the mask of a stain: orange, then yellow |
| 53 | each part of the class paint (gilding too) whose original is 4 L* or more lighter or darker on what stands proud (curvature over 0.58) than on its flats: the build goes less than 40 % of that way, or the other way (worn gilding -8.7; made as chipped paint +0.8) | 75 | the wear layer's color, or a material that wears that way (`gilding`, `bronze`) |

- Checks 23 and 24 leave out a kind of spot that covers over 8 % of the original: there it is the pattern and not a mark.
- Crisp marks inside a library material are saved as `masks/<layer>.marks.png`; check 25 leaves them to the spot checks.
- Known faults of the checks themselves are in SKILL.md, "Known limits".

## What the numbers cannot see

- Random soft clouds pass on originals that are blotchy themselves (four of seven props), a lost shade per
  face on most. Both show in `low_light.jpg`.
- Relief of the right strength and the wrong shape: a cardboard covered in small bumps had the energy of
  the original's creases and read as felt (rule 58).
- Without a reference the checks only find faults they know. A blur passed on three of seven props. Clouds and strokes cannot
  be told from varnished or painted wood and glaze: a `--` line says so.
- Neutral light makes bare metal look like clay on both sides. Judge metal in low light.

## What originals measure (13 Poly Haven props, 2K)

- **Detail.** About the same strength at every size from 1 to 100 texels: 0.4-1.7 L* per octave. It
  changes per texel in color too. It is stored in `library/spectra.json` and `library/microsurface.json`.
- **Shelter.** Sheltered places are 4-15 L* darker and 0.12-0.35 rougher than open ones; metal hardly rougher.
  Faces that look up are glossier or equal, never rougher (so dust is color only). The foot: roughness +0.04
  to +0.22, 2-7 L* darker.
- **Shape.** The large tone follows height, shelter, edges and sides for 30-66 %.
- **Color** drifts along its own hue, and hardly across it.
- **Chips** 0.7-2.8 % of the paint, half of their area in pieces of 3.5-12 mm.
- **Calm places** keep 53-87 % of the usual grain.
- The 13 props measured against themselves pass every check. Of 26 originals without a reference, 23 pass; a rusted trash can
  fails 3 and 4, a rusty manhole cover 4, a tool chest 3.

## Do not break what works

After any change to a material, mask, preset, rule or the compositor:
`python tools/vtd_regress.py [prop] [--size 2048]`. It builds the 11 briefs of seven trained props and prints what
moved against the stored numbers. `--accept` stores new ones, once you have looked. A prop marked `new` has no stored numbers at that size
yet, and the last line says that nothing is known about it. Then run the related tests.

## Where the trained props stand

Built by `vtd_regress.py --size 2048` on 23/12; the same numbers are in `examples/<prop>/baseline.json`. Character and match:
0 is a flat fill, 100 the original.

| build | character | match | failed checks | still differs |
|---|---|---|---|---|
| jerrycan, original textures | 72 | 51 | 5 of 56 | the grooves are less grey-brown than the original's; the rubbed corner has fewer pale scuffs |
| painted stool, original textures | 76 | 44 | 5 of 51 | the front leg keeps the paint the original lost; joints are too calm |
| brass pot, photo | 56 | 39 | 7 of 73 | edges 8 delta E darker, tarnish in rounder patches, the knob's relief too faint |
| brass pot, original textures | 60 | 43 | 7 of 72 | edges 8 delta E darker, tarnish in rounder patches |
| ceramic pot, photo | 43 | 28 | 32 of 153 | the weakest: runs and stains sit elsewhere, no large burnt stain, the glaze's own relief too faint |
| ceramic pot, original textures | 57 | 40 | 23 of 154 | stains sit elsewhere, the bottom is too pale |
| cardboard box, photo | 52 | 29 | 16 of 89 | the crushed corners and small dents a photo does not show; the strap's color |
| cardboard box, original textures | 65 | 50 | 7 of 98 | tape and kraft have 0.6 of the fine color detail |
| ottoman, photo | 56 | 26 | 12 of 104 | folds at the corners are heavier and in other places |
| ottoman, original textures | 66 | 40 | 14 of 114 | wooden feet are twice as grainy |
| gaming console, original textures | 70 | 54 | 12 of 123 | half of the original's fine gloss detail on the sides |
