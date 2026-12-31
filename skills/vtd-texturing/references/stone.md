# Concrete, plaster and stone

Class `stone`, materials `concrete`, `plaster_painted`, `marble`, `stone_weathered`, `rock` and `concrete_painted` (last section); brick comes from scans.

```json
{"object": "concrete road barrier", "condition": "worn",
 "parts": [{"name": "body", "textures": "scan:granular_concrete", "class": "stone", "tile": 0.8}]}
```

- **A scan first**: `granular_concrete`, `concrete_wall_003`, `dirty_concrete`, `cracked_concrete_wall`, `grey_plaster`, `red_brick`,
  `rock_face_03` ... (`python tools/vtd_scans.py list` gives the size in meters). `tile` is the object's size over the
  scan's; over 1 it is broken up by itself, and `vtd tiling check` tells whether you can still see it repeat.
- Two scans of the same family, one through a large noise mask, read richer than one
  (`examples/road_barrier`: exposed aggregate over a cast wall).
- `concrete`: a pale even paste (L* 57-60) with clustered blow holes (`pores`). `cracks` starts at 0: draw a few that
  start from a corner or an anchor. It has no form marks and no trowel sweeps.
- `plaster_painted`: `texture` 0 smooth, 0.3 a rolled wall, 0.6 rendered, 1 stucco. On boards 0-0.05 (wood.md).
- Its relief is real, from one texel up to about ten: this is the one group that may look rough
  everywhere.
- Edges and corners crumble to a paler inside. Bake `--curvature-distance` 0.04 to see broken edges of centimeters,
  or drive the mask with `map:curvature_wide`.
- No chips, no metal, no rust of its own: rust only runs down from steel in it (loops, bolts), with
  `runs` or `streaks` from their mask.
- Outside, dirt is a band of splash at the foot, streaks under ledges and joints, and dust or growth on
  what looks up. Damp stone is darker and smoother, not only darker.

## Polished marble (rule 63)

`{"material": "marble", "color": "#a9a398", "roughness": 0.26}`; "old marble statue" gives it by itself. Measured on old
polished marble whose open faces lie at L* 66 and roughness 0.24:

- **It is stained from inside.** Where water and dust rest (folds, undersides, the grooves of a carving) the stone is
  8-10 L* darker, twice as colored for its lightness (b* 7 to 12) and rougher (0.24 to 0.45), all three together. The tone follows the
  occlusion from its first shade and fades out over centimeters; there is no outline. It is a tint (rows `soaked`, `soaked_grooves`).
  A grey-brown dirt fill there reads as concrete: the generic dirt, rim, ground and water films leave this material alone.
- **Edges are pale**: +6 L* and less yellow on every rounded edge, as glossy as the rest. Wide and soft (row `pale_edges`).
- The open faces have faint clouds of the same brown, a hand wide. Built with `dissolve` they got crumbly outlines; a plain noise of few
  strong octaves is right.
- Marks on the open faces are irregular specks of a millimeter, brown or pale, and hair-thin cracks. `pitting` drew round dots: an eggshell.
- **Cracks, hairlines and runs are color and gloss only.** Only a broken corner has relief: sugary, dull, a few.
- Runs are grey and a change of gloss (0.24 to 0.42), side by side in one or two places.
- **The carving comes from the mesh or a base normal**, never from noise. Clean such a normal with a low `--threshold` (0.025): on carved
  stone the soft slopes are the form. When it brings the breaks as well, `"skip": ["chips"]`.
- New marble: `"condition": "clean"`, #cfcac0, roughness 0.12.

## Old stone outdoors (rule 67)

Gravestones, fountains, statues, troughs, kerbs and concrete that stood in the rain for decades: `stone_weathered`; "old stone trough with moss" gives
it by itself. `concrete` is the new or indoor one.

```json
{"object": "old stone trough", "condition": "worn",
 "parts": [{"name": "body", "material": "stone_weathered", "params": {"algae": 0.35, "crust": 0.25}}]}
```

Measured on cast stone of that age:

- **The sky sets the tone.** L* 44 where a face sees no sky, 68 where it sees all of it, in a straight line between. That is `weather`; it is
  more than half of all the variation.
- **Every grain stands free**, 0.5 to 1 mm across, each with its own tone and dark gaps between. The grunge `grains` draws the height, the tone
  and the gaps of the same grains. The roughness is 0.95 to 1 everywhere: nothing here shines, apart from single crystals.
- **The clouds are large**: a hand wide (`size_m` 0.05 to 0.1) with a `soft` of 2 to 3.6, so that a side is green and another is not. At half that size
  every number was right and it read as camouflage from three steps away.
- **Growth stops at a grain, not at a line.** Algae, crust and bleached places are clouds (`dissolve` with `"shape": "spray"`), and
  the tone and the gaps of the grains are two of their drivers: the dark low ones are taken first. Without them the border is smoke; as a torn
  mask it is a sticker.
- **Algae change the hue, not the lightness**: a* -5 and b* 22 against 0 and 12, at the same L*. Only the thickest are darker, and olive.
- Folds are darker by a tenth to a fifth, softly. No brown dirt, no water marks and no worn corners: the rain took them.
- Lichen are dots of 2 to 5 mm, white ones and half as many yellow ones; 2 % is much.
- **With the original's textures**: make masks from it, blurred by a centimeter, for `algae_where` (how green) and `crust_where` (how much darker
  than its sky explains), with a `follow` of 4 to 8. Its grain is as steep as its form, so clean the normal by width (original-textures.md).
