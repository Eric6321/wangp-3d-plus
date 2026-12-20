"""Blender GUI helper script for non-blocking manual editing and rigging handoff."""
from __future__ import annotations

import argparse
import sys

import bpy


def _parse_args() -> argparse.Namespace:
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser(description="Manual edit GUI helper for WanGP 3D Asset Studio")
    parser.add_argument("--export-target", required=True, help="Target GLB path for manual export")
    return parser.parse_args(argv)


def main() -> None:
    args = _parse_args()
    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for obj in mesh_objs:
        obj.select_set(True)
    if mesh_objs:
        bpy.context.view_layer.objects.active = mesh_objs[0]

    print("=" * 72)
    print("[WanGP 3D Asset Studio] Manual Edit / Auto-Rig Pro Handoff")
    print(f"Selected mesh objects: {[o.name for o in mesh_objs]}")
    print(f"After rigging/editing, export GLB to: {args.export_target}")
    print("=" * 72)


if __name__ == "__main__":
    main()
