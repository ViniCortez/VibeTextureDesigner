---
name: vtd-texturing
description: Use when texturing a 3D model or making PBR textures with VibeTextureDesigner (vtd), from a sentence, from a photo or against an asset's original textures - baking mesh maps, materials from the vtd library or scanned CC0 surfaces, wear and dirt (edge wear, chips, rust, scratches, dirt, dust, stains), decals, basecolor/roughness/metallic/normal/ORM maps, automatic checks, previews in Blender (stills and a turntable GIF), and reporting the tokens the texturing used. Pair it with vtd-realistic for photoreal results (or a stylized skill for stylized ones) and with vtd-render-compare when there is an original to compare with.
---

# Texture a prop with VibeTextureDesigner

A mesh and a short brief go in, a full set of maps comes out. `vtd_prop.py` turns the brief into a recipe,
`layer_composite.py` paints it on maps baked from the mesh, and you look, check and correct. The steps stand
here in working order, then every rule the owner has given, then the known limits.

- Paths are relative to the checkout; `<job>` is your own work folder.
- `python` is `.venv/bin/python` on Linux and macOS, `.venv\Scripts\python` on Windows. Every tool has `--help`.
- Long lessons are in `references/`. **Open the page of every material before you write the brief**, not after
  a check has failed.

| the prop has | open | | the step is | open |
|---|---|---|---|---|
| painted metal, enamel | painted-metal.md | | mesh, bakes, texture sets | baking.md |
| bare, rusty or polished metal | bare-metal.md | | reading a photo, colors, text | photo.md |
| wood, painted wood | wood.md | | matching original textures | original-textures.md |
| plastic, rubber, glass, a screen | plastic-rubber-glass.md | | layers and masks of your own | recipe.md |
| glazed ceramic, terracotta | ceramic.md | | judging a result, any failed check | measuring.md |
| cardboard, paper, a label, tape | cardboard.md | | **dirt, dust, mud, stains: nearly always** | dirt.md |
| leather, cloth, knitwear | leather.md | | | |
| concrete, plaster, stone, marble, rock, earth | stone.md | | | |

## 1. Setup, once per machine

`just python-deps` makes `.venv` with numpy, pillow, numba and pytest on all three systems. By hand:
`python3 -m venv .venv`, then `.venv/bin/python -m pip install numpy pillow numba pytest` (on Windows
`python -m venv .venv` and `.venv\Scripts\python -m pip install numpy pillow numba pytest`). Without numba the work
takes several times longer. Blender 4.2 or newer bakes and renders. `cargo build --release` is only needed for the
small image tools (`target/release/vtd tiling check`, `vtd seamless fix`).

## 2. Token meter and references

```
python tools/token_report.py mark start --label texturing
```

The cost of the texturing is reported at the end of every job. Baking, references, recipes and previews count;
modeling, fixing the mesh, changing tools and other questions do not: `mark pause --label texturing`, later
`mark resume --label texturing`. A forgotten mark can be added with `--at <ISO time>`.

Then gather references, always: the user's own, plus 8-15 photos of that exact object in that condition, from
several searches (whole object, condition, close-ups, each face). Every layer must point to something in them.

## 3. Bake the mesh

First the same command with `--only coverage` in place of all options after `--size`: seconds, and `mesh_info.json` says how big the object
and one texel are.

```
blender -b --factory-startup -P tools/blender/bake_mesh_maps.py -- --mesh <asset> --out <job>/maps --size 2048 --bevel-radius 0.0015 --curvature-distance 0.004 --ao-distance 0.05 --ao-far 0.45 --samples 64
```

- The mesh: real size in meters, one UV layout inside 0-1 without overlaps, bevels where the real object has them.
- `--bevel-radius` 3-6 texels, `--curvature-distance` 4-10 texels and under a thin wall's thickness, `--ao-far` the size
  of the object. Without a GPU bake in two passes, or it takes half an hour: baking.md.
- **Look at `curvature.png` before going on**: mostly mid grey, bright on edges, dark in creases. If not, every edge
  mask will cover whole faces.

## 4. Choose the mode

| you have | mode | open |
|---|---|---|
| a photo, or only words (the usual case) | **photo-only**: read parts, colors, gloss and wear by eye | photo.md |
| finished textures to rebuild or match | **original textures**: parts, shape detail, print and clean colors from them; materials and wear are ours | original-textures.md |
| finished textures that only have to get dirty | **dirt pass**: they stay, dirt goes on top | dirt.md, last part |

