# Concrete, plaster and stone

Class `stone`, materials `concrete`, `plaster_painted`, `marble` and `stone_weathered`; rough natural stone and brick come from scans.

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
