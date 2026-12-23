# Glazed ceramic and bare clay

Bare clay (terracotta, flower pots, roof tiles) is at the end of this page.

Class `ceramic`, material `ceramic_glazed`. Rule 50 (Poly Haven `ceramic_pot`, 21/12), and the sheltered faces of
rule 49. Parameters: `library/materials/README.md`. Worked example: `examples/ceramic_pot`.

```json
{"object": "old glazed stoneware pot", "condition": "light",
 "parts": [{"name": "body", "material": "ceramic_glazed", "color": "#a7916e", "roughness": 0.5},
           {"name": "neck", "material": "ceramic_glazed", "color": "#654c2e", "roughness": 0.62, "where": {"islands": [8]}},
           {"name": "lid", "material": "ceramic_glazed", "color": "#6e6251", "roughness": 0.42, "where": {"islands": [5, 7]},
            "params": {"lustre": 0.7}}],
 "underside": {"only": ["neck"]}, "interior": {"floor": 0}}
```

One part per glaze: body, neck and lid each have a color, a gloss and an age of their own. `defaults` counts material
words double, so "glazed ceramic pot" is pottery and "brass pot" cookware.

## The glaze: how it flowed

- **The glaze varies with its thickness, and thickness follows the form.** Convex places: paler, glossier (0.30-0.35), clay
  showing on the thinnest (`breaks`, `break_color`). Hollows: darker, redder, matte (0.72-0.82; `pool`). A wall clear of hollow
  and overhang carries a light torn band (`bands`, for the neck of a jar). Under an overhanging lip a dark wet roll
  (`lip`). `flow` is a few separate runs of unequal width, never even streaks: those read as wood.
- **A second glaze lies where the surface bulges and looks up** (rim, shoulder, handle tops, knob): `reactive`,
  `reactive_share`, colors `reactive_a/b/c`, all off by default. Give the handles their own part.
- **Stains are a two-hue haze (grey, ochre) with crisp crackle and upright streaks inside it** (`stains`, `flakes`), from
  above, calm glaze below.
- `drips`: dark runs from the shoulder of a form. `crawl`: black ragged streaks for a pot's bottom.
- The large bands run **round** the pot even though the fine detail runs down. Wide dark columns down
  the neck were the first try, and wrong. Check 28 compares the direction of the color detail: a plastic
  stand-in had 0.38 against 0.23.
- Tones are tints, never a fixed step of brightness: -0.14 on a dark glaze makes hard one-texel edges, a
  tint of 0.7 does not.
- **Glaze is glass.** Its fine relief is 0.1 or less; only throwing ridges (`ring_relief`, with a part `"relief"` of
  6-12) and grit or raw clay (`grit`, `unglazed`) reach the normal map.
- Its gloss changes a lot between rings, neck and recesses (spread of the large gloss tone 0.13; ours
  was 0.03), and sheltered places are 0.3 rougher. That is `exposure`; leave it on.

## The stains: from above

- The original's body is calm and pale in its lower fifth (L* 62) and stained in its upper half (46-47):
  spills from the rim, the lid and the hands run down and fade out. The material's stains follow each
  part's own height (`"per": "part"`), `stain_low` and `stain_high` say where they fade in. Spread over the whole body they
  read as random dirt (rule 47).
- They are small crisp flakes and crackle, warm yellow and orange beside olive. Large soft grey-green
  smears and curtains of streaks read as wood.
- **The clean color is the calm band, not the median.** The body's median (#947a51) is half stain; its
  lower band (#a79065) matched the photo's main cluster (#a7916e) and brought the score from 25 to 10.
- The photo's light makes neck, lid and bottom 6 to 15 delta E lighter than they are: compare one known part
  and correct the others by the same step.

## Lustre

A lustre glaze is part metal: metallic 0.23-0.57 with a quarter of the texels past 0.5, and those
lighter. `lustre` 1.0 gives a median of only 0.2 on this lid (original 0.4), so go up to 1 (check 14 also compares the light end).

## Sheltered faces

- `"underside": true` or `{"amount": 0.8, "only": ["neck"]}` darkens faces that look down under an overhang. The lid's
  flange is L* 11-18 although the near occlusion calls it open (0.92).
- `"interior"` ages inside faces: the inside of the handle loops is 20 L* darker than their outside. It needs
  `--ao-far` in the bake. Check 27.

## Still open

Single-texel specks (check 31) are 2 to 6 times the original's, the lustre is too weak, and from a photo alone the pot has almost no relief.

## Bare clay: terracotta (rule 61)

Class `clay`, material `terracotta`. Poly Haven `planter_pot_clay` (23/12), beside its roof tiles and floor tiles. Worked example: `examples/planter_pot`.

```json
{"object": "old terracotta flower pot", "condition": "worn",
 "parts": [{"name": "pot", "material": "terracotta", "color": "#a3644f", "roughness": 0.52},
           {"name": "rim", "material": "terracotta", "color": "#a86a4c", "roughness": 0.68, "params": {"firing": 1},
            "where": {"band": {"axis": "up", "at": 1.0, "width_m": 0.034}}}],
 "filled": {"with": "soil", "level": 0.66}}
```

- **Stains take the red and the gloss, not the light.** The whole pot stays within L* 43-51. Clean wall: a* 22, roughness 0.51. Under
  the brown film: a* 12, roughness 0.62. Where the soil stood: a* 6, roughness 0.83. Redness and roughness go together (0.89);
  with a dark dirt fill they do not (0.03). So a stain on clay is an `adjust` with a tint, a lower saturation and more roughness. Check 39.
- **The film sits where the wall was wet**: a belt round the belly, clear of the rim and the foot, with torn edges. Condition `worn`
  draws it (`stains`). It is twice as busy as the clay under a millimeter: its grain is `terracotta_film` in `library/spectra.json`.
- **Salts gather inside the film** (`salts`): a thin ochre bloom, and in it pale crumbs of half a millimeter to three. Crumbs in one flat color
  with one hard outline looked like glued-on paper.
- **What it held left a line** (`filled`): below it one calm brown on every ring, along it a band of algae that comes and goes and is the
  dullest place of all, above it damp and salts. `level` is the height of the line, 0-1 of the object. Leave `interior` out then.
- **The potter's rings are level and stay inside**; outside they were wiped. `rings` and `rings_inside` are 0 for molded pots, bricks and tiles.
  Against the original's own normal map set both to 0 and clean it with `--threshold 0.05`: at 0.12 the rings go.
- **The rim is another color**: rubbed through the fired skin, more orange and duller. Give it a part.
- Splashes of lime or paint are one-off marks: a layer of your own (`splatter`, blurred, then torn with fine noise), one to four of them, and only
  if the photo shows them.
- A sealed floor tile is the opposite: a dark even red, glossy where it is worn.
