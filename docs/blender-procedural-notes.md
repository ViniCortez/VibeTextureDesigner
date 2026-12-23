# Blender procedural texturing: what to reuse, and as a backend

Written 2026-12-12; the "Have" column was brought up to date on 2026-12-23. Recommendations 1 to 3 at the end are done but for the
hybrid modes (`tools/vtd_grunge.py`); the Blender backend was never needed.

Scope: ideas to reimplement in numpy (algorithms described from public literature, no Blender source copied; the project stays permissive) and a test of Blender as a headless procedural bake backend. Blender 5.3.

## 1. Techniques

Effort: S under half a day, M about a day, L several days. "Have" = existing equivalent in the numpy compositor.

| Technique (node) | Good for | Have? | Effort |
|---|---|---|---|
| fBm (Noise, default) | Dirt clouds, mottling, base variation | Yes (`octaves`, `gain`, `noise_detail`; measured energy per octave with `spectrum`) | done |
| Ridged multifractal (Musgrave 1994, Ebert "Texturing and Modeling") | Scratches, cracks, veins, rust ridges: `1 - abs(n)`, squared, each octave weighted by the previous one | Yes (`ridged`) | done |
| Multifractal / hybrid / hetero-terrain (Musgrave) | Weathered rock, concrete pitting; amplitude depends on altitude, so valleys stay smooth | No | S each |
| Domain warp (Noise "Distortion", Quilez warping) | Organic, non-grid look; breaks up every pattern below | Yes (`warp`) | done |
| Voronoi F1, F2, F2-F1 (Worley 1996) | Cells: stone, pitting, scales, blotchy rust spots | Yes (`voronoi3`, irregular cells) | done |
| Voronoi distance-to-edge (Quilez exact border distance) | Cracks, tile grout, dried mud, concrete expansion joints | Yes (`cracks`, `pebble`) | done |
| Smooth F1, N-sphere radius | Soft blobs, bubbles, rounded pebble edges | No | S |
| Wave bands/rings + distortion + noise | Wood: rings = `sin(k * dist_to_axis + warp)`, saw-tooth profile, plus fine noise along the grain | Partial (growth bands and streaks in `wood_varnished`; no rings, no knots) | S to M |
| Gabor noise (Lagae 2009) | Oriented brushed metal, fine scratch fields, fabric | Partial (streaks) | L (sparse convolution) |
| Gradient (linear/radial/spherical) | Top-down dirt, height fade, vignette masks | Mostly (position masks) | S |
| Brick | Masonry, tiles, planking with per-brick id | No | S to M |
| Magic | Psychedelic only; skip | No | skip |
| Map Range (linear/stepped/smoothstep/smootherstep) | Contrast and threshold on any mask; the main "shape this noise" tool | Yes (`levels`, `gamma`; `dissolve` thresholds at a share) | done |
| Color Ramp (constant/linear/ease/B-spline/cardinal) | Scalar to color gradients (rust, patina, wood tones) | Partial | S |
| Bump (height to normal, strength, distance) | Normal from height by finite differences | Yes (height normal with RNM) | done |
| Pointiness / Bevel (geometry-aware) | Edge wear, convex edge highlights | Yes, baked curvature, baked bevels and `curvature_wide` | done |
| Ambient Occlusion node | Cavity dirt | Yes, baked near and far, and `shelter` | done |
| Geometry/Attribute | Per-part random, position, normal masks | Yes (`part_id`, position, WSN) | done |

Practical notes:
- Rust and dirt are never one noise. Recipe: low-frequency ridged/fBm gives coverage, edge-wear masks from curvature give where it starts, Voronoi pits and warped fBm give breakup, a smoothstep Map Range fixes contrast.
- Always sample 3D noise in object/position space and then bake: no UV seams, and tri-planar-style continuity comes for free.
- Cheap trick for cracks in numpy: threshold the ridged noise at a high percentile, then blur slightly for a crack mask.

## 2. Blender as a procedural backend: experiment

