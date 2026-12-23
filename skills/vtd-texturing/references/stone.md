# Concrete, plaster and stone

Class `stone`, materials `concrete` and `plaster_painted`; natural stone and brick come from scans.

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
