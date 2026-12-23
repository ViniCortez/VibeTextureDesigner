"""Find and download free scanned PBR materials (CC0) for texturing.

Sources: ambientCG (ambientcg.com) and Poly Haven (polyhaven.com), both CC0.

  python tools/fetch_material.py search "weathered wood" [--source ambientcg|polyhaven|all] [--limit 12]
  python tools/fetch_material.py get polyhaven:weathered_planks --out <dir> [--res 2k] [--format png]
  python tools/fetch_material.py get ambientcg:Wood049 --out <dir> [--res 2K] [--format png]
         also the original maps of a Poly Haven model, to measure against: take them as png
  python tools/fetch_material.py model polyhaven:<model_id> --out <dir>
         downloads a CC0 model's geometry only (glTF + bin, its textures dropped):
         a mesh with UVs ready to be textured
  python tools/fetch_material.py normalize <folder of a downloaded texture
         set> --out <dir>     copies the maps under the normalized names

`get` writes normalized names into <dir>: basecolor, roughness, metallic, normal (OpenGL),
height, ao, opacity (whichever exist; a packed arm map only when one of its three has no file
of its own), plus source.json (id, source, license, real size in meters when known, original
file names). The recipe can then use {"textures": "<dir>"} as a layer. JPG by default, five
times smaller, except the height; a map that something is measured against needs --format png.
Only image files are kept; archives are read in memory and never extracted as-is.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vtd_maps import IMAGE_EXT, NAMES, PACKED, channel_of  # noqa: E402

UA = {"User-Agent": "VibeTextureDesigner-fetch/1.0"}
SCAN_MAPS = ("basecolor", "roughness", "normal", "normal_dx", "height", "ao")  # what a scanned surface layer uses


def log(message: str) -> None:
    print(f"[fetch_material] {message}", file=sys.stderr)


def get_json(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as response:
        return json.load(response)


def get_bytes(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as response:
        return response.read()


def wanted(names: list, channels: tuple = tuple(NAMES)) -> dict:
    """{channel: name} of the maps worth taking out of a list of file or map names: a DirectX normal
    map only without an OpenGL one, a packed map only when it holds one that has no file."""
    found = {}
    for name in names:
        if (channel := channel_of(name)) in channels:
            found.setdefault(channel, name)
    if "normal" in found:
        found.pop("normal_dx", None)
    if all(channel in found for channel in PACKED):
        found.pop("arm", None)
    return found


# ---------------------------------------------------------------- search
def search_ambientcg(query: str, limit: int) -> list[dict]:
    url = ("https://ambientcg.com/api/v2/full_json?type=Material&sort=Popular&include=tagData,dimensionsData"
           f"&limit={limit}&q={urllib.parse.quote(query)}")
    found = get_json(url).get("foundAssets", [])
    return [{"id": f"ambientcg:{a['assetId']}", "tags": a.get("tags", [])[:8],
             "size_m": dimensions_ambientcg(a),
             "preview": f"https://ambientcg.com/view?id={a['assetId']}"} for a in found]


def dimensions_ambientcg(asset: dict):
    dims = asset.get("dimensionX"), asset.get("dimensionY")
    return [d / 100.0 for d in dims] if all(isinstance(d, (int, float)) and d for d in dims) else None


def search_polyhaven(query: str, limit: int) -> list[dict]:
    assets = get_json("https://api.polyhaven.com/assets?t=textures")
    words = query.lower().split()
    scored = []
    for key, asset in assets.items():
        text = " ".join([key, asset.get("name", ""), " ".join(asset.get("tags", [])),
                         " ".join(asset.get("categories", []))]).lower()
        score = sum(word in text for word in words)
        if score:
            scored.append((score, asset.get("download_count", 0), key, asset))
    scored.sort(key=lambda item: (-item[0], -item[1]))
    out = []
    for _, _, key, asset in scored[:limit]:
        dims = asset.get("dimensions")
        out.append({"id": f"polyhaven:{key}", "tags": asset.get("tags", [])[:8],
                    "size_m": [d / 1000.0 for d in dims] if dims else None,
                    "preview": f"https://polyhaven.com/a/{key}"})
    return out


# ---------------------------------------------------------------- download
def save_map(out: Path, target: str, name: str, data: bytes, written: dict) -> None:
    if target in written:
        return
    suffix = Path(name).suffix.lower()
    path = out / f"{target}{suffix}"
    path.write_bytes(data)
    written[target] = {"file": path.name, "original": name}


def get_ambientcg(asset_id: str, res: str, out: Path, fmt: str | None = None) -> dict:
    url = f"https://ambientcg.com/get?file={asset_id}_{res.upper()}-{(fmt or 'jpg').upper()}.zip"
    log(f"downloading {url}")
    archive = zipfile.ZipFile(io.BytesIO(get_bytes(url)))
    written: dict = {}
    files = {Path(info.filename).name: info for info in archive.infolist()  # never trust archive paths
             if not info.is_dir() and Path(info.filename).suffix.lower() in IMAGE_EXT}
    for target, name in wanted([Path(n).stem for n in files]).items():
        name = next(n for n in files if Path(n).stem == name)
        save_map(out, target, name, archive.read(files[name]), written)
    meta = get_json(f"https://ambientcg.com/api/v2/full_json?type=Material&id={asset_id}&include=dimensionsData")
    asset = (meta.get("foundAssets") or [{}])[0]
    return {"maps": written, "size_m": dimensions_ambientcg(asset), "license": "CC0 1.0",
            "page": f"https://ambientcg.com/view?id={asset_id}"}


def closest(variants: dict, res: str) -> dict:
    """The asked resolution ("2k"), else the next smaller one, else the smallest there is."""
    size = lambda name: int("".join(c for c in name if c.isdigit()) or 0)  # noqa: E731
    names = sorted(variants, key=size)
    return variants[max((n for n in names if size(n) <= size(res)), key=size, default=names[0])]


def get_polyhaven(asset_id: str, res: str, out: Path, channels: tuple = SCAN_MAPS, fmt: str | None = None) -> dict:
    files = get_json(f"https://api.polyhaven.com/files/{asset_id}")
    info = get_json(f"https://api.polyhaven.com/info/{asset_id}")
    written: dict = {}
    for target, key in wanted([k for k, v in files.items() if isinstance(v, dict)], channels).items():
        chosen = closest(files[key], res)
        # height keeps its precision as PNG; the other maps are fine (and ~5x smaller) as JPG
        order = (fmt, "png", "jpg") if fmt else ("png", "jpg") if target == "height" else ("jpg", "png")
        url = next((chosen[f] for f in order if chosen.get(f)), next(iter(chosen.values())))["url"]
        log(f"downloading {url}")
        save_map(out, target, Path(urllib.parse.urlparse(url).path).name, get_bytes(url), written)
    dims = info.get("dimensions")
    return {"maps": written, "size_m": [d / 1000.0 for d in dims] if dims else None, "license": "CC0 1.0",
            "page": f"https://polyhaven.com/a/{asset_id}"}


def get_polyhaven_model(asset_id: str, out: Path) -> dict:
    gltf = get_json(f"https://api.polyhaven.com/files/{asset_id}")["gltf"]
    entry = (gltf.get("1k") or gltf[sorted(gltf)[0]])["gltf"]
    doc = json.loads(get_bytes(entry["url"]))
    for rel, item in entry.get("include", {}).items():
        if rel.lower().endswith(".bin"):
            name = Path(rel).name  # never trust remote paths
            (out / name).write_bytes(get_bytes(item["url"]))
            for buffer in doc.get("buffers", []):
                if Path(buffer.get("uri", "")).name == name:
                    buffer["uri"] = name
    for key in ("images", "textures", "samplers"):
        doc.pop(key, None)
    for material in doc.get("materials", []):  # keep the slots, drop the texture references
        material.pop("normalTexture", None)
        material.pop("occlusionTexture", None)
        material.pop("emissiveTexture", None)
        pbr = material.get("pbrMetallicRoughness", {})
        pbr.pop("baseColorTexture", None)
        pbr.pop("metallicRoughnessTexture", None)
    path = out / f"{asset_id}.gltf"
    path.write_text(json.dumps(doc), encoding="utf-8")
    info = get_json(f"https://api.polyhaven.com/info/{asset_id}")
    dims = info.get("dimensions")
    return {"model": path.name, "size_m": [d / 1000.0 for d in dims] if dims else None,
            "polycount": info.get("polycount"), "license": "CC0 1.0", "page": f"https://polyhaven.com/a/{asset_id}"}


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--source", default="all", choices=["all", "ambientcg", "polyhaven"])
    s.add_argument("--limit", type=int, default=12)
    g = sub.add_parser("get")
    g.add_argument("asset", help="ambientcg:<AssetId> or polyhaven:<asset_id>")
    g.add_argument("--out", type=Path, required=True)
    g.add_argument("--res", default="2k")
    g.add_argument("--format", choices=("png", "jpg"), help="every map in this format (default: jpg, the height png)")
    m = sub.add_parser("model")
    m.add_argument("asset", help="polyhaven:<model_id>")
    m.add_argument("--out", type=Path, required=True)
    n = sub.add_parser("normalize")
    n.add_argument("folder", type=Path)
    n.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    if args.command == "normalize":
        args.out.mkdir(parents=True, exist_ok=True)
        written: dict = {}
        files = {path.stem: path for path in sorted(args.folder.iterdir()) if path.suffix.lower() in IMAGE_EXT}
        for target, name in wanted(list(files)).items():
            save_map(args.out, target, files[name].name, files[name].read_bytes(), written)
        (args.out / "source.json").write_text(json.dumps({"maps": written, "from": str(args.folder)}, indent=2),
                                              encoding="utf-8")
        print(json.dumps(written, indent=2))
        return

    if args.command == "model":
        source, _, asset_id = args.asset.partition(":")
        if source != "polyhaven":
            raise SystemExit("models: polyhaven:<model_id>")
        args.out.mkdir(parents=True, exist_ok=True)
        result = get_polyhaven_model(asset_id, args.out)
        result.update(id=args.asset)
        (args.out / "source.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=2))
        return

    if args.command == "search":
        results = []
        if args.source in ("all", "ambientcg"):
            results += search_ambientcg(args.query, args.limit)
        if args.source in ("all", "polyhaven"):
            results += search_polyhaven(args.query, args.limit)
        print(json.dumps(results, indent=2))
        return

    source, _, asset_id = args.asset.partition(":")
    args.out.mkdir(parents=True, exist_ok=True)
    if source == "ambientcg":
        result = get_ambientcg(asset_id, args.res, args.out, args.format)
    elif source == "polyhaven":
        result = get_polyhaven(asset_id, args.res, args.out, tuple(NAMES), args.format)
    else:
        raise SystemExit("asset must start with ambientcg: or polyhaven:")
    result.update(id=args.asset, resolution=args.res)
    (args.out / "source.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
