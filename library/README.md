# vtd library

What the tools draw with, and what they know. All of it is plain JSON; the files say in their `doc` or `about` where their numbers come from.

## Used in a brief or a recipe

| Folder / file | What | Used as |
|---|---|---|
| `scans.json` | 48 scans of real surfaces from Poly Haven (CC0), downloaded on first use into `.cache/scans` | `{"textures": "scan:rough_wood"}` |
| [`materials/`](materials/README.md) | 41 materials, clean surfaces to age | `{"material": "steel_painted"}` with `params` |
| [`masks/`](masks/README.md) | 19 mask presets for wear and dirt | `{"source": "preset", "name": "edge_wear"}` |
| [`molded.json`](molded.json) | 4 patterns a mold repeats round an axis: a road tread, ribs, blocks, the side wall of a tire | `{"source": "molded", "pattern": "road"}`, `"pattern"` of `rubber_aged` |
| [`friezes.json`](friezes.json) | 5 ornaments that repeat along a molding or round a frame: leaves and beads, beads, bead and reel, egg and dart, rope | `{"source": "frieze", "of": {"pattern": "leaf_bead", ...}}`, `"frieze"` of `gilding` |
| `../tools/vtd_grunge.py` | 27 grunges, evaluated in 3D | `{"source": "grunge", "name": "leaks"}` |

`python tools/vtd_scans.py list` shows the scans with their real size in meters; `just fetch-scans` downloads all of them (about
700 MB at 2k) for offline work. They are CC0 1.0 and not stored in this repository; the tool takes them from Poly Haven's public API.
`python tools/vtd_grunge.py` lists the grunges with their parameters.

## Behind a brief

| File | What it decides | Read by |
|---|---|---|
| `object_types.json` | what a sentence means: 45 kinds of object with their parts, materials, colors and condition, in English and Portuguese | `vtd_prop.py defaults`, one-sentence briefs |
| `conditions.json` | what clean, light, used, worn and heavy look like: every kind of wear once, its share, place and cause per material class, and how color and gloss follow the shape | `tools/vtd_wear.py` |
| `spectra.json` | how strong the grain of 52 real surfaces is at every size, in color, gloss and relief | the `spectrum` detail |
| `imperfections.json` | marks that live in the gloss: smudges, fingerprints, dust at the edge of a screen, worn metal grain | a part's `imperfections` |
| `material_rules.json` | which wear each material class takes (no chips on rubber, no rust on glass) | the compositor |
| `microsurface.json` | how much fine relief each material and each kind of wear has: scratches, dirt and dust none | the compositor |
| `look1.json` | the wear, the presets and the relief numbers as they were before December 2026; frozen | briefs with `"look": 1`, and recipes from before then (no `look`) |

Change one of these and every prop changes with it: run `python tools/vtd_regress.py` afterwards.
