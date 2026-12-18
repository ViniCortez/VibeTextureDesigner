# Rubber boots: clean to muddy

Poly Haven's CC0 `rubber_boots` ship a clean and a dirty texture set on the same UVs. This
example keeps the clean set as the base (`"textures": "ref"`, the converted clean maps) and
adds only the mud, then measures the result against Poly Haven's dirty set.

Against the dirty original: dirt share 25 % vs 27 %, overlap with the original's dirt 0.66,
clean color dE 0.3, and all 26 `vtd_check` checks pass with `--ref-clean`, including the two
dirt-edge checks of rule 37: the mud fades out over 17-29 px of the 2K map (the original's
fades over about 35; the version before rule 37 cut its grime in 3 px and its sole mud in 4)
and keeps its grain in the fade (detail 0.48-0.58, a plain blur gives 0.01-0.08).
The weighted score went from 9.8 to 15.4 with rule 37: its "worn share" counts texels past a
hard threshold, and a soft fade puts more of the mud under it (0.57 vs 0.70). The dirt
measures above and a render side by side both got closer to the original, so the score's
wear term is the one to read with care on dirt.

What it shows (rules 34-35 in `skills/vtd-texturing/SKILL.md`):
- Mud from `height` layers: caked on the sole and toe, capped by a hard height multiply, a soft
  film to about 30 % of the height, sparse dots.
- The clean set gets no procedural grain (a folder `"textures"` part).
- Stains and heavy dust stay off glossy rubber.
- Mud fades out with grain (rule 37); the splash dots keep a crisp edge (`"edge": "crisp"`).

Bake both boots into one map set, since their islands share the texture:
`--object rubber_boots_l --object rubber_boots_r --bbox selected`.
