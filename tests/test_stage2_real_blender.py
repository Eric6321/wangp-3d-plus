"""Real Blender 4.2.1 LTS + OPTIX end-to-end verification tests (no mocking of Blender)."""
from __future__ import annotations

import json
from pathlib import Path
import threading
import time

import pytest

from plugin_app.adapters import BlenderAdapter, WanGPAdapter
from plugin_app.adapters.base import IGodotAdapter, IRiggerAdapter
from plugin_app.core_schemas import (
    AssetCategory,
    BlenderRuntimeConfig,
    ExecutionConfig,
    GodotRuntimeConfig,
    JobStatus,
    ManifestRepository,
    PathsConfig,
    PipelineStage,
    PresetLoader,
    RuntimeEnvConfig,
    Stage1Config,
    Stage2Config,
    Stage3Config,
)
from plugin_app.job_orchestrator import GpuMutexManager, PipelineOrchestrator, SubprocessRunner

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSETS_RAW_DIR = Path("E:/blender_plugin/lowpoly_remesher/assets_raw")


class _UnusedRigger(IRiggerAdapter):
    def predict_rig_and_skin(self, *args, **kwargs):
        raise AssertionError("Stage 3 should not be invoked in Phase 3 real Blender E2E")


class _UnusedGodot(IGodotAdapter):
    def verify_and_capture_lod(self, *args, **kwargs):
        raise AssertionError("Stage 4B should not be invoked in Phase 3 real Blender E2E")

    def publish_to_project(self, *args, **kwargs):
        raise AssertionError("Publish should not be invoked in Phase 3 real Blender E2E")


def _pick_real_raw_glb() -> Path:
    """Pick the proven moderate-size real high-poly GLB from assets_raw."""
    assert ASSETS_RAW_DIR.is_dir(), f"Missing real assets directory: {ASSETS_RAW_DIR}"
    preferred = ASSETS_RAW_DIR / "2026-12-05-23h08m49s_seed1234_human_peasant.glb"
    if preferred.is_file():
        return preferred
    candidates = sorted(
        (p for p in ASSETS_RAW_DIR.glob("*.glb") if p.is_file()),
        key=lambda p: p.stat().st_size,
    )
    assert candidates, f"No .glb files found in {ASSETS_RAW_DIR}"
    return candidates[0]


def _build_real_env_cfg(tmp_path: Path) -> RuntimeEnvConfig:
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
        execution=ExecutionConfig(
            stage2_timeout_sec=base_cfg.execution.stage2_timeout_sec,
            gpu_cooldown_sec=0.5,
        ),
        blender_runtime=BlenderRuntimeConfig(
            use_factory_startup=False,
            compute_device="OPTIX",
            expected_addons=list(base_cfg.blender_runtime.expected_addons),
        ),
        godot_runtime=GodotRuntimeConfig(),
    )


