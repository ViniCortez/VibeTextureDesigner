#!/usr/bin/env python3
"""vtd_compare: look at a result next to its reference the way an artist does, in several steps.

A score can improve while the result looks worse. This tool makes the differences visible and
measurable before anyone calls a texture done: it lines up the result and the reference, makes
enhanced boards that show what the eye misses at a glance (hue drift, pale and dark spots, the
large shapes of the masks, the fine grain), splits the object into regions and compares, per
region, how much of each kind of mark there is and WHERE it is. It ends with a ranked list of
differences and a verdict. Rule 39 in skills/vtd-texturing/SKILL.md makes it mandatory.

  python3 tools/vtd_compare.py render RES REF --out DIR [--views hero,orbit_300,...]
      Two renders made with the same camera, HDRI and exposure (render_preview.py output).
      RES and REF are image files, or prefixes: with --views, PREFIX_<view>.png is read for
      every view. Regions: the silhouette rim band and a 3x3 grid over the object.

  python3 tools/vtd_compare.py maps RES_TEX REF_TEX --maps BAKED --out DIR [--recipe R]
      The texture sets in UV space (basecolor and roughness). Regions come from the bake:
      convex edges and rims, creases (needs --recipe for the crease detector), cavities and
      the open panels between them.

  python3 tools/vtd_compare.py review --mesh MESH --tex RES_TEX --ref REF_TEX --maps BAKED
          --out DIR [--recipe R] [--ruler MAPS_REF] [--hdri neutral|courtyard|FILE] [--skip-render]
      The whole visual review. Renders the result and the reference with one command (Cycles: hero
      and four sides in a neutral light, two of them again in a low light), runs `render` on every
      side and `maps` on the textures, scores them with vtd_look.py and writes DIR/summary.md: the
      scores, the merged ranked differences, the verdict and three pictures to look at first:
        worst_places.jpg  the places whose textures differ most, at full resolution
        low_light.jpg     two sides under lights that graze the surface: relief and gloss
        all_sides.jpg     the five sides in neutral light
      The renders rank nothing: a flat fill can be closer to the reference per pixel than a drawn
      texture. Their pictures are for the eye, the scores come from the textures.

With --photo-only (every command) the places of the marks do not count: a result made from a photo or a
sentence cannot have each scuff where the original has it, and no such result ever passed. The amounts,
colors and gloss are then judged on the whole object.

Every command writes numbered boards (result left, reference right) and report.md/report.json:
  01_board        result | reference | difference heat map
  02_saturation   saturation x2.5: hue drift (pink vs orange) and tinted dirt stand out
  03_median       median filter: fine noise gone, only the large shapes of the masks remain
  04_levels       luminance only, levels stretched on the reference: light and dark areas
  05_highpass     image minus a blur: only the fine detail (grain, scratches, flecks)
  06_pale         pale spots: small crisp flecks red, large soft pale clouds yellow
  07_dark         dark spots: small flecks blue, large dark clouds cyan
  08_hue          hue and chroma difference (result vs reference)
  09_regions      the regions with their pale-spot share, result / reference
  10_edges        (maps) geometry lines (creases red, convex edges green) over the dark marks
  11_rough_*      (maps) roughness: median shapes and pale/dark spots of the roughness map

Pale/dark spots are measured on CIE L*: a texel is a fleck when it is more than SPOT L* above
(below) the masked local average around it, and a cloud when the median-filtered image stays
more than CLOUD L* above (below) the large-scale average of the object. Position is compared
with the correlation of the two spot-density maps and the share of the result's spots that sit
where the reference has (almost) none.

Needs numpy and pillow only.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vtd_reference import box, coverage, find_map, flat_white, material_ids, read_image, read_map, srgb_to_lab  # noqa: E402

SPOT = 6.0       # L* above/below the local average for a fleck
CLOUD = 4.0      # L* the median-filtered image stays above/below the object's large-scale average
ROUGH_SPOT = 0.08  # roughness above/below its local average for a roughness fleck
ROUGH_CLOUD = 0.06
EPS = 0.004      # share floor in ratios: below about 0.4 % of a region nobody sees the marks

LIMITS = {
    "share_ratio": (0.5, 2.0),       # critical outside, when the shares differ by > share_abs
    "share_ratio_mid": (0.67, 1.5),  # medium outside
    "share_abs": 0.01,
    "share_abs_mid": 0.005,
    "position_corr": 0.25,           # critical below (both have spots)
    "position_corr_mid": 0.5,
    "misplaced": 0.5,                # critical above: half the result's spots where the reference has none
    "misplaced_mid": 0.3,
    "de": 6.0, "de_mid": 3.0,        # CIE76 of region means
    "hue": 8.0, "hue_mid": 4.0,      # degrees of the a*b* angle, when chroma > 10
    "detail": (0.5, 2.0), "detail_mid": (0.7, 1.45),  # fine detail (high-pass std) ratio
    "rough": 0.08, "rough_mid": 0.04,
    "shape": 0.08, "shape_mid": 0.04,  # fleck streakiness the result lacks (round dots vs scratches)
    "bright": 1.6, "bright_mid": 1.3,  # result flecks this many times brighter than the reference's
    "white": 1.3, "white_mid": 1.15,   # result flecks this many times greyer than the reference's
}
SEVERITY = {"critical": 3, "medium": 2, "small": 1}
PHOTO_ONLY = "Made from a photo: the marks are judged by their amount, strength and shape on the whole object, not by their places."


# ---------------------------------------------------------------- image helpers
def blur(data: np.ndarray, pixels: float) -> np.ndarray:
    """Three box blurs: close to a Gaussian of about `pixels` radius."""
    r = max(1, int(round(pixels / 3)))
    for _ in range(3):
        data = box(data, r)
    return data


def masked_blur(data: np.ndarray, mask: np.ndarray, pixels: float) -> np.ndarray:
    """Blur that ignores texels outside the mask (no dark halo from the background)."""
    m = mask.astype(np.float32)
    num = blur(np.where(mask, data, 0).astype(np.float32), pixels)
    den = blur(m, pixels)
    return np.where(den > 1e-4, num / np.maximum(den, 1e-4), 0).astype(np.float32)


def median(data: np.ndarray, mask: np.ndarray, size: int, lo: float = 0.0, hi: float = 100.0) -> np.ndarray:
    """Median filter (PIL, 8-bit) of a scalar image in [lo, hi]; outside the mask holds the mask's median."""
    fill = float(np.median(data[mask])) if mask.any() else 0.0
    d = np.where(mask, data, fill)
    img = Image.fromarray(np.clip((d - lo) / (hi - lo) * 255, 0, 255).astype(np.uint8))
    size = max(3, size | 1)
    out = np.asarray(img.filter(ImageFilter.MedianFilter(size)), np.float32) / 255 * (hi - lo) + lo
    return out


def erode(mask: np.ndarray, px: int) -> np.ndarray:
    return blur(mask.astype(np.float32), px) > 0.98 if px > 0 else mask


