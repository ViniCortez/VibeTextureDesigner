#!/usr/bin/env python3
"""vtd_check: automatic checks for the feedback Vini already gave, so it never comes back.

Run it on every prop after compositing; a FAIL is a regression to fix before anyone looks at the
renders.

    python3 tools/vtd_check.py RECIPE OUT [--maps BAKED] [--ref REF_TEXTURES] [--ref-clean CLEAN] [--all] [--json]

RECIPE is the recipe vtd_prop.py built (its parts, layers and microsurface), OUT the folder
layer_composite.py wrote with --save-masks (maps + masks/<layer>.png), BAKED the baked maps (default:
the recipe's own "maps", found from the recipe's folder as the compositor does) and REF the original
texture set when there is one. Without a reference the checks use fixed limits measured on Poly Haven
props; with one they compare to it.

It prints a count per topic, every FAIL with its numbers, then what could not be checked and why
(--all adds what passed). Read the last part too: "0 failed" says little when half the parts were not
checked. Missing masks or maps are a FAIL of their own. The check numbers are those of this file; the
rules they hold are in skills/vtd-texturing/SKILL.md ("Feedback rules, never regress"), numbered on
their own.

Only texels on the mesh count (vtd_reference.coverage), never the padding in the gutter.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from functools import cached_property
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_brief  # noqa: E402
import vtd_look  # noqa: E402
import vtd_limb  # noqa: E402
import vtd_molded  # noqa: E402
import vtd_morph  # noqa: E402
import vtd_pieces  # noqa: E402
from vtd_reference import (box, broken_maps, coverage, find_map, gray, island_ids, lines, material_ids, pale_lines, read_image,  # noqa: E402
                           read_map, region_names, srgb_to_lab)
from vtd_image import file_name  # noqa: E402
import vtd_recipe  # noqa: E402
import vtd_regions  # noqa: E402

SIZE = 2048
FILM_EFFECTS = ("scratches", "wear", "dirt", "dust", "stains", "fade")
DAMAGE_EFFECTS = ("chips", "rust")
SOFT_EFFECTS = ("dirt", "dust", "stains")
METALS = ("steel_bare", "aluminum", "brass", "copper", "chrome")  # bronze is left out: its patina covers the metal

LIMITS = {
    "color_texel": 3.0,      # basecolor 1-texel band x100 without a reference: 13 Poly Haven props reach 2.8 (at
                             # 0.6 eleven of the 13 fail, and photo-only work gets soft, even color)
    "color_texel_stone": 5.0,  # bare concrete: a cast statue 4.5
    "color_texel_ref": 2.5,  # with one: this many times the reference's,
    "color_texel_min": 0.6,  # and always allowed up to this
    "salt_step": 12.0,       # a texel this far off the median of its 3x3 (L*), and 6 times what is usual around it
    "salt": 0.85,            # % of a part's texels that may stand out like that without a reference: originals to 0.80
    "salt_ref": 2.0,         # with one: this many times the reference's,
    "salt_min": 0.1,         # and always allowed up to this
    "blob_ratio": 1.15,      # normal 2-3 + 4-8 bands over the 1-texel band: above reads as orange peel / blur
    "blob_min": 0.3,         # smoother than this at 1 texel, the relief is the model's own shape (originals 0.26-0.28)
    "blob_ref": 1.6,         # or this many times the reference's mid bands
    "relief_ref": (0.5, 1.5),  # check 32: relief at 1-2 texels over the reference's
    "relief_min": (0.005, 0.01),  # slope a part needs before "too little", and may have before "too much", counts
    "scratch_slope": (0.03, 3.0),  # check 35: slope along a line that reads as a scratch, or 3 times the part's usual
    "scratch_share": 0.01,   # share of a part on such lines where the reference has none: scratches cut into the
    "scratch_ref": 1.25,     # normal map 1.4-30 %, VTD's builds 0.0-0.5 %; more passes only while the part has no
                             # more lines than this times the reference's (creases and wrinkles somewhere else)
    "sheltered_gloss": 0.12,  # check 30: sheltered minus open roughness, off the reference's by at most this
    "film_relief": 1.25,     # normal tilt inside a film layer over the part around it
    "film_floor": 0.3,       # x100 tilt a film may add on a near-smooth surface (noise, seams)
    "threads": 0.3,          # check 38: share of the fine relief of a cloth that lies on one regular thread: six Poly
    "threads_ref": 0.5,      # Haven cloths 0.39-0.94, paint, wood and brass 0.08-0.16, noise 0.02. Or this share of the reference's
    "clay_stain": 0.3,       # check 39: how closely gloss follows redness on stained clay: a pot 0.89, floor tiles 0.81, roof tiles
                             # 0.36, a clay-colored glaze under brown dirt 0.03
    "contact": (4.0, 0.1, 0.95),  # check 40: wood where something touches it is this much darker (L*), rougher and, for its lightness,
    "drunk": (3.0, 0.05, 1.2),  # polished stone where it is sheltered: L* darker, rougher, times as colored for its lightness; old marble has 8, 0.21, 1.7
                             # as colored as the open wood: old oak 14, 0.31 and 1.10, under a grey film of dirt 6, 0.17 and 0.86
    "rust_film": (0.4, 0.6, 2.0),  # check 42: how closely the gloss of rust on sheet follows its color (old sheet 0.75, clouds of one brown 0.15), the
                             # share of the original's that will do, and its fine relief over the steel's (0.9; rust with bumps 6 to 9)
    "border": (1.2, 0.35, 0.1, 0.25),  # check 43: L*a*b* change at 2-4 texels from a border that counts as a line of its own (rust on bare
                             # and painted steel 1.5-6.8, paint chips 0.1-1.0), the share of the original's that will do; the same for the fade
    "haze": (0.35, 0.12, 0.6),  # check 44: a cloud that thins out has this much of it between the two tones, specks of this contrast there,
    # and a build must have this share of both; old zinc 0.59 and 0.16, a torn mask on it 0.41 and 0.09
    "weathering": (10.0, 2.5, 0.5),  # check 45: an original this much paler above (L*) whose hue drifts this far stood outdoors; share of both a build must show
    "limb": (0.56, 0.5, 4.0),  # check 49: share of the original's color change that goes across the limb (0.5 = no direction), how much of its lead over 0.5 a build must have, and how many times longer than thick a limb is
    "print": (0.3, 0.5),  # check 51: share of the fine relief of a coat that lies on the grid of the cloth under it, from where it counts (a dipped glove 0.48, thirteen other surfaces 0.20 and less), and how much of the original's a build must have
    "worn_way": (4.0, 0.4),  # check 53: how far (L*) what stands proud lies from the flats in an original from where it counts, and share of that way a build must go (worn gilding -8.7; made as chipped paint +0.8)
    "soaked": (0.03, 4.0, 0.5),  # check 52: share of a label or a board under rust and share of it still white from where it counts, how much yellower (b*) than a plain mix of the two their border is (an old label 15), and share of the original's a build must show
    "broken": (0.196, 0.5, 0.062),  # check 50: share of a relief's bending that its sharpest tenth holds in even noise (broken rock 0.25), how much of the original's lead over it a build must have, and how much an original bends per texel to count as broken (rock 0.070, cast and carved stone 0.055 and less)
    "mold": (0.2, 0.5),  # check 48: share of the original's fine change that comes back a whole number of times round the axis (color 0.28, gloss 0.63 on a tread; 0.00-0.09 on sixteen other props), share of it a build must show
    "worn_skin": (14.0, 0.6, 0.55, 3.0),  # check 57: chroma an original's cloth spans (10 to 90 %) from where its coat counts as worn, share of that and of its fine part a build must reach, and what "fine" is, in mm
    "amber": (25.0, 3.0, 0.6, 0.4, 1.5),  # check 58: lightness an original's wood spans (5 to 95 %) and chroma its middle has over the line between both ends from where it counts as oiled, shares of the two a build must reach, mm
    # that the grain is averaged over
    "two_surfaces": (0.4, 0.6, 0.15),  # check 56: how far apart the gloss of an original's plastic lies (15 to 85 %) from where it is two surfaces, share of that a build must reach, and how far off the dull share may be
    # on the average of five heights
    "coat_gone": (11.0, 0.9, 0.15),  # check 55: how near a coat's color (L*a*b*) still counts as the coat, share of it in the original under which it has gone, and how
    # far off a build may be on the average of five heights (0.08-0.10 with a coat that is gone, 0.45-0.48 as a wall paint with wear on it)
    "seam_wear": (6.0, 0.05, 2.5, 0.4, 2.5),  # check 54: how much darker (L*) than the open hide counts as worn, share of the strip in the original from where it counts, how far off the hue may be (torn grain 0.4-0.9, a grime layer 4.0-4.3), least and most share of the original's
    "pieces": (0.115, 0.15, 0.5),  # check 47: how sharp the original's grooves are (0.12-0.22 on woven strips, 0.00-0.11 on fourteen other props), how much more its color steps across them than elsewhere (0.18-0.33), share of both a build must show
    "patina": (0.05, 0.05, 1.5, 0.5),  # check 46: least share of a part under patina and bare, an original this much duller (roughness) and this many times rougher in relief under it; share of both a build must show
    "rust_relief": 1.1,      # rust must be rougher in the normal map than the paint around it
    "metal_min": 0.5,        # metal parts keep metallic after dirt
    "damage_ref": 1.5,       # damage share of a part at most this times the reference's (+1 %)
    "grime_corr": 0.3,       # height profile of darkening against the reference
    "part_de": 6.0,          # mean color difference per part (CIELAB dE); at 12 a recolor of 10 dE passes
    "rough_median": 0.08,    # part roughness median against the reference's
    "rough_spread": 1.6,     # part roughness 10-90 % spread at most this times the reference's (+0.08)
    "rough_spread_low": 0.5,  # and at least this times it, where the reference spreads over rough_spread_min
    "rough_spread_min": 0.05,
    "marks_de": 25.0,        # a texel this far from its part's median color is a printed mark
    "marks_ref": 0.6,        # marks (text, arrows) at least this share of the reference's
    "molded_ref": 0.4,       # molded relief (bevels, embossed print) at least this share of the ref's
    "metal_median": 0.15,    # part metallic median against the reference's
    "metal_share": 0.05,     # share of metallic texels (> 0.5) within this, or half the reference's
    "metal_light": 8.0,      # L*, light end of a metal part vs the reference (console chrome logo 76 vs 94)
    "calm_grain": 0.05,      # check 15: grain (1-2 texels) in a part's calmest tenth over its usual, without a
                             # reference: originals 0.06-0.90, on parts of calm_blocks blocks and more (the brass
    "calm_blocks": 200,      # pot's small knob is one flat coat of paint: 0.00 on 107 blocks)
    "calm_grain_ref": (0.7, 0.25),  # with one: this share of its ratio, where that is at least 0.25
    "calm_marks": 0.3,       # marks (4-32 texels) vary across a part this much (coefficient of variation): originals
                             # 0.39 and more, the same marks shuffled evenly 0.11-0.46
    "calm_marks_ref": 0.6,   # with a reference: this share of its variation (1 is always enough)
    "drawn": (0.25, 0.006, 0.01),  # check 33: change from texel to texel in color (dE), roughness or slope: one of them
    "edge_gaps": 0.25,       # share of convex edge texels with no edge wear at all
    "edge_cv": 0.5,          # variation of the wear along the edges (coefficient of variation)
    "edge_contrast": 6.0,    # median L* jump from a part's face to its worn edges; over it, without a reference, the
    "edge_even": 1.45,       # pale edge must be broken: jump over its own 25-75 % spread. Originals 0.0-1.40 (brass
    "edge_max": 20.0,        # 17.9 L* pale, a fire alarm's lever 13.9), an even line mostly 2-15. Never over edge_max
    "edge_contrast_ref": 1.4,  # or this many times the reference's (+1)
    "dirt_fade": 10.0,       # texels of a 2K map from a dirt mask's core to where its fade drops under 0.1
    "dirt_fade_ref": 0.4,    # or this share of the reference's fade (Poly Haven boots: ~35 px)
    "dirt_detail": 0.12,     # fine detail (2 px high-pass rms over the mean) left inside the fade
    "dirt_detail_ref": 0.4,  # or this share of the reference's (boots: 0.33; a plain blur: 0.01-0.08)
    "crease_texels": 2000,   # crease-line texels a 2K bake needs before checks 21-22 apply
    "crease_min": 0.03,      # mean mask on the crease lines before a layer counts as cavity dirt
    "crease_fill": 0.6,      # groove floor (6-24 px off the line) over the line: jerrycan groove fill 0.99-1.04,
                             # occlusion 0.20, rim dirt 0.49, crease source 0.07
    "crease_dark_min": 0.01,  # the reference darkens on its creases at least this much before 22 applies
    "crease_dark": (0.4, 2.5),  # VTD's darkening on the crease lines over the reference's
    "hard_L": 6.0,           # one-texel L* step that reads as a hard edge (check 25)
    "hard_rough": 0.12,      # the same in roughness
    "hard_drawn": 0.01,      # share of an island's texels with hard edges the reference lacks
    "hard_length": 0.5,      # length of those edges over the square root of the island's area: blobs on 6 % of a large
                             # island 0.9-3.9 and only 0.3 % of its texels; the console before and after 20/12 5.5, 0.07
    "inside_dL": 6.0,        # rule 49: inside-vs-outside lightness gap within 6 L* of the reference's
    "streak_dir": 0.15,      # rule 50: share of a part's color-detail gradient along "up" within this of the ref's
    "fine_detail": 0.6,      # rule 51: a part's color detail under 9 texels at least this share of the ref's (blur check)
    "spot_min": (0.004, 0.01),  # rule 39: below 0.4 % of the object nobody sees pale marks; dark and gloss ones 1 %
    "spot_misplaced": 0.5,   # share of the result's spots where the reference has none
    "spot_gap": 0.01,        # per region: shares this close always pass
    "spot_ratio": (0.5, 2.0),
    "spot_region": 0.03,     # regions under 3 % of the object are skipped
    "spot_max": 0.08,        # over 8 % of one kind on the reference it is the main pattern (peeled paint over
                             # wood, a two-tone design), not marks: that kind is not compared
    "tone_shape": 0.5,       # check 34: share of the large tone that follows the shape, over the reference's,
    "tone_shape_min": 0.15,  # where that is at least this: originals 0.05-0.66, random fields 0.00-0.03
    "tone_spread": 1.6,      # large tone at most this many times the reference's, plus what nobody sees
    "tone_floor": {"basecolor": 0.5, "roughness": 0.01},
    # Checks 36 and 37, without a reference: per class, from 26 Poly Haven originals (in brackets: theirs, then what looked
    # wrong). No limit for a class whose originals measure like the fault: varnished wood 0-71 % clouds, painted wood 87,
    # glaze 0-97; and lines are the grain of wood, the ribs and brushing of metal, the runs of a glaze.
    "clouds": {"paint": 0.55,      # (0-0.37; camouflage 0.91-0.94)
               "plastic": 0.53,    # (0-0.44; 0.62-0.75)
               "cast iron": 0.40,  # (0.17-0.24; 0.48)
               "metal": 0.45, "leather": 0.6, "stone": 0.4,  # (0.02-0.28), (0-0.43), (0.03-0.04)
               "paper": 0.4, "rubber": 0.4},                 # (0.11) and (0.02), one original each
    "dashes": {"paint": 0.003,       # (0-0.0023; 0.0016-0.0033)
               "plastic": 0.005,     # (0-0.0042; 0.0052-0.011)
               "cast iron": 0.004,   # (0-0.0012; 0.0077-0.0089)
               "leather": 0.005,     # (0.0002-0.0017; a net of creases 0.033)
               "stone": 0.006, "paper": 0.012, "rubber": 0.012},  # (0.0009-0.0028), (0.0083), (0.0078)
}
TOPICS = {"files": "maps and masks", "parts": "parts", "color": "color", "gloss": "gloss", "metal": "metal",
          "relief": "relief", "detail": "fine detail and calm", "wear": "edge wear and damage", "dirt": "dirt",
          "spots": "spots and clouds"}


# ---------------------------------------------------------------- report
class Report:
    def __init__(self):
        self.rows, self.number, self.topic, self.note = [], 0, "files", ""

    def add(self, rule: str, ok: bool, detail: str):
        """One result; `detail` starts with "<part, layer or kind>: " where the rule was judged for one."""
        part = re.match(r"([^:(]{1,60}): ", detail)
        self.rows.append({"check": self.number, "topic": self.topic, "rule": rule, "status": "ok" if ok else "FAIL",
                          "part": part[1] if part else "", "detail": detail})

    def skip(self, rule: str, why: str, part: str = ""):
        """A check that could not run, or could not judge one part: listed, never silent."""
        self.rows.append({"check": self.number, "topic": self.topic, "rule": rule, "status": "skip",
                          "detail": f"{part}: {why}" if part else why, "why": why, "part": part})

    def count(self, status: str) -> int:
        return sum(r["status"] == status for r in self.rows)

    def failed(self) -> int:
        return self.count("FAIL")

    def text(self, everything: bool = False) -> str:
        """The printed report: a count per topic, what failed, what could not be checked and why, and the
        total. With everything=True what passed too, with its numbers."""
        lines = [f"{'':<24}{'FAIL':>6}{'ok':>6}{'not checked':>13}"]
        for topic, title in TOPICS.items():
            counts = [sum(r["topic"] == topic and r["status"] == s for r in self.rows) for s in ("FAIL", "ok", "skip")]
            if any(counts):
                lines.append(f"{title:<24}" + "".join(f"{n or '-':>{w}}" for n, w in zip(counts, (6, 6, 13))))
        for status in ("ok", "FAIL") if everything else ("FAIL",):
            rows = [r for topic in TOPICS for r in self.rows if r["topic"] == topic and r["status"] == status]
            lines += [""] * bool(rows) + [f"{status:<6}{r['rule']:<42} {r['detail']}  (check {r['check']})" for r in rows]
        groups = {}
        for r in self.rows:
            if r["status"] == "skip":
                groups.setdefault((r["rule"], r["why"]), []).append(r["part"])
        lines += [""] * bool(groups) + [f"--    {rule:<42} {why}" + (f": {', '.join(parts)}" if any(parts) else "")
                                        for (rule, why), parts in groups.items()]
        skipped = self.count("skip")
        if not self.rows:
            return "nothing to judge: this prop has none of what the check looks at"
        lines += ["", *[self.note] * bool(self.note), f"{self.failed()} failed of {len(self.rows) - skipped}" + (f", {skipped} not checked (the -- lines say why)" if skipped else "")]
        return "\n".join(lines)


# ---------------------------------------------------------------- what the checks read
class Job:
    """The recipe, textures, masks and baked maps of one check run, each loaded once. Side "o" is the
    result (ours), "r" the reference."""

    def __init__(self, recipe: dict, out: Path, maps: Path | None, ref: Path | None = None, ref_clean: Path | None = None,
                 size: int = SIZE):
        self.recipe, self.out, self.maps, self.ref, self.ref_clean, self.size = recipe, out, maps, ref, ref_clean, size
        self.rep, self.layers = Report(), recipe["layers"]
        self.sets = {"o": self.textures(out), "r": self.textures(ref) if ref else {}}
        self.broken = broken_maps(self.sets["r"])
        for channel in self.broken:
            self.sets["r"][channel] = None
        self._map, self._mask, self._lab, self._bands, self._tilt, self._dense = {}, {}, {}, {}, {}, {}
        mesh = coverage(maps, size) if maps is not None and maps.is_dir() else None
        self.has_mesh = mesh is not None
        self.covered = np.ones((size, size), bool) if mesh is None else mesh
        self.find_parts()
        # Texels a few px from a UV island border carry seams, and texels under chips and rust carry
        # relief on purpose: the relief checks leave both out.
        self.clean = self.covered.copy()
        if (edge := self.map("island_edge")) is not None:
            self.clean &= edge < 0.94
        for layer in self.layers:
            if layer.get("effect") in DAMAGE_EFFECTS and (m := self.mask(layer["name"])) is not None:
                self.clean &= box(m, 6) < 0.005

    def textures(self, folder: Path) -> dict:
        found = {c: read_map(folder, c, self.size) for c in ("basecolor", "roughness", "metallic", "normal")}
        if found["basecolor"] is not None:
            color = found["basecolor"]
            found["basecolor"] = np.repeat(color[..., None], 3, -1) if color.ndim == 2 else color[..., :3]
        return found

    def find_parts(self) -> None:
        """The parts: the recipe's base layers, by their masks. A part without a mask takes the region of its
        name in material_id.png; a raw recipe that marks no base layer is judged by those regions, or as
        one whole object."""
        self.parts = [layer for layer in self.layers if layer.get("effect") == "base"]
        self.part_sel = {p["name"]: m > 0.5 for p in self.parts if (m := self.mask(p["name"])) is not None}
        self.parts_from = ""
        missing = [p["name"] for p in self.parts if p["name"] not in self.part_sel]
        if self.parts and not missing:
            return
        regions = {}
        if self.maps is not None and (self.maps / "material_ids.json").is_file():
            ids, entries = material_ids(self.maps, self.size)
            names = region_names(entries)
            regions = {names[e["id"]]: (ids == e["id"], e) for e in entries if (ids == e["id"]).any()}
        self.part_sel.update({name: regions[name][0] for name in missing if name in regions})
        if not self.parts:
            self.parts_from = "the regions of material_id.png" if regions else "the object as one part"
            regions = regions or {"object": (np.ones((self.size, self.size), bool), None)}
            self.part_sel = {name: sel for name, (sel, _) in regions.items()}
            self.parts = [{"name": name, "class": vtd_regions.classify(e)[0] if e else "unknown"} for name, (_, e) in regions.items()]

    def map(self, name: str, channel: int | None = 0) -> np.ndarray | None:
        """A baked map (one channel, or all with channel=None); None when the bake lacks it."""
        if name not in self._map:
            path = self.maps / f"{name}.png" if self.maps is not None else None
            self._map[name] = read_image(path, self.size) if path is not None and path.is_file() else None
        data = self._map[name]
        return data if data is None or channel is None or data.ndim == 2 else data[..., channel]

    def mask(self, name: str) -> np.ndarray | None:
        if name not in self._mask:
            path = self.out / "masks" / f"{file_name(name)}.png"
            self._mask[name] = gray(read_image(path, self.size)) if path.is_file() else None
        return self._mask[name]

    def get(self, side: str, channel: str) -> np.ndarray | None:
        return self.sets[side].get(channel)

    def lab(self, side: str) -> np.ndarray:
        if side not in self._lab:
            self._lab[side] = srgb_to_lab(self.get(side, "basecolor"))
        return self._lab[side]

    def lightness(self, side: str) -> np.ndarray:
        return self.lab(side)[..., 0]

    def bands(self, side: str, channel: str, sel: np.ndarray) -> list:
        """Median change between box blurs of 0, 1, 3, 8 and 24 texels, inside sel (x100)."""
        if (side, channel) not in self._bands:
            data = self.get(side, channel)
            data = normal_xy(data) if channel == "normal" else data
            levels = [data] + [box(data, r) for r in (1, 3, 8, 24)]
            self._bands[side, channel] = [np.linalg.norm(a - b, axis=-1) for a, b in zip(levels[:-1], levels[1:])]
        return [float(np.median(b[sel]) * 100) for b in self._bands[side, channel]]

    def tilt(self, side: str) -> np.ndarray:
        """Local relief: change of the normal against its 7-texel average."""
        if side not in self._tilt:
            xy = normal_xy(self.get(side, "normal"))
            self._tilt[side] = np.linalg.norm(xy - box(xy, 3), axis=-1)
        return self._tilt[side]

    def dense(self, side: str, channel: str) -> np.ndarray:
        """Detail per octave (1, 2, 4 ... 32 texels) in every block of 32 texels, as vtd_look measures it."""
        if (side, channel) not in self._dense:
            self._dense[side, channel] = np.stack([vtd_look.to_blocks(d, ok, self.size >> vtd_look.TONE) for _, _, d, ok
                                                   in vtd_look.octaves(self.values(side, channel), self.covered.astype(np.float32), 6)])
        return self._dense[side, channel]

    def px(self, value: float) -> int:
        """A distance given in texels of a 2048 map, in texels of this run (one at least)."""
        return max(1, int(round(value * self.size / SIZE)))

    def values(self, side: str, channel: str) -> np.ndarray:
        """A channel in the units of vtd_look: L*a*b*, roughness, slope of the normal."""
        if channel == "basecolor":
            return self.lab(side)
        return normal_xy(self.get(side, channel)) if channel == "normal" else self.get(side, channel)[..., None]

    def tone(self, data: np.ndarray) -> np.ndarray:
        """Mean of (size, size, n) data over the covered texels of every block of 32."""
        weight = self.covered.astype(np.float32)
        for _ in range(vtd_look.TONE):
            data, weight = vtd_look.pool(data, weight)
        return data

    @cached_property
    def part_ids(self) -> np.ndarray:
        """The part of every texel, 1 and up in the order of part_sel; 0 off the mesh."""
        ids = np.zeros((self.size, self.size), np.int32)
        for i, sel in enumerate(self.part_sel.values()):
            ids[sel & self.covered] = i + 1
        return ids

    @cached_property
    def part_blocks(self) -> dict:
        """The blocks of 32 texels that lie in one part only."""
        labels, weight = self.part_ids, self.covered.astype(np.float32)
        for _ in range(vtd_look.TONE):
            labels = vtd_look.block_labels(labels)
            weight = vtd_look.pool(weight[..., None], weight)[1]
        labels = np.where(weight > 0.3, labels, 0)  # a corner of an island is no block: its missing detail read as a calm place without grain
        return {name: labels == i + 1 for i, name in enumerate(self.part_sel)}

    def in_blocks(self, rule: str, least: int = 60):
        """(name, blocks) of every part with enough blocks of its own; the others are listed as not checked."""
        for name, blocks in self.part_blocks.items():
            if (count := int(blocks.sum())) >= least:
                yield name, blocks
            else:
                self.rep.skip(rule, f"under {least} blocks of 32 texels", f"{name} ({count})")

    @cached_property
    def island(self) -> np.ndarray | None:
        """UV island ids, 0 in the gutter; None when the bake has none."""
        if self.maps is None or not (self.maps / "island.png").is_file():
            return None
        return np.where(self.covered, island_ids(self.maps, self.size), 0)

    @cached_property
    def creases(self) -> np.ndarray | None:
        return crease_lines(self.recipe, self.out, self.maps, self.size)

    def kind(self, name: str) -> str:
        """What a part is made of, for the limits per class: its class, or "cast iron" and "painted wood", which measure unlike it."""
        layer = next((p for p in self.parts if p["name"] == name), {})
        if layer.get("material") == "cast_iron":
            return "cast iron"
        entries = self.classes
        kind = vtd_brief.MATERIAL_CLASS.get(layer.get("material")) or layer.get("class") or entries.get(name, "unknown")
        under = {n for one in self.layers if one.get("effect") != "base" and str(one.get("material", "")).startswith("wood") for n in only_names(one.get("only"))}
        return "painted wood" if kind == "paint" and name in under else kind

    @cached_property
    def classes(self) -> dict:
        """Region name to class, from the baked maps."""
        file = self.maps / "material_ids.json" if self.maps is not None else None
        if file is None or not file.is_file():
            return {}
        entries = json.loads(file.read_text(encoding="utf-8"))["entries"]
        names = region_names(entries)
        return {names[e["id"]]: vtd_regions.classify(e)[0] for e in entries}

    def judged(self, rule: str, area: np.ndarray, least: int):
        """(name, texels) of every part with enough texels in area; the others are listed as not checked."""
        for name, sel in self.part_sel.items():
            sel = sel & area
            if (count := int(sel.sum())) >= least:
                yield name, sel
            else:
                self.rep.skip(rule, f"under {least} texels", f"{name} ({count})")

    def lacks(self, needs: tuple) -> str:
        """What is missing for a check, in words; empty when it can run."""
        for need in needs:
            side, _, channel = need.rpartition(" ")
            if channel in ("basecolor", "roughness", "metallic", "normal"):
                if side == "ref" and self.ref is None:
                    return "needs --ref"
                if self.get("r" if side == "ref" else "o", channel) is None:
                    broken = " (its file is white everywhere)" if side == "ref" and channel in self.broken else ""
                    return f"no {channel} map in the {'original' if side == 'ref' else 'result'}{broken}"
            elif need == "masks":
                if not (self.out / "masks").is_dir():
                    return "no saved masks"
            elif need == "coverage":
                if not self.has_mesh:
                    return "no coverage.png, island.png or position.png in the baked maps"
            elif self.map(need) is None:
                return f"no {need}.png in the baked maps" + (" (bake with --ao-far)" if need == "ambient_occlusion_far" else "")
        return ""


CHECKS = []
NO_PARTS = "no part has a mask, or a region of its name in the baked maps"


def check(number: int, topic: str, rule: str, needs: tuple = (), also: dict | None = None):
    """Registers a check: its number, its topic, the rule it is listed under when it cannot run, and what
    it needs: maps of the result ("roughness"), of the reference ("ref roughness"), of the bake
    ("curvature") or the saved "masks". also: {number: rule} of the checks the same function makes on the way."""
    def wrap(function):
        CHECKS.append(({number: rule, **(also or {})}, topic, needs, function))
        return function
    return wrap


def numbers() -> list:
    """Every check number there is."""
    return sorted({n for rules, *_ in CHECKS for n in rules})


def run(recipe: dict, out: Path, maps: Path | None, ref: Path | None = None, ref_clean: Path | None = None, size: int = SIZE,
        only: tuple = ()) -> Report:
    """Every check on one texture set, or those with the numbers in `only`."""
    if unknown := sorted(set(only) - set(numbers())):
        raise SystemExit(f"no check {', '.join(map(str, unknown))}: they go from {numbers()[0]} to {numbers()[-1]}")
    paths = [Path(p) if p is not None else None for p in (out, maps, ref, ref_clean)]
    job = Job(recipe, *paths, size=size)
    if ref is None:
        job.rep.note = "without --ref this only finds faults it knows: 0 failed does not say that it looks right. Look at the render, in low light too"
    for rules, topic, needs, function in CHECKS:
        wanted = {n: rule for n, rule in rules.items() if not only or n in only}
        if not wanted:
            continue
        job.rep.topic = topic
        if missing := job.lacks(needs):
            for n, rule in wanted.items():
                job.rep.number = n
                job.rep.skip(rule, missing)
            continue
        job.rep.number = next(iter(rules))
        try:
            function(job)
        except Exception as error:  # one check that breaks does not take the other thirty with it, and never passes in silence
            if os.environ.get("VTD_DEBUG"):
                raise
            job.rep.add(next(iter(wanted.values())), False, f"this check broke, a bug of its own: {type(error).__name__}: {error} (VTD_DEBUG=1 shows where)")
        for n, rule in wanted.items() if not job.part_sel else ():  # it looked at every part, and there was none
            if all(r["check"] != n for r in job.rep.rows):
                job.rep.number = n
                job.rep.skip(rule, NO_PARTS)
    if only:
        job.rep.rows = [r for r in job.rep.rows if r["check"] in only]
    return job.rep


# ---------------------------------------------------------------- files
@check(1, "files", "every layer's mask is saved")
def files_are_there(job: Job) -> None:
    """Without this a composite made without --save-masks ends with "0 failed", a good texture and a flat fill alike."""
    rep, names = job.rep, [layer["name"] for layer in job.layers]
    if not (job.out / "masks").is_dir():
        rep.add("every layer's mask is saved", False, f"no masks/ in {job.out}: composite with --save-masks, or most layers go unchecked")
    else:
        lost = [n for n in names if job.mask(n) is None]
        rep.add("every layer's mask is saved", not lost, f"{len(names)} layers" if not lost else
                f"no mask for {', '.join(lost)}: the recipe changed after the composite")
    if job.maps is None or not job.maps.is_dir():
        rep.add("the baked maps are there", False, f"no folder {job.maps}: pass --maps")
    else:
        lost = [f"{n}.png" for n in ("position", "world_space_normals", "curvature", "ambient_occlusion", "island") if job.map(n) is None]
        rep.add("the baked maps are there", not lost, f"{job.maps}" + (f" has no {', '.join(lost)}" if lost else ""))
    lost = [c for c in ("basecolor", "roughness", "normal") if job.get("o", c) is None]
    rep.add("the result's maps are there", not lost, f"{job.out}" + (f" has no {', '.join(lost)} map" if lost else ""))
    # A broken download or a failed bake reads as wrong lighting. White metallic alone is an object all of metal.
    for folder, white in [("result", broken_maps(job.sets["o"]))] + ([("original", job.broken)] if job.ref else []):
        rep.add("no flat-white maps", not white, f"{folder}: {' and '.join(white) or 'none'} white everywhere" +
                (" (a broken file: not compared)" if white and folder == "original" else ""))
    if job.ref is not None and find_map(job.out, "basecolor") and find_map(job.ref, "basecolor"):
        mine, orig = (Image.open(find_map(folder, "basecolor")).size[0] for folder in (job.out, job.ref))
        if mine < min(orig, job.size):
            rep.skip("result and original at one size", f"the result is {mine} px, the original {orig} px: the checks enlarge it, so its fine "
                                                        f"detail can fail for that alone (composite at {min(orig, job.size)} px)")


# ---------------------------------------------------------------- parts
@check(0, "parts", "every part gets its base layer")
def parts_exist(job: Job) -> None:
    """Gaming console, 19/12: a part named "chrome" was read as the class chrome and its layer covered no
    texel, so the chrome logo came out as the plastic under it."""
    if job.parts_from:
        job.rep.skip("the recipe marks its parts", f"no layer has \"effect\": \"base\": judged by {job.parts_from}")
    for name in (p["name"] for p in job.parts):
        if (sel := job.part_sel.get(name)) is None:
            job.rep.skip("every part gets its base layer", "no mask", name)
        else:
            job.rep.add("every part gets its base layer", bool(sel.any()), f"{name}: {100 * float(sel[job.covered].mean()):.2f} % of the surface")


@check(26, "parts", "UV padding follows the part", needs=("island", "metallic"))
def padding_follows_the_part(job: Job) -> None:
    """Rule 48, brass pot, 20/12. The gutter around a non-metal part's islands carries that part, not the
    metal of the part next to it: a brass gutter round the wooden knob bleeds metal into the knob's
    edges once the texture is filtered."""
    met = job.get("o", "metallic")
    for name, sel in job.part_sel.items():
        own = sel & job.covered
        if own.sum() < 500 or float(met[own].mean()) >= 0.3:
            continue
        others = np.zeros_like(own)
        for other, osel in job.part_sel.items():
            if other != name:
                others |= osel & job.covered
        ring = dilate(own, 3) & ~job.covered & ~dilate(others, 4)
        if ring.sum() < 50:
            continue
        gm = float(met[ring].mean())
        job.rep.add("UV padding follows the part", gm < 0.3,
                    f"{name}: metallic {gm:.2f} in its gutter (non-metal part; vtd_prop pads the parts, rule 48)")


# ---------------------------------------------------------------- color
@check(9, "color", "part color like the reference", needs=("basecolor", "ref basecolor"))
def part_color(job: Job) -> None:
    """Ammo box color, 15/12."""
    for name, sel in job.judged("part color like the reference", job.covered, 4000):
        de = float(np.linalg.norm(np.median(job.lab("o")[sel], 0) - np.median(job.lab("r")[sel], 0)))
        job.rep.add("part color like the reference", de <= LIMITS["part_de"], f"{name}: median dE {de:.1f}")


@check(11, "color", "printed marks like the reference", needs=("basecolor", "ref basecolor"))
def printed_marks(job: Job) -> None:
    """Every printed mark of the reference is there (the lever's arrow was missing, 15/12)."""
    edge = job.map("island_edge")
    inner = job.clean if edge is None else job.clean & (edge < 0.7)  # not the rim of a neighbour
    for name, sel in job.judged("printed marks like the reference", inner, 4000):
        mo, mr = (marks_share(job.lab(side), sel) for side in "or")
        if mr >= 1.0:
            job.rep.add("printed marks like the reference", mo >= LIMITS["marks_ref"] * mr, f"{name}: marks {mo:.1f} % vs ref {mr:.1f} %")


@check(27, "color", "inside ages apart from the outside", needs=("basecolor", "ref basecolor", "ambient_occlusion_far"))
def inside_and_outside(job: Job) -> None:
    """Inside faces age apart from the outside, like the reference (rule 49, brass pot: the inside walls,
    floor and lid underside are 15-20 L* darker than the polished outside; VTD drew the same tarnish
    everywhere). ambient_occlusion_far (bake --ao-far) is 0 inside."""
    far = job.map("ambient_occlusion_far")
    for name, sel in job.part_sel.items():
        inside, outside = sel & job.covered & (far < 0.25), sel & job.covered & (far > 0.75)
        if inside.sum() < 2000 or outside.sum() < 2000:
            continue
        d_res, d_ref = (float(np.median(job.lightness(s)[outside]) - np.median(job.lightness(s)[inside])) for s in "or")
        job.rep.add("inside ages apart from the outside", abs(d_res - d_ref) <= LIMITS["inside_dL"],
                    f"{name}: outside minus inside {d_res:+.1f} L* vs ref {d_ref:+.1f} (max off {LIMITS['inside_dL']})")


# ---------------------------------------------------------------- gloss
@check(10, "gloss", "roughness level like the reference", needs=("roughness", "ref roughness"))
def roughness_level_and_spread(job: Job) -> None:
    """Roughness per part like the reference, level and spread: not blotchy where the original is even (fire
    alarm lever: 0.35 against an even 0.14, 15/12), and not even where the original varies (22/12: gloss is
    VTD's weakest channel; packing tape 0.00 against 0.08, the glazes a quarter of the original's)."""
    for name, sel in job.judged("roughness level like the reference", job.clean, 4000):
        qo, qr = (np.percentile(job.get(side, "roughness")[sel], [10, 50, 90]) for side in "or")
        job.rep.add("roughness level like the reference", abs(qo[1] - qr[1]) <= LIMITS["rough_median"], f"{name}: median {qo[1]:.2f} vs ref {qr[1]:.2f}")
        so, sr = qo[2] - qo[0], qr[2] - qr[0]
        low = LIMITS["rough_spread_low"] * sr if sr > LIMITS["rough_spread_min"] else 0.0
        job.rep.add("roughness spread like the reference", low <= so <= max(LIMITS["rough_spread"] * sr, sr + 0.08),
                    f"{name}: 10-90 % spread {so:.3f} vs ref {sr:.3f}" + (" (too even)" if so < low else ""))


@check(7, "gloss", "glass has roughness imperfections", needs=("roughness", "island_edge"))
def glass(job: Job) -> None:
    """Glass and glossy parts carry roughness-only imperfections, rougher at the edge (TV screen)."""
    edge, g, rg = job.map("island_edge"), job.get("o", "roughness"), job.get("r", "roughness")
    for name in (p["name"] for p in job.parts if p.get("class") == "glass"):
        if name not in job.part_sel:
            continue
        sel = job.part_sel[name] & job.covered
        if sel.sum() < 4000:
            job.rep.skip("glass has roughness imperfections", "under 4000 texels", f"{name} ({int(sel.sum())})")
            continue
        spread = lambda a: float(np.percentile(a[sel], 95) - np.percentile(a[sel], 5))  # noqa: E731
        if rg is None or spread(rg) > 0.04:  # a spotless original (the cart's gauge glass) wants none
            job.rep.add("glass has roughness imperfections", spread(g) > 0.04, f"{name}: roughness 5-95 % spread {spread(g):.3f}")
        rim, middle = sel & (edge > 0.6), sel & (edge < 0.1)
        if rim.sum() > 200 and middle.sum() > 200:
            want = rg is None or rg[rim].mean() > rg[middle].mean() + 0.01
            e, c = float(g[rim].mean()), float(g[middle].mean())
            job.rep.add("glass rougher at the edge (dust)", e > c + 0.01 or not want, f"{name}: edge {e:.3f} centre {c:.3f}")


@check(30, "gloss", "gloss follows exposure like the reference", needs=("roughness", "ref roughness", "ambient_occlusion"))
def gloss_follows_exposure(job: Job) -> None:
    """Rule 52, Poly Haven Ottoman_01: the leather is satin, 0.40, on the faces that are seen, sat on and
    wiped, and matte, 0.74, in the gaps between the tiers and under the overhangs, which nobody reaches;
    one roughness for all, the plastic stand-in's 0.40, was 0.34 off in the gaps. Per part, the median
    roughness of sheltered texels (baked AO under 0.5) minus that of open texels (AO over 0.85) within
    sheltered_gloss of the reference's, where the part has enough of both."""
    ao = job.map("ambient_occlusion")
    inner = job.covered & (box(job.covered.astype(np.float32), 3) > 0.999)
    for name, sel in job.part_sel.items():
        d_res, d_ref = (sheltered_gloss(job.get(s, "roughness"), ao, sel & inner) for s in "or")
        if d_res is not None and d_ref is not None:
            job.rep.add("gloss follows exposure like the reference", abs(d_res - d_ref) <= LIMITS["sheltered_gloss"],
                        f"{name}: sheltered minus open roughness {d_res:+.2f} vs ref {d_ref:+.2f} (max off {LIMITS['sheltered_gloss']})")


# ---------------------------------------------------------------- metal
@check(4, "metal", "metal parts stay metal", needs=("metallic",))
def metal_stays_metal(job: Job) -> None:
    """Cart hubcaps came out brown under dirt, 15/12. With a reference metallic map, check 14 decides
    instead: old steel sheet is oxidised, not metal (rack, 15/12)."""
    if job.get("r", "metallic") is not None:
        return
    for p in job.parts:
        sel = job.part_sel.get(p["name"])
        if (p.get("class") == "metal" or p.get("material", "").startswith(METALS)) and sel is not None and (sel & job.covered).sum() > 500:
            v = float(job.get("o", "metallic")[sel & job.covered].mean())
            job.rep.add("metal parts stay metal", v >= LIMITS["metal_min"], f"{p['name']}: metallic {v:.2f}")


@check(14, "metal", "metallic like the reference", needs=("metallic", "ref metallic"))
def metallic_like_reference(job: Job) -> None:
    """Metallic per part like the reference (rack, 15/12): the photo-only version made the oxidised steel
    shelves fully metallic (they read white and blue in the render, the original is 0.05-0.15) and left
    out the bare steel along the frame's edges and bolts (16 % of the painted frame is metal in the
    original). Median, and the share of metal texels."""
    mo, mr = job.get("o", "metallic"), job.get("r", "metallic")
    for name, sel in job.judged("metallic like the reference", job.covered, 4000):
        a, b = float(np.median(mo[sel])), float(np.median(mr[sel]))
        job.rep.add("metallic like the reference", abs(a - b) <= LIMITS["metal_median"], f"{name}: median {a:.2f} vs ref {b:.2f}")
        a, b = float((mo[sel] > 0.5).mean()), float((mr[sel] > 0.5).mean())
        job.rep.add("bare metal share like the reference", abs(a - b) <= max(LIMITS["metal_share"], 0.5 * b),
                    f"{name}: {a * 100:.0f} % metal texels vs ref {b * 100:.0f} %")
    # Bright metal stays bright (gaming console, 19/12): one swatch for every metallic texel averaged the
    # polished chrome logo (#eeeeed) with the dark metal around the ports, and the logo rendered as dull
    # grey. The light end of each metal part (90th percentile L*) must match the reference's. Small
    # inlays count: from 2000 texels.
    if job.get("o", "basecolor") is None or job.get("r", "basecolor") is None:
        return
    for name, sel in job.part_sel.items():
        sel = sel & job.covered & (mr > 0.5)
        if sel.sum() < 2000:
            continue
        a, b = (float(np.percentile(job.lightness(s)[sel], 90)) for s in "or")
        job.rep.add("bright metal like the reference", abs(a - b) <= LIMITS["metal_light"],
                    f"{name}: light end L* {a:.0f} vs ref {b:.0f} (90th percentile of its metal texels)")


# ---------------------------------------------------------------- relief
@check(2, "relief", "films have no relief")
def films_have_no_relief(job: Job) -> None:
    """Scratches, wear, dirt, dust, stains and fade carry no relief (feedback 14/12 morning): in the recipe's
    microsurface table, in the scratches the library materials draw themselves (22/12: steel_bare, aluminum,
    copper and plastic cut theirs into the height, which no check read) and, under the films' own masks, in
    the normal map."""
    table = job.recipe.get("microsurface", {}).get("effects", {})
    library = json.loads((Path(__file__).resolve().parent.parent / "library/microsurface.json").read_text(encoding="utf-8"))["effects"]
    raised = {e: v for e in FILM_EFFECTS if (v := table.get(e, library.get(e, {}).get("relief", 0))) != 0}
    job.rep.add("films have no relief (recipe)", not raised, ", ".join(f"{e} relief {v}" for e, v in raised.items()) or "relief 0 for every film effect")
    cut = scratched_materials(job.layers)
    job.rep.add("films have no relief (materials)", not cut, "; ".join(cut) or "no material of the recipe cuts its scratches into the height")
    if missing := job.lacks(("masks", "normal")):
        job.rep.skip("films have no relief (maps)", missing)
        return
    t, flat = job.tilt("o"), job.clean
    if (curv := job.map("curvature")) is not None:
        # Edge wear and bare folds sit on the bevels, which tilt by geometry: compare on flat texels.
        flat = job.clean & (box((np.abs(curv - 0.5) >= 0.06).astype(np.float32), 6) < 0.01)

    def own_relief(layer):
        # A layer that carries its own relief on purpose (caked mud: a fill height off 0.5 or a detail
        # with height) is not a film; its texels say nothing about a film over them.
        fill, details = layer.get("fill") or {}, layer.get("detail") or []
        details = details if isinstance(details, list) else [details]
        return (isinstance(fill, dict) and abs(float(fill.get("height", 0.5)) - 0.5) > 1e-3) or \
            any(float(d.get("height", 0)) > 0 or d.get("depth_mm") for d in details if isinstance(d, dict))
    cover = None
    for layer in job.layers:
        if layer.get("effect") != "base" and own_relief(layer) and (m := job.mask(layer["name"])) is not None:
            cover = m if cover is None else np.maximum(cover, m)
    for layer in job.layers:
        # A height-blended film sits in the low parts of the relief on purpose (grime in the wood pores):
        # its texels are the relief's, the layer adds none.
        if layer.get("effect") not in FILM_EFFECTS or "decal" in layer or layer.get("height_blend") or (m := job.mask(layer["name"])) is None:
            continue
        free = flat if own_relief(layer) or cover is None else flat & (box(cover, 8) < 0.01)
        inside, near = (m > 0.5) & free, (m < 0.05) & (box(m, 8) > 0.05) & free
        if near.sum() < 500 or inside.sum() < 500:
            job.rep.skip("films have no relief (maps)", "under 500 flat texels in or around the film", layer["name"])
            continue
        ti, tn = float(np.median(t[inside])) * 100, float(np.median(t[near])) * 100
        most, orig = tn * LIMITS["film_relief"] + LIMITS["film_floor"], ""
        if job.get("r", "normal") is not None:
            # Where the original is rougher in that place too, it is the surface (oxide in a sheltered corner), not the film.
            ri, rn = (float(np.median(job.tilt("r")[where])) * 100 for where in (inside, near))
            most, orig = max(most, tn * min(ri / max(rn, 1e-6), 2.0)), f", ref {ri:.2f} and {rn:.2f}"
        job.rep.add("films have no relief (maps)", ti <= most, f"{layer['name']}: tilt inside {ti:.2f}, around {tn:.2f} (x100){orig}")


@check(3, "relief", "relief is crisp, not blobs", needs=("normal",))
def relief_is_crisp(job: Job) -> None:
    """Relief at 1 texel, not at 2-8 (15/12)."""
    scanned = {p["name"] for p in job.parts if "textures" in p}
    for name, sel in job.judged("relief is crisp, not blobs", job.clean, 2000):
        nb = job.bands("o", "normal", sel)
        mid = nb[1] + nb[2]
        if job.get("r", "normal") is not None:
            rb = job.bands("r", "normal", sel)
            job.rep.add("relief is crisp, not blobs", mid <= max(LIMITS["blob_ref"] * (rb[1] + rb[2]), 0.5),
                        f"{name}: normal 2-8 texels {mid:.2f} vs ref {rb[1] + rb[2]:.2f} (1-texel {nb[0]:.2f} / {rb[0]:.2f})")
        elif name in scanned:
            job.rep.skip("relief is crisp, not blobs", "a scanned base carries the scan's own relief", name)
        elif nb[0] > LIMITS["blob_min"]:
            job.rep.add("relief is crisp, not blobs", mid <= LIMITS["blob_ratio"] * nb[0] * 2, f"{name}: normal 1-texel {nb[0]:.2f}, 2-8 {mid:.2f}")


@check(32, "relief", "fine relief like the reference", needs=("normal", "ref normal"))
def fine_relief(job: Job) -> None:
    """The relief at 1-2 texels, which makes leather leather up close: neither missing (the photo-only
    ottoman had a fifth of the original's, 22/12) nor drawn where the original is smooth (scratches in the
    normal map, a grain on moulded plastic). The mean slope change inside 2x2 texels, per part."""
    fine = {}
    for side in "or":
        _, _, fine[side], ok = next(vtd_look.octaves(job.values(side, "normal"), job.covered.astype(np.float32), 1))
    for name, sel in job.judged("fine relief like the reference", job.clean & ok, 4000):
        mine, orig = (float(fine[side][sel].mean()) for side in "or")
        (low, high), (least, most) = LIMITS["relief_ref"], LIMITS["relief_min"]
        job.rep.add("fine relief like the reference", (mine >= low * orig or orig < least) and mine <= max(high * orig, most),
                    f"{name}: slope at 1-2 texels {mine:.3f} vs ref {orig:.3f} ({mine / max(orig, 1e-4):.1f}x, {low}-{high}x)")


@check(35, "relief", "no scratches in the normal map", needs=("normal", "ref normal"))
def scratches_in_the_relief(job: Job) -> None:
    """The first feedback of all (14/12): scratches belong in color and roughness, not in the normal map. The
    amount of relief does not show them on leather, board or worn paint, whose own grain is as strong. But a
    scratch is a straight line: along it the slope adds up where grain cancels out. Pits and dents the
    reference does not have show here too."""
    curve = job.map("curvature_mesh")
    curve = job.map("curvature") if curve is None else curve
    flat = job.clean & (box(job.covered.astype(np.float32), 8) > 0.999)
    if curve is not None:
        flat &= box((np.abs(curve - 0.5) >= 0.06).astype(np.float32), 6) < 0.01  # bevels are lines of the shape
    mine, orig = (lines(normal_xy(job.get(side, "normal"))) for side in "or")
    least, times = LIMITS["scratch_slope"]
    woven = {p["name"] for p in job.parts if p.get("material") in ("wicker", "cane_bound")}
    cracked = {p["name"] for p in job.parts if p.get("material") == "tree_bark" and (p.get("params") or {}).get("relief", 1.0)}
    broken = {p["name"] for p in job.parts if p.get("material") == "rock" and (p.get("params") or {}).get("relief", 1.0)}
    molded = {p["name"] for p in job.parts if (p.get("params") or {}).get("pattern", "none") not in ("none", None, [])
              and (p.get("params") or {}).get("depth_mm", 1.0)}
    for name, sel in job.judged("no scratches in the normal map", flat, 20000):
        if name in woven:  # its strips are straight edges, and in a photo's version they lie elsewhere
            job.rep.skip("no scratches in the normal map", "woven strips are straight edges themselves (check 47 judges them)", name)
            continue
        if name in cracked:
            job.rep.skip("no scratches in the normal map", "the cracks of bark are lines themselves (check 49 judges them)", name)
            continue
        if name in broken:
            job.rep.skip("no scratches in the normal map", "the edges and cracks of broken rock are lines themselves (check 50 judges them)", name)
            continue
        if name in molded:
            job.rep.skip("no scratches in the normal map", "the grooves of its mold are lines themselves (check 48 judges them)", name)
            continue
        limit = max(least, times * max(float(np.median(x[sel])) for x in (mine, orig)))
        new = float((sel & (mine > limit) & ~near_mask(orig > 0.6 * limit, 3)).sum() / sel.sum())
        a, b = (float((x[sel] > limit).mean()) for x in (mine, orig))
        job.rep.add("no scratches in the normal map", new <= LIMITS["scratch_share"] or a <= LIMITS["scratch_ref"] * b + 0.005,
                    f"{name}: {new:.1%} of it on grooves and ridges the reference does not have (max {LIMITS['scratch_share']:.0%}); all of them {a:.1%} vs ref {b:.1%}")


@check(38, "relief", "cloth shows its threads", needs=("normal",))
def cloth_is_woven(job: Job) -> None:
    """Rule 60: a cloth is told from plastic, paper and leather by its threads: straight,
    evenly spaced, one next to the other. Cloth made as plastic had grain as strong as the original's and no thread in it. Per
    part of the class fabric, on whole squares of 64 texels: how much of the fine relief repeats at one distance."""
    names = {p["name"] for p in job.parts if vtd_brief.part_class(p) == "fabric"}
    for name, sel in job.judged("cloth shows its threads", job.covered, 4000):
        if name not in names:
            continue
        mine = thread_share(job.get("o", "normal"), sel)
        orig = thread_share(job.get("r", "normal"), sel) if job.get("r", "normal") is not None else None
        if mine is None:
            job.rep.skip("cloth shows its threads", "no whole square of 64 texels on it", name)
            continue
        least = LIMITS["threads"] if orig is None else min(LIMITS["threads"], LIMITS["threads_ref"] * orig)
        job.rep.add("cloth shows its threads", mine >= least, f"{name}: {mine:.0%} of its fine relief lies on regular threads"
                    + (f" vs ref {orig:.0%}" if orig is not None else "") + f" (min {least:.0%})")


@check(39, "color", "clay is stained, not covered", needs=("basecolor", "roughness"))
def clay_is_stained(job: Job) -> None:
    """Rule 61: what water and soil leave in unglazed clay takes its red and its gloss
    together, and hardly touches its lightness. Clay under painted-on dirt had its gloss go its own way. Per part of the class
    clay, on means of 16 texels at 2048: how closely the roughness follows the redness (a*), either way."""
    names = {p["name"] for p in job.parts if vtd_brief.part_class(p) == "clay"}
    for name, sel in job.judged("clay is stained, not covered", job.covered, 20000):
        if name not in names:
            continue
        mine = stain_link(job.lab("o"), job.get("o", "roughness"), sel)
        orig = stain_link(job.lab("r"), job.get("r", "roughness"), sel) if job.get("r", "basecolor") is not None and job.get("r", "roughness") is not None else None
        if mine is None:
            job.rep.skip("clay is stained, not covered", "one even red, no stain on it", name)
            continue
        least = LIMITS["clay_stain"] if orig is None else min(LIMITS["clay_stain"], 0.7 * orig)
        job.rep.add("clay is stained, not covered", mine >= least, f"{name}: gloss follows the red of the clay by {mine:.2f}"
                    + (f" vs ref {orig:.2f}" if orig is not None else "") + f" (min {least:.2f})")


@check(40, "color", "wood is stained where it is touched", needs=("basecolor", "roughness", "ambient_occlusion"))
def wood_is_stained(job: Job) -> None:
    """Rule 62: where a hoop, a nail or the next board lies on old bare wood, water stays
    and blackens it. The wood itself is darker and duller there and keeps its hue; dirt painted over it is grey. Per part of
    the material wood_aged, and any wood whose original shows it: near-hidden texels (AO under 0.65) against open ones."""
    words, ao = "wood is stained where it is touched", job.map("ambient_occlusion")
    aged = {p["name"] for p in job.parts if p.get("material") == "wood_aged"}
    names = {p["name"] for p in job.parts if vtd_brief.part_class(p) == "wood"}
    if job.recipe.get("wear") == "none" or not any(x.get("name", "").startswith("contact") for x in job.layers):
        aged = set()  # new boards: nothing has touched them for long
    for name, sel in job.judged(words, job.covered, 20000):
        if name not in names:
            continue
        have = job.get("r", "basecolor") is not None and job.get("r", "roughness") is not None
        mine = contact_stain(job.lab("o"), job.get("o", "roughness"), ao, sel)
        orig = contact_stain(job.lab("r"), job.get("r", "roughness"), ao, sel) if have else None
        if mine is None:
            job.rep.skip(words, "nothing lies on it", name)
            continue
        least = LIMITS["contact"]
        if orig is not None:
            if not all(o >= v for o, v in zip(orig, least)):
                job.rep.skip(words, "the original is not stained there", name)
                continue
            least = tuple(min(v, 0.5 * o) for v, o in zip(least[:2], orig)) + (least[2],)
        elif name not in aged:
            continue
        job.rep.add(words, all(m >= v for m, v in zip(mine, least)), f"{name}: {mine[0]:.1f} L* darker, {mine[1]:+.2f} rougher, {mine[2]:.2f} as colored"
                    + (f" vs ref {orig[0]:.1f}, {orig[1]:+.2f}, {orig[2]:.2f}" if orig is not None else "")
                    + f" (min {least[0]:.1f}, {least[1]:.2f}, {least[2]:.2f})")


@check(41, "color", "polished stone drinks its stains", needs=("basecolor", "roughness", "ambient_occlusion"))
def stone_drinks_stains(job: Job) -> None:
    """Rule 63: in the sheltered places of old marble a warm brown has soaked in. The stone is
    a little darker there, clearly warmer and duller; grey dirt painted over it is only darker. Per part of the material marble,
    and any stone whose original shows it: sheltered texels (AO under 0.65) against open ones."""
    words, ao = "polished stone drinks its stains", job.map("ambient_occlusion")
    aged = {p["name"] for p in job.parts if p.get("material") == "marble"}
    names = {p["name"] for p in job.parts if vtd_brief.part_class(p) == "stone"}
    if job.recipe.get("wear") == "none" or not any(x.get("name", "").startswith("soaked") for x in job.layers):
        aged = set()  # new stone, or one that is kept clean
    for name, sel in job.judged(words, job.covered, 20000):
        if name not in names:
            continue
        have = job.get("r", "basecolor") is not None and job.get("r", "roughness") is not None
        mine = contact_stain(job.lab("o"), job.get("o", "roughness"), ao, sel)
        orig = contact_stain(job.lab("r"), job.get("r", "roughness"), ao, sel) if have else None
        if mine is None:
            job.rep.skip(words, "no sheltered place on it", name)
            continue
        if float(np.median(job.lab("o")[..., 0][sel])) < 40:
            job.rep.skip(words, "a dark stone hides its stains", name)
            continue
        least = LIMITS["drunk"]
        if orig is not None:
            if not all(o >= v for o, v in zip(orig, least)):
                job.rep.skip(words, "the original is not stained there", name)
                continue
        elif name not in aged:
            continue
        job.rep.add(words, all(m >= v for m, v in zip(mine, least)), f"{name}: {mine[0]:.1f} L* darker, {mine[1]:+.2f} rougher, {mine[2]:.2f} as colored"
                    + (f" vs ref {orig[0]:.1f}, {orig[1]:+.2f}, {orig[2]:.2f}" if orig is not None else "")
                    + f" (min {least[0]:.1f}, {least[1]:.2f}, {least[2]:.2f})")


def rust_film(lab, rough, normal, metal, sel) -> tuple | None:
    """(correlation of roughness with the chroma of the rust, its fine relief over that of the bare steel or None)."""
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    rust = sel & (lab[..., 1] > 9) & (lab[..., 0] > 30) & (metal < 0.12)
    steel = sel & (chroma < 8)
    if rust.sum() < 5000 or rough[rust].std() < 1e-4:
        return None
    xy = normal[..., :2]
    step = sum(np.abs(np.diff(xy, axis=a, prepend=xy.take([0], a))).sum(-1) for a in (0, 1))
    ratio = float(step[rust].mean() / max(float(step[steel].mean()), 0.004)) if steel.sum() >= 5000 else None
    return float(np.corrcoef(chroma[rust], rough[rust])[0, 1]), ratio


@check(42, "gloss", "rust on bare sheet is a film with rims", needs=("basecolor", "roughness", "metallic", "normal"))
def rust_is_a_film(job: Job) -> None:
    """Rule 64: on bare sheet rust grows in spots with a rough orange rim and a smoother brown heart, so
    its gloss follows its color, and it has no more relief than the steel. Clouds of one brown with bumps have neither. Per part
    of the material steel_rusting, and any bare steel whose original shows it."""
    words = "rust on bare sheet is a film with rims"
    rusting = {p["name"] for p in job.parts if p.get("material") == "steel_rusting"}
    names = {p["name"] for p in job.parts if p.get("material") in ("steel_rusting", "steel_bare", "iron_rusted")}
    follow, share, bumps = LIMITS["rust_film"]
    for name, sel in job.judged(words, job.covered, 20000):
        if name not in names:
            continue
        of = lambda who: rust_film(job.lab(who), job.get(who, "roughness"), job.get(who, "normal"), job.get(who, "metallic"), sel)  # noqa: E731
        orig = of("r") if all(job.get("r", k) is not None for k in ("basecolor", "roughness", "metallic", "normal")) else None
        if orig is None and name not in rusting:
            continue
        mine = of("o")
        if mine is None:
            job.rep.skip(words, "hardly any rust on it", name)
            continue
        if orig is not None and (orig[0] < follow or (orig[1] or 0.0) > bumps):
            job.rep.skip(words, "the original's rust is scale, not a film", name)
            continue
        need = min(follow, share * orig[0]) if orig is not None else follow
        job.rep.add(words, mine[0] >= need and (mine[1] is None or mine[1] <= bumps), f"{name}: gloss follows color {mine[0]:.2f}"
                    + (f" (ref {orig[0]:.2f})" if orig is not None else "") + f" (min {need:.2f})"
                    + (f", relief {mine[1]:.1f}x the steel's (max {bumps:.0f})" if mine[1] is not None else ""))


@check(43, "dirt", "borders pass over as in the original", needs=("basecolor", "ref basecolor"))
def borders_pass_over(job: Job) -> None:
    """Rule 65: where two surfaces meet, each side changes before it gets there: it fades towards the other one, and rust turns
    lighter and yellower in a line of its own. A build that goes from the plain color of one straight to that of the other
    looks cut out, however ragged the outline is. Per part and side, what the original does at 2-4 texels of a 2048 map
    from the border (tools/vtd_border.py) must be there in part. A border that is a cut in the original is not judged."""
    import vtd_border
    metal = {p["name"] for p in job.parts if p.get("class") == "metal"}  # a line is rust's; between glazes it is a third tone
    words, (line, share, fade, part) = "borders pass over as in the original", LIMITS["border"]
    middle = lambda rows: np.nanmean(rows[vtd_border.NEAR], axis=0)  # noqa: E731
    for name, sel in job.judged(words, job.covered, 20000):
        orig = vtd_border.borders(job.lab("r"), sel, job.covered)
        wanted = {side: (middle(f), middle(l)) for side, (f, l, _) in orig.items() if np.isfinite(l[vtd_border.NEAR]).all()}
        wanted = {side: (f, l) for side, (f, l) in wanted.items() if f >= fade or (name in metal and np.linalg.norm(l) >= line)}
        if not wanted:
            job.rep.skip(words, "one tone, or a border that is a cut in the original too", name)
            continue
        mine = vtd_border.borders(job.lab("o"), sel, job.covered)
        lost, said = [], []
        for side, (f, l) in wanted.items():
            if side not in mine or not np.isfinite(mine[side][1][vtd_border.NEAR]).all():
                continue
            own_f, own_l, size = middle(mine[side][0]), middle(mine[side][1]), float(np.linalg.norm(l))
            if f >= fade:
                said.append(f"{side} side fades {own_f:.2f} (ref {f:.2f})")
                lost += [side] * int(own_f < part * f)
            if name in metal and size >= line:
                along = float(own_l @ l) / size
                said.append(f"{side} side has a line of {along:.1f} (ref {size:.1f})")
                lost += [side] * int(along < share * size)
        if said:
            job.rep.add(words, not lost, f"{name}: " + ", ".join(said))
        else:
            job.rep.skip(words, "the marks of the build are too thin to have an inside", name)


@check(44, "dirt", "clouds thin out into specks as in the original", needs=("basecolor", "ref basecolor"))
def clouds_thin_out(job: Job) -> None:
    """Rule 66: oxide on zinc and the grime that settles at its foot have no outline. They thin out over centimeters, and what
    thins out is the number of specks: a torn mask there reads as a sticker, a blurred one as an airbrush. Per part, the share
    of the marks that lies between both tones and the contrast of the specks in it (vtd_border.haze), where the original has both."""
    import vtd_border
    words, (least_wide, least_specks, part) = "clouds thin out into specks as in the original", LIMITS["haze"]
    names = {p["name"] for p in job.parts if vtd_brief.part_class(p) in ("metal", "paint")}
    for name, sel in job.judged(words, job.covered, 20000):
        if name not in names:
            continue
        orig = vtd_border.haze(job.lab("r"), sel, job.covered)
        if orig is None or orig[0] < least_wide or orig[1] < least_specks:
            job.rep.skip(words, "the original's marks have an outline, or one tone", name)
            continue
        mine = vtd_border.haze(job.lab("o"), sel, job.covered)
        if mine is None:
            job.rep.skip(words, "one tone in the build", name)
            continue
        job.rep.add(words, all(m >= part * o for m, o in zip(mine, orig)),
                    f"{name}: {mine[0]:.2f} of the marks between the two tones (ref {orig[0]:.2f}), specks of {mine[1]:.2f} (ref {orig[1]:.2f})")


def weathering(lab: np.ndarray, sky: np.ndarray, sel: np.ndarray, reach: int = 24) -> tuple:
    """(L* between the sixth of a part that sees most sky and the sixth that sees least, how far its hue drifts over areas
    wider than `reach` texels: the spread of a* and b*)."""
    low, high = np.quantile(sky[sel], (1 / 6, 5 / 6))
    tone = lab[..., 0]
    weight = np.maximum(box(sel.astype(np.float32), reach), 1e-3)
    hue = [float((box(lab[..., k] * sel, reach) / weight)[sel].std()) for k in (1, 2)]
    return float(tone[sel & (sky >= high)].mean() - tone[sel & (sky <= low)].mean()), float(np.hypot(*hue))


@check(45, "color", "old stone is washed above and grown over", needs=("basecolor", "ref basecolor"))
def stone_is_weathered(job: Job) -> None:
    """Rule 67: rain washes old stone pale where it sees the sky and leaves it dark below, and algae turn whole sides of it
    green without making them much darker. A grey stone with dirt in its folds has neither. Per part of the class stone, where
    the original shows both: how much paler the top is than the underside, and how far its hue drifts from side to side."""
    words, (least_tone, least_hue, part) = "old stone is washed above and grown over", LIMITS["weathering"]
    sky = job.map("sky")
    sky = job.map("world_space_normals", 1) if sky is None else sky
    names = {p["name"] for p in job.parts if vtd_brief.part_class(p) == "stone"}
    for name, sel in job.judged(words, job.covered, 20000):
        if name not in names or sky is None:
            continue
        orig = weathering(job.lab("r"), sky, sel, job.px(24))
        if orig[0] < least_tone or orig[1] < least_hue:
            job.rep.skip(words, "the original did not stand outdoors", name)
            continue
        mine = weathering(job.lab("o"), sky, sel, job.px(24))
        job.rep.add(words, all(m >= part * o for m, o in zip(mine, orig)),
                    f"{name}: {mine[0]:.0f} L* paler above (ref {orig[0]:.0f}), hue drifts by {mine[1]:.1f} (ref {orig[1]:.1f})")


def patina(metal: np.ndarray, rough: np.ndarray, tilt: np.ndarray, sel: np.ndarray, reach: int = 4) -> tuple:
    """(share of a part whose metal is covered, share that lies bare, how much duller the covered part is, how many times rougher
    its fine relief is). The last two are None without 1000 texels of each."""
    near = box(metal * sel, reach) / np.maximum(box(sel.astype(np.float32), reach), 1e-3)
    film, bare = sel & (near < 0.45), sel & (near > 0.85)
    share = [float(m.sum() / max(sel.sum(), 1)) for m in (film, bare)]
    if min(film.sum(), bare.sum()) < 1000:
        return (*share, None, None)
    return (*share, float(rough[film].mean() - rough[bare].mean()), float(np.median(tilt[film]) / max(np.median(tilt[bare]), 1e-4)))


@check(46, "metal", "patina changes gloss and relief too", needs=("metallic", "ref metallic", "roughness", "ref roughness", "normal", "ref normal"))
def patina_is_a_skin(job: Job) -> None:
    """Rule 68: the patina of old bronze is a skin over the metal. Where the metal is gone the surface is dull and finely pitted,
    where hands or weather keep it bare it is a smooth mirror. A green tint on one gloss reads as paint. Per part of the class
    metal, where the original has both: how much duller and how many times rougher its covered places are than its bare ones."""
    words, (least, least_gap, least_pits, part) = "patina changes gloss and relief too", LIMITS["patina"]
    names = {p["name"] for p in job.parts if vtd_brief.part_class(p) == "metal"}
    for name, sel in job.judged(words, job.covered, 20000):
        if name not in names:
            continue
        orig = patina(job.get("r", "metallic"), job.get("r", "roughness"), job.tilt("r"), sel, job.px(4))
        if min(orig[:2]) < least or orig[2] is None or orig[2] < least_gap or orig[3] < least_pits:
            job.rep.skip(words, "the original has no patina beside bare metal", name)
            continue
        mine = patina(job.get("o", "metallic"), job.get("o", "roughness"), job.tilt("o"), sel, job.px(4))
        if min(mine[:2]) < part * least or mine[2] is None:
            job.rep.add(words, False, f"{name}: covered {mine[0] * 100:.0f} %, bare {mine[1] * 100:.0f} % (ref {orig[0] * 100:.0f} and {orig[1] * 100:.0f} %)")
            continue
        job.rep.add(words, all(m >= part * o for m, o in zip(mine[2:], orig[2:])),
                    f"{name}: under it {mine[2]:.2f} duller (ref {orig[2]:.2f}), {mine[3]:.1f}x the fine relief (ref {orig[3]:.1f}x)")


def piecewise(light: np.ndarray, normal: np.ndarray, sel: np.ndarray, unit: int) -> tuple | None:
    """(how sharp the sharpest twelfth of a part's grooves is, how much more the color steps across them than elsewhere).
    `unit` is one texel of a 1024 map."""
    turn = vtd_morph.gaussian_filter(vtd_pieces.bend(normal, float(unit)), 0.8 * unit) * unit
    tone, far = vtd_morph.gaussian_filter(light.astype(np.float32), 1.5 * unit), 5 * unit
    inner = vtd_morph.binary_erosion(sel, far)
    if inner.sum() < 5000:
        return None
    slant = int(round(0.71 * far))
    step = np.maximum.reduce([np.abs(np.roll(tone, way, (0, 1)) - np.roll(tone, (-way[0], -way[1]), (0, 1)))
                              for way in ((far, 0), (0, far), (slant, slant), (slant, -slant))])
    limit, calm = np.percentile(turn[inner], (92, 70))
    return float(limit), float(step[inner & (turn >= limit)].mean() / max(float(step[inner & (turn < calm)].mean()), 0.3))


@check(47, "color", "every piece has its own tone", needs=("basecolor", "ref basecolor", "normal", "ref normal"))
def tone_steps_at_grooves(job: Job) -> None:
    """Rule 69: what is made of pieces (a weave, bricks, tiles, planks) changes tone from piece to piece, so its color steps where
    its relief has a groove. A wood or stone texture drawn over the pieces changes anywhere else, and a flat one has no grooves.
    Per part where the original is cut up by sharp grooves and its color steps there: the same share of it in the build. Cloth is
    left out: its threads are finer than a tone, and webbing has grooves as sharp as a basket's."""
    words, (sharp, steps, part) = "every piece has its own tone", LIMITS["pieces"]
    unit = job.px(2)
    for name, sel in job.judged(words, job.covered, 20000):
        if job.kind(name) == "fabric":
            job.rep.skip(words, "cloth: its threads are finer than a tone", name)
            continue
        orig = piecewise(job.lightness("r"), job.get("r", "normal") * 2.0 - 1.0, sel, unit)
        if orig is None or orig[0] < sharp or orig[1] < 1.0 + steps:
            job.rep.skip(words, "the original is not made of pieces of their own tone", name)
            continue
        mine = piecewise(job.lightness("o"), job.get("o", "normal") * 2.0 - 1.0, sel, unit)
        job.rep.add(words, mine[0] >= part * orig[0] and mine[1] - 1.0 >= part * (orig[1] - 1.0),
                    f"{name}: the color steps {mine[1]:.2f}x as much across a groove as elsewhere (ref {orig[1]:.2f}x), grooves {mine[0]:.3f} sharp (ref {orig[0]:.3f})")


@check(48, "detail", "what a mold repeats is drawn", needs=("ref basecolor", "position", "world_space_normals"))
def mold_repeats(job: Job) -> None:
    """Rule 70: grooves and ribs that a mold repeats round the axis (a tread, a roller, a knurled knob) are counted by the eye, and
    their floors are dark and dull. A mesh leaves them out, so a build without a pattern was a smooth black ring; with the original's
    normal alone the grooves had the color and the gloss of the top. On the whole object: where the original's color or gloss comes
    back a whole number of times round the axis, so does the build's. No other object of the training repeats over 0.1."""
    words, (least, part) = "what a mold repeats is drawn", LIMITS["mold"]
    info = job.maps / "mesh_info.json"
    if not info.is_file():
        job.rep.skip(words, "no mesh_info.json in the baked maps")
        return
    extent = np.asarray(json.loads(info.read_text(encoding="utf-8"))["bbox_size_m"], np.float64)
    step = np.s_[::job.px(2), ::job.px(2)]
    on = job.covered[step]
    where = vtd_molded.unroll(job.map("position", None)[step][on][:, :3] * extent, job.map("world_space_normals", None)[step][on][:, :3] * 2.0 - 1.0,
                              *vtd_molded.frame(extent))
    for channel, word in (("basecolor", "color"), ("roughness", "gloss")):
        if job.get("r", channel) is None or job.get("o", channel) is None:
            continue
        mine, orig = (vtd_molded.repeats((job.lightness(side) if channel == "basecolor" else job.get(side, channel))[step][on], where) for side in "or")
        if orig[0] < least:
            job.rep.skip(words, f"the original's {word} does not repeat round the axis ({orig[0]:.2f}, from {least:.2f} it does)")
            continue
        need = min(least, part * orig[0])
        job.rep.add(words, mine[0] >= need, f"{word}: {mine[0]:.0%} of its fine change comes back {mine[1]} times round the axis vs ref {orig[0]:.0%}, "
                    f"{orig[1]} times (min {need:.0%})")


@check(49, "detail", "marks follow the limb", needs=("basecolor", "ref basecolor", "position", "world_space_normals"))
def marks_follow_the_limb(job: Job) -> None:
    """Rule 71: the cracks of bark, the fibers of the wood under it and the streaks of rain run along a trunk or a branch and bend with it.
    Noise in the axes of the world runs across it wherever it bends, and grain that has no direction reads as stone. For every part of
    wood on a long thin object: how much of the color detail's change goes across the limb, along being what the marks do."""
    words, (least, part, slim) = "marks follow the limb", LIMITS["limb"]
    woods = [(name, sel) for name, sel in job.judged(words, job.covered, 20000)
             if any(p["name"] == name and vtd_brief.part_class(p) == "wood" for p in job.parts)]
    info = job.maps / "mesh_info.json"
    if not woods or not info.is_file():
        return
    pos = job.map("position", None)[..., :3] * np.asarray(json.loads(info.read_text(encoding="utf-8"))["bbox_size_m"], np.float32)
    normals = job.map("world_space_normals", None)[..., :3] * 2.0 - 1.0
    inner = job.covered & (box(job.covered.astype(np.float32), 4) > 0.999)
    for name, sel in woods:
        some = np.flatnonzero(sel.ravel())
        places, facing = pos.reshape(-1, 3)[some], normals.reshape(-1, 3)[some]
        half = vtd_limb.thickness(places, facing, np.ones(len(some)))
        long = float(np.linalg.norm(np.ptp(places, axis=0)))
        if not 0.0 < half * 2.0 * slim < long:
            job.rep.skip(words, f"not a limb: {long / max(2.0 * half, 1e-6):.1f} times as long as thick (from {slim:.0f})", name)
            continue
        way = np.zeros(pos.shape, np.float32)
        way.reshape(-1, 3)[some] = vtd_limb.straighten(places, facing)["way"]
        mine, orig = (streak_direction(job.lightness(side), pos, sel & inner, way=way) for side in "or")
        if mine is None or orig is None or 1.0 - orig < least:
            job.rep.skip(words, "the original's detail has no direction along the limb"
                         + ("" if orig is None else f" ({1.0 - orig:.0%} of it across, from {least:.0%} it has)"), name)
            continue
        need = 0.5 + part * (0.5 - orig)
        job.rep.add(words, 1.0 - mine >= need, f"{name}: {1.0 - mine:.0%} of the color detail's change goes across the limb vs ref {1.0 - orig:.0%} "
                    f"(50% = no direction, min {need:.0%})")


@check(50, "relief", "stone breaks in flats and edges", needs=("normal", "ref normal"))
def stone_is_broken(job: Job) -> None:
    """Rule 72: rock breaks along planes, so its relief is flats that meet in edges, and nearly all of its bending sits in those edges.
    Noise bends everywhere alike, however strong it is, and reads as clay, sponge or concrete. Per part of the class stone whose
    original is broken: how much of all bending the sharpest tenth of the texels holds."""
    words, (even, part, rough) = "stone breaks in flats and edges", LIMITS["broken"]
    stones = {p["name"] for p in job.parts if vtd_brief.part_class(p) == "stone"}
    inner = job.covered & (box(job.covered.astype(np.float32), 6) > 0.999)
    for name, sel in job.judged(words, inner, 20000):
        if name not in stones:
            continue
        mine, orig = (vtd_look.bending(job.get(side, "normal"), sel) for side in "or")
        if orig[1] < rough or orig[0] <= even:
            job.rep.skip(words, f"the original is not broken: it bends by {orig[1]:.3f} a texel (from {rough})", name)
            continue
        need = even + part * (orig[0] - even)
        job.rep.add(words, mine[0] >= need, f"{name}: the sharpest tenth holds {mine[0]:.0%} of all bending vs ref {orig[0]:.0%} (even noise {even:.0%}, min {need:.0%})")


@check(51, "relief", "the cloth under a coat shows through", needs=("normal", "ref normal"))
def cloth_shows_through(job: Job) -> None:
    """Rule 73: rubber, paint or plastic that coats a cloth is thinner than its threads, so their grid still shows and catches the light
    and the dirt. Made as plain rubber the coat looked molded. Per part of the class rubber or plastic whose original has a regular
    grid in its relief; under a glaze or a coat of enamel there is no cloth."""
    words, (seen, part) = "the cloth under a coat shows through", LIMITS["print"]
    coats = {p["name"] for p in job.parts if vtd_brief.part_class(p) in ("rubber", "plastic")}
    for name, sel in job.judged(words, job.covered, 20000):
        if name not in coats:
            continue
        orig = cloth_print(job.get("r", "normal"), sel)
        if orig is None or orig < seen:
            job.rep.skip(words, "the original has no grid in its relief" if orig is not None else "no whole square of 64 texels on it", name)
            continue
        mine = cloth_print(job.get("o", "normal"), sel) or 0.0
        job.rep.add(words, mine >= part * orig, f"{name}: {mine:.0%} of its fine relief lies on a grid vs ref {orig:.0%} (min {part * orig:.0%})")


@check(52, "color", "a stain in paper passes over yellow", needs=("basecolor",))
def stains_pass_over_yellow(job: Job) -> None:
    """Rule 74: rust that soaks into paper is thick and brown in the middle and thinner outward, where it is orange, then yellow. Painted on
    with a soft mask its border is a mix of brown and white, a dull beige that no paper shows. Per part of the class paper that has both
    a brown stain and white left; with an original its own passage sets the bar."""
    words, (share, least, part) = "a stain in paper passes over yellow", LIMITS["soaked"]
    paper = {p["name"] for p in job.parts if vtd_brief.part_class(p) == "paper"}
    for name, sel in job.judged(words, job.covered, 20000):
        if name not in paper:
            continue
        mine = soaked_border(job.lab("o"), sel, share)
        if mine is None:
            job.rep.skip(words, "no brown stain on white paper", name)
            continue
        orig = soaked_border(job.lab("r"), sel, share) if job.get("r", "basecolor") is not None else None
        need = least if orig is None else max(min(part * orig, 2.0 * least), 0.0)
        job.rep.add(words, mine >= need, f"{name}: its border is {mine:+.1f} b* yellower than brown mixed with white" + (f" vs ref {orig:+.1f}" if orig is not None else "") + f" (min {need:+.1f})")


@check(53, "wear", "wear changes the color the way the original does", needs=("basecolor", "ref basecolor", "curvature"))
def wear_goes_the_original_way(job: Job) -> None:
    """Rule 75: worn paint shows pale primer and bright metal, but worn gilding shows its dark red clay. "Edges are paler" is no law: the
    original's own step from its flats to what stands proud sets the way. Per part of the class paint (a coat on something else) where
    that step is clear. Other classes are left out: on bare metal or a glaze the step is thickness and polish more than wear."""
    words, (seen, part) = "wear changes the color the way the original does", LIMITS["worn_way"]
    curv = box(job.map("curvature").astype(np.float32), 1)
    proud, flat = job.covered & (curv > 0.58), job.covered & (np.abs(curv - 0.5) < 0.03)
    coats = {p["name"] for p in job.parts if vtd_brief.part_class(p) == "paint"}
    for name, sel in job.judged(words, proud, 4000):
        if name not in coats:
            continue
        even = job.part_sel[name] & flat
        if even.sum() < 4000:
            job.rep.skip(words, "under 4000 texels of flats", name)
            continue
        orig, mine = (float(np.median(job.lightness(side)[sel]) - np.median(job.lightness(side)[even])) for side in "ro")
        if abs(orig) < seen:
            job.rep.skip(words, f"what stands proud is as light as the flats in the original ({orig:+.1f} L*)", name)
            continue
        job.rep.add(words, mine * np.sign(orig) >= part * abs(orig), f"{name}: what stands proud is {mine:+.1f} L* from the flats vs ref {orig:+.1f} (at least {part:.0%} of the way)")


@check(6, "relief", "rust has relief", needs=("masks", "normal"))
def rust_has_relief(job: Job) -> None:
    """Rust has relief where there is rust (ammo box rust was flat, 15/12)."""
    for layer in job.layers:
        if layer.get("effect") != "rust" or (m := job.mask(layer["name"])) is None:
            continue
        inside, near = (m > 0.5) & job.covered, (m < 0.05) & (box(m, 12) > 0.05) & job.covered
        if inside.sum() < 2000 or near.sum() < 500:
            job.rep.skip("rust has relief", "under 2000 texels of rust, or no clean paint around it", layer["name"])
            continue
        ratio = lambda t: float(np.median(t[inside]) / max(np.median(t[near]), 1e-6))  # noqa: E731
        mine, need, note = ratio(job.tilt("o")), LIMITS["rust_relief"], ""
        if job.get("r", "normal") is not None:
            # Rust bloom under intact paint is a flat stain: on the jerrycan's Poly Haven maps the rust
            # flecks have the relief of the paint around them (1.01), while its crusted groove rust has
            # 1.32. Ask for the reference's relief, not more.
            orig = ratio(job.tilt("r"))
            need, note = min(need, 0.95 * orig), f", ref {orig:.2f}"
        job.rep.add("rust has relief", mine >= need, f"{layer['name']}: tilt inside/around {mine:.2f}{note}")


@check(12, "relief", "molded relief like the reference", needs=("normal", "ref normal"))
def molded_relief(job: Job) -> None:
    """Molded relief is there: bevels and embossed print the original bakes from a high-poly (the lever's
    letters and edges were flat, 15/12). bake_mesh_maps --bevel-radius and a decal "height" give it."""
    for name, sel in job.judged("molded relief like the reference", job.clean, 4000):
        mine, orig = (sum(job.bands(side, "normal", sel)[1:3]) for side in "or")
        if orig >= 2.0:
            job.rep.add("molded relief like the reference", mine >= LIMITS["molded_ref"] * orig, f"{name}: normal 2-8 texels {mine:.2f} vs ref {orig:.2f}")


# ---------------------------------------------------------------- fine detail and calm
@check(3, "detail", "no per-texel color noise", needs=("basecolor",))
def color_noise(job: Job) -> None:
    """No per-texel color noise (15/12)."""
    scanned = {p["name"] for p in job.parts if "textures" in p}
    for name, sel in job.judged("no per-texel color noise", job.covered, 4000):
        value, limit = job.bands("o", "basecolor", sel)[0], LIMITS["color_texel_stone" if job.kind(name) == "stone" else "color_texel"]
        if job.get("r", "basecolor") is not None:
            limit = max(LIMITS["color_texel_min"], LIMITS["color_texel_ref"] * job.bands("r", "basecolor", sel)[0])
        elif name in scanned:
            # A scanned base (the crate's boards, its rusty brackets) carries the photo's own grain:
            # measured wood and rust, not the procedural salt-and-pepper this check is for.
            job.rep.skip("no per-texel color noise", "a scanned base carries the scan's own grain", name)
            continue
        job.rep.add("no per-texel color noise", value <= limit, f"{name}: basecolor 1-texel {value:.2f} (limit {limit:.2f})")


@check(31, "detail", "no salt and pepper", needs=("basecolor",))
def salt_and_pepper(job: Job) -> None:
    """Single texels that stand out from a calm surface: the "ants" on the brass pot (22/12), 0.15 % of its
    texels where the original has none. A median cannot see them, so the share of such texels is counted."""
    share = {}
    for side in "or" if job.get("r", "basecolor") is not None else "o":
        light = job.lightness(side)
        picture = Image.fromarray(np.clip(light * 2.55 + 0.5, 0, 255).astype(np.uint8))
        off = np.abs(light - np.asarray(picture.filter(ImageFilter.MedianFilter(3)), np.float32) / 2.55)
        share[side] = (off > LIMITS["salt_step"]) & (off > 6 * box(off, 4))
    for name, sel in job.judged("no salt and pepper", job.covered, 4000):
        mine, limit, note = 100 * float(share["o"][sel].mean()), LIMITS["salt"], ""
        if "r" in share:
            orig = 100 * float(share["r"][sel].mean())
            limit, note = max(LIMITS["salt_min"], LIMITS["salt_ref"] * orig), f" vs ref {orig:.2f} %"
        job.rep.add("no salt and pepper", mine <= limit, f"{name}: {mine:.2f} % of the texels stand out alone{note} (max {limit:.2f} %)")


@check(15, "detail", "calm places keep their grain", needs=("basecolor",))
def calm_places_keep_their_grain(job: Job) -> None:
    """Eye rest (16/12), first half. In real textures the marks leave calm areas and the grain stays there:
    the grain at 1-2 texels in the calmest tenth of a part is 0.3-0.9 of its usual. Less of
    everything there is the blurry, low-res look (22/12: leather with 0.43 of its grain in the calm places,
    the original 0.90). Color, roughness and relief."""
    names = {"basecolor": "color", "roughness": "gloss", "normal": "relief"}
    with_ref = job.get("r", "basecolor") is not None
    channels = [c for c in names if job.get("o", c) is not None and job.get("r", c) is not None] if with_ref else ["basecolor"]
    share, least = LIMITS["calm_grain_ref"]
    for name, blocks in job.in_blocks("calm places keep their grain", 60 if with_ref else LIMITS["calm_blocks"]):
        rows = []
        for c in channels:
            # Without a reference only where the part has grain to speak of: a tenth of nothing is nothing.
            floor = vtd_look.FLOOR[names[c]] / (1.0 if with_ref else 0.3)
            mine = vtd_look.calm_share(job.dense("o", c), blocks, floor)[0]
            if with_ref:
                orig = vtd_look.calm_share(job.dense("r", c), blocks, floor)[0]
                if orig is not None and orig >= least:
                    rows.append(((mine or 0.0) >= share * orig, f"{names[c]} {mine or 0.0:.2f} vs ref {orig:.2f}"))
            elif mine is not None:
                rows.append((mine >= LIMITS["calm_grain"], f"{names[c]} {mine:.2f} of the usual (min {LIMITS['calm_grain']})"))
        if rows:
            bad = [words for ok, words in rows if not ok]
            job.rep.add("calm places keep their grain", not bad, f"{name}: " + ", ".join(bad or [words for _, words in rows])
                        + (f" (min {share}x)" if with_ref else ""))
        else:
            job.rep.skip("calm places keep their grain", "no grain to compare" if with_ref else "hardly any grain in the color", name)


@check(15, "detail", "marks leave calm areas", needs=("basecolor",))
def marks_leave_calm_areas(job: Job) -> None:
    """Eye rest (16/12), second half: the marks (4-32 texels) gather at edges, cavities and contact zones and
    leave calm areas; the same marks everywhere read as generated. Their amount, in blocks of 32 texels, must
    vary across the part."""
    def variation(side, channel, blocks):
        amount = job.dense(side, channel)[2:5].sum(0)[blocks]
        return float(amount.std() / max(float(amount.mean()), 1e-9))
    for name, blocks in job.in_blocks("marks leave calm areas"):
        if job.get("r", "basecolor") is None:
            mine = variation("o", "basecolor", blocks)
            job.rep.add("marks leave calm areas", mine >= LIMITS["calm_marks"], f"{name}: marks vary {mine:.2f} across the part (min {LIMITS['calm_marks']})")
            continue
        rows = []
        for channel, word in (("basecolor", "color"), ("roughness", "gloss")):
            if job.get("o", channel) is not None and job.get("r", channel) is not None:
                mine, orig = (variation(s, channel, blocks) for s in "or")
                rows.append((mine >= min(LIMITS["calm_marks_ref"] * orig, 1.0), f"{word} {mine:.2f} vs ref {orig:.2f}"))
        bad = [words for ok, words in rows if not ok]
        job.rep.add("marks leave calm areas", not bad, f"{name}: marks vary across the part, " + ", ".join(bad or [words for _, words in rows])
                    + f" (min {LIMITS['calm_marks_ref']}x)")


@check(33, "detail", "every part has texel detail")
def every_part_is_drawn(job: Job) -> None:
    """Without a reference a flat fill passed every check and the originals did not (22/12). Real surfaces
    change from texel to texel in color, in gloss or in relief: black plastic hardly in color, glass only in
    gloss. A part that changes in none of them was filled, not drawn. With a reference checks 10, 29 and 32
    compare the amounts."""
    if job.ref is not None:
        return
    for name, blocks in job.in_blocks("every part has texel detail", least=12):
        rows = [(word, float(np.median(job.dense("o", c)[0][blocks])), least)
                for (c, word), least in zip((("basecolor", "color"), ("roughness", "gloss"), ("normal", "relief")), LIMITS["drawn"])
                if job.get("o", c) is not None]
        job.rep.add("every part has texel detail", any(value >= least for _, value, least in rows),
                    f"{name}: " + ", ".join(f"{word} {value:.3f} (min {least})" for word, value, least in rows) + ", one is enough")


@check(29, "detail", "fine detail drawn, not blurred", needs=("basecolor", "ref basecolor"))
def fine_detail_drawn(job: Job) -> None:
    """The fine detail is drawn, not blurred away (rule 51, cardboard box: the old cardboard material put its
    variation in big soft clouds and long streaks, L* std under 9 texels 1.8 against 3.6 on the scanned
    kraft, and the render read as a smeared, dirty board; Vini, 17/12: "no blur: gradients and noise").
    Per part, the high-passed L* (9-texel box) of the result keeps at least fine_detail of the
    reference's, where the reference has some."""
    inner = job.covered & (box(job.covered.astype(np.float32), 6) > 0.999)
    for name, sel in job.part_sel.items():
        part = sel & inner
        part = part & (box(part.astype(np.float32), 4) > 0.999)
        if part.sum() < 10000:  # thin slits and dots: too few inner texels for a stable spread
            job.rep.skip("fine detail drawn, not blurred", "under 10000 inner texels", f"{name} ({int(part.sum())})")
            continue
        f_res, f_ref = (fine_detail(job.lightness(s), part) for s in "or")
        if f_ref >= 0.8:
            job.rep.add("fine detail drawn, not blurred", f_res >= LIMITS["fine_detail"] * f_ref,
                        f"{name}: color detail under 9 texels {f_res:.2f} L* vs ref {f_ref:.2f} (min {LIMITS['fine_detail']:.1f}x; soft clouds and blur lose it)")


@check(28, "detail", "marks run like the reference's", needs=("basecolor", "ref basecolor", "position", "world_space_normals"))
def marks_direction(job: Job) -> None:
    """Marks run the way the reference's run (rule 50, ceramic pot: VTD drew vertical glaze drips down the
    neck as dark columns, where the original's neck carries horizontal throwing rings and a dark pooled
    ring at its foot). For every part on walls (not a flat top or bottom), the share of the color
    detail's gradient that points up the object: horizontal rings and bands give a high share, vertical
    runs and drips a low one."""
    info = job.maps / "mesh_info.json"
    extent = np.asarray(json.loads(info.read_text(encoding="utf-8"))["bbox_size_m"], np.float32) if info.is_file() else np.ones(3, np.float32)
    pos = job.map("position", None)[..., :3] * extent
    n_up = job.map("world_space_normals", 1) * 2.0 - 1.0
    inner = job.covered & (box(job.covered.astype(np.float32), 4) > 0.999)
    for name, sel in job.part_sel.items():
        part = sel & inner
        if part.sum() < 20000 or float(np.mean(np.abs(n_up[part]))) > 0.7:
            continue
        v_res, v_ref = (streak_direction(job.lightness(s), pos, part) for s in "or")
        if v_ref is None or v_res is None:
            continue
        job.rep.add("marks run like the reference's", abs(v_res - v_ref) <= LIMITS["streak_dir"],
                    f"{name}: {v_res:.2f} of the color detail's gradient points up vs ref {v_ref:.2f} "
                    f"(high = horizontal rings and bands, low = vertical runs; max off {LIMITS['streak_dir']})")


# ---------------------------------------------------------------- edge wear and damage
@check(5, "wear", "no damage the brief does not ask for", needs=("masks",))
def damage(job: Job) -> None:
    """No damage the brief switched off (the TV got rust, 15/12)."""
    for layer in job.layers:
        if layer.get("effect") not in DAMAGE_EFFECTS or (m := job.mask(layer["name"])) is None:
            continue
        if job.recipe.get("wear", {}) == "none" or layer.get("opacity", 1) == 0 or \
                (isinstance(job.recipe.get("wear"), dict) and job.recipe["wear"].get(layer["name"]) == "none"):
            share = float((m[job.covered] > 0.5).mean() * 100)
            job.rep.add("no damage the brief does not ask for", share < 0.05, f"{layer['name']}: {share:.2f} %")


@check(5, "wear", "rust no more than the reference", needs=("basecolor", "ref basecolor"))
def rust_amount(job: Job) -> None:
    """No damage the reference does not show (the TV got rust, 15/12)."""
    # Bare wood under peeled paint is caramel, not rust: parts whose damage shows wood skip this.
    wood_under = {n for layer in job.layers if str(layer.get("material", "")).startswith("wood")
                  for n in only_names(layer.get("only")) if layer.get("effect") != "base"}
    wood_under |= {p["name"] for p in job.parts if p.get("material") == "wood_aged"}  # and so has old oiled wood itself
    for name, sel in job.judged("rust no more than the reference", job.covered, 4000):
        if name in wood_under:
            job.rep.skip("rust no more than the reference", "bare wood has the color of rust", name)
            continue
        ro, rr = (rust_share(job.lab(s)[sel]) for s in "or")
        job.rep.add("rust no more than the reference", ro <= LIMITS["damage_ref"] * rr + 1.0, f"{name}: rust-colored {ro:.1f} % vs ref {rr:.1f} %")


@check(16, "wear", "edge wear has gaps", needs=("masks", "curvature"))
def edge_wear_is_broken(job: Job) -> None:
    """Edge wear is thin and broken (16/12: "a uniform line with no breakup"). On the convex edges the wear
    must leave gaps and vary along its length."""
    curv = job.map("curvature")
    for layer in job.layers:
        if not str(layer.get("name", "")).startswith("edge_wear") or (m := job.mask(layer["name"])) is None:
            continue
        where = np.zeros_like(job.covered)
        for part in only_names(layer.get("only")) or list(job.part_sel):
            if part in job.part_sel:
                where |= job.part_sel[part]
        edge = job.covered & where & (curv > 0.6)  # every convex edge of the parts this layer is for
        if edge.sum() < 500:
            job.rep.skip("edge wear has gaps", "under 500 texels of convex edge", layer["name"])
            continue
        # Crisp transitions dither the mask (0 or full per texel), so the strength along the edge is its
        # local density: the mask averaged over a few texels.
        vals = box(m, 3)[edge] / max(float(m.max()), 1e-6)
        gaps, on = float((vals < 0.05).mean()), vals[vals >= 0.05]
        cv = float(np.std(on) / max(np.mean(on), 1e-6)) if on.size else 0.0
        job.rep.add("edge wear has gaps", gaps >= LIMITS["edge_gaps"],
                    f"{layer['name']}: {gaps * 100:.0f} % of its edges bare of wear (min {LIMITS['edge_gaps'] * 100:.0f} %)")
        job.rep.add("edge wear varies along the edge", cv >= LIMITS["edge_cv"], f"{layer['name']}: variation {cv:.2f} (min {LIMITS['edge_cv']})")


@check(17, "wear", "edge contrast is subtle", needs=("basecolor", "curvature"))
def edge_contrast(job: Job) -> None:
    """The color jump from face to edge stays small (16/12: "always too marked"). Without a reference a larger
    pale jump passes only when it is broken along the edges, as on real brass, wood and painted stools; an
    even pale line is what the complaint was about."""
    curv, scanned = job.map("curvature"), {p["name"] for p in job.parts if "textures" in p}
    edge_all, face_all = job.covered & (curv > 0.6), job.clean & (np.abs(curv - 0.5) < 0.04)
    for name, sel in job.part_sel.items():
        e, f = sel & edge_all, sel & face_all
        if e.sum() < 800 or f.sum() < 4000:
            continue
        jump = lambda lum: float(np.median(np.abs(lum[e] - np.median(lum[f]))))  # noqa: E731
        co = jump(job.lightness("o"))
        if job.get("r", "basecolor") is not None:
            cr = jump(job.lightness("r"))
            job.rep.add("edge contrast like the reference", co <= max(LIMITS["edge_contrast_ref"] * cr + 1.0, 2.0), f"{name}: face to edge {co:.1f} L* vs ref {cr:.1f}")
            continue
        # A scanned base varies by itself (grain, knots): its faces already sit a few L* from their own
        # median, so the edges may sit that far on top of the limit.
        lum = job.lightness("o")
        spread = float(np.median(np.abs(lum[f] - np.median(lum[f])))) if name in scanned else 0.0
        low, middle, high = np.percentile(lum[e], [25, 50, 75])
        even, subtle = float(middle - np.median(lum[f])) / max(float(high - low), 1.0), co <= LIMITS["edge_contrast"] + spread
        job.rep.add("edge contrast is subtle", subtle or (co <= LIMITS["edge_max"] and even <= LIMITS["edge_even"]),
                    f"{name}: face to edge {co:.1f} L*" + (f" (max {LIMITS['edge_contrast'] + spread:.0f})" if subtle else
                                                           f", {even:.1f} times its spread along the edges (a pale edge over {LIMITS['edge_contrast'] + spread:.0f} L* "
                                                           f"must be broken: max {LIMITS['edge_even']} times, {LIMITS['edge_max']:.0f} L*)"))


# ---------------------------------------------------------------- dirt
@check(8, "dirt", "grime placed like the reference", needs=("basecolor", "ref basecolor", "position"))
def grime_height(job: Job) -> None:
    """Grime where the reference has it, not a generic band (LPG shoulder grime, 15/12)."""
    up, least = job.map("position", 1), int(0.05 * job.size * job.size)  # small parts give noisy height profiles
    for name, sel in job.judged("grime placed like the reference", job.covered, least):
        po, pr = (dark_profile(job.lightness(s)[sel], up[sel]) for s in "or")
        ok = np.isfinite(po) & np.isfinite(pr)
        if ok.sum() < 4 or np.std(pr[ok]) < 1.5:  # no clear grime structure in the reference
            continue
        corr = float(np.corrcoef(po[ok], pr[ok])[0, 1]) if np.std(po[ok]) > 1e-6 else 0.0
        job.rep.add("grime placed like the reference", corr >= LIMITS["grime_corr"], f"{name}: height profile r={corr:.2f}")


@check(13, "dirt", "occlusion is smooth shading (recipe)")
def recess_shading(job: Job) -> None:
    """Recess shading is smooth shading, not a stain with grain (alarm recess blotches, 15/12), and only
    darkens (gaming console, 19/12): a plain fill of #2b2724 lightened and warmed the black plastic
    (#161616) in every recess."""
    for layer in job.layers:
        if layer.get("name") == "occlusion":
            job.rep.add("occlusion is smooth shading (recipe)", layer.get("crisp", 1) == 0, "occlusion: crisp 0")
        if is_occlusion_shading(layer) and "fill" in layer:
            blend = layer.get("blend", "normal")
            mode = blend.get("basecolor", "normal") if isinstance(blend, dict) else blend
            job.rep.add("shading never lightens (recipe)", mode in ("darken", "multiply"), f"{layer['name']}: basecolor blend {mode}")


@check(18, "dirt", "dirt on top faces at the rims, not the middle", needs=("basecolor", "island_edge", "world_space_normals"))
def dirt_on_top_faces(job: Job) -> None:
    """Dirt on upward faces settles at the rims and corners; the middle, where things are put down and slid,
    stays cleaner (16/12: random dark clouds on the rack's shelf tops)."""
    up, border = job.map("world_space_normals", 1) > 0.9, job.map("island_edge")
    for name, sel in job.part_sel.items():
        rim, mid = sel & job.covered & up & (border > 0.35) & (border < 0.9), sel & job.covered & up & (border < 0.05)
        if rim.sum() < 3000 or mid.sum() < 20000:
            continue
        gap = lambda s: float(np.median(job.lightness(s)[rim]) - np.median(job.lightness(s)[mid]))  # noqa: E731
        do = gap("o")
        if job.get("r", "basecolor") is not None:
            dr = gap("r")
            job.rep.add("dirt on top faces placed like the reference", do <= dr / 3.0 + 1.0 if dr < -3.0 else do <= dr + 4.0,
                        f"{name}: rim minus middle {do:+.1f} L* vs ref {dr:+.1f}")
        else:
            job.rep.add("dirt on top faces at the rims, not the middle", do <= 1.0, f"{name}: rim minus middle {do:+.1f} L* (rim darker or equal)")


@check(19, "dirt", "dirt fades out, not cut", needs=("masks", "island"), also={20: "soft dirt keeps its detail"})
def dirt_fades_out(job: Job) -> None:
    """19 and 20. Dirt fades out with detail (17/12, training round 1: "dirt masks are too hard, they should
    often be softer, but that does not mean blurring them; if you blur, the detail has to come back").
    For every dirt, dust and stain mask: how many texels of a 2048 map from its core (mask > half its peak)
    until the mean drops under 0.1, and how much fine detail is left in that fade. With --ref-clean (the clean
    version of a dirty reference) both are compared to the reference's dirt; otherwise to limits
    measured on Poly Haven props."""
    step = max(1, job.size // 1024)
    n = job.size // step
    texel = step * SIZE / job.size  # one of the texels measured here, in texels of a 2048 map
    half = lambda a: a.reshape(n, step, n, step).mean((1, 3))  # noqa: E731
    ids = job.island[::step, ::step]
    fade_ref = detail_ref = None
    clean = read_map(job.ref_clean, "basecolor", job.size) if job.ref_clean is not None else None
    if clean is not None and job.get("r", "basecolor") is not None:
        amount = half(np.abs(job.get("r", "basecolor") - clean[..., :3]).mean(-1))
        dirty = (ids > 0) & (amount > 8 / 255)
        if dirty.sum() > 500:
            amount = np.clip(amount / np.percentile(amount[dirty], 90), 0.0, 1.0)
            prof, dist = fade_profile(amount, ids)
            fade_ref = fade_length(prof) * texel
            detail_ref = band_detail(amount, dist, fade_ref / texel)
    need_fade = max(LIMITS["dirt_fade"], LIMITS["dirt_fade_ref"] * fade_ref) if fade_ref else LIMITS["dirt_fade"]
    need_detail = max(LIMITS["dirt_detail"], LIMITS["dirt_detail_ref"] * detail_ref) if detail_ref else LIMITS["dirt_detail"]
    for layer in job.layers:
        name = layer["name"]
        if vtd_regions.layer_effect(layer) not in SOFT_EFFECTS or (m := job.mask(name)) is None:
            continue
        if layer.get("edge") == "crisp" and not crisp_areas(m):
            continue  # dots and short marks keep a crisp outline (rule 37)
        if is_occlusion_shading(layer):
            continue  # baked recess shading, not a drawn dirt mask (rule 41); check 25 holds its edges
        if layer.get("height_blend") or uses_source(layer.get("mask"), ("crease",)):
            # A height blend draws its outline from the relief (pores, treads), not a mask edge; a crease
            # line is thin on purpose and checks 21-22 judge it instead.
            continue
        if uses_source(layer.get("mask"), ("runs", "streaks")) and not crisp_areas(m):
            # The softest line there is (a bell) fades over 0.4 of its width: a run of water 5 mm wide would have to be 24 texels.
            job.rep.skip("dirt fades out, not cut", "runs are lines, too thin to fade", name)
            continue
        m = half(m)
        top = float(np.percentile(m[ids > 0], 99.5))
        m = np.clip(m / max(top, 1e-6), 0.0, 1.0)
        if top < 0.1 or ((m > 0.5) & (ids > 0)).sum() < 100:
            job.rep.skip("dirt fades out, not cut", "too faint or too small to judge", name)
            continue
        # A torn fade ends in crumbs, each with a core of its own a texel or two away: how far it reaches shows in how dense
        # they lie, over 10 texels. That adds 4 to a hard cut, which still fails.
        prof, dist = fade_profile(box(m, max(1, round(4 / texel))), ids)
        fade = fade_length(prof) * texel
        detail = band_detail(m, dist, fade / texel)
        job.rep.add("dirt fades out, not cut", fade >= need_fade, f"{name}: fade {fade:.0f} px{f' vs ref {fade_ref:.0f}' if fade_ref else ''} "
                    f"(min {need_fade:.0f}; \"edge\": \"crisp\" for dots and marks)")
        job.rep.number = 20
        if fade >= need_fade:
            job.rep.add("soft dirt keeps its detail", detail >= need_detail, f"{name}: detail in the fade {detail:.2f}"
                        f"{f' vs ref {detail_ref:.2f}' if detail_ref else ''} (min {need_detail:.2f}; a plain blur is < 0.08)")
        else:
            job.rep.skip("soft dirt keeps its detail", "its fade is too short to look into (check 19)", name)
        job.rep.number = 19


@check(21, "dirt", "cavity dirt traces the creases", needs=("curvature", "island"), also={22: "crease dirt as faint as the reference"})
def cavity_dirt(job: Job) -> None:
    """21 and 22. Cavity dirt traces the creases (18/12, jerrycan: "the cavity dirt is placed wrong and far too
    marked; on the original it is much softer and correctly placed", with the lines drawn in red along
    the foot of each stamped groove and the square's outline). The crease lines come from the "crease"
    mask source. 21: a cavity layer that collects in the grooves must sit on those lines, not fill the
    groove floor around them. 22 (--ref): the basecolor darkens on the lines about as much as the
    reference's does."""
    if job.creases is None:
        job.rep.skip("cavity dirt traces the creases", "the mesh has hardly any crease lines")
        job.rep.number = 22
        job.rep.skip("crease dirt as faint as the reference", "the mesh has hardly any crease lines")
        return
    near = dilate(job.creases, job.px(6))
    ring = dilate(job.creases, job.px(24)) & ~near & job.covered
    for layer in job.layers:
        if vtd_regions.layer_effect(layer) not in SOFT_EFFECTS + ("rust",) or layer.get("height_blend") or (m := job.mask(layer["name"])) is None:
            continue
        if is_occlusion_shading(layer):
            # Rule 16: recess shading is not dirt (the AO occlusion layer, which rule 38 keeps at 0.2-0.35,
            # and the dark inside of vents). On a mesh of narrow vents and ports (gaming console, 19/12)
            # it fills every slot wall to wall by design; check 22 below still holds how much the
            # creases darken against the reference.
            continue
        if not uses_source(layer.get("mask"), ("map:curvature", "map:ambient_occlusion", "crease")):
            continue
        if uses_source(layer.get("mask"), ("map:ambient_occlusion_far",)) and not uses_source(layer.get("mask"), ("map:curvature", "crease")):
            continue  # a whole-face zone (the inside of a vessel, rule 49), not cavity dirt
        a, b = float(m[near].mean()), float(m[ring].mean())
        if a < LIMITS["crease_min"]:
            continue  # next to nothing on the creases: this layer is not about the cavities
        job.rep.add("cavity dirt traces the creases", b / a <= LIMITS["crease_fill"], f"{layer['name']}: groove floor {b / a:.2f} of the crease line "
                    f"(max {LIMITS['crease_fill']}; use the \"crease\" source, not blurred curvature or AO)")
    job.rep.number = 22
    if missing := job.lacks(("basecolor", "ref basecolor")):
        job.rep.skip("crease dirt as faint as the reference", missing)
        return

    def darkening(side):
        lum = job.get(side, "basecolor").mean(-1)
        return 1.0 - float(lum[near & job.covered].mean()) / max(float(lum[ring].mean()), 1e-4)
    dr, do = darkening("r"), darkening("o")
    if dr < LIMITS["crease_dark_min"]:
        job.rep.skip("crease dirt as faint as the reference", "the original hardly darkens on its creases")
    else:
        low, high = LIMITS["crease_dark"]
        job.rep.add("crease dirt as faint as the reference", low * dr <= do <= high * dr, f"darker on the crease lines by {do * 100:.1f} % vs ref "
                    f"{dr * 100:.1f} % ({low}-{high}x; less = dirt off the creases, more = too marked)")


@check(25, "dirt", "no hard edge where the reference is soft", needs=("basecolor", "ref basecolor", "island"))
def hard_edges(job: Job) -> None:
    """Gaming console, 20/12: "the dirt mask is far too hard, I have said it many times". Inside every UV
    island (3 texels from its border), a one-texel step in color (6 L*) or roughness (0.12) counts as
    hard. A hard texel whose reference shows no step within 3 texels (3 L*, 0.06) is an edge VTD drew
    and the original does not have: a binary dirt mask, or a part split through dirt. Per island of
    2000 texels or more, at most 1 % of the texels may be such edges. The console's compartment wall
    had 2.3 %, its jagged outline from a part split through dirt. On a large island a share hides them
    (brown blobs with a cut edge on 6 % of the console: 0.3 %), so their length counts too: texels that
    line up with others, over the square root of the island's area."""
    ids, inner = job.island, job.island > 0
    for ax in (0, 1):
        for shift in (1, -1, 2, -2, 3, -3):
            inner &= ids == np.roll(ids, shift, ax)

    def step(a):
        out = np.zeros_like(a)
        for ax in (0, 1):
            out = np.maximum(out, np.abs(a - np.roll(a, 1, ax)))
        return out
    pairs = [(job.lightness("o"), job.lightness("r"), LIMITS["hard_L"])]
    if job.get("o", "roughness") is not None and job.get("r", "roughness") is not None:
        pairs.append((job.get("o", "roughness"), job.get("r", "roughness"), LIMITS["hard_rough"]))
    drawn = np.zeros_like(inner)
    for mine, orig, limit in pairs:
        drawn |= (step(mine) > limit) & ~near_mask(step(orig) > limit / 2, 3)
    drawn &= inner
    # Dots and short marks drawn crisp on purpose (scratches, flecks, vent holes; "edge": "crisp" and no
    # solid areas) are judged by the spot checks, not here.
    for layer in job.layers:
        if layer.get("edge") == "crisp" and (m := job.mask(layer["name"])) is not None and not crisp_areas(m):
            drawn &= ~near_mask(m > 0.5, 2)
        # A library material's own crisp marks (flecks, scratches), saved by --save-masks as
        # <layer>.marks.png: dots and marks, judged by the spot checks (rule 48).
        if (m := job.mask(layer["name"] + ".marks")) is not None:
            drawn &= ~near_mask(m > 0.25, 2)
    area = np.bincount(ids.ravel())
    share = np.bincount(ids[drawn].ravel(), minlength=len(area)) / np.maximum(area, 1)
    line = drawn & (box(drawn.astype(np.float32), 3) * 49 >= 6.9)  # 7 or more of them in 7x7 texels
    length = np.bincount(ids[line].ravel(), minlength=len(area)) / np.sqrt(np.maximum(area, 1))
    big = [int(i) for i in np.nonzero(area >= 2000)[0] if i > 0]
    # An original that is specks all over (oxide on zinc: a step on every fourth texel) says nothing about where a
    # step may be, only how many there are.
    steps = lambda k: sum((np.bincount(ids[inner & (step(p[k]) > p[2])].ravel(), minlength=len(area)) for p in pairs), 0) / np.maximum(area, 1)  # noqa: E731
    mine, orig = steps(0), steps(1)
    specks = (orig > 0.1) & (mine <= 1.6 * orig)
    bad = [i for i in big if (share[i] > LIMITS["hard_drawn"] or length[i] > LIMITS["hard_length"]) and not specks[i]]
    worst = sorted(bad or big, key=lambda i: -max(share[i] / LIMITS["hard_drawn"], length[i] / LIMITS["hard_length"]))[:3]
    job.rep.add("no hard edge where the reference is soft", not bad,
                f"{len(bad)} of {len(big)} islands over {LIMITS['hard_drawn'] * 100:.0f} % of their texels or length {LIMITS['hard_length']} ("
                + ", ".join(f"island {i}: {share[i] * 100:.1f} %, length {length[i]:.2f}" for i in worst) + ")")


# ---------------------------------------------------------------- spots and clouds
@check(23, "spots", "spots where the reference has them", needs=("basecolor", "ref basecolor", "coverage"), also={24: "as many spots as the reference"})
def spots(job: Job) -> None:
    """23 and 24. Pale spots as many and where the reference has them (18/12, jerrycan: "you added many more
    white, pale spots than the original, and placed completely wrong"), and since 22/12 the dark, glossy
    and dull ones too. Measured with tools/vtd_compare.py in UV: small crisp flecks and large soft clouds,
    each part against its own median, per region of the bake (creases, edges and rims, cavities, open
    panels)."""
    import vtd_compare as vc
    m = vc.measure_maps(job.out, job.ref, job.maps, job.out, size=min(1024, job.size), lines=job.creases, parts=job.part_ids)
    total = sum(v["area"] for v in m["fs"].values())
    for kind in vc.SPOT_KINDS + (vc.ROUGH_KINDS if m["have_rough"] else ()):
        p, words = m["places"].get(kind), vc.KIND_TEXT[kind]
        if p is None:
            continue  # neither side has any
        if p["share_ref"] > LIMITS["spot_max"]:
            job.rep.skip("spots where the reference has them", f"over {LIMITS['spot_max']:.0%} of the original: its pattern, not marks", words)
            continue
        job.rep.number = 23
        if p["share_res"] >= LIMITS["spot_min"][not kind.startswith("pale")]:
            job.rep.add("spots where the reference has them", p["misplaced"] <= LIMITS["spot_misplaced"],
                        f"{words}: {p['misplaced']:.0%} of them where the reference has none (max {LIMITS['spot_misplaced']:.0%}); "
                        f"result {p['share_res']:.1%} of the object, ref {p['share_ref']:.1%}")
        job.rep.number, off, low, high = 24, [], *LIMITS["spot_ratio"]
        for region, f in m["fs"].items():
            g = m["rs"].get(region)
            if g is None or f["area"] < LIMITS["spot_region"] * total or abs(g[kind] - f[kind]) <= LIMITS["spot_gap"]:
                continue
            ratio = (g[kind] + vc.EPS) / (f[kind] + vc.EPS)
            if not low <= ratio <= high:
                off.append(f"{region} {g[kind]:.1%} vs ref {f[kind]:.1%} ({ratio:.1f}x)")
        job.rep.add("as many spots as the reference", not off, f"{words}: " + (
            ", ".join(off) + f" (limits {low}-{high}x)" if off else f"{p['share_res']:.1%} vs ref {p['share_ref']:.1%} of the object"))


@check(34, "spots", "large tone follows the shape", needs=("basecolor", "ref basecolor", "position", "world_space_normals",
                                                           "ambient_occlusion", "curvature"))
def large_tone(job: Job) -> None:
    """Dirt, fading and gloss have a cause: 20-60 % of the large tone of the originals follows the shape
    (height, shelter, edges, the side a face looks to), of random clouds none. Vini, twice: dirt "scattered
    without logic". Measured in blocks of 32 texels inside each part, against the reference's share. And no
    more large tone than the reference has: soft clouds over an even leather."""
    side = job.size >> vtd_look.TONE
    labels = sum(((i + 1) * blocks for i, blocks in enumerate(job.part_blocks.values())), np.zeros((side, side), int))
    ok = labels > 0
    if ok.sum() < 200:
        job.rep.skip("large tone follows the shape", "under 200 blocks of 32 texels in the parts" if job.part_sel else NO_PARTS)
        return
    up, ao = job.map("world_space_normals", None)[..., :3] * 2 - 1, job.map("ambient_occlusion")
    far = job.map("ambient_occlusion_far")
    far = ao if far is None else far
    # Texels nobody sees, deep in the shelter or facing the ground, weigh less.
    seen = job.covered * np.clip(np.minimum(ao, far * 1.3), 0.05, 1.0) * np.where(up[..., 1] < -0.6, 0.1, 1.0)
    cause = [(job.map("position", 1), 8), (ao, 6), (far, 6), (job.map("curvature"), 6), *((up[..., i], 5) for i in range(3))]
    columns = vtd_look.shape_columns([(job.tone(x[..., None])[ok][:, 0], k) for x, k in cause])
    weight = seen.reshape(len(ok), job.size // len(ok), len(ok), -1).mean((1, 3))[ok].astype(float)
    for channel, word in (("basecolor", "color"), ("roughness", "gloss")):
        if job.get("o", channel) is None or job.get("r", channel) is None:
            continue
        (mine, orig), _ = vtd_look.follow_shape([job.tone(job.values(s, channel))[ok] for s in "or"], labels[ok], weight, columns)
        if orig["follows_shape"] >= LIMITS["tone_shape_min"]:
            job.rep.add("large tone follows the shape", mine["follows_shape"] >= LIMITS["tone_shape"] * orig["follows_shape"],
                        f"{word}: {max(mine['follows_shape'], 0):.0%} of it vs ref {orig['follows_shape']:.0%} (min {LIMITS['tone_shape']}x; "
                        "tie marks to shelter, contact, height and sides)")
        limit = LIMITS["tone_spread"] * orig["spread"] + LIMITS["tone_floor"][channel]
        job.rep.add("no more large tone than the reference", mine["spread"] <= limit, f"{word}: varies {mine['spread']:.3g} vs ref {orig['spread']:.3g} (max {limit:.3g})")


@check(36, "spots", "no soft clouds all over", needs=("basecolor",))
def soft_clouds(job: Job) -> None:
    """The first complaint of all, and no other check saw it without a reference: a barrel in camouflage passed 29 of 29.
    Real paint is calm with marks here and there; even a filthy one has fine detail in its patches."""
    if job.ref is not None:
        return  # checks 23, 24 and 34 compare them
    for name, sel in job.part_sel.items():
        limit = LIMITS["clouds"].get(kind := job.kind(name))
        if limit is None:
            job.rep.skip("no soft clouds all over", f"{kind} is patchy itself: only your eyes can judge it, in low light", name)
            continue
        # The part's own color only: the limits were measured on it, and a stain is another matter.
        sel = sel & job.covered
        lab = job.lab("o")
        sel &= np.abs(lab - np.median(lab[sel], 0)).max(-1) < 16 if sel.any() else True
        share, windows = vtd_look.cloudy(lab[..., 0], sel, 0.6, 1.5)
        if windows < 20:
            job.rep.skip("no soft clouds all over", "under 20 windows of 128 texels", f"{name} ({windows})")
            continue
        job.rep.add("no soft clouds all over", share <= limit, f"{name}: soft blobs without detail on {share:.0%} of it (max {limit:.0%} for {kind})"
                    + ("" if share <= limit else "; tie the marks to a cause, weaken what draws large patches"))


@check(37, "spots", "no long dashed scratches", needs=("basecolor",))
def dashed_scratches(job: Job) -> None:
    """Straight pale strokes of the same width, 40 texels and longer, in any direction: a jug covered in them passed 33 of 33.
    Real scratches are short, faint and run together. Judged on flat places, away from the lines of the shape."""
    if job.ref is not None:
        return
    curve = job.map("curvature_mesh")
    curve = job.map("curvature") if curve is None else curve
    flat = job.covered & (box(job.covered.astype(np.float32), 8) > 0.999)
    if curve is not None:
        flat &= box((np.abs(curve - 0.5) >= 0.06).astype(np.float32), 4) < 0.01
    for name, sel in job.part_sel.items():
        limit = LIMITS["dashes"].get(kind := job.kind(name))
        if limit is None:
            job.rep.skip("no long dashed scratches", f"{kind} has lines of its own: only your eyes can judge it", name)
            continue
        if (count := int((sel & flat).sum())) < 100000 * (job.size / SIZE) ** 2:
            job.rep.skip("no long dashed scratches", "too few flat texels", f"{name} ({count})")
            continue
        share = float(pale_lines(job.lightness("o"), sel & flat).sum() / count)
        job.rep.add("no long dashed scratches", share <= limit, f"{name}: {share:.2%} of it on long straight pale lines (max {limit:.1%} for {kind})")


# ---------------------------------------------------------------- measures
def normal_xy(n: np.ndarray) -> np.ndarray:
    return n[..., :2] * 2 - 1


def near_mask(mask: np.ndarray, radius: int) -> np.ndarray:
    """Texels within `radius` of a set one (a square)."""
    return box(mask.astype(np.float32), radius) > 1e-4


def dilate(m: np.ndarray, r: int) -> np.ndarray:
    import layer_composite as lc
    return lc.local_max(m.astype(np.float32), r) > 0.5


def crisp_areas(m) -> bool:
    """True when a layer marked "edge": "crisp" draws areas, not dots and short marks: more than
    a third of its texels sit inside a solid 9x9 block. The gaming console's vent shading
    (20/12) used "crisp" to skip the dirt-fade check and drew hard dark blotches in the recesses."""
    if m is None:
        return False
    on = m > 0.5
    if on.sum() < 200:
        return False
    solid = box(on.astype(np.float32), 4) > 0.9
    return float((solid & on).sum()) / float(on.sum()) > 0.33


def is_occlusion_shading(layer: dict) -> bool:
    """Recess shading, not dirt: a layer marked "shading": true (vtd_prop's "occlusion", the dark
    inside of perforations), or an older recipe's "occlusion" layer (crisp 0, no softening)."""
    if layer.get("shading") is True:
        return True
    return layer.get("name") == "occlusion" and layer.get("crisp") == 0 and layer.get("soften") is False


def only_names(only) -> list:
    """Part names of a layer's "only": a string, a list, or {"name": ...} (vtd_prop writes the
    dict so that a part named like a class, such as "chrome", still selects itself)."""
    if isinstance(only, dict):
        only = only.get("name") or []
    if isinstance(only, str):
        return [only]
    return list(only or [])


def scratched_materials(layers: list) -> list:
    """Library materials of the recipe with scratches or scuffs that have a height of their own."""
    import layer_composite as lc
    found = {}
    for layer in layers:
        if not (name := layer.get("material")) or not (lc.LIBRARY / "materials" / f"{name}.json").is_file():
            continue
        entry, params = lc.library_entry("materials", name, layer.get("params"))
        for part in lc.substitute(entry["layers"], params):
            fill, opacity = part.get("fill"), part.get("opacity", 1)
            height = fill.get("height", 0.5) if isinstance(fill, dict) else 0.5
            details = part.get("detail") or []
            details = details if isinstance(details, list) else [details]
            cut = height != 0.5 or any(isinstance(d, dict) and (d.get("height") or d.get("depth_mm")) for d in details)
            if re.search("scratch|scuff|hairline", part.get("name", "")) and cut and opacity != 0:
                found[f"{name}: {part['name']} height {height}" if height != 0.5 else f"{name}: {part['name']} detail with relief"] = True
    return list(found)


def uses_source(spec, names: tuple) -> bool:
    """True if a mask is drawn from one of these sources: its own, one of its ops, or one inside a preset."""
    import layer_composite as lc
    used = [one.get("source", one.get("mask")) for one in lc.specs(spec)]
    return any(isinstance(source, str) and (source == n or source.startswith(n + "_")) for source in used for n in names)


def sheltered_gloss(rough: np.ndarray, ao: np.ndarray, sel: np.ndarray, min_texels: int = 20000) -> float | None:
    """Median roughness of the sheltered texels of sel (baked AO under 0.5) minus that of its open
    texels (AO over 0.85); None when either has fewer than min_texels (check 30, rule 52)."""
    shel, open_ = sel & (ao < 0.5), sel & (ao > 0.85)
    if shel.sum() < min_texels or open_.sum() < min_texels:
        return None
    return float(np.median(rough[shel]) - np.median(rough[open_]))


def contact_stain(lab: np.ndarray, rough: np.ndarray, ao: np.ndarray, sel: np.ndarray, min_texels: int = 4000) -> tuple | None:
    """(L* darker, rougher, chroma per lightness over the open wood's) of the texels of sel that something nearly touches."""
    scale = (sel.shape[0] / 2048.0) ** 2
    near, open_ = sel & (ao < 0.65), sel & (ao > 0.92)
    if min(near.sum(), open_.sum()) < min_texels * scale:
        return None
    (ln, an, bn), (lo, a, b) = np.median(lab[near], 0), np.median(lab[open_], 0)
    color = (np.hypot(an, bn) / max(ln, 1.0)) / max(np.hypot(a, b) / max(lo, 1.0), 1e-3)
    return float(lo - ln), float(np.median(rough[near]) - np.median(rough[open_])), float(color)


def stain_link(lab: np.ndarray, rough: np.ndarray, sel: np.ndarray) -> float | None:
    """|correlation| of redness and roughness over square means of 1/128 of the map; None where the red hardly varies."""
    side = max(sel.shape[0] // 128, 2)
    rows, cols = sel.shape[0] // side, sel.shape[1] // side

    def means(field: np.ndarray) -> np.ndarray:
        return field[:rows * side, :cols * side].astype(np.float32).reshape(rows, side, cols, side).mean(axis=(1, 3))
    whole = means(sel) > 0.98
    if whole.sum() < 50:
        return None
    red, dull = means(lab[..., 1])[whole], means(rough)[whole]
    if np.percentile(red, 90) - np.percentile(red, 10) < 3.0 or dull.std() < 1e-4:
        return None
    return float(abs(np.corrcoef(red, dull)[0, 1]))


def thread_share(normal: np.ndarray, sel: np.ndarray, most: int = 60) -> float | None:
    """How much of the fine relief (repeating within 2 to 10 texels) lies on the strongest regular line of threads: the middle value of up
    to `most` squares of 64 texels on the part. None when it holds none. White noise gives 0.02, the grain of paint or wood 0.08-0.16."""
    side = 64
    rows, cols = sel.shape[0] // side, sel.shape[1] // side
    whole = np.argwhere(sel[:rows * side, :cols * side].reshape(rows, side, cols, side).mean((1, 3)) > 0.98)
    if not len(whole):
        return None
    window = np.hanning(side)[:, None] * np.hanning(side)[None]
    wave = np.hypot(np.fft.fftfreq(side)[:, None], np.fft.rfftfreq(side)[None])
    fine, out = (wave > 0.1) & (wave <= 0.5), []
    for r, c in whole[:: max(1, len(whole) // most)]:
        tile = normal[r * side:(r + 1) * side, c * side:(c + 1) * side, :2].astype(np.float64)
        best = 0.0
        for k in range(2):
            power = np.where(fine, np.abs(np.fft.rfft2((tile[..., k] - tile[..., k].mean()) * window)) ** 2, 0.0)
            i, j = np.unravel_index(power.argmax(), power.shape)
            near = power[np.ix_([(i - 1) % side, i, (i + 1) % side], [v for v in (j - 1, j, j + 1) if 0 <= v < power.shape[1]])].sum()
            best = max(best, float(near / max(power.sum(), 1e-12)))
        out.append(best)
    return float(np.median(out))


def cloth_print(normal: np.ndarray, sel: np.ndarray, most: int = 60) -> float | None:
    """How much of the fine relief (repeating within 2 to 13 texels) lies on a grid: twice the weaker of its two strongest crossing
    lines, the middle value of up to `most` squares of 64 texels. Threads that show through a coat 0.3 and more, cords that all run
    one way under 0.1, grain 0.05."""
    side = 64
    rows, cols = sel.shape[0] // side, sel.shape[1] // side
    whole = np.argwhere(sel[:rows * side, :cols * side].reshape(rows, side, cols, side).mean((1, 3)) > 0.98)
    if not len(whole):
        return None
    window = (np.hanning(side)[:, None] * np.hanning(side)[None])[..., None]
    v, u = np.fft.fftfreq(side)[:, None], np.fft.rfftfreq(side)[None]
    wave = np.hypot(v, u)
    fine, out = (wave > 0.075) & (wave <= 0.5), []
    for r, c in whole[:: max(1, len(whole) // most)]:
        tile = normal[r * side:(r + 1) * side, c * side:(c + 1) * side, :2].astype(np.float64)
        power = np.where(fine, (np.abs(np.fft.rfft2((tile - tile.mean((0, 1))) * window, axes=(0, 1))) ** 2).sum(-1), 0.0)
        total, left, found = max(power.sum(), 1e-12), power, []
        for _ in range(2):
            i, j = np.unravel_index(left.argmax(), left.shape)
            found.append(float(power[np.ix_([(i - 1) % side, i, (i + 1) % side], [w for w in (j - 1, j, j + 1) if 0 <= w < power.shape[1]])].sum() / total))
            cross = np.abs(u * v[i, 0] - v * u[0, j]) / np.maximum(wave * wave[i, j], 1e-9)
            left = np.where(cross > 0.5, power, 0.0)  # lines that cross the first by 30 degrees or more
        out.append(2.0 * min(found))
    return float(np.median(out))


def soaked_border(lab: np.ndarray, sel: np.ndarray, least: float = 0.03) -> float | None:
    """How much yellower (b*) the border between rust and white paper is than a plain mix of the two: the middle of what lies halfway
    between them in lightness. None where less than `least` of the part is brown, or white."""
    light, red, yellow = (lab[..., k][sel] for k in range(3))
    brown, white = (light > 25) & (light < 58) & (red > 6) & (yellow > 10), (light > 78) & (np.abs(red) < 8) & (yellow < 18)
    if min(brown.mean(), white.mean()) < least:
        return None
    (l0, b0), (l1, b1) = ((float(np.median(light[m])), float(np.median(yellow[m]))) for m in (brown, white))
    way = (light - l0) / (l1 - l0)
    between = (way > 0.35) & (way < 0.75) & (red > -6)
    if between.sum() < 200:
        return -9.0  # one texel from brown to white: a sticker
    return float(np.median(yellow[between] - (b0 + (b1 - b0) * way[between])))


def fine_detail(lab_l: np.ndarray, sel: np.ndarray, radius: int = 4) -> float:
    """Standard deviation of L* minus its (2 * radius + 1)-texel box mean on the texels of sel:
    the color detail at the scale of paper fibre, grain and flecks."""
    hp = lab_l - box(lab_l, radius)
    return float(hp[sel].std())


def streak_direction(lab_l: np.ndarray, pos: np.ndarray, sel: np.ndarray, radius: int = 8, way: np.ndarray | None = None) -> float | None:
    """Share of the color detail's gradient energy that points along the object's up axis (or along `way`, a direction per texel), on
    the texels of sel: the UV gradient of the high-passed L* (8 px), carried into 3D through the
    position map's UV derivatives. Horizontal rings and bands give a high share, vertical runs
    and drips a low one. None when the part has too little detail to judge."""
    hp = lab_l - box(lab_l, radius)
    gy, gx = np.gradient(hp)
    py, px = np.gradient(pos, axis=(0, 1))
    if way is not None:  # the true slope on the surface, whatever the stretch of the UVs
        uu, uv, vv = (px * px).sum(-1), (px * py).sum(-1), (py * py).sum(-1)
        whole = np.maximum(uu * vv - uv * uv, 1e-9 * (uu + vv) ** 2 + 1e-30)
        usual = np.sqrt(np.median(whole[sel])) if sel.any() else 1.0
        gx, gy = usual * (vv * gx - uv * gy) / whole, usual * (uu * gy - uv * gx) / whole
    # the UV step along the gradient, in meters: gx * dP/du + gy * dP/dv
    d3 = px * gx[..., None] + py * gy[..., None]
    mag = np.sqrt((d3 ** 2).sum(-1)) + 1e-9
    up = np.abs(d3[..., 1] if way is None else (d3 * way).sum(-1)) / mag
    w = gx ** 2 + gy ** 2 if way is None else (d3 ** 2).sum(-1) / usual
    w = np.where(sel, w, 0.0)
    if float(w.sum()) <= 1e-6 or float(np.sqrt(w[sel].mean())) < 0.05:
        return None
    return float((w * up ** 2).sum() / w.sum())


def crease_lines(recipe: dict, out: Path, maps: Path, size: int = SIZE) -> np.ndarray | None:
    """1-px crease lines of the bake (the "crease" mask source), or None without a curvature map."""
    if not (maps / "curvature.png").is_file() or not (maps / "island.png").is_file():
        return None
    import layer_composite as lc
    rec = dict(recipe, maps=str(Path(maps).resolve()))
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    talk, lc.log = lc.log, lambda *a, **k: None  # quiet: the check prints its own table
    try:
        ctx, _ = lc.build_context(rec, out, work, size)
        lines = ctx.crease({"width": 1}) > 0.5
    finally:
        lc.log = talk
    return lines if lines.sum() >= LIMITS["crease_texels"] * size / SIZE else None  # a line has half as many texels at 1K


def fade_profile(m: np.ndarray, ids: np.ndarray, steps: int = 32):
    """Mean mask value in rings 1..steps texels outside the core (m > 0.5). A ring grows only
    within the UV island of the core texel it came from, so island borders don't cut the fade."""
    lab = np.where((m > 0.5) & (ids > 0), ids, 0)
    dist = np.where(lab > 0, 0, -1).astype(np.int32)
    prof = []
    for k in range(1, steps + 1):
        new = np.zeros_like(lab)
        for axis, shift in ((0, 1), (0, -1), (1, 1), (1, -1)):
            moved = np.roll(lab, shift, axis)
            take = (new == 0) & (lab == 0) & (moved != 0) & (moved == ids)
            new[take] = moved[take]
        hit = new != 0
        if not hit.any():
            break
        lab[hit] = new[hit]
        dist[hit] = k
        prof.append(float(m[hit].mean()))
    return prof, dist


def fade_length(prof: list, level: float = 0.1) -> float:
    """Texels from the core's edge until the ring mean drops under `level`."""
    prev = 0.5
    for k, v in enumerate(prof):
        if v < level:
            return k + (prev - level) / max(prev - v, 1e-6)
        prev = v
    return float(len(prof))


def band_detail(m: np.ndarray, dist: np.ndarray, fade: float) -> float:
    """Fine detail inside the fade: rms of the mask minus its 5x5 mean, over the mean."""
    band = (dist >= 1) & (dist <= max(2, int(round(fade))))
    if band.sum() < 200:
        return 0.0
    hp = m - box(m, 2)
    return float(np.sqrt((hp[band] ** 2).mean()) / max(float(m[band].mean()), 1e-3))


def marks_share(lab: np.ndarray, sel: np.ndarray) -> float:
    """% of the part in printed marks: texels far from the part's color and more saturated (red
    print on a white lever), in thin strokes (text, arrows, stripes), not broad patches (another
    material, a shadow, a stain). Black or grey print on a light part is not counted yet."""
    far = np.zeros(sel.shape, np.float32)
    med = np.median(lab[sel], 0)
    chroma = np.hypot(lab[sel][:, 1], lab[sel][:, 2]) - np.hypot(med[1], med[2])
    # Colored print only (red text on a white lever): grey shadows, dirt and seams are not marks.
    far[sel] = (np.linalg.norm(lab[sel] - med, axis=1) > LIMITS["marks_de"]) & (chroma > 20)
    thin = far.astype(bool) & (box(far, 16) < 0.6)
    return float(thin[sel].mean() * 100)


def rust_share(lab: np.ndarray) -> float:
    """% of a part's texels (N x 3 L*a*b*) in rust colors: orange-brown, saturated, not too light."""
    hue = np.degrees(np.arctan2(lab[:, 2], lab[:, 1]))
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    rust = (hue > 35) & (hue < 75) & (chroma > 18) & (lab[:, 0] > 15) & (lab[:, 0] < 60)
    # A red or brown paint is not rust: only count texels well away from the part's own color.
    rust &= np.linalg.norm(lab - np.median(lab, axis=0), axis=-1) > 15
    return float(rust.mean() * 100)


def dark_profile(light: np.ndarray, height: np.ndarray, bins: int = 10) -> np.ndarray:
    """Per height band of a part's texels: how much darker they are than the part's own median (L*)."""
    med, prof = np.median(light), []
    for i in range(bins):
        m = (height >= i / bins) & (height < (i + 1) / bins)
        prof.append(float(np.mean(np.clip(med - light[m], 0, None))) if m.sum() >= 300 else np.nan)
    return np.array(prof)


@check(54, "wear", "what the seams wear has the original's color", needs=("basecolor", "ref basecolor", "curvature"))
def seams_wear_their_own(job: Job) -> None:
    """Rule 76: along the seams of old leather the grain is torn off in lobes, down to a darker, redder brown. A grime layer in the same
    places is as dark but grey and green, and reads as mold. Per part of leather: the color of what is over 6 L* darker than the open
    hide between half a millimeter and 3 mm from a groove of the mesh, and how much of that strip it covers."""
    words, (dark, least, hue, low, high) = "what the seams wear has the original's color", LIMITS["seam_wear"]
    names = {p["name"] for p in job.parts if vtd_brief.part_class(p) == "leather"}
    if not names:
        return
    if not (job.maps / "mesh_info.json").is_file():
        job.rep.skip(words, "no mesh_info.json in the baked maps")
        return
    known = json.loads((job.maps / "mesh_info.json").read_text(encoding="utf-8"))
    texel = float(known.get("meters_per_px", 0.0005)) * float(known.get("bake_size", job.size)) / job.size
    away = vtd_morph.distance_transform_edt(~(job.covered & (job.map("curvature") < 0.46))) * texel
    strip, calm = job.covered & (away > 0.0006) & (away < 0.003), job.covered & (away > 0.004)
    for name, sel in job.judged(words, strip, 4000):
        if name not in names:
            continue
        rest = job.part_sel[name] & calm
        if rest.sum() < 4000:
            job.rep.skip(words, "under 4000 texels away from the seams", name)
            continue
        seen = []
        for side in "ro":
            lab = job.lab(side)
            hide = np.median(lab[rest], axis=0)
            worn = sel & (lab[..., 0] < hide[0] - dark)
            seen.append((float(worn.sum() / sel.sum()), np.median(lab[worn], axis=0) - hide if worn.sum() > 200 else np.zeros(3)))
        (share, orig), (mine_share, mine) = seen
        if share < least:
            job.rep.skip(words, f"the original's seams are not worn ({share:.1%} of the strip is darker)", name)
            continue
        off = float(np.hypot(*(mine - orig)[1:]))
        job.rep.add(words, low * share <= mine_share <= high * share and off <= hue,
                    f"{name}: {mine_share:.0%} of the strip along the seams is worn, {mine[1]:+.1f} a* {mine[2]:+.1f} b* from the hide vs ref {share:.0%}, "
                    f"{orig[1]:+.1f} a* {orig[2]:+.1f} b* (at most {hue} off, {low}-{high}x as much)")


COATS_ON_MINERAL = {"concrete_painted": ("color", "color_2"), "plaster_painted": ("color",)}  # materials that are paint on stone, and the params with its colors


def coat_colors(part: dict) -> list:
    """The colors of a coat on stone, as L*a*b*: the part's params, or the material's own."""
    params, own = part.get("params") or {}, vtd_brief.material(part["material"])["params"]
    value = lambda name, other=0: params.get(name, (own.get(name) or {}).get("default", other))  # noqa: E731
    names = [n for n in COATS_ON_MINERAL[part["material"]] if n != "color_2" or float(value("second")) > 0]
    return [srgb_to_lab(np.asarray(value(n), np.float32).reshape(1, 1, 3))[0, 0] for n in names]


@check(55, "wear", "a coat on stone is gone where the original's is", needs=("basecolor", "ref basecolor", "position"))
def coat_is_gone(job: Job) -> None:
    """Rule 77: paint on concrete that stood outdoors is not worn at its edges, it is gone: half of it below, a fifth above, all of it at the foot.
    All parts that are paint on stone together (blocks of two colors may be two parts or one): the share still in a color of the coat, at five
    heights. A coat's color is taken from the brief and moved a little, to where most of that coat is in each of the two."""
    words, (near, whole, off) = "a coat on stone is gone where the original's is", LIMITS["coat_gone"]
    parts = [p for p in job.parts if p.get("material") in COATS_ON_MINERAL and p["name"] in job.part_sel]
    if not parts:
        return
    sel = np.any([job.part_sel[p["name"]] for p in parts], axis=0) & job.covered
    if sel.sum() < 20000:
        job.rep.skip(words, "under 20000 texels of paint on stone")
        return
    height = job.map("position", 1)[sel]
    low, high = np.quantile(height, (0.002, 0.998))
    level = np.clip(((height - low) / max(high - low, 1e-6) * 5).astype(int), 0, 4)
    size = np.bincount(level, minlength=5)
    colors, seen = [c for p in parts for c in coat_colors(p)], []
    for side in "ro":
        lab, coated = job.lab(side)[sel], np.zeros(len(level), bool)
        for color in colors:
            close = np.linalg.norm(lab - color, axis=-1) < 0.6 * near
            coated |= np.linalg.norm(lab - (np.median(lab[close], axis=0) if close.mean() > 0.02 else color), axis=-1) < near
        seen.append(np.bincount(level, coated, minlength=5) / np.maximum(size, 1))
    orig, mine = seen
    if orig[size > 2000].min() > whole:
        job.rep.skip(words, "the original's coat is whole")
        return
    gap = float((np.abs(orig - mine) * size).sum() / size.sum())
    say = lambda shares: " ".join(f"{v:.0%}" for v in shares)  # noqa: E731
    job.rep.add(words, gap <= off, f"still coated from the foot to the top {say(mine)} vs ref {say(orig)} (apart {gap:.2f}, at most {off})")


@check(56, "wear", "plastic from outdoors is two surfaces: shining skin and dull crust", needs=("roughness", "ref roughness", "position"))
def plastic_two_surfaces(job: Job) -> None:
    """Rule 78: mud that dried on plastic hardly changes its color and takes all its gloss. All plastic parts together: when the original's gloss
    lies far apart (a skin that shines beside a dull crust), a build must reach as far apart, and be dull at the same heights."""
    words, (apart, least, off) = "plastic from outdoors is two surfaces: shining skin and dull crust", LIMITS["two_surfaces"]
    parts = [p["name"] for p in job.parts if vtd_brief.part_class(p) == "plastic" and p["name"] in job.part_sel]
    if not parts:
        return
    sel = np.any([job.part_sel[n] for n in parts], axis=0) & job.covered
    if sel.sum() < 20000:
        job.rep.skip(words, "under 20000 texels of plastic")
        return
    orig, mine = job.get("r", "roughness")[sel], job.get("o", "roughness")[sel]
    (low, high), (a, b) = np.quantile(orig, (0.15, 0.85)), np.quantile(mine, (0.15, 0.85))
    if high - low < apart:
        job.rep.skip(words, f"the original's plastic is one surface (roughness {low:.2f} to {high:.2f})")
        return
    height = job.map("position", 1)[sel]
    foot, top = np.quantile(height, (0.002, 0.998))
    level = np.clip(((height - foot) / max(top - foot, 1e-6) * 5).astype(int), 0, 4)
    size = np.maximum(np.bincount(level, minlength=5), 1)
    dull = [np.bincount(level, side > (low + high) / 2, minlength=5) / size for side in (orig, mine)]
    gap = float((np.abs(dull[0] - dull[1]) * size).sum() / size.sum())
    say = lambda shares: " ".join(f"{v:.0%}" for v in shares)  # noqa: E731
    job.rep.add(words, b - a >= least * (high - low) and gap <= off,
                f"roughness {a:.2f} to {b:.2f} vs ref {low:.2f} to {high:.2f} (at least {least} of the way); dull from the foot to the top {say(dull[1])} vs ref {say(dull[0])} (apart {gap:.2f}, at most {off})")


@check(57, "wear", "a worn coat shows its cloth: full color beside pale, down to the thread", needs=("basecolor", "ref basecolor", "ambient_occlusion"))
def coat_on_cloth_wears(job: Job) -> None:
    """Rule 79: the skin of coated cloth (vinyl, rubber, paint) wears in torn clouds and on single threads, so its full color lies beside the
    pale cloth within millimeters. One even color with a soft tone over it is new cloth. Per fabric part, out of what a strap covers."""
    words, (apart, least, fine_least, fine_mm) = "a worn coat shows its cloth: full color beside pale, down to the thread", LIMITS["worn_skin"]
    parts = [p["name"] for p in job.parts if vtd_brief.part_class(p) == "fabric" and p["name"] in job.part_sel]
    info = job.maps / "mesh_info.json" if job.maps is not None else None
    known = json.loads(info.read_text(encoding="utf-8")) if info is not None and info.is_file() else {}
    texel = float(known.get("meters_per_px", 0.0005)) * float(known.get("bake_size", job.size)) / job.size
    sigma = max(fine_mm / 1000.0 / max(texel, 1e-6), 1.5)
    for name in parts:
        sel = job.part_sel[name] & job.covered & (job.map("ambient_occlusion") > 0.5)
        if sel.sum() < 20000:
            continue
        weight = sel.astype(np.float32)
        near = np.maximum(vtd_morph.gaussian_filter(weight, sigma), 1e-3)
        found = []
        for side in ("r", "o"):
            lab = job.lab(side)
            chroma = np.hypot(lab[..., 1], lab[..., 2]).astype(np.float32)
            low, high = np.quantile(chroma[sel], (0.1, 0.9))
            fine = chroma - vtd_morph.gaussian_filter(chroma * weight, sigma) / near
            found.append((float(high - low), float(fine[sel].std())))
        (wide, small), (w, s) = found
        if wide < apart:
            job.rep.skip(f"{words}: {name}", f"the original's color is even (chroma spans {wide:.0f}, a worn coat from {apart:.0f})")
            continue
        job.rep.add(f"{words}: {name}", w >= least * wide and s >= fine_least * small,
                    f"chroma spans {w:.0f} vs ref {wide:.0f} (at least {least}x), within {fine_mm:.0f} mm {s:.1f} vs ref {small:.1f} (at least {fine_least}x)")


@check(58, "color", "oil goes from pale wood over amber to dark", needs=("basecolor", "ref basecolor"))
def oil_over_amber(job: Job) -> None:
    """Rule 80: wood that took oil is more colored between its pale and its dark places than at either end (amber). One brown, or brown
    dirt over pale wood, goes straight from one to the other. Per part of bare wood, averaged over the grain."""
    words, (span, extra, span_least, extra_least, grain_mm) = "oil goes from pale wood over amber to dark", LIMITS["amber"]
    parts = [p["name"] for p in job.parts if p["name"] in job.part_sel and p.get("material") not in ("tree_bark", "wicker", "cane_bound", "chipboard") and job.kind(p["name"]) == "wood"]
    info = job.maps / "mesh_info.json" if job.maps is not None else None
    known = json.loads(info.read_text(encoding="utf-8")) if info is not None and info.is_file() else {}
    texel = float(known.get("meters_per_px", 0.0005)) * float(known.get("bake_size", job.size)) / job.size
    sigma = max(grain_mm / 1000.0 / max(texel, 1e-6), 1.0)

    def passage(lab, sel):
        weight = sel.astype(np.float32)
        near = np.maximum(vtd_morph.gaussian_filter(weight, sigma), 1e-3)
        light, red, yellow = (vtd_morph.gaussian_filter(lab[..., k].astype(np.float32) * weight, sigma)[sel] / near[sel] for k in range(3))
        chroma = np.hypot(red, yellow)
        low, high = np.quantile(light, (0.05, 0.95))
        dark, pale = float(np.median(chroma[light <= low])), float(np.median(chroma[light >= high]))
        at = (light - low) / max(float(high - low), 1e-3)
        middle = (at > 0.4) & (at < 0.75)
        over = float(np.median((chroma - dark - (pale - dark) * at)[middle])) if middle.any() else 0.0
        return float(high - low), over
    for name in parts:
        sel = job.part_sel[name] & job.covered
        if sel.sum() < 20000:
            continue
        (wide, more), (w, m) = passage(job.lab("r"), sel), passage(job.lab("o"), sel)
        if wide < span or more < extra:
            job.rep.skip(f"{words}: {name}", f"the original has no such passage (lightness spans {wide:.0f} of {span:.0f}, its middle has {more:+.1f} chroma of {extra:+.0f})")
            continue
        job.rep.add(f"{words}: {name}", w >= span_least * wide and m >= extra_least * more,
                    f"lightness spans {w:.0f} vs ref {wide:.0f} (at least {span_least}x), its middle has {m:+.1f} chroma over the line between both ends vs ref {more:+.1f} (at least {extra_least}x)")


def recipe_maps(recipe_path: Path, recipe: dict) -> Path:
    """The recipe's baked maps, found the way the compositor finds them: from the recipe's folder."""
    return (recipe_path.resolve().parent / recipe.get("maps", "maps")).resolve()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("recipe", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--maps", type=Path, help="baked maps (default: the recipe's own)")
    ap.add_argument("--ref", type=Path, help="the original's texture folder")
    ap.add_argument("--ref-clean", type=Path, help="clean version of a dirty reference (dirt fade and detail)")
    ap.add_argument("--size", type=int, default=SIZE, help=f"pixels to measure at (default {SIZE}, where the limits were measured; "
                    "smaller is quicker and only compares two smaller versions)")
    ap.add_argument("--only", type=int, action="append", default=[], metavar="N", help="only this check (repeatable): quick, while one is being "
                    "fixed; run them all before you report")
    ap.add_argument("--all", action="store_true", help="print the numbers of what passed too")
    ap.add_argument("--json", action="store_true", help="print every row as JSON")
    a = ap.parse_args()
    recipe, _ = vtd_recipe.read(a.recipe)
    rep = run(recipe, a.out, a.maps or recipe_maps(a.recipe, recipe), a.ref, a.ref_clean, a.size, tuple(a.only))
    print(json.dumps(rep.rows, indent=1) if a.json else rep.text(a.all))
    if a.only and not a.json:
        print(f"only check {', '.join(map(str, a.only))}: run the others too before you report")
    sys.exit(1 if rep.failed() else 0)


if __name__ == "__main__":
    main()
