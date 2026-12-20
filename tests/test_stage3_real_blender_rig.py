"""Real Blender 4.2.1 LTS Stage 3b E2E tests (texture restore, Gate 2, manual verify, 0-bone fail)."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import threading

import pytest

from plugin_app.adapters import BlenderAdapter
from plugin_app.core_schemas import (
    BlenderRuntimeConfig,
    ExecutionConfig,
    GodotRuntimeConfig,
    PathsConfig,
    PresetLoader,
    RuntimeEnvConfig,
)
from plugin_app.job_orchestrator import SubprocessRunner

REPO_ROOT = Path(__file__).resolve().parents[1]

_ASSET_BUILDER_SCRIPT = r"""
import sys
from pathlib import Path
import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
out_dir = Path(argv[0])
out_dir.mkdir(parents=True, exist_ok=True)


def reset_scene():
    bpy.ops.wm.read_homefile(use_empty=True)


def create_textured_cube(name="TestChar"):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.5))
    obj = bpy.context.active_object
    obj.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    mat = bpy.data.materials.new("Mat_Baked_PBR")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")

    def make_img(img_name, rgba, colorspace):
        img = bpy.data.images.new(img_name, width=64, height=64, alpha=False)
        img.colorspace_settings.name = colorspace
        img.pixels = list(rgba) * (64 * 64)
        img.pack()
        return img

    img_albedo = make_img("Bake_Albedo", (0.7, 0.3, 0.2, 1.0), "sRGB")
    img_normal = make_img("Bake_Normal", (0.5, 0.5, 1.0, 1.0), "Non-Color")
    img_rough = make_img("Bake_Roughness", (0.6, 0.6, 0.6, 1.0), "Non-Color")

    tex_a = nodes.new("ShaderNodeTexImage")
    tex_a.image = img_albedo
    tex_r = nodes.new("ShaderNodeTexImage")
    tex_r.image = img_rough
    tex_n = nodes.new("ShaderNodeTexImage")
    tex_n.image = img_normal
    nrm = nodes.new("ShaderNodeNormalMap")

    links.new(tex_a.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(tex_r.outputs["Color"], bsdf.inputs["Roughness"])
    links.new(tex_n.outputs["Color"], nrm.inputs["Color"])
    links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])

    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj


# 1. Export baked.glb (with UV + non-black PBR textures)
reset_scene()
cube = create_textured_cube("BakedCube")
bpy.ops.export_scene.gltf(
    filepath=str(out_dir / "baked.glb"),
    export_format="GLB",
    export_materials="EXPORT",
)

# 2. Export unrigged_mesh.glb (pure mesh, no armature, for negative test)
bpy.ops.export_scene.gltf(
    filepath=str(out_dir / "unrigged_mesh.glb"),
    export_format="GLB",
    export_materials="EXPORT",
)

# 3. Export rigged_raw.fbx (3-bone hierarchy Root -> Spine -> Head, full vertex weights, NO textures)
reset_scene()
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.5))
mesh_obj = bpy.context.active_object
mesh_obj.name = "RiggedMesh"
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
mesh_obj.data.materials.clear()

arm_data = bpy.data.armatures.new("Armature")
arm_obj = bpy.data.objects.new("Armature", arm_data)
bpy.context.collection.objects.link(arm_obj)
bpy.context.view_layer.objects.active = arm_obj
bpy.ops.object.mode_set(mode="EDIT")

b_root = arm_data.edit_bones.new("Root")
b_root.head = (0.0, 0.0, 0.0)
b_root.tail = (0.0, 0.0, 0.4)
b_root.use_deform = True

b_spine = arm_data.edit_bones.new("Spine")
b_spine.head = (0.0, 0.0, 0.4)
b_spine.tail = (0.0, 0.0, 0.8)
b_spine.parent = b_root
b_spine.use_deform = True

b_head = arm_data.edit_bones.new("Head")
b_head.head = (0.0, 0.0, 0.8)
b_head.tail = (0.0, 0.0, 1.1)
b_head.parent = b_spine
b_head.use_deform = True

bpy.ops.object.mode_set(mode="OBJECT")

mesh_obj.parent = arm_obj
mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
mod.object = arm_obj

vg_root = mesh_obj.vertex_groups.new(name="Root")
vg_spine = mesh_obj.vertex_groups.new(name="Spine")
vg_head = mesh_obj.vertex_groups.new(name="Head")
for v in mesh_obj.data.vertices:
    if v.co.z < 0.35:
        vg_root.add([v.index], 1.0, "REPLACE")
    elif v.co.z < 0.75:
        vg_spine.add([v.index], 1.0, "REPLACE")
    else:
        vg_head.add([v.index], 1.0, "REPLACE")

