# Marble bust (training round, 24/12)

Poly Haven's CC0 [`marble_bust_01`](https://polyhaven.com/a/marble_bust_01): a Roman head on a turned foot, 0.27 x 0.30 m and 0.51 m
high, one block of polished marble that has stood for a long time. VTD knew stone only as concrete. This round added the material
`marble`, its wear, rule 63 and check 41. Textured twice and measured against its own Poly Haven textures:

- **Photo only** (`brief_photo.json`): the mesh plus renders of the original under the neutral HDRI as the photos.
- **Original textures as the target** (`brief_reference.json`): the original's cleaned normal map and its colors. No other map of it.

| | Before (`concrete`) | Now |
|---|---|---|
| photo only: difference (`compare --covered`) | 10.0 | 3.1 |
| photo only: character / match (`vtd_look.py`) | 30 / 12 | 41 / 20 |
| photo only: failed checks | 7 of 58 | 5 of 59 |
| original textures: difference | 9.3 | 2.4 |
| original textures: character / match | 58 / 39 | 74 / 53 |
| original textures: failed checks | 5 of 57 | 4 of 56 |

"Before" is the nearest thing the library had, concrete without pores, with the bust's own color and gloss, in the code this round started
from. "Old marble bust" as a sentence was refused there: no object of that name.

## Steps

`python tools/vtd_regress.py marble_bust` fetches, bakes and builds both briefs; the bake lines are in `examples/regress.json`.
One sentence names the material: `{"object": "old marble bust"}`.

## What this round taught VTD (rule 63)

- **Marble is stained from inside.** Its folds are 8 L* darker, 1.7 times as colored and 0.21 rougher than its open faces. Concrete's dirt
  made them 16 L* darker and hardly warmer.
- **The rubbed edges are the palest places**, wide and soft, with no loss of gloss.
- **No drawn lines.** The `crease` source outlined every lock of the hair like a pen; the blurred detail curvature fades the way the
  original does.
- **No round dots.** `pitting` as grains made an eggshell; `dissolve` at 2 mm gives irregular specks.
- **Runs and cracks are color and gloss.** Nothing but the broken corners has relief.
- **Clean a carved normal gently.** At 0.05 the cheeks and the brow lost their form; 0.025 keeps them.

## What still differs

- Photo only: the hair and the wrinkles live in the original's normal map, not in the mesh, so the head is bald. That is most of what its
  character score misses.
- The runs on the cheek and the reddish smears on the foot are in other places, or missing.
- The original has more tiny flecks on its open faces.