def font(size: int = 18):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def to_img(a: np.ndarray) -> Image.Image:
    a = np.clip(a, 0, 1)
    return Image.fromarray((a * 255).astype(np.uint8))


def board(path: Path, panels: list, title: str, width: int = 760) -> None:
    """panels: [(label, float array HxW[x3] in 0..1)] side by side, each scaled to `width`."""
    ims = []
    for label, arr in panels:
        im = to_img(arr).convert("RGB")
        if im.width != width:
            im = im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS)
        ims.append((label, im))
    h = max(i.height for _, i in ims)
    canvas = Image.new("RGB", (width * len(ims), h + 64), (24, 24, 24))
    d = ImageDraw.Draw(canvas)
    d.text((10, 6), title, fill=(235, 235, 235), font=font(20))
    for k, (label, im) in enumerate(ims):
        canvas.paste(im, (k * width, 64))
        d.text((k * width + 10, 36), label, fill=(200, 200, 200), font=font(17))
    canvas.save(path, quality=90)


def heat(x: np.ndarray, vmax: float) -> np.ndarray:
    """0 black -> blue -> red -> yellow."""
    t = np.clip(x / max(vmax, 1e-6), 0, 1)[..., None]
    c0, c1, c2, c3 = (np.array(v, np.float32) for v in ([0, 0, 0], [0.1, 0.2, 0.9], [0.95, 0.15, 0.1], [1, 1, 0.3]))
    return np.where(t < 0.33, c0 + (c1 - c0) * t / 0.33,
                    np.where(t < 0.66, c1 + (c2 - c1) * (t - 0.33) / 0.33, c2 + (c3 - c2) * (t - 0.66) / 0.34))


def saturate(rgb: np.ndarray, gain: float) -> np.ndarray:
    g = rgb.mean(-1, keepdims=True)
    return np.clip(g + (rgb - g) * gain, 0, 1)


def overlay(gray: np.ndarray, layers: list) -> np.ndarray:
    """Dimmed grey image with coloured masks on top: [(mask, rgb)]."""
    out = np.repeat((gray * 0.55)[..., None], 3, -1)
    for m, color in layers:
        out = np.where(m[..., None], np.array(color, np.float32), out)
    return out


# ---------------------------------------------------------------- analysis
def level_parts(data: np.ndarray, mask: np.ndarray, parts: np.ndarray | None) -> np.ndarray:
    """Every part of the object moved to the object's own median. Without this a dark part beside a light
    one is a "cloud": on the gaming console a flat fill without a single mark read 15.9 % pale and
    18.9 % dark clouds, the original 13.3 and 18.9 (22/12)."""
    if parts is None or not mask.any():
        return data
    out, middle = data.copy(), float(np.median(data[mask]))
    for part in np.unique(parts[mask]):
        inside = (parts == part) & mask
        out[inside] += middle - float(np.median(data[inside]))
    return out


def analyse(rgb: np.ndarray, mask: np.ndarray, scale: float, rough: np.ndarray | None = None,
            parts: np.ndarray | None = None) -> dict:
    """Spot and detail maps of one image. `scale` is the object's size in pixels (the bounding box
    diagonal in a render, the texture size in UV). `parts` is a map of part numbers: flecks and clouds
    are then measured against their own part, not against the part next to it."""
    lab = srgb_to_lab(rgb)
    plain = lab[..., 0]
    L = level_parts(plain, mask, parts)
    local = masked_blur(L, mask, 0.025 * scale)
    fine = masked_blur(L, mask, 0.004 * scale)
    big = masked_blur(L, mask, 0.12 * scale)
    med = median(L, mask, int(0.006 * scale) | 1)
    low = masked_blur(med, mask, 0.008 * scale)
    a = {
        "lab": lab, "L": L, "plain": plain, "mask": mask, "med": med,
        "hp": np.where(mask, L - fine, 0),
        "pale_fleck": mask & (L - local > SPOT),
        "dark_fleck": mask & (local - L > SPOT),
        "pale_cloud": mask & (low - big > CLOUD),
        "dark_cloud": mask & (big - low > CLOUD),
        "low": low, "big": big, "local": local,
    }
    if rough is not None:
        R = level_parts(rough, mask, parts)
        r_local = masked_blur(R, mask, 0.025 * scale)
        r_big = masked_blur(R, mask, 0.12 * scale)
        r_med = median(R, mask, int(0.006 * scale) | 1, 0.0, 1.0)
        r_low = masked_blur(r_med, mask, 0.008 * scale)
        a.update({
            "rough": rough, "rough_med": r_med,
            "rough_hp": np.where(mask, R - masked_blur(R, mask, 0.004 * scale), 0),
            "gloss_fleck": mask & (r_local - R > ROUGH_SPOT),
            "dull_fleck": mask & (R - r_local > ROUGH_SPOT),
            "gloss_cloud": mask & (r_big - r_low > ROUGH_CLOUD),
            "dull_cloud": mask & (r_low - r_big > ROUGH_CLOUD),
        })
    return a


SPOT_KINDS = ("pale_fleck", "pale_cloud", "dark_fleck", "dark_cloud")
ROUGH_KINDS = ("gloss_fleck", "gloss_cloud", "dull_fleck", "dull_cloud")
KIND_TEXT = {
    "pale_fleck": "small pale flecks", "pale_cloud": "large pale clouds",
    "dark_fleck": "small dark flecks", "dark_cloud": "large dark clouds",
    "gloss_fleck": "small glossy flecks", "gloss_cloud": "large glossy patches",
    "dull_fleck": "small dull flecks", "dull_cloud": "large dull patches",
}


def region_stats(a: dict, regions: dict) -> dict:
    out = {}
    for name, m in regions.items():
        m = m & a["mask"]
        n = int(m.sum())
        if n < 50:
            continue
        lab = a["lab"][m].mean(0)
        s = {"area": n, "lab": [round(float(v), 2) for v in lab],
             "chroma": round(float(math.hypot(lab[1], lab[2])), 2),
             "hue": round(float(math.degrees(math.atan2(lab[2], lab[1]))), 2),
             "variation": round(float(a["low"][m].std()), 3),
             "detail": round(float(a["hp"][m].std()), 3)}
        for k in SPOT_KINDS:
            s[k] = round(float(a[k][m].mean()), 4)
        if "rough" in a:
            s["roughness"] = round(float(a["rough"][m].mean()), 3)
            s["rough_variation"] = round(float(a["rough_med"][m].std()), 3)
            s["rough_detail"] = round(float(a["rough_hp"][m].std()), 4)
            for k in ROUGH_KINDS:
                s[k] = round(float(a[k][m].mean()), 4)
        out[name] = s
    return out


