# vtd library

| Folder / file | What | Used in a recipe as |
|---|---|---|
| `scans.json` | 48 scanned surface materials from Poly Haven (CC0), downloaded on first use into `.cache/scans` | `{"textures": "scan:<id>"}` |
| `materials/` | procedural PBR materials | `{"material": "<id>", "params": {...}}` |
| `masks/` | wear and dirt mask presets | `{"source": "preset", "name": "<id>"}` |
| `../tools/vtd_grunge.py` | procedural grunges | `{"source": "grunge", "name": "<id>"}` |

`python tools/vtd_scans.py list` shows the scans with their real size in meters;
`just fetch-scans` downloads all of them (about 700 MB at 2k) for offline work.

Scanned materials: Poly Haven (polyhaven.com), CC0 1.0. They are not stored in this
repository; the tool downloads them from Poly Haven's public API.

## Microsurface

`microsurface.json` gives the fine relief (normal and height) of each material, each material
class and each wear effect, and what each condition (new, used, worn, weathered, corroded) does
to a surface. The compositor applies it to every top-level recipe layer; see the file's `doc`.
