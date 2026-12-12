"""Prepare any model for baking: one mesh, merged vertices, one packed non-overlapping UV layout.

  blender -b --factory-startup -P tools/blender/prep_mesh.py -- <in.glb|.gltf|.fbx|.obj|.blend> <out.blend>
      [--margin 0.004] [--merge 0.0001] [--part-ids]

Parts are joined into one object; their own UVs are kept, scaled to an even texel density
and packed together. --part-ids writes a "part_id" color attribute (a random grey per part)
that bake_mesh_maps.py --attribute part_id can bake.
"""

import argparse
import random
import sys
from pathlib import Path

import bpy


def import_any(path: Path) -> None:
    ext = path.suffix.lower()
    if ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path))
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    else:
        raise SystemExit(f"unsupported mesh {path}")


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("mesh", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--margin", type=float, default=0.004)
    parser.add_argument("--merge", type=float, default=0.0001)
    parser.add_argument("--part-ids", action="store_true")
    args = parser.parse_args(argv)

    if args.mesh.suffix.lower() != ".blend":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    import_any(args.mesh)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise SystemExit("no mesh objects")
    rng = random.Random(7)
    for obj in meshes:
        obj.data = obj.data.copy()  # glTF import shares data between identical parts
        if not obj.data.uv_layers:
            raise SystemExit(f"{obj.name}: no UV map; unwrap it first")
        if args.part_ids:
            value = rng.random()
            attr = obj.data.color_attributes.new("part_id", "FLOAT_COLOR", "CORNER")
            for item in attr.data:
                item.color = (value, value, value, 1.0)

    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = args.out.stem
    if not obj.data.materials or any(m is None for m in obj.data.materials):
        obj.data.materials.clear()
        obj.data.materials.append(bpy.data.materials.new(f"MAT_{obj.name}"))

    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=args.merge)
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.average_islands_scale()
    bpy.ops.uv.pack_islands(rotate=True, margin=args.margin)
    bpy.ops.object.mode_set(mode="OBJECT")

    for other in [o for o in bpy.context.scene.objects if o.type != "MESH"]:
        bpy.data.objects.remove(other)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(args.out.resolve()))
    print(f"[prep_mesh] {obj.name}: {len(obj.data.polygons)} faces -> {args.out}")


main()
