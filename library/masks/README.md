# Mask presets

Use from a recipe layer: `"mask": {"source": "preset", "name": "edge_wear", "params": {"share": 0.03, "seed": 4}}`.
A recipe with neither `"look": 2` nor `noise_style` is one from before December 2026: its presets are drawn as they were then, and the compositor says so.
Keys such as `levels`, `invert`, `ops`, `blur` placed next to it apply on top of the preset.

Where an eye counts marks (worn edges, chips, flakes, rust) the amount is `share`: the part of the surface that is covered, the same on
any object (`dissolve` in `tools/layer_composite.py`). The recipe's `wear` level scales it. The other presets are soft fields of the form, ended by
`levels_low` / `levels_high`: raise `levels_low` for less coverage, bring `levels_high` close to it for harder edges. `size` values are in meters.
`edges` and `creases` are drivers, not wear: painted as they are they draw an even line. Two layers with the same preset, `seed` and `size` and another
`share` lie inside each other (rust in the heart of a chip, a stain round it).

The presets read baked maps (curvature, ambient_occlusion, world_space_normals, position) and the maps of the form that the compositor makes on demand
(shelter, sky, curvature_wide). They were redrawn in December 2026; `library/look1.json` holds the versions before that, for briefs with `"look": 1`.
Dirt, dust and stains get the recipe's `dirt_soften` on top. A mask can name its own in its file: thin lines (`drips`, `water_stains`) a narrow one (`"soften": {"style": "torn", "width": 10}`, `cavity_dirt` with `"tear": 0.35`),
or they would swell into blotches, the band of `rim_dirt` a wide one; a `soften` on the layer wins over both.

| id | what it does | main params (default) |
|---|---|---|
| `edge_wear` | Rubbed edges | `share` 0.035, `gaps` 0.5, `size` 0.02, `soft` 0.5 |
| `edge_chips` | Chipped paint | `share` 0.012, `size` 0.016, `crumbs` 0.8, `scrapes` 2.0, `soft` 0.15 |
| `wood_flakes` | Paint coming off wood in whole flakes from the edges and ends of the boards | `share` 0.05, `size` 0.1, `stretch` 3.5, `facet` 0.011, `keep` 0.5, `region` 0.25 |
| `varnish_wear` | Varnish or oil rubbed off wood | `share` 0.02, `size` 0.02, `stretch` 5, `gaps` 0.5, `soft` 0.7 |
| `handling_wear` | Where hands, sleeves and cloths rub | `size` 0.11, `levels_low` 0.0 |
| `surface_scratches` | Thin use scratches, crossing in a few rubbed places and nearly absent elsewhere; with `"direction": "around"`, short `length` and small `size` the clusters of level ones on a used drum | `area` 0.3, `length` 0.07, `width` 0.0005, `density` 0.9, `spread` 20, `size` 0.12, `soft` 1.6 |
| `cavity_dirt` | Grime where a cloth does not reach | `levels_low` 0.05, `levels_high` 0.7, `width` 5 |
| `rim_dirt` | Dirt that stays along the rims and in the corners of upward faces (shelves, table tops, lids), where nothing rubs it off, while the middle, where things are put down and slid, stays cleaner and lighter. | `reach` 0.45 |
| `ground_dirt` | Dirt splashed and rubbed up from the ground | `reach` 0.3, `reach_m` 0.35 |
| `top_dust` | Dust that has settled | `settle` 0.4, `levels_low` 0.05 |
| `water_stains` | Marks of dried water | `share` 0.05, `size` 0.07, `runs` 16, `length` 0.14 |
| `drips` | Dried runs of dirty or rusty water | `count` 40, `length` 0.16, `width` 0.005 |
| `rust_edges` | Rust that starts where the paint is thin or broken and water stays | `share` 0.008, `size` 0.02, `soft` 0.3, `creep` 0 |
| `rust_spots` | Rust that breaks through on open faces | `share` 0.012, `size` 0.025, `soft` 0.3 |
| `sun_fade` | Years of sun and rain | `size` 0.3, `levels_high` 0.8 |
| `peel_wood` | Paint peeling off wood (measured on Poly Haven's painted_wooden_cabinet) | `low` 0.7, `size` 0.08, `stretch` 4.0 |
| `peel_wood_patches` | Old paint flaking off wooden furniture in large torn patches (measured on Poly Haven's painted_wooden_stool) | `low` 0.5, `size` 0.12, `stretch` 3.0 |
| `edges` | Convex edges and rounded corners of every size, where hands and knocks reach | `low` 0.55, `high` 0.85 |
| `creases` | Creases, seams and both feet of a groove as thin lines, only where the surface really turns inward or something stands over it. | `width` 5 |
