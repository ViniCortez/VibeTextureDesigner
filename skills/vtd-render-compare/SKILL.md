---
name: vtd-render-compare
description: Use before showing or judging any texturing result (VibeTextureDesigner or any PBR set) against an original texture set, a reference photo or an earlier version - same light and camera for both, the worst places at full size, a low light that shows relief and gloss, enhanced boards (saturation, median, high-pass, pale and dark spots, hue), and per region how much of every kind of mark there is and WHERE. Load together with vtd-texturing; it is mandatory before telling anyone a result is good.
---

# Comparing a result with its reference

> "you added many more white, pale spots than the original, and placed them completely wrong; you
> don't seem to analyse the final renders well" (Vini, 18/12)

The score had gone down that day while the picture got worse. Two renders side by side hide that kind of error, because
the eye reads the overall color and the big shapes first. This makes the comparison slow and explicit. **The picture
wins over any number**; when they disagree, look again, then mend the number.

## 1. The same conditions, or no comparison

```
python tools/vtd_compare.py review --mesh <asset> --tex <job>/tex --ref <job>/ref --maps <job>/maps --ruler <job>/maps_ref --recipe <job>/recipe.json --out <job>/review
```

It renders both with one command (Cycles, 32 samples, 900 px): hero plus four sides in neutral light, hero and 210 degrees again in a
low light. Then it scores the textures with `vtd_look.py`, compares every side and the maps in UV space, and writes `summary.md`.
About 5 minutes on four cores. `--ruler` is the maps folder that holds the original's regions (original-textures.md in the
vtd-texturing references); without it the regions are the result's own.

- `--hdri courtyard` is the old warm light. It turns black plastic brown and olive gold: never judge color in it.
- If one side is much darker, look at its maps before the light: a metallic or roughness map that is white everywhere is a broken
  download.
- `--photo-only` for a prop made from a photo or a sentence, checked against an original it never saw: marks are judged by amount, strength
  and shape on the whole object, not by place. Without it such a prop always ends in "critical differences: not done".
- `--skip-render` takes the renders that are already there.
- Only textures: `python tools/vtd_compare.py maps <tex> <ref> --maps <job>/maps --out <dir>`. An earlier version works as `--ref` too.

**With only a photo**: render the result from the photo's angle (`render_preview.py --orbit <degrees> --hdri neutral`), cut both to the
object on a flat background, the same size, and run
`python tools/vtd_compare.py render <result.png> <photo.png> --out <dir>`. Colors and spots then compare roughly; places must be
judged by eye.

## 2. Look, in this order

Start with `worst_places.jpg`, `low_light.jpg` and `all_sides.jpg`, original beside or above the result.

1. **`worst_places.jpg`**: the places whose textures differ most, at full resolution. For each say what kind of difference it is: color,
   a missing mark, a mark too many, blur, noise.
2. **`low_light.jpg`**: lights that graze the surface. Is the relief the same kind (creases, dents, grain) or bumps? Are the same
   places glossy and dull? Judge bare metal here: in neutral light it looks like clay on both sides.
3. **`all_sides.jpg`**: the whole object. Overall color, how much of it is worn, where the dirt sits, is there calm.
4. Then the boards that the table in `summary.md` names, in the folder of each side:

| board | what it shows | look for |
|---|---|---|
| `01_board` | result, reference, heat map | where the heat map is hot |
| `02_saturation` | saturation x2.5 | pink against orange paint, tinted dirt, rust that reads as paint |
| `03_median` | only the large shapes | blotches, clouds, streaks |
| `04_levels` | stretched lightness | light and dark areas the color hides |
| `05_highpass` | only the fine detail | grain, scratches, how crisp they are |
| `06_pale`, `07_dark` | small flecks (red, blue) and large clouds (yellow, cyan) | how many, and WHERE: edges, or panel centers? |
| `08_hue` | hue, chroma, lightness apart | which region drifts, and which way |
| `09_regions` | the regions, with their pale share | which region a line of the table means |
| `10_edges` (UV) | creases red, edges green, dark marks white | does the dirt follow the creases, or float beside them |
| `11_rough_*` (UV) | gloss: large shapes, spots, fine detail | cloudy patches against fine streaks |

**Write one line for each picture before you open the numbers**: what the result does differently, and in which place. So the numbers check
your eye, and not the other way round. Then cut the same area out of both renders, large, and look at that: a row of dots three pixels
wide is easy to miss at 900.

## 3. Amount, place, shape

A mark can be right in one way and wrong in the other two.

- **Amount**: the share of each region (creases, edges and rims, cavities, open panels; in renders the rim and a 3x3 grid) with pale, dark,
  glossy and dull flecks and clouds.
- **Place**: `misplaced`, the share of our spots that sit where the reference has almost none, and `missing`, the other way round. The
  right number of pale spots in the panel centers is wrong when the original has them on the rims.
- **Shape**: `streakiness` (0 round dots, 1 scratches), the step in lightness, and the color a pale fleck loses. The jerrycan once
  matched the original's 0.8 % of flecks with rows of round near-white dots, where the original has faint pinkish scuffs: they read as salt.

Parts that the regions do not separate (a lid, a label) need your own line.

## 4. What to do with it

- The renders rank nothing: a flat fill can be closer per pixel. The scores come from the textures: `character` always, `match` only
  against original textures (measuring.md).
- The table lists differences as critical, medium or small. Against a photo-only result many "critical" lines only say that the
  marks sit elsewhere, so use it as a list to work through, not as a score. Never call a result good while a critical line stands
  that you can see in the picture.
- Turn each real difference into a change of the system: a brief key, a mask, a material, a rule with a check. Not a patch on one
  prop. Then run the review again.
- Before you report, check that nothing the owner has already corrected came back ("Look for these" in vtd-texturing, section 7).
- When you show a result, show `all_sides.jpg` or the hero board, the picture that proves each point, and **what is still different**, first.

## 5. Limits behind the table

A fleck is over 6 L* from the average within 2.5 % of the object's size; a cloud stays over 4 L* from the average within 12 % after a
median filter. In gloss: 0.08 and 0.06. A share is critical outside 0.5-2 times the reference's when they differ by more than 1 % of the
region, a place when more than half of the spots sit where the reference has none. The constants stand at the top of `tools/vtd_compare.py`;
change them there, with the prop that proved them wrong, never for one run.
