---
name: vtd-realistic
description: Use for photorealistic texturing with VibeTextureDesigner (or any PBR texturing) - the object's story, references, physical ranges for color, roughness and metallic, microsurface, and where wear, rust, dirt, dust and water really go, so the asset looks like the real object or matches a reference. Load together with vtd-texturing. Not for stylized looks.
---

# Realistic texturing

Goal: the asset reads as the real object, made of real materials, with the history a real one has. Nothing may look
procedural, even, or "applied". This page decides **what** to put on the surface and why; `vtd-texturing` has the
commands, the brief and the numbered rules ("rule 37" below means its table).

## 1. Understand the object

Write 5-10 lines before the first brief:

- What it is made of, layer by layer (hot-rolled steel, primer, enamel).
- How it is made: seams, welds, rolled rims, casting, molding, machining marks.
- Age and place: new, used, abandoned; indoors, outdoors, wet, dusty.
- **Its story**, the most important part: who uses it, where hands grip, what it is dragged on, dropped on, strapped to,
  filled from, where it stands, what weather it sees. Every wear and dirt layer answers one line of that story and stays
  where that thing happens. Large faces stay mostly whole. A pattern spread evenly over the object is wrong, however
  good it looks up close (rules 27, 47).

**References are mandatory.** Never texture from memory. Look for photos of the exact object, in the condition asked for,
even when the user sent one: they show where it wears, where dirt stops, and how the color changes over one face.

- 8-15 photos from 3-5 searches: the whole object, its condition and place, close-ups of each material, each face the
  camera sees. Real photographs, not renders or game assets: those repeat other textures.
- Make a contact sheet and keep it in the job folder, never in the repository (stock photos are copyrighted). Study
  the look; never copy pixels from them.
