"""Material regions, per-material wear rules, wear intensity and run-off between parts.

bake_mesh_maps.py writes material_id.png (one flat id per object and material slot) and
material_ids.json (names plus the source material's own color, metallic, roughness and
alpha). This module turns them into material classes (paint, metal, chrome, rubber,
glass, lens, plastic, wood, fabric, leather, ceramic, paper, stone) so the compositor can:

  - clip a layer to some classes or slots ("only" / "except" on a layer, or the mask source
    {"source": "material", "class": "rubber"});
  - apply wear rules per class (library/material_rules.json): rubber gets no chips, rust or
    metallic shine; glass gets no chips or rust; chrome does not fade; ...
  - let rust stain a neighbour only as run-off ("runoff" rule): rubber next to rusted metal
    gets a little rust dust below the rust, as color and roughness only;
  - scale every wear layer with one global intensity ("wear": "light" | "medium" | "heavy").

  python tools/vtd_regions.py <maps dir> [--classes '{"*Hose*": "rubber"}']

prints the regions found, their class and why, and the share of the texture they cover.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from pathlib import Path

import numpy as np

LIBRARY = Path(__file__).resolve().parent.parent / "library"
CLASSES = ("paint", "metal", "chrome", "rubber", "glass", "lens", "plastic", "wood", "fabric", "leather", "ceramic", "paper", "stone", "unknown")
EFFECTS = ("chips", "wear", "rust", "dirt", "dust", "fade", "scratches", "stains")

# Whole words in object or material names (English and Portuguese, a plural "s" or "es" allowed), checked in this order. By
# the start of a word "armchair" would be painted metal (arm), "light_grey_plastic" a lamp, "pintura" bare metal (pin).
SHADES = r"gr[ae]y|blue|green|brown|red|yellow|orange|beige|wood|metal|steel|plastic|leather|fabric|paint|oak|pine|colou?r|tan|pink"
KEYWORDS = [
    ("lens", rf"lamp|light(?![_ ]?(?:{SHADES}))|lantern|lanterna|farol|farois|headlight|taillight|taillamp|lens|lense|lente|reflector|refletor|beacon|giroflex|pisca|indicator|blinker"),
    ("glass", r"glass|vidro|window|janela|windshield|windscreen|para_?brisas?|vitre|vitrine"),
    ("rubber", r"rubber|borracha|hose|mangueira|tire|tyre|pneu|gasket|seal|vedacao|vedacoes|vedante|grommet|wiper|limpador|bellow|sanfona|bumper_pad"),
    ("chrome", r"chrome|chromed|cromo|cromad[oa]|piston|pistao|pistoes|rod|haste|polished|polid[oa]|mirror_frame"),
    ("leather", r"leather|leatherette|couro|suede|camurca|hide"),
    ("paper", r"cardboard|papelao|carton|kraft|paper|papel"),
    ("ceramic", r"ceramic|ceramica|porcelain|porcelana|stoneware|earthenware|pottery|glaze|glazed|esmalte_ceramico|terracotta|terracota|faience|faianca|clay|barro|louca"),
    ("wood", r"wood|wooden|madeira|plank|tabua|timber|oak|pine|walnut|plywood|carvalho|pinho|compensado"),
    ("plastic", r"plastic|plastico|plastica|pvc|polymer|polimero|nylon|acrylic|acrilico|bakelite"),
    ("paint", r"paint|painted|painting|pintura|pintad[oa]|tinta|enamel|enamell?ed|esmalte"),
    ("fabric", r"fabric|tecido|cloth|seat|banco|upholstery|upholstered|estofad[oa]|estofamento|cushion|almofada|canvas|lona|armchair|poltrona|sofa"),
    ("stone", r"concrete|concreto|cement|cimento|stone|pedra|brick|tijolo|plaster|gesso|reboco"),
    ("metal", r"steel|aco|iron|ferro|metal|metallic|metalic[oa]|alumini?um|aluminio|brass|latao|copper|cobre|bronze|zinc|zinco|tin|lata|bolt|parafuso|screw|nut|porca|teeth|dente|"
              r"track|esteira|chain|corrente|exhaust|escape|pin|pino|hinge|dobradica"),
    ("paint", r"body|carroceria|chassis|chassi|frame|boom|arm|bucket|cacamba|cabin|cabine|hood|capo|panel|painel|paineis|door|porta"),
]


def _norm(text: str) -> str:
    import unicodedata
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", text)  # TailLamp -> Tail_Lamp
    return text.lower()


def _color_hint(entry: dict) -> tuple[str, str] | None:
    """Unmistakable classes from a color-id color (bake --id-attribute), which names cannot
    give when one part holds several materials: saturated red/amber = a lamp lens, near-white
    neutral grey = chrome or polished metal."""
    if not entry.get("id_color"):
        return None
    r, g, b = (int(entry["id_color"][i:i + 2], 16) / 255.0 for i in (1, 3, 5))
    top, low = max(r, g, b), min(r, g, b)
    saturation = (top - low) / top if top > 0 else 0.0
    if r > 0.45 and saturation > 0.85 and g < 0.25:
        return "lens", f"red color id {entry['id_color']}"
    if low > 0.78 and saturation < 0.08:
        return "chrome", f"near-white color id {entry['id_color']}"
    return None


def classify(entry: dict) -> tuple[str, str]:
    """Class of a material slot and the reason: a class written in material_ids.json (e.g. by
    vtd_reference.py ids), its color id, its names, then its values."""
    if entry.get("class") in CLASSES:
        return entry["class"], "class set in material_ids.json"
    hint = _color_hint(entry)
    if hint:
        return hint
    names = _norm(f"{entry.get('material', '')} {entry.get('object', '')}")
    for cls, pattern in KEYWORDS:
        match = re.search(rf"(?<![a-z])(?:{pattern})(?:s|es)?(?![a-z])", names)  # whole words: no "rod" in "product" or "rodeo"
        if match:
            return cls, f"name contains '{match.group(0)}'"
    alpha = entry.get("alpha", 1.0)
    if entry.get("transmission", 0.0) > 0.5 or alpha < 0.6:
        return "glass", "transparent material"
    metallic, rough = entry.get("metallic", 0.0), entry.get("roughness", 0.5)
    if metallic > 0.7:
        return ("chrome", "metallic and glossy") if rough < 0.2 else ("metal", "metallic material")
    color = entry.get("color")
    if color is not None and max(color) < 0.06 and rough > 0.6:
        return "rubber", "near-black and rough"
    return "unknown", "no hint in names or values"


def _matches(entry: dict, pattern: str) -> bool:
    """fnmatch against the material, the object, "object/material", and with a color id (bake
    --id-attribute) the same followed by the color: "*Hoses*#3c3f42", "#dadddf", "TS_Body#000000"."""
    material, obj, color = entry.get("material", ""), entry.get("object", ""), entry.get("id_color", "")
    keys = [material, obj, f"{obj}/{material}"]
    if color:
        keys += [color, f"{material}{color}", f"{obj}{color}", f"{obj}/{material}{color}"]
    return any(fnmatch.fnmatchcase(_norm(k), _norm(pattern)) for k in keys)


def load_rules(overrides: dict | None = None) -> dict:
    rules = json.loads((LIBRARY / "material_rules.json").read_text(encoding="utf-8"))["classes"]
    for cls, values in (overrides or {}).items():
        rules.setdefault(cls, dict(rules.get("unknown", {})))
        rules[cls].update(values)
    return rules


class Regions:
    """Material id map of one texture set, with classes, rules and the masks derived from them."""

    def __init__(self, maps: Path, size: int, class_overrides: dict | None = None,
                 rule_overrides: dict | None = None):
        self.size = size
        self.available = (maps / "material_id.png").is_file() and (maps / "material_ids.json").is_file()
        self.entries: list = []
        self.ids = np.zeros((size, size), np.int32)
        if self.available:
            self.entries = json.loads((maps / "material_ids.json").read_text(encoding="utf-8"))["entries"]
            self.ids = load_ids(maps / "material_id.png", size, [e["id"] for e in self.entries])
        for entry in self.entries:
            cls, why = classify(entry)
            for pattern, forced in (class_overrides or {}).items():
                if _matches(entry, pattern):
                    cls, why = forced, f"recipe material_classes '{pattern}'"
            if cls not in CLASSES:
                raise SystemExit(f"material_classes: unknown class {cls!r}; classes: {', '.join(CLASSES)}")
            entry["class"], entry["why"] = cls, why
        self.rules = load_rules(rule_overrides)
        self._cache: dict = {}

    # ------------------------------------------------------------ masks
    def select(self, selector) -> np.ndarray:
        """1 where the texel's material matches: a class name, a list, or {"class": ..., "name": ...}."""
        if isinstance(selector, str):
            selector = {"class": selector} if selector in CLASSES else {"name": selector}
        elif isinstance(selector, list):
            selector = {"class": [s for s in selector if s in CLASSES], "name": [s for s in selector if s not in CLASSES]}
        classes = selector.get("class") or []
        classes = [classes] if isinstance(classes, str) else classes
        names = selector.get("name") or []
        names = [names] if isinstance(names, str) else names
        key = json.dumps([sorted(classes), sorted(names)])
        if key not in self._cache:
            picked = [e["id"] for e in self.entries
                      if e["class"] in classes or any(_matches(e, n) for n in names)]
            if not self.available:
                # No material ids baked: everything is one "unknown" region.
                mask = np.full((self.size, self.size), 1.0 if "unknown" in classes else 0.0, np.float32)
            else:
                mask = np.isin(self.ids, picked).astype(np.float32)
            self._cache[key] = mask
        return self._cache[key]

    def allow(self, effect: str) -> tuple[np.ndarray, np.ndarray] | None:
        """(full, runoff) masks for an effect: how much of it each texel's class takes as is, and
        where it may only arrive as run-off from a neighbour. None when every class takes it."""
        if not self.available or effect not in EFFECTS:
            return None
        key = f"allow:{effect}"
        if key not in self._cache:
            full = np.zeros((self.size, self.size), np.float32)
            runoff = np.zeros((self.size, self.size), np.float32)
            restricted = False
            for cls in CLASSES:
                rule = self.rules.get(cls, {}).get(effect, 1.0)
                region = self.select({"class": cls})
                if rule == "runoff":
                    runoff += region
                    restricted = True
                else:
                    full += region * float(rule)
                    restricted |= float(rule) != 1.0
            full += (self.ids == 0)  # texels outside the mesh keep the layer (padding)
            self._cache[key] = (np.clip(full, 0, 1), np.clip(runoff, 0, 1)) if restricted else None
        return self._cache[key]

    def nonmetal(self) -> np.ndarray | None:
        """1 on classes that can never be metallic (rubber, glass, plastic, ...)."""
        if not self.available:
            return None
        classes = [c for c in CLASSES if self.rules.get(c, {}).get("metallic", True) is False]
        mask = self.select({"class": classes})
        return mask if mask.any() else None

    def report(self) -> list:
        total = max(1, int((self.ids > 0).sum()))
        return [{"id": e["id"], "object": e["object"], "material": e["material"],
                 **({"id_color": e["id_color"]} if e.get("id_color") else {}), "class": e["class"],
                 "why": e["why"], "share": round(float((self.ids == e["id"]).sum()) / total, 4)}
                for e in self.entries]


