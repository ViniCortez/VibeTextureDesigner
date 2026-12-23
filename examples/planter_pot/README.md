# Clay flower pot (training round, 23/12)

Poly Haven's CC0 [`planter_pot_clay`](https://polyhaven.com/a/planter_pot_clay): a hand-thrown terracotta pot, 0.27 x 0.22 x 0.26 m, with a
rolled rim, years outdoors and full of soil. VTD had no bare clay: the word made a glazed pot. This round added the class `clay`, the
material `terracotta`, its film and `salts`, the brief key `filled`, rule 61 and check 39. Textured twice and measured against its own
Poly Haven textures:

- **Photo only** (`brief_photo.json`): the mesh plus renders of the original under the neutral HDRI as the photos.
- **Original textures as the target** (`brief_reference.json`): the original's cleaned normal map and its colors. No other map of it.

| | Before (`ceramic_glazed` with `unglazed` 1) | Now |
|---|---|---|
| photo only: difference (`compare --covered`) | 20.0 | 4.6 |
| photo only: character / match (`vtd_look.py`) | 23 / 11 | 58 / 36 |
| photo only: failed checks | 21 of 81 | 10 of 111 |
| original textures: difference | 19.5 | 3.4 |
| original textures: character / match | 44 / 29 | 67 / 48 |
| original textures: failed checks | 18 of 81 | 8 of 114 |

"Before" is the best the library offered for clay, the glaze with its raw-clay parameter, matte, with the same colors and the inside darkened, in
the code this round started from. With the original's textures most of the relief (89) is the original's own normal map, cleaned at 0.05
in place of 0.12, before and now: on thrown clay the soft slopes are the form.

## Steps

`python tools/vtd_regress.py planter_pot` fetches, bakes and builds both briefs; the bake lines are in `examples/regress.json`.
One sentence comes close too: `{"object": "old terracotta flower pot", "filled": {"with": "soil"}}`.

Islands: 1 the outside wall, 2-5 the top of the rim, 6 the underside, 7 the inside wall, 8 the inside floor, 9 the drain hole.

## What this round taught VTD (rule 61)

- **A stain on bare clay takes its red and its gloss together and leaves its lightness.** The whole pot lies within L* 43-51, a* goes from 22 to
  6 and roughness from 0.51 to 0.83. Dark dirt fills were wrong on it at any strength.
- **The film is where the wall was wet**, a belt clear of rim and foot; the lime crystallizes inside it.
- **What a vessel held left a level line**, solid below, algae along it, salts above. One brief key draws it.
- **A stain is as busy as the original's stain.** Smooth blotches read as airbrush. The film got its own measured grain, and salts in one flat
  color became a bloom with crumbs in it.
- **An average with a noise that reaches 0 and 1 makes holes** in what should be solid. The noise stays within a quarter and three quarters.
- **Stretched noise in the `natural` style leaves hairlines in the relief**; the potter's rings use the `classic` one.

## What still differs

- The film is several patches; the original has one large belt with runs washed through it.
- The faint stamped band under the rim is not drawn, and the splashes of lime are fewer and more compact.
- Photo only: the rough, chipped fold under the rim is missing.
