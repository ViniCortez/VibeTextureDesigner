# Plastic, rubber, glass and screens

Classes `plastic`, `rubber`, `glass`, `lens`. Rules 8, 13, 15, 34, 43, 44.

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
- Tread, ribs and knurling belong to the mesh. A smooth tyre wall takes `"relief": 0`.
- Sheltered rubber is much rougher (+0.24 on a tyre), contact makes it smoother.
- Its own texture set gets no grain (rule 34): a green stipple over the smooth boots came from that.
  The build leaves a part alone whose `"textures"` is a folder; `"grain"` on the part forces it.
- Dust on glossy rubber stays at 0.15, water stains at 0 (dirt.md).
