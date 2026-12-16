"""Dirty version of Poly Haven's electric_stove, built over its own textures.

    python build_recipe.py recipe.json [size]

Next to recipe.json: tex/ (convert_textures.py output of the stove's textures) and maps/
(bake_mesh_maps.py --island, then vtd_prop island_edge_map/fold_edge_map). See README.md.
"""
import json, sys
def c(h): return [round(int(h[i:i+2],16)/255,4) for i in (1,3,5)]
UP = {"source": "map:world_space_normals", "channel": "g", "levels": [0.9, 0.97]}
FRONT = {"source": "map:world_space_normals", "channel": "b", "levels": [0.85, 0.95]}
TOP = {"source": "map:position", "channel": "g", "levels": [0.978, 0.988], "wobble": 0}
COOKTOP = {"source": UP, "ops": [dict(TOP, op="multiply")]}
# Hot plates: the dark discs of the original color on the cooktop.
PLATES = {"source": {"source": "tex/basecolor.png", "invert": True, "levels": [0.45, 0.6]},
          "ops": [dict(COOKTOP, op="multiply")]}
def grown(px, blur):
    return {"source": PLATES, "grow": px, "blur": blur}
def ring(outer, inner, blur):
    return {"source": grown(outer, blur), "ops": [dict(grown(inner, 2), op="subtract")]}
def calm(seed, low=0.35, high=0.6, size=0.18):
    # eye rest: large calm zones where the dirt is absent
    return {"source": "noise", "size_m": size, "octaves": 3, "gain": 0.45, "seed": seed,
            "levels": [low, high], "op": "multiply"}
L = []
L.append({"name": "original", "textures": "tex", "effect": "base"})
# 1 Faint yellowed grease film over the cooktop, a little denser near the plates. Smooth: it
#   is a film, not blotches; it mostly changes the gloss.
L.append({"name": "cooktop_film", "effect": "dirt", "opacity": 0.18,
          "fill": {"basecolor": c("#e2cfa6"), "roughness": 0.28},
          "mask": {"source": grown(60, 60), "ops": [dict(COOKTOP, op="multiply"), calm(31, 0.1, 0.9, 0.25), dict(grown(3, 2), op="subtract")]},
          "detail": {"source": "grunge", "name": "smudges", "color": 0.15, "roughness": 0.08}})
# 2 Burnt-on grease ring round each plate (2-3 cm), brown, densest at the plate edge.
L.append({"name": "burnt_halo", "effect": "dirt", "opacity": 0.75,
          "fill": {"basecolor": c("#7a4a22"), "roughness": 0.45},
          "mask": {"source": ring(20, 0, 16), "ops": [dict(COOKTOP, op="multiply"), calm(32, 0.15, 0.45, 0.06)],
                   "breakup": {"amount": 0.7, "spread": 10, "scale": 30, "seed": 7}, "levels": [0.2, 0.85]},
          "detail": [{"source": "grunge", "name": "mottle", "color": 0.35, "roughness": 0.12},
                     {"source": "grunge", "name": "speckle", "color": 0.25, "roughness": 0.08}]})
# 3 Burnt crust right at the plate edge: dark, matte, a little raised.
L.append({"name": "burnt_crust", "effect": "dirt", "opacity": 0.9,
          "fill": {"basecolor": c("#352013"), "roughness": 0.72, "height": 0.6},
          "normal_strength": 0.25,
          "mask": {"source": ring(7, 0, 3), "ops": [dict(COOKTOP, op="multiply"), calm(33, 0.15, 0.4, 0.04)],
                   "breakup": {"amount": 0.9, "spread": 6, "scale": 50, "seed": 9}, "levels": [0.2, 0.6]},
          "detail": {"source": "grunge", "name": "pitting", "color": 0.3, "roughness": 0.1, "height": 0.2}})
# 4 Splatter: drops thrown out of the pans, densest near the plates, glossy when fresh.
L.append({"name": "splatter", "effect": "dirt", "opacity": 0.8,
          "fill": {"basecolor": c("#8e5a26"), "roughness": 0.3},
          "mask": {"source": "grunge", "name": "splatter", "seed": 5, "density": 0.85, "size": 0.3, "droplets": 0.9,
                   "ops": [dict(grown(110, 80), op="multiply"), dict(COOKTOP, op="multiply"), dict(grown(3, 2), op="subtract")],
                   "levels": [0.15, 0.5]}})
# 5 Fine burnt specks (older splatter) over the cooktop.
L.append({"name": "specks", "effect": "dirt", "opacity": 0.7,
          "fill": {"basecolor": c("#5e3a1c"), "roughness": 0.5},
          "mask": {"source": "grunge", "name": "speckle", "seed": 6,
                   "ops": [dict(grown(140, 120), op="multiply"), dict(COOKTOP, op="multiply"), calm(36, 0.2, 0.5, 0.08), dict(grown(3, 2), op="subtract")],
                   "levels": [0.55, 0.8]}})
# 6 The plates themselves: rusty pits and burnt spills on the cast iron.
L.append({"name": "plate_rust", "effect": "rust", "opacity": 0.7, "rules": False,
          "fill": {"basecolor": c("#5a3820"), "roughness": 0.9},
          "mask": {"source": "grunge", "name": "pitting", "seed": 3,
                   "ops": [dict(PLATES, op="multiply")], "levels": [0.2, 0.5]}})
