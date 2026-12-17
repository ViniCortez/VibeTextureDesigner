# Rubber boots: clean to muddy

Poly Haven's CC0 `rubber_boots` ship a clean and a dirty texture set on the same UVs. This
example keeps the clean set as the base (`"textures": "ref"`, the converted clean maps) and
adds only the mud, then measures the result against Poly Haven's dirty set.

Against the dirty original: weighted score 9.8 (11.7 for the first height-layer try, and the
`ground_dirt` effect alone climbed half the boot), dirt share 23 % vs 27 %, overlap with the
original's dirt 0.64, dirt color #514a3e vs #4a4439, and all `vtd_check` checks pass.

What it shows (rules 34-35 in `skills/vtd-texturing/SKILL.md`):
- Mud from `height` layers: caked on the sole and toe, capped by a hard height multiply, a soft
  film to about 30 % of the height, sparse dots.
- The clean set gets no procedural grain (a folder `"textures"` part).
- Stains and heavy dust stay off glossy rubber.

Bake both boots into one map set, since their islands share the texture:
`--object rubber_boots_l --object rubber_boots_r --bbox selected`.