def load_ids(path: Path, size: int, known: list) -> np.ndarray:
    """material_id.png to integer ids, resized by nearest neighbour (ids never blend)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from vtd_image import read_png16_rgb
    data = read_png16_rgb(path)
    if data is None:
        from PIL import Image
        data = np.asarray(Image.open(path).convert("RGB"), np.float32) / 255.0
    ids = np.rint(data[..., 0] * 255.0).astype(np.int32)
    ids[~np.isin(ids, known)] = 0
    if ids.shape[0] != size:
        pick = ((np.arange(size) + 0.5) * ids.shape[0] / size).astype(np.int64)
        ids = ids[pick][:, pick]
    return ids


# ---------------------------------------------------------------- wear intensity
LEVELS = {"none": 0.0, "light": 0.25, "medium": 0.5, "heavy": 0.85}


def intensity_value(value) -> float:
    if isinstance(value, str):
        if value not in LEVELS:
            raise SystemExit(f"wear {value!r}: use light, medium, heavy, none or a number 0-1")
        return LEVELS[value]
    return float(np.clip(value, 0.0, 1.0))


def apply_intensity(mask: np.ndarray, level: float, blur=None, noise=None) -> np.ndarray:
    """Scales a wear mask down (light) or up (heavy), keeping its shape and soft edges.

    medium (0.5) returns the mask unchanged, so recipes tuned before this option keep their
    look with "wear": "medium". Lighter wear (1) drops whole stretches of the wear with large
    3D noise, the way a lightly used machine is worn on some edges and not others, (2) erodes
    what is left from its border, so small specks vanish and big patches keep their core, and
    (3) lowers the opacity a little. Heavier wear grows the patches and fills their outskirts.
    blur(mask, px) is the compositor's island-aware blur, noise() a 0-1 3D noise field
    with features of about half a meter."""
    if abs(level - 0.5) < 1e-6:
        return mask
    if level <= 0.0:
        return np.zeros_like(mask)
    if level < 0.5:
        k = min((0.5 - level) / 0.25, 2.0)  # 1 at light, 2 at none
        if noise is not None:
            cut = 0.3 * k
            mask = mask * np.clip((noise() - cut + 0.12) / 0.24, 0.0, 1.0)
        if blur is not None:
            soft = blur(mask, 6.0 * k)
            mask = mask * np.clip((soft - 0.25 * k) / 0.35, 0.0, 1.0)
        threshold, gamma, opacity = 0.06 * k, 1.0 + 0.2 * k, 1.0 - 0.1 * k
        out = np.clip((mask - threshold) / max(1.0 - threshold, 1e-3), 0.0, 1.0) ** gamma
        return (out * max(opacity, 0.0)).astype(np.float32)
    k = (level - 0.5) / 0.35  # 1 at heavy
    if blur is not None:
        mask = np.maximum(mask, np.clip(blur(mask, 6.0 * k) * (1.0 + 1.2 * k), 0.0, 1.0))
    gain = 1.0 + 0.4 * k
    return (1.0 - (1.0 - np.clip(mask * gain, 0.0, 1.0)) ** (1.0 + 0.4 * k)).astype(np.float32)


# ---------------------------------------------------------------- effects
PRESET_EFFECTS = {
    "edge_chips": "chips", "edge_wear": "wear", "handling_wear": "wear", "varnish_wear": "wear", "rust_edges": "rust",
    "rust_spots": "rust", "drips": "stains", "water_stains": "stains", "cavity_dirt": "dirt",
    "ground_dirt": "dirt", "top_dust": "dust", "sun_fade": "fade", "surface_scratches": "scratches",
}


def layer_effect(layer: dict) -> str:
    """The wear category of a layer: its "effect" key, else the preset its mask uses."""
    if "effect" in layer:
        effect = layer["effect"]
        if effect not in EFFECTS + ("base", "decal"):
            raise SystemExit(f"{layer.get('name')}: effect {effect!r}; use one of {', '.join(EFFECTS)}, base, decal")
        return effect
    if "decal" in layer:
        return "decal"

    def find(spec):
        if isinstance(spec, dict):
            if spec.get("source") == "preset" and spec.get("name") in PRESET_EFFECTS:
                return PRESET_EFFECTS[spec["name"]]
            for value in (spec.get("source"), *(spec.get("ops") or [])):
                found = find(value)
                if found:
                    return found
        return None

    return find(layer.get("mask")) or "base"


# ---------------------------------------------------------------- run-off
def runoff(source: np.ndarray, target: np.ndarray, meters: np.ndarray, valid: np.ndarray,
           reach: float = 0.06, drop: float = 0.25) -> np.ndarray:
    """How much of `source` (e.g. rust on metal) reaches each `target` texel in 3D.

    Works across UV islands: texels are splatted into a voxel grid of about reach / 2, the
    grid is spread by `reach` sideways and `drop` downwards (run-off flows down), and read
    back at the target texels. Returns 0-1, high next to and below strong source."""
    hit = valid & (target > 0)
    src = valid & (source > 0.05)
    out = np.zeros(source.shape, np.float32)
    if not hit.any() or not src.any():
        return out
    lo = meters[valid].min(axis=0)
    span = meters[valid].max(axis=0) - lo
    cell = max(reach / 2.0, float(np.cbrt(np.prod(span + 1e-3) / 8e6)))  # at most ~8M voxels
    dims = np.maximum(1, np.ceil((span + 1e-6) / cell).astype(np.int64) + 1)
    index = lambda p: tuple(np.clip(((p - lo) / cell).astype(np.int64), 0, dims - 1).T)
    grid = np.zeros(dims, np.float32)
    np.maximum.at(grid, index(meters[src]), source[src].astype(np.float32))
    side = max(1, int(round(reach / cell)))
    down = max(side, int(round(drop / cell)))
    for axis in (0, 2):  # sideways spread with a falloff
        spread = grid.copy()
        for k in range(1, side + 1):
            w = 1.0 - k / (side + 1)
            spread = np.maximum(spread, np.roll(grid, k, axis) * w)
            spread = np.maximum(spread, np.roll(grid, -k, axis) * w)
        grid = spread
    flow = grid.copy()
    for k in range(1, down + 1):  # downwards: a voxel takes what sits above it
        flow = np.maximum(flow, np.roll(grid, -k, 1) * (1.0 - k / (down + 1)))
    up = grid.copy()
    for k in range(1, side + 1):  # a little upwards too (dust settles around)
        up = np.maximum(up, np.roll(grid, k, 1) * (1.0 - k / (side + 1)) * 0.5)
    grid = np.maximum(flow, up)
    out[hit] = grid[index(meters[hit])]
    return out * target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("maps", type=Path)
    parser.add_argument("--size", type=int, default=1024)
    parser.add_argument("--classes", default="{}", help="JSON {pattern: class} overrides")
    args = parser.parse_args()
    regions = Regions(args.maps, args.size, json.loads(args.classes))
    if not regions.available:
        raise SystemExit(f"{args.maps}: no material_id.png / material_ids.json (re-bake with bake_mesh_maps.py)")
    print(json.dumps(regions.report(), indent=1))


if __name__ == "__main__":
    main()
