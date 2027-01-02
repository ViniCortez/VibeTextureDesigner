# Wood, bare and painted

Class `wood`, and class `paint` with wood under it. Rules 31, 32, 33, 36, 62, 71, 80.

## Bare wood

- **A scan first**: `"textures": "scan:rough_wood"`, `"scan:plywood"`, `"scan:weathered_brown_planks"` ... (`python tools/vtd_scans.py list`).
  Boards need the grain along their length: `uv_rotate`, `part_offset`, and for crates `strips` and
  `part_variation` with a baked `part_id`, so no two planks match (`examples/wooden_crate`).
- **`wood_aged`** for old boards without a varnish: buckets, barrels, tools, barn doors (next section).
- **`wood_oiled`** for solid wood whose ends show, oiled and cut on: worktops, boards, blocks, benches (section below).
- **`tree_bark`** for what still looks like a tree: trunks, logs, branches, stumps, roots (section below).
- **`wood_varnished`** for furniture and veneer when no scan fits: growth bands, fine streaks, short pores, varnish. Always set
  `"params": {"direction": "grain"}`: the build writes `grain_dir.png`, one direction per board. Degrees suit flat boxes
  only and break up on turned legs. It has no knots and no cathedral figure.
- `varnish` 0 for raw wood, with more `streaks` (0.45) for old wood. The gloss is `roughness`, pulled toward 0.18 by
  the varnish.
- Wood greys with age by itself (`fade`). On a scan fade is a shift, greyer and lighter, never a coat of one
  color. Big noise masks on wood read as clouds: keep the noise of a sun or damp mask fine and its
  opacity low, and lift the scan's own contrast instead.

## Old bare wood (rule 62)

`{"material": "wood_aged", "color": "#72482a", "roughness": 0.52}`; "old bare wood" gives it by itself. Measured on old
oiled oak whose open boards lie at L* 35 and roughness 0.51:

- **Contact is black.** Under and beside a hoop, round a nail and in the joints water stays, and iron turns wet oak black: L* 17-24,
  roughness 0.75-0.9. The tone goes down in step with the occlusion, over about 2 cm, soft, and the grain shows through. It is a tint of
  the wood, 1.1 times as colored for its lightness as the open face. A grey-brown dirt fill there is wrong at any strength:
  the generic dirt, rim, ground and water films leave this material alone.
- The mask is the near occlusion (`--ao-distance` 0.05-0.1) and the source `near` for iron that hides nothing, such as a nail:
  `{"source": "near", "of": {"source": "material", "class": ["metal"]}, "reach_m": 0.016}`. It measures in space and not through a board,
  so a hoop outside does not stain the inside.
- **Borders dry out**: 3-5 mm along every edge of a board greyer (a* 15 to 9), rougher (0.73), about as light, ragged on the inner side,
  with a darker shade behind them (row `dry_borders` of `edge_wear`).
- **Every board has its own tone** (`boards`; L* 4 apart). It goes per board and not per UV island: `"per": "board"` joins islands that
  go on in each other.
- **The grain is short.** Marks are 1.4 times longer than wide in color and like cracks in the relief. Long bright streaks are veneer.
- Scratches are thin, pale and few, in color and gloss, never in the normal map.
- **Hoops, nails and handles are `iron_forged`**: roughness 0.45-0.65 with an even skin, a red breath of rust in the hollows. Dark
  `steel_bare` got mirror spots (roughness 0.2) where hands would rub it.
- The parts: the wood first, then the iron with `"where": {"islands": [...]}`; without a part for the iron nothing knows where to stain.

## Solid wood, oiled and worked on (rule 80)

`{"material": "wood_oiled"}`; "old cutting board" or "oiled wood" gives it by itself. Measured on three oak boards glued side by side, 45 cm long:

- **Wood is solid.** The rings are tubes round the middle of the tree and the board is cut out of them (grunge `timber`, drawn in 3D per piece). So a face shows lines and arches, the sawn end
  shows curves with fine rays across them, and a round edge or a groove shows loops. Stripes laid on each face meet wrongly at every corner, and the end is where it shows. Every glued board has a
  tree middle of its own: give `joints` as shares of the width ([0.41, 0.56]), read off the end in the photo.
