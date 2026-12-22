"""Regions of the Poly Haven Ottoman_01 taken from its own textures and UV islands (rule 52).

  python examples/ottoman/ref_masks.py <ref dir> <maps dir>

Writes into the maps folder:
  material_id.png + material_ids.json   the ruler for `vtd_reference.py compare`:
                      1 leather on the open faces (top and the three tiers' sides, AO >= 0.6),
                      2 leather in the gaps (the ledges and undersides between the tiers, AO < 0.6),
                      3 the wooden bottom board (inside the leather wrapped round its edges), 4 the black feet; each grown into the gutter.
  stitch_mask_ref.png the pale thread of the seams: L* over 28 and chroma under 14 on the
                      leather, thin runs (about 2 % of the leather).
Islands (bake with --island): 30 is the bottom board, 49-54 the feet, every other island is leather.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import vtd_morph as ndi  # noqa: E402
from vtd_reference import island_ids, srgb_to_lab, to_hex  # noqa: E402

ref, maps = Path(sys.argv[1]), Path(sys.argv[2])
size = 2048
bc = np.asarray(Image.open(ref / "basecolor.png").convert("RGB")).astype(np.float32) / 255.0
lab = srgb_to_lab(bc)
isl = island_ids(maps, size)
cover = isl > 0
ao = np.asarray(Image.open(maps / "ambient_occlusion.png")).astype(np.float32)
ao = (ao / (65535.0 if ao.max() > 255 else 255.0))
ao = ao[..., 0] if ao.ndim == 3 else ao
# the bottom board is wood inside a band of leather wrapped round its edges (and leather corner tabs)
chroma = np.hypot(lab[..., 1], lab[..., 2])
board = (isl == 30) & (lab[..., 0] > 24) & (chroma > 9)
board = ndi.binary_fill_holes(ndi.binary_closing(ndi.binary_opening(board, iterations=3), iterations=6))
wood = board & (isl == 30)
feet = np.isin(isl, [49, 50, 51, 52, 53, 54])
leather = cover & ~wood & ~feet
gap = leather & (ndi.gaussian_filter(ao, 3) < 0.6)
thread = leather & (lab[..., 0] > 28) & (chroma < 14)
thread = ndi.binary_dilation(thread, iterations=1) & leather

ids = np.where(gap, 2, 1).astype(np.uint8)
ids[wood] = 3
ids[feet] = 4
idx = ndi.distance_transform_edt(~cover, return_distances=False, return_indices=True)
ids = ids[idx[0], idx[1]]
Image.fromarray(np.stack([ids, np.zeros_like(ids), np.zeros_like(ids)], -1)).save(maps / "material_id.png")
entries = []
for i, (name, cls, sel, r) in enumerate([("leather_open", "leather", leather & ~gap & ~thread, 0.4),
                                          ("leather_gaps", "leather", gap & ~thread, 0.74),
                                          ("wood", "wood", wood, 0.79), ("feet", "paint", feet, 0.3)], 1):
    med = np.median(bc[sel], 0)
    entries.append({"id": i, "object": "reference", "slot": 0, "material": name, "class": cls,
                    "color": [round(float(v), 4) for v in med], "metallic": 0.0, "roughness": r,
                    "alpha": 1.0, "transmission": 0.0, "swatch": to_hex(med)})
    print(f"{name}: {100 * sel.mean():.2f} % of the texture, median {to_hex(med)}")
(maps / "material_ids.json").write_text(json.dumps(
    {"encoding": "material_id.png red = id / 255", "source": "examples/ottoman/ref_masks.py",
     "entries": entries}, indent=1), encoding="utf-8")
Image.fromarray((thread * 255).astype(np.uint8)).save(maps / "stitch_mask_ref.png")
print(f"stitches: {100 * thread[leather].mean():.2f} % of the leather")