def placement(res: dict, ref: dict, kind: str, scale: float) -> dict | None:
    """Where the result's marks are compared to the reference's: correlation of the density
    maps and the share of the result's marks that sit where the reference has almost none."""
    mask = res["mask"] & ref["mask"]
    a, b = res[kind] & mask, ref[kind] & mask
    if a.sum() < 30 and b.sum() < 30:
        return None
    da = masked_blur(a.astype(np.float32), mask, 0.03 * scale)
    db = masked_blur(b.astype(np.float32), mask, 0.03 * scale)
    x, y = da[mask], db[mask]
    corr = float(np.corrcoef(x, y)[0, 1]) if x.std() > 1e-6 and y.std() > 1e-6 else 0.0
    floor = 0.25 * float(y.mean()) if y.mean() > 0 else 1e-6
    misplaced = float((a & (db < floor)).sum() / max(1, a.sum()))
    missing = float((b & (da < 0.25 * max(float(x.mean()), 1e-6))).sum() / max(1, b.sum()))
    return {"corr": round(corr, 3), "misplaced": round(misplaced, 3), "missing": round(missing, 3),
            "share_res": round(float(a[mask].mean()), 4), "share_ref": round(float(b[mask].mean()), 4)}


def rate(value: float, crit, mid) -> str | None:
    """crit/mid: (lo, hi) ratio bands or a single upper bound."""
    if isinstance(crit, tuple):
        if not crit[0] <= value <= crit[1]:
            return "critical"
        if not mid[0] <= value <= mid[1]:
            return "medium"
        return None
    if value > crit:
        return "critical"
    if value > mid:
        return "medium"
    return None


def fleck_shape(a: dict, kind: str, scale: float) -> dict | None:
    """How streaky and how bright the flecks of one kind are. Streakiness is the coherence
    of the structure tensor of the fleck mask, 0 for round dots, near 1 for thin scratches
    and streaks; brightness is the mean L* step of the flecks over their surroundings; greyness
    the chroma they lose (white chalk dots on red paint lose much more than faded paint)."""
    sel = a[kind]
    if sel.sum() < 50:
        return None
    s = blur(sel.astype(np.float32), max(1.0, 0.0015 * scale))
    gy, gx = np.gradient(s)
    w = max(2.0, 0.004 * scale)
    jxx, jyy, jxy = blur(gx * gx, w), blur(gy * gy, w), blur(gx * gy, w)
    tr = jxx + jyy
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2) / (tr + 1e-9)
    wt = tr[sel]
    step = np.abs(a["L"] - a["local"])[sel]
    chroma = np.hypot(a["lab"][..., 1], a["lab"][..., 2])
    grey = (masked_blur(chroma, a["mask"], 0.025 * scale) - chroma)[sel]
    return {"streak": float((coh[sel] * wt).sum() / (wt.sum() + 1e-9)), "step": float(step.mean()),
            "grey": float(grey.mean())}


def shape_differences(ra: dict, fa: dict, scale: float, where: str) -> tuple:
    """Shape and brightness of the flecks against the reference: equal counts can still be
    salt-like white dots where the reference has faint scratches."""
    diffs, shapes = [], {}
    for kind in ("pale_fleck", "dark_fleck"):
        r, f = fleck_shape(ra, kind, scale), fleck_shape(fa, kind, scale)
        shapes[kind] = {"result": r, "reference": f}
        if r is None or f is None:
            continue
        gap = f["streak"] - r["streak"]
        sev = rate(gap, LIMITS["shape"], LIMITS["shape_mid"])
        if sev:
            diffs.append({"severity": sev, "where": where, "region": "whole object",
                          "what": f"{KIND_TEXT[kind]} are round dots",
                          "detail": f"streakiness {r['streak']:.2f} vs {f['streak']:.2f} in the reference "
                                    "(0 round dots, 1 scratches and streaks)", "score": round(gap * 10, 3)})
        ratio = r["step"] / max(f["step"], 1e-3)
        sev = rate(ratio, LIMITS["bright"], LIMITS["bright_mid"])
        if sev:
            diffs.append({"severity": sev, "where": where, "region": "whole object",
                          "what": f"{KIND_TEXT[kind]} too strong",
                          "detail": f"L* step {r['step']:.1f} vs {f['step']:.1f} in the reference ({ratio:.1f}x)",
                          "score": round(math.log(ratio) * 3, 3)})
        if kind == "pale_fleck" and f["grey"] > 1.0:
            ratio = r["grey"] / f["grey"]
            sev = rate(ratio, LIMITS["white"], LIMITS["white_mid"])
            if sev:
                diffs.append({"severity": sev, "where": where, "region": "whole object",
                              "what": "small pale flecks too white",
                              "detail": f"they lose {r['grey']:.1f} chroma vs {f['grey']:.1f} in the reference ({ratio:.1f}x): "
                                        "white specks where the reference has faded paint", "score": round(math.log(ratio) * 3, 3)})
    return diffs, shapes


