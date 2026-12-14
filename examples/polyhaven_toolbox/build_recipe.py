"""Write the recipes that rebuild the Poly Haven metal toolbox with VTD.

  python examples/polyhaven_toolbox/build_recipe.py <work dir> ['{"size": 1024}']

<work dir> holds maps/ (baked, with the reference ids), labels/ and clean_normal.png, as the
README's steps make them. Writes <work dir>/recipes/clean.json and vtd.json.
"""
import json, sys
from pathlib import Path
G = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
P = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
def p(k, d): return P.get(k, d)
def srgb(h): return [round(int(h[i:i+2], 16) / 255, 3) for i in (1, 3, 5)]

BASE = [
    {"name": "green paint", "only": "green_paint", "material": "steel_painted",
     "params": {"color": srgb(p("green", "#6c7265")), "roughness": p("green_rough", 0.4)}},
    {"name": "brass", "only": "brass", "material": "brass",
     "params": {"color": srgb(p("brass", "#c8b88c")), "roughness": 0.5}},
    {"name": "steel film", "only": ["steel", "dark_steel"], "fill": {"basecolor": srgb("#6c6c68"), "roughness": 0.6}},
    {"name": "steel", "only": ["steel", "dark_steel"], "material": "steel_bare", "opacity": 0.8,
     "params": {"color": srgb("#9a9a94"), "roughness": 0.5, "brushed": 0.2}},
]
LABEL_MASK = str(G / "labels" / "mask.png")
LABELS = [{"name": "badge", "textures": str(G / "labels"), "effect": "base", "mask": LABEL_MASK}]
NO_LABEL = [{"op": "subtract", "source": LABEL_MASK}]

STORY = ("An old army-green steel toolbox: paint chipped to rusty steel on the edges and corners "
         "it is carried and dropped on, a few rust blooms on the flat panels, long fine scratches "
         "everywhere from tools thrown inside, grime in the corners and seams.")

WEAR = [
    # Chips go through the paint to steel that has rusted: rust material with a shallow step.
    {"name": "chips", "only": ["green_paint"], "material": "iron_rusted", "effect": "chips",
     "params": {"color": srgb("#6b4a38"), "bare_metal": 0.2}, "height_offset": -0.015, "height_edge": "sharp",
     "mask_ops": NO_LABEL,
     "mask": {"source": "preset", "name": "edge_chips", "params": {"seed": 5, "density": p("chip_density", 0.45)}}},
    {"name": "rust blooms", "only": ["green_paint"], "material": "iron_rusted", "opacity": p("bloom_op", 0.45),
     "params": {"color": srgb("#6b4a38")}, "mask_ops": NO_LABEL,
     "mask": {"source": "preset", "name": "rust_spots", "params": {"seed": 9}}},
    # Scratches through the paint film show the dark, rust-stained primer: color and roughness
    # only (library/microsurface.json gives scratches no relief).
    {"name": "scratches", "only": ["green_paint"], "effect": "scratches",
     "fill": {"basecolor": srgb(p("scratch_color", "#5a4537")), "roughness": p("scratch_rough", 0.6)},
     "opacity": p("scratch_op", 0.75), "mask_ops": NO_LABEL, "intensity": False,
     "mask": {"source": "grunge", "name": "scratches", "seed": 11, "scale": 1.0, "levels": [0.25, 0.5]}},
    {"name": "grime", "fill": {"basecolor": srgb("#3b3a30"), "roughness": 0.75}, "opacity": p("grime_op", 0.25),
     "effect": "dirt", "mask_ops": NO_LABEL,
     "mask": {"source": "preset", "name": "cavity_dirt", "params": {"seed": 7, "levels_low": 0.7, "levels_high": 0.9}}},
    {"name": "dust", "fill": {"basecolor": srgb("#8a8574"), "roughness": 0.9}, "opacity": 0.1, "mask_ops": NO_LABEL,
     "mask": {"source": "preset", "name": "top_dust", "params": {"seed": 4}}},
]

common = {"size": p("size", 2048), "maps": str(G / "maps"), "physical_scale": True,
          "base_normal": str(G / "clean_normal.png"), "ambient_occlusion": str(G / "maps" / "ambient_occlusion.png"),
          "material_rules": {"metal": {"rust": 0.3, "scratches": 0.3}},
          # 0.54 mm texels (a small box at 2K): the paint's orange peel turns into steeper
          # slopes than on the generator (1.2 mm), so it gets half the default relief.
          "microsurface": {"materials": {"steel_painted": p("paint_relief", 0.12)}}}
out = G / "recipes"
out.mkdir(exist_ok=True)
(out / "clean.json").write_text(json.dumps({**common, "layers": BASE + LABELS}, indent=1))
(out / "vtd.json").write_text(json.dumps({**common, "wear": p("wear", "medium"), "story": STORY,
                                          "layers": BASE + LABELS + WEAR}, indent=1))
print("written")
