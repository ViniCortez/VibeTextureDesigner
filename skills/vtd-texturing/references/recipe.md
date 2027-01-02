# Recipe layers and masks

A brief is enough for most props. Open this when a mark has a cause that no brief key describes, or
when you read or fix a recipe. All keys: `python tools/vtd_recipe.py --keys layer` (or `mask`, `noise`,
`soften`, `spectrum`, `dissolve` ...), and the docstring of `tools/layer_composite.py`.

Work from what the build wrote: open `<job>/recipe.json`, copy the nearest layer into the brief's
`"layers"`, change it, build again. Layers written there go on top of the wear. `python tools/vtd_recipe.py <job>/recipe.json`
checks a recipe written by hand; `--strict` makes the compositor stop at an unknown key instead of warning.
Give a recipe of your own `"look": 2`: one without it, and without `noise_style`, is taken for one from before December 2026 and keeps the mask presets of then.

```json
{"name": "oil_run", "effect": "stains", "only": {"name": "body"},
 "fill": {"basecolor": "#1d1a14", "roughness": 0.3}, "opacity": 0.55, "edge": "crisp",
 "mask": {"source": "runs", "from": {"source": "map:position", "channel": "g", "levels": [0.75, 0.85]},
          "count": 14, "length": 0.2, "width": 0.008}}
```

(Oil that ran down from under the handle. A liquid keeps its outline: with the torn fade of dirt the same runs read as cracks.)

## A layer

- What it paints: `material` (library, with `params`), `textures` (`scan:<id>` or a folder), `fill` (flat
  values, any subset of the channels), `adjust` (shifts what is there: tint, saturation, brightness,
  contrast, hue, roughness, metallic) or `decal`. `fill` and `adjust` on one layer both count.
- Colors are sRGB, as a hex swatch reads. A color converted to linear came out twice too dark.
- `effect` (`chips`, `wear`, `rust`, `dirt`, `dust`, `fade`, `scratches`, `stains`, or `base`) sets its relief, its
  soft edge and which materials take it. Ageing shifts the paint that is there: use `adjust`. Deposits
  (dirt, dust, rust) are fills.
- `only` / `except`: a class (`"rubber"`), a pattern, a list, or `{"name": "chrome"}` for a part that is
  called like a class (rule 40).
- `material_rules` keep chips, rust and metal off rubber and glass; `"rules": false` ignores them.
- A layer that follows the form and is not wear (an `adjust` on `map:shelter`) takes `"rules": false, "intensity": false, "thin": false`, or the wear
  level and the calm places thin it too.

## Masks

Order of work: source, channel, ops, warp, blur, breakup, invert, levels, gamma, grow, edge_falloff,
border, band_mm, soften. What goes wrong with it:

- `invert` comes after `ops`, so it turns the product. For "crevices times noise" make the noise the
  source and put the inverted occlusion in an op. Inverting occlusion times noise is camouflage.
- `invert` comes before `levels`: for the lowest 8 % use `"invert": true, "levels": [0.92, 0.985]`.
- Reversed levels (`"levels": [0.37, 0.34]`) are a falling ramp. A band is a nested source with rising levels
  times an op with falling ones.
- A mask that covers far more than you meant is one of these: read each layer's coverage in the log.
- `grow` runs last, so next to a `breakup` it closes the gaps again: grow a nested source instead.
- Give every layer a `seed` of its own, or their marks fall on the same places (unless you want that: see below).
- `grow`, `blur`, `warp`, `border` and `edge_falloff` work in pixels of a 2048 map and stop at UV islands.
  On meshes cut into many small islands (crates, kits) break masks with `ops` and noise instead: a warp
  pulled bottom dirt onto a lid.
- A `map:position` band is bent by noise (`wobble` 0.03) so no plane cuts through the object. Keep the
  band's levels 0.08 or wider; `"wobble": 0` only for a cut that is really there.
- A height source is 1 at the ground and falls: an upward ramp needs `invert`. `"per": "part"` measures
  it inside each part.

