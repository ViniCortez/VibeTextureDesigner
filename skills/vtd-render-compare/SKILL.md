---
name: vtd-render-compare
description: Use before showing or judging any texturing result (VibeTextureDesigner or any PBR set) against an original texture set, a reference photo or an earlier version - a multi-step visual comparison with enhanced boards (saturation, median, luminance levels, high-pass, pale and dark spot maps, hue difference, geometry over dirt), per-region analysis of amount AND position of every kind of mark, and a ranked list of differences with a verdict. Load together with vtd-texturing; it is mandatory before telling anyone a result is good.
---

# Comparing a result with its reference

A score can go down while the result gets worse to the eye: the jerrycan's total improved
while VTD painted large pale clouds all over the panels that the original never had (Vini,
18/12: "you added many more white, pale spots than the original, and placed completely wrong;
you don't seem to analyse the final renders well"). A glance at two renders side by side
misses that kind of error, because the eye reads the overall color and the big shapes first.
This skill makes the comparison slow and explicit. The eye wins over any number; when they
disagree, fix the number afterwards.

Script: `tools/vtd_compare.py` (numpy and pillow only). Results go to a folder of boards
(result on the left, reference on the right) plus `report.md` / `summary.md` with the verdict.

## 1. Same conditions or no comparison

The result and the reference must be rendered with the same mesh, camera, HDRI, exposure,
resolution and sampling. `vtd_compare.py review` does it for you:

```
python tools/vtd_compare.py review --mesh <asset> --tex <job>/tex --ref <original textures> \
    --maps <job>/maps --recipe <job>/recipe.json --out <job>/review
```

It renders both with `render_preview.py --compare` (Cycles, 32 samples, 900 px, hero plus four
sides at 300, 30, 120 and 210 degrees), compares every view (`render`) and the texture sets in
UV space (`maps`), and merges the differences into `<job>/review/summary.md`. With renders
already made, `vtd_compare.py render <res_prefix> <ref_prefix> --views hero,orbit_300,... --out
DIR` compares them; `vtd_compare.py maps RES_TEX REF_TEX --maps BAKED --recipe R --out DIR`
compares only the textures. If one side looks darker or lit differently in `01_board`, stop:
fix the lighting (or a broken map, see vtd-texturing section 7) before reading anything else.

With only a photo as reference, render the result from the photo's angle and crop both to the
object; `render` works on any two images of the same size with a flat background.

## 2. Read every board, in this order

| Board | What it shows | Look for |
|---|---|---|
| `01_board` | result, reference, delta E heat map | the overall read; where the heat map is hot |
| `02_saturation` | saturation x2.5 | hue drift (pink vs orange paint), tinted dirt, rust that reads as paint |
| `03_median` | median filter, levels of the reference | only the large shapes: blotches, clouds, streaks, gradients |
| `04_levels` | luminance with stretched levels | light and dark areas the color hides |
| `05_highpass` | image minus a blur | the fine detail: grain, scratches, flecks, how crisp they are |
| `06_pale` | pale spots: small flecks red, large clouds yellow | how many pale marks and WHERE (edges? panel centres?) |
| `07_dark` | dark spots: small flecks blue, large clouds cyan | dirt and grime: amount and placement |
| `08_hue` | hue, chroma and lightness difference maps | which regions drift and which way |
| `09_regions` | the regions with pale share result / reference | the region split behind the table |
| `10_edges` (UV) | creases red, convex edges green, dark marks white | does the dirt follow the creases and edges, or float beside them |
| `11_rough_*` (UV) | roughness: median shapes, gloss/dull spots, high-pass | cloudy gloss patches vs fine streaks; where the dull marks are |

For each board write one line: what the result does differently from the reference, in which
region. Do this before opening `report.md`, so the numbers check your eye and not the other
way round. Then read the ranked table and find on the boards every critical line.

## 3. Regions: amount and position

The script splits renders into the silhouette rim band and a 3x3 grid over the object, and
UV textures into creases, edges and rims, cavities and open panels (from the bake). For every
region and both images it measures mean color, hue, chroma, large-scale lightness variation,
fine detail, and the share of pale and dark flecks and clouds (and in UV the same for
roughness). Position is measured on the whole object: how well the two spot-density maps
correlate, and what share of the result's spots sit where the reference has almost none
(`misplaced`), and the other way round (`missing`).

Amount alone is not enough: a result can have the right share of pale spots and still put
them in the panel centres when the reference has them on the rims. Read `misplaced` for every
kind of mark.

Amount and place are still not enough: the jerrycan once matched the reference's share of
small pale flecks (0.9 % vs 0.8 %) with rows of round near-white dots where the original has
faint pinkish scuffs, and they read as salt. So the report also measures the flecks' shape:
`streakiness` (structure-tensor coherence of the fleck mask, 0 round dots, 1 scratches and
streaks), their L* step over the surroundings, and the chroma pale flecks lose (white chalk on
red paint loses far more than faded paint). Round dots where the reference has streaks, or
flecks 1.3x greyer or 1.6x stronger than the reference's, are critical.

Then crop the same area of both renders large, side by side, and look at it: the boards are
900 px for the whole object, and a row of 3-pixel dots is easy to miss there.

When the object has parts the automatic regions do not separate (a lid, a handle, a label),
add your own reading of them from the boards.

## 4. Verdict and what to do with it

The report ranks every difference as critical (wrong place or shape, wrong color or hue, marks
much more or much less than the reference), medium or small. The verdict is "not done" while
one critical difference stands.

- Never tell the user a result is good while a critical difference stands. Say what is still
  different, with the board that shows it.
- Turn every critical difference into a change in the system (a mask source, a preset, a
  default, a rule in vtd-texturing and a check in `tools/vtd_check.py`), not a manual tweak of
  one prop. Then run the comparison again.
- When you show a result, bring `01_board` of the hero view and the enhanced board that
  proves each point (for spots, `06_pale` / `07_dark`; for gloss, `11_rough_spots`).
- Before reporting, check that no point the user already corrected came back (vtd_check.py
  covers the rules; the boards cover what the checks cannot see).

## 5. Thresholds

Flecks: CIE L* more than 6 above (pale) or below (dark) the average within 2.5 % of the
object's size. Clouds: the median-filtered image more than 4 L* above or below the object's
large-scale average (12 % of its size). Roughness: 0.08 for flecks, 0.06 for patches. A share
difference is critical outside 0.5x-2x when the shares differ by more than 1 % of the region;
placement is critical when more than half of the result's spots sit where the reference has
none. The constants are at the top of `tools/vtd_compare.py`; change them there, with the prop
that proved them wrong, not per run.