Script: `tools/blender/experiments/bake_procedural_test.py`. Opens `output/crate/crate.blend`, builds a "rusted metal" shader tree from code (ridged multifractal + fBm for coverage via Map Range smoothstep, Voronoi F1 pits, Voronoi distance-to-edge cracks, color ramp on noise for rust tones, noise-driven Bump), and bakes with Cycles CPU, 4 samples, EMIT per channel (like `bake_mesh_maps.py`), NORMAL for the bump. Output: `output/library_test/blender_bake/{basecolor,roughness,normal}.png`.

Result:
- Timing at 512 px: basecolor 0.35 s, roughness 0.21 s, normal 0.31 s; whole process about 4.6 s wall including startup. At 2048 px: 3.1 s, 2.4 s, 3.6 s; total about 11 s. No GPU involved.
- Quality: real rust look on first try (cracked metal showing through orange-brown rust, dark seams, pits). The crate's UV is a dense atlas of many small boards, so the bake looks chopped, but the pattern is continuous across islands (Object coordinates), as expected. Normal bake works; bump scale needs tuning (first pass was too fine). Basecolor was re-encoded to sRGB for the preview only.
- Pros: every node above for free (Voronoi, Gabor, Wave, ridged, Brick, Map Range, ramps); results are baked straight onto the mesh UVs and see mesh-aware inputs (AO, pointiness, bevel, attributes) with no extra passes; very fast; deterministic hashing in the noise nodes (same inputs give same pattern; GPU vs CPU may differ in the last float bits); easy for agents to drive since a tree is just JSON to nodes/links/values.
- Cons: hard dependency on Blender in the loop (already a dependency for mesh bakes and previews, but flat-swatch material generation currently runs without it); about 1 s startup per process; patterns are in object space, not pure tileable 2D (tileable swatches need a 2D/4D trick or a flat plane with wrapped coordinates); GPL concerns only if we copy their code, using the installed app via its API is fine, but do not ship Blender or its node-tree presets without checking; `use_nodes` is deprecated for Blender 6.0 (node tree creation will change, expect a small port); Blender node graph semantics for Mix/Noise changed across 3.x to 5.x (version pin needed).
- Gotchas: bake targets and masks must be Non-Color float images, then convert basecolor to sRGB yourself; roughness/metallic go through Emission color as grayscale (not sRGB); set margin 16, EXTEND to hide seams; add one image node as the active node in the material before baking; bake needs UVs; low Cycles samples are enough for procedurals (they are analytic), but AO/curvature need 64+; denoising off; keep one Blender process at a time.

Comparison vs numpy:

| | numpy | Blender bake |
|---|---|---|
| 2048 px speed | fast for noise, Voronoi needs optimizing | about 3 s per channel |
| Determinism | full | same machine yes; across GPU/CPU close |
| Dependency | none | Blender |
| Agent ease | direct code | JSON to node tree builder, needs a whitelist |
| Tileable swatches | straightforward | awkward |
| License | clean | clean when calling the app, not copying code |

## 3. Recommendation (highest value first)

1. **Ridged and hybrid multifractal in numpy** (extend `fbm3` with lacunarity, per-octave roughness, ridged/hybrid modes): scratches, cracks, rust ridges. Effort S.
2. **Domain warp + Map Range (smoothstep/smootherstep/stepped) helpers**: breaks up every mask, cheap contrast control. Effort S.
3. **Voronoi (F1, F2-F1, exact distance-to-edge) in numpy**: pits, cracks, tiles, stones. Effort M. Use a 2D tileable version for swatches.
4. **Wave rings + warp wood preset**: procedural wood without scans. Effort S to M.
5. **Optional Blender procedural backend** (JSON node-tree spec to baked maps on mesh UVs; not built): best when a material needs geometry-aware inputs or Gabor/Brick; keep numpy as the default for flat swatches, and treat the backend as an opt-in layer feeding `layer_composite` with baked maps. Effort M (spec whitelist, validation, docs).