| you want | use |
|---|---|
| chips, flecks, rust, crumbs: a counted amount | `dissolve` with `share` and drivers, or the presets `edge_chips`, `rust_spots`, `wood_flakes` |
| dirt in creases, both feet of a groove | preset `cavity_dirt`; `creases` as a driver. Not a blurred curvature or occlusion band (rule 38) |
| worn edges, rounded or crushed corners too | preset `edge_wear`; `edges` or `map:curvature_wide` as a driver |
| where hands, rain and cloths do not reach | `map:shelter` |
| what looks up at the open sky: dust, sun, rain | `sky` or `map:sky`: it stops under an overhang |
| drops and streaks that run down the real surface | `runs` (across UV seams), `streaks` below emitters such as nail heads |
| a value per face, board or part | `random` as a detail, or `map:part_id` |
| a share of the pieces of such a field | `"upper": 0.1` or `"lower": 0.1` on it, in place of `levels` |
| grooves or ribs a mold repeats round an axis | `molded` with `pattern` (names of library/molded.json or strokes of your own), `output` grooves, ribs or relief |
| ornament along a molding or round a frame | `frieze` with `of` `{"pattern": "leaf_bead", "inner": [0.30, 0.33], "width_m": 0.018}` (names of library/friezes.json or bumps of your own), `output` relief, tops or foot (where dirt stays) |
| a trunk, a branch, a root: from one end to the other, or what is broken off across it | `limb` with `output` along or end; `"direction": "limb"` on a grunge, a `dissolve` or a spectrum makes it follow the limb |
| broken rock: its cracks, the pale rim of a chip that stands higher, the shade below it, one tone per block | `grunge` `fracture` with `output` crack, edge, foot or tone, and the same `size`, `flatten`, `beds` and `seed` as its relief |
| the holes between knitted loops, or a shade for each loop | `grunge` `knit` with `output` gaps or tone, and the same `size`, `pattern`, `direction` and `seed` as its relief |
| flakes of wood in a board: a tone each, their fibers, their edges | `grunge` `strands` with `output` tone, grain or edge, and the same `length`, `width` and `seed` as its relief |
| rubs side by side on leather, cloth, plaster, wood | `grunge` `scuffs`: bundles of soft streaks, `length` and `width` of a bundle, `line` of one streak; `scratches` are single hard lines |
| a tone for each sewn or laid panel | `random` with `"per": "panel"`: the pieces that the grooves of the mesh part (`groove` 0.46 of the curvature, `gap_m` 0.003) |
| blocks or stripes painted across an object: kerb, barrier, pole, hazard edge | `stripes`: `along` x, up, depth or a direction, `edges` [0-1 of the box] or `every_m`; `wander_mm` 4 is the hand; `"output": "border"` for what happens at the border |
| loose earth: the dark gaps between clods, the largest ones, a tone for each | `grunge` `clods` with `output` gaps, big or tone, and the same `size`, `stones` and `seed` as its relief |
| the print of a label without its white paper | a decal with `"ink": true` |
| the grooves of a cloth that shows through a coat, where dirt stays | `grunge` `weave` with `output` net |
| the threads a coat wears off first, as a broken pale grid | `grunge` `weave` with `output` crowns, times two noises |
| growth rings, pores and rays that go through solid wood, each glued board apart | `grunge` `timber` with `output` rings, lines, pores, rays, streaks, board, ends |
| a surface cut on every day | `scratches` with `"crowd"` 9 and `width` 0.0002, in color only |
| the grooves of a rope or a cord | `grunge` `twist` with `output` gaps |
| cord or cane wound round a rim, a handle, a pole | `wound` with `lines` of points, `every_m`, `cover` |
| what an earlier layer painted | `layer:<name>`; the stack so far: `stack:height`, `stack:roughness`, `stack:luminance` |
| the inside of a vessel | `map:ambient_occlusion_far`, inverted |
| rims of a panel | `map:island_edge`; folds inside an island: `map:fold_edge` |
| one line you see in the photo: an open gap, a tear, a crack, a run | `line` with `points` in 0-1 of the box and a `width_m` per point |
| puddles and stains that gather against a rim | `noise` averaged with an `edge_falloff` in `ops`, before the levels; `border` for a tide line |
| oxide, soot, settled grime: a cloud without an outline (rule 66) | `dissolve` with `"shape": "spray"` and a `soft` of 2 to 3 |
| growth on open grain: algae, crust, frost (rule 67) | the same, with the `tone` and `gaps` of the grunge `grains` as drivers |
| the transition of a border (rule 65): a light line inside rust, the stain beside it | `"band_mm": [0.7, 1.5]` on `{"source": "layer:rust"}`: the strip between two distances from its outline, in millimeters, negative outside; `band_soft_mm` its fade, `band_rough` how it wanders. Break it with a `dissolve` in an op of the layer around it |
| streaks from noise | `noise` with `"scale": [40, 4, 40]` (across, up, depth): long along the smaller number |