- The shapes are the mesh's. Folds and wrinkles that a game mesh leaves out come only with the original's normal.

## Natural rock (rule 72)

Boulders, cliffs, outcrops, rubble, slate: `rock`; "mossy boulder" or "rock face" gives it by itself. A scan still wins on a flat wall of rock seen from near.

```json
{"object": "boulder", "parts": [{"name": "rock", "material": "rock", "params": {
  "lichen": 0.08, "grey_lichen": 0.06, "beds": [0.2, 0.75, -0.5],
  "lichen_where": {"source": "map:position", "channel": "r", "levels": [0.35, 0.75]}, "grey_where": {"source": "map:position", "channel": "r", "levels": [0.35, 0.75]}}}]}
```

Measured on a broken boulder of 1.8 m:

- **The relief is chips, not lumps.** It is strongest from 3 to 15 mm, half as strong at a hand's width, and over it lies a grain that is felt at one
  texel. The grunge `fracture` cuts the rock into blocks in space, so a crack is a plane that goes on round the corner; `flatten` and
  `beds` stack them. Its lines are softened by a texel (`blur` 1.3) and the grain runs over everything: without both, the flats
  looked like cut glass and the edges like scratches.
- **Color does not follow the chips.** The boulder's own faces explain less of its color than blobs of the same size laid anywhere. Only a thin pale line on
  each raised edge (+4 L*) and shade below a step do. A tone per face reads as a mosaic.
- **Stone, earth, iron.** Grey-brown stone (L* 46, b* 11), clouds of warm earth (41, 16.5) and rust-brown around cracks (38, 21), all with soft borders.
- **Two lichens, one side.** The orange one (L* 44, a* 13, b* 33) and the pale blue-grey one (50, 0, 3) share a side of the rock over a hand's width and never lie
  on each other at a finger's: the second is driven away from the first. Lacy, crisp borders. 4 and 3 % of the whole surface already read as "covered".
- **Dark only in the joints.** Open joints are L* 15 and the roughest part (0.97); a plain hollow is hardly darker than an open face. Occlusion painted
  over all hollows made it dirty.
- The gloss follows the shelter: 0.82 where it is open to all sides, 0.92 in deep gaps. The underside and the lowest hand's width are bare and 0.81.
- **With the original's textures**: `relief` 0, masks from its color for each `_where` and for `gaps_where` (the dark lines), `follow` 9.

## Loose earth

Material `soil`, class stone: potting soil, garden earth, what fell into an old can. Noise makes one skin with hills; earth is bodies that lie on each other, so its relief is the grunge
`clods`: every clod hides what is under it, crumbs fill what is left, fine silt closes some gaps.

- Measured: gaps L* 29, crumbs 48, dry stones 69, roughness 0.89 everywhere; the relief is strongest from 1 to 5 mm. `stones` 0.15 is sieved potting soil, 0.6 rubble.
- It touches a wall in shade: a dark ring a finger wide along the pot (`near` with `"of": {"source": "material", "name": ["wall"]}`).
- Take only what looks up as earth, the wall above it stays the pot: `{"map": {"name": "world_space_normals", "channel": "g", "above": 0.8}}` with the island.

## Painted concrete outdoors (rule 77)

Kerbs, bollards, barriers, gate posts, pillars, silos: `concrete_painted`; "old kerb of painted concrete" gives it by itself. `plaster_painted` is the wall of a house.

```json
{"object": "old kerb of painted concrete", "condition": "worn",
 "parts": [{"name": "body", "material": "concrete_painted", "params": {"second": 1, "blocks": {"source": "stripes", "along": "x", "every_m": 0.4}, "bare": 0.35}}]}
```

Measured on a cast block of 1.5 m, painted white and black:

- **The coat is gone.** 17 to 20 % of it on the upright faces, half where the face flares out below, all of it in the lowest hand's width and along the top edge. In
  crumbly patches from a millimeter to a hand wide, in scrapes with several lines side by side, and in single pores.
- **What is under it is brown.** Old white L* 68, b* 9 to 10; old black L* 27; the bare concrete between L* 46, b* 13.5: it has drunk the dirt. New grey concrete there looks like a repair.
  All of it is dull: coat 0.76, concrete 0.82, dirt film 0.84.
- **The outline is crisp, the coat before it is not.** In its last 25 mm the white turns warmer (b* +3) and duller (0.745 to 0.785); in its last 10 to 14 mm the black pales by 6 L*.
- **Blocks** are straight, with a tremble of 3 to 4 mm. Paint ran down here and there: a few `drips` as thin as a pencil.
- **The side toward the traffic** lies under a brown film: the white is tan there (L* 56), and thick dirt (L* 39) starts at the foot and climbs in clouds. It is thinner on black. Give the side in
  `film_where` (`map:world_space_normals`, channel b or r). A film larger than its side spills over the edge.
- **From a photo**, draw the big scrapes you see with `line` sources in `bare_where`, and set `blocks` with `edges`.
- **With the original's textures**: `relief` 0, `tooth` 1.15, `gouges` 0, `drips` 0, and masks read from its color for `blocks`, `bare_where`, `film_where`, `grime_where`, with `follow` 11.
- Steel loops and bolts in it rust: `iron_rusted`, with little color when they are handled.
