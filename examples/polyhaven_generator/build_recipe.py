"""Write the recipes that rebuild the Poly Haven portable generator with VTD.

  python examples/polyhaven_generator/build_recipe.py <work dir> ['{"size": 1024}']

<work dir> holds maps/ (baked, with the reference ids), labels/ and clean_normal.png, as the
README's steps make them. Writes <work dir>/recipes/clean.json (base colors and labels only)
and <work dir>/recipes/vtd.json (with the wear). The optional JSON overrides the numbers
passed through p() below, for quick tuning runs.
"""
import json, sys
from pathlib import Path
G = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()

def srgb(h): return [round(int(h[i:i+2], 16) / 255, 3) for i in (1, 3, 5)]

P = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
def p(k, d): return P.get(k, d)

BASE = [
    {"name": "yellow paint", "only": "yellow_paint", "material": "steel_painted",
     "params": {"color": srgb(p("yellow", "#9a7828")), "roughness": p("yellow_rough", 0.33)}},
    # Metals of a used engine are never bare: a film of oil and dust dulls them evenly, which
    # the reference shows as metallic 0.4-0.7 everywhere. Grime film first, metal through it.
    {"name": "frame film", "only": "black_frame", "fill": {"basecolor": srgb("#24221f"), "metallic": 0.0, "roughness": 0.3}},
    {"name": "frame steel", "only": "black_frame", "material": "steel_bare", "opacity": p("frame_metal", 0.42),
     "params": {"color": srgb("#4c4a47"), "roughness": 0.28, "brushed": 0.2}},
    {"name": "engine", "only": "engine_grime", "fill": {"basecolor": srgb(p("engine", "#4a4235")), "metallic": 0.05,
                                                        "roughness": 0.66},
     "detail": {"source": "grunge", "name": "dust", "seed": 3, "color": 0.7, "roughness": 0.08}},
    {"name": "engine variation", "only": "engine_grime", "adjust": {"brightness": 0.06, "saturation": -0.1},
     "effect": "base", "mask": {"source": "noise", "size_m": 0.03, "seed": 31, "levels": [0.4, 0.8]}},
    {"name": "aluminum film", "only": "aluminum", "fill": {"basecolor": srgb("#7a7773"), "metallic": 0.0, "roughness": 0.45}},
    {"name": "aluminum", "only": "aluminum", "material": "aluminum", "opacity": 0.6,
     "params": {"color": srgb("#8a8884"), "roughness": 0.3, "oxidation": 0.5}},
    {"name": "steel film", "only": "steel_light", "fill": {"basecolor": srgb("#8c8a87"), "metallic": 0.0, "roughness": 0.55}},
    {"name": "steel", "only": "steel_light", "material": "steel_bare", "opacity": 0.72,
     "params": {"color": srgb("#aaa8a5"), "roughness": 0.42, "brushed": 0.4}},
    {"name": "black plastic", "only": "black_plastic", "material": "plastic",
     "params": {"color": srgb("#363431"), "roughness": 0.5, "scuffs": p("plastic_scuffs", 0.2)}},
    {"name": "grey sheet film", "only": "plastic_grey", "fill": {"basecolor": srgb("#76716c"), "metallic": 0.0, "roughness": 0.56}},
    {"name": "grey sheet", "only": "plastic_grey", "material": "steel_bare", "opacity": 0.2,
     "params": {"color": srgb("#8a8782"), "roughness": 0.5, "brushed": 0.3}},
    {"name": "white plastic", "only": "white_plastic", "material": "plastic",
     "params": {"color": srgb("#cfccc4"), "roughness": 0.5, "scuffs": 0.3}},
    {"name": "red", "only": "red_part", "material": "plastic", "params": {"color": srgb("#8a2826"), "roughness": 0.3}},
    {"name": "orange", "only": "orange_part", "material": "plastic", "params": {"color": srgb("#c08030"), "roughness": 0.4}},
    {"name": "rubber", "only": "rubber", "material": "rubber", "params": {"color": srgb("#2a2723"), "roughness": 0.72}},
    {"name": "glass", "only": "*glass*", "fill": {"basecolor": srgb("#0a0a0a"), "metallic": 0.0, "roughness": 0.05}},
]
LABEL_MASK = str(G / "labels" / "mask.png")
LABELS = [{"name": "labels", "textures": str(G / "labels"), "effect": "base", "mask": str(G / "labels" / "mask.png")}]

STORY = ("A rental-yard generator a few years old: yellow tank chipped on the corners and edges "
         "it gets dragged by, scuffed on the sides, oily grime on the engine and in every recess, "
         "a little rust in the frame's chips and on the bolts, dust on top. Still runs, still clean "
         "enough to rent out.")

