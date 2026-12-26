#!/usr/bin/env python3
"""vtd_regress: rebuild every trained prop with the current code and compare it with the stored numbers.

    python tools/vtd_regress.py                         every prop of examples/regress.json, at 1024 px
    python tools/vtd_regress.py ottoman --size 2048     one prop at full size
    python tools/vtd_regress.py --baked ~/vtd_maps      take originals and baked maps from there, no Blender
    python tools/vtd_regress.py --accept                store the new numbers as the baseline

Run it after a change to a material, a mask, the compositor or a rule, before anyone looks at the next
prop: it says what that change did to all the others. Per prop it fetches the model and its original
maps, bakes, makes the ruler (the original's regions), and for each brief builds, composites, runs
vtd_check and vtd_look, and compares with examples/<prop>/baseline.json. Fetching, baking and the ruler
run once: a step is left out while its command, its tool and what it reads are the same as last time.

It ends with exit code 1 when a prop got worse: a channel of character or match (vtd_look.py) dropped by
more than --tolerance, a check fails that used to pass, or a check that used to run is gone. Better
numbers never change the baseline by themselves: look at the board it names, then --accept. A size has
its own baseline. The old score of vtd_reference.py compare is printed for the history and decides nothing.

--baked DIR holds one folder per Poly Haven asset, with ref/ (the original maps as PNG) and maps/ (or
--baked-maps NAME). Maps baked before 22/12, without coverage.png, are padded on the way in.

The manifest names, per prop: asset, bake (one line of bake_mesh_maps.py options per pass), and where the
default does not fit, ruler (a script, else vtd_reference.py ids with the example's swatches.json),
swatches (in place of that file), parts (the build's own parts come from the swatches too), detail (true:
the normal map's curvature for every brief, not only for those with a "base_normal"), clean (the threshold of
clean-normal, default 0.12; lower where the soft relief is the form, as on thrown clay; or {"wider": 16} for rough stone), after (scripts to run
once the ruler is there) and copy (files the briefs want in the work folder itself). Scripts run in the work
folder, beside ref/, maps/ and maps_ref/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
CHANNELS = ("color", "gloss", "relief")
SCORES = ("character", "match")
CLEAN = "clean_normal.png"


class Work:
    """One prop's work folder. Slow steps leave a stamp of what they were made from."""

    def __init__(self, folder: Path):
        self.dir, self.file = folder, folder / "stamps.json"
        folder.mkdir(parents=True, exist_ok=True)
        self.stamps = json.loads(self.file.read_text(encoding="utf-8")) if self.file.is_file() else {}

    def run(self, name: str, *argv, ok: tuple = (0,)) -> str:
        """Runs a command in the work folder; its output goes to <name>.log."""
        done = subprocess.run([str(a) for a in argv], cwd=self.dir, capture_output=True, text=True)
        (self.dir / f"{name}.log").write_text(done.stdout + done.stderr, encoding="utf-8")
        if done.returncode not in ok:
            last = (done.stderr or done.stdout).strip().splitlines()[-1:] or ["no output"]
            raise RuntimeError(f"{name} failed: {last[0]} (see {self.dir / (name + '.log')})")
        return done.stdout

    def once(self, name: str, inputs: list, made: list, make) -> str:
        """Calls make() unless `made` is there already from the same inputs. Returns the key of the inputs."""
        key = hashlib.sha1(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()[:16]
        if self.stamps.get(name) != key or not all((self.dir / m).exists() for m in made):
            for path in (self.dir / m for m in made):  # a left-over map would survive a new bake
                shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
            make()
            self.stamps[name] = key
            self.file.write_text(json.dumps(self.stamps, indent=1), encoding="utf-8")
        return key


def python(script: str, *args) -> list:
    return [sys.executable, REPO / script, *args]


def blender(script: str, *args) -> list:
    """With the Blender on PATH, else with the bpy module of this Python."""
    exe = shutil.which("blender")
    return [exe, "-b", "--factory-startup", "-P", REPO / "tools/blender" / script, "--", *args] if exe \
        else python(f"tools/blender/{script}", "--", *args)


def text(*files: Path) -> str:
    return hashlib.sha1(b"".join(f.read_bytes() for f in files)).hexdigest()


def listing(folder: Path) -> list:
    return sorted((f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in folder.iterdir() if f.is_file())


# ---------------------------------------------------------------- the prop: originals, maps, ruler
def take_baked(w: Work, ref: Path, maps: Path) -> str:
    """The original's maps and the baked ones copied from a folder that has them already."""
    for folder in (ref, maps):
        if not folder.is_dir():
            raise RuntimeError(f"--baked: no folder {folder}")

    def copy():
        shutil.copytree(ref, w.dir / "ref")
        shutil.copytree(maps, w.dir / "maps")
        if not (w.dir / "maps/coverage.png").is_file():
            w.run("pad", *python("tools/vtd_reference.py", "pad", "maps"))
    return w.once("baked", [listing(ref), listing(maps)], ["ref", "maps"], copy)


def fetch_and_bake(w: Work, spec: dict) -> str:
    asset, lines = f"polyhaven:{spec['asset']}", spec["bake"]
    fetch = lambda what, out, *more: lambda: w.run(f"fetch_{out}", *python("tools/fetch_material.py", what, asset, "--out", out, *more))  # noqa: E731
    model = w.once("model", [asset], ["model"], fetch("model", "model"))
    src = w.once("src", [asset, "2k png"], ["src"], fetch("get", "src", "--res", "2k", "--format", "png"))
    names, tools = TOOLS / "vtd_maps.py", TOOLS / "blender"
    w.once("ref", [src, text(names, tools / "convert_textures.py")], ["ref"],
           lambda: w.run("convert", *blender("convert_textures.py", "src", "ref")))

    def bake():
        mesh = next(p for p in sorted((w.dir / "model").rglob("*.gl*"))).relative_to(w.dir)
        for i, line in enumerate(lines):
            w.run(f"bake{i + 1}", *blender("bake_mesh_maps.py", "--mesh", mesh, "--out", "maps", "--size", spec.get("size", 2048),
                                           "--island", *shlex.split(line)))
    return w.once("bake", [model, lines, spec.get("size", 2048), text(names, tools / "bake_mesh_maps.py")], ["maps"], bake)


def cleaning(clean) -> list:
    """The options of clean-normal: a threshold, or {"wider": texels}."""
    options = clean if isinstance(clean, dict) else {"threshold": clean}
    return [x for name, value in options.items() for x in (f"--{name}", str(value))] + (["--maps", "maps"] if "wider" in options else [])


def prepare(home: Path, spec: dict, w: Work, baked: tuple | None) -> None:
    """The work folder ready for the briefs in `home`: ref/, maps/, maps_ref/ and what their masks need."""
    source = take_baked(w, *baked) if baked else fetch_and_bake(w, spec)
    measure, swatches = TOOLS / "vtd_reference.py", home / "swatches.json"
    if "swatches" in spec:
        swatches = w.dir / "swatches.json"
        swatches.write_text(json.dumps(spec["swatches"]), encoding="utf-8")
    script = shlex.split(spec["ruler"]) if "ruler" in spec else None
    ids = lambda maps: python("tools/vtd_reference.py", "ids", "ref", maps, "--swatches", swatches)  # noqa: E731

    def ruler():
        shutil.copytree(w.dir / "maps", w.dir / "maps_ref")
        w.run("ruler", *(python(*script) if script else ids("maps_ref")))
        if spec.get("parts"):
            w.run("parts", *ids("maps"))
        for i, line in enumerate(spec.get("after", [])):
            w.run(f"after{i + 1}", *python(*shlex.split(line)))
        for source_file, target in spec.get("copy", {}).items():
            shutil.copy(w.dir / source_file, w.dir / target)
    scripts = [REPO / line.split()[0] for line in [*([spec["ruler"]] if script else []), *spec.get("after", [])]]
    key = w.once("ruler", [source, *(spec.get(k) for k in ("ruler", "after", "parts", "copy")), text(measure, *scripts),
                           None if script else swatches.read_text(encoding="utf-8")], ["maps_ref"], ruler)
    w.once("clean", [key] if "clean" not in spec else [key, spec["clean"]], [CLEAN], lambda: w.run("clean", *python("tools/vtd_reference.py", "clean-normal", "ref/normal.png", CLEAN, *cleaning(spec.get("clean", 0.12)))))


# ---------------------------------------------------------------- one brief
def measure(brief: Path, spec: dict, w: Work, size: int) -> dict:
    """Builds a brief from the baked maps and measures it."""
    mode, start = brief.stem, time.time()
    maps, tex, recipe = f"maps_{mode}", f"tex_{mode}", f"recipe_{mode}.json"
    for folder in (maps, tex):
        shutil.rmtree(w.dir / folder, ignore_errors=True)
    shutil.copytree(w.dir / "maps", w.dir / maps)  # the build rewrites material_id.png
    if spec.get("detail") or CLEAN in brief.read_text(encoding="utf-8"):
        w.run(f"detail_{mode}", *python("tools/vtd_reference.py", "detail-curvature", CLEAN, maps))
    w.run(f"build_{mode}", *python("tools/vtd_prop.py", "build", brief, maps, "--out", recipe))
    w.run(f"composite_{mode}", *python("tools/layer_composite.py", recipe, "--out", tex, "--save-masks", "--size", size))
    seconds = round(time.time() - start)
    rows = json.loads(w.run(f"check_{mode}", *python("tools/vtd_check.py", recipe, tex, "--maps", maps, "--ref", "ref", "--size", size, "--json"),
                            ok=(0, 1)))  # it ends with 1 when a rule fails: a result, not an error
    w.run(f"look_{mode}", *python("tools/vtd_look.py", "ref", tex, "maps_ref", "--size", size, "--json", f"look_{mode}.json", "--board", f"board_{mode}"))
    look = json.loads((w.dir / f"look_{mode}.json").read_text(encoding="utf-8"))
    old = re.search(r"weighted score ([\d.]+)", w.run(f"score_{mode}", *python("tools/vtd_reference.py", "compare", "ref", tex, "maps_ref", "--covered")))
    shutil.rmtree(w.dir / tex / "work", ignore_errors=True)  # the compositor's caches: 1-2 GB a prop at 2048 px
    name = lambda r: r["rule"] + (f": {r['part']}" if r["part"] else "")  # noqa: E731
    return {**{n: {"all": round(look[n], 1), **{c: round(look[c][n], 1) for c in CHANNELS}} for n in SCORES},
            "old_score": float(old[1]) if old else None, "ran": sorted({name(r) for r in rows if r["status"] != "skip"}),
            "failed": sorted({name(r) for r in rows if r["status"] == "FAIL"}), "seconds": seconds}


def differences(new: dict, old: dict, tolerance: float) -> tuple:
    """What got worse and what got better against the baseline, in words."""
    worse, better = [], []
    for score in SCORES:
        for c in CHANNELS:
            gap = new[score][c] - old[score][c]
            if abs(gap) > tolerance:
                (worse if gap < 0 else better).append(f"{score} of the {c} {old[score][c]:.0f} -> {new[score][c]:.0f}")
    worse += [f"now fails: {r}" for r in new["failed"] if r not in old["failed"]]
    worse += [f"no longer checked: {r}" for r in old["ran"] if r not in new["ran"]]
    return worse, better + [f"now passes: {r}" for r in old["failed"] if r not in new["failed"] and r in new["ran"]]


def row(name: str, new: dict, old: dict | None, verdict: str) -> str:
    cells = [f"{new[n]['all']:4.0f}" + (f" ({old[n]['all']:.0f})" if old else "") for n in SCORES]
    fails = f"{len(new['failed'])} of {len(new['ran'])}" + (f" ({len(old['failed'])})" if old else "")
    return f"{verdict:<8}{name:<30}{cells[0]:<13}{cells[1]:<13}{fails:<17}{new['old_score']!s:<11}{new['seconds']} s"


def check_prop(prop: str, spec: dict, a: argparse.Namespace) -> tuple:
    """(lines to print, True when something got worse or broke, builds without stored numbers) of one prop."""
    lines, bad, new_ones = [], False, 0
    baked = (a.baked / spec["asset"] / "ref", a.baked / spec["asset"] / a.baked_maps) if a.baked else None
    home = a.manifest.resolve().parent / prop  # the briefs, the swatches and the stored numbers
    store = home / "baseline.json"
    base = json.loads(store.read_text(encoding="utf-8")) if store.is_file() else {}
    try:
        w = Work((a.work / prop).resolve())
        prepare(home, spec, w, tuple(p.expanduser().resolve() for p in baked) if baked else None)
    except (RuntimeError, OSError, StopIteration) as error:
        return [f"{'BROKEN':<8}{prop}: {error}"], True, 0
    for brief in sorted(home.glob("brief*.json")):
        name, old = f"{brief.stem}@{a.size}", None
        try:
            new = measure(brief, spec, w, a.size)
        except (RuntimeError, OSError, ValueError) as error:  # one broken brief must not hide the others
            lines.append(f"{'BROKEN':<8}{prop} {brief.stem}: {error}")
            bad = True
            continue
        old = base.get(name)
        worse, better = differences(new, old, a.tolerance) if old else ([], [])
        lines.append(row(f"{prop} {brief.stem}", new, old, "WORSE" if worse else "ok" if old else "new"))
        lines += [f"          {line}" for line in worse] + [f"          better: {line}" for line in better]
        if worse or better or not old:
            lines.append(f"          look: {w.dir / f'board_{brief.stem}' / 'worst_places.jpg'}")
        bad, new_ones = bad or bool(worse), new_ones + (not old)
        if a.accept:
            base[name] = new
    if a.accept:
        store.write_text(json.dumps(base, indent=1) + "\n", encoding="utf-8")
        lines.append(f"          stored in {store}")
    return lines, bad and not a.accept, new_ones


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("props", nargs="*", help="names in the manifest (default: all)")
    ap.add_argument("--size", type=int, default=1024, help="1024 (default) is quick; 2048 is what a round is judged at")
    ap.add_argument("--accept", action="store_true", help="store these numbers as the new baseline")
    ap.add_argument("--baked", type=Path, help="folder with <asset>/ref and <asset>/maps: nothing is downloaded or baked")
    ap.add_argument("--baked-maps", default="maps", metavar="NAME", help="name of the maps folder in --baked")
    ap.add_argument("--jobs", type=int, default=1, help="props at the same time (each needs about 3 GB at 2048 px)")
    ap.add_argument("--tolerance", type=float, default=2.0, help="points a score may drop (default 2)")
    ap.add_argument("--manifest", type=Path, default=REPO / "examples/regress.json", help="briefs and baselines are beside it, in <prop>/")
    ap.add_argument("--work", type=Path, default=REPO / ".vtd/regress", help="work folder, kept between runs")
    a = ap.parse_args(argv)
    manifest = {k: v for k, v in json.loads(a.manifest.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    if unknown := [p for p in a.props if p not in manifest]:
        ap.error(f"not in {a.manifest.name}: {', '.join(unknown)} (it has {', '.join(manifest)})")
    print(f"{'':<8}{'prop and brief':<30}{'character':<13}{'match':<13}{'checks failed':<17}{'old score':<11}build    (baseline)", flush=True)
    bad, fresh = False, 0
    with ThreadPoolExecutor(max(1, a.jobs)) as pool:
        for lines, worse, new_ones in pool.map(lambda p: check_prop(p, manifest[p], a), a.props or manifest):
            print("\n".join(lines), flush=True)
            bad, fresh = bad or worse, fresh + new_ones
    print("something got worse: look at the boards named above" if bad else "stored" if a.accept else
          f"nothing to say about the builds marked new: no numbers are stored for them at {a.size} px (--accept stores these)" if fresh else
          "nothing got worse")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
