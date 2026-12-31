# Plastic, rubber, glass and screens

Classes `plastic`, `rubber`, `glass`, `lens`. Rules 8, 13, 15, 34, 43, 44, 70, 78.

```json
{"object": "old television", "condition": "light",
 "parts": [{"name": "case", "material": "plastic", "color": "#23211f", "roughness": 0.4, "finish": "smooth"},
           {"name": "screen", "class": "glass", "fill": {"basecolor": "#101312", "roughness": 0.12}, "where": {"islands": [6]},
            "imperfections": {"edge_dust": 1, "smudges": 0.6, "specks": 0.8}}]}
```

## Gloss per part: level and spread (rule 13)

- The fire alarm's lever came out at 0.35 and blotchy; the original is an even 0.14. With the original's
  textures read roughness from its map, part by part. Without them read the highlights: sharp 0.1-0.25,
  soft satin 0.4-0.6, none 0.7 and more.
- A clean `plastic` part comes out at the `roughness` you write (within 0.02); a used condition adds about 0.05,
  so write that much less.
- **Molded plastic is one sheen.** Its gloss changes with the shape (sheltered duller, handled smoother:
  `exposure`), not with patches. Keep `dull` and `smudge` near 0 and `scuffs` 0; old recipes had them on.
- How grainy plastic is depends on its age, not on its gloss: smooth when clean, light or used, a mottle and a felt-like relief when worn and heavy (a can that
  stood outdoors for years, on dark plastic more than on white). A used cleaner jug has 0.11 to 0.18 L* per octave, that can 0.8.
  Black plastic shows its dust, so it gets twice the color mottle of a colored one (`plastic_gloss`, from a black console, against `plastic_colored`).
- Check 10 holds both sides: a median off by more than 0.08, and a spread over 1.6 times or under half
  of the original's. Too even fails as well.

## Use shows in the color, not in the gloss (rule 43, console)

The original's glossy black shell has one roughness of 0.27 (10-90 %: 0.26-0.34). Its color carries a fine film of
dust and hand smudges: a few L* on top, up to 7 on the front, which faces the user. So:

- soft `"channels": ["basecolor"]` layers: a faint fine `dust` on the shell and, on the front that hands and cloths reach, upright
  wipe marks (`noise`, `size_m` [0.028, 0.05, 0.028], brightness 0.075, opacity 0.6), limited by the world normal. No `smudges`: they
  read as pale clouds.
- The gloss of such a shell is even: set the part's `"exposure": {"touch": 0, "ground": 0}`, or the top comes out 0.03 glossier than
  measured and its highlights too hard in low light. A `fill` with `"class": "plastic"` does when the original is that even.
- Panels are smooth inside. Their edges carry a thin, paler and rougher line (`map:curvature`, levels [0.56, 0.74], brightness
  +0.045, roughness +0.13), broken by noise. The edge-wear preset does not belong on a molded indoor console: it left pale
  stains at the foot of the front.
- Dirt on satin side panels: only where it has a cause (rule 44, dirt.md).
- Old plastic goes chalky and pale (`fade`). White plastic shows the grime of every slot: lower `grime` when
  they look dirty.

## Screens and glass (rule 8, the TV)

- Their life is in roughness-only marks: the glass is 0.1-0.2 in the middle and 0.4-0.6 in the outer
  5 %, where dust settles, with smudges and specks between. The band is thin and soft, never a wide
  noisy frame (Vini, 15/12).
- `imperfections`, per part: `edge_dust`, `smudges`, `fingerprints`, `specks`, `hairline_scratches`, `water_spots`. Glossy plastic
  gets most of its character there too.
- Check 7: the gloss of a glass part varies, and its edge is rougher than its middle where the
  reference's is.
- Rust, chips and most dirt stay off glass by the material rules. A lens keeps a saturated color
  (class `lens`). In `render_preview.py` a texture set with "glass" in its name renders as glass.

## Molded relief is there (rule 15, the fire alarm's lever)

- Its letters and edges were flat, and it read as cardboard (15/12). Bake `--bevel-radius` (baking.md) and give
  molded print a decal with `"height": 0.1, "bevel_px": 2`. Letters that are real geometry are a part, not a
  decal.
- Check 12: the relief at 2-8 texels reaches 40 % of the reference's.
- Perforations (a speaker grille) are not covered by any tool yet: they need a mask of the reference.
- Fine relief belongs to the mold: `"finish"` `smooth` for a TV case, `textured` for a fire alarm (its fine relief was
  8 times what the library drew then). It follows the maker, not the size.

## Rubber

- Even, matte and very dark: L* 13 at roughness 0.75 on rubber tiles, 0.46 on glossy boots. New rubber
  has no flecks and no brown clouds; they come from dust and age.
