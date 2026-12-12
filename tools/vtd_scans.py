"""Curated scanned surface materials (Poly Haven, CC0), downloaded once into a local cache.

The list lives in library/scans.json. A recipe layer uses one as {"textures": "scan:<id>"}
(optional "scan_res": "1k" | "2k" | "4k", default from the manifest). The first use downloads
the maps into the cache; later runs reuse them. The cache is outside version control.

  python tools/vtd_scans.py list [--category wood]
  python tools/vtd_scans.py get <id> [--res 2k]       download if missing, print the folder
  python tools/vtd_scans.py fetch-all [--res 2k]      pre-download the whole list (offline work)

Cache folder: $VTD_SCAN_CACHE, else <repo>/.cache/scans. Materials from Poly Haven (CC0).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import fetch_material

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "library" / "scans.json"
CREDIT = "Scanned materials from Poly Haven (polyhaven.com), CC0."


def manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def cache_root() -> Path:
    return Path(os.environ.get("VTD_SCAN_CACHE") or ROOT / ".cache" / "scans")


def ensure(scan_id: str, res: str | None = None) -> Path:
    """Return the folder holding the normalized maps of scan_id, downloading them if needed."""
    data = manifest()
    if scan_id not in data["materials"]:
        raise SystemExit(f"unknown scan '{scan_id}'; see `python tools/vtd_scans.py list`")
    res = (res or data.get("default_res", "2k")).lower()
    folder = cache_root() / f"{scan_id}_{res}"
    if (folder / "source.json").is_file():
        return folder
    partial = folder.with_name(folder.name + ".partial")
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    print(f"[vtd_scans] {scan_id} ({res}) not cached, downloading. {CREDIT}", file=sys.stderr)
    result = fetch_material.get_polyhaven(scan_id, res, partial)
    result.update(id=f"polyhaven:{scan_id}", resolution=res)
    (partial / "source.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    shutil.rmtree(folder, ignore_errors=True)
    partial.rename(folder)
    return folder


def main() -> None:
    parser = argparse.ArgumentParser(description=CREDIT)
    sub = parser.add_subparsers(dest="command", required=True)
    ls = sub.add_parser("list")
    ls.add_argument("--category")
    g = sub.add_parser("get")
    g.add_argument("id")
    g.add_argument("--res")
    f = sub.add_parser("fetch-all")
    f.add_argument("--res")
    args = parser.parse_args()

    materials = manifest()["materials"]
    if args.command == "list":
        rows = {k: v for k, v in materials.items() if not args.category or v["category"] == args.category}
        for key, item in rows.items():
            cached = any(cache_root().glob(f"{key}_*/source.json"))
            print(f"{key:28s} {item['category']:16s} {str(item['size_m']):14s} {'cached' if cached else ''}")
        print(CREDIT, file=sys.stderr)
    elif args.command == "get":
        print(ensure(args.id, args.res))
    else:
        for key in materials:
            print(ensure(key, args.res))


if __name__ == "__main__":
    main()
