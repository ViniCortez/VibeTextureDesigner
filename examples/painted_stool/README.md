# Painted wooden stool

Poly Haven's CC0 `painted_wooden_stool`, retextured from `brief.json` alone and measured
against its own Poly Haven textures. Off-white matte paint on wood that comes off in angular
flakes from the edges and ends of the boards: slivers and a few wide bites, whole stretches of edge
between them, the wide faces painted, bare feet, soft dark grime in the joints.

Against the original textures (`vtd_reference.py compare`): weighted score 7.0 (the first
"worn" brief scored 51.8: steel chips and orange rust under the paint), color dE 0.4, worn
share 25 % vs 28 %, fine relief gap 0.03.

What it shows (rules 32-36 in `skills/vtd-texturing/SKILL.md`):
- `"substrate"` on the paint: chips show the wood under it, rust skips the part.
- The peeling is the condition's own `chips` (preset `wood_flakes`), only its amount is set (1.85 of
  "worn", 15 % of the surface). No mask of the brief's own; "old painted wooden chair" gets the same kind.
- `"seed": 4` is one take of sixty, one of the two whose flakes gather most where the original's do.
- `"base_normal"` with `"smooth"`: the original's soft edges without its flakes.
- Layers of its own only for what this stool has: the joint across the seat with bare wood along it, and
  two layers of soil measured on the original (the joints, and the board edges).

Steps: as in `examples/jerrycan` (fetch `polyhaven:painted_wooden_stool`, convert the 2K maps
into `ref/`, bake with `--island --bevel-radius 0.0015 --ao-distance 0.05`, build, composite,
check with `--ref ref`).
