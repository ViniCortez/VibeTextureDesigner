# Against the original textures

When the asset has finished textures (a Poly Haven model, a client's old set) and the job is to rebuild or
match them with VTD's own colors and wear. Rules 11, 12, 17, 25, 42. Worked examples: `examples/gaming_console`,
`examples/polyhaven_generator`, `examples/polyhaven_toolbox`. To keep the textures and only add dirt: dirt.md, last section.

What is taken from the original: which part is which, the shape detail of its normal map, printed art, clean
colors and gloss per part. What VTD makes: the materials and all the wear. Never copy the wear itself.

## 1. The original as PNG

```
python tools/fetch_material.py get polyhaven:<id> --out <job>/ref --format png
blender -b --factory-startup -P tools/blender/convert_textures.py -- <folder with EXR or JPG> <job>/ref
```

- The first line is all a Poly Haven asset needs (its geometry comes with `model polyhaven:<id> --out <job>/model`); the second
  turns any other folder of EXR, JPG or TIFF into PNG with the names the tools read.
- PNG, not JPG, for anything you measure against.
- **Look at each map before you trust it (rule 11).** A roughness or metallic map that is white
  everywhere is a broken download: Poly Haven's ammo can came that way and rendered as black matte
  metal. The tools warn and leave it out; say so to the user, who may fetch it again.

## 2. The ruler

Copy the baked maps to `<job>/maps_ref` and read the original's regions into the copy. `vtd_look.py`, `compare` and
`vtd_compare.py review --ruler` measure there; the build overwrites `material_id.png` in the working folder.

```
python tools/vtd_reference.py ids <job>/ref <job>/maps_ref --swatches swatches.json --preview regions.png
python tools/vtd_reference.py measure <job>/ref <job>/maps_ref --covered
```

`swatches.json` names each material you see: `{"<region>": {"class": "paint", "basecolor": "#833725", "metallic": 0.0, "roughness": 0.66}}`.

- Every UV island takes the material most of its texels are nearest to. It splits per texel only where
  the material **class** changes, so worn specks and dirt never become a region (rule 46); islands under 2000 texels keep their tones. `--split any` splits
  between any two swatches: only for a real two-tone part without dirt.
- One island over the whole object (a box) cannot be voted: read the regions per texel, as
  `examples/cardboard_box/ref_masks.py` does.
- `measure` prints clean color, roughness with its spread, and metallic per region. Those are your brief's numbers.

**Find the parts before you tune anything (rule 17).** Islands that are dark grey and rough in the original
are a dark plastic, not the body color: on the alarm that was the slot and the sides of the raised letters.

**Small inlays per texel (rule 42).** Logos and icons are too small for the vote: 0.9 % of the console is
metal, and all of it went to the plastic round it. Take them from the original's metallic map (threshold
0.5, opened and closed by one texel) and split them by lightness: the polished logo is #eeeeed at
roughness 0.2, the metal round the ports #2e2e2d. One swatch for both rendered the logo dull grey. Check 14
compares the light end of every metal part.

In the brief, `"where"` takes the islands, or `{"mask": "<job>/metal.png"}`, an image that is white where the part is. On a mesh of a hundred
islands one of the original's maps often is that image; this picks everything that is metal:

```
python -c "import numpy as np; from PIL import Image; a = np.asarray(Image.open('<job>/ref/metallic.png')); Image.fromarray(((a > a.max() / 2) * 255).astype('uint8')).save('<job>/metal.png')"
```

- The build prints the share of every part: a wrong mask shows there at once.
- Images that a brief names are looked for beside the recipe, then beside the brief, then in the folder you run in.
- For several regions write one mask each, as `examples/gaming_console/make_masks.py` does.

## 3. The shape detail

```
python tools/vtd_reference.py clean-normal <job>/ref/normal.png <job>/clean_normal.png --threshold 0.12
python tools/vtd_reference.py detail-curvature <job>/clean_normal.png <job>/maps
```

- `clean-normal` keeps bolts, ribs, letters and panel lines, and flattens grain, scratches and dents, so
  the old wear does not show through the new. Put it in the brief: `"base_normal": "clean_normal.png"`.
- On rough stone, bark or scale the grain is as steep as the form and no threshold tells them apart: `--wider 12 --maps <job>/maps`
  keeps what is wider than 12 texels of a 2K map.
- A weave, bricks, tiles or planks: `vtd_reference.py pieces` reads every piece out of the original normal, with a tone, its gaps and streaks
  along it, for `wicker` or masks of your own (rule 69, wood.md).
- `detail-curvature` adds those shapes to the curvature and occlusion, or edge wear and cavity dirt never
  find them. It keeps the mesh's own as `curvature_mesh.png` and `ambient_occlusion_mesh.png`.
- With a `base_normal` the condition's own dents, creases, wrinkles and folds stay off: the original has them.

## 4. Printed art

`python tools/vtd_reference.py labels <job>/ref --boxes boxes.json --out <job>/labels` cuts stickers, stencils and dials out, with
`boxes.json` as `{"boxes": [[x0, y0, x1, y1], ...]}` in pixels of a 2K map. Use the folder as a `textures` layer with its `mask.png`,
under the wear. Stickers do not chip to steel: every wear layer subtracts that mask.
Text that the tool can write is cleaner as a decal (photo.md).

## 5. Tune, by picture first

1. Clean colors within 2 delta E, then roughness level, then its spread, then metallic.
2. The amount and the place of each kind of mark, one at a time, with `--only <check>`.
3. Relief last: `"relief"` and `"finish"` per part. It follows the author of the asset, not the size of a texel (half on
   the toolbox, 8 times on the fire alarm), so leave it at 1 without a reference.

**Never chase a number with the wrong shape (rule 25).** Look at the original's maps, copy the shape, and
accept the worse number if the picture is right. Compare at 2048: smaller sizes hide all of this.

Old steel under old chips is dark and dull: the generator's engine, frame and steel parts sit at metallic
0.4 to 0.7, never at 1.