- **Oil goes over amber.** Pale wood (L* 60, chroma 26), amber (L* 50, chroma 32 to 42), dark (L* 31, chroma 30): the middle is more colored than both ends. Brown mixed over pale wood goes
  through grey and reads as dirt. Share of the top: a third dark, a third amber.
- **It has no border.** The tone drifts along the grain in streaks; each streak ends at a place of its own. A mask from a `dissolve` drew peeling paint. Under the oil the same rings show twice as strong.
- **Where**: the open top away from its edges. The underside never saw oil (L* 60) and is brown only along its borders, in streaks (`border`).
- **Cuts are color.** Hair-thin and pale as the bare wood, most along one way, hundreds of them on the dark part, none on the rim or in the normal map. At a third of the width of a texel they show
  as a haze, and it takes `"crowd"` 9 on `scratches` to get there.
- **A groove** is dark at its foot in a broken line and paler on its floor than the top beside it (`groove`).
- **Gloss hardly moves**: 0.79 on pale wood, 0.85 on soaked. Dark is the duller one. A shiny oil film is a varnish, so `wood_varnished`.
- **Damp** is black along the grain on the sides it stands on (L* 30, chroma 13), 2 % of the surface.
- **With the original's textures** `soak_where` from its lightness, with `"drift": [-3, 4]` so the grain of the material adds little; build once, compare the lightness by place and turn the curve of the mask
  round, because rings and pores darken it too. `gold_where` is where b* lies above the usual for that lightness. `border` 0, `figure` 0.45, `pores` 0.4.

```json
{"object": "old oiled worktop glued from three boards", "condition": "worn",
 "parts": [{"name": "top", "material": "wood_oiled", "params": {"joints": [0.41, 0.56], "second": 1, "direction": "x", "along": "x", "cuts": 0.55}}]}
```

- **Other wood.** Beech and maple: `pores` 0.1, `rays` 0.5, color #c3a07a. Walnut: color #6b5240, `soak` 0.5. Pine: `rings` 0.005, `rays` 0, `figure` 1. A table: `cuts` 0, `deep` 0.3.

## Trunks, logs and branches (rule 71)

`{"material": "tree_bark", "color": "#65523a"}`; "dead tree trunk" or "log" gives it by itself. Measured on a dead trunk of 4 m:

- **The limb is laid out straight first** (`tools/vtd_limb.py`): its direction comes from the mesh at every place, round bends and
  forks. `"direction": "limb"` on a grunge, a `dissolve` or a spectrum draws on that straight form, so cracks and fibers bend with
  the wood and close round it without a seam. World noise and UVs both cut across it.
- **Bark is plates.** Long cracks along the limb every 3 to 5 cm, short ones across at places of their own, as in brickwork (grunge
  `bark`). Round cells read as dried mud. The cracks are 2 mm, dark, soft in the relief; many are only a hair.
- **It comes off in strips**, along the fibers and at the cracks, down to wood that is paler and more colored (bark L* 34, a* 4;
  wood L* 45, a* 8). The torn edge has a lighter rim of inner bark and a shadow on the wood, never a dry cut (rule 65).
- **Bare wood is streaks** ten to twenty times longer than wide, from L* 33 to 52, and silver-grey (L* 60) where sun and rain reach.
- **Growth takes sides.** The black crust of fungus lies on wet bare wood above, moss and lichen on bark. Give each its place with
  the mask source `limb` times `map:sky`; `bare_where` starts at the broken ends.

```json
{"object": "fallen tree trunk", "parts": [{"name": "trunk", "material": "tree_bark", "params": {
  "bare": 0.35, "crust": 0.08, "crust_where": {"source": "map:sky", "levels": [0.25, 0.6],
    "ops": [{"op": "multiply", "source": "limb", "output": "along", "levels": [0.58, 0.64]}]}}}]}
```

A living tree: `bare` 0, `pale` 0, `crust` 0. Deep furrows of an old oak or pine: `plate` 0.07, `crack` 0.008, `bark_mm` 8. Driftwood: `bare` 1.

**With the original's normal** set `bark_mm` and `relief` to 0 and read the zones from its color (bark, crust, bleached wood, lichen) as
masks for the `_where` keys, with `follow` 9: the relief already shows where a plate ends, and a color that ends elsewhere reads as paint.

