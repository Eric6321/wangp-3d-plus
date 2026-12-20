"""Pytest shared fixtures for isolated workspaces and configurable mock engine adapters."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import threading
from typing import Optional

import pytest

from plugin_app.adapters.base import (
    IBlenderAdapter,
    IGodotAdapter,
    IModelSourceAdapter,
    IRiggerAdapter,
    LogCallback,
)
from plugin_app.core_schemas import (
    AdapterResult,
    AssetManifest,
    BlenderRuntimeConfig,
    ExecutionConfig,
    GodotLodReport,
    GodotRuntimeConfig,
    LodSnapshotMetric,
    ManifestRepository,
    PathsConfig,
    RawMeshMetrics,
    RigReport,
    RuntimeEnvConfig,
    Stage1Config,
    Stage2Config,
    Stage2MetricsReport,
    Stage3Config,
    Stage4BConfig,
)
from plugin_app.job_orchestrator import GpuMutexManager, PipelineOrchestrator


@dataclass
class MockWanGPAdapter(IModelSourceAdapter):
    gpu_lock: GpuMutexManager
    succeed: bool = True
    gate_passed: bool = True
    error_code: Optional[str] = None
    calls: int = 0
    gpu_held_during_call: list[bool] = field(default_factory=list)

    def acquire_raw_model(
        self,
        workspace_dir: Path,
        slug: str,
        config: Stage1Config,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[tuple[Path, RawMeshMetrics]]:
        self.calls += 1
        self.gpu_held_during_call.append(self.gpu_lock.current_holder() is not None)
        if on_log:
            on_log(f"[mock-wangp] mode={config.mode}")
        raw_glb = workspace_dir / "01_raw" / f"{slug}_raw.glb"
        raw_glb.parent.mkdir(parents=True, exist_ok=True)
        raw_glb.write_bytes(b"glTF-raw")
        metrics = RawMeshMetrics(
            file_size_bytes=raw_glb.stat().st_size,
            mesh_count=1 if self.gate_passed else 0,
            vertex_count=1000 if self.gate_passed else 0,
            triangle_count=2000 if self.gate_passed else 0,
            material_count=1,
            bbox_meters=(1.0, 2.0, 1.0),
            gate_passed=self.gate_passed,
        )
        return AdapterResult(
            success=self.succeed,
            data=(raw_glb, metrics),
            error_code=self.error_code,
            error_message=None if self.succeed else "mock stage1 failure",
        )


@dataclass
class MockBlenderAdapter(IBlenderAdapter):
    gpu_lock: GpuMutexManager
    stage2_succeed: bool = True
    stage2_gate_passed: bool = True
    normalize_succeed: bool = True
    normalize_gate_passed: bool = True
    manual_verify_succeed: bool = True
    manual_verify_gate_passed: bool = True
    stage2_calls: int = 0
    normalize_calls: int = 0
    manual_verify_calls: int = 0
    gui_launch_calls: int = 0
    stage2_gpu_held: list[bool] = field(default_factory=list)
    normalize_gpu_held: list[bool] = field(default_factory=list)
    gui_gpu_held: list[bool] = field(default_factory=list)
    manual_verify_gpu_held: list[bool] = field(default_factory=list)
    last_preserve_textures: Optional[bool] = None
    block_stage2_until_cancel: Optional[threading.Event] = None

    def run_retopo_and_bake(
        self,
        raw_glb: Path,
        output_dir: Path,
        slug: str,
        config: Stage2Config,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[tuple[Path, Path, Stage2MetricsReport]]:
        self.stage2_calls += 1
        self.stage2_gpu_held.append(self.gpu_lock.current_holder() is not None)
        if self.block_stage2_until_cancel is not None:
            self.block_stage2_until_cancel.set()
            cancel_event.wait(timeout=5.0)
            if cancel_event.is_set():
                return AdapterResult(
                    success=False,
                    exit_code=-1,
                    error_code="E9002_USER_CANCELLED",
                    error_message="cancelled during stage2",
                )

        output_dir.mkdir(parents=True, exist_ok=True)
        baked_glb = output_dir / f"{slug}_baked.glb"
        work_blend = output_dir / f"{slug}_work.blend"
        baked_glb.write_bytes(b"glTF-baked")
        work_blend.write_bytes(b"BLENDER-work")

        report = Stage2MetricsReport(
            triangle_count=4800 if self.stage2_gate_passed else 99999,
            vertex_count=2600 if self.stage2_gate_passed else 50000,
            budget_limit=config.budget_max_triangles,
            uv_channels=1 if self.stage2_gate_passed else 0,
            origin_bottom_offset_m=0.0,
            albedo_non_black=self.stage2_gate_passed,
            normal_non_black=self.stage2_gate_passed,
            roughness_non_black=self.stage2_gate_passed,
            texture_resolution=(config.texture_size, config.texture_size),
            gate_passed=self.stage2_gate_passed,
        )
        return AdapterResult(
            success=self.stage2_succeed,
            data=(baked_glb, work_blend, report),
            error_code=None if self.stage2_succeed else "E2001_STAGE2_GATE1_FAIL",
            error_message=None if self.stage2_succeed else "mock stage2 failure",
        )

    def normalize_rigged_asset(
        self,
        rigged_raw_fbx: Path,
        baked_glb: Path,
        output_glb: Path,
        report_json: Path,
        engine_used: str,
        seed_used: int,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
        preserve_textures: bool = True,
    ) -> AdapterResult[RigReport]:
        self.normalize_calls += 1
        self.last_preserve_textures = preserve_textures
        self.normalize_gpu_held.append(self.gpu_lock.current_holder() is not None)
        output_glb.parent.mkdir(parents=True, exist_ok=True)
        output_glb.write_bytes(b"glTF-rigged")
        report = RigReport(
            engine_used=engine_used,
            seed_used=seed_used,
            bone_count=24 if self.normalize_gate_passed else 0,
            root_bone_names=["Hips"] if self.normalize_gate_passed else [],
            unskinned_vertex_ratio=0.0 if self.normalize_gate_passed else 1.0,
            textures_preserved=self.normalize_gate_passed,
            gate_passed=self.normalize_gate_passed,
        )
        report_json.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        return AdapterResult(
            success=self.normalize_succeed,
            data=report,
            error_code=None if self.normalize_succeed else "E3003_RIG_NORMALIZE_GATE2_FAIL",
        )

    def verify_manual_rig_glb(
        self,
        rigged_glb: Path,
        report_json: Path,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[RigReport]:
        self.manual_verify_calls += 1
        self.manual_verify_gpu_held.append(self.gpu_lock.current_holder() is not None)
        report = RigReport(
            engine_used="manual_blender",
            seed_used=0,
            bone_count=28 if self.manual_verify_gate_passed else 0,
            root_bone_names=["Root"] if self.manual_verify_gate_passed else [],
            unskinned_vertex_ratio=0.0 if self.manual_verify_gate_passed else 1.0,
            textures_preserved=self.manual_verify_gate_passed,
            is_manual_edited=False,  # Orchestrator must force this to True
            gate_passed=self.manual_verify_gate_passed,
        )
        return AdapterResult(
            success=self.manual_verify_succeed,
            data=report,
            error_code=None if self.manual_verify_succeed else "E3003_RIG_NORMALIZE_GATE2_FAIL",
        )

    def launch_manual_edit_gui(
        self,
        work_blend: Path,
        target_export_glb: Path,
    ) -> int:
        self.gui_launch_calls += 1
        self.gui_gpu_held.append(self.gpu_lock.current_holder() is not None)
        return 42420


@dataclass
class MockRiggerAdapter(IRiggerAdapter):
    gpu_lock: GpuMutexManager
    succeed: bool = True
    error_code: Optional[str] = None
    calls: int = 0
    seeds_seen: list[int] = field(default_factory=list)
    gpu_held_during_call: list[bool] = field(default_factory=list)

    def predict_rig_and_skin(
        self,
        lowpoly_glb: Path,
        output_dir: Path,
        slug: str,
        config: Stage3Config,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[Path]:
        self.calls += 1
        self.seeds_seen.append(config.seed)
        self.gpu_held_during_call.append(self.gpu_lock.current_holder() is not None)
        if not self.succeed:
            return AdapterResult(
                success=False,
                exit_code=1,
                error_code=self.error_code or "E3001_UNIRIG_FAILED",
                error_message="mock unirig inference error",
            )
        output_dir.mkdir(parents=True, exist_ok=True)
        fbx_path = output_dir / f"{slug}_rigged_raw.fbx"
        fbx_path.write_bytes(b"FBX-rigged")
        return AdapterResult(success=True, data=fbx_path)


@dataclass
class MockGodotAdapter(IGodotAdapter):
    gpu_lock: GpuMutexManager
    succeed: bool = True
    gate_passed: bool = True
    verify_calls: int = 0
    publish_calls: int = 0
    gpu_held_during_verify: list[bool] = field(default_factory=list)
    last_delivery_glb: Optional[Path] = None

    def verify_and_capture_lod(
        self,
        delivery_glb: Path,
        output_dir: Path,
        slug: str,
        config: Stage4BConfig,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[GodotLodReport]:
        self.verify_calls += 1
        self.last_delivery_glb = delivery_glb
        self.gpu_held_during_verify.append(self.gpu_lock.current_holder() is not None)
        output_dir.mkdir(parents=True, exist_ok=True)
        snapshots = [
            LodSnapshotMetric(
                distance_m=d,
                shaded_png_rel=f"04_godot_verify/{slug}_lod_{int(d)}m_shaded.png",
                wireframe_png_rel=f"04_godot_verify/{slug}_lod_{int(d)}m_wire.png",
                rendered_triangles=max(500, 5000 - idx * 1500),
                reduction_ratio=round(1.0 - idx * 0.3, 2),
            )
            for idx, d in enumerate(config.distances_m)
        ]
        report = GodotLodReport(
            godot_version="4.7.2",
            import_errors_count=0 if self.gate_passed else 1,
            memory_leaks_count=0,
            lod_threshold=config.mesh_lod_threshold,
            base_triangles=5000 if self.gate_passed else 0,
            bound_materials=["Mat_Main"],
            snapshots=snapshots,
            lod_monotonic_decreasing=self.gate_passed,
            gate_passed=self.gate_passed,
        )
        return AdapterResult(
            success=self.succeed,
            data=report,
            error_code=None if self.succeed else "E4001_GODOT_LOD_GATE3_FAIL",
        )

    def publish_to_project(
        self,
        delivery_glb: Path,
        manifest: AssetManifest,
        target_project_dir: Path,
        relative_subdir: str = "assets/generated",
    ) -> Path:
        self.publish_calls += 1
        dest_dir = target_project_dir / relative_subdir
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_glb = dest_dir / delivery_glb.name
        dest_glb.write_bytes(delivery_glb.read_bytes())
        return dest_glb


@dataclass
class OrchestratorHarness:
    repo: ManifestRepository
    env_cfg: RuntimeEnvConfig
    gpu_lock: GpuMutexManager
    wangp: MockWanGPAdapter
    blender: MockBlenderAdapter
    rigger: MockRiggerAdapter
    godot: MockGodotAdapter
    orchestrator: PipelineOrchestrator


@pytest.fixture
def orchestrator_harness(tmp_path: Path) -> OrchestratorHarness:
    workspaces_root = tmp_path / "workspaces"
    publish_root = tmp_path / "game_project"
    env_cfg = RuntimeEnvConfig(
        paths=PathsConfig(
            workspaces_root=workspaces_root,
            engine_scripts_root=tmp_path / "engine_scripts",
            lowpoly_remesher_root=tmp_path / "lowpoly_remesher",
            blender_exe=tmp_path / "blender.exe",
            unirig_python_exe=tmp_path / "python.exe",
            unirig_repo_root=tmp_path / "UniRig",
            godot_exe=tmp_path / "godot.exe",
            godot_sandbox_project=tmp_path / "godot_sandbox",
            default_publish_target=publish_root,
        ),
        execution=ExecutionConfig(gpu_cooldown_sec=0.0),
        blender_runtime=BlenderRuntimeConfig(),
        godot_runtime=GodotRuntimeConfig(),
    )
    repo = ManifestRepository(workspaces_root)
    gpu_lock = GpuMutexManager(cooldown_sec=0.0)
    wangp = MockWanGPAdapter(gpu_lock=gpu_lock)
    blender = MockBlenderAdapter(gpu_lock=gpu_lock)
    rigger = MockRiggerAdapter(gpu_lock=gpu_lock)
    godot = MockGodotAdapter(gpu_lock=gpu_lock)
    orch = PipelineOrchestrator(
        repo=repo,
        env_cfg=env_cfg,
        gpu_lock=gpu_lock,
        wangp_adapter=wangp,
        blender_adapter=blender,
        rigger_adapter=rigger,
        godot_adapter=godot,
    )
    return OrchestratorHarness(
        repo=repo,
        env_cfg=env_cfg,
        gpu_lock=gpu_lock,
        wangp=wangp,
        blender=blender,
        rigger=rigger,
        godot=godot,
        orchestrator=orch,
    )
