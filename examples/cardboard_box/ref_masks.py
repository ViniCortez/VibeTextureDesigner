"""Regions of the Poly Haven cardboard_box_01 taken from its own textures (rule 51).

  python examples/cardboard_box/ref_masks.py <ref dir> <maps dir>

The box is one UV island, so the island vote of `vtd_reference.py ids` cannot split it. This
reads the regions per texel instead and writes, into the maps folder:
  tape_mask_ref.png   packing tape: roughness under 0.5 (the film is glossier than the board)
  strap_mask_ref.png  the white strap: pale, low-chroma texels in long thin runs
  tear_mask_ref.png   the torn seam's dark slit: L* under 32
  material_id.png + material_ids.json   the ruler for `vtd_reference.py compare`: kraft 1,
                      tape 2, strap 3 (the tear stays in kraft), each grown into the gutter.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import vtd_morph as ndi  # noqa: E402
from vtd_reference import srgb_to_lab, to_hex  # noqa: E402

ref, maps = Path(sys.argv[1]), Path(sys.argv[2])
rough = np.asarray(Image.open(ref / "roughness.png")).astype(np.float64)
rough = rough / (65535.0 if rough.max() > 255 else 255.0)
rough = rough if rough.ndim == 2 else rough[..., 0]
bc = np.asarray(Image.open(ref / "basecolor.png").convert("RGB")).astype(np.float32) / 255.0
lab = srgb_to_lab(bc)
isl = np.asarray(Image.open(maps / "island.png").convert("RGB"))
cover = (isl[..., 0] > 0) | (isl[..., 1] > 0)


def keep_big(m, min_area, min_len=0):
    lab_, n = ndi.label(m)
    out = np.zeros_like(m)
    for i, sl in enumerate(ndi.find_objects(lab_), 1):
        comp = lab_[sl] == i
        if comp.sum() >= min_area and max(comp.shape) >= min_len:
            out[sl] |= comp
    return out


tape = ndi.binary_closing(ndi.binary_opening((rough < 0.5) & cover, iterations=3), iterations=4)
tape = ndi.binary_fill_holes(keep_big(tape, 3000)) & cover
chroma = np.hypot(lab[..., 1], lab[..., 2])
strap = cover & ~tape & (chroma < 16) & (lab[..., 0] > 62)
strap = keep_big(ndi.binary_closing(ndi.binary_opening(strap, iterations=2), iterations=2), 1500, 150) & cover
tear = ndi.binary_closing(ndi.binary_opening((lab[..., 0] < 32) & cover, iterations=1), iterations=2)
tear = ndi.binary_dilation(keep_big(tear, 150), iterations=1) & cover

ids = np.where(tape, 2, 1).astype(np.uint8)
ids[strap] = 3
idx = ndi.distance_transform_edt(~cover, return_distances=False, return_indices=True)
ids = ids[idx[0], idx[1]]
Image.fromarray(np.stack([ids, np.zeros_like(ids), np.zeros_like(ids)], -1)).save(maps / "material_id.png")
entries = []
for i, (name, cls, sel, r) in enumerate([("kraft", "paper", cover & ~tape & ~strap, 0.6),
                                          ("tape", "plastic", tape, 0.45), ("strap", "plastic", strap, 0.54)], 1):
    med = np.median(bc[sel], 0)
    entries.append({"id": i, "object": "reference", "slot": 0, "material": name, "class": cls,
                    "color": [round(float(v), 4) for v in med], "metallic": 0.0, "roughness": r,
                    "alpha": 1.0, "transmission": 0.0, "swatch": to_hex(med)})
(maps / "material_ids.json").write_text(json.dumps(
    {"encoding": "material_id.png red = id / 255", "source": "examples/cardboard_box/ref_masks.py",
     "entries": entries}, indent=1), encoding="utf-8")
for name, m in (("tape", tape), ("strap", strap), ("tear", tear)):
    Image.fromarray((m * 255).astype(np.uint8)).save(maps / f"{name}_mask_ref.png")
    print(f"{name}: {100 * m[cover].mean():.2f} % of the island texels")
