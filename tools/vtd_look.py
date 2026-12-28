#!/usr/bin/env python3
"""vtd_look: how close a texture set comes to the original, and where it differs.

    python tools/vtd_look.py REF RES MAPS [--size 2048] [--json OUT.json] [--board DIR]

REF and RES are texture folders (the original, the result), MAPS the baked maps with the original's
regions in material_id.png (the ruler: `vtd_reference.py ids` or an example's ref_masks.py). It
prints one block, top to bottom: the scores, what they lost and to what, the detail at every scale,
the large tone, and the places that differ most. Two scores, each per channel (color in L*a*b*,
gloss = roughness, relief = tangent normal):

  character   is it the same kind of surface, wherever the marks are? Read it in both modes.
  match       are the marks where the original's are? For original-textures mode: a texture made
              from a photo cannot know where the original's stains sit.

100 = the original. 0 = every region filled flat with its median color and roughness, nothing drawn.
Below 0 = worse than drawing nothing. The score of `vtd_reference.py compare` weighs medians and
shares per region, so noise with the original's histogram wins there and a flat fill beats photo-only
results; here noise earns little and a flat fill 0.

What a character score loses points to:
  part        a whole region has another mean color or gloss
  by place    sheltered places, edges, creases, each side, low and high are lighter, darker or
              glossier against their region than the original's are
  large tone  tone over 32 texels and more varies more or less than the original's
  detail      too much or too little at some scale (1 to 128 texels), or the wrong kind: lines, cells
              and marks run in a direction, noise does not
  busy/calm   busy and calm places are shared out differently
What a match score loses points to:
  tone        blocks of 32 texels have another color or gloss than the original there
  detail      as above
  too busy    blocks busier than the original's there; too calm: calmer than the original's there

Texels nobody sees (facing down, deep inside) weigh less. A local fault on a perfect texture (one hard
stain, a scratch in the normal map) costs a few points only: vtd_check.py holds those rules. Look at
the board (--board DIR: the worst places at full resolution, original beside result) before you
believe a number. MAPS holds coverage.png or island.png, material_id.png, and ambient_occlusion,
world_space_normals, curvature and position for the places. Numpy and pillow only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vtd_morph  # noqa: E402
from vtd_reference import coverage, gray, material_ids, read_image, read_map, region_names, srgb_to_lab  # noqa: E402

CHANNELS = ("color", "gloss", "relief")
SHARE = {"color": 0.5, "gloss": 0.25, "relief": 0.25}
FLOOR = {"color": 0.5, "gloss": 0.008, "relief": 0.006}  # contrast nobody sees (dE, roughness, slope)
UNIT = {"color": 5.0, "gloss": 0.08}                     # a tone error this large costs 63 % of the term
KIND = 0.20  # direction gap at which detail counts as the wrong kind (lines against white noise: 0.17-0.28)
MATCH = {"tone": 1.0, "detail": 1.0, "extra": 1.5, "lack": 0.5}
CHARACTER = {"offset": 1.0, "cause": 1.0, "spread": 0.5, "detail": 1.0, "uneven": 1.0}
SCORES = {"character": CHARACTER, "match": MATCH}
ASKS = {"character": "the same kind of surface, wherever the marks are?", "match": "the marks where the original has them?"}
WORDS = {"offset": "part", "cause": "by place", "spread": "large tone", "detail": "detail", "uneven": "busy/calm",
         "tone": "tone", "extra": "too busy", "lack": "too calm"}
OCTAVES, TONE = 8, 5  # detail at 1, 2 ... 128 texels; tone in blocks of 2^5


def pool(x: np.ndarray, w: np.ndarray) -> tuple:
    """Weighted mean of 2x2 blocks and their mean weight."""
    h = x.shape[0] // 2
    x, w = x.reshape(h, 2, h, 2, -1), w.reshape(h, 2, h, 2, 1)
    s = w.sum((1, 3))
    return ((x * w).sum((1, 3)) / np.maximum(s, 1e-6)).astype(np.float32), (s[..., 0] / 4).astype(np.float32)


def twice(a: np.ndarray) -> np.ndarray:
    return np.repeat(np.repeat(a, 2, 0), 2, 1)


def bending(normal: np.ndarray, area: np.ndarray) -> tuple[float, float]:
    """(share of all the bending of a relief that the sharpest tenth of its texels holds, mean bending per texel of a 1024 map).

    Even noise bends everywhere: 0.196, whatever its strength and size. Flats that meet in edges keep it in the edges: rock 0.25,
    a chipped or folded sheet 0.3 to 0.5. `normal` is 0-1, `area` texels well inside the islands."""
    size = normal.shape[0]
    on = area.astype(np.float32)
    blur = lambda a: vtd_morph.gaussian_filter((a * on).astype(np.float32), 1.5 * size / 1024)  # noqa: E731
    way = normal[..., :3] * 2.0 - 1.0
    up = np.maximum(way[..., 2], 0.2)
    near = np.maximum(blur(on), 1e-3)
    x, y = (blur(a / up) / near for a in (way[..., 0], -way[..., 1]))
    bend = np.sqrt(np.gradient(x, axis=1) ** 2 + 2.0 * np.gradient(x, axis=0) ** 2 + np.gradient(y, axis=0) ** 2)[area > 0] * (size / 1024)
    if not bend.size or float(bend.sum()) <= 0.0:
        return 0.0, 0.0
    cut = len(bend) - max(1, len(bend) // 10)
    return float(np.partition(bend, cut)[cut:].sum() / bend.sum()), float(bend.mean()) * (1024 / size) ** 0.2  # a finer map shows a little more


def octaves(a: np.ndarray, w: np.ndarray, count: int = OCTAVES):
    """One (a, w, detail, ok) per octave k: the image in blocks of 2^k texels, and how far each block is
    from the mean of its 2x2 group: the detail at that scale. ok = blocks on the mesh."""
    for _ in range(count):
        p, pw = pool(a, w)
        ok = (w > 0.5) & (twice(pw) > 0.5)
        yield a, w, np.where(ok, np.sqrt(((a - twice(p)) ** 2).sum(-1)), 0.0).astype(np.float32), ok
        a, w = p, pw


def to_blocks(d: np.ndarray, ok: np.ndarray, blocks: int) -> np.ndarray:
    """Mean detail in each of blocks x blocks tone blocks, 0 where less than a tenth lies on the mesh."""
    m, w = d[..., None], ok.astype(np.float32)
    while m.shape[0] > blocks:
        m, w = pool(m, w)
    return np.where(w > 0.1, m[..., 0], 0.0)


def block_labels(ids: np.ndarray) -> np.ndarray:
    """2x2 blocks of an id map: the id all their covered texels share, else 0."""
    h = ids.shape[0] // 2
    q = ids.reshape(h, 2, h, 2)
    top, low = q.max((1, 3)), np.where(q == 0, 1 << 20, q).min((1, 3))
    return np.where(top == low, top, 0)


def calm_share(dense: np.ndarray, blocks: np.ndarray, floor: float, least: int = 60) -> tuple:
    """Detail in the calmest tenth of a part's blocks over its usual block: (grain at 1-2 texels, marks at
    8-32). In real textures the marks leave calm areas and the grain stays: 0.3-0.9 of it. None where the
    part has too few blocks or no detail of that size."""
    if blocks.sum() < least:
        return None, None
    ratios = []
    for octave in dense[:6]:
        usual = float(np.median(octave[blocks]))
        ratios.append(float(np.percentile(octave[blocks], 10)) / max(usual, 1e-9) if usual > 0.3 * floor else None)
    fine, large = ([r for r in part if r is not None] for part in (ratios[:2], ratios[3:]))
    return tuple(float(np.mean(r)) if r else None for r in (fine, large))


def cloudy(light: np.ndarray, sel: np.ndarray, least: float, times: float, window: int = 7) -> tuple:
    """(share, windows): in how many windows of 2^window texels the tone lies in soft blobs: blocks of 16 to 64 texels are
    over `least` L* off the middle of their neighbours, and over `times` the same at 1 to 4 texels. A real mark has fine
    detail in it and calm paint round it; camouflage has neither. A ramp of the shape is no blob: it sits between its neighbours."""
    def moved(x, dy, dx):
        out = np.zeros_like(x)
        h, w = x.shape
        out[max(dy, 0):h + min(dy, 0), max(dx, 0):w + min(dx, 0)] = x[max(-dy, 0):h + min(-dy, 0), max(-dx, 0):w + min(-dx, 0)]
        return out
    a, w, steps, side = light[..., None].astype(np.float32), sel.astype(np.float32), [], len(sel) >> window
    for _ in range(window):
        x, ok = a[..., 0], w > 0.6
        off, on = [], []
        for dy, dx in ((0, 1), (1, 0)):
            on.append(ok & moved(ok, dy, dx) & moved(ok, -dy, -dx))
            off.append(np.where(on[-1], np.abs(x - (moved(x, dy, dx) + moved(x, -dy, -dx)) / 2), 0))
        both = on[0].astype(np.float32) + on[1]
        steps.append(to_blocks((sum(off) / np.maximum(both, 1)).astype(np.float32), both > 0, side))
        a, w = pool(a, w)
    where = w > 0.4
    fine, blobs = np.stack(steps[:3])[:, where].mean(0), np.stack(steps[4:7])[:, where].mean(0)
    return (float(((blobs > least) & (blobs > times * fine)).mean()) if where.any() else 0.0), int(where.sum())


def shape_columns(cause: list) -> np.ndarray:
    """What the tone of a block can follow: every slice of height, shelter, edges and direction as a column
    of 0 and 1. `cause` is a list of (one value per block, number of slices)."""
    columns = []
    for value, slices in cause:
        cut = np.digitize(value, np.unique(np.quantile(value, np.linspace(0, 1, slices + 1)[1:-1])))
        columns += [(cut == u).astype(float) for u in np.unique(cut)]
    return np.stack(columns, 1)


def follow_shape(tones: list, labels: np.ndarray, weight: np.ndarray, columns: np.ndarray) -> tuple:
    """For each tone (one row per block): how much of its variation inside the regions the shape explains
    (fitted on 7/8 of the blocks, tested on the rest: chance earns 0) and its spread. Then whether the
    first two tones vary in the same places (correlation). Real wear has a cause: 0.2-0.6 of the large
    tone of an original follows its shape, of a random field 0.0."""
    fold, rows, kept = np.arange(len(labels)) * 7919 % 8, [], []
    for tone in tones:
        y = tone.astype(float).reshape(len(labels), -1).copy()
        for u in np.unique(labels):
            y[labels == u] -= np.average(y[labels == u], axis=0, weights=weight[labels == u])
        fit = np.zeros_like(y)
        for i in range(8):
            t = fold != i
            A = columns[t] * weight[t, None]
            fit[~t] = columns[~t] @ np.linalg.solve(A.T @ columns[t] + 0.3 * weight.mean() * np.eye(columns.shape[1]), A.T @ y[t])
        total = float((weight[:, None] * y ** 2).sum())
        rows.append({"follows_shape": round(1 - float((weight[:, None] * (y - fit) ** 2).sum()) / max(total, 1e-9), 2) if total > 1e-9 else 0.0,
                     "spread": round(float(np.sqrt(total / weight.sum())), 3)})
        kept.append(y)
    dot = [float((weight[:, None] * p * q).sum()) for p, q in ((kept[0], kept[-1]), (kept[0], kept[0]), (kept[-1], kept[-1]))]
    return rows, round(dot[0] / max(np.sqrt(dot[1] * dot[2]), 1e-9), 2)


def load(folder: Path, size: int) -> dict:
    """The three channels of a texture set as (size, size, n) arrays."""
    color, rough, normal = (read_map(folder, c, size) for c in ("basecolor", "roughness", "normal"))
    if color is None:
        raise SystemExit(f"no basecolor map in {folder}")
    if color.ndim == 2:
        color = np.repeat(color[..., None], 3, -1)
    for name, data in (("roughness", rough), ("normal", normal)):
        if data is None:
            print(f"note: {folder} has no {name} map: read as even", file=sys.stderr)
    rough = np.full((size, size), 0.5, np.float32) if rough is None else rough
    slope = np.zeros((size, size, 2), np.float32) if normal is None else normal[..., :2] * 2 - 1
    return {"color": srgb_to_lab(color[..., :3]).astype(np.float32), "gloss": rough[..., None].astype(np.float32), "relief": slope}


class Look:
    """Measures the original once; call it with each result folder."""

    def __init__(self, ref: Path, maps: Path, size: int = 2048):
        if size % (1 << OCTAVES):
            raise SystemExit(f"--size {size}: use a multiple of {1 << OCTAVES} (1024, 2048, 4096)")
        self.ref_dir, self.size, self.maps = Path(ref), size, Path(maps)
        self.missing = []
        self.cov = coverage(self.maps, size)
        if self.cov is None:
            raise SystemExit(f"{maps}: no coverage.png, island.png or position.png to tell the mesh from the gutter")
        if (self.maps / "material_ids.json").is_file():
            ids, entries = material_ids(self.maps, size)
        else:
            self.missing.append("material_id.png (the whole object is one region)")
            ids, entries = np.ones((size, size), int), [{"id": 1, "material": "object"}]
        self.ids, names = np.where(self.cov, ids, 0), region_names(entries)
        self.regions = [(i, names[i]) for i in names if (self.ids == i).sum() >= 64]
        self.index = [i for i, _ in self.regions]
        self.up = self.first(["world_space_normals.png"], (0.5, 0.5, 0.5))[..., :3] * 2 - 1
        self.ao = gray(self.first(["ambient_occlusion_mesh.png", "ambient_occlusion.png"], (1.0,)))
        self.far = gray(self.first(["ambient_occlusion_far.png"], None, self.ao))
        self.curve = gray(self.first(["curvature_mesh.png", "curvature.png"], (0.5,)))
        self.high = self.first(["position.png"], (0.5, 0.5, 0.5))[..., 1]
        # Texels nobody sees weigh less: deep in the shelter, facing the ground.
        seen = np.clip(np.minimum(self.ao, self.far * 1.3), 0.05, 1.0) * np.where(self.up[..., 1] < -0.6, 0.1, 1.0)
        self.seen, self.labels = [np.where(self.cov, seen, 0).astype(np.float32)], [self.ids]
        for _ in range(OCTAVES):
            h = self.labels[-1].shape[0] // 2
            self.labels.append(block_labels(self.labels[-1]))
            self.seen.append(self.seen[-1].reshape(h, 2, h, 2).mean((1, 3)))
        ao, far, curve, high, x, y, z = (self.down(m) for m in (self.ao, self.far, self.curve, self.high,
                                                                *np.moveaxis(self.up, -1, 0)))
        self.kinds = {"sheltered": ao < 0.5, "half open": (ao >= 0.5) & (ao < 0.8), "open": ao >= 0.9,
                      "inside": far < 0.25, "edges": curve > 0.54, "creases": curve < 0.46, "up": y > 0.7, "down": y < -0.7,
                      "+x": x > 0.7, "-x": x < -0.7, "+z": z > 0.7, "-z": z < -0.7, "low": high < 0.25, "high": high > 0.75}
        area = np.array([self.seen[0][self.ids == i].sum() for i in self.index], float)
        self.weight = area / area.sum()
        self.maps_ref = load(self.ref_dir, size)
        self.ref = self.stats(self.maps_ref)
        flat = {k: v.copy() for k, v in self.maps_ref.items()}
        for i in self.index:
            for c in ("color", "gloss"):
                flat[c][self.ids == i] = np.median(flat[c][self.ids == i], 0)
        flat["relief"][:] = 0
        self.nothing = self.terms(self.stats(flat))

    def first(self, names: list, even: tuple | None, fallback: np.ndarray | None = None) -> np.ndarray:
        """The first of these maps that exists, else an even one (its places are then not told apart)."""
        for name in names:
            if (self.maps / name).is_file():
                return read_image(self.maps / name, self.size)
        if even is None:
            return fallback
        self.missing.append(names[-1])
        return np.full((self.size, self.size, len(even)), even, np.float32)

    def down(self, x: np.ndarray) -> np.ndarray:
        """Mean of a map over the covered texels of each tone block."""
        x, w = x[..., None].astype(np.float32), self.cov.astype(np.float32)
        for _ in range(TONE):
            x, w = pool(x, w)
        return x[..., 0]

    def per_region(self, labels: np.ndarray, seen: np.ndarray, *values: np.ndarray, least: int = 64) -> list:
        """Seen-weighted mean of each value in each region; nan under `least` samples."""
        lab, q = labels.ravel(), seen.ravel()
        n, s = np.bincount(lab, minlength=256), np.maximum(np.bincount(lab, q, 256), 1e-12)
        return [np.where(n >= least, np.bincount(lab, v.ravel() * q, 256) / s, np.nan)[self.index] for v in values]

    # ------------------------------------------------------------ measuring one set
    def stats(self, maps: dict) -> dict:
        """Per channel: the mean detail of each region at each octave (amount), whether it runs in a
        direction (kind), the detail of every tone block at 1-32 texels (dense) and the tone blocks."""
        out = {}
        for c in CHANNELS:
            amount, kind, dense = np.full((len(self.index), OCTAVES), np.nan), np.full((len(self.index), OCTAVES), np.nan), []
            for k, (a, w, d, ok) in enumerate(octaves(maps[c], self.cov.astype(np.float32))):
                if k == TONE:
                    out[c, "tone"] = (a, w)
                amount[:, k] = self.per_region(np.where(ok, self.labels[k], 0), self.seen[k], d)[0]
                if k <= TONE:
                    dense.append(to_blocks(d, ok, self.size >> TONE))
                if k < 5:
                    kind[:, k] = self.direction(a, w, k, slopes=c == "relief")
            out[c, "amount"], out[c, "kind"], out[c, "dense"] = amount, kind, np.stack(dense)
        return out

    def direction(self, a: np.ndarray, w: np.ndarray, k: int, slopes: bool) -> np.ndarray:
        """Per region, how far the 2x2 differences agree on a direction over 8x8 samples of octave k:
        1 for parallel lines, near 0 for noise (the coherence of the structure tensor)."""
        h = a.shape[0] // 2
        q, full = a.reshape(h, 2, h, 2, -1), w.reshape(h, 2, h, 2).min((1, 3)) > 0.5
        if slopes:  # the slopes of a normal map already are the gradient of the height
            e = q - q.mean((1, 3), keepdims=True)
            xx, xy, yy = ((e[..., i] * e[..., j]).mean((1, 3)) for i, j in ((0, 0), (0, 1), (1, 1)))
        else:
            gx, gy = q[:, :, :, 1].sum(1) - q[:, :, :, 0].sum(1), q[:, 1].sum(2) - q[:, 0].sum(2)
            xx, xy, yy = (gx * gx).sum(-1), (gx * gy).sum(-1), (gy * gy).sum(-1)
        j, jw = np.where(full[..., None], np.stack([xx, xy, yy], -1), 0).astype(np.float32), full.astype(np.float32)
        for _ in range(2):
            j, jw = pool(j, jw)
        level = min(k + 3, OCTAVES)
        whole, along = self.per_region(np.where(jw > 0.5, self.labels[level], 0), self.seen[level], j[..., 0] + j[..., 2],
                                       np.sqrt((j[..., 0] - j[..., 2]) ** 2 + 4 * j[..., 1] ** 2), least=32)
        return along / np.maximum(whole, 1e-12)

    # ------------------------------------------------------------ against the original
    def terms(self, res: dict) -> dict:
        """Every error of a set, 0 = as the original, and the two weighted sums the scores come from."""
        out = {}
        for c in CHANNELS:
            f, unit, (a, w) = FLOOR[c], UNIT.get(c), self.ref[c, "tone"]
            b, ok = res[c, "tone"][0], w > 0.3
            q = self.seen[TONE][ok] / max(float(self.seen[TONE][ok].sum()), 1e-9)
            e = {"tone": float((q * (1 - np.exp(-np.linalg.norm(a - b, axis=-1)[ok] / unit))).sum()) if unit else 0.0}
            # Detail earns what it has of the original's amount, down to nothing when it is the wrong kind.
            x, y = res[c, "amount"], self.ref[c, "amount"]
            amount, none = np.minimum((x + f) / (y + f), (y + f) / (x + f)), f / (y + f)
            loud = np.minimum(1, np.nan_to_num(x * y) / (2 * f * f))  # direction means nothing under the floor
            kind = 1 - np.minimum(1, np.nan_to_num(np.abs(res[c, "kind"] - self.ref[c, "kind"])) * loud / KIND)
            alike = np.where(amount > none, none + (amount - none) * kind, amount)
            share = self.weight[:, None] * ~np.isnan(y)

            def mean(v):
                return float((np.nan_to_num(v) * share).sum() / max(float(share.sum()), 1e-9))
            r = (res[c, "dense"][:, ok] + f) / (self.ref[c, "dense"][:, ok] + f)
            e.update(detail=mean(1 - alike), amount=mean(1 - amount), kind=mean(1 - kind),
                     extra=float((q * np.maximum(0, 1 - 1 / r)).sum(-1).mean()),
                     lack=float((q * np.maximum(0, 1 - r)).sum(-1).mean()))
            e.update(self.region_terms(res, c, a, b, w, f, unit))
            out[c] = {**e, **{f"{n}_error": sum(t * e[k] for k, t in weights.items()) for n, weights in SCORES.items()}}
        return out

    def region_terms(self, res: dict, c: str, a: np.ndarray, b: np.ndarray, w: np.ndarray, f: float, unit: float | None) -> dict:
        """offset, cause, spread and uneven, averaged over the regions by their seen area."""
        total, sums = 0.0, dict.fromkeys(("offset", "cause", "spread", "uneven"), 0.0)
        for i, g in zip(self.index, self.weight):
            m = (w > 0.5) & (self.labels[TONE] == i)
            if m.sum() < 6:
                continue
            total += g
            if unit:
                v = self.seen[TONE][m, None] / self.seen[TONE][m].sum()
                mean_a, mean_b = (a[m] * v).sum(0), (b[m] * v).sum(0)
                va, vb = a[m] - mean_a, b[m] - mean_b
                sa, sb = (np.sqrt((v * z ** 2).sum()) + f for z in (va, vb))
                sums["offset"] += g * (1 - np.exp(-np.linalg.norm(mean_a - mean_b) / unit))
                sums["spread"] += g * (1 - min(sa / sb, sb / sa))
                hit = [(n[m], float(v[n[m]].sum())) for n in self.kinds.values() if n[m].sum() >= 4]
                gaps = [np.sqrt(h) * (1 - np.exp(-np.linalg.norm((vb[n] * v[n]).sum(0) - (va[n] * v[n]).sum(0)) / h / (0.6 * unit)))
                        for n, h in hit if h > 0]
                sums["cause"] += g * sum(gaps) / max(sum(np.sqrt(h) for _, h in hit), 1e-9)
            k = np.linspace(0.05, 0.95, 19)
            qa, qb = (np.quantile(z[c, "dense"][:, m], k, axis=1) + f for z in (self.ref, res))
            sums["uneven"] += g * float((1 - np.minimum(qa / qb, qb / qa)).mean())
        return {k: float(v / max(total, 1e-9)) for k, v in sums.items()}

    def result(self, folder: Path) -> tuple:
        """(maps, stats) of a result folder; the last one is kept, so score and board measure it once."""
        if getattr(self, "last", (None,))[0] != Path(folder):
            maps = load(Path(folder), self.size)
            self.last = Path(folder), maps, self.stats(maps)
        return self.last[1:]

    def __call__(self, folder: Path) -> dict:
        maps, stats = self.result(folder)
        out = self.terms(stats)
        for n, weights in SCORES.items():
            for c in CHANNELS:
                flat = max(self.nothing[c][n + "_error"], 1e-6)
                out[c][n] = 100.0 * (1.0 - out[c][n + "_error"] / flat)
                out[c][n + "_lost"] = {k: 100.0 * t * out[c][k] / flat for k, t in weights.items()}
            out[n] = sum(SHARE[c] * out[c][n] for c in CHANNELS)
        out["detail"] = {}
        for j, (i, name) in enumerate(self.regions):
            if self.weight[j] < 0.02:
                continue
            blocks = self.labels[TONE] == i
            out["detail"][name] = {"share": round(float(self.weight[j]), 3), **{c: {
                "times": ((stats[c, "amount"][j] + FLOOR[c]) / (self.ref[c, "amount"][j] + FLOOR[c])).round(2).tolist(),
                "direction": [s[c, "kind"][j][:4].round(2).tolist() for s in (stats, self.ref)],
                "calm": [[None if v is None else round(v, 2) for v in calm_share(s[c, "dense"], blocks, FLOOR[c])]
                         for s in (stats, self.ref)]} for c in CHANNELS}}
        out["logic"] = {c: self.logic(stats[c, "tone"][0], self.ref[c, "tone"][0]) for c in UNIT}
        out["places"] = self.places(maps)
        return out

    def logic(self, a: np.ndarray, b: np.ndarray) -> dict:
        """How much of the large tone inside the regions follows the shape (height, direction, shelter,
        edges), and whether it sits where the original's does."""
        ok = (self.ref["color", "tone"][1] > 0.5) & (self.labels[TONE] > 0)
        columns = shape_columns([(self.down(x)[ok], k) for x, k in ((self.high, 8), (self.ao, 6), (self.far, 6), (self.curve, 6),
                                                                    *((self.up[..., i], 5) for i in range(3)))])
        rows, same = follow_shape([a[ok], b[ok]], self.labels[TONE][ok], self.seen[TONE][ok].astype(float), columns)
        return {"result": rows[0], "original": rows[1], "same_places": same}

    # ------------------------------------------------------------ places
    def place_masks(self) -> dict:
        n, plain = self.up, (np.abs(self.curve - 0.5) < 0.04) & (self.ao > 0.85)
        return {"convex edges": self.curve > 0.58, "creases": self.curve < 0.42, "open faces": plain, "sheltered": self.ao < 0.5,
                "inside": self.far < 0.25, "faces up": n[..., 1] > 0.7, "faces down": n[..., 1] < -0.7, "side +x": n[..., 0] > 0.7,
                "side -x": n[..., 0] < -0.7, "side +z": n[..., 2] > 0.7, "side -z": n[..., 2] < -0.7,
                "lowest quarter": self.high < 0.25, "top quarter": self.high > 0.75}

    def fine(self, maps: dict) -> dict:
        """Change against the 4x4 block mean: the detail one sees up close."""
        out = {}
        for c in CHANNELS:
            p, w = pool(maps[c], np.ones(maps[c].shape[:2], np.float32))
            out[c] = np.linalg.norm(maps[c] - twice(twice(pool(p, w)[0])), axis=-1)
        return out

    def gaps(self, maps: dict, fine: tuple, s: np.ndarray, base: tuple | None = None) -> tuple:
        """What differs on the texels of s, as (size, words), and the raw gaps. With base (the gaps of the
        whole region) the size is what this place adds to them."""
        shift = maps["color"][s].mean(0) - self.maps_ref["color"][s].mean(0)
        gloss = float(maps["gloss"][s].mean() - self.maps_ref["gloss"][s].mean())
        ratio = {c: float(np.log2((fine[1][c][s].mean() + FLOOR[c]) / (fine[0][c][s].mean() + FLOOR[c]))) for c in CHANNELS}
        s0, g0, r0 = base or (0 * shift, 0.0, dict.fromkeys(CHANNELS, 0.0))
        rows = [(float(np.linalg.norm(shift - s0)) / 2.0,
                 f"color {np.linalg.norm(shift):.1f} dE off (L* {shift[0]:+.1f}, a* {shift[1]:+.1f}, b* {shift[2]:+.1f})"),
                (abs(gloss - g0) / 0.05, f"roughness {gloss:+.2f}")]
        rows += [(1.7 * abs(ratio[c] - r0[c]), f"{2 ** ratio[c]:.1f}x the original's fine {word}")
                 for c, word in (("color", "color detail"), ("gloss", "gloss detail"), ("relief", "relief"))]
        return rows, (shift, gloss, ratio)

    def places(self, maps: dict, limit: int = 12) -> list:
        """What differs in a whole region, then the kinds of place that differ from the rest of their region."""
        fine, rows, total = (self.fine(self.maps_ref), self.fine(maps)), [], float(self.seen[0].sum())
        kinds = self.place_masks()
        for i, name in self.regions:
            inside, base = self.ids == i, None
            for kind, m in {"everywhere": inside, **kinds}.items():
                s = m & inside
                share = float(self.seen[0][s].sum()) / total
                if share < 0.01:
                    continue
                found, raw = self.gaps(maps, fine, s, base)
                base = base or raw
                rows += [(size, share, name, kind, words) for size, words in found]
        rows = sorted((r for r in rows if r[0] > 1), key=lambda r: -r[0] * np.sqrt(r[1]))
        return [{"region": n, "place": k, "share": round(s, 3), "what": t} for v, s, n, k, t in rows[:limit]]

    # ------------------------------------------------------------ board
    def worst(self, s: dict, count: int, crop: int) -> list:
        """Corners (row, column) of the `count` crops that differ most: apart from each other, and another
        part or side of the object before the same one again."""
        block, k = 1 << TONE, crop >> TONE
        heat, w = np.zeros((self.size >> TONE,) * 2), self.seen[TONE]
        for c in CHANNELS:
            heat += SHARE[c] * np.abs(np.log2((s[c, "dense"] + FLOOR[c]) / (self.ref[c, "dense"] + FLOOR[c]))).mean(0)
            if c in UNIT:
                heat += SHARE[c] * (1 - np.exp(-np.linalg.norm(s[c, "tone"][0] - self.ref[c, "tone"][0], axis=-1) / UNIT[c]))

        def area(x):  # sum over every crop-sized window
            y = sum(np.roll(x, -d, 0) for d in range(k))
            return sum(np.roll(y, -d, 1) for d in range(k))[:len(x) - k + 1, :len(x) - k + 1]
        heat = area(heat * w) * (area(w) > 0.3 * k * k * w.max())
        side = np.stack([self.kinds[n] for n in ("up", "down", "+x", "-x", "+z", "-z")])
        kind = self.labels[TONE] * 8 + np.where(side.any(0), side.argmax(0) + 1, 0)
        kind = np.roll(kind, (-(k // 2), -(k // 2)), (0, 1))[:len(heat), :len(heat)]  # at each window's middle
        out = []
        for _ in range(count):
            y, x = np.unravel_index(np.argmax(heat), heat.shape)
            if heat[y, x] <= 0:
                break
            heat = np.where(kind == kind[y, x], 0.6 * heat, heat)
            heat[max(y - k + 1, 0):y + k, max(x - k + 1, 0):x + k] = 0
            out.append((int(y) * block, int(x) * block))
        return out

    def board(self, folder: Path, out: Path, count: int = 4, crop: int = 256) -> Path:
        """DIR/worst_places.jpg: the places that differ most at full resolution, original beside result,
        as color, gloss and relief. What an average hides (a missing crease net, missing print) shows here."""
        from vtd_compare import font
        out, (maps, stats) = Path(out), self.result(folder)
        color = [read_map(Path(p), "basecolor", self.size)[..., :3] for p in (self.ref_dir, folder)]
        fine, kinds, names = (self.fine(self.maps_ref), self.fine(maps)), self.place_masks(), dict(self.regions)
        spots, head, line, gap = self.worst(stats, count, crop), 34, 26, 6
        sheet = Image.new("RGB", (6 * crop + 2 * gap, head + len(spots) * (crop + line)), (24, 24, 24))
        draw = ImageDraw.Draw(sheet)
        for i, title in enumerate(("color: original", "result", "gloss (dark = glossy): original", "result", "relief: original", "result")):
            draw.text((i * crop + i // 2 * gap + 6, 8), title, fill=(235, 235, 235), font=font(16))
        for n, (y, x) in enumerate(spots):
            cut = np.s_[y:y + crop, x:x + crop]
            mesh = self.cov[cut]
            part = np.bincount(self.ids[cut].ravel(), self.seen[0][cut].ravel(), 256)
            region = int(np.argmax(part[1:]) + 1)
            here = np.zeros_like(self.cov)
            here[cut] = self.ids[cut] == region
            place = [k for k, m in kinds.items() if k != "open faces" and m[here].mean() > 0.6][:2]
            what = sorted(self.gaps(maps, fine, here)[0], reverse=True)[:2]
            panels, note = self.panels([a[cut] for a in color], [m[c][cut] for c in ("gloss", "relief") for m in (self.maps_ref, maps)], mesh)
            top = head + n * (crop + line)
            for i, panel in enumerate(panels):
                panel = np.where(mesh[..., None], panel, 0.09)
                sheet.paste(Image.fromarray((np.clip(panel, 0, 1) * 255 + 0.5).astype(np.uint8)), (i * crop + i // 2 * gap, top + line))
            draw.text((6, top + 4), f"{n + 1}. {', '.join([names[region], *place])} (u {(x + crop / 2) / self.size:.2f}, v "
                      f"{1 - (y + crop / 2) / self.size:.2f}): " + "; ".join(w for _, w in what) + note, fill=(255, 214, 120), font=font(15))
        out.mkdir(parents=True, exist_ok=True)
        sheet.save(out / "worst_places.jpg", quality=95, subsampling=0)
        return out / "worst_places.jpg"

    @staticmethod
    def panels(color: list, data: list, mesh: np.ndarray) -> tuple:
        """The six pictures of one place. Dark color is brightened, roughness stretched and relief lit
        the same way on both sides, always measured on the original."""
        bright = float(np.percentile(color[0][mesh].max(-1), 99))
        gain = float(np.clip(0.75 / max(bright, 1e-3), 1.0, 5.0)) if bright < 0.6 else 1.0
        low, high = np.percentile(data[0][mesh], [2, 98])
        middle, half = (low + high) / 2, max((high - low) / 2, 0.06)
        lit = [(d[..., 0] - d[..., 1]) for d in data[2:]]  # light from the upper left
        scale = 0.16 / max(float(lit[0][mesh].std()), 0.02)
        out = [c * gain for c in color] + [np.repeat(0.5 + (d - middle) / (2.4 * half), 3, -1) for d in data[:2]]
        out += [np.repeat((0.5 - scale * d)[..., None], 3, -1) for d in lit]
        return out, f"  [color brightened {gain:.1f}x on both sides]" if gain > 1 else ""


def report(r: dict, look: Look, result: str = "result") -> str:
    """The printed block."""
    lines = [f"{result} against {look.ref_dir}, {look.size} px (100 = the original, 0 = every part filled flat)", "",
             f"{'':<11}{'all':>5}{'color':>8}{'gloss':>8}{'relief':>8}"]
    lines += [f"{n:<11}{r[n]:5.0f}" + "".join(f"{r[c][n]:8.0f}" for c in CHANNELS) + f"   {ASKS[n]}" for n in SCORES]
    lines += ["", f"{'points lost':<11}" + " | ".join("".join(f"{WORDS[t]:>11}" for t in w) for w in SCORES.values())]
    for c in CHANNELS:
        cells = lambda n: "".join(f"{'-':>11}" if c not in UNIT and t in ("offset", "cause", "spread", "tone")  # noqa: E731
                                  else f"{r[c][n + '_lost'][t]:11.0f}" for t in SCORES[n])
        lines.append(f"  {c:<9}" + " | ".join(cells(n) for n in SCORES))
    lines += ["", f"{'detail, times the original at':<36}" + "".join(f"{1 << k:5d}" for k in range(OCTAVES)) + "  texels"]
    for name, part in r["detail"].items():
        for c in CHANNELS:
            d, notes = part[c], []
            mine, orig = d["direction"]
            turn = [a - b for a, b, t in zip(mine[:3], orig[:3], d["times"]) if a == a and b == b and t > 0.3]
            worst = max(turn, key=abs) if turn else 0.0
            if abs(worst) >= 0.12:
                notes.append("more like noise than the original" if worst < 0 else "more streaky or edgy than the original")
            mine, orig = d["calm"]
            if None not in (mine[0], orig[0]) and mine[0] < 0.7 * orig[0]:
                notes.append(f"calm places lose their grain ({mine[0]:.2f} of the usual, original {orig[0]:.2f})")
            label = f"{name[:20]} ({100 * part['share']:.0f} %)" if c == "color" else ""
            lines.append(f"  {label:<27} {c:<6}" + "".join("    -" if v != v else f"{v:5.1f}" for v in d["times"])
                         + ("   " + "; ".join(notes) if notes else ""))
    lines += ["", "large tone (original)   follows the shape   spread            same places as the original"]
    for c, v in r["logic"].items():
        a, b = v["result"], v["original"]
        shape = f"{100 * a['follows_shape']:.0f} % ({100 * b['follows_shape']:.0f} %)"
        lines.append(f"  {c:<22}{shape:<20}{'%.3g (%.3g)' % (a['spread'], b['spread']):<18}{v['same_places']:+.2f}")
    lines += ["", "differs most (share of what is seen; a whole part first, then places that differ from the rest of it)"]
    lines += [f"  {p['region']}, {p['place']} ({100 * p['share']:.0f} %): {p['what']}" for p in r["places"]] or ["  nothing over the limit"]
    if look.missing:
        lines += ["", f"not in {look.maps}, so not judged: {', '.join(look.missing)}"]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ref", type=Path, help="folder of the original's maps")
    ap.add_argument("res", type=Path, help="folder of the result's maps")
    ap.add_argument("maps", type=Path, help="baked maps with the original's regions (maps_ref)")
    ap.add_argument("--size", type=int, default=2048, help="2048 by default: at 1024 the finest detail is gone")
    ap.add_argument("--json", type=Path, help="write every number here")
    ap.add_argument("--board", type=Path, help="write worst_places.jpg (original beside result) into this folder")
    a = ap.parse_args()
    look = Look(a.ref, a.maps, a.size)
    r = look(a.res)
    print(report(r, look, str(a.res)))
    if a.json:
        a.json.write_text(json.dumps(r, indent=1), encoding="utf-8")
    if a.board:
        print(f"\nboard: {look.board(a.res, a.board)}")


if __name__ == "__main__":
    main()