`dissolve` cuts a noise with crumbs of every size where it leaves `share` of the surface; where a driver's
mask is 1 the marks come `weight` standard deviations easier (from 1 %: +1 gives 9 %, +2 gives 37 %).
Used about 0.012, worn 0.025, heavy 0.06.

```json
{"source": "dissolve", "share": 0.012, "size_m": 0.012, "seed": 3,
 "drivers": [{"weight": 1.6, "mask": {"source": "preset", "name": "edges"}},
             {"weight": -2, "mask": {"source": "map:shelter"}}]}
```

Rust on bare steel, mold and lichen are no crumbs, they grow outward from points: `"shape": "colonies"`, `size_m` across the
largest, `soft` in millimeters. The same mask with `"inset_m": 0.001` is that much smaller on every side, also where two of them
met, so a layer with it over a layer without it makes a rim of one width.

Oxide, soot, overspray and settled grime are no crumbs either, they are clouds: `"shape": "spray"` keeps only the slow noise (`size_m`,
`keep` 0.5 to 0.8) and adds specks (`specks` 0.3 to 0.6 of its strength, `specks_mm` 0.6 to 0.8), with nothing between. Give it a wide `soft`
(2 to 3): the border is then a haze of dots a few centimeters wide. A second layer with the same seed and a wider `soft`
that only dulls the gloss goes under it (rule 66).

Where something grows on a grain (algae, crust and frost on stone, dust on a rough coat), let the grain decide: the grunge `grains` gives
`relief`, `tone` and `gaps` of the same grains for one `size` and `seed`. Paint the surface with them, then hand `tone` (weight -2) and
`gaps` (0.8) to the `dissolve` as drivers. The cloud then ends grain by grain (rule 67).

A coat that breaks off brittle (paint on wood, enamel, plaster) comes off in flakes, not in crumbs: `"stretch": 3.5`
makes the marks that much longer than wide along the grain (`"direction"`: `grain`, `up`, `x` or `depth`; `size_m` is then
their length), and `"facet_m": 0.011` runs the outline along the walls of cells of that size, straight for a
stretch and with sharp corners. The preset `wood_flakes` has both.

`breakup` (spreads a mask, then shifts it with noise before the levels) is the older way to tear a curvature
band; a grunge multiplied on top only cuts holes in a strip that still follows the edge.

## Layers that read other layers

- Build masks from what was really painted: dirt inside the chips is `"source": "layer:chips"`, a dark
  rim round them the same with `"border": 6`, a stain that stops at a sticker an op `subtract` with
  the sticker's layer. A chip mask made a second time drifts away from the chips that were drawn.
- `blend` per channel: `"blend": {"basecolor": "multiply", "roughness": "add", "metallic": "none"}`. Multiply darkens
  what is there instead of painting one brown; `add` works round 0.5; `darken` for shading (rule 41).
- `"height_blend": {"level": 0.45, "contrast": 0.8}` keeps mud and water in the low parts; without `level` the
  layer's own height is compared; `"invert": true` keeps the high side.

## Grain: at every size, and gathered (rule 53)

The library materials bring their own grain and the build adds the aged one, so add none by hand. For a
fill or your own material use one `spectrum` detail, never a mottle plus a texel grain:

```json
{"source": "spectrum", "of": "paint_aged", "from": "paint_new", "age": {"color": 0.2, "roughness": 0.45, "normal": 0.3}, "mottle": 0.5, "seed": 3}
```

This is a used steel drum: a fifth of the way from new enamel to a can left outdoors for years, in color; half of it in gloss. The old can at full
strength reads as moss on green paint. `mottle` scales the color patches over 5 texels and leaves the fine grain. A row without `from` is
scaled by `amount`, for all channels or `{"color": 0.65, "roughness": 0.45, "normal": 0.25, "hue": 0.5}`. `of` also takes a mix: `{"source": "spectrum", "of": {"plastic_matte": 0.3, "plastic_white": 0.7}}`.

- One seed drives color, gloss and relief, because on real surfaces a darker fleck is also rougher and
  a little lower. `of` names a row of `library/spectra.json`, measured on originals.
- It only fills what the layer lacks (`top_up`), so a scan gets little and a flat fill everything.
- `uneven` gathers the grain in places. Even grain reads as felt.
- `{"source": "random", "per": "face", "color": 0.03, "roughness": 0.03, "drift": 1}` gives each side its own tone. `drift`
  moves a color along its own hue. Hue moved by a mask, or on two axes, reads as camouflage.
- The top-level keys `"noise_style": "natural"`, `"noise_detail": 0.9` and `"noise_space": "isotropic"` give masks detail down
  to the texel, no pattern along the axes, and round stains on a long object. The build writes them;
  a recipe written by hand has to ask.