## Wood with iron hardware (rule 31, the crate)

- One scan per material as the base: `scan:rough_wood` for the boards, `scan:rusty_metal_04` with a dark tint for the
  brackets. A procedural rust over the iron had a fixed orange that read as fresh paint.
- Rust stays on the iron: `"material_rules": {"wood": {"rust": 0}}`. Run-off had drawn orange clouds 25 cm down every
  board. Wood gets rust only as thin streaks under nails and brackets (`streaks` or `runs` from their mask).
- Age the rust with an `adjust` layer (saturation -0.5) and give it relief over the scan
  (`"effect_relief": {"rust": 4}`).

## Say what lies under the paint (rule 32)

```json
{"object": "old painted wooden stool", "condition": "worn",
 "parts": [{"name": "paint", "material": "plaster_painted", "class": "paint", "color": "#a9a49a", "roughness": 0.55,
            "params": {"texture": 0.05}, "substrate": {"material": "wood_varnished", "color": "#7a5b46", "varnish": 0, "direction": "grain"}}]}
```

With a wooden `substrate` the chips show that wood and rust leaves the part alone. Without it a worn
stool got steel chips and orange rust (score 51.8, then 8.6 with this one key). `plaster_painted` at `texture`
0-0.05 is matte paint on boards; at 0.15 its relief was twice the original's, at 0.4 it drew blobs.

## Worn varnish

`edge_wear` on varnished wood draws thin, broken lines on the edges of the boards and slivers and flecks along the grain, a few
millimeters wide (preset `varnish_wear`): 2 % of the surface when used, 4 % worn. It lightens the wood that is there. With
`"edge_wear": {"color": "#9a6236"}` it takes that color, and the grain still shows through. Never round patches as wide as a leg.

## Paint on wood is not paint on metal (rule 33)

- Metal: a darker, crumbling halo. Wood: it **peels**. The paint edge is crisp, flakes run 3-10 times
  longer along the grain, islands of paint stay inside the bare places, and what looks soft is the torn
  outline and a few flecks, never a gradient.
- It comes off in large patches with whole zones untouched, not as a thin bare line along every edge.
  Board edges, hardware, plinth and feet go first; panel centers keep their paint.
- The condition draws it: with wood under the paint, `chips` uses the preset `wood_flakes` (4 % of the
  surface when used, 8 % worn, 20 % heavy; raise or lower the number in `"wear"`). Measured on the original
  stool, which has lost 15 %: the flakes start at the edges and ends of the boards (36 % bare within 2 mm of an
  edge, 13 % at 12 mm, 6 % at 20 mm), a few are wide and most are small, and between them whole
  stretches of edge keep their paint. A flake in the middle of a wide face is rare.
