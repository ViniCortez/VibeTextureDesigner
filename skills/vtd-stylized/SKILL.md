---
name: vtd-stylized
description: Experimental. Use only when the user asks for a stylized, hand-painted, painterly or brush-stroke look from VibeTextureDesigner (vtd) - turning a finished set of PBR maps, or a brief, into painted ones with strokes that follow the form, warm light and cool shadow, painted edges, gloss and relief from the same strokes, or running a Kuwahara filter over textures. Without that request vtd stays realistic. Pair it with vtd-texturing, which does the bake, the brief and the preview.
---

# Hand-painted textures (experimental)

VTD is a realistic tool, and realistic is what you get unless the user asks for something else. This style is a second,
opt-in mode and still **experimental**: its keys and its look may change, and the numbered rules and checks of
`vtd-texturing` do not cover it. Say so when you hand a result over.

`tools/vtd_paint.py` paints over a *finished* set of maps. The realistic work comes first and is not wasted: where the wear,
the dirt and the light parts are is what the painter paints from. A dull base gives a dull painting.

## Use it

In a brief, one more word. Bake, build and preview as in `vtd-texturing`:

```json
{"object": "used red steel cash box", "style": "painted"}
```

In a recipe `"style": "painted"` does the same. Or over textures you already have, a scan or an asset's own:

```
python tools/vtd_paint.py paint <textures> <maps> --out <job>/painted --set stroke=1.4 --set edges.amount=0.5
python tools/vtd_paint.py judge <textures> <job>/painted <maps>
```

`<maps>` is the bake of the mesh. It needs numba, and takes about a minute and a half for a 2K set on four cores. Paint once at
the end: `--preview` shows the layers without the paint, and `tools/vtd_check.py` refuses a painted recipe, because it measures realism.

## What makes it read as painted

A filter alone does not. Oil and Kuwahara filters (both kinds were tried) take the noise out and stop there: a photo out of
focus, with hardly a hard step of color left. What a person sees as painting is decisions, and the tool makes them in a painter's order:

1. **Simplify.** An anisotropic Kuwahara filter removes the grain and keeps the edges of the color areas. It is the underpainting, not the look.
2. **Light in the color.** Lit planes go warmer and lighter, sheltered ones cooler and darker. The color map alone should already show the volume.
3. **Big to small.** A wide flat brush covers everything, then smaller ones go only where the picture is still off. Large quiet
   strokes beside a few small ones is the whole trick; the same stroke size everywhere is wallpaper.
4. **Strokes belong to the form.** They live on the surface in 3D, run along or around it, cross UV seams and turn at a hard edge. One stroke is one color.
5. **Edges are painted, not worn.** Bevels get broken lighter strokes of their own along the edge, creases dark ones.
6. **One hand for all maps.** Gloss and relief come from the same strokes, and a stroke holds one shading normal, so light falls in dabs.

## Turn these first

`library/styles/painted.json` holds the defaults. A change goes in the brief, with the name:

```json
{"object": "old oak barrel", "style": {"name": "painted", "stroke": 1.4, "saturation": 1.2, "edges": {"amount": 0.5}}}
```

| key | does | turn it when |
|---|---|---|
| `stroke` | size of every brush, 1 is made for a prop seen whole | up for a small or far prop, down for a big one or a hero close-up |
| `simplify` | reach of the filter before the paint, share of the longest side | up when scan noise survives, down when small shapes are lost |
| `saturation`, `contrast` | the grade of the color | down on an object that is red or orange already |
| `light`, `shadow`, `key` | painted light, painted shelter, and the side the light comes from (x, y, up) | `light` to 0 when the engine should do all the lighting, or the prop is seen from every side |
| `warm`, `cool` | how far lit and sheltered places drift (OKLab a, b) | towards 0 for a neutral palette |
| `darkest` | no color gets darker than this | up when black parts are holes |
| `marks` | how much of the wear and stains is painted on top | down for a clean, simple object |
| `keep` | saves small signs and lettering from the big brushes | up when a label should stay readable |
| `edges`, `creases` | the strokes along bevels and folds; `amount` is how many of them | down on parts that are nothing but edges |
| `color_play` | how much neighboring strokes differ in hue | 0 for flat cartoon colors |
| `metal` | how metallic metal stays; painted metal carries part of its shine in the color | up in a dark scene with strong reflections |
| `normal_from_strokes`, `relief`, `detail_normal` | light in dabs, bristle relief, and how much of the old normal map stays | the first two to 0 for a color-only style |
| `seed` | other strokes, same picture | when one stroke sits badly |

`"style": "kuwahara"` runs only the filter. It is there to compare with and for cleaning a noisy scan.

## Judge it

Look first, as in `vtd-render-compare`, with the original in the same light:

- **Whole object, small.** The silhouette and the material must read at the size of a thumbnail. Metal is still metal, wood still wood.
- **The color map alone.** It should look like a picture of the object, with light in it.
- **Close up.** Single strokes with a start and an end. If you see soft blotches, it is a filter; if you see confetti, `color_play` or the small brushes are too strong.
- **Direction.** Strokes round a cylinder and along a plank. A frame of strokes inside each panel is a fault.
- **Borders.** No stroke spills from one color area into the next, and no seam shows.

`judge` prints three numbers, before and after, to back up the eye. On three test objects the painting gave:

| number | photo | painted | a filter alone |
|---|---|---|---|
| `calm`: share of flat patches | 0.09 to 0.35 | 0.25 to 0.50 | 0.80 to 0.95 |
| `crisp`: share of hard steps of color | 0.08 to 0.28 | 0.07 to 0.27 | 0.01 to 0.02 |
| `moved`: how far the large colors went | | 6 to 8 | under 1 |

So: calmer than the photo, with its crisp borders kept, and `moved` under 12, or it is no longer that object.

## What carries over from the realistic rules, and what does not

- **Still true:** wear and dirt sit where their cause is, a used object is mostly calm, dirt and scratches are not relief of their own, every material keeps its gloss.
- **Turned round on purpose:** a stroke has a hard border where a realistic mask must be torn and soft; color holds light, which a realistic
  base color must not; paint has a slight relief everywhere.

## Known limits

- The painted light comes from one side and stays in the color when the object turns. `"light": 0` takes it out.
- It paints textures, not shapes. A thin or round low-poly silhouette still looks like the mesh; painters of this style exaggerate the model first.
- Small print becomes brush marks. Add text that must be read as a decal in the engine.
- It cleans up and restates what the maps show. It invents no new shapes, such as painted cracks or chips that were not there.

## Where the method comes from

The look aimed at is the painted 3D of film and series such as Arcane: characters and sets modelled in 3D and textured by hand, with
the color map carrying the light. The style is studied, its artwork is never copied. The filter follows Kyprianidis, Kang and Döllner (2009), the
layers of brushes Hertzmann (1998), strokes that stick to the surface Meier (1996).