- Tread, ribs and knurling that the mesh lacks are drawn round the axis: next section.
- Sheltered rubber is much rougher (+0.24 on a tyre), contact makes it smoother.
- Its own texture set gets no grain (rule 34): a green stipple over the smooth boots came from that.
  The build leaves a part alone whose `"textures"` is a folder; `"grain"` on the part forces it.
- Dust on glossy rubber stays at 0.15, water stains at 0 (dirt.md).

## Old rubber and what a mold repeats (rule 70)

Tires, tracks, rollers, mats, hoses and seals after years outside. Material `rubber_aged`; measured on an old road tire:

- **The film.** Three quarters of a tread lie under a grey-brown film (L* 17 to 21, #37332f, roughness 0.60). Where it tore, the rubber is
  nearly black (L* 4, #0e0d0b, 0.72). The edge is bitten at every size and holds pale crumbs of mud. One grey all over is a new tire in fog.
- **The side wall** is darker (median L* 4) and carries the film as a veil in wide soft patches, more of it toward the rim, where water stood:
  `"bloom": 0.4, "film": 0.55, "torn": 0.7, "bloom_size": 0.16`. The same torn film as on the tread looks like camouflage there.
- **The inside** never saw sun or road: brown, dull everywhere (roughness 1), hardly any relief. Give it `"polish": 0, "dust": 0, "cracks": 0`.
- **The grooves** take a fifth of a tread. Floor L* 3, brown-black, roughness 1, whatever lies on top.

`pattern` draws them in space round the axis, so no seam cuts them: `road` (car), `ribs`, `blocks` (truck, tractor), `sidewall` (teeth,
rings, seams of the mold); `["road", "sidewall"]` on a tire in one part. Count the blocks in the photo: 30 round a car tire, 75 lugs at the
shoulder. For another count or shape write strokes in place of the name, one repeat each:

```json
{"pattern": [{"points": [[0.5, 0.8], [0.54, 0.7], [0.27, 0.55, 0.3]], "times": 60, "width_mm": 5, "mirror": true}]}
```

`points` are [along one repeat, across, depth]: across is 0 in the middle of the tread and 1 at the shoulder; with `"on": "side"` 0 is the
rim and 1 the shoulder. A roller, a knob or a ribbed cap takes the mask source `molded` in a layer of any material.

**With the original's normal** the grooves have their relief: `"depth_mm": 0`, and a black and white mask of them in `grooves_from`, else
their floors stay the color and gloss of the blocks. In the original's roughness they are the whitest part of the tread.

Molded letters are a decal with `"around"`, a `height` and the color of the film; side walls carry them on a circle.

## Plastic that lived outdoors (rule 78)

Canisters, crates, barrels, garden furniture, buoys, toys left in the garden: `plastic_aged`; "old plastic can" in a brief's words gives it by itself. `plastic` is for what stays indoors or is clean.

```json
{"object": "old crate of weathered plastic", "condition": "worn",
 "parts": [{"name": "body", "material": "plastic_aged", "params": {"color": [0.5, 0.23, 0.17], "oil": 1, "print": 1, "print_where": {"source": "decal", "image": "panel.png", "at": [0.5, 0.4, 1], "normal": [0, 0, 1], "size_m": 0.14}}}]}
```

Measured on a red container of 35 cm:

- **Two surfaces, not one.** A quarter of it shines (under 0.35), a fifth is dull (over 0.8), and little lies between. Dull share from the foot to the top: 62, 53, 43, 16, 18 %.
- **The crust shows in the gloss.** Its color is within 2 L* of the film beside it. Its outline is crisp and crumbly down to a millimeter, thin shining cracks run through it, and small bits lie beyond it.
  Its thickness is 0.1 mm: do not emboss it.
- **The color changes softly.** From L* 30, a* 15 at the foot (brown film) to L* 33, a* 30 on the shoulder; what looks up is bleached pinker (L* 37, a* 22). Edges that hands rub are brighter and more orange, never chalky:
  `fade` and `edge_wear` of the condition stay off this material.
- **Crumbs of earth** (L* 38, b* 18) are small, crisp and gathered: 10 % at the foot, a few up to the top. Dark marks of paint and tar (0.5 %) lie in groups.
- **Oil** runs from the mouth: 0.13, a tint (x 0.45) and not a color, so the plastic shows through. `runs` 9, `run_length` in meters; pools and smears in `oil_where`.
- **A print** leaves in torn patches, with specks along their border, and is whole beside them. Ink by ink: `print_where`, `print_2_where`, and `print_worn_where` for the side that has gone. A sticker is a decal.
- **With the original's textures**: `follow` 9, `soft` 7, masks from its color (`film_where`, `fade_where`, `crumbs_where`, `scuffs_where`) and from its roughness (`mud_where` over 0.8, `haze_where` 0.5 to 0.75, `oil_where` under 0.2).