## Calm (rules 22, 55)

The build adds a `rest` layer. In about a third of the surface (`share` 0.35, chosen by a large noise where the form is
flat) the marks are thinned by 0.6 (`thin`) and settle (`mid` 0.45), and the grain stays (`fine` 0.15). `"rest": {"share": 0.5}` in the
brief gives more calm, `"rest": false` none. Chips, rust and print stay sharp inside it. Raising `fine` is a blur.

## Relief: what a fingernail would feel (rules 1, 2)

`library/microsurface.json` scales each layer's relief. Scratches, rubbed edges, dirt, dust, stains and fade
have none; they are gloss and color. A chip keeps a shallow step, rust some scale.

| surface | relief |
|---|---|
| chrome, glass | none |
| paint, powder coat, molded plastic, machined or brushed metal, glaze | 0.1-0.25: gloss changes, not bumps |
| molded rubber, zinc | 0.2-0.35; tread, ribs and knurling belong to the mesh |
| rust scale, concrete, plaster, leather, scans | 0.6-1 |

- Condition rarely adds relief. New, used and weathered surfaces keep the material's relief; only
  corrosion and flaking paint add some.
- Change it per part with the brief's `"relief"` or `"finish"`. Do not change the table for the library
  materials: their heights are drawn to come out as measured with those numbers.
- `"height_edge": "sharp"` for chips and cuts, else the step is softened. A height on a fill is absolute, 0.5 is
  the surface: 0.52 raises caked mud a little, 0.3 dug a pit with hard rims.
- A film without a height keeps the relief under it. The normal map is written in 16 bits (`"normal_bits": 8`
  for a dithered 8-bit one), OpenGL: flip green for DirectX and Unreal.

## Amount: wear level and classes

- `"wear": "light"` is the default of a recipe written by hand: only the strongest marks. `"medium"` leaves every
  mask as drawn, and is what the build writes. A dict sets it per effect.
- Classes: paint, metal, chrome, rubber, glass, lens, plastic, wood, fabric, leather, ceramic, paper, stone,
  unknown. The run prints which part got which; fix one with `"material_classes": {"M_Pipe_02": "metal"}`.
- A brief names its classes. A recipe written by hand takes them from the mesh's material names: the slot `metal_jerrycan` is read as
  bare metal, and chips and fade then cover nothing without an error. `"material_classes": {"*": "paint"}` when it is all paint.
- On a machine lay each base with `"only": "<class>"`, then one wear stack for all: chips stay a few
  centimeters and mud about a meter high, because presets keep their size in meters. Never scale them
  by hand.

## Scans

- Set `tile` from sizes: a 1 m scan on a 0.5 m board is `"tile": 0.5` (`python tools/vtd_scans.py list` gives meters).
- `tile` over 1 is broken up by `detile` by itself; `{"rotate": true}` for materials without a direction. Then
  `vtd tiling check <job>/tex/basecolor.png` must say `no_repetition`.
- Boards: grain along U, `uv_rotate` when it runs the other way, `part_offset` and `part_variation` with a baked
  `part_id` so no two match; `strips` gives every board one whole plank.
- In a brief, `color` and `roughness` on a scanned part shift its average.

## Decals and small tools

- `{"decal": {"image": "label.png", "at": [0.42, 0.55, 0.0], "normal": [0, 0, -1], "size_m": 0.2}}`, below the wear so it ages with the
  paint. `python tools/vtd_decals.py locate <maps> <x> <y>` turns a texel into `at` and `normal`.
- A label round a can, a bottle, a jar: `"wrap": [0.5, 0, 0.5]` is a point on its axis (`up`), `at` the middle of the label on the surface, `size_m` its size
  unrolled. As a sheet of paper of its own give the part a `label` instead (cardboard.md).
- Lettering on a wheel, a lid or a dial: `"around": [0.5, 0.5, 1.0]` bends it on a circle round that point; `at` gives the radius, `turn` slides it
  along in degrees.
- `python tools/vtd_grunge.py` lists the noises and their parameters. Contact sheets: `tools/grunge_sheet.py`,
  `tools/mask_sheet.py`, `tools/material_sheet.py` (a material on a box and a cylinder in two lights, `--original` beside it).
- `vtd seamless fix in.png out.png`, `vtd seamless check`, `vtd pbr normal height.png normal.png`,
  `vtd pbr pack-orm --roughness r.png --output orm.png`; `python tools/preview_flat.py <tex> out.jpg` shows a texture folder
  without Blender.