@pytest.mark.real_blender
def test_real_blender_stage1_to_stage2_e2e_and_budget_negative(tmp_path: Path) -> None:
    raw_source = _pick_real_raw_glb()
    env_cfg = _build_real_env_cfg(tmp_path)
    assert env_cfg.paths.blender_exe.is_file(), f"Missing Blender exe: {env_cfg.paths.blender_exe}"

    presets_cfg = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
    creature_preset = PresetLoader.get_category_preset(presets_cfg, AssetCategory.CREATURE)
    # Use CREATURE budget (22,000 tris) with 1024px texture and 4,000 target faces for fast, deterministic E2E
    stage2_cfg = creature_preset.stage2.model_copy(
        update={"target_faces": 4000, "texture_size": 1024}
    )

    repo = ManifestRepository(env_cfg.paths.workspaces_root)
    gpu_lock = GpuMutexManager(cooldown_sec=env_cfg.execution.gpu_cooldown_sec)
    runner = SubprocessRunner()
    wangp_adapter = WanGPAdapter()
    blender_adapter = BlenderAdapter(env_cfg=env_cfg, runner=runner)

    orchestrator = PipelineOrchestrator(
        repo=repo,
        env_cfg=env_cfg,
        gpu_lock=gpu_lock,
        wangp_adapter=wangp_adapter,
        blender_adapter=blender_adapter,
        rigger_adapter=_UnusedRigger(),
        godot_adapter=_UnusedGodot(),
    )

    print(
        f"\n[E2E] Selected real high-poly GLB: {raw_source.name} "
        f"({raw_source.stat().st_size:,} bytes), budget={stage2_cfg.budget_max_triangles}"
    )

    manifest = orchestrator.create_job(
        name=raw_source.stem,
        category=AssetCategory.CREATURE,
        s1=Stage1Config(mode="external_import", external_source_path=raw_source),
        s2=stage2_cfg,
        s3=Stage3Config(enabled=False),
    )

    t0 = time.perf_counter()
    result_m = orchestrator.run_from_stage(
        manifest.asset_id,
        start_stage=PipelineStage.STAGE1_GENERATE,
        stop_after=PipelineStage.STAGE2_OPTIMIZE,
    )
    elapsed_pos = round(time.perf_counter() - t0, 2)

    ws_dir = repo.workspace_dir(manifest.asset_id)
    metrics_json_path = ws_dir / "02_baked" / "metrics_stage2.json"
    log_path = ws_dir / "logs" / "stage2_optimize.log"
    if log_path.is_file():
        print("\n[E2E] --- stage2_optimize.log (tail) ---")
        log_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in log_lines[-25:]:
            print(line)
    if metrics_json_path.is_file():
        print("\n[E2E] --- metrics_stage2.json ---")
        print(metrics_json_path.read_text(encoding="utf-8"))

    assert result_m.status == JobStatus.OPTIMIZED, f"Expected OPTIMIZED, got {result_m.status}, err={result_m.last_error}"
    assert result_m.reports.gate0_raw is not None and result_m.reports.gate0_raw.gate_passed is True
    assert result_m.reports.gate1_optimize is not None
    g1 = result_m.reports.gate1_optimize
    assert g1.gate_passed is True
    assert g1.albedo_non_black is True
    assert g1.normal_non_black is True
    assert g1.roughness_non_black is True
    assert g1.triangle_count <= g1.budget_limit
    assert abs(g1.origin_bottom_offset_m) <= 0.02

    assert result_m.artifacts.raw_highpoly_glb is not None
    assert result_m.artifacts.lowpoly_baked_glb is not None
    assert result_m.artifacts.work_blend is not None
    raw_file = ws_dir / result_m.artifacts.raw_highpoly_glb
    baked_file = ws_dir / result_m.artifacts.lowpoly_baked_glb
    blend_file = ws_dir / result_m.artifacts.work_blend
    assert baked_file.is_file() and baked_file.stat().st_size > 0
    assert blend_file.is_file() and blend_file.stat().st_size > 0
    assert gpu_lock.current_holder() is None

    print(
        f"\n[E2E] Positive PASS in {elapsed_pos}s | "
        f"raw={raw_file.stat().st_size:,} B | "
        f"baked={baked_file.stat().st_size:,} B | "
        f"work_blend={blend_file.stat().st_size:,} B"
    )

    # Real negative test: strict budget_max_triangles=500 with target_faces=2500 -> exit code 2 -> E2002_BUDGET_EXCEEDED
    neg_manifest = orchestrator.create_job(
        name=f"{raw_source.stem}_overbudget",
        category=AssetCategory.PROP,
        s1=Stage1Config(mode="external_import", external_source_path=baked_file),
        s2=Stage2Config(
            preset="prop",
            target_faces=2500,
            budget_max_triangles=500,
            texture_size=1024,
        ),
        s3=Stage3Config(enabled=False),
    )

    t1 = time.perf_counter()
    neg_result = orchestrator.run_from_stage(
        neg_manifest.asset_id,
        start_stage=PipelineStage.STAGE1_GENERATE,
        stop_after=PipelineStage.STAGE2_OPTIMIZE,
    )
    elapsed_neg = round(time.perf_counter() - t1, 2)

    assert neg_result.status == JobStatus.FAILED
    assert neg_result.last_error is not None
    assert neg_result.last_error.error_code == "E2002_BUDGET_EXCEEDED"
    assert neg_result.reports.gate1_optimize is not None
    assert neg_result.reports.gate1_optimize.gate_passed is False
    assert neg_result.reports.gate1_optimize.triangle_count > 500
    assert gpu_lock.current_holder() is None

    neg_ws = repo.workspace_dir(neg_manifest.asset_id)
    neg_report = json.loads((neg_ws / "02_baked" / "metrics_stage2.json").read_text(encoding="utf-8"))
    print(
        f"\n[E2E] Negative PASS in {elapsed_neg}s | "
        f"error_code={neg_result.last_error.error_code} | "
        f"tris={neg_report['triangle_count']} > budget={neg_report['budget_limit']}"
    )