- For each photo list the visible effects with place, size and strength ("rust 1-2 cm wide along the top rim, drips to
  10 cm below the hoops"), and **where each one is absent**.
- When photos disagree, follow the condition the user asked for, or the most common look, and say which.
- The user's reference wins over the web's, and both win over any value on this page.

The model has to be real too: true dimensions, construction details, bevels (1-5 mm on metal, more on cast and molded
parts).

## 2. Base materials

1. **Natural surfaces from scans** (raw wood, stone, brick, bark, soil, cloth, old rusty sheet): the built-in library first
   (`python tools/vtd_scans.py list --category wood`), then other CC0 scans (`python tools/fetch_material.py search "<query>"`, `get`). Search
   for the material and the condition you see. Compare 2-4 candidates with the contact sheet before you choose.
2. **Made surfaces from the library**: paint, plastic, metals, rubber, varnished wood, plaster, and also leather, cardboard,
   packing tape and glazed ceramic, which were measured on originals (rules 48, 50-52). They are clean; age comes on top.
3. Textures of a similar CC0 or user-owned asset, for board ends, nail rust, gap grime.
4. Edited photos when nothing fits: crop flat, evenly lit areas, divide by a heavy blur to take the light out, make them
   tile (`vtd seamless fix`), take height from the detail and the normal with `vtd pbr normal`.

Then fit them to the reference: color, then the roughness range, then the size of the features (`tile` from meters). Wood
grain runs along each board, and no two boards match (wood.md in the vtd-texturing references).

## 3. Physical values

**Color is albedo**: no light, no shadow, no highlight in it. Non-metals stay inside sRGB 30-240 (charcoal about 50, fresh
snow 240). A photo of a dark surface shows mostly sheen: take it off (rule 52). Clean metals take their reflectance:

| metal, clean | sRGB | | metal, clean | sRGB |
|---|---|---|---|---|
| iron, steel | 196, 199, 200 | | gold | 255, 226, 155 |
| aluminum | 232, 234, 234 | | brass | 246, 228, 173 |
| copper | 250, 208, 192 | | chromium, nickel | 220, 223, 221 |

Aged metal is darker and duller than this, because a film of oxide or dirt lies on it. That is age, so paint it as age.

**Metallic is not a switch** (rules 7, 19, 50). Paint, plastic, wood, stone, rust and dirt are 0 and clean bare metal is 1, but much
that you see is between, over whole faces and not only at mask edges:

| surface | metallic |
|---|---|
| clean or polished metal | 0.9-1 |
| used machine metal under an oil film | 0.4-0.7 |
| steel showing through chipped paint | 0.4-0.9; 0.3-0.5 when chipped long ago |
| oxidised old sheet | 0.05-0.15, metal only in rubbed grains |
| lustre glaze | 0.25-0.55 |

**Roughness** (0 mirror, 1 fully diffuse). The level comes from the surface, the spread from its age:

| surface | roughness | | surface | roughness |
|---|---|---|---|---|
| polished metal, chrome | 0.05-0.2 | | rubber | 0.7-0.9, glossy boots 0.45 |
| steel worn smooth by contact | 0.2-0.4 | | varnished wood | 0.25-0.45 |
| brushed metal | 0.3-0.45 | | raw wood | 0.6-0.85 |
| hot-rolled steel, cast iron | 0.45-0.7 | | concrete, stone, plaster | 0.7-0.95 |
| oxidised sheet, rust | 0.7-0.95 | | glaze | 0.15-0.75, duller where sheltered |
| car paint, gloss paint | 0.1-0.3 | | kraft board | 0.56-0.62 |
| satin enamel, new | 0.3-0.45 | | leather, touched / in gaps | 0.35-0.45 / 0.7-0.8 |
| aged paint | 0.5-0.7 | | cloth | 0.8-1 |
| powder coat | 0.45-0.6 | | dry dirt, mud, chalk | 0.85-1 |
| glossy / matte plastic | 0.15-0.35 / 0.5-0.7 | | water, oil, grease | 0.05-0.25 |

How much it varies is part of the material (10-90 % of the texels):

- new gloss plastic, new enamel, matte wall paint: within 0.03-0.05 of one value. Random patches make them look dirty.
- anything used: sheltered places 0.12-0.35 duller than open ones, touched places smoother (rule 54).
- paint left outdoors: up to 0.5 on one face, within centimeters (rule 30).

## 4. Microsurface

Ask what a fingernail would feel. Only that goes into the normal map; the rest is gloss and color (rules 1, 2).

- Paint hides the grain of what is under it: a faint orange peel and no more. A chip is a small step, about -0.006 in height,
  not a trench.
- Rust scale, raw concrete, plaster, leather and cardboard have real relief. A flat rust stain has none.
- Dirt, dust, stains and oil are films. They have no height and leave the relief under them as it is. Only caked mud and
  crusts are thick.
- Big relief is features with a cause: dents where it was knocked, creases where it was folded, folds where it is
  sat on, and calm between (rule 58). Bumps all over read as felt or stone.
- Real sizes: scratches 0.1-1 mm wide, orange peel a few mm, rust pits 1-5 mm.

## 5. Where things happen

**Contact points first.** For anything people touch, list what is gripped and carried (handles, rims, holds), opened and
closed (caps, latches, doors), kicked, rolled, lifted (base corners, chimes, slots). There paint thins, gloss rises and hand
grime darkens, softly, from the most used spot. A fuel can wears on its three handles and round the spout; a crate on
its hand holes, lid edges and bottom corners; a drum on its top rim and round the bung; a barrier at its lifting points.

**Then every source of age the story supports:**

| source | what it does | where | in a brief |
|---|---|---|---|
| hands, cloths | thinning, polish, grime | grips, rims, openings | `handling`, `edge_wear`, `exposure` (`touch`) |
| knocks, dragging | chips, scratches, dents | corners, base, contact height | `chips`, `scratches`, `dents` |
| sun | paint pales and loses color (red most), varnish and plastic yellow, wood greys, black goes brown-grey | what faces the sky | `fade` |
| oxygen | steel rusts; brass and copper brown, then green; aluminum dulls | chips, seams, edges, where water stays | `rust_edges`, `tarnish`, `verdigris` and `patina` of the material |
| water | streaks below edges, tide lines, mineral rings | below every ledge, hole and seam; the foot | `stains`, `drips` |
| surroundings | splash, mud, dust, soot, moss on damp stone | the foot, tops, recesses | `ground_dirt`, `dust`, `rim_dirt`, `grime` |
| its use | oil under a spout, burns, drips of paint, tape marks | at the cause | a layer each (recipe.md) |

**What each effect looks like:**

| effect | where | shape |
|---|---|---|
| edge wear | convex edges at contact height | thin, broken, absent on many edges (rule 23) |
| scratches | large faces, in the direction of use | a few rubbed places, faint, paler than the surface |
| rust | grows out of chips, in seams, under rims | dark core, brown body, thin orange rim, ragged |
| rust drips | below rusty rims, bolts, seams | straight down, never on tops, dense at the top and fading |
| cavity grime | creases, inner corners, round bolts | a faint thin line, not a filled groove (rule 38) |
| ground dirt | the lowest 10-30 % of a prop, up to about a meter on a vehicle | fades upward, thickest at wheels and corners |
| dust | what lies open to the sky | a thin film everywhere, thicker against walls and rims, gone where touched; changes color, not gloss |
| grease, oil | caps, handles, valves, hinges | dark and glossy (0.2-0.4), soft outline |
| fade | up and sun side | uneven, with soft borders; the paint shifts, no new color is painted |
| standing water | trays, lids, recessed tops | puddles hug the rim on the low side, never islands in the middle; broken faint rings at older levels; small rust pits inside; the inner wall of the rim rusts too |

A puddle mask: `noise` averaged with an `edge_falloff` (100-150 px) of the occlusion inside `ops`, then tight levels; the same field with `border` 4-8 at two
or three levels gives the rings (`examples/oil_drum/recipe.json`).

**Damage spreads and breaks; it never follows an edge as a band.** It runs into the face in some stretches, is missing in others, and
ends in crumbs. The presets do it by share of the surface. A curvature mask times a grunge only cuts holes in a strip.

**Dirt thins out, it does not blur.** Fewer and smaller islands toward the edge, at full detail (rule 37). A gradient alone reads as an
airbrush, and one opacity with a hard outline as a sticker.

**How much:** fewer, well-placed effects. On a used object: rubbed edges 3-4 % of the surface, chips about 1 %, no rust on open faces,
and dirt you notice only beside a clean place. Worn: twice that. Only a wreck has 9 % of rubbed edges, or more than 5 % of
chips and rust.

**Every material ages its own way.** One stack over everything is the most common mistake on machines.

- Rubber: never chipped, rusted or metallic. Dust, dirt, greying, a little orange dust beside rusty steel.
- Glass and lenses: a film low down and grime in the corners. No paint runs past the lens.
- Chrome rods: bright where the seal wipes them, dirty at the ends, no fading.
- Bare steel (tracks, teeth, buckets): polished on contact faces, rust in recesses, no chips, for there is no paint.
- Paint: chips where it is hit, fade on top, dirt from below.

**Size is part of the story.** On a 9 m machine chips stay a few centimeters and mud about a meter high. Do not scale presets by hand.

## 6. What gives it away

- **Straight lines nothing explains.** A mask cut by a plane, a stain that stops at a seam, a bar from a cropped streak. Streaks start at
  their cause and fade down. A pattern meant for one part that touches the next needs its own `only`. The compositor warns
  about most of them: fix every warning.
- **The same blotch twice**, at any distance. Check every large flat area from above.
- **Round spots.** Thresholded noise and dots read as bubbles; real flecks are irregular.
- **Large light and dark clouds** read as camouflage, not age. On real paint most of what you see is under a centimeter, and the
  contrast is low.
- **One brown for all dirt, one orange for all rust.** Dirt is the color of the place; rust runs from near black to orange.
- **Wrong order in time.** Base, paint, wear through the paint, rust in the wear, dirt and dust over everything.

To compare with a scanned object of the same kind but another layout: `python tools/map_stats.py <its textures> <yours>`; ratios near 1 on
`lum_std`, `rough_mean`, `rough_std` and the `detail` rows. With the same UVs use `tools/vtd_look.py`.

## 7. Before handing over

Look at hero, top, detail and low-light views in neutral light:

1. No non-metal under 30 or over 240; clean metals bright, aged ones dulled by a film you can name; no light baked into the color.
2. Roughness inside its row, and it varies as much as that material does, following the shape.
3. The normal map is lit from the right side, with no seams, blocks or stretched areas.
4. Every effect sits at its cause; nothing floats on an untouched face; there are calm places.
5. Beside the reference, with a similar camera: list what differs, most visible first, and fix it. Say in the report what you checked
   and what is still off.