# 7 Grease packed into the cooktop's border and corners, where the cloth never reaches: thin.
L.append({"name": "lip_grime", "effect": "dirt", "opacity": 0.4,
          "fill": {"basecolor": c("#7a5634"), "roughness": 0.5},
          "mask": {"source": "preset", "name": "rim_dirt", "params": {"seed": 21, "reach": 0.8}},
          "detail": {"source": "grunge", "name": "speckle", "color": 0.3, "roughness": 0.1}})
# 8 Drips: grease that ran over the cooktop's front lip and down the knob panel and the
#   door top: thin rivulets ending in a bulb, a few of them, not a curtain.
L.append({"name": "front_drips", "effect": "dirt", "opacity": 0.55,
          "fill": {"basecolor": c("#94683a"), "roughness": 0.3},
          "mask": {"source": "grunge", "name": "leaks", "seed": 17, "density": 0.5, "length": 0.18, "width": 0.006, "haze": 0.08,
                   "ops": [dict(FRONT, op="multiply"),
                           {"source": "map:position", "channel": "g", "levels": [0.3, 0.8], "op": "multiply", "wobble": 0}],
                   "levels": [0.15, 0.6]},
          "detail": {"source": "grunge", "name": "mottle", "color": 0.2}})
# 8b Oven door: grease splashed on its lower frame when trays go in and out, and a greasy
#    film on the glass with wiped arcs.
L.append({"name": "door_splash", "effect": "dirt", "opacity": 0.6, "except": {"name": ["*glass*"]},
          "fill": {"basecolor": c("#9a6c38"), "roughness": 0.32},
          "mask": {"source": "grunge", "name": "splatter", "seed": 23, "density": 0.5, "size": 0.25, "droplets": 0.9,
                   "ops": [dict(FRONT, op="multiply"),
                           {"source": "map:position", "channel": "g", "levels": [0.62, 0.42], "op": "multiply", "wobble": 0},
                           {"source": "map:position", "channel": "g", "levels": [0.3, 0.36], "op": "multiply", "wobble": 0}],
                   "levels": [0.2, 0.5]}})
L.append({"name": "glass_film", "effect": "dirt", "opacity": 0.6, "rules": False,
          "only": {"name": ["*glass*"]},
          "fill": {"basecolor": c("#5e4630"), "roughness": 0.4},
          "mask": {"source": "grunge", "name": "smudges", "seed": 24,
                   "ops": [{"source": "noise", "size_m": 0.1, "seed": 25, "levels": [0.3, 0.7], "op": "average"}],
                   "levels": [0.2, 0.8]}})
# 9 Sticky film with stuck dust on the knob panel (steam and greasy fingers).
L.append({"name": "panel_grease", "effect": "dirt", "opacity": 0.22,
          "fill": {"basecolor": c("#b39468"), "roughness": 0.36},
          "mask": {"source": FRONT, "ops": [{"source": "map:position", "channel": "g", "levels": [0.84, 0.88], "op": "multiply", "wobble": 0}]},
          "detail": [{"source": "grunge", "name": "smudges", "color": 0.25, "roughness": 0.08},
                     {"source": "grunge", "name": "speckle", "color": 0.45, "roughness": 0.1}]})
# 10 Hand grime on handles and knobs: darker, rubbed, glossy where touched.
L.append({"name": "hand_grime", "effect": "dirt", "opacity": 0.45,
          "fill": {"basecolor": c("#6a5641"), "roughness": 0.4},
          "only": {"name": ["dial*"]},
          "mask": {"source": "preset", "name": "handling_wear", "params": {"seed": 8, "levels_low": 0.3}},
          "detail": {"source": "grunge", "name": "smudges", "color": 0.3}})
# 10b Grime on the grab bars, where hands close on them: narrow, rubbed, not blotches.
L.append({"name": "handle_grime", "effect": "dirt", "opacity": 0.35,
          "fill": {"basecolor": c("#8a7458"), "roughness": 0.38},
          "mask": {"source": "map:curvature", "levels": [0.6, 0.68],
                   "ops": [{"source": "map:world_space_normals", "channel": "b", "levels": [0.6, 0.9], "op": "multiply"},
                           {"source": "map:position", "channel": "b", "levels": [0.95, 0.97], "op": "multiply", "wobble": 0},
                           {"source": "noise", "size_m": 0.06, "seed": 61, "levels": [0.35, 0.65], "op": "multiply"}],
                   "blur": 3},
          "detail": {"source": "grunge", "name": "smudges", "color": 0.3}})
# 11 Floor dirt: a few cm at the plinth only, kitchens get mopped.
L.append({"name": "floor_dirt", "effect": "dirt", "opacity": 0.5,
          "fill": {"basecolor": c("#6a6052"), "roughness": 0.85},
          "mask": {"source": "height", "range_m": [0.01, 0.07],
                   "ops": [{"source": "noise", "size_m": 0.05, "seed": 51, "levels": [0.3, 0.6], "op": "multiply"}],
                   "breakup": {"amount": 0.6, "spread": 8, "scale": 30, "seed": 52}},
          "detail": {"source": "grunge", "name": "dust", "color": 0.3, "roughness": 0.1}})
R = {"story": "Electric stove in a family kitchen, years of daily cooking and rare cleaning: grease burnt onto the white enamel around the plates, splatter thrown from the pans, rust pits on the plates, grease run over the front lip, a sticky film on the knob panel, hand grime on knobs and handles, floor dirt at the base. Built over the stove's original textures.",
     "size": int(sys.argv[2]) if len(sys.argv) > 2 else 2048, "maps": "maps", "wear": "medium",
     "bbox_size": [0.503, 0.859, 0.648], "layers": L}
json.dump(R, open(sys.argv[1], "w"), indent=1)
