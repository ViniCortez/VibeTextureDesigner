# Bare metal

Steel, iron, zinc, aluminum, copper, brass, chrome: classes `metal` and `chrome`. Rules 6, 7, 19, 20, 21, 42, 48, 49.
Under paint see painted-metal.md. Parameters: `library/materials/README.md`.

```json
{"object": "brass pot", "condition": "used", "interior": true,
 "parts": [{"name": "body", "material": "brass", "color": "#c59368", "roughness": 0.3},
           {"name": "knob", "material": "wood_varnished", "color": "#4a2f1d", "where": {"islands": [3]},
            "params": {"direction": "grain"}}]}
```

## Its color is not the photo's main color (rule 48)

A polished pot mirrors the dark room: its main clusters were #773c08 and #552907. `vtd_prop.py palette photo.jpg --metal`
reads the light but not white band instead (the 70th to 92nd percentile of lightness): #d4976c, against #c59368 on
the original (delta E 5.4).
Clean iron and steel reflect 0.5-0.6 (sRGB 190 and up), gold and copper have strong color. Dark metal is
oxide, dirt or age, so make it with those.

## Is it still metallic? (rules 7, 19)

- Metal under dirt stays metal: the cart's hubcaps had lost it. Without a reference check 4 wants a mean
  metallic of 0.5; with one, check 14 compares level and share per part.
- Old unpainted steel that shows **crisp cast shadows** in the photo is oxidised and hardly metallic: median
  0.05-0.15, at most 8 % of the texels past 0.5. The rack's shelves are a fill, not `steel_bare`:

```json
{"name": "shelves", "class": "metal", "fill": {"basecolor": "#7d736b", "roughness": 0.75, "metallic": 0.08},
 "imperfections": {"corrosion_pits": 1, "polished_scuffs": 1, "worn_metal_grain": 1}}
```

- `worn_metal_grain` brings metal back in single grains (up to 0.6) where the sheet is rubbed, `polished_scuffs` are
  short smooth scratches in varied directions, `corrosion_pits` patches of small dark pits. None has
  relief: old sheet is nearly flat in the normal map (rule 21).
- Used metal is dull. `tarnish` in the condition does it for steel; in a hand-made recipe put a dark film
  first and the metal over it at 40-70 % opacity.
- Sharp highlights only where it is polished by use (roughness 0.2-0.4). Rust and dirt are rough and not
  metallic. In between, metallic may be anything: it is not a switch.

## Read each face as its own material (rule 20)

A part that is darker on a lit face is another finish, not a shadow: the rack's floor bars and the
undersides of its shelves are dark brown steel. Give them their own part, color and roughness.

## Rust: only on iron and steel, and never a flat color (rules 5, 6)

- `rust_edges` begins where water stays and paint is thin; `rust_spots` breaks through open faces and is a
  strong statement. Only steel and iron rust: asked for on brass or aluminum, the build prints a line
  and leaves it out.
- Rust has a surface of its own: rougher than the metal round it (15/12, ammo box), with bumps of a few
  millimeters and clustered pits. `"effect_relief": {"rust": 1.4}` for pitted rust. On scans it needs more: about 4.
