# Realistic texturing concepts and where VTD implements them

Research done on 16/12 after Vini's feedback on the worn metal rack ("edges too marked, a uniform
line with no breakup", "no eye rest", "random stains on the shelf tops"). Each concept below
says what artists do, why it matters, and which VTD rule (`skills/vtd-texturing/SKILL.md`,
"Feedback rules") and check (`tools/vtd_check.py`) holds it. Sources are listed per concept;
the full list is at the end. The "In VTD" lines describe the tool as of 23/12; concept 11 is what
measuring finished assets added.

How the research was gathered: artist articles on ArtStation (blogs and Magazine), 80.lv
breakdowns, Adobe's PBR guide and Epic's documentation, read in full with a web search and page
fetch tool. A second set of notes on ArtStation articles (Ayi Sanchez, Alex Murphy, ricky982)
was gathered with Firecrawl. Most artists give few exact numbers; where a line is a summary of
several sources rather than one artist's statement it says **(synthesis)**.

## 1. Edge wear: thin, broken, subtle, placed by contact

- **What artists do.** Procedural edge generators are a starting point only; raw curvature
  wear "looks poor" and mechanical. Break the curvature mask with spots or a warp, subtract AO
  so protected edges stay clean, keep it at about 40 % opacity, and put the harsher wear where
  hands and other objects touch. Edge highlights from bevels are not wear.