def differences(rs: dict, fs: dict, places: dict, where: str) -> list:
    """Ranked list of differences between result stats rs and reference stats fs per region."""
    diffs = []

    def add(sev, region, what, detail, score):
        diffs.append({"severity": sev, "where": where, "region": region, "what": what,
                      "detail": detail, "score": round(score, 3)})

    for kind, p in places.items():
        if p is None:
            continue
        if max(p["share_res"], p["share_ref"]) < 0.004:
            continue
        sev = None
        # Fine marks spread evenly (grain) correlate by chance only: the correlation counts only
        # when a good part of the result's marks also sits where the reference has none.
        if p["share_res"] >= 0.004 and (p["misplaced"] > LIMITS["misplaced"]
                                        or (p["corr"] < LIMITS["position_corr"] and p["misplaced"] > LIMITS["misplaced_mid"])):
            sev = "critical"
        elif p["share_res"] >= 0.004 and (p["misplaced"] > LIMITS["misplaced_mid"]
                                          or (p["corr"] < LIMITS["position_corr_mid"] and p["misplaced"] > 0.15)):
            sev = "medium"
        if sev:
            add(sev, "whole object", f"{KIND_TEXT[kind]} in the wrong places",
                f"{p['misplaced']:.0%} of the result's {KIND_TEXT[kind]} sit where the reference has none; "
                f"position correlation {p['corr']:.2f}; {p['missing']:.0%} of the reference's are missing",
                p["misplaced"] + (1 - p["corr"]))
    for region in fs:
        if region not in rs:
            continue
        r, f = rs[region], fs[region]
        for kind in SPOT_KINDS + (ROUGH_KINDS if "roughness" in f else ()):
            a, b = r[kind], f[kind]
            ratio = (a + EPS) / (b + EPS)
            gap = abs(a - b)
            sev = None
            if gap > LIMITS["share_abs"] and not LIMITS["share_ratio"][0] <= ratio <= LIMITS["share_ratio"][1]:
                sev = "critical"
            elif gap > LIMITS["share_abs_mid"] and not LIMITS["share_ratio_mid"][0] <= ratio <= LIMITS["share_ratio_mid"][1]:
                sev = "medium"
            if sev:
                more = "too many" if a > b else "too few"
                add(sev, region, f"{more} {KIND_TEXT[kind]}",
                    f"{a:.1%} of the region vs {b:.1%} in the reference ({ratio:.1f}x)", abs(math.log(ratio)) + gap * 10)
        de = float(np.linalg.norm(np.array(r["lab"]) - np.array(f["lab"])))
        sev = rate(de, LIMITS["de"], LIMITS["de_mid"])
        if sev:
            dl = r["lab"][0] - f["lab"][0]
            add(sev, region, "color off", f"delta E {de:.1f} (L* {dl:+.1f}, chroma {r['chroma'] - f['chroma']:+.1f})", de / 3)
        if min(r["chroma"], f["chroma"]) > 10:
            dh = (r["hue"] - f["hue"] + 180) % 360 - 180
            sev = rate(abs(dh), LIMITS["hue"], LIMITS["hue_mid"])
            if sev:
                drift = "redder/pinker" if dh < 0 else "more yellow"
                add(sev, region, "hue drift", f"hue {dh:+.1f} degrees ({drift})", abs(dh) / 4)
        for key, label in (("detail", "fine detail (grain, flecks)"), ("variation", "large-scale lightness variation")):
            if f[key] > 0.2 or r[key] > 0.2:
                ratio = (r[key] + 0.2) / (f[key] + 0.2)
                sev = rate(ratio, LIMITS["detail"], LIMITS["detail_mid"])
                if sev:
                    add(sev, region, ("too much " if ratio > 1 else "too little ") + label,
                        f"{r[key]:.2f} vs {f[key]:.2f} L* std ({ratio:.2f}x)", abs(math.log(ratio)) * 2)
        if "roughness" in f:
            d = r["roughness"] - f["roughness"]
            sev = rate(abs(d), LIMITS["rough"], LIMITS["rough_mid"])
            if sev:
                add(sev, region, "roughness off", f"mean {r['roughness']:.2f} vs {f['roughness']:.2f}", abs(d) * 20)
            for key, label in (("rough_variation", "large-scale roughness patches"), ("rough_detail", "fine roughness detail")):
                ratio = (r[key] + 0.005) / (f[key] + 0.005)
                sev = rate(ratio, LIMITS["detail"], LIMITS["detail_mid"])
                if sev:
                    add(sev, region, ("too much " if ratio > 1 else "too little ") + label,
                        f"{r[key]:.3f} vs {f[key]:.3f} std ({ratio:.2f}x)", abs(math.log(ratio)) * 2)
    diffs.sort(key=lambda d: (-SEVERITY[d["severity"]], -d["score"]))
    return diffs


def ranked(ra: dict, fa: dict, regions: dict, places: dict, scale: float, where: str, photo_only: bool = False) -> tuple:
    """(the differences, worst first, and the shapes of the flecks) of two analysed images. photo_only: who worked from a
    photo never saw where the original has its marks, so places do not count and amounts are judged on the whole object."""
    if photo_only:
        regions, places = {"whole object": ra["mask"] & fa["mask"]}, {}
    diffs = differences(region_stats(ra, regions), region_stats(fa, regions), places, where)
    more, shapes = shape_differences(ra, fa, scale, where)
    return sorted(diffs + more, key=lambda d: (-SEVERITY[d["severity"]], -d["score"])), shapes


BOARD_HINT = {
    "too many small pale flecks": "06_pale", "too few small pale flecks": "06_pale",
    "too many large pale clouds": "06_pale", "too few large pale clouds": "06_pale",
    "too many small dark flecks": "07_dark", "too few small dark flecks": "07_dark",
    "too many large dark clouds": "07_dark", "too few large dark clouds": "07_dark",
    "color off": "01_board", "hue drift": "02_saturation",
}


def board_for(what: str) -> str:
    if what in BOARD_HINT:
        return BOARD_HINT[what]
    if "pale" in what:
        return "06_pale"
    if "dark" in what:
        return "07_dark"
    if "glossy" in what or "dull" in what or "rough" in what:
        return "11_rough"
    if "fine detail" in what:
        return "05_highpass"
    if "large-scale" in what:
        return "03_median"
    return "01_board"