@pytest.mark.real_blender
def test_real_blender_stage2_white_mesh_and_pure_metallic_prebake_safety(tmp_path: Path) -> None:
    """P0-5 real Blender verification: untextured white mesh + pure metallic=1.0 sphere bakes non-black."""
    env_cfg = _build_real_env_cfg(tmp_path)
    assert env_cfg.paths.blender_exe.is_file(), f"Missing Blender exe: {env_cfg.paths.blender_exe}"

    # Build a real pure-metallic + untextured white-mesh GLB using local Blender
    gen_script = tmp_path / "make_white_metallic_glb.py"
    raw_glb = tmp_path / "white_metallic_test.glb"
    gen_script.write_text(
        "import bpy\n"
        "bpy.ops.wm.read_homefile(use_empty=True)\n"
        "bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=0.8, location=(0, 0, 0.8))\n"
        "obj = bpy.context.active_object\n"
        "mat = bpy.data.materials.new('PureMetal')\n"
        "mat.use_nodes = True\n"
        "bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')\n"
        "bsdf.inputs['Base Color'].default_value = (0.8, 0.7, 0.5, 1.0)\n"
        "bsdf.inputs['Metallic'].default_value = 1.0\n"
        "bsdf.inputs['Roughness'].default_value = 0.25\n"
        "obj.data.materials.append(mat)\n"
        f"bpy.ops.export_scene.gltf(filepath=r'{raw_glb}', export_format='GLB', export_materials='EXPORT')\n",
        encoding="utf-8",
    )

    runner = SubprocessRunner()
    gen_res = runner.run(
        cmd=[str(env_cfg.paths.blender_exe), "--background", "--python", str(gen_script)],
        cwd=tmp_path,
        log_file=tmp_path / "gen_metallic.log",
        timeout_sec=60.0,
        cancel_event=threading.Event(),
    )
    assert gen_res.exit_code == 0 and raw_glb.is_file()

    blender_adapter = BlenderAdapter(env_cfg=env_cfg, runner=runner)
    out_dir = tmp_path / "ws_metal" / "02_baked"
    res = blender_adapter.run_retopo_and_bake(
        raw_glb=raw_glb,
        output_dir=out_dir,
        slug="metal_sphere",
        config=Stage2Config(
            preset="prop",
            target_faces=1000,
            budget_max_triangles=5500,
            texture_size=1024,
            use_optix=True,
        ),
        cancel_event=threading.Event(),
    )
    assert res.success is True, f"Expected pre-bake safety PASS, got {res.error_code}: {res.error_message}"
    assert res.data is not None
    baked_glb, work_blend, report = res.data
    assert baked_glb.is_file() and work_blend.is_file()
    assert report.gate_passed is True
    assert report.albedo_non_black is True
    assert report.normal_non_black is True
    assert report.roughness_non_black is True
    assert any("metallic" in w.lower() for w in report.warnings)
    print(
        f"\n[E2E P0-5] Pure metallic GLB pre-bake safety PASS | "
        f"tris={report.triangle_count} | warnings={report.warnings}"
    )