WEAR = [
    {"name": "chips", "only": ["yellow_paint"], "material": "steel_bare",
     "params": {"color": srgb("#6e6a64"), "roughness": 0.5}, "height_offset": -0.02, "height_edge": "sharp",
     "mask_ops": [{"op": "subtract", "source": LABEL_MASK}],
     "mask": {"source": "preset", "name": "edge_chips", "params": {"seed": 3, "levels_low": p("chip_lo", 0.4),
                                                                   "levels_high": p("chip_hi", 0.48)}}},
    # Use scratches cut the paint's surface, not its film: a lighter, glossier line in color
    # and roughness, nothing in the normal map (library/microsurface.json: scratches relief 0).
    {"name": "scratches", "only": ["yellow_paint"], "effect": "scratches",
     "fill": {"basecolor": srgb(p("scratch_color", "#b39a5c")), "roughness": p("scratch_rough", 0.2)},
     "opacity": p("scratch_op", 0.45),
     "mask_ops": [{"op": "subtract", "source": LABEL_MASK}],
     "mask": {"source": "preset", "name": "surface_scratches", "params": {"seed": 8}}},
    {"name": "rust", "material": "iron_rusted", "effect": "rust", "opacity": 0.6,
     "mask": {"source": {"source": "preset", "name": "edge_chips", "params": {"seed": 3}},
              "ops": [{"source": "noise", "size_m": 0.08, "seed": 21, "op": "multiply"}],
              "levels": [0.45, 0.65]}},
    {"name": "frame rust film", "only": ["black_frame"], "material": "iron_rusted", "effect": "rust",
     "opacity": p("frame_rust", 0.07), "mask": {"source": "noise", "size_m": 0.08, "seed": 17, "levels": [0.4, 0.8]}},
    {"name": "grime", "fill": {"basecolor": srgb("#2a2217"), "roughness": p("grime_rough", 0.75)},
     "opacity": p("grime_op", 0.75), "effect": "dirt", "except": ["plastic_grey"],
     "mask_ops": [{"op": "subtract", "source": LABEL_MASK}],
     "mask": {"source": "preset", "name": "cavity_dirt", "params": {"seed": 7, "levels_low": p("cav_lo", 0.6),
                                                                    "levels_high": p("cav_hi", 0.78), "scale": 14}},
     "detail": {"source": "grunge", "name": "dust", "seed": 37, "color": 0.35}},
    {"name": "oily engine", "only": ["engine_grime", "aluminum", "steel_light"],
     "fill": {"basecolor": srgb("#2a241c"), "roughness": 0.5}, "opacity": 0.35, "effect": "stains",
     "mask": {"source": "noise", "size_m": 0.04, "seed": 12, "levels": [0.45, 0.75]}},
    {"name": "smudges", "only": ["yellow_paint"], "fill": {"basecolor": srgb("#3a3020"), "roughness": 0.7},
     "opacity": p("smudge_op", 0.25), "effect": "dirt",
     "mask_ops": [{"op": "subtract", "source": LABEL_MASK}],
     "mask": {"source": "grunge", "name": "dust", "seed": 44, "scale": 2.0, "levels": [0.65, 0.9]}},
    {"name": "ground", "fill": {"basecolor": srgb("#4a3c2a"), "roughness": 0.9}, "opacity": 0.7,
     "mask": {"source": "preset", "name": "ground_dirt", "params": {"seed": 2, "reach_m": 0.15}}},
    {"name": "dust", "fill": {"basecolor": srgb("#7a6e5c"), "roughness": 0.9}, "opacity": 0.1,
     "mask_ops": [{"op": "subtract", "source": LABEL_MASK}],
     "mask": {"source": "preset", "name": "top_dust", "params": {"seed": 4}}},
]

common = {"size": p("size", 2048), "maps": str(G / "maps"), "physical_scale": True,
          "base_normal": str(G / "clean_normal.png"), "ambient_occlusion": str(G / "maps" / "ambient_occlusion.png"),
          "material_rules": {"metal": {"rust": 0.25}, "paint": {"rust": 1}, "plastic": {"dirt": 0.4, "stains": 0.3},
                             "glass": {"dirt": 0, "dust": 0, "stains": 0, "rust": 0}, "rubber": {"dirt": 0.5, "rust": 0}}}
out = G / "recipes"
out.mkdir(exist_ok=True)
(out / "clean.json").write_text(json.dumps({**common, "layers": BASE + LABELS}, indent=1))
(out / "vtd.json").write_text(json.dumps({**common, "wear": p("wear", "medium"), "story": STORY,
                                          "layers": BASE + LABELS + WEAR}, indent=1))
print("written")