# ---------------------------------------------------------------- boards
def write_boards(out: Path, prefix: str, res_rgb, ref_rgb, ra: dict, fa: dict, regions: dict,
                 rs: dict, fs: dict, labels=("result", "reference"), extra=None) -> None:
    mask = ra["mask"] | fa["mask"]
    m3 = mask[..., None]
    bgc = 0.09
    res_v = np.where(m3, res_rgb, bgc)
    ref_v = np.where(m3, ref_rgb, bgc)
    dE = np.linalg.norm(ra["lab"] - fa["lab"], axis=-1) * mask
    board(out / f"{prefix}01_board.jpg", [(labels[0], res_v), (labels[1], ref_v), ("difference (delta E, 0-25)", heat(dE, 25))],
          "Result | reference | difference")
    board(out / f"{prefix}02_saturation.jpg", [(labels[0], np.where(m3, saturate(res_rgb, 2.5), bgc)),
                                                (labels[1], np.where(m3, saturate(ref_rgb, 2.5), bgc))],
          "Saturation x2.5: hue drift and tinted marks")
    lo, hi = np.percentile(fa["plain"][fa["mask"]], [2, 98]) if fa["mask"].any() else (0, 100)

    def lev(x):
        return np.where(mask, (x - lo) / max(hi - lo, 1e-3), 0.09)
    board(out / f"{prefix}03_median.jpg", [(labels[0], lev(ra["med"])), (labels[1], lev(fa["med"]))],
          "Median filter: only the large shapes of the marks")
    board(out / f"{prefix}04_levels.jpg", [(labels[0], lev(ra["plain"])), (labels[1], lev(fa["plain"]))],
          "Luminance, levels stretched on the reference")
    board(out / f"{prefix}05_highpass.jpg", [(labels[0], np.where(mask, 0.5 + ra["hp"] / 30, 0)),
                                              (labels[1], np.where(mask, 0.5 + fa["hp"] / 30, 0))],
          "High-pass: fine detail only (grain, scratches, flecks)")

    def spots(a, k1, k2, c1, c2):
        return overlay(lev(a["plain"]).clip(0, 1), [(a[k2], c2), (a[k1], c1)])
    board(out / f"{prefix}06_pale.jpg",
          [(f"{labels[0]}: flecks {ra['pale_fleck'][ra['mask']].mean():.1%}, clouds {ra['pale_cloud'][ra['mask']].mean():.1%}",
            spots(ra, "pale_fleck", "pale_cloud", (1, 0.15, 0.1), (1, 0.85, 0.2))),
           (f"{labels[1]}: flecks {fa['pale_fleck'][fa['mask']].mean():.1%}, clouds {fa['pale_cloud'][fa['mask']].mean():.1%}",
            spots(fa, "pale_fleck", "pale_cloud", (1, 0.15, 0.1), (1, 0.85, 0.2)))],
          "Pale spots: small crisp flecks red, large soft clouds yellow")
    board(out / f"{prefix}07_dark.jpg",
          [(f"{labels[0]}: flecks {ra['dark_fleck'][ra['mask']].mean():.1%}, clouds {ra['dark_cloud'][ra['mask']].mean():.1%}",
            spots(ra, "dark_fleck", "dark_cloud", (0.2, 0.4, 1), (0.2, 0.95, 0.95))),
           (f"{labels[1]}: flecks {fa['dark_fleck'][fa['mask']].mean():.1%}, clouds {fa['dark_cloud'][fa['mask']].mean():.1%}",
            spots(fa, "dark_fleck", "dark_cloud", (0.2, 0.4, 1), (0.2, 0.95, 0.95)))],
          "Dark spots: small flecks blue, large clouds cyan")
    dl = ra["lab"] - fa["lab"]
    ch_r = np.hypot(ra["lab"][..., 1], ra["lab"][..., 2])
    ch_f = np.hypot(fa["lab"][..., 1], fa["lab"][..., 2])
    dh = (np.degrees(np.arctan2(ra["lab"][..., 2], ra["lab"][..., 1]) - np.arctan2(fa["lab"][..., 2], fa["lab"][..., 1])) + 180) % 360 - 180
    dh = masked_blur(np.where(np.minimum(ch_r, ch_f) > 8, dh, 0), mask, 6)
    hue_img = np.stack([np.clip(-dh / 20, 0, 1), np.zeros_like(dh), np.clip(dh / 20, 0, 1)], -1) * m3  # a*b* angle falls toward red
    chroma_img = np.stack([np.clip((ch_r - ch_f) / 20, 0, 1), np.clip((ch_f - ch_r) / 20, 0, 1), np.zeros_like(ch_r)], -1) * m3
    board(out / f"{prefix}08_hue.jpg", [("hue: red = result redder/pinker, blue = more yellow (20 deg)", hue_img),
                                         ("chroma: red = result more saturated, green = duller", chroma_img),
                                         ("lightness: red = result lighter, blue = darker (15 L*)",
                                          np.stack([np.clip(dl[..., 0] / 15, 0, 1), np.zeros_like(dh), np.clip(-dl[..., 0] / 15, 0, 1)], -1) * m3)],
          "Hue, chroma and lightness difference")
    # region map
    palette = [(0.9, 0.3, 0.3), (0.3, 0.8, 0.3), (0.3, 0.5, 0.95), (0.95, 0.8, 0.2), (0.8, 0.4, 0.9),
               (0.3, 0.9, 0.9), (0.95, 0.6, 0.3), (0.6, 0.9, 0.5), (0.6, 0.6, 0.95), (0.9, 0.5, 0.7)]
    reg = np.repeat((lev(fa["plain"]).clip(0, 1) * 0.35)[..., None], 3, -1)
    for k, (name, m) in enumerate(regions.items()):
        reg = np.where((m & mask)[..., None], reg * 0.5 + np.array(palette[k % len(palette)], np.float32) * 0.5, reg)
    body = to_img(reg).convert("RGB")
    line = max(16, body.width // 48)
    im = Image.new("RGB", (body.width, body.height + line * (len(regions) + 1)), (24, 24, 24))
    im.paste(body, (0, line * (len(regions) + 1)))
    d = ImageDraw.Draw(im)
    y = 6
    for k, name in enumerate(regions):
        if name in fs and name in rs:
            text = (f"{name}: pale {rs[name]['pale_fleck']:.1%}+{rs[name]['pale_cloud']:.1%} "
                    f"/ ref {fs[name]['pale_fleck']:.1%}+{fs[name]['pale_cloud']:.1%}")
            d.text((8, y), text, fill=tuple(int(c * 255) for c in palette[k % len(palette)]), font=font(line - 4))
            y += line
    im.save(out / f"{prefix}09_regions.jpg", quality=90)
    if extra:
        extra(out, prefix)


# ---------------------------------------------------------------- report
def write_report(out: Path, title: str, diffs: list, stats: dict, places: dict, notes: list,
                 shapes: dict | None = None) -> dict:
    crit = [d for d in diffs if d["severity"] == "critical"]
    verdict = "critical differences: not done" if crit else ("medium differences only" if diffs else "no visible difference found")
    report = {"title": title, "verdict": verdict, "differences": diffs, "placement": places, "regions": stats,
              "fleck_shape": shapes or {}}
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    lines = [f"# {title}", "", f"**Verdict: {verdict}** ({len(crit)} critical, "
             f"{sum(d['severity'] == 'medium' for d in diffs)} medium)", ""]
    if diffs:
        lines += ["| # | severity | where | region | difference | measure | board |", "|---|---|---|---|---|---|---|"]
        for k, d in enumerate(diffs[:25], 1):
            lines.append(f"| {k} | {d['severity']} | {d['where']} | {d['region']} | {d['what']} | {d['detail']} | {board_for(d['what'])} |")
        lines.append("")
    lines += ["Position of the marks (whole object):", ""]
    for kind, p in places.items():
        if p:
            lines.append(f"- {KIND_TEXT[kind]}: result {p['share_res']:.1%}, reference {p['share_ref']:.1%}, "
                         f"correlation {p['corr']:.2f}, misplaced {p['misplaced']:.0%}, missing {p['missing']:.0%}")
    for kind, sh in (shapes or {}).items():
        if sh["result"] and sh["reference"]:
            lines.append(f"- shape of the {KIND_TEXT[kind]}: streakiness {sh['result']['streak']:.2f} vs "
                         f"{sh['reference']['streak']:.2f}, L* step {sh['result']['step']:.1f} vs {sh['reference']['step']:.1f}, "
                         f"chroma lost {sh['result']['grey']:.1f} vs {sh['reference']['grey']:.1f}")
    lines += [""] + notes + ["", "Look at every board before writing a word about the result: the numbers point at a region,",
                             "the boards show what is wrong there. Each critical difference becomes a rule, mask or check."]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


# ---------------------------------------------------------------- render mode
def object_mask(rgb: np.ndarray) -> np.ndarray:
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bg = np.median(border, 0)
    return np.abs(rgb - bg).max(-1) > 4 / 255


def render_regions(mask: np.ndarray, scale: float) -> dict:
    ys, xs = np.nonzero(mask)
    rim = mask & (blur(mask.astype(np.float32), 0.03 * scale) < 0.97)
    inner = mask & ~rim
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    regions = {"silhouette rim": rim}
    rows, cols = ("top", "middle", "bottom"), ("left", "centre", "right")
    yy, xx = np.mgrid[0:mask.shape[0], 0:mask.shape[1]]
    for i, rn in enumerate(rows):
        for j, cn in enumerate(cols):
            cell = (yy >= y0 + (y1 - y0) * i / 3) & (yy < y0 + (y1 - y0) * (i + 1) / 3) & \
                   (xx >= x0 + (x1 - x0) * j / 3) & (xx < x0 + (x1 - x0) * (j + 1) / 3)
            regions[f"{rn}-{cn}"] = inner & cell
    return regions


def load_rgb(path: Path, size: int | None = None) -> np.ndarray:
    im = Image.open(path).convert("RGB")
    if size and im.size != (size, size):
        im = im.resize((size, size), Image.LANCZOS)
    return np.asarray(im, np.float32) / 255.0


def compare_render(res_path: Path, ref_path: Path, out: Path, label: str = "", photo_only: bool = False) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    res, ref = load_rgb(res_path), load_rgb(ref_path)
    if res.shape != ref.shape:
        raise SystemExit(f"{res_path} and {ref_path} differ in size: render both with the same settings")
    mask = erode(object_mask(res) & object_mask(ref), 2)
    if mask.sum() < 1000:
        raise SystemExit(f"{res_path}: no object found against the background")
    ys, xs = np.nonzero(mask)
    scale = float(math.hypot(ys.max() - ys.min(), xs.max() - xs.min()))
    ra, fa = analyse(res, mask, scale), analyse(ref, mask, scale)
    regions = render_regions(mask, scale)
    rs, fs = region_stats(ra, regions), region_stats(fa, regions)
    places = {k: placement(ra, fa, k, scale) for k in SPOT_KINDS}
    diffs, shapes = ranked(ra, fa, regions, places, scale, label or res_path.stem, photo_only)
    write_boards(out, "", res, ref, ra, fa, regions, rs, fs, (f"result ({res_path.name})", f"reference ({ref_path.name})"))
    notes = [f"Renders: {res_path} vs {ref_path}. Both must come from the same camera, HDRI and exposure."] + [PHOTO_ONLY] * photo_only
    return write_report(out, f"Render comparison {label or res_path.stem}", diffs, {"result": rs, "reference": fs}, places, notes,
                        shapes)


def cmd_render(args) -> None:
    pairs = []
    if args.views:
        for v in args.views.split(","):
            v = v.strip()
            pairs.append((v, Path(f"{args.res}_{v}.png"), Path(f"{args.ref}_{v}.png")))
    else:
        pairs.append(("render", Path(args.res), Path(args.ref)))
    reports = []
    for v, a, b in pairs:
        if not a.is_file() or not b.is_file():
            raise SystemExit(f"missing {a if not a.is_file() else b}")
        sub = args.out / v if len(pairs) > 1 else args.out
        reports.append(compare_render(a, b, sub, v, args.photo_only))
        print(f"{v}: {reports[-1]['verdict']} -> {sub}/report.md")
    if len(pairs) > 1:
        summary(args.out, reports, "Render comparison, all views", photo_only=args.photo_only)


# ---------------------------------------------------------------- maps mode
def map_regions(maps: Path, size: int, recipe, out: Path, lines: np.ndarray | None = None) -> tuple:
    """Regions of the UV layout from the bake. `recipe` (a path or a loaded recipe) adds the creases, or
    `lines`, the crease lines when the caller has them already."""
    valid = coverage(maps, size)
    if valid is None:
        raise SystemExit(f"{maps}: no coverage.png, island.png or position.png to tell the mesh from the gutter")
    regions = {}
    taken = np.zeros_like(valid)
    creases = None
    if lines is None and recipe is not None:
        import vtd_check
        rec = recipe if isinstance(recipe, dict) else json.loads(Path(recipe).read_text(encoding="utf-8"))
        lines = vtd_check.crease_lines(rec, out, maps)
    if lines is not None:
        if lines.shape[0] != size:
            lines = np.asarray(Image.fromarray(lines.astype(np.uint8) * 255).resize((size, size), Image.NEAREST)) > 0
        creases = lines
        band = blur(lines.astype(np.float32), 0.006 * size) > 0.08
        regions["creases"] = band & valid
        taken |= regions["creases"]
    edges = None
    curv = maps / "curvature_mesh.png"  # the mesh's own folds, without the detail of a normal map
    if not curv.is_file():
        curv = maps / "curvature.png"
    if curv.is_file():
        c = read_image(curv, size)
        c = c[..., 0] if c.ndim == 3 else c
        edges = (masked_blur(c, valid, 0.002 * size) > 0.58) & valid
        band = (blur(edges.astype(np.float32), 0.004 * size) > 0.1) & valid & ~taken
        regions["edges and rims"] = band
        taken |= band
    ao = maps / "ambient_occlusion.png"
    if ao.is_file():
        a = read_image(ao, size)
        a = a[..., 0] if a.ndim == 3 else a
        cav = (a < 0.7) & valid & ~taken
        if cav.mean() > 0.002:
            regions["cavities"] = cav
            taken |= cav
    regions["open panels"] = valid & ~taken
    return valid, regions, creases, edges


def measure_maps(res_dir: Path, ref_dir: Path, maps: Path, work: Path, recipe=None, size: int = 1024,
                 lines: np.ndarray | None = None, parts: np.ndarray | None = None) -> dict:
    """Region stats and placement of the marks of two texture sets in UV space (no boards).
    vtd_check.py uses it for rule 39. `parts`: a map of part numbers, by default material_id.png."""
    pr, pf = find_map(res_dir, "basecolor"), find_map(ref_dir, "basecolor")
    if pr is None or pf is None:
        raise SystemExit("basecolor missing in " + str(res_dir if pr is None else ref_dir))
    res, ref = read_image(pr, size)[..., :3], read_image(pf, size)[..., :3]
    valid, regions, creases, edges = map_regions(maps, size, recipe, work, lines)
    mask = erode(valid, 1)
    rr, fr = read_map(res_dir, "roughness", size), read_map(ref_dir, "roughness", size)
    have_rough = rr is not None and fr is not None and not flat_white(fr)  # a white one is a broken file
    if parts is None and (maps / "material_ids.json").is_file():
        parts = material_ids(maps, size)[0]
    elif parts is not None and len(parts) != size:
        pick = ((np.arange(size) + 0.5) * len(parts) / size).astype(int)
        parts = parts[pick][:, pick]
    ra = analyse(res, mask, size, rr if have_rough else None, parts)
    fa = analyse(ref, mask, size, fr if have_rough else None, parts)
    rs, fs = region_stats(ra, regions), region_stats(fa, regions)
    kinds = SPOT_KINDS + (ROUGH_KINDS if have_rough else ())
    places = {k: placement(ra, fa, k, size) for k in kinds}
    return {"res": res, "ref": ref, "ra": ra, "fa": fa, "regions": regions, "creases": creases, "edges": edges,
            "mask": mask, "rs": rs, "fs": fs, "places": places, "have_rough": have_rough}


def compare_maps(res_dir: Path, ref_dir: Path, maps: Path, out: Path, recipe: Path | None = None,
                 size: int = 1024, photo_only: bool = False) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    m = measure_maps(res_dir, ref_dir, maps, out, recipe, size)
    res, ref, ra, fa, regions = m["res"], m["ref"], m["ra"], m["fa"], m["regions"]
    creases, edges, mask, rs, fs, places = m["creases"], m["edges"], m["mask"], m["rs"], m["fs"], m["places"]
    have_rough = m["have_rough"]
    diffs, shapes = ranked(ra, fa, regions, places, size, "texture (UV)", photo_only)

    def extra(o, prefix):
        lo, hi = np.percentile(fa["plain"][mask], [2, 98])
        def geo(a):
            dark = a["dark_fleck"] | a["dark_cloud"]
            layers = [(dark, (0.92, 0.92, 0.92))]
            if edges is not None:
                layers.append((edges & ~dark, (0.25, 0.8, 0.3)))
            if creases is not None:
                layers.append((blur(creases.astype(np.float32), 2) > 0.2, (1, 0.2, 0.15)))
            return overlay(np.clip((a["plain"] - lo) / max(hi - lo, 1e-3), 0, 1) * mask, layers)
        board(o / f"{prefix}10_edges.jpg", [("result: dark marks white", geo(ra)), ("reference: dark marks white", geo(fa))],
              "Geometry over the dark marks: creases red, convex edges green")
        if have_rough:
            board(o / f"{prefix}11_rough_median.jpg", [("result roughness (median)", np.where(mask, ra["rough_med"], 0)),
                                                        ("reference roughness (median)", np.where(mask, fa["rough_med"], 0))],
                  "Roughness, median filter: the large gloss and dull shapes")
            def rspots(a):
                return overlay(a["rough"] * mask, [(a["gloss_cloud"], (1, 0.85, 0.2)), (a["dull_cloud"], (0.2, 0.9, 0.9)),
                                                   (a["gloss_fleck"], (1, 0.15, 0.1)), (a["dull_fleck"], (0.2, 0.4, 1))])
            board(o / f"{prefix}11_rough_spots.jpg", [("result", rspots(ra)), ("reference", rspots(fa))],
                  "Roughness spots: glossy flecks red / patches yellow, dull flecks blue / patches cyan")
            board(o / f"{prefix}11_rough_highpass.jpg", [("result", np.where(mask, 0.5 + ra["rough_hp"] * 4, 0)),
                                                          ("reference", np.where(mask, 0.5 + fa["rough_hp"] * 4, 0))],
                  "Roughness high-pass: fine streaks and grain")
    write_boards(out, "", res, ref, ra, fa, regions, rs, fs, ("result basecolor (UV)", "reference basecolor (UV)"), extra)
    notes = [f"Texture sets: {res_dir} vs {ref_dir}, {size} px, regions from {maps}."] + [PHOTO_ONLY] * photo_only
    return write_report(out, "Texture comparison (UV)", diffs, {"result": rs, "reference": fs}, places, notes, shapes)


def cmd_maps(args) -> None:
    rep = compare_maps(args.res, args.ref, args.maps, args.out, args.recipe, args.size, args.photo_only)
    print(f"maps: {rep['verdict']} -> {args.out}/report.md")


# ---------------------------------------------------------------- review
SIDES = ("hero", "orbit_300", "orbit_30", "orbit_120", "orbit_210")
LOW_SIDES = ("hero", "orbit_210")  # opposite sides, rendered a second time in the low light


def light_options(hdri: str) -> list:
    """The light of a review, as options of render_preview.py. Neutral by default: the courtyard HDRI turns
    black plastic brown and steel blue, and colors were judged in it until 22/12 (rule 18)."""
    if hdri == "neutral":
        return ["--hdri", "neutral"]
    return ["--compare"] + ([] if hdri == "courtyard" else ["--hdri", hdri])


def render_both(args, folder: Path) -> None:
    """The result and the reference, rendered with one and the same command but for the textures: any
    other light, camera or sample count on one side would read as a difference of the textures."""
    script = Path(__file__).resolve().parent / "blender/render_preview.py"
    same = [args.blender, "-b", "--factory-startup", "-P", str(script), "--", "--mesh", str(args.mesh), "--engine", "cycles",
            "--samples", str(args.samples), "--resolution", str(args.resolution), "--views", "hero",
            "--orbit", ",".join(v[6:] for v in SIDES[1:]), "--low-light", ",".join(LOW_SIDES), *light_options(args.hdri)]
    for side, textures in (("result", args.tex), ("reference", args.ref)):
        pictures = [folder / f"{side}_{v}.png" for v in SIDES + tuple(f"{v}_low" for v in LOW_SIDES)]
        for picture in pictures:  # one of an earlier version must not stand in for a failed render
            picture.unlink(missing_ok=True)
        command, log = [*same, "--textures", str(textures), "--out", str(folder / side)], folder / f"{side}.log"
        with open(log, "w", encoding="utf-8") as out:
            print(*command, file=out, flush=True)
            code = subprocess.run(command, stdout=out, stderr=subprocess.STDOUT).returncode
        # Blender ends with 0 when its script fails: only the pictures tell.
        if code != 0 or not all(p.is_file() for p in pictures):
            raise SystemExit(f"render failed, see {log}")


def sides_sheet(path: Path, folder: Path, sides: tuple, title: str, ending: str = "") -> bool:
    """One picture of several sides, the original above the result, cropped to the object. False when a
    render is missing."""
    cell, line, gap, head, shots = min(760, 2400 // len(sides)), 26, 8, 34, []
    for v in sides:
        plain, lit = ([folder / f"{who}_{v}{e}.png" for who in ("reference", "result")] for e in ("", ending))
        if not all(p.is_file() for p in plain + lit):
            return False
        # Where the object is, from the plain render: in the low light parts of it are black.
        seen = object_mask(load_rgb(plain[0])) | object_mask(load_rgb(plain[1]))
        ys, xs = np.nonzero(seen) if seen.any() else map(np.arange, seen.shape)
        pad = int(0.03 * len(seen))
        left, upper, right, lower = (int(n) for n in (max(xs.min() - pad, 0), max(ys.min() - pad, 0), min(xs.max() + pad, seen.shape[1]),
                                                      min(ys.max() + pad, seen.shape[0])))
        scale = min(cell / (right - left), cell / (lower - upper), 1.6)
        size = int((right - left) * scale), int((lower - upper) * scale)
        shots.append([Image.open(p).convert("RGB").crop((left, upper, right, lower)).resize(size, Image.LANCZOS) for p in lit])
    tall = max(shot.height for pair in shots for shot in pair)
    sheet = Image.new("RGB", (len(sides) * (cell + gap) - gap, head + 2 * (tall + line)), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    draw.text((8, 7), title, fill=(255, 214, 120), font=font(18))
    for i, (side, pair) in enumerate(zip(sides, shots)):
        for j, (who, shot) in enumerate(zip(("original", "result"), pair)):
            x, y = i * (cell + gap), head + j * (tall + line)
            draw.text((x + 8, y + 3), f"{who}, {side}", fill=(235, 235, 235), font=font(16))
            sheet.paste(shot, (x + (cell - shot.width) // 2, y + line + (tall - shot.height) // 2))
    sheet.save(path, quality=93)
    return True


def look_first(out: Path, args) -> tuple:
    """(lines for the top of the summary, the numbers of vtd_look or None): the pictures to look at first and
    the scores of the textures."""
    import vtd_look
    lines, r, pictures = [], None, []
    if args.maps:
        look = vtd_look.Look(args.ref, args.ruler or args.maps, args.size)
        r = look(args.tex)
        look.board(args.tex, out)
        pictures.append(("worst_places.jpg", "the places whose textures differ most, at full resolution"))
        (out / "look.txt").write_text(vtd_look.report(r, look, str(args.tex)) + "\n", encoding="utf-8")
    for name, sides, ending, text, title in (
            ("low_light.jpg", LOW_SIDES, "_low", "lights that graze the surface: is the relief the same, are the glossy and dull places?", "Low light: relief and gloss"),
            ("all_sides.jpg", SIDES, "", "every side in the light the colors are judged in", "All sides")):
        if sides_sheet(out / name, out / "renders", sides, title, ending):
            pictures.append((name, text))
        else:
            (out / name).unlink(missing_ok=True)
            lines.append(f"Not made: {name}, its renders are missing (run without --skip-render).")
    lines = [f"{i}. [{name}]({name}): {text}" for i, (name, text) in enumerate(pictures, 1)] + ([""] + lines if lines else [])
    lines = ["Look at these first, the original beside or above the result:", ""] + lines + [""]
    if r:
        lines += ["| score of the textures | all | color | gloss | relief |", "|---|---|---|---|---|"]
        lines += [f"| {n}: {ask} | {r[n]:.0f} | " + " | ".join(f"{r[c][n]:.0f}" for c in vtd_look.CHANNELS) + " |"
                  for n, ask in vtd_look.ASKS.items()]
        lines += ["", "100 = the original, 0 = every part filled flat. Everything vtd_look.py measured is in look.txt.", "", "The textures differ most:", ""]
        lines += [f"- {p['region']}, {p['place']} ({100 * p['share']:.0f} %): {p['what']}" for p in r["places"][:6]] or ["- nothing over the limit"]
        lines.append("")
    return lines, r


def summary(out: Path, reports: list, title: str, top: list | None = None, look: dict | None = None, photo_only: bool = False) -> None:
    allf = [d for r in reports for d in r["differences"]]
    allf.sort(key=lambda d: (-SEVERITY[d["severity"]], -d["score"]))
    crit = [d for d in allf if d["severity"] == "critical"]
    verdict = "critical differences: not done" if crit else ("medium differences only" if allf else "no visible difference found")
    lines = [f"# {title}", "", f"**Verdict: {verdict}** ({len(crit)} critical, {sum(d['severity'] == 'medium' for d in allf)} medium)", ""]
    lines += [PHOTO_ONLY, ""] * photo_only + (top or [])
    # group: the same difference seen in several views counts once, with its views listed
    groups = {}
    for d in allf:
        key = (d["what"], d["region"] if d["where"].startswith("texture") or d["region"] == "whole object" else d["region"])
        groups.setdefault(key, []).append(d)
    lines += ["| # | severity | difference | region | seen in | example measure | board |", "|---|---|---|---|---|---|---|"]
    rank = sorted(groups.items(), key=lambda kv: (-max(SEVERITY[d["severity"]] for d in kv[1]), -len(kv[1]), -max(d["score"] for d in kv[1])))
    for k, ((what, region), ds) in enumerate(rank[:30], 1):
        sev = max(ds, key=lambda d: SEVERITY[d["severity"]])["severity"]
        lines.append(f"| {k} | {sev} | {what} | {region} | {', '.join(sorted({d['where'] for d in ds}))} | {ds[0]['detail']} | {board_for(what)} |")
    lines += ["", "Per side: report.md and the numbered boards in its folder. Open the boards this table names before you report."]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "summary.json").write_text(json.dumps({"verdict": verdict, "differences": allf, **({"look": look} if look else {})}, indent=1), encoding="utf-8")
    print(f"summary: {verdict} -> {out}/summary.md")


def cmd_review(args) -> None:
    out, renders = args.out, args.out / "renders"
    renders.mkdir(parents=True, exist_ok=True)
    if not args.skip_render:
        render_both(args, renders)
    reports = []
    for v in SIDES:
        a, b = renders / f"result_{v}.png", renders / f"reference_{v}.png"
        if a.is_file() and b.is_file():
            reports.append(compare_render(a, b, out / v, v, args.photo_only))
            print(f"{v}: {reports[-1]['verdict']}")
        else:
            print(f"{v}: not compared, no render of {'both' if not a.is_file() and not b.is_file() else 'one side'}")
    if args.maps:
        reports.append(compare_maps(args.tex, args.ref, args.maps, out / "uv", args.recipe, photo_only=args.photo_only))
        print(f"uv: {reports[-1]['verdict']}")
    if not reports:
        raise SystemExit(f"nothing to compare: no renders in {renders} and no --maps")
    top, look = look_first(out, args)
    summary(out, reports, "Visual review: result vs reference", top, look, args.photo_only)
    print("\n".join(["", *top]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("render", help="compare two renders made with the same camera and light")
    p.add_argument("res")
    p.add_argument("ref")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--views", help="comma separated views: reads RES_<view>.png and REF_<view>.png")
    p.set_defaults(fn=cmd_render)
    p = sub.add_parser("maps", help="compare two texture sets in UV space")
    p.add_argument("res", type=Path)
    p.add_argument("ref", type=Path)
    p.add_argument("--maps", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--recipe", type=Path, help="recipe (for the crease regions)")
    p.add_argument("--size", type=int, default=1024)
    p.set_defaults(fn=cmd_maps)
    p = sub.add_parser("review", help="render both, compare every view and the textures, merged verdict")
    p.add_argument("--mesh", type=Path, required=True)
    p.add_argument("--tex", type=Path, required=True)
    p.add_argument("--ref", type=Path, required=True)
    p.add_argument("--maps", type=Path, help="the baked maps; without them only the renders are compared")
    p.add_argument("--ruler", type=Path, metavar="MAPS_REF", help="baked maps with the original's regions, for the scores and the worst places "
                   "(default: --maps, whose regions are the result's own)")
    p.add_argument("--recipe", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--hdri", default="neutral", help="neutral (default), courtyard (warm, the only light until 22/12) or an .exr; both sides get it")
    p.add_argument("--size", type=int, default=2048, help="pixels the textures are scored at (default 2048)")
    p.add_argument("--samples", type=int, default=32)
    p.add_argument("--resolution", type=int, default=900)
    p.add_argument("--blender", default="blender")
    p.add_argument("--skip-render", action="store_true", help="reuse OUT/renders/{result,reference}_<view>.png")
    p.set_defaults(fn=cmd_review)
    for p in sub.choices.values():
        p.add_argument("--photo-only", action="store_true", help="the result was made from a photo or a description: judge how many marks "
                       "of each kind there are, not where they are")
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
