# Life jacket (training round, 23/12)

Poly Haven's CC0 [`life_jacket`](https://polyhaven.com/a/life_jacket): an adult vest of two padded panels, 0.70 x 0.99 x 0.18 m, in
orange coated nylon with a stitched piping, quilted once across the middle, cream webbing straps sewn on in boxes and a small steel
buckle. VTD had no cloth; this round added the `fabric` material, the `weave` grunge, rule 60 and check 38. Textured twice and
measured against its own Poly Haven textures:

- **Photo only** (`brief_photo.json`): the mesh plus renders of the original under the neutral HDRI as the photos. Colors read from
  the renders and corrected by rendering the build in the same light; seams placed from the picture.
- **Original textures as the target** (`brief_reference.json`): the original's cleaned normal map and its colors. No other map of it.

| | Before (plastic with the class fabric) | Now |
|---|---|---|
| photo only: difference (`compare --covered`) | 33.1 | 6.7 |
| photo only: character / match (`vtd_look.py`) | 3 / -1 | 49 / 33 |
| photo only: failed checks | 39 of 106 | 7 of 97 |
| original textures: difference | 21.7 | 5.7 |
| original textures: character / match | 22 / 25 | 59 / 40 |
| original textures: failed checks | 29 of 100 | 4 of 101 |

"Before" is the best the library offered for a cloth, plastic, with the palette's color and gloss hint, no thread (rows could only
follow an island or a flat band) and the code this round started from.

## Steps

`python tools/vtd_regress.py life_jacket` fetches, bakes and builds both briefs; the bake lines are in `examples/regress.json`.

Islands: 2, 3, 5, 6 the panels, 1, 4, 7, 8 the piping, 20, 36, 44, 58, 62, 67, 73 the backs of straps the dye rubbed off on, 10, 57, 59-61,
63-66, 68-72, 74 the buckle, the other small ones the straps.

## What this round taught VTD (rule 60)

- **A cloth is its threads.** Straight along the UV axes, one or two texels fine, nothing between them and the folds. Checked on six
  Poly Haven cloths: 39-94 % of their fine relief repeats at one distance, on paint, wood and brass 8-16 %. Check 38 asks for it.
- **The sun takes the chroma of a dye, not its lightness**, and least at the seams.
- **Gloss follows what the object hides from itself.** The sides of the two panels that face each other are matte, long before a hand
  no longer fits in: the form map `enclosed`. This alone took the gloss' character from 22 to 60.
- **Damp and dirt soak in.** They shift the cloth and never lie on it: the brown films made for paint looked like mud.
- **Thread from point to point**, and the thread of a quilted seam lies in the bottom of its slit. Drawn by its height it showed twice.
- **A pull that is too deep renders as a black slit**, because the mesh already has part of the valley.
- **The color to ask for is not the color you see**: two rounds of rendering the build in the photo's light took 11 delta E to 3.

## What still differs

- The original has more small, dark, crisp-edged damp spots and one large yellowish patch on the lower left panel.
- The crosses sewn on the ends of the straps are not drawn.
- Photo only: the folds near the corners sit elsewhere and are fainter, and the backs of the straps are duller than the original's.
