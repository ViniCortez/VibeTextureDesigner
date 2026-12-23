# From a photo, or from a sentence

Photo-only mode: a mesh and a photo (or only words), no textures to measure against. Rules 5, 10, 14, 18, 20, 26.
Worked examples: `examples/ottoman/brief_photo.json`, `examples/brass_pot/brief_photo.json`, `examples/props_from_photo`.

## 1. Read the photo before you write a number

Open it at full size and answer these. Each answer becomes a key of the brief.

1. **Which parts?** One per material and finish. A face that is darker though the light hits it is another
   finish, not a shadow (rule 20). Read every face on its own.
2. **Color** of each part, on a lit, clean, glare-free place.
3. **Gloss** from the highlights (rule 26): none = matte, roughness 0.7 and more, and even; soft = satin, 0.4-0.6;
   sharp = glossy, 0.1-0.35. Crisp and unbroken = smooth finish; broken into sparkle = textured.
4. **Metal or not?** Bare metal mirrors its surroundings; oxidised steel shows crisp cast shadows
   (bare-metal.md).
5. **What happened to it?** Count chipped edges, rust, scratches, stains. Say where each one is and what put
   it there. Damage comes from the photo, never from the condition's name: the TV was dusty, and got rust
   it never had (rule 5).
6. **Where is it calm?**

With no reference at all, look for some: 8-15 photos of the same object in the same condition, from
several searches (whole object, condition, close-ups of each material, every face).

## 2. Name the parts

`python tools/vtd_prop.py islands <maps> --out <dir>` numbers every UV island and prints its share and its center (0-1 of the
box), which tells front from back without a render. To see the numbers on the mesh:
`blender -b --factory-startup -P tools/blender/render_preview.py -- --mesh <asset> --textures <dir> --out <job>/islands --views hero`.

- The biggest part is the one without a `"where"`; later parts win. Read each big island on the sheet, not by its
  size: on the TV the biggest front island was the frame and not the screen.
- Many small islands at once (rivets, raised letters):
  `{"islands": {"max_share": 0.45, "center": {"depth": [0.86, 1]}}}`.
- Other ways to say where: `position` (a slab of the box), `band` (a strip across it), `map` (a baked attribute), `mask` (a
  file), `mesh_material`; `and` cuts two of them (the TV's speaker grille is one island inside a box).
- A part whose islands do not exist prints a warning: read the build's lines.

## 3. Colors (rules 10, 18)

- `python tools/vtd_prop.py palette <photo>` prints the main colors with their share, a gloss hint and, for dark ones, `albedo ~`
  (rule 52, leather.md). For bare metal add `--metal` (rule 48, bare-metal.md).
- **Use them almost as they are.** The photo's main cluster was within 1 to 4 delta E of the original for the
  alarm's red, the gas bottle and the TV. Do not brighten a dark photo: "correcting" the ammo can's olive
  lighter cost 4 points.
- Correct only against something of known color inside the photo (white print, a grey part). Never correct
  by eye from a render in colored light: the courtyard sky turns olive gold and grey steel blue, and that
  "fix" made the rack worse. `vtd_compare.py review` uses neutral light.
- Sheen, wear and sun stand between the color you ask for and the one you see. When the photo's light is neutral, render your build in
  the same light, take the median of the same open face in both, and multiply your color by the ratio of the two in linear light. Two
  rounds took the life jacket from 11 delta E to 3. Do it part by part, and not when the photo's light is colored.
- A stained surface's clean color is its calm area, not the median (ceramic.md).

## 4. Condition and wear

Pick the condition by counting, then correct effect by effect; the numbers multiply the condition's:

```json
{"object": "olive ammo can with yellow stencils", "condition": "used", "finish": "smooth",
 "parts": [{"name": "can", "material": "steel_painted", "color": "#4a4a33", "roughness": 0.6}],
 "wear": {"chips": 0.6, "rust_edges": {"amount": 1, "where": {"up": [0.0, 0.3]}}, "scratches": 1.5, "stains": 0,
          "grime": {"amount": 0.8, "where": {"cavity": true}, "color": "#3a3a2e"}}}
```

- 0 drops an effect, 1 is the condition's, 2 doubles it. An effect the condition lacks starts from a used
  object's. A part's own `"wear"` multiplies on top.
- `where` keeps it in a band of the box (`up`, `x`, `depth`, 0-1) or in recesses (`"cavity": true`). `on` and `off` name parts.
- An effect in the wrong place is worse than none.

## 5. Text and signs (rule 14)

Every printed mark of the reference is there; the alarm's lever had lost the arrow under PULL DOWN.

- Transcribe it. Never invent serial numbers, brands or slogans: use what the photo shows or what the
  object cannot do without.
- `{"text": "PULL DOWN", "color": "#f2efe6", "at": [0.5, 0.4, 0.0], "normal": [0, 0, -1], "text_m": [0.03, 0.005], "font": "bold"}` in `"decals"`. `at` is
  0-1 of the box, `normal` the side it faces, so it lands right however the UVs are cut. `text_m` is the word's width and
  its capital height, measured on the original; without one use `size_m`.
- `"shape": "arrow", "points": "down"` for signs, `"image"` for a logo (cut from the photo, or drawn), `"stencil": true` for
  sprayed letters.
- Molded print: `"height": 0.1, "bevel_px": 2`. Letters that are real geometry are a part with their own color.
- Check 11 asks for 60 % of the reference's colored print.

## 6. A sentence is enough to begin

`{"object": "used green steel jerrycan"}` is a whole brief: type, material, color and condition come from the words, in
English or Portuguese. `python tools/vtd_prop.py defaults "<description>"` prints what it would take.
Your own words win over `library/object_types.json`.

- The object is made of the material named for it. What stands behind "with" is a piece: "brown leather chair with wooden feet" is a
  chair of leather, "cadeira de couro com pés de madeira" too. Of two materials for the object itself the first counts.
- A sentence makes one part. The build prints what it leaves out: the pieces the words name, with material and color, the parts that kind
  of object usually has, and the words that changed nothing. Give those pieces islands and they are parts.
- Rust, scratches, dents or "old" set the condition, unless they speak of a piece with a material of its own ("worn wooden legs").
- "Metal", "steel" and "aço" alone are painted steel, or what that object is usually made of. "Iron" and "ferro" are cast iron, on a gate or a chair
  painted steel. Say "cast iron", "ferro fundido", "galvanized" or "stainless" when it matters.
- For cloth, paper and wicker the library has no material: the build stops and says what to use instead.
