"""Blender 4.2.1 headless Stage 3b worker: texture restoration, Godot normalization, and Gate 2."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import traceback

import bpy


def _parse_args() -> argparse.Namespace:
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser(description="Stage 3b Blender rig normalization for Godot 4")
    parser.add_argument("--job-json", required=True, help="Path to stage3b_normalize_job.json")
    return parser.parse_args(argv)


def _reset_scene() -> None:
    bpy.ops.wm.read_homefile(use_empty=True)


def _collect_scene_objects() -> tuple[list, list]:
    """Collect active scene Armatures and Meshes, excluding glTF_not_exported bone shape helpers."""
    excluded: set = set()
    not_exported = bpy.data.collections.get("glTF_not_exported")
    if not_exported is not None:
        excluded.update(not_exported.all_objects)
    scene_objs = [o for o in bpy.context.scene.objects if o not in excluded]
    armatures = [o for o in scene_objs if o.type == "ARMATURE"]
    meshes = [o for o in scene_objs if o.type == "MESH"]
    return armatures, meshes


def _find_linked_image(socket, visited: set | None = None):
    if socket is None or not socket.is_linked:
        return None
    if visited is None:
        visited = set()
    for link in socket.links:
        node = link.from_node
        if node in visited:
            continue
        visited.add(node)
        if node.type == "TEX_IMAGE" and getattr(node, "image", None) is not None:
            return node.image
        for inp in getattr(node, "inputs", ()):
            found = _find_linked_image(inp, visited)
            if found is not None:
                return found
    return None


def _image_is_valid_non_black(image) -> bool:
    if image is None or image.size[0] <= 0 or image.size[1] <= 0:
        return False
    px = list(image.pixels)
    if not px:
        return False
    rgb = [px[i] for i in range(len(px)) if (i % 4) != 3]
    return bool(rgb) and max(rgb) > 0.01


def _meshes_have_valid_base_color_texture(mesh_objs: list) -> bool:
    for obj in mesh_objs:
        for mat in obj.data.materials:
            if mat is None or not mat.use_nodes or mat.node_tree is None:
                continue
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            img = _find_linked_image(bsdf.inputs.get("Base Color"))
            if _image_is_valid_non_black(img):
                return True
    return False


def _restore_textures_from_baked_glb(mesh_objs: list, baked_glb: Path) -> bool:
    """Import baked_glb in an isolated collection, copy PBR material to rigged meshes, then clean up."""
    if not baked_glb.is_file():
        return False

    tmp_col = bpy.data.collections.new("_tmp_baked_tex")
    bpy.context.scene.collection.children.link(tmp_col)
    layer_col = bpy.context.view_layer.layer_collection.children.get(tmp_col.name)
    prev_active = bpy.context.view_layer.active_layer_collection
    if layer_col is not None:
        bpy.context.view_layer.active_layer_collection = layer_col

    before_objs = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=str(baked_glb))
        imported_objs = [o for o in bpy.data.objects if o not in before_objs]
        donor_mat = None
        for obj in imported_objs:
            if obj.type != "MESH":
                continue
            for mat in obj.data.materials:
                if mat is None or not mat.use_nodes or mat.node_tree is None:
                    continue
                bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
                if bsdf is not None and _find_linked_image(bsdf.inputs.get("Base Color")) is not None:
                    donor_mat = mat
                    break
            if donor_mat is not None:
                break

        if donor_mat is not None:
            donor_mat.use_fake_user = True
            for obj in mesh_objs:
                obj.data.materials.clear()
                obj.data.materials.append(donor_mat)
            restored = True
        else:
            restored = False

        for obj in imported_objs:
            bpy.data.objects.remove(obj, do_unlink=True)
    finally:
        if prev_active is not None:
            bpy.context.view_layer.active_layer_collection = prev_active
        if tmp_col.name in bpy.data.collections:
            bpy.data.collections.remove(tmp_col)

    return restored


def _normalize_transforms(armatures: list, meshes: list) -> None:
    """Fix negative scales safely without breaking armature rest pose."""
    for obj in armatures + meshes:
        if any(s < 0 for s in obj.scale):
            obj.scale = tuple(abs(s) for s in obj.scale)
    bpy.context.view_layer.update()


def _inspect_gate2(
    armatures: list,
    meshes: list,
    *,
    engine_used: str,
    seed_used: int,
    is_manual_edited: bool,
) -> dict:
    warnings: list[str] = []
    deform_bone_names: set[str] = set()
    root_bone_names: list[str] = []
    has_cyclic = False

    for arm in armatures:
        bones = list(arm.data.bones)
        deform_bones = [b for b in bones if b.use_deform]
        for bone in deform_bones:
            deform_bone_names.add(bone.name)
            if bone.parent is None or not bone.parent.use_deform:
                root_bone_names.append(bone.name)
            # Cycle detection on parent chain
            seen = {bone.name}
            cur = bone.parent
            while cur is not None:
                if cur.name in seen:
                    has_cyclic = True
                    break
                seen.add(cur.name)
                cur = cur.parent

    bone_count = len(deform_bone_names)
    has_negative_scale = any(
        any(s < 0 for s in obj.scale) or obj.matrix_world.determinant() < 0
        for obj in armatures + meshes
    )

    total_verts = 0
    unskinned_verts = 0
    for obj in meshes:
        mesh = obj.data
        vg_index_to_name = {vg.index: vg.name for vg in obj.vertex_groups}
        for vert in mesh.vertices:
            total_verts += 1
            weight_sum = 0.0
            for grp in vert.groups:
                vg_name = vg_index_to_name.get(grp.group)
                if not deform_bone_names or vg_name in deform_bone_names:
                    weight_sum += float(grp.weight)
            if weight_sum <= 1e-6:
                unskinned_verts += 1

    unskinned_ratio = (
        round(unskinned_verts / total_verts, 6) if total_verts > 0 else 1.0
    )
    textures_preserved = _meshes_have_valid_base_color_texture(meshes)

    if bone_count < 1:
        warnings.append("no deform bones found in armature")
    if len(root_bone_names) < 1:
        warnings.append("no root deform bone found")
    if has_cyclic:
        warnings.append("cyclic bone hierarchy detected")
    if has_negative_scale:
        warnings.append("negative scale detected on armature or mesh")
    if unskinned_ratio > 0.05:
        warnings.append(f"unskinned_vertex_ratio ({unskinned_ratio:.4f}) exceeds 0.05")
    if not textures_preserved:
        warnings.append("base color PBR texture missing or all-black")

    gate_passed = (
        bone_count >= 1
        and len(root_bone_names) >= 1
        and not has_cyclic
        and not has_negative_scale
        and unskinned_ratio <= 0.05
        and textures_preserved
    )

    return {
        "engine_used": str(engine_used),
        "seed_used": int(seed_used),
        "bone_count": int(bone_count),
        "root_bone_names": root_bone_names,
        "has_cyclic_hierarchy": bool(has_cyclic),
        "has_negative_scale": bool(has_negative_scale),
        "unskinned_vertex_ratio": float(unskinned_ratio),
        "textures_preserved": bool(textures_preserved),
        "is_manual_edited": bool(is_manual_edited),
        "gate_passed": bool(gate_passed),
        "warnings": warnings,
    }


def main() -> None:
    args = _parse_args()
    job = json.loads(Path(args.job_json).read_text(encoding="utf-8"))

    rigged_raw = Path(job["rigged_raw_fbx"])
    baked_glb = Path(job["baked_glb"])
    output_glb = Path(job["output_glb"])
    report_json = Path(job["report_json"])
    engine_used = str(job.get("engine_used", "unirig"))
    seed_used = int(job.get("seed_used", 42))
    preserve_textures = bool(job.get("preserve_textures", True))

    _reset_scene()
    if rigged_raw.suffix.lower() == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(rigged_raw))
    else:
        bpy.ops.import_scene.gltf(filepath=str(rigged_raw))

    armatures, meshes = _collect_scene_objects()

    if preserve_textures and meshes and not _meshes_have_valid_base_color_texture(meshes):
        restored = _restore_textures_from_baked_glb(meshes, baked_glb)
        print(f"[stage3b] Restored PBR textures from baked.glb: {restored}")

    _normalize_transforms(armatures, meshes)
    try:
        bpy.ops.file.pack_all()
    except Exception as exc:
        print(f"[stage3b] pack_all warning: {exc}")

    report = _inspect_gate2(
        armatures,
        meshes,
        engine_used=engine_used,
        seed_used=seed_used,
        is_manual_edited=False,
    )

    output_glb.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in armatures + meshes:
        obj.select_set(True)
    if armatures:
        bpy.context.view_layer.objects.active = armatures[0]
    elif meshes:
        bpy.context.view_layer.objects.active = meshes[0]

    bpy.ops.export_scene.gltf(
        filepath=str(output_glb),
        use_selection=True,
        export_format="GLB",
        export_yup=True,
        export_skins=True,
        export_def_bones=True,
        export_materials="EXPORT",
        export_texcoords=True,
        export_normals=True,
        export_tangents=True,
    )
    print(f"[stage3b] Exported normalized GLB: {output_glb}")

    report_json.parent.mkdir(parents=True, exist_ok=True)
    report_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[stage3b] Wrote rig_report.json: gate_passed={report['gate_passed']}")
    sys.exit(0 if report["gate_passed"] else 2)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        sys.exit(1)
