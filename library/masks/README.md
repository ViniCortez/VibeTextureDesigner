# Mask presets

Use from a recipe layer: `"mask": {"source": "preset", "name": "edge_wear", "params": {"levels_low": 0.6}}`.
Keys such as `levels`, `invert`, `ops`, `blur` placed next to it apply on top of the preset.
Every preset ends in a `levels_low` / `levels_high` pair that thresholds its internal field: raise `levels_low` for less coverage, bring `levels_high` close to it for harder edges. `seed` varies the breakup. Edge, cavity and handling presets shape their outline with `breakup` (3D noise that shifts the threshold, see `tools/layer_composite.py`), so the wear spreads and retreats instead of following the edge as a band; build custom wear masks the same way. Noise `scale` values are cells across a 1.6 m object (the size the presets were tuned on): with the recipe's default `physical_scale`, a 9 m machine gets features of the same size in meters, not patches 6x bigger. Grunge sizes are in meters. The global `wear` level (`light` by default) scales every preset's coverage, and material rules keep each effect off the materials it makes no sense on (no chips or rust on rubber); see `tools/layer_composite.py`. The edge/cavity/height presets read baked maps (curvature, ambient_occlusion, world_space_normals, position); `drips` also needs the recipe `bbox_size`.

| id | what it does | main params (default) |
|---|---|---|
| `cavity_dirt` | Dirt and grime packed into crevices and corners, thicker in the deepest parts, uneven along its length. | `levels_low` 0.5, `levels_high` 0.65, `scale` 8 |
| `drips` | Dirt or rust run-off streaking down from convex edges, ledges and random points; long soft streaks, heaviest near the source. | `levels_low` 0.08, `levels_high` 0.7, `length` 0.12, `width` 0.006 |
| `edge_chips` | Chipped paint: irregular broken flakes that start on edges and reach a little onto the faces, with hard outlines. | `levels_low` 0.3, `levels_high` 0.4, `density` 0.9 |
| `edge_wear` | Paint worn off convex edges and corners: spreads into the face in some stretches, leaves others intact, with a broken, jagged border (never a band that follows the edge). | `levels_low` 0.65, `levels_high` 0.75, `scale` 6 |
| `ground_dirt` | Grime and splashed mud rising from the ground, with a ragged upper boundary. Covers the lower part of small objects as before, but never reaches higher than `reach_m` on big ones (mud splashes about a meter up a machine, not over its roof). | `levels_low` 0.58, `levels_high` 0.82, `scale` [12, 4, 12], `reach_m` 1.0 |
| `handling_wear` | Polished and worn spots where hands touch: upper edges and high points, in palm-sized rubbed patches. | `levels_low` 0.55, `levels_high` 0.68, `scale` 5 |
| `rust_edges` | Rust starting on edges and in cavities and creeping outward in broken patches. | `levels_low` 0.7, `levels_high` 0.8, `creep` 6, `scale` 7 |
| `rust_spots` | Scattered rust blooms on flat areas: round clusters with a rough rim and a pitted halo, away from sharp edges. | `levels_low` 0.74, `levels_high` 0.8, `scale` 7 |
| `sun_fade` | Sun bleaching of up-facing and high surfaces: broad, soft, uneven. | `levels_low` 0.05, `levels_high` 0.75, `scale` 3 |
| `surface_scratches` | Fine scratches scattered on flat faces, clustered in worn areas and absent from deep recesses. | `levels_low` 0.02, `levels_high` 0.2, `density` 1.0, `length` 0.08 |
| `top_dust` | Dust settled on up-facing surfaces, a soft uneven veil that thickens in corners. | `levels_low` 0.5, `levels_high` 0.95, `settle` 0.4 |
| `water_stains` | Dried water marks on flat surfaces: puddle-shaped patches with a darker tide line at the rim and a softly stained interior. | `levels_low` 0.62, `levels_high` 0.66, `line_width` 8, `scale` 5 |
