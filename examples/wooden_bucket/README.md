# Wooden bucket (training round, 24/12)

Poly Haven's CC0 [`wooden_bucket_01`](https://polyhaven.com/a/wooden_bucket_01): oak staves held by two iron hoops, with an iron handle,
0.37 x 0.34 m and 0.55 m high with the handle, rubbed satin by years of use. VTD knew wood under a varnish and wood under paint. This round added
the materials `wood_aged` and `iron_forged`, their wear, the mask source `near`, a tone per board, rule 62 and check 40. Textured twice
and measured against its own Poly Haven textures:

- **Photo only** (`brief_photo.json`): the mesh plus renders of the original under the neutral HDRI as the photos.
- **Original textures as the target** (`brief_reference.json`): the original's cleaned normal map and its colors. No other map of it.

| | Before (`wood_varnished`, `steel_bare`) | Now |
|---|---|---|
| photo only: difference (`compare --covered`) | 14.5 | 4.1 |
| photo only: character / match (`vtd_look.py`) | 36 / 20 | 65 / 45 |
| photo only: failed checks | 12 of 78 | 5 of 68 |
| original textures: difference | 18.2 | 5.2 |
| original textures: character / match | 38 / 28 | 71 / 52 |
| original textures: failed checks | 13 of 77 | 4 of 68 |

"Before" is what the library gave for "wooden bucket" with the same colors, in the code this round started from. Fewer checks run now
because the aged wood takes no dirt layers for them to judge.

## Steps

`python tools/vtd_regress.py wooden_bucket` fetches, bakes and builds both briefs; the bake lines are in `examples/regress.json`.
One sentence names the materials: `{"object": "old wooden bucket with iron hoops"}`; the islands of the iron have to be said.

Islands: 63-86 the rivets and nails, 87-95 and 145-147 the hoops and the handle; every other one is wood, one or more per stave.

## What this round taught VTD (rule 62)

- **Wood is black where iron and water touch it, and it is the wood that darkens.** L* falls from 35 to 17 in step with the near occlusion,
  roughness rises from 0.51 to 0.9, the hue stays. The generic dirt laid a grey film there.
- **A nail stains without hiding anything**, so occlusion does not find it. The source `near` measures how close the iron is, in space.
- **The borders of a board are dry**: greyer, rougher, ragged, not darker.
- **Boards differ in tone, UV islands must not**: `"per": "board"` joins islands across a seam.
- **Forged iron has a skin.** Handling and edge wear polish bare steel; on the hoops they drew mirror spots.
- **An added gloss change adds up.** Stain and dry border together went over roughness 1 and came out flat white; each got less.

## What still differs

- The gloss of the original runs down 5 cm from some nails; ours stays round.
- The joints have more small dark flecks and pale crumbs in the original.
- The hoops lack the brushed smears, and the dark and light boards are not the same ones.
