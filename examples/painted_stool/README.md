# Painted wooden stool

Poly Haven's CC0 `painted_wooden_stool`, retextured from `brief.json` alone and measured
against its own Poly Haven textures. Off-white matte paint on wood, peeling in large torn
patches along the grain where the stool is used: the seat and its rim, the foot rails and the
feet, with the middle of the legs left mostly painted.

Against the original textures (`vtd_reference.py compare`): weighted score 5.2 (the first
"worn" brief scored 51.8: steel chips and orange rust under the paint), color dE 0.4, bare
wood share 28 % vs 28 %, fine relief gap 0.03, and all 24 `vtd_check` checks pass, including
"grime placed like the reference" (height profile r 0.77; -0.32 before the use mask).

What it shows (rules 32-36 in `skills/vtd-texturing/SKILL.md`):
- `"substrate"` on the paint: chips show the wood under it, rust skips the part.
- The peel mask is `peel_wood_patches` written out inline with one more `multiply`: a "use"
  mask from height bands (feet, foot rails, seat). The multiply sits before the final
  `levels`, so the paint edge stays crisp.
- `plaster_painted` with `texture` 0.15: 0.4 drew 2-8 texel blobs, 0 left the paint flat.

Steps: as in `examples/jerrycan` (fetch `polyhaven:painted_wooden_stool`, convert the 2K maps
into `ref/`, bake with `--island --bevel-radius 0.0015 --ao-distance 0.05`, build, composite,
check with `--ref ref`).
