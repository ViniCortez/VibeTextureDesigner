# Glazed ceramic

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

- **Fine vertical runs** of about 4 mm. **Darker, glossier pools** where it collects: creases, the foot of
  a neck, under a rim (a level ring). **Paler where it breaks** thin over a rim or a handle. Faint
  throwing rings.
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
lighter. `lustre` 0.7 for the lid (check 14 also compares the light end).

## Sheltered faces

- `"underside": true` or `{"amount": 0.8, "only": ["neck"]}` darkens faces that look down under an overhang. The lid's
  flange is L* 11-18 although the near occlusion calls it open (0.92).
- `"interior"` ages inside faces: the inside of the handle loops is 20 L* darker than their outside. It needs
  `--ao-far` in the bake. Check 27.

## Still open

A second glaze color in one part (the lid's teal, orange and red speckles, the two-toned neck) has no
parameter: give it a part, a mask or a decal.