- Orange only at thin fresh rims. The body is brown (#6b3d25 by default), drifting between dark scale and
  dusty orange. `iron_rusted` works every tone out from its `color`.
- A stain that ran out of rust is flat.

## Bare sheet that rusts away (rule 64)

A tank, a stove pipe, a panel or a roof whose paint is gone: `steel_rusting`. Measured on old sheet steel:

- Rust starts in points and grows outward, so it stands in round spots of 3 to 25 mm that meet. The gloss follows the
  color (0.75): rough where it is orange, smoother where it is brown.
- **Its border is not a cut (rule 65).** From the heart outward: brown gone grey (#876557, 0.47), then two or three millimeters of
  deep orange (#906246, 0.65) with embers in it, and in that a thin, broken line that is the lightest and yellowest place of
  all (#c98b4e, 0.77), once or twice round. The steel beside it is stained warm for half a centimeter and has no dark outline.
  Where spots have met, some of their lines stay as a net; holes that the closed rust leaves have the same border.
- The fire scale passes over too: smoke on the steel above it and a fringe of orange rust along its edge.
- **It is a film.** Its fine relief is that of the steel beside it (0.9 times). `iron_rusted`, thick scale with bumps and pits,
  had 9 to 15 times too much; it is for castings, chains and plate that has rusted for decades.
- The steel between is dull, blue-grey in clouds, roughness 0.42 and hardly metallic (0.33). Nothing on it is bright.
- **Heat decides where.** Next to the fire lies dark red scale (#5e3c2f, 0.5); above it the sheet stays bare, since the
  water was driven off; farther on it rusts all over. Ribs and seams rust first.

```json
{"object": "old brazier", "condition": "heavy",
 "parts": [{"name": "sheet", "material": "steel_rusting", "params": {"rust": 0.7, "burnt": 1, "bare": 3.5}}]}
```

- `rust` is a share of the surface (the condition sets it: used 0.2, worn 0.45, heavy 0.8). `burnt_zone` and `bare_zone` are
  heights. Read both off the photo.
- With an original, give the places as soft masks instead: `"rust_where": {"source": "steel.png", "invert": true}`, its metallic map
  stretched to 0-1 and blurred by 5 texels, and `"bare": 4, "gather": 0.5`. The spots then stand where its steel is not.
- Rust that breaks through paint has the same border: `rust_spots` brings its rim and a stain round it. On painted steel plate the
  paint goes 27 % of the way to the rust at 2 mm and 12 % at 5 mm. Peeling paint on wood or plaster is a cut: 1 to 13 % at 2 mm.
- Mold and lichen grow the same way: `{"source": "dissolve", "shape": "colonies"}` (recipe.md).

## Cast iron

Manhole covers, stoves, pans, bench ends, machine frames: `cast_iron`. Measured on a manhole cover (23/12):

- Its skin is the mold's sand: the strongest fine relief of all metals, 4 times that of rust at one texel. `"params": {"skin": 1}` for raw
  castings, 0.5 for a pan, 0.1 for what is machined or walked flat. It does not dent.
- Outdoors it turns brown all over, one dull tone (#674d3f, roughness 0.82) with hardly any drift, not in flakes. `rust` is the share that has turned; the
  condition sets it (used 0.12, worn 0.35, heavy 0.8). Where feet or hands go it stays dark and smoother, and the two mix softly.
- So a cover is two parts: `{"material": "cast_iron", "params": {"rust": 1, "skin": 1}}` for the body, and for the walked top
  `"where": {"position": {"axis": "up", "min": 0.95}}` with `"params": {"rust": 0.4, "skin": 0.4}` and a color toward blue (#484d50).

## Forged iron (rule 62)

Hoops, hinges, nails, chains and handles of a smith keep a black oxide skin: `iron_forged`, #5f5550 at 0.56, metallic 0.95, darker and
rougher (0.74) where they are sheltered, smoother (0.48) along their edges, never bright. More in wood.md, "Old bare wood".

## Copper alloys (rule 48, brass pot)

Real aged brass is one metal whose tone drifts between copper and a greenish beige in torn patches (`tone`), with
small soft dark crumbs in clusters and level trains (`flecks`), pin-prick pits that spark in a highlight (`pits`), level
wiping lines in the gloss (`lines`), a slow undulation (`dents`), rims rubbed bright in the metal's own hue (`polish`)
and, with `verdigris`, unbroken green lines in the grooves. Every tone is a tint of `color`. The crumbs have no
relief: given depth they made the wall look pock-marked. The first version drew the tarnish as noise of object size: olive camouflage on every face,
long bright scratches, round dark dots, 151 critical lines in the review. Copper drifts between rose and brown; green (`patina`) is off until the reference shows it. Dents
bend the highlight a little: a perfectly smooth highlight looks like plastic.

Check 31 finds the swarm: texels that stand out alone, over twice the original's share.

## The inside ages apart (rule 49, brass pot)

- Outside, polished and handled, the original is L* 65-77. The inside walls, the inside floor and the underside of the
  lid are 15 L* darker, darkest low down (8 more in the lowest fifth), and inside one face the tone
  varies by only 6 L*. VTD had drawn the same random tarnish everywhere.
- Bake with `--ao-far <object size>` and write `"interior": true`, or
  `"interior": {"color": "#8a5a3c", "amount": 0.8, "floor": 0.5}`. It ages the color of each metal, chrome and ceramic part;
  `color` says what the inside becomes. Check 27: outside minus inside within 6 L* of the original.
- Covered convex edges are the exception: a lid's edge and a pot's mouth are 17 L* **lighter** than the open wall on both
  pots, because hands reach them. For bare metal and glaze `interior` and the shelter exposure leave them alone
  (`map:curvature_wide` above 0.6 to 0.7).

## Sheet, zinc, aluminum, chrome

- Finishing lines are in the gloss, never grooves. They are 2 mm and finer, so a map whose texel is over
  1 mm does not show them.
- Thin sheet needs `--curvature-distance` near the sheet's thickness, or every face counts as an edge
  (baking.md). The bake flattens bevels whose rays hit the other side of the sheet.
- Zinc: patches of 1-4 cm, each with its own gloss and grey, jagged, with no line round them.
- Chrome does not fade, and takes little dirt and next to no rust.
- A small polished part that the original paints flat (a logo, a lock) is a fill with `"class": "metal"` and
  `"mottle": 0.2`, not `steel_bare` with its lines. Read small inlays per texel: original-textures.md (rule 42).

## Looking at it

Neutral light makes bare metal look like clay, on both sides alike. Judge it in `low_light.jpg`.