- **Why it matters.** A uniform bright line along every edge is the most recognisable CG tell.
- **In VTD.** Rule 23. The `edge_wear` mask preset covers a share of the surface (3.5 % on a used
  object), leaves half of the edges alone, stays off sheltered ones and thins out into crumbs.
  Checks 16 (gaps along the edge at least 25 %, variation CV at least 0.5) and 17 (edge contrast
  near the reference's).
- **Sources.** howelg (ArtStation) modern gun texturing; 80.lv SKS weapon, S.T.A.L.K.E.R. 2
  toolbox, old stove, DBAL laser, lockers; 80.lv milling machine ("minor wear first, sharper
  wear only on sharp edges").

## 2. Eye rest and detail hierarchy

- **What artists do.** Give coverage unevenly so the eye can rest; group marks at three scales
  (big, medium, small); put the busy detail at a few focal points and leave clean areas.
  "Subtract grunge from masks to create zones of different intensity." Ayi Sanchez's pyramid
  puts readability and hierarchy (macro texturing) above micro detail.
- **Why it matters.** Even noise over the whole surface makes it unreadable at a distance and
  flat up close. This was the biggest measurable gap: the originals' detail density varied
  2-3 times more than ours (coefficient of variation 0.34-0.97 vs 0.14-0.34).
- **In VTD.** Rules 22 and 55. The `rest` layer thins the marks in flat zones picked by a large
  world noise and keeps the grain there; chips, rust and decals stay crisp. The first version
  blurred those zones, which read as low-res patches: in the originals calm places keep 53-87 % of
  the grain. Check 15 has two halves: the grain stays, and the marks leave calm areas.
- **Sources.** Wendy de Boer, "Everything is a design" (ArtStation); GameTextures, "The art
  fundamentals within materials"; 80.lv hard-surface baking tips, SKS weapon, screwdriver;
  Ayi Sanchez, "What makes a good texture?" (ArtStation).

## 3. Every mark has a cause (storytelling)

- **What artists do.** Decide the object's story first: age, user, use. Every scratch should
  have a reason; remove the ones that don't. One specific damage spot beats scratches
  everywhere. Overtexturing is the most common mistake.
- **Why it matters.** Random marks read as noise, marks with a cause read as history.
- **In VTD.** Rule 27, and rule 5 (damage comes from the reference). The photo-only rack
  brief removed its drip streaks and cloudy stains because the photo shows none.
- **Sources.** howelg (ArtStation); 80.lv "Adding history in material design of props", old
  stove, old chair; Aman Shaikh's aiming laser ("think like a user").

## 4. Dust, dirt and grime by position

- **What artists do.** Dust on up-facing and occluded faces (world-space normal x AO x
  cavity); dirt and moisture dark in crevices and recesses; grime around knobs and handles;
  touched areas lighter and glossier; greasy areas shiny, old baked-on buildup matte.
- **Why it matters.** Dirt in the right place is what grounds an object; dirt in random clouds
  looks like a texture overlay.
- **In VTD.** Rules 24, 38 and 47. `rim_dirt` (rims and corners of faces that look up), `ground_dirt`
  (the lowest 30 % of the height, at most 0.35 m), `cavity_dirt` as a thin line along the creases,
  faint stains. Checks 18 (rim darker than middle on top faces), 8 (grime by height), 21 and 22
  (creases) and 23 (spots where the reference has none).
- **Sources.** 80.lv old chair, Substance Designer storytelling, wooden box, old stove,
  S.T.A.L.K.E.R. 2 toolbox. **(synthesis)** for shelf tops: no source covers them directly.

## 5. Several thin grunge layers, not one cloudy noise

- **What artists do.** Mix noises and grunge maps the way real layers form: a light unifying
  film, varied dust, chunky particles, cavity dirt, each at low opacity and its own scale.
  Hand-placed marks break up the procedural look.
- **Why it matters.** A single noise at high opacity is the "cloudy blotch" look Vini flagged.
- **In VTD.** `library/conditions.json` stacks rim dirt, grime, ground dirt, stains and dust as separate
  low-opacity layers with torn edges. Checks 15, 18 and 34 catch some uniform clouds; on an original
  that is blotchy itself they pass, so look at the low-light board.
- **Sources.** GameTextures; 80.lv old stove (six dust passes), DBAL laser, vintage TV, putty
  knife, wooden box.

## 6. Roughness carries most of the realism

- **What artists do.** Treat roughness as the most important map. Fingerprints, smudges and
  oily films live mostly in roughness. Plastic about 0.65-0.9. A common mistake is everything
  too glossy. Always change roughness along with color.
- **Why it matters.** Under light, roughness variation is what reads as use.
- **In VTD.** Rule 8 (roughness-only imperfections), rule 13 (roughness per part like the
  reference, level and spread), rule 26 (gloss read from the photo's highlights: `vtd_prop.py
  palette` prints matte, satin or glossy per color) and rule 54: `exposure` makes sheltered places
  duller and touched ones smoother on every prop (checks 10, 30 and 34).
- **Sources.** Adobe PBR guide part 2; Epic physically based materials; 80.lv learning
  Substance, Substance Designer storytelling; Alex Murphy (ArtStation).

## 7. Albedo values and color variation

- **What artists do.** Non-metal albedo about 30-50 to 240 sRGB, metals 180-250, no baked
  lighting or AO. Black is never pure black. Subtle hue and value variation inside each
  material, from a coherent scheme.
- **Why it matters.** Out-of-range albedo breaks lighting; flat color looks like plastic.
- **In VTD.** Rule 10 (color from the reference), rule 18 (judge color under neutral light), rule
  53 (grain at every size, whose color drifts along its own hue, as measured on originals).
- **Sources.** shinsoj, PBR color space and albedo chart (ArtStation); Adobe PBR guide; Epic;
  Aman Shaikh's aiming laser.

## 8. Metallic is 0 or 1 in theory, layers form in order

- **What artists do.** Metallic 0 for paint, rust, dirt and oxide, 1 for raw metal. Layers
  in the order they formed: metal, primer, paint, wear, dirt, rust. A chip has a thin paint
  lip. Dust is never metallic.
- **Why it matters.** Grey metallic values make paint look like foil and dirt look wet.
- **What finished assets show.** Not a switch: thin films of oxide and oil are finer than a texel, so
  used machine metal sits at 0.4-0.7, oxidised sheet at 0.05-0.15 and a lustre glaze at 0.25-0.55
  over whole faces.
- **In VTD.** Rule 7 (metal stays metal), rule 19 (metallic per part like the reference), rule 4
  (torn chips with a halo). Dirt, rust and paint stay 0.
- **Sources.** Adobe PBR guide and peeled paint tutorial; Epic; 80.lv old chair, milling
  machine.

## 9. Height only for real relief

- **What artists do.** Thin-coat scratches go in color and roughness with almost no height;
  height is for dents, chips and stamps.
- **In VTD.** Rule 1 (films carry no relief), rule 21 (old paint and sheet steel nearly flat), rule 58
  (relief is dents, folds and creases with calm between, not bumps all over).
- **Sources.** howelg (ArtStation); 80.lv lockers, Substance Designer storytelling.

## 10. Reading a reference photo

- **What artists do.** Mark up the reference first: color and roughness variation, dirt
  points, damage. Highlights and shadows are not color changes. Judge roughness from
  reflections. Texture what you see, not what you know.
- **In VTD.** Rule 20 (each face its own material), rule 26 (gloss from highlights), rule 25
  (match the shape, not the score).
- **Sources.** howelg (ArtStation); GameTextures; 80.lv lockers, learning Substance, putty
  knife.

## 11. What measuring finished assets added

Thirteen Poly Haven props were measured at 2K on 22/12, band by band and place by place. Rules 53 to 58
come from there, and one older rule of ours was wrong.

- **Detail has the same strength at every size**, from one texel to a hundred, in color, gloss and
  relief (`library/spectra.json`). We had believed that color hardly changes from texel to texel; 11
  of the 13 originals broke the check that said so, and it had pushed every texture toward soft, even
  color.
- **It gathers in places.** Plain noise of the right strength still reads as felt; the grain of real
  surfaces is far more uneven (kurtosis 5-17 at one texel, against 3).
- **Gloss and tone follow the shape.** Sheltered places are 4-15 L* darker and 0.12-0.35 rougher; faces
  that look up are never rougher than the rest.
- **Damage is small.** Chips cover 0.7-2.8 % of painted metal, mostly crumbs of 2-3 mm.
- **Medians cannot judge a texture.** Noise with the right histogram scored a perfect 0 in our old
  measure and a flat fill beat good textures, so `tools/vtd_look.py` compares what the eye sees.

Source: our own measurements, repeatable with `tools/vtd_look.py` and `tools/vtd_regress.py`.

## Sources

ArtStation
- https://howelg.artstation.com/blog/category/3
- https://shinsoj.artstation.com/blog/Q9j6/pbr-color-space-conversion-and-albedo-chart
- https://kit_art.artstation.com/blog/vmBW/edge-widths-__necessarydetails_2
- https://wendydeboer.artstation.com/blog/category/3
- https://alexmurphy3darts.artstation.com/blog
- https://magazine.artstation.com/?p=31537
- https://www.artstation.com/blogs/kratos/7yRB/3-what-makes-a-good-texture-texturing-concepts
- https://www.artstation.com/blogs/ricky982/9AEAz/stylized-fundamentals-guide

80.lv
- https://80.lv/articles/tips-on-hard-surface-texturing-baking
- https://80.lv/articles/tutorial-adding-history-in-material-design-of-props/
- https://80.lv/articles/sks-hard-surface-texturing-in-weapons-art/
- https://80.lv/articles/how-to-texture-an-authentic-old-stove-with-substance-3d-painter/
- https://80.lv/articles/001agt-002mrs-tips-and-storytelling-in-substance-designer
- https://80.lv/articles/how-to-texture-worn-out-dbal-b2-laser-gun-in-substance-3d-painter
- https://80.lv/articles/how-to-model-texture-a-photorealistic-wooden-box-with-natural-wear-and-tear
- https://80.lv/articles/texturing-an-aged-phone-booth-with-substance-3d-painter
- https://80.lv/articles/learning-substance-professional-tips-and-tricks
- https://80.lv/articles/old-surfaces-the-chair-creation-guide
- https://80.lv/articles/setting-up-damage-on-battered-vintage-tv-in-3d/
- https://80.lv/articles/creating-a-weathered-toolbox-for-s-t-a-l-k-e-r-2-cost-of-hope/
- https://80.lv/articles/80-s-highschool-lockers-adding-worn-out-look-in-substance-painter
- https://80.lv/articles/hard-surface-tips-modeling-texturing-a-used-putty-knife
- https://80.lv/articles/breakdown-modeling-texturing-realistic-aiming-laser-with-substance-3d
- https://80.lv/articles/texturing-a-screwdriver-using-substance-3d-painter
- https://80.lv/articles/designing-appealing-textures-for-a-3d-prop-in-substance-3d-painter
- https://80.lv/articles/breakdown-precision-milling-drilling-machine-made-with-zbrush-substance-3d

Documentation and other
- https://www.adobe.com/learn/substance-3d-designer/web/the-pbr-guide-part-2
- https://www.adobe.com/learn/substance-3d-painter/web/substance-painter-peeled-paint-effect
- https://dev.epicgames.com/documentation/en-us/unreal-engine/physically-based-materials-in-unreal-engine
- https://medium.com/gametextures/the-art-fundamentals-within-materials-378440e37de
- https://www.creativebloq.com/features/10-ways-to-texture-like-a-pro