Do not measure against original textures and call the result photo-only: say which mode a number belongs to.

## 5. Write the brief

One sentence is a whole brief: `{"object": "used green steel jerrycan"}` in `<job>/brief.json`. Start with it, build, look,
then add what the photo shows and the words did not.

```
python tools/vtd_prop.py defaults "used green steel jerrycan"
python tools/vtd_prop.py islands <job>/maps --out <job>/islands
python tools/vtd_prop.py palette <photo>
```

`defaults` prints what the words mean (English or Portuguese). The object becomes one part, of the material named for it ("leather chair with
wooden feet": leather); the build says which pieces and words it left out. `islands` numbers the UV islands so you can name
the others; `palette` reads colors and a gloss hint from the photo.

```json
{"object": "old green steel jerrycan with a bare steel cap, stood outside", "condition": "worn",
 "parts": [
   {"name": "body", "material": "steel_painted", "color": "#3f5a38", "roughness": 0.45},
   {"name": "cap", "material": "steel_bare", "color": "#8a8680", "roughness": 0.45, "wear": {"dust": 0.5},
    "where": {"islands": {"max_share": 1.3, "center": {"x": [0, 0.2], "up": [0.85, 1]}}}}],
 "wear": {"chips": 0.6, "rust_spots": 0, "grime": {"amount": 1.2, "where": {"up": [0.0, 0.5]}}},
 "decals": [{"text": "20 L", "color": "#d9d2bd", "at": [0.5, 0.45, 0.0], "normal": [0, 0, -1], "size_m": 0.07, "font": "stencil"}],
 "occlusion": 0.25}
```

| key | what it does |
|---|---|
| `condition` | `clean`, `light`, `used`, `worn`, `heavy`, or a usual word for one (`old`, `rusty`, `velho`) |
| `parts` | the biggest has no `where`; later parts win. `material` with `color`, `roughness`, `params`, or `fill`, or `textures` (`"scan:rough_wood"`, `tile`). Also `class`, `metallic`, `substrate` (what is under the paint), `finish`, `relief`, `mottle`, `imperfections` |
| `where` | `islands`, `position`, `band` (a strip across the object), `mask` (an image), `map`, and `and` to cut two of them |
| `wear` | effect by effect, times the condition: 0 none, 1 as drawn, 2 double. `on`, `off`, `where`, `color`. The same key in a part multiplies on top |
| effects | `dents creases wrinkles folds tarnish fade handling edge_wear chips rust_edges rust_spots rub_marks scratches stains salts drips rim_dirt grime ground_dirt dust` |
| `exposure` | 1: color and gloss follow the shape (sheltered darker and duller, touched smoother, the foot duller, each side its own tone). 0 off, or `{"shelter": 1, "touch": 0.5, "ground": 0, "face": 1}`; `ground` 0 for what hangs on a wall |
| `occlusion` | 0.2-0.35 darkens deep recesses; from 0.5 it replaces the shelter tone |
| `interior`, `underside` | `true` ages the inside of vessels, and faces that look down under an overhang. `interior` needs `--ao-far` |
| `filled` | what a vessel held left its color inside, a line and salts above it: `{"with": "soil", "level": 0.7}` or `"water"`. Needs `--ao-far` |
| `beads` | ribs pressed into sheet metal that the mesh leaves out: `[{"at": [0.56, 0.63], "width_mm": 7, "height_mm": 0.9}]` |
| `decals`, `stitches` | printed or molded text and signs; rows of thread along islands, a band or `points`, `pull_mm` for a quilted seam |
| `base_normal` | the original's cleaned normal map; the baked bevels are taken without it |
| `tweak`, `skip` | change or drop a layer the build writes, by its name in the recipe: `"tweak": {"grime": {"opacity": 0.3}}` |
| `layers` | recipe layers of your own, on top (recipe.md) |
| `seed`, `look` | every `object` gets its own stains, `"seed": 1` others; `"look": 1` gives a recipe as before December 2026 |

- The wear is a share of the surface, on any object: chips 0.8 % used, 2.5 worn, 6 heavy; rubbed edges 3.5, 6.3, 9; rust
  along chips 0, 0.9, 4. Only steel and iron rust.
- **Natural surfaces come from scans first** (raw wood, stone, brick, ground, cloth, old rusty sheet): `python tools/vtd_scans.py list`,
  then `python tools/fetch_material.py search "<words>"`. Made surfaces (paint, plastic, metal, rubber, glaze, leather, board) come
  from the library: `library/materials/README.md`.

## 6. Build and composite

```
python tools/vtd_prop.py build <job>/brief.json <job>/maps --out <job>/recipe.json
python tools/layer_composite.py <job>/recipe.json --out <job>/tex --preview 512
python tools/layer_composite.py <job>/recipe.json --out <job>/tex --save-masks
```

- **Read what the build prints**: misspelt keys with the nearest right one, parts that cover nothing, usual parts you
  have not named, rust asked for on brass. A mistake here changes the picture without any error later.
- `--preview 512` writes `preview_sheet.png` in seconds: mask, color and gloss after every layer. `--until <layer>` stops
  early. A layer whose coverage is not what you meant has its mask the wrong way round (recipe.md).
- The maps: `basecolor`, `roughness`, `metallic`, `height`, `normal` (OpenGL, 16 bits; flip green for Unreal and DirectX) and
  `orm` (occlusion, roughness, metallic). Without `--save-masks` half of the checks cannot run.
- Times at 2048 on one core: build 6 to 30 s, composite 50 to 120 s (glaze up to 190), check 15 to 40 s, look 20 s; the review
  takes about 5 minutes on four cores. At 4096: build 20 s, composite 7 to 9 minutes and about 6 GB of memory. Run them in the
  foreground with a timeout to match.

## 7. Look first, then check

With an original:

```
python tools/vtd_compare.py review --mesh <asset> --tex <job>/tex --ref <job>/ref --maps <job>/maps --ruler <job>/maps_ref --recipe <job>/recipe.json --out <job>/review
python tools/vtd_look.py <job>/ref <job>/tex <job>/maps_ref --board <job>/review
python tools/vtd_check.py <job>/recipe.json <job>/tex --ref <job>/ref
```

(`<job>/ref` holds the original as PNG, `<job>/maps_ref` a copy of the maps with the original's own regions: original-textures.md, 1 and 2.)
Without one, the same light, and `vtd_check.py` without `--ref`:

```
blender -b --factory-startup -P tools/blender/render_preview.py -- --mesh <asset> --textures <job>/tex --out <job>/render/v1 --hdri neutral --low-light hero --orbit 35,145,215,325 --engine cycles --resolution 900 --samples 32
```

(2.5 minutes on four cores. Without `--engine cycles` it renders with EEVEE: seconds, but it needs a display.)

**The picture decides, the number comes second.** Open `worst_places.jpg`, `low_light.jpg` and `all_sides.jpg` (or the views and
their `_low.png`), at full size, beside the reference. Write down what is wrong, most visible first. Look for these
before anything else, because the owner has had to say them again and again:

1. A dirt mask with a hard outline, or one that is only blurred (37, 46).
2. Dirt, stains or scratches where nothing causes them, spread over a whole face (27, 47).
3. Edges outlined with an even line (23). Pale spots the original does not have (39).
4. Anything that looks soft or low-res (3). Damage or rust the photo does not show (5).
5. Scratches or dirt one could feel; bumps all over instead of a few real dents and folds (1, 58).
6. One gloss everywhere, sheltered or not (54). No calm place for the eye (22).

Then the numbers. `vtd_look`: `character` (is it that kind of surface) and, against original textures, `match` (are the marks
where they are): 100 is the original, 0 a flat fill. `vtd_check`: fix each FAIL, and read the `--` lines, which say what
was not checked. All checks are explained, with the first thing to try, in measuring.md. The weighted score of
`vtd_reference.py compare` is history; it decides nothing.

Stop when nothing in the list above is left and you would not know which side is the original at a glance; say
plainly what still differs.

## 8. What you see, what to change

| you see | change |
|---|---|
| dirt with a hard outline | a wider fade: `"tweak": {"grime": {"soften": {"style": "torn", "width": 24}}}`. `"edge": "crisp"` is for dots only. Never a `blur` |
| dirt lines swollen into blotches | a narrower one, width 10 |
| marks without a cause | `where`, `on`, `off` of the effect, or 0 |
| an even line along every edge | `"edge_wear": 0.5`. When flat faces are worn too, the curvature bake is wrong |
| clouds, camouflage | `"mottle": 0` on the part, `stains` or `fade` 0, any layer with a large noise |
| soft, low-res | a map under 2048, a blur, a film too opaque over the grain |
| one gloss everywhere | `exposure` too low, or the same `roughness` on every part |
| felt, stone, orange peel | `finish` or `relief` down; real features instead (`dents`, `creases`, `folds`, `base_normal`) |
| metal black, or like clay | a metallic or roughness map that is white everywhere; else judge it in low light |
| color off | the photo's calm, glare-free area; `albedo ~` of `palette` for dark parts |
| a visible repeat | `tile` nearer 1; `vtd tiling check <job>/tex/basecolor.png` must say `no_repetition` |

Change one thing, build, look again.

## 9. Hand over

1. A turntable: the preview command with `--turntable 48`, then
   `python tools/turntable_gif.py <job>/render/v1_turntable <job>/render/v1.gif`.
2. `python tools/token_report.py mark stop --label texturing`, then `python tools/token_report.py report --label texturing`. Tell the
   user the output, fresh input and cached input tokens, model calls and minutes. Modeling only when asked.
3. The texture folder, the pictures, and **what still differs** from the reference, in plain words.
4. Delete one-off downloads. Never the scan cache.
5. After a change to a material, a mask, a rule or the compositor: `python tools/vtd_regress.py` rebuilds the trained
   props and says what got worse. A new lesson goes into the table below in one line, its story into `references/`.

## Feedback rules (never regress)

Numbers never change. "Check" is the number in `tools/vtd_check.py`; "by eye" means that no tool sees it. Dates are
day/month of December 2026; "owner" marks what Vini said himself.

| # | rule | why | check | more |
|---|---|---|---|---|
| 1 | Scratches, rubbed edges, dirt, dust, stains and fade have no relief: gloss and color only. | Owner, 14/12, the first feedback of all. | 2, 35 | recipe.md |
| 2 | Relief fits the material and its condition; never one texture for everything. | Owner, 14/12. | 3, 32 | recipe.md |
| 3 | Nothing looks blurred: grain at single texels, soft edges broken by crisp noise. | Blurred speckle read as orange peel and low resolution (owner, 15/12). | 3, 29, 31, 33 | recipe.md, painted-metal.md |
| 4 | Worn paint is torn: ragged outline, islands of paint inside, a darker crumbling halo, a small step. | Round spots read as stickers (owner, 14/12). | 5, by eye | painted-metal.md |
| 5 | Damage comes from the reference, effect by effect, not from the condition's name. | The TV got rust it never had (owner, 15/12). | 5 | photo.md, painted-metal.md |
| 6 | Rust has a surface: rougher in relief than what is round it. | Flat rust on the ammo box (owner, 15/12). | 6 | bare-metal.md |
| 7 | Metal stays metal under dirt. | The cart's hubcaps went brown (owner, 15/12). | 4 | bare-metal.md |
| 8 | Glass, screens and glossy parts carry marks in gloss only, dust thicker at the edge. | The TV's screen (owner, 15/12). | 7 | plastic-rubber-glass.md |
| 9 | Grime sits where the reference has it, not in a band at the foot. | The LPG tank has it on the shoulder (owner, 15/12). | 8 | dirt.md |
| 10 | Colors come from the reference. | The ammo box (owner, 15/12). | 9 | photo.md |
| 11 | A reference map that is white everywhere is broken: report it, leave it out. | It rendered as black metal (owner, 14/12). | 1 | original-textures.md |
| 12 | Measure on the mesh's texels only, never in the gutter. | It hid twice the original's relief (LPG tank, 15/12). | by eye, in scripts of your own | baking.md |
| 13 | Gloss per part like the reference, level and spread. Molded plastic is one even sheen. | The alarm's lever: 0.35 and blotchy, the original an even 0.14 (15/12). | 10 | plastic-rubber-glass.md |
| 14 | Every printed mark of the reference is there, at its size. | The arrow under PULL DOWN was missing (15/12). | 11 | photo.md |
| 15 | Molded relief is there: bevels on hard edges, raised print. | The lever read as cardboard (15/12). | 12 | baking.md, plastic-rubber-glass.md |
| 16 | Recess shading is a smooth field, not a stain. | Dark red blotches round the lever (15/12). | 13 | dirt.md |
| 17 | Find the parts in the original's textures before tuning anything. | The alarm's dark slot was taken for body color (15/12). | by eye | original-textures.md |
| 18 | Judge color in neutral light, and keep the photo's colors. | Correcting the rack under a warm sky made it worse (15/12). | by eye | photo.md |
| 19 | Metallic per part like the reference; old oxidised steel is hardly metallic (0.05-0.15). | The rack's shelves shone white and blue (15/12). | 14 | bare-metal.md |
| 20 | Read every face as its own material: darker on a lit face is another finish, not a shadow. | The rack's floor bars (15/12). | by eye | photo.md, bare-metal.md |
| 21 | Old paint and old sheet are nearly flat in the normal map; their life is in color and gloss. | The rack (15/12). | 3, 32 | bare-metal.md, painted-metal.md |
| 22 | Leave places for the eye to rest: marks gather in a few spots with calm between. | Owner, 16/12; the same noise everywhere reads as generated. | 15 | measuring.md |
| 23 | Edge wear is thin, broken and subtle, and many edges have none. | "edges always too marked, a uniform line with no breakup" (owner, 16/12). | 16, 17 | painted-metal.md |
| 24 | Tops hold dirt at the rims and inner corners; the middle is rubbed lighter. | Cloudy stains on the rack's shelves were "completely wrong" (owner, 16/12). | 18 | dirt.md |
| 25 | A better number with the wrong shape is worse. Look at the original's maps and copy the shape. | The rack's photo-only frame beat the one that hit the numbers (owner, 16/12). | by eye | measuring.md, painted-metal.md |
| 26 | Read gloss from the photo's highlights: none matte, soft satin, sharp glossy. | The rack is matte and even (16/12). | by eye | photo.md |
| 27 | Every mark has a cause. Scratches are faint and paler than the surface, never dark dashes. | The rack (16/12). | 37 | dirt.md |
| 28 | Enamel that never wore to the steel has no chips: rust flecks and flat stains in the paint. | Jerrycan (17/12). | 6, by eye | painted-metal.md |
| 29 | Rust in pressed ribs follows the rib, not the letters beside it. Replaced by 38: trace the crease. | The old band filled the whole channel (jerrycan, 17/12). | 21 | dirt.md |
| 30 | Paint aged outdoors varies in gloss within centimeters, not in large clouds. | Jerrycan: 0.34 to 0.88 on one face (17/12). | 10 | painted-metal.md |
| 31 | Wood and its iron each get their own scan; rust stays on the iron. | Orange clouds on the crate's boards (17/12). | by eye | wood.md |
| 32 | Say what lies under the paint. | Steel chips and rust on a wooden stool (17/12). | by eye | wood.md |
| 33 | Paint leaves wood in large patches along the grain, with whole zones untouched. | Stool (17/12). | by eye | wood.md |
| 34 | A set of textures made for this mesh gets no added grain. | A green stipple over smooth boots (17/12). | by eye | plastic-rubber-glass.md |
| 35 | Mud sits low: caked on the sole, a film above it, a few dots. | Rubber boots (17/12). | by eye | dirt.md |
| 36 | Wear follows use: feet, rails and seat, not the middle of a leg. | Stool (17/12). | 8 | wood.md |
| 37 | Dirt fades out, and its fade keeps the detail. | "they should often be softer, but that does not mean blurring them" (owner, 17/12). | 19, 20 | dirt.md |
| 38 | Crease dirt is a faint thin line at the feet of a groove, never a filled groove. | "placed wrong and far too marked" (owner, 18/12, jerrycan). | 21, 22 | dirt.md |
| 39 | Pale spots: as many as the original, and where it has them. Look at every render before you report. | "many more white, pale spots than the original" (owner, 18/12, jerrycan). | 23, 24 | painted-metal.md, measuring.md |
| 40 | Every part gets a base layer of its own. | A part called "chrome" covered nothing (console, 19/12). | 0 | recipe.md |
| 41 | Shading only darkens. | An occlusion fill lightened black plastic (console, 19/12). | 13 | dirt.md |
| 42 | Read logos and icons texel by texel, polished and dull metal apart. | The console's logo came out dull grey (19/12). | 14 | original-textures.md |
| 43 | Glossy black plastic shows its use in the color, not in its gloss. | Console shell: one even 0.27 (19/12). | 10 | plastic-rubber-glass.md |
| 44 | Side panels are dirty where something made them so, not in clouds. | Brown camouflage on the console's sides (19/12). | 8 | dirt.md |
| 45 | Look at the curvature map before any edge mask; thin parts need a shorter distance. | 39 % of the console's texels were clipped (19/12). | by eye | baking.md |
| 46 | Dirt is never a part, and never has a hard outline the original lacks. | "the dirt mask is still far too hard, I have said it many times" (owner, 20/12, console). | 25 | dirt.md |
| 47 | Dirt goes where it has a cause; no grunge over a whole face. | "spread at random" (owner, 20/12, console). | 23, 34, 36 | dirt.md |
| 48 | Bare metal ages by its own material: one metal whose tone drifts, soft crumbs, wiping lines, bright rims; no brown clouds, no dots. | Brass pot (20/12). | 26, 31 | bare-metal.md, baking.md |
| 49 | The inside of a vessel ages apart: one even darker tone, darkest low down; rims that hands reach stay light. | Brass pot: 15 L* darker (20/12). | 27 | bare-metal.md |
| 50 | Glaze varies with its thickness: pale on what bulges, dark and matte in hollows, stains from above; it has no relief. | Ceramic pot (21/12). | 28 | ceramic.md |
| 51 | Cardboard is a calm board with small detail; tape is a sheet with a hard outline; the tears of the photo are drawn. | Cardboard box (21/12). | 29 | cardboard.md |
| 52 | Leather is one net of fine crevices round uneven cells; satin where used, matte where nobody reaches. | Ottoman (22/12). | 30 | leather.md |
| 53 | Grain has every size from a texel to a hand, in color, gloss and relief together, and gathers in places. | One size reads as felt or clouds; 13 originals (22/12). | 29, 31, 32, 33 | recipe.md |
| 54 | Gloss and tone follow the shape: sheltered darker and rougher, touched smoother, the foot duller. | All originals do; ours had one gloss (22/12). | 30, 34 | measuring.md |
| 55 | Calm means fewer marks, never a blur: the grain stays. | The old rest layer smeared a third of every prop (22/12). | 15 | measuring.md |
| 56 | Wear is a share of the surface, small and mostly crumbs. | A "used" can had 8.7 % in slabs, real ones 0.7-2.8 % (22/12). | 5, by eye | painted-metal.md |
| 57 | Judge what the eye sees, not medians. | A flat fill beat good textures in the old score (22/12). | by eye | measuring.md |
| 58 | Relief is features (creases, dents, folds) with calm between, not bumps all over. | A board read as felt though its numbers fit (22/12). | 12, by eye | cardboard.md, measuring.md |
| 59 | A library material is a clean surface; age is layers on top of it. | The old ones brought camouflage and white dashes to every prop (22/12). | 2, by eye | recipe.md |
| 60 | Cloth is threads: straight, evenly spaced, felt at one or two texels, and smooth between them and the folds. It fades in color, not in lightness, and damp marks it without a brown film. | Cloth made as plastic had grain and no thread. | 38 | leather.md |
| 61 | Bare clay is porous: water and soil change its red and its gloss together and leave its lightness. What it held left a level line inside; what passed through the wall dried outside, with salts. | Clay made as glaze had dark blotches and one gloss. | 39 | ceramic.md |
| 62 | Old bare wood goes black and dull where iron, a nail or the next board touches it; the wood itself darkens and keeps its hue, no film lies on it. Its borders dry pale and ragged, each board has its tone. Forged iron stays satin, never bright. | Bare wood made as varnished wood wore grey dirt; forged iron made as steel had mirror spots. | 40 | wood.md |
| 63 | Polished stone drinks its stains: folds, grooves and undersides are warm brown and duller, in a tint that fades out over centimeters; edges are paler. No grey film, no lines drawn round the form, no relief for a crack. | Marble made as concrete wore grey dirt, 16 L* too dark in its grooves. | 41 | stone.md |
| 64 | Rust on bare sheet grows in round spots from points: a rough orange rim, a smoother brown heart, one width everywhere; where they met their rims stay as a net. It is a film without relief. Heat decides where: red scale, then bare sheet, then rust. | Rust as clouds of one color with bumps, 9 times the steel's relief. | 42 | bare-metal.md |
| 65 | Where two surfaces meet, each side changes before it gets there. Rust turns lighter and yellower in a broken line 1-3 mm inside its border, its heart stays browner, and it stains the steel or paint beside it for half a centimeter. Chips, stains and worn metal fade a few millimeters into each other. Paint that peels off wood or plaster is a real cut: measure first, never add a line the original lacks. | The rust of one orange up to its border, then a thin dark outline, then grey steel: it looked cut out and pasted on. | 43 | bare-metal.md |
| 66 | Oxide on zinc, and the grime that settles at a foot, in a joint or under a handle, have no outline: a slow cloud thins out over centimeters into single specks of a millimeter and less, with nothing between those two sizes. The color goes only part of the way there, the gloss nearly all of it. | Torn islands of brown on zinc sheet, all with the same crisp edge: camouflage. Blurred, they were an airbrush. | 44 | bare-metal.md |
| 67 | Old stone outdoors takes its tone from the sky: pale where rain washes it, dark where it looks down. Its paste is gone and every grain stands free, with a tone of its own. Algae, crust and bleached places are soft clouds a hand wide that stop grain by grain: they fill the gaps between the grains first, change the hue more than the lightness, and keep no outline. | Cast stone made as concrete was one smooth grey with dirt in its folds. The same clouds without grains looked like smoke, and at half their size like camouflage. | 45 | stone.md |
| 68 | The patina of old bronze is a skin, not a tint: where it lies the metal is gone, the gloss is dull and the relief finely pitted; where form stands out or hands reach, it is a smooth brown or golden mirror. Color, gloss, metal and relief change at the same border, and the border is a cloud: metal and relief fade evenly, the color ends in crumbs. Gold lies only where hands go: even in its middle, it thins out over centimeters into crumbs. | A brass tinted brown with green lines in its grooves had one gloss and one relief everywhere and read as painted plastic. Gold with a sharp edge read as a sticker, and brushed lines by an axis broke into noise on a curved body. | 46 | bare-metal.md |
| 69 | What is made of pieces shows its pieces. In a weave of strips, a wall or a floor, every piece between two joints has a tone of its own, its grain runs along it, and color, gloss and relief change at the same joint. A strip wound round a rim follows the rim in space. With the original's normal, read the pieces out of it first (`vtd_reference.py pieces`). | A basket in one plank of wood grain read as painted board, and wood drawn over the original's woven relief had streaks running across the strips. | 47 | wood.md |
| 70 | What a mold repeats is counted, never noise. The grooves of a tread, the ribs of a roller, the teeth of a knob or a side wall come round the axis a whole number of times, and a mesh leaves them out: draw them in space (`molded`). Their floors are darker and fully dull, whether the relief is yours or the original's. Old rubber is black only where its grey film tore. | A tire was a smooth ring, one grey all over. With the original's normal it had grooves in the color and gloss of the blocks, and still read as smooth. | 48 | plastic-rubber-glass.md |
| 71 | What grew has a direction, and it bends. Cracks, fibers, streaks and stains of a trunk, a branch or a root run along the limb and follow every curve: `"direction": "limb"`. Bark is plates over another material, not a brown wood: long cracks along, short ones across, torn off in strips along the fibers, and the wood under it streaked and paler. Growth takes sides: crust and moss above, bare wood at a break or a knot. | A log got the texture of a plank, one brown all over: no plate, no torn edge, no wood under it. | 49 | wood.md |
| 72 | Rock breaks, it does not swell. Its relief is flat chips of all sizes, each tilted its own way, that meet in sharp edges: nearly all the bending sits in the edges, and a few borders stand open as cracks. Noise of any strength bends everywhere and reads as clay. What lives on it takes the weathered side together, but no two kinds ever cover each other: one fills what the other leaves. What lay in the ground is bare, earthy and a little smoother. | A rock made as old stone was a lump of green sponge: even grain all over, no chip, no edge, no crack, no lichen of its own color. | 50 | stone.md |
| 73 | A knitted cloth is loops, not threads that cross: rows of bumps or V with a dark hole where they meet, running along the arm or the body on every island. A coat dipped on a cloth is thinner than its threads: the grid shows through, its border goes round one loop after the other, and dry earth stays in the grooves as a net of pale lines, never as a film. | A work glove was painted felt with a molded palm: no loop, no hole, a border cut with scissors, mud in smooth clouds. | 51 | leather.md |
| 74 | What soaks into paper, board or plaster is a stain in it, not a paint on it. It is thick and brown in the middle and runs thin outward over orange and yellow into the white; no border goes straight from brown to white. It lies under the print: white letters and bare paper take the full color, ink only a yellow cast, so the words stay readable. Stained paper is glossier, never rougher, and has no relief. A label on a can is rolled round it (`label` with `wrap`), at its real size. | A rusty can had a white band with brown clouds of one tone, soft edges of dull beige, no word on it; a flat decal ended where the side turned away. | 52 | cardboard.md |
| 75 | Look at what the original does where it is rubbed, before you age an edge. Paint on metal goes pale and bright there; gilding goes dark, red and less yellow, down to its clay, while the flats keep the gold. Its hollows hold brown glaze and grey dust and are duller. The small carving round a frame is counted, not noise: draw it (`frieze`). | A gilded frame made as painted plaster had chalk-white edges and one flat ocher; its ornament was gone. | 53 | wood.md |
| 76 | Old leather wears by its seams. Each sewn panel has a tone and a red of its own; along the seams the grain is torn off in lobes, down to a darker, redder brown, here more and there not at all. Grey or green grime in the same places reads as mold. Scuffs are pale, soft and lie in bundles, in color and gloss only. | An old leather object made as new leather with a grime layer was one printed skin with moldy seams. | 54 | leather.md |
| 77 | Paint on concrete is gone, not thin. Outdoors the coat leaves in crumbly patches with a crisp outline, down to concrete that has drunk the dirt (much browner and darker than new): all of it at the foot and the top edge, half below, a fifth above, more in scrapes. Before it ends it turns warmer and duller over a finger's width. Blocks of two colors have straight borders with the tremble of a hand. One side may lie under a brown film. | Made as a wall paint with chips and dirt on it, the coat was still there on 98 % of the surface and all of it one clean tone. | 55, 43 | stone.md |
| 78 | Plastic that lived outdoors has two surfaces. Its skin still shines (0.25-0.35) at the top and on edges; low down it lies under mud that dried to a dull crust (0.9). The crust hardly changes the color, only the gloss, and ends in a crisp, crumbly outline. Oil on it is the glossiest thing of all (0.13) and darkens what is under it. A print on it goes in torn patches, not thinner everywhere. | Made as worn plastic it had one even gloss (0.35-0.60) from foot to top, pale flecks on the edges and a print without a scratch. | 56 | plastic-rubber-glass.md |
| 79 | Coated cloth wears down to its cloth: the full color stays beside the pale one within millimeters, in torn clouds with thin peels, and the threads show first, as a broken pale grid that follows the cut of the piece (`"direction": "bend"` round a ring). It goes pale along one line of color, never through brown. Beside a strap it stays dark. A rope is slanted strands with a dark groove between them, not a cloth. | Worn canvas was one even red with a soft tone over it, its straps flat felt, its rope a smooth tube. | 57 | leather.md |
| 80 | Wood is solid. Its rings go through the whole board: lines and arches on a face, curves and rays on the sawn end, loops in a groove or a round edge, and every glued board has its own. Stripes laid on each face meet wrongly at the corners. Oil goes from pale wood over amber, more colored than both ends, to dark, in streaks along the grain and with no border. Knife cuts are hair-thin and pale, in color only. | Oiled solid wood came out as one even brown with blurred clouds, the same on the ends as on the top. | 58 | wood.md |

The research behind 22-27 and its sources: `docs/texturing_concepts.md`.

## Known limits

- Without a reference `0 failed` means that no known fault was found, not that it looks right. Soft clouds (36) and dashed
  scratches (37) are judged on paint, plastic, metal, leather, card, rubber and concrete; on wood and glaze only your eyes can.
- A photo-only prop has no dents, folds or panel lines that the mesh lacks, beyond what `dents`, `creases`, `wrinkles` and `folds` draw.
- Cloth has no pile, fur, lace or printed pattern (velvet, carpet, checks), no knots or cathedral grain in the procedural wood, no crystals with straight borders on zinc, no
  second glaze color, no perforations: use a scan, a part or a mask.
- `grow`, `blur`, `border` and `edge_falloff` count pixels of a 2048 map and stop at UV islands.
- Materials named `Material.001` have no class and take every effect.
