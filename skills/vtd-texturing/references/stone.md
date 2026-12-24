# Concrete, plaster and stone

Class `stone`, materials `concrete`, `plaster_painted` and `marble`; rough natural stone and brick come from scans.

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

## Polished marble (rule 63, the bust)

`{"material": "marble", "color": "#a9a398", "roughness": 0.26}`; "old marble bust" gives it by itself. Measured on Poly Haven's
`marble_bust_01`, whose open faces lie at L* 66 and roughness 0.24:

- **It is stained from inside.** Where water and dust rest (folds, behind an ear, under the chin, the grooves of the hair) the stone is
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