bpy.ops.object.select_all(action="DESELECT")
arm_obj.select_set(True)
mesh_obj.select_set(True)
bpy.context.view_layer.objects.active = arm_obj
bpy.ops.export_scene.fbx(
    filepath=str(out_dir / "rigged_raw.fbx"),
    use_selection=True,
    add_leaf_bones=False,
)
print("[builder] Generated baked.glb, unrigged_mesh.glb, rigged_raw.fbx")
"""


def _build_env(tmp_path: Path) -> RuntimeEnvConfig:
    base_cfg = PresetLoader.load_runtime_env(REPO_ROOT / "configs" / "runtime_env.example.yaml")
    return RuntimeEnvConfig(
        paths=PathsConfig(
            workspaces_root=tmp_path / "workspaces",
            engine_scripts_root=REPO_ROOT / "engine_scripts",
            lowpoly_remesher_root=base_cfg.paths.lowpoly_remesher_root,
            blender_exe=base_cfg.paths.blender_exe,
            unirig_python_exe=base_cfg.paths.unirig_python_exe,
            unirig_repo_root=base_cfg.paths.unirig_repo_root,
            godot_exe=base_cfg.paths.godot_exe,
            godot_sandbox_project=base_cfg.paths.godot_sandbox_project,
            default_publish_target=base_cfg.paths.default_publish_target,
        ),
        execution=ExecutionConfig(stage3_timeout_sec=120),
        blender_runtime=BlenderRuntimeConfig(use_factory_startup=False),
        godot_runtime=GodotRuntimeConfig(),
    )


@pytest.mark.real_blender
def test_real_blender_stage3b_normalize_manual_verify_and_empty_skeleton(tmp_path: Path) -> None:
    env_cfg = _build_env(tmp_path)
    assert env_cfg.paths.blender_exe.is_file(), f"Missing Blender exe: {env_cfg.paths.blender_exe}"

    # Step 0: Generate real test fixtures using real Blender 4.2.1
    fixtures_dir = tmp_path / "fixtures"
    builder_py = tmp_path / "build_rig_fixtures.py"
    builder_py.write_text(_ASSET_BUILDER_SCRIPT, encoding="utf-8")
    proc = subprocess.run(
        [
            str(env_cfg.paths.blender_exe),
            "--background",
            "--python",
            str(builder_py),
            "--",
            str(fixtures_dir),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=90,
    )
    assert proc.returncode == 0, f"Fixture builder failed:\n{proc.stdout}\n{proc.stderr}"

    baked_glb = fixtures_dir / "baked.glb"
    rigged_raw_fbx = fixtures_dir / "rigged_raw.fbx"
    unrigged_mesh_glb = fixtures_dir / "unrigged_mesh.glb"
    assert baked_glb.is_file() and rigged_raw_fbx.is_file() and unrigged_mesh_glb.is_file()

    adapter = BlenderAdapter(env_cfg=env_cfg, runner=SubprocessRunner())
    ws_dir = tmp_path / "workspaces" / "hero_test_20261220_abcd"
    out_dir = ws_dir / "03_rigged"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Positive Stage 3b normalization + texture restoration
    output_glb = out_dir / "test_rigged.glb"
    norm_report_json = out_dir / "rig_report.json"
    norm_res = adapter.normalize_rigged_asset(
        rigged_raw_fbx=rigged_raw_fbx,
        baked_glb=baked_glb,
        output_glb=output_glb,
        report_json=norm_report_json,
        engine_used="unirig",
        seed_used=42,
        cancel_event=threading.Event(),
    )
    print("\n[Stage3b Normalize] rig_report.json:")
    print(norm_report_json.read_text(encoding="utf-8"))

    assert norm_res.success is True, f"Normalize failed: {norm_res}"
    assert norm_res.data is not None
    assert norm_res.data.gate_passed is True
    assert norm_res.data.bone_count >= 3
    assert norm_res.data.root_bone_names == ["Root"]
    assert norm_res.data.textures_preserved is True
    assert norm_res.data.has_cyclic_hierarchy is False
    assert norm_res.data.has_negative_scale is False
    assert norm_res.data.unskinned_vertex_ratio == 0.0
    assert norm_res.data.is_manual_edited is False
    assert output_glb.is_file() and output_glb.stat().st_size > 0
    print(f"[Stage3b Normalize] output_glb size = {output_glb.stat().st_size:,} bytes")

    # 2. Manual edit Gate 2 re-verification
    manual_report_json = out_dir / "rig_report_manual.json"
    manual_res = adapter.verify_manual_rig_glb(
        rigged_glb=output_glb,
        report_json=manual_report_json,
        cancel_event=threading.Event(),
    )
    print("\n[Stage3b Manual Verify] rig_report_manual.json:")
    print(manual_report_json.read_text(encoding="utf-8"))

    assert manual_res.success is True, f"Manual verify failed: {manual_res}"
    assert manual_res.data is not None
    assert manual_res.data.is_manual_edited is True
    assert manual_res.data.gate_passed is True
    assert manual_res.data.bone_count >= 3
    assert manual_res.data.textures_preserved is True

    # 3. Negative Gate 2 test: unrigged pure mesh -> E3002_EMPTY_SKELETON
    neg_report_json = out_dir / "rig_report_unrigged.json"
    neg_res = adapter.verify_manual_rig_glb(
        rigged_glb=unrigged_mesh_glb,
        report_json=neg_report_json,
        cancel_event=threading.Event(),
    )
    print("\n[Stage3b Negative 0-Bone] rig_report_unrigged.json:")
    print(neg_report_json.read_text(encoding="utf-8"))

    assert neg_res.success is False
    assert neg_res.error_code == "E3002_EMPTY_SKELETON"
    assert neg_res.data is not None
    assert neg_res.data.bone_count == 0
    assert neg_res.data.gate_passed is False
    assert json.loads(neg_report_json.read_text(encoding="utf-8"))["bone_count"] == 0
