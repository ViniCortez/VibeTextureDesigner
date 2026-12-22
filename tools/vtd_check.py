#!/usr/bin/env python3
"""vtd_check: automatic checks for the feedback Vini already gave, so it never comes back.

Every rule in skills/vtd-texturing/SKILL.md ("Feedback rules, never regress") has a check here.
Run it on every prop after compositing; a FAIL is a regression to fix before anyone looks at
the renders.

    python3 tools/vtd_check.py RECIPE OUT [--maps BAKED] [--ref REF_TEXTURES] [--ref-clean CLEAN] [--json]

RECIPE is the recipe vtd_prop.py built (its parts, layers and microsurface), OUT the folder
layer_composite.py wrote with --save-masks (maps + masks/<layer>.png), BAKED the baked maps
(position, island ids) and REF the original texture set when there is one. Without a reference
the checks use fixed limits measured on Poly Haven props; with one they compare to it.

Measured on Poly Haven references (median per-texel change x100, 2K maps):
  normal 1-texel band 3-4 on painted metal and plastic bodies, the 2-8 texel bands lower;
  roughness 1-texel 0.7-1.3; basecolor 1-texel only 0.1-0.3 (color varies at 9-24 px and up).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vtd_reference import box, find_map, island_ids, read_image, srgb_to_lab  # noqa: E402
import vtd_regions  # noqa: E402

SIZE = 2048
FILM_EFFECTS = ("scratches", "wear", "dirt", "dust", "stains", "fade")
DAMAGE_EFFECTS = ("chips", "rust")

LIMITS = {
    "color_texel": 0.6,      # basecolor 1-texel band x100: above reads as salt-and-pepper noise
    "color_texel_ref": 2.5,  # or this many times the reference's
    "blob_ratio": 1.15,      # normal 2-3 + 4-8 bands over the 1-texel band: above reads as orange peel / blur
    "sheltered_gloss": 0.12,  # check 30: sheltered minus open roughness, off the reference's by at most this
    "blob_ref": 1.6,         # or this many times the reference's mid bands
    "film_relief": 1.25,     # normal tilt inside a film layer over the part around it
    "film_floor": 0.3,       # x100 tilt a film may add on a near-smooth surface (noise, seams)
    "rust_relief": 1.1,      # rust must be rougher in the normal map than the paint around it
    "metal_min": 0.5,        # metal parts keep metallic after dirt
    "damage_ref": 1.5,       # damage share of a part at most this times the reference's (+1 %)
    "grime_corr": 0.3,       # height profile of darkening against the reference
    "part_de": 12.0,         # mean color difference per part (CIELAB dE)
    "rough_median": 0.08,    # part roughness median against the reference's
    "rough_spread": 1.6,     # part roughness 10-90 % spread at most this times the reference's (+0.08)
    "marks_de": 25.0,        # a texel this far from its part's median color is a printed mark
    "marks_ref": 0.6,        # marks (text, arrows) at least this share of the reference's
    "molded_ref": 0.4,       # molded relief (bevels, embossed print) at least this share of the ref's
    "metal_median": 0.15,    # part metallic median against the reference's
    "metal_share": 0.05,     # share of metallic texels (> 0.5) within this, or half the reference's
    "rest_cv": 0.3,          # detail density varies across a part at least this much (coefficient of variation)
    "rest_ref": 0.7,         # or this share of the reference's
    "edge_gaps": 0.25,       # share of convex edge texels with no edge wear at all
    "edge_cv": 0.5,          # variation of the wear along the edges (coefficient of variation)
    "edge_contrast": 6.0,    # median L* jump from a part's face to its worn edges
    "edge_contrast_ref": 1.4,  # or this many times the reference's (+1)
    "dirt_fade": 10.0,       # px of a 2K map from a dirt mask's core to where its fade drops under 0.1
    "dirt_fade_ref": 0.4,    # or this share of the reference's fade (Poly Haven boots: ~35 px)
    "dirt_detail": 0.12,     # fine detail (2 px high-pass rms over the mean) left inside the fade
    "dirt_detail_ref": 0.4,  # or this share of the reference's (boots: 0.33; a plain blur: 0.01-0.08)
    "crease_texels": 2000,   # crease-line texels a 2K bake needs before checks 21-22 apply
    "crease_min": 0.03,      # mean mask on the crease lines before a layer counts as cavity dirt
    "hard_L": 6.0,           # one-texel L* step that reads as a hard edge (check 25)
    "hard_rough": 0.12,      # the same in roughness
    "inside_dL": 6.0,        # rule 49: inside-vs-outside lightness gap within 6 L* of the reference's
    "streak_dir": 0.15,      # rule 50: share of a part's color-detail gradient along "up" within this of the ref's
    "fine_detail": 0.6,      # rule 51: a part's color detail under 9 texels at least this share of the ref's (blur check)
    "hard_drawn": 0.01,      # share of an island's texels with hard edges the reference lacks
    "metal_light": 8.0,      # L*, light end of a metal part vs the reference (console chrome logo 76 vs 94)
    "crease_fill": 0.6,      # groove floor (6-24 px off the line) over the line: jerrycan groove fill 0.99-1.04,
                             # occlusion 0.20, rim dirt 0.49, crease source 0.07
    "crease_dark_min": 0.01,  # the reference darkens on its creases at least this much before 22 applies
    "crease_dark": (0.4, 2.5),  # VTD's darkening on the crease lines over the reference's
    "pale_min": 0.004,       # rule 39: below 0.4 % of the object nobody sees the pale marks
    "pale_misplaced": 0.5,   # share of the result's pale spots where the reference has none
    "pale_gap": 0.01,        # per region: shares this close always pass
    "pale_ratio": (0.5, 2.0),
    "pale_region": 0.03,     # regions under 3 % of the object are skipped
    "pale_marks_max": 0.08,  # over 8 % of pale clouds on the reference, pale is the main pattern
                             # (peeled paint over wood, a two-tone design), not marks: skip 23-24
}
SOFT_EFFECTS = ("dirt", "dust", "stains")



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

def gray(a: np.ndarray) -> np.ndarray:
    return a[..., :3].mean(-1) if a.ndim == 3 else a


def load(folder: Path, channel: str) -> np.ndarray | None:
    path = find_map(folder, channel) if folder else None
    return read_image(path, SIZE) if path else None


def bands(data: np.ndarray, sel: np.ndarray) -> list:
    """Median change between box blurs of 0, 1, 3, 8 and 24 texels, inside sel (x100)."""
    data = data if data.ndim == 3 else data[..., None]
    lv = [data] + [np.stack([box(data[..., c], r) for c in range(data.shape[-1])], -1) for r in (1, 3, 8, 24)]
    return [float(np.median(np.linalg.norm(a - b, axis=-1)[sel]) * 100) for a, b in zip(lv[:-1], lv[1:])]


def normal_xy(n: np.ndarray) -> np.ndarray:
    return n[..., :2] * 2 - 1


def tilt(n: np.ndarray) -> np.ndarray:
    """Local relief: change of the normal against its 3-texel average."""
    xy = normal_xy(n)
    return np.linalg.norm(xy - np.stack([box(xy[..., c], 3) for c in (0, 1)], -1), axis=-1)


def mask(out: Path, name: str) -> np.ndarray | None:
    path = out / "masks" / f"{name}.png"
    return gray(read_image(path, SIZE)) if path.is_file() else None


class Report:
    def __init__(self):
        self.rows = []

    def add(self, rule: str, ok: bool | None, detail: str):
        self.rows.append({"rule": rule, "status": "skip" if ok is None else ("ok" if ok else "FAIL"),
                          "detail": detail})

    def failed(self) -> int:
        return sum(r["status"] == "FAIL" for r in self.rows)


def run(recipe: dict, out: Path, maps: Path | None, ref: Path | None, ref_clean: Path | None = None) -> Report:
    rep = Report()
    o = {c: load(out, c) for c in ("basecolor", "roughness", "metallic", "normal")}
    r = {c: load(ref, c) for c in ("basecolor", "roughness", "metallic", "normal")} if ref else {}
    layers = recipe["layers"]
    parts = [layer for layer in layers if layer.get("effect") == "base"]
    part_sel = {p["name"]: m > 0.5 for p in parts if (m := mask(out, p["name"])) is not None}
    rough_t = load(out, "roughness")
    # Texels a few px from a UV island border carry the bake's padding and seams, and texels
    # under chips and rust carry relief on purpose: the relief checks leave both out.
    clean = np.ones((SIZE, SIZE), bool)
    if maps is not None and (maps / "position.png").is_file():
        clean &= read_image(maps / "position.png", SIZE)[..., :3].sum(-1) > 0  # covered texels only
    if maps is not None and (maps / "island.png").is_file():
        # The bake grows position into the gutter, so only the island ids tell the islands from
        # the padding (rule 49: the brass pot's gutter was 24 % of its texels).
        clean &= island_ids(maps, SIZE) > 0
    covered = clean.copy()
    if maps is not None and (maps / "island_edge.png").is_file():
        clean &= gray(read_image(maps / "island_edge.png", SIZE)) < 0.94
    for layer in layers:
        if layer.get("effect") in DAMAGE_EFFECTS and (m := mask(out, layer["name"])) is not None:
            clean &= box(m, 6) < 0.005

    # 0. Every part of the brief gets its base layer (gaming console, 19/12: a part named
    #    "chrome" was read as the class chrome and its layer covered no texel, so the chrome logo
    #    came out as the plastic under it).
    for p in parts:
        if (m := mask(out, p["name"])) is not None:
            rep.add("every part gets its base layer", bool((m > 0.5).any()),
                    f"{p['name']}: {float((m > 0.5).mean() * 100):.2f} % of the texels")

    # 1. No flat-white or empty maps (a broken download or a failed bake reads as wrong lighting).
    for c, data in list(o.items()) + [(f"ref {c}", d) for c, d in r.items()]:
        if data is None or c.endswith("normal") or c.endswith("basecolor"):
            continue
        g = gray(data)
        rep.add("no flat-white maps", not (g.min() > 0.98), f"{c} min {g.min():.2f}")

    # 2. Scratches, wear, dirt, dust, stains and fade carry no relief (feedback 14/12 morning).
    micro = recipe.get("microsurface", {}).get("effects", {})
    lib = json.loads((Path(__file__).resolve().parent.parent / "library/microsurface.json").read_text())["effects"]
    for eff in FILM_EFFECTS:
        relief = micro.get(eff, lib.get(eff, {}).get("relief", 0))
        rep.add("films have no relief (recipe)", relief == 0, f"{eff} relief {relief}")
    if o["normal"] is not None:
        t = tilt(o["normal"])
        flat = clean
        if maps is not None and (maps / "curvature.png").is_file():
            # Edge wear and bare folds sit on the bevels, which tilt by geometry: compare on flat texels.
            bent = (np.abs(gray(read_image(maps / "curvature.png", SIZE)) - 0.5) >= 0.06).astype(np.float32)
            flat = clean & (box(bent, 6) < 0.01)
        def raised(layer):
            # A layer that carries its own relief on purpose (caked mud: a fill height off 0.5 or
            # a detail with height) is not a film; its texels say nothing about a film over them.
            fill = layer.get("fill") or {}
            details = layer.get("detail") or []
            details = details if isinstance(details, list) else [details]
            return (isinstance(fill, dict) and abs(float(fill.get("height", 0.5)) - 0.5) > 1e-3) or \
                any(float(d.get("height", 0)) > 0 for d in details if isinstance(d, dict))
        relief_cover = None
        for layer in layers:
            if layer.get("effect") == "base" or not raised(layer):
                continue
            m = mask(out, layer["name"])
            if m is not None:
                relief_cover = m if relief_cover is None else np.maximum(relief_cover, m)
        for layer in layers:
            if layer.get("effect") not in FILM_EFFECTS or "decal" in layer or layer.get("height_blend"):
                # A height-blended film sits in the low parts of the relief on purpose (grime in
                # the wood pores): its texels are the relief's, the layer adds none.
                continue
            m = mask(out, layer["name"])
            if m is None or (m > 0.5).sum() < 500:
                continue
            free = flat if raised(layer) or relief_cover is None else flat & (box(relief_cover, 8) < 0.01)
            inside, near = (m > 0.5) & free, (m < 0.05) & (box(m, 8) > 0.05) & free
            if near.sum() < 500 or inside.sum() < 500:
                continue
            ti, tn = float(np.median(t[inside])) * 100, float(np.median(t[near])) * 100
            ok = ti <= tn * LIMITS["film_relief"] + LIMITS["film_floor"]
            rep.add("films have no relief (maps)", ok, f"{layer['name']}: tilt inside {ti:.2f}, around {tn:.2f} (x100)")

    # 3. Crisp detail, not blur: no per-texel color noise, relief at 1 texel, not 2-8 (15/12).
    scanned = {p["name"] for p in parts if "textures" in p}
    for name, sel in part_sel.items():
        if sel.sum() < 4000:
            continue
        if name in scanned and r.get("basecolor") is None:
            # A scanned base (the crate's boards, its rusty brackets) carries the photo's own grain
            # and relief: 1-texel color and 2-8 texel bumps there are measured wood and rust, not
            # the procedural salt-and-pepper or orange peel these two checks are for.
            rep.add("no per-texel color noise", None, f"{name}: scanned base, its grain is the scan's")
            continue
        cb = bands(o["basecolor"][..., :3], sel)
        lim = max(LIMITS["color_texel"], LIMITS["color_texel_ref"] * bands(r["basecolor"][..., :3], sel)[0]) \
            if r.get("basecolor") is not None else LIMITS["color_texel"]
        rep.add("no per-texel color noise", cb[0] <= lim, f"{name}: basecolor 1-texel {cb[0]:.2f} (limit {lim:.2f})")
        if o["normal"] is not None and (sel & clean).sum() > 2000:
            sel = sel & clean
            nb = bands(normal_xy(o["normal"]), sel)
            mid = nb[1] + nb[2]
            if r.get("normal") is not None:
                rb = bands(normal_xy(r["normal"]), sel)
                ok = mid <= max(LIMITS["blob_ref"] * (rb[1] + rb[2]), 0.5)
                rep.add("relief is crisp, not blobs", ok,
                        f"{name}: normal 2-8 texels {mid:.2f} vs ref {rb[1] + rb[2]:.2f} (1-texel {nb[0]:.2f} / {rb[0]:.2f})")
            elif nb[0] > 0.2:
                rep.add("relief is crisp, not blobs", mid <= LIMITS["blob_ratio"] * nb[0] * 2,
                        f"{name}: normal 1-texel {nb[0]:.2f}, 2-8 {mid:.2f}")

    # 4. Metal parts stay metal (cart hubcaps came out brown under dirt, 15/12). With a reference
    #    metallic map, check 14 decides instead: old steel sheet is oxidised, not metal (rack, 15/12).
    ref_metal_ok = r.get("metallic") is not None and not gray(r["metallic"]).min() > 0.98
    if o["metallic"] is not None and not ref_metal_ok:
        for p in parts:
            if p.get("class") == "metal" or p.get("material", "").startswith(("steel_bare", "aluminum", "brass", "copper", "chrome")):
                sel = part_sel.get(p["name"])
                if sel is not None and sel.sum() > 500:
                    v = float(gray(o["metallic"])[sel].mean())
                    rep.add("metal parts stay metal", v >= LIMITS["metal_min"], f"{p['name']}: metallic {v:.2f}")

    # 5. No damage the reference does not show (the TV got rust, 15/12); damage under control.
    wear = recipe.get("wear", {})
    for layer in layers:
        eff = layer.get("effect")
        if eff not in DAMAGE_EFFECTS:
            continue
        m = mask(out, layer["name"])
        if m is None:
            continue
        share = float((m > 0.5).mean() * 100)
        if wear.get(layer["name"]) == "none" or layer.get("opacity", 1) == 0:
            rep.add("no damage the brief does not ask for", share < 0.05, f"{layer['name']} {share:.2f} %")
    if r.get("basecolor") is not None:
        # Bare wood under peeled paint is caramel, not rust: parts whose damage shows wood skip this.
        wood_under = {n for layer in layers if str(layer.get("material", "")).startswith("wood")
                      for n in only_names(layer.get("only"))
                      if layer.get("effect") != "base"}
        for name, sel in part_sel.items():
            if sel.sum() < 4000 or name in wood_under:
                continue
            ro, rr = rust_share(o, sel), rust_share(r, sel)
            rep.add("rust no more than the reference", ro <= LIMITS["damage_ref"] * rr + 1.0,
                    f"{name}: rust-colored {ro:.1f} % vs ref {rr:.1f} %")

    # 6. Rust has relief where there is rust (ammo box rust was flat, 15/12).
    if o["normal"] is not None:
        t = tilt(o["normal"])
        for layer in layers:
            if layer.get("effect") != "rust":
                continue
            m = mask(out, layer["name"])
            if m is None or (m > 0.5).sum() < 2000:
                continue
            inside, near = m > 0.5, (m < 0.05) & (box(m, 12) > 0.05)
            if near.sum() < 500:
                continue
            ratio = float(np.median(t[inside]) / max(np.median(t[near]), 1e-6))
            need, note = LIMITS["rust_relief"], ""
            if r.get("normal") is not None:
                # Rust bloom under intact paint is a flat stain: on the jerrycan's Poly Haven maps
                # the rust flecks have the relief of the paint around them (1.01), while its
                # crusted groove rust has 1.32. Ask for the reference's relief, not more.
                tr = tilt(r["normal"])
                ref_ratio = float(np.median(tr[inside]) / max(np.median(tr[near]), 1e-6))
                need, note = min(need, 0.95 * ref_ratio), f", ref {ref_ratio:.2f}"
            rep.add("rust has relief", ratio >= need, f"{layer['name']}: tilt inside/around {ratio:.2f}{note}")

    # 7. Glass and glossy parts carry roughness-only imperfections, rougher at the edge (TV screen).
    if rough_t is not None and maps is not None and (maps / "island_edge.png").is_file():
        edge = gray(read_image(maps / "island_edge.png", SIZE))
        for p in parts:
            if p.get("class") != "glass":
                continue
            sel = part_sel.get(p["name"])
            if sel is None or sel.sum() < 4000:
                continue
            g = gray(rough_t)
            spread = float(np.percentile(g[sel], 95) - np.percentile(g[sel], 5))
            want_spread = True
            if r.get("roughness") is not None:  # a spotless original (the cart's gauge glass) wants none
                rg = gray(r["roughness"])
                want_spread = float(np.percentile(rg[sel], 95) - np.percentile(rg[sel], 5)) > 0.04
            if want_spread:
                rep.add("glass has roughness imperfections", spread > 0.04, f"{p['name']}: roughness 5-95 % spread {spread:.3f}")
            e, c = g[sel & (edge > 0.6)], g[sel & (edge < 0.1)]
            if e.size > 200 and c.size > 200:
                want = True
                if r.get("roughness") is not None:
                    rg = gray(r["roughness"])
                    want = rg[sel & (edge > 0.6)].mean() > rg[sel & (edge < 0.1)].mean() + 0.01
                ok = (e.mean() > c.mean() + 0.01) if want else True
                rep.add("glass rougher at the edge (dust)", ok, f"{p['name']}: edge {e.mean():.3f} centre {c.mean():.3f}")

    # 8. Grime where the reference has it, not a generic band (LPG shoulder grime, 15/12).
    if r.get("basecolor") is not None and maps is not None and (maps / "position.png").is_file():
        pos = read_image(maps / "position.png", SIZE)[..., 1]
        for name, sel in part_sel.items():
            if sel.sum() < 0.05 * SIZE * SIZE:  # small parts give noisy height profiles
                continue
            if (sel & covered).sum() >= 0.05 * SIZE * SIZE:
                sel = sel & covered  # the islands, not the padding (rule 49)
            po, pr = dark_profile(o["basecolor"], sel, pos), dark_profile(r["basecolor"], sel, pos)
            ok = np.isfinite(po) & np.isfinite(pr)
            if ok.sum() < 4 or np.std(pr[ok]) < 1.5:  # no clear grime structure in the reference
                continue
            corr = float(np.corrcoef(po[ok], pr[ok])[0, 1])
            rep.add("grime placed like the reference", corr >= LIMITS["grime_corr"], f"{name}: height profile r={corr:.2f}")

    # 9. Color like the reference, per part (ammo box color, 15/12).
    if r.get("basecolor") is not None:
        lo = srgb_to_lab(o["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)
        lr = srgb_to_lab(r["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)
        for name, sel in part_sel.items():
            if sel.sum() < 4000:
                continue
            if (sel & covered).sum() >= 4000:
                sel = sel & covered  # the islands, not the padding (rule 49)
            de = float(np.linalg.norm(np.median(lo[sel], 0) - np.median(lr[sel], 0)))
            rep.add("part color like the reference", de <= LIMITS["part_de"], f"{name}: median dE {de:.1f}")

    # 10. Roughness per part like the reference, level and spread (fire alarm lever: 0.35 and
    #     blotchy where the original is an even 0.14, 15/12).
    if r.get("roughness") is not None and rough_t is not None:
        go, gr = gray(rough_t), gray(r["roughness"])
        for name, sel in part_sel.items():
            sel = sel & clean
            if sel.sum() < 4000:
                continue
            qo, qr = np.percentile(go[sel], [10, 50, 90]), np.percentile(gr[sel], [10, 50, 90])
            rep.add("roughness level like the reference", abs(qo[1] - qr[1]) <= LIMITS["rough_median"],
                    f"{name}: median {qo[1]:.2f} vs ref {qr[1]:.2f}")
            so, sr = qo[2] - qo[0], qr[2] - qr[0]
            rep.add("roughness spread like the reference", so <= max(LIMITS["rough_spread"] * sr, sr + 0.08),
                    f"{name}: 10-90 % spread {so:.2f} vs ref {sr:.2f}")

    # 11. Every printed mark of the reference is there (the lever's arrow was missing, 15/12).
    if r.get("basecolor") is not None:
        lo = srgb_to_lab(o["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)
        lr = srgb_to_lab(r["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)
        inner = clean
        if maps is not None and (maps / "island_edge.png").is_file():
            inner = clean & (gray(read_image(maps / "island_edge.png", SIZE)) < 0.7)  # not the rim of a neighbour
        for name, sel in part_sel.items():
            sel = sel & inner
            if sel.sum() < 4000:
                continue
            mo, mr = marks_share(lo, sel), marks_share(lr, sel)
            if mr >= 1.0:
                rep.add("printed marks like the reference", mo >= LIMITS["marks_ref"] * mr,
                        f"{name}: marks {mo:.1f} % vs ref {mr:.1f} %")

    # 12. Molded relief is there: bevels and embossed print the original bakes from a high-poly
    #     (the lever's letters and edges were flat, 15/12). bake_mesh_maps --bevel-radius and a
    #     decal "height" give it.
    if o["normal"] is not None and r.get("normal") is not None:
        for name, sel in part_sel.items():
            sel = sel & clean
            if sel.sum() < 4000:
                continue
            nb, rb = bands(normal_xy(o["normal"]), sel), bands(normal_xy(r["normal"]), sel)
            if rb[1] + rb[2] >= 2.0:
                rep.add("molded relief like the reference", nb[1] + nb[2] >= LIMITS["molded_ref"] * (rb[1] + rb[2]),
                        f"{name}: normal 2-8 texels {nb[1] + nb[2]:.2f} vs ref {rb[1] + rb[2]:.2f}")

    # 13. Recess shading is smooth shading, not a stain with grain (alarm recess blotches, 15/12).
    for layer in layers:
        if layer.get("name") == "occlusion":
            rep.add("occlusion is smooth shading (recipe)", layer.get("crisp", 1) == 0, "occlusion crisp 0")
        if is_occlusion_shading(layer) and "fill" in layer:
            # Shading only darkens (gaming console, 19/12): a plain fill of #2b2724 lightened and
            # warmed the black plastic (#161616) in every recess.
            blend = layer.get("blend", "normal")
            mode = blend.get("basecolor", "normal") if isinstance(blend, dict) else blend
            rep.add("shading never lightens (recipe)", mode in ("darken", "multiply"),
                    f"{layer['name']}: basecolor blend {mode}")

    # 14. Metallic per part like the reference (rack, 15/12): the photo-only version made the
    #     oxidised steel shelves fully metallic (they read white and blue in the render, the
    #     original is 0.05-0.15) and left out the bare steel along the frame's edges and bolts
    #     (16 % of the painted frame is metal in the original). Median, and the share of metal texels.
    if ref_metal_ok and o["metallic"] is not None:
        mo, mr = gray(o["metallic"]), gray(r["metallic"])
        for name, sel in part_sel.items():
            sel = sel & covered
            if sel.sum() < 4000:
                continue
            a, b = float(np.median(mo[sel])), float(np.median(mr[sel]))
            rep.add("metallic like the reference", abs(a - b) <= LIMITS["metal_median"],
                    f"{name}: median {a:.2f} vs ref {b:.2f}")
            a, b = float((mo[sel] > 0.5).mean()), float((mr[sel] > 0.5).mean())
            rep.add("bare metal share like the reference", abs(a - b) <= max(LIMITS["metal_share"], 0.5 * b),
                    f"{name}: {a * 100:.0f} % metal texels vs ref {b * 100:.0f} %")
        # 14b. Bright metal stays bright (gaming console, 19/12): one swatch for every metallic
        #      texel averaged the polished chrome logo (#eeeeed) with the dark metal around the
        #      ports, and the logo rendered as dull grey. The light end of each metal part (90th
        #      percentile L*) must match the reference's. Small inlays count: from 2000 texels.
        if o["basecolor"] is not None and r.get("basecolor") is not None:
            lo = srgb_to_lab(o["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
            lr = srgb_to_lab(r["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
            for name, sel in part_sel.items():
                sel = sel & covered & (mr > 0.5)
                if sel.sum() < 2000:
                    continue
                a, b = float(np.percentile(lo[sel], 90)), float(np.percentile(lr[sel], 90))
                rep.add("bright metal like the reference", abs(a - b) <= LIMITS["metal_light"],
                        f"{name}: light end L* {a:.0f} vs ref {b:.0f} (90th percentile of its metal texels)")

    # 15. Eye rest (16/12): detail gathers at edges, cavities and contact zones and leaves calm
    #     areas; the same noise everywhere reads as generated. Local detail energy (fine color and
    #     roughness change, averaged over ~40 texels) must vary across each part.
    if o["basecolor"] is not None and o["roughness"] is not None:
        def density(bc, rough):
            lum = srgb_to_lab(bc[..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
            rg = gray(rough)
            return box(np.abs(lum - box(lum, 2)) + 100 * np.abs(rg - box(rg, 2)), 20)
        eo = density(o["basecolor"], o["roughness"])
        er = density(r["basecolor"], r["roughness"]) if r.get("basecolor") is not None and r.get("roughness") is not None else None
        for name, sel in part_sel.items():
            sel = sel & clean
            if sel.sum() < 20000:
                continue
            cv = float(np.std(eo[sel]) / max(np.mean(eo[sel]), 1e-6))
            if er is not None:
                cr = float(np.std(er[sel]) / max(np.mean(er[sel]), 1e-6))
                need = min(LIMITS["rest_ref"] * cr, 0.45)
                rep.add("eye rest: detail varies like the reference", cv >= need,
                        f"{name}: detail variation {cv:.2f} vs ref {cr:.2f}")
            else:
                rep.add("eye rest: detail varies across the part", cv >= LIMITS["rest_cv"],
                        f"{name}: detail variation {cv:.2f} (min {LIMITS['rest_cv']})")

    # 16-17. Edge wear is thin, broken and subtle (16/12: "always too marked", "a uniform line with
    #     no breakup"). On the convex edges the wear must leave gaps and vary along its length,
    #     and the color jump from face to edge stays small.
    curv = None
    if maps is not None and (maps / "curvature.png").is_file():
        curv = gray(read_image(maps / "curvature.png", SIZE))
    if curv is not None:
        for layer in layers:
            if not str(layer.get("name", "")).startswith("edge_wear") or (m := mask(out, layer["name"])) is None:
                continue
            only = only_names(layer.get("only")) or list(part_sel)
            where = np.zeros_like(covered)
            for part in only:
                if part in part_sel:
                    where |= part_sel[part]
            edge = covered & where & (curv > 0.6)  # every convex edge of the parts this layer is for
            if edge.sum() < 500:
                continue
            # Crisp transitions dither the mask (0 or full per texel), so the strength along the
            # edge is its local density: the mask averaged over a few texels.
            peak = max(float(m.max()), 1e-6)
            vals = box(m, 3)[edge] / peak
            gaps = float((vals < 0.05).mean())
            on = vals[vals >= 0.05]
            cv = float(np.std(on) / max(np.mean(on), 1e-6)) if on.size else 0.0
            rep.add("edge wear has gaps", gaps >= LIMITS["edge_gaps"],
                    f"{layer['name']}: {gaps * 100:.0f} % of its edges bare of wear (min {LIMITS['edge_gaps'] * 100:.0f} %)")
            rep.add("edge wear varies along the edge", cv >= LIMITS["edge_cv"],
                    f"{layer['name']}: variation {cv:.2f} (min {LIMITS['edge_cv']})")
        if o["basecolor"] is not None:
            lo = srgb_to_lab(o["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
            lr = (srgb_to_lab(r["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
                  if r.get("basecolor") is not None else None)
            edge_all = covered & (curv > 0.6)
            face_all = clean & (np.abs(curv - 0.5) < 0.04)
            for name, sel in part_sel.items():
                e, f = sel & edge_all, sel & face_all
                if e.sum() < 800 or f.sum() < 4000:
                    continue
                co = float(np.median(np.abs(lo[e] - np.median(lo[f]))))
                if lr is not None:
                    cr = float(np.median(np.abs(lr[e] - np.median(lr[f]))))
                    rep.add("edge contrast like the reference", co <= max(LIMITS["edge_contrast_ref"] * cr + 1.0, 2.0),
                            f"{name}: face to edge {co:.1f} L* vs ref {cr:.1f}")
                elif name in scanned:
                    # A scanned base varies by itself (grain, knots): its faces already sit a few L*
                    # from their own median, so the edges may sit that far on top of the limit.
                    spread = float(np.median(np.abs(lo[f] - np.median(lo[f]))))
                    rep.add("edge contrast is subtle", co <= LIMITS["edge_contrast"] + spread,
                            f"{name}: face to edge {co:.1f} L* (max {LIMITS['edge_contrast']:.1f} + scan spread {spread:.1f})")
                else:
                    rep.add("edge contrast is subtle", co <= LIMITS["edge_contrast"],
                            f"{name}: face to edge {co:.1f} L* (max {LIMITS['edge_contrast']})")

    # 18. Dirt on upward faces settles at the rims and corners; the middle, where things are put
    #     down and slid, stays cleaner (16/12: random dark clouds on the rack's shelf tops).
    if maps is not None and o["basecolor"] is not None and (maps / "island_edge.png").is_file() \
            and (maps / "world_space_normals.png").is_file():
        up = read_image(maps / "world_space_normals.png", SIZE)[..., 1] > 0.9
        border = gray(read_image(maps / "island_edge.png", SIZE))
        lo = srgb_to_lab(o["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
        lr = (srgb_to_lab(r["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
              if r.get("basecolor") is not None else None)
        for name, sel in part_sel.items():
            rim, mid = sel & covered & up & (border > 0.35) & (border < 0.9), sel & covered & up & (border < 0.05)
            if rim.sum() < 3000 or mid.sum() < 20000:
                continue
            do = float(np.median(lo[rim]) - np.median(lo[mid]))
            if lr is not None:
                dr = float(np.median(lr[rim]) - np.median(lr[mid]))
                ok = do <= dr / 3.0 + 1.0 if dr < -3.0 else do <= dr + 4.0
                rep.add("dirt on top faces placed like the reference", ok,
                        f"{name}: rim minus middle {do:+.1f} L* vs ref {dr:+.1f}")
            else:
                rep.add("dirt on top faces at the rims, not the middle", do <= 1.0,
                        f"{name}: rim minus middle {do:+.1f} L* (rim darker or equal)")

    # 19-20. Dirt fades out with detail (17/12, training round 1: "dirt masks are too hard, they
    #     should often be softer, but that does not mean blurring them; if you blur, the detail
    #     has to come back"). For every dirt, dust and stain mask: how many texels from its core
    #     (mask > half its peak) until the mean drops under 0.1, and how much fine detail is left
    #     in that fade. With --ref-clean (the clean version of a dirty reference) both are
    #     compared to the reference's dirt; otherwise to limits measured on Poly Haven props.
    island = None
    if maps is not None and (maps / "island.png").is_file():
        island = read_image(maps / "island.png", SIZE)[..., :3]
    if island is not None:
        step = SIZE // 1024
        ids = np.round(island[::step, ::step] * 255).astype(np.int64)
        ids = ids[..., 0] * 65536 + ids[..., 1] * 256 + ids[..., 2]
        fade_ref = detail_ref = None
        if ref is not None and ref_clean is not None and r.get("basecolor") is not None \
                and (clean_bc := load(ref_clean, "basecolor")) is not None:
            amount = np.abs(r["basecolor"][..., :3] - clean_bc[..., :3]).mean(-1)
            amount = amount[:SIZE // step * step, :SIZE // step * step].reshape(
                SIZE // step, step, SIZE // step, step).mean((1, 3))
            dirty = (ids > 0) & (amount > 8 / 255)
            if dirty.sum() > 500:
                amount = np.clip(amount / np.percentile(amount[dirty], 90), 0.0, 1.0)
                prof, dist = fade_profile(amount, ids)
                fade_ref = fade_length(prof) * step
                detail_ref = band_detail(amount, dist, fade_ref / step)
        need_fade = max(LIMITS["dirt_fade"], LIMITS["dirt_fade_ref"] * fade_ref) if fade_ref else LIMITS["dirt_fade"]
        need_detail = max(LIMITS["dirt_detail"], LIMITS["dirt_detail_ref"] * detail_ref) if detail_ref else LIMITS["dirt_detail"]
        for layer in layers:
            if layer.get("edge") == "crisp" and not crisp_areas(mask(out, layer["name"])):
                continue  # dots and short marks keep a crisp outline (rule 37)
            if is_occlusion_shading(layer):
                continue  # baked recess shading, not a drawn dirt mask (rule 41); check 25 holds its edges
            if vtd_regions.layer_effect(layer) not in SOFT_EFFECTS \
                    or layer.get("height_blend") or uses_source(layer.get("mask"), ("crease",)):
                # A height blend draws its outline from the relief (pores, treads), not a mask edge;
                # a crease line is thin on purpose and checks 21-22 judge it instead.
                continue
            if (m := mask(out, layer["name"])) is None:
                continue
            m = m[:SIZE // step * step, :SIZE // step * step].reshape(SIZE // step, step, SIZE // step, step).mean((1, 3))
            if not (ids > 0).any():
                break
            top = float(np.percentile(m[ids > 0], 99.5))
            if top < 0.1:
                continue
            m = np.clip(m / top, 0.0, 1.0)
            if ((m > 0.5) & (ids > 0)).sum() < 100:
                continue
            prof, dist = fade_profile(m, ids)
            fade = fade_length(prof) * step
            detail = band_detail(m, dist, fade / step)
            ref_note = f" vs ref {fade_ref:.0f}" if fade_ref else ""
            rep.add("dirt fades out, not cut", fade >= need_fade,
                    f"{layer['name']}: fade {fade:.0f} px{ref_note} (min {need_fade:.0f}; \"edge\": \"crisp\" for dots and marks)")
            if fade >= need_fade:
                ref_note = f" vs ref {detail_ref:.2f}" if detail_ref else ""
                rep.add("soft dirt keeps its detail", detail >= need_detail,
                        f"{layer['name']}: detail in the fade {detail:.2f}{ref_note} (min {need_detail:.2f}; a plain blur is < 0.08)")

    # 21-22. Cavity dirt traces the creases (18/12, jerrycan: "the cavity dirt is placed wrong and
    #     far too marked; on the original it is much softer and correctly placed", with the lines
    #     drawn in red along the foot of each stamped groove and the square's outline). The crease
    #     lines come from the "crease" mask source. 21: a cavity layer that collects in the
    #     grooves must sit on those lines, not fill the groove floor around them. 22 (--ref): the
    #     basecolor darkens on the lines about as much as the reference's does.
    lines = crease_lines(recipe, out, maps) if maps is not None else None
    if lines is not None:
        near = dilate(lines, 6)
        ring = dilate(lines, 24) & ~near & covered
        for layer in layers:
            if vtd_regions.layer_effect(layer) not in SOFT_EFFECTS + ("rust",) or layer.get("height_blend"):
                continue
            if is_occlusion_shading(layer):
                # Rule 16: recess shading is not dirt (the AO occlusion layer, which rule 38 keeps
                # at 0.2-0.35, and the dark inside of vents). On a mesh of narrow vents and ports
                # (gaming console, 19/12) it fills every slot wall to wall by design; check 22
                # below still holds how much the creases darken against the reference.
                continue
            if not uses_source(layer.get("mask"), ("map:curvature", "map:ambient_occlusion", "crease")):
                continue
            if uses_source(layer.get("mask"), ("map:ambient_occlusion_far",)) and not uses_source(
                    layer.get("mask"), ("map:curvature", "crease")):
                continue  # a whole-face zone (the inside of a vessel, rule 49), not cavity dirt
            if (m := mask(out, layer["name"])) is None:
                continue
            a, b = float(m[near].mean()), float(m[ring].mean())
            if a < LIMITS["crease_min"]:
                continue  # next to nothing on the creases: this layer is not about the cavities
            rep.add("cavity dirt traces the creases", b / a <= LIMITS["crease_fill"],
                    f"{layer['name']}: groove floor {b / a:.2f} of the crease line (max {LIMITS['crease_fill']}; "
                    "use the \"crease\" source, not blurred curvature or AO)")
        if ref is not None and o["basecolor"] is not None and r.get("basecolor") is not None:
            def darkening(bc):
                lum = gray(bc)
                return 1.0 - float(lum[near & covered].mean()) / max(float(lum[ring].mean()), 1e-4)
            dr, do = darkening(r["basecolor"]), darkening(o["basecolor"])
            if dr >= LIMITS["crease_dark_min"]:
                low, high = LIMITS["crease_dark"]
                rep.add("crease dirt as faint as the reference", low * dr <= do <= high * dr,
                        f"darker on the crease lines by {do * 100:.1f} % vs ref {dr * 100:.1f} % "
                        f"({low}-{high}x; less = dirt off the creases, more = too marked)")

    # 23-24. Pale spots as many and where the reference has them (18/12, jerrycan: "you added many
    #     more white, pale spots than the original, and placed completely wrong"). Measured with
    #     tools/vtd_compare.py on the basecolor in UV: small crisp flecks and large soft clouds,
    #     per region of the bake (creases, edges and rims, cavities, open panels).
    if ref is not None and maps is not None and (maps / "position.png").is_file() \
            and o["basecolor"] is not None and r.get("basecolor") is not None:
        import vtd_compare as vc
        m = vc.measure_maps(out, ref, maps, out / "work", recipe)
        main = m["places"].get("pale_cloud")
        if main is not None and main["share_ref"] > LIMITS["pale_marks_max"]:
            m = {"places": {}, "fs": {}}  # pale areas are the reference's main pattern, not marks
        for kind in ("pale_cloud", "pale_fleck"):
            p = m["places"].get(kind)
            if p is None or p["share_res"] < LIMITS["pale_min"]:
                continue
            rep.add("pale spots where the reference has them", p["misplaced"] <= LIMITS["pale_misplaced"],
                    f"{vc.KIND_TEXT[kind]}: {p['misplaced']:.0%} of them where the reference has none "
                    f"(max {LIMITS['pale_misplaced']:.0%}); result {p['share_res']:.1%}, ref {p['share_ref']:.1%}")
        for region, f in m["fs"].items():
            g = m["rs"].get(region)
            if g is None or f["area"] < LIMITS["pale_region"] * sum(v["area"] for v in m["fs"].values()):
                continue
            for kind in ("pale_cloud", "pale_fleck"):
                a, b = g[kind], f[kind]
                if abs(a - b) <= LIMITS["pale_gap"]:
                    continue
                ratio = (a + vc.EPS) / (b + vc.EPS)
                low, high = LIMITS["pale_ratio"]
                rep.add("as many pale spots as the reference", low <= ratio <= high,
                        f"{region}: {vc.KIND_TEXT[kind]} {a:.1%} vs ref {b:.1%} ({ratio:.1f}x, {low}-{high}x)")

    # 25. No hard edge where the reference is soft (gaming console, 20/12: "the dirt mask is far
    #     too hard, I have said it many times"). Inside every UV island (3 texels from its border),
    #     a one-texel step in color (6 L*) or roughness (0.12) counts as hard. A hard texel whose
    #     reference shows no step within 3 texels (3 L*, 0.06) is an edge VTD drew and the original
    #     does not have: a binary dirt mask, or a part split through dirt. Per island of 2000
    #     texels or more, at most 1 % of the texels may be such edges. The console's compartment
    #     wall had 2.3 %, its jagged outline from a part split through dirt.
    if ref is not None and maps is not None and (maps / "island.png").is_file():
        ids = island_ids(maps, SIZE)
        inner = ids > 0
        for ax in (0, 1):
            for shift in (1, -1, 2, -2, 3, -3):
                inner &= ids == np.roll(ids, shift, ax)

        def step(a):
            out_ = np.zeros_like(a)
            for ax in (0, 1):
                out_ = np.maximum(out_, np.abs(a - np.roll(a, 1, ax)))
            return out_

        drawn = np.zeros((SIZE, SIZE), bool)
        if o["basecolor"] is not None and r.get("basecolor") is not None:
            lab = lambda bc: srgb_to_lab(bc[..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
            so, sr = step(lab(o["basecolor"])), step(lab(r["basecolor"]))
            drawn |= (so > LIMITS["hard_L"]) & ~(box((sr > LIMITS["hard_L"] / 2).astype(np.float32), 3) > 0)
        if o["roughness"] is not None and r.get("roughness") is not None:
            so, sr = step(gray(o["roughness"])), step(gray(r["roughness"]))
            drawn |= (so > LIMITS["hard_rough"]) & ~(box((sr > LIMITS["hard_rough"] / 2).astype(np.float32), 3) > 0)
        drawn &= inner
        # Dots and short marks drawn crisp on purpose (scratches, flecks, vent holes; "edge":
        # "crisp" and no solid areas) are judged by the spot checks, not here.
        for layer in layers:
            if layer.get("edge") == "crisp" and (m := mask(out, layer["name"])) is not None and not crisp_areas(m):
                drawn &= ~(box((m > 0.5).astype(np.float32), 2) > 0)
            # A library material's own crisp marks (flecks, scratches), saved by --save-masks as
            # <layer>.marks.png: dots and marks, judged by the spot checks (rule 48).
            if (m := mask(out, layer["name"] + ".marks")) is not None:
                drawn &= ~(box((m > 0.25).astype(np.float32), 2) > 0)
        area = np.bincount(ids.ravel(), minlength=int(ids.max()) + 1)
        count = np.bincount(ids[drawn].ravel(), minlength=len(area))
        share = count / np.maximum(area, 1)
        big = np.nonzero(area >= 2000)[0]
        big = big[big > 0]
        worst = big[np.argsort(-share[big])][:3]
        bad = [int(i) for i in big if share[i] > LIMITS["hard_drawn"]]
        detail = ", ".join(f"island {int(i)}: {share[i] * 100:.1f} %" for i in worst)
        rep.add("no hard edge where the reference is soft", not bad,
                f"{len(bad)} islands over {LIMITS['hard_drawn'] * 100:.0f} % ({detail})")
    # 26. UV padding follows the part (rule 48, brass pot, 20/12). The gutter around a non-metal
    #     part's islands carries that part, not the metal of the part next to it: a brass gutter
    #     round the wooden knob bleeds metal into the knob's edges once the texture is filtered.
    if maps is not None and (maps / "island.png").is_file() and o["metallic"] is not None:
        isl_in = island_ids(maps, SIZE) > 0
        met = gray(o["metallic"])
        for name, sel in part_sel.items():
            own = sel & isl_in
            if own.sum() < 500 or float(met[own].mean()) >= 0.3:
                continue
            others = np.zeros_like(own)
            for other, osel in part_sel.items():
                if other != name:
                    others |= osel & isl_in
            ring = dilate(own, 3) & ~isl_in & ~dilate(others, 4)
            if ring.sum() < 50:
                continue
            gm = float(met[ring].mean())
            rep.add("UV padding follows the part", gm < 0.3,
                    f"{name}: metallic {gm:.2f} in its gutter (non-metal part; vtd_prop pads the parts, rule 48)")

    # 27. Inside faces age apart from the outside, like the reference (rule 49, brass pot: the
    #     inside walls, floor and lid underside are 15-20 L* darker than the polished outside;
    #     VTD drew the same tarnish everywhere). ambient_occlusion_far (bake --ao-far) is 0 inside.
    if ref is not None and maps is not None and (maps / "ambient_occlusion_far.png").is_file() \
            and o["basecolor"] is not None and r.get("basecolor") is not None:
        far = gray(read_image(maps / "ambient_occlusion_far.png", SIZE))
        lo = srgb_to_lab(o["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
        lr = srgb_to_lab(r["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
        for name, sel in part_sel.items():
            inside, outside = sel & covered & (far < 0.25), sel & covered & (far > 0.75)
            if inside.sum() < 2000 or outside.sum() < 2000:
                continue
            d_res = float(np.median(lo[outside]) - np.median(lo[inside]))
            d_ref = float(np.median(lr[outside]) - np.median(lr[inside]))
            rep.add("inside ages apart from the outside", abs(d_res - d_ref) <= LIMITS["inside_dL"],
                    f"{name}: outside minus inside {d_res:+.1f} L* vs ref {d_ref:+.1f} (max off {LIMITS['inside_dL']})")
    # 28. Marks run the way the reference's run (rule 50, ceramic pot: VTD drew vertical glaze
    #     drips down the neck as dark columns, where the original's neck carries horizontal
    #     throwing rings and a dark pooled ring at its foot). For every part on walls (not a flat
    #     top or bottom), the share of the color detail's gradient that points up the object:
    #     horizontal rings and bands give a high share, vertical runs and drips a low one.
    if ref is not None and maps is not None and (maps / "position.png").is_file() \
            and (maps / "world_space_normals.png").is_file() \
            and o["basecolor"] is not None and r.get("basecolor") is not None:
        info = maps / "mesh_info.json"
        extent = np.asarray(json.loads(info.read_text())["bbox_size_m"], np.float32) if info.is_file() \
            else np.ones(3, np.float32)
        pos = read_image(maps / "position.png", SIZE)[..., :3] * extent
        n_up = read_image(maps / "world_space_normals.png", SIZE)[..., 1] * 2.0 - 1.0
        inner = covered & (box(covered.astype(np.float32), 4) > 0.999)
        lo = srgb_to_lab(o["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
        lr = srgb_to_lab(r["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
        for name, sel in part_sel.items():
            part = sel & inner
            if part.sum() < 20000 or float(np.mean(np.abs(n_up[part]))) > 0.7:
                continue
            v_res, v_ref = streak_direction(lo, pos, part), streak_direction(lr, pos, part)
            if v_ref is None or v_res is None:
                continue
            rep.add("marks run like the reference's", abs(v_res - v_ref) <= LIMITS["streak_dir"],
                    f"{name}: {v_res:.2f} of the color detail's gradient points up vs ref {v_ref:.2f} "
                    f"(high = horizontal rings and bands, low = vertical runs; max off {LIMITS['streak_dir']})")
    # 29. The fine detail is drawn, not blurred away (rule 51, cardboard box: the old cardboard
    #     material put its variation in big soft clouds and long streaks, L* std under 9 texels
    #     1.8 against 3.6 on the scanned kraft, and the render read as a smeared, dirty board;
    #     Vini, 17/12: "no blur: gradients and noise"). Per part, the high-passed L* (9-texel box)
    #     of the result keeps at least fine_detail of the reference's, where the reference has some.
    if ref is not None and o["basecolor"] is not None and r.get("basecolor") is not None:
        inner = covered & (box(covered.astype(np.float32), 6) > 0.999)
        lo = srgb_to_lab(o["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
        lr = srgb_to_lab(r["basecolor"][..., :3].reshape(-1, 3)).reshape(SIZE, SIZE, 3)[..., 0]
        for name, sel in part_sel.items():
            part = sel & inner
            part = part & (box(part.astype(np.float32), 4) > 0.999)
            if part.sum() < 10000:  # thin slits and dots: too few inner texels for a stable spread
                continue
            f_res, f_ref = fine_detail(lo, part), fine_detail(lr, part)
            if f_ref < 0.8:
                continue
            rep.add("fine detail drawn, not blurred", f_res >= LIMITS["fine_detail"] * f_ref,
                    f"{name}: color detail under 9 texels {f_res:.2f} L* vs ref {f_ref:.2f} "
                    f"(min {LIMITS['fine_detail']:.1f}x; soft clouds and blur lose it)")
    # 30. Gloss follows exposure (rule 52, Poly Haven Ottoman_01: the leather is satin, 0.40, on
    #     the faces that are seen, sat on and wiped, and matte, 0.74, in the gaps between the tiers
    #     and under the overhangs, which nobody reaches; one roughness for all, the plastic
    #     stand-in's 0.40, was 0.34 off in the gaps). Per part, the median roughness of sheltered
    #     texels (baked AO under 0.5) minus that of open texels (AO over 0.85) within
    #     sheltered_gloss of the reference's, where the part has enough of both.
    if ref is not None and maps is not None and o["roughness"] is not None and r.get("roughness") is not None \
            and (maps / "ambient_occlusion.png").is_file():
        ao = gray(read_image(maps / "ambient_occlusion.png", SIZE))
        inner = covered & (box(covered.astype(np.float32), 3) > 0.999)
        ro, rr = gray(o["roughness"]), gray(r["roughness"])
        for name, sel in part_sel.items():
            d_res, d_ref = sheltered_gloss(ro, ao, sel & inner), sheltered_gloss(rr, ao, sel & inner)
            if d_res is None or d_ref is None:
                continue
            rep.add("gloss follows exposure like the reference", abs(d_res - d_ref) <= LIMITS["sheltered_gloss"],
                    f"{name}: sheltered minus open roughness {d_res:+.2f} vs ref {d_ref:+.2f} "
                    f"(max off {LIMITS['sheltered_gloss']})")
    return rep


def sheltered_gloss(rough: np.ndarray, ao: np.ndarray, sel: np.ndarray, min_texels: int = 20000) -> float | None:
    """Median roughness of the sheltered texels of sel (baked AO under 0.5) minus that of its open
    texels (AO over 0.85); None when either has fewer than min_texels (check 30, rule 52)."""
    shel, open_ = sel & (ao < 0.5), sel & (ao > 0.85)
    if shel.sum() < min_texels or open_.sum() < min_texels:
        return None
    return float(np.median(rough[shel]) - np.median(rough[open_]))


def fine_detail(lab_l: np.ndarray, sel: np.ndarray, radius: int = 4) -> float:
    """Standard deviation of L* minus its (2 * radius + 1)-texel box mean on the texels of sel:
    the color detail at the scale of paper fibre, grain and flecks."""
    hp = lab_l - box(lab_l, radius)
    return float(hp[sel].std())


def streak_direction(lab_l: np.ndarray, pos: np.ndarray, sel: np.ndarray, radius: int = 8) -> float | None:
    """Share of the color detail's gradient energy that points along the object's up axis, on
    the texels of sel: the UV gradient of the high-passed L* (8 px), carried into 3D through the
    position map's UV derivatives. Horizontal rings and bands give a high share, vertical runs
    and drips a low one. None when the part has too little detail to judge."""
    hp = lab_l - box(lab_l, radius)
    gy, gx = np.gradient(hp)
    py, px = np.gradient(pos, axis=(0, 1))
    # the UV step along the gradient, in meters: gx * dP/du + gy * dP/dv
    d3 = px * gx[..., None] + py * gy[..., None]
    mag = np.sqrt((d3 ** 2).sum(-1)) + 1e-9
    up = np.abs(d3[..., 1]) / mag
    w = gx ** 2 + gy ** 2
    w = np.where(sel, w, 0.0)
    if float(w.sum()) <= 1e-6 or float(np.sqrt(w[sel].mean())) < 0.05:
        return None
    return float((w * up ** 2).sum() / w.sum())


def uses_source(spec, names: tuple) -> bool:
    """True if a mask spec (or any nested source or op) reads one of these sources."""
    if isinstance(spec, str):
        return any(spec == n or spec.startswith(n + "_") for n in names)
    if isinstance(spec, list):
        return any(uses_source(s, names) for s in spec)
    if isinstance(spec, dict):
        return any(uses_source(v, names) for k, v in spec.items() if k in ("source", "ops", "mask", "a", "b"))
    return False


def dilate(m: np.ndarray, r: int) -> np.ndarray:
    import layer_composite as lc
    return lc.local_max(m.astype(np.float32), r) > 0.5


def crease_lines(recipe: dict, out: Path, maps: Path) -> np.ndarray | None:
    """1-px crease lines of the bake (the "crease" mask source), or None without a curvature map."""
    if not (maps / "curvature.png").is_file() or not (maps / "island.png").is_file():
        return None
    import layer_composite as lc
    rec = dict(recipe, maps=str(Path(maps).resolve()))
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    lc.log = lambda *a, **k: None  # quiet: the check prints its own table
    ctx, _ = lc.build_context(rec, out, work, SIZE)
    lines = ctx.crease({"width": 1}) > 0.5
    return lines if lines.sum() >= LIMITS["crease_texels"] else None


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


def rust_share(maps: dict, sel: np.ndarray) -> float:
    """% of the part in rust colors: orange-brown, saturated, not too light."""
    bc = maps["basecolor"][..., :3][sel]
    lab = srgb_to_lab(bc)
    hue = np.degrees(np.arctan2(lab[:, 2], lab[:, 1]))
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    rust = (hue > 35) & (hue < 75) & (chroma > 18) & (lab[:, 0] > 15) & (lab[:, 0] < 60)
    # A red or brown paint is not rust: only count texels well away from the part's own color.
    rust &= np.linalg.norm(lab - np.median(lab, axis=0), axis=-1) > 15
    return float(rust.mean() * 100)


def dark_profile(bc: np.ndarray, sel: np.ndarray, up: np.ndarray, bins: int = 10):
    """Per height band: how much darker the part is than its own median (L*)."""
    L = srgb_to_lab(bc[..., :3][sel])[:, 0]
    h = up[sel]
    med = np.median(L)
    prof = []
    for i in range(bins):
        m = (h >= i / bins) & (h < (i + 1) / bins)
        prof.append(float(np.mean(np.clip(med - L[m], 0, None))) if m.sum() >= 300 else np.nan)
    return np.array(prof)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("recipe", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--maps", type=Path)
    ap.add_argument("--ref", type=Path)
    ap.add_argument("--ref-clean", type=Path, help="clean version of a dirty reference (dirt fade and detail)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    recipe = json.loads(a.recipe.read_text())
    maps = a.maps or (Path(recipe["maps"]) if "maps" in recipe else None)
    rep = run(recipe, a.out, maps, a.ref, a.ref_clean)
    if a.json:
        print(json.dumps(rep.rows, indent=1))
    else:
        for row in rep.rows:
            print(f"{row['status']:<5} {row['rule']:<38} {row['detail']}")
        print(f"\n{rep.failed()} failed of {sum(r['status'] != 'skip' for r in rep.rows)}")
    sys.exit(1 if rep.failed() else 0)


if __name__ == "__main__":
    main()