- The paint's edge is a step of about 0.7 mm (`"step_mm": -0.7` on the layer of bare wood: millimeters, so it is right at
  every texture size; `height_offset` is not), and the paint round a flake is dirtier than the open face: L* 57 beside it,
  62 at 15-20 mm (the row's `halo`).
- Another `"seed"` in the brief is another take of the same wear: look at a few before you turn the numbers.
- The presets `peel_wood` (hugs board edges, cabinets) and `peel_wood_patches` (furniture) are for layers of
  your own; then set `chips` and `edge_wear` to 0.

## Wear follows use (rule 36, the stool)

- Bare wood sits on the feet, the foot rails and the seat with its rim; the middle of the legs stays
  painted. Dark share per height band, from the ground up: 6 2 9 8 2 2 2 1 10 9.
- Multiply the peel by a mask of use (height bands: a low ramp, a band for the rails, a top ramp with
  `"invert": true`) **inside** the mask, before its final levels, so the threshold still cuts a crisp edge.
  Multiplying the finished mask by a soft ramp left half-transparent, smeared paint.
- `levels` like [-0.8, 1] on the use mask keep a floor of wear everywhere else.
- Check 8 compares the profile by height.

## Woven strips (rule 69)

Baskets, hats, mats, blinds and chair seats of bamboo, cane, palm or bark. `wicker` draws them as strips that pass over and under each other,
along the UV axes of every island. Look in the photo for these, in this order:

- **The strip.** Count strips along something you know the size of and set `strip` in meters. Outside and inside of a basket are two parts: the
  outside is the skin of the cane (narrow strips, red-brown and speckled pieces), the inside its split face (wider, paler, streaked, no specks:
  `"specks": 0, "streaks": 1.5`).
- **The pieces.** Measured on old bamboo: the darkest tenth of the pieces lies 13 L* under the middle and is redder, the palest 8 over it and less
  yellow. Gloss follows lightness: roughness 0.30 on pale pieces, 0.49 on dark ones. `dark`, `pale` and `specks` are shares of the pieces.
- **The gaps** are narrow and only 10 to 15 L* darker. Black ones make a drawing of a basket.
- **The underside** and what stands on the ground are browner and duller; the material does that by itself.
- **The rim.** Make it a part of its own with `"where": {"line": {"points": [...], "width_m": 0.013}}` and the material `cane_bound` with the same points
  as `lines`. A ring needs 20 points or more, the first again at the end. `flat` is true for the edge of a sheet and false for a pole.
- `cane_bound` turns thin and close together look right; wide stripes in strong contrast look like a candy cane.

```json
{"name": "rim", "material": "cane_bound", "where": {"line": {"points": [[0.5, 0.97, 0.4], "..."], "width_m": 0.013}},
 "params": {"lines": [[[0.5, 0.97, 0.4], "..."]], "every": 0.007, "cover": 0.34}}
```

**With the original's normal** the strips are there already, so strips of your own lie across them. Read them first:

```
python tools/vtd_reference.py pieces <job>/ref/normal.png <maps> --width 0.009 --colors <job>/ref/basecolor.png --out <job>/pieces
```

Then `"relief": 0, "tone_from": {"source": "pieces/tone.png"}, "specks_from": {"source": "pieces/specks.png"}, "gaps_from": {"source": "pieces/gaps.png"},
"streaks_from": {"source": "pieces/streaks.png"}`. Without `--colors` every piece gets a random tone. If pieces run together, lower `--groove`; if they are cut up,
raise it. It reads bricks, tiles and planks too, for masks in layers of your own.

## Gilding: frames, mirrors, altars

Material `gilding`, class paint. Under the gold lies a red clay (bole) on plaster, so rubbing makes it darker, not brighter (rule 75).

- **Measured on an old frame.** Flats L* 50, b* 32, roughness 0.52. What stands proud 42 and 24; the clay itself L* 34, a* 13. Brown glaze in the hollows L* 33, grey dust 54 with b* 21, roughness
  0.60. Clay, glaze and dust each cover about 9 %. No metal in the maps: most old frames are bronze paint, `metallic` 1 only for leaf that still mirrors.
- **Between clay and gold** lies a rim of thin gold, brown and half a millimeter wide; crumbs of gold stay on the clay.
- **The small carving.** A game mesh stops at the large scrolls. Count the leaves or beads along one side in the photo and give `"frieze": {"pattern": "leaf_bead", "inner": [0.30, 0.33],
  "width_m": 0.018, "repeat_m": 0.031}`: it is carved into the normal, worn on its tops and dark at its foot. A straight cornice takes `"along"` and `"at"` in place of `"inner"`.
- **The parts.** Sides and back are bare or washed ocher: `gilding` with `"bole": 0`, darker, `"tooth": 1.8`, `"gloss_grain": 0.3`. The pale slip next to the picture is the same with a cream color.
- **With the original's textures** the carving is in the normal: no frieze, `"tooth": 0.6`, and `bole_where`, `glaze_where`, `dust_where` read from its color (a* over b* tells clay from
  gold: 0.42 against 0.30) with `"follow": 9`.

## Pressed board

Material `chipboard`, class wood: the back of a picture, boarded windows, crates. Noise or a plank's grain never reads as board; it is flakes that lie on each other (grunge `strands`).

- Read the length of one flake against something of known size: 0.1 m strand board (OSB), 0.03 straw or flake board, 0.008 chipboard. `width` is its share across.
- Each flake has a tone of its own (45 to 62 L*) and fine fibers along it. Dark ones lie in clusters (`dark`). Damp is grey-brown and stops at flakes (`damp`), never a soft blot over them.
- Nearly flat in the normal: the color carries it.
