"""L1 <-> L2 StudioController facade orchestrating jobs, SSE logs, and static sandbox."""
from __future__ import annotations

from pathlib import Path
import threading
from typing import Callable, Optional

from plugin_app.adapters import (
    BlenderAdapter,
    DeepyPromptPlanner,
    GodotAdapter,
    UniRigAdapter,
    WanGPAdapter,
)
from plugin_app.adapters.adapter_wangp import GenerateHook
from plugin_app.core_schemas import (
    AssetCategory,
    AssetManifest,
    AssetSummary,
    CategoryPresetConfig,
    DeepyAssetPlan,
    ErrorRecord,
    JobStatus,
    ManifestRepository,
    PipelineStage,
    PresetLoader,
    PresetsFileConfig,
    RuntimeEnvConfig,
    Stage1Config,
    Stage2Config,
    Stage3Config,
    Stage4BConfig,
)
from plugin_app.job_orchestrator import (
    GpuMutexManager,
    PipelineOrchestrator,
    SubprocessRunner,
)

from .sse_log_bus import SseLogBus
from .static_sandbox import StaticAssetSandbox


class StudioController:
    """統一的業務控制層，隔離前端 UI / HTTP 路由與底層排程器、倉儲與引擎轉接器。"""

    def __init__(
        self,
        repo: ManifestRepository,
        env_cfg: RuntimeEnvConfig,
        presets_cfg: PresetsFileConfig,
        orchestrator: PipelineOrchestrator,
        log_bus: Optional[SseLogBus] = None,
        sandbox: Optional[StaticAssetSandbox] = None,
        planner: Optional[DeepyPromptPlanner] = None,
    ) -> None:
        self.repo = repo
        self.env_cfg = env_cfg
        self.presets_cfg = presets_cfg
        self.orchestrator = orchestrator
        self.log_bus = log_bus or SseLogBus()
        self.sandbox = sandbox or StaticAssetSandbox(env_cfg.paths.workspaces_root)
        self.planner = planner or DeepyPromptPlanner()
        self._run_lock = threading.Lock()
        self._running_jobs: dict[str, threading.Thread] = {}

    @classmethod
    def from_config_files(
        cls,
        runtime_env_path: Path,
        presets_path: Path,
        vram_release_hook: Optional[Callable[[], None]] = None,
        vram_restore_hook: Optional[Callable[[], None]] = None,
        generate_fn: Optional[GenerateHook] = None,
        planner: Optional[DeepyPromptPlanner] = None,
    ) -> StudioController:
        """從 YAML 設定檔組裝完整產品級 StudioController 實例。"""
        env_cfg = PresetLoader.load_runtime_env(Path(runtime_env_path))
        presets_cfg = PresetLoader.load_presets(Path(presets_path))
        repo = ManifestRepository(env_cfg.paths.workspaces_root)
        gpu_lock = GpuMutexManager(
            cooldown_sec=env_cfg.execution.gpu_cooldown_sec,
            vram_release_hook=vram_release_hook,
            vram_restore_hook=vram_restore_hook,
        )
        runner = SubprocessRunner()
        orchestrator = PipelineOrchestrator(
            repo=repo,
            env_cfg=env_cfg,
            gpu_lock=gpu_lock,
            wangp_adapter=WanGPAdapter(generate_fn=generate_fn),
            blender_adapter=BlenderAdapter(
                env_cfg=env_cfg,
                runner=runner,
                remesh_fallback_order=presets_cfg.remesh_fallback_order,
            ),
            rigger_adapter=UniRigAdapter(env_cfg=env_cfg, runner=runner),
            godot_adapter=GodotAdapter(env_cfg=env_cfg, runner=runner),
        )
        return cls(
            repo=repo,
            env_cfg=env_cfg,
            presets_cfg=presets_cfg,
            orchestrator=orchestrator,
            planner=planner,
        )

    def plan_prompt_with_deepy(self, prompt: str, seed: int = 42) -> DeepyAssetPlan:
        """透過無狀態 DeepyPromptPlanner 將自然語言轉換為結構化 3D 資產計畫（自動降級保護）。"""
        return self.planner.plan(prompt, seed=seed)

    def list_presets(self) -> PresetsFileConfig:
        return self.presets_cfg

    def get_preset(self, category: AssetCategory) -> CategoryPresetConfig:
        return PresetLoader.get_category_preset(self.presets_cfg, category)

    def create_job(
        self,
        name: str,
        category: AssetCategory,
        s1: Optional[Stage1Config] = None,
        s2: Optional[Stage2Config] = None,
        s3: Optional[Stage3Config] = None,
        s4b: Optional[Stage4BConfig] = None,
    ) -> AssetManifest:
        preset = self.get_preset(category)
        manifest = self.orchestrator.create_job(
            name=name,
            category=category,
            s1=s1 or Stage1Config(),
            s2=s2 or preset.stage2.model_copy(),
            s3=s3 or preset.stage3.model_copy(),
            s4b=s4b or preset.stage4b.model_copy(),
        )
        self.log_bus.publish_status(manifest.asset_id, manifest.status.value, "job_created")
        return manifest

    def list_jobs(self) -> list[AssetSummary]:
        return self.repo.list_summaries()

    def get_job(self, asset_id: str) -> AssetManifest:
        return self.repo.load(asset_id)

    def update_job_configs(
        self,
        asset_id: str,
        *,
        stage1_config: Optional[Stage1Config] = None,
        stage2_config: Optional[Stage2Config] = None,
        stage3_config: Optional[Stage3Config] = None,
        stage4b_config: Optional[Stage4BConfig] = None,
    ) -> AssetManifest:
        """更新既有任務的各階段參數並原子持久化至 asset_manifest.json（供斷點續跑前寫回）。"""
        manifest = self.repo.load(asset_id)
        if stage1_config is not None:
            manifest.stage1_config = stage1_config
        if stage2_config is not None:
            manifest.stage2_config = stage2_config
        if stage3_config is not None:
            manifest.stage3_config = stage3_config
        if stage4b_config is not None:
            manifest.stage4b_config = stage4b_config
        self.repo.save_atomic(manifest)
        return manifest

    def is_job_running(self, asset_id: str) -> bool:
        with self._run_lock:
            thread = self._running_jobs.get(asset_id)
            return thread is not None and thread.is_alive()

    def run_job_async(
        self,
        asset_id: str,
        start_stage: PipelineStage,
        stop_after: Optional[PipelineStage] = None,
    ) -> bool:
        """於背景執行緒啟動或續跑指定任務；若該資產已在執行中則回傳 False。"""
        # Verify asset exists upfront so caller gets immediate 404 if invalid
        self.repo.load(asset_id)

        with self._run_lock:
            existing = self._running_jobs.get(asset_id)
            if existing is not None and existing.is_alive():
                return False

            def _worker() -> None:
                self.log_bus.publish_status(asset_id, "RUNNING", f"start={start_stage.value}")
                try:
                    final_m = self.orchestrator.run_from_stage(
                        asset_id=asset_id,
                        start_stage=start_stage,
                        stop_after=stop_after,
                        on_log=lambda line: self.log_bus.publish_log(asset_id, line),
                    )
                    if final_m.last_error is not None:
                        self.log_bus.publish_log(
                            asset_id,
                            f"[{final_m.last_error.error_code}] {final_m.last_error.message}",
                        )
                    detail = final_m.last_error.error_code if final_m.last_error else None
                    self.log_bus.publish_status(asset_id, final_m.status.value, detail)
                except Exception as exc:
                    err_msg = str(exc) or exc.__class__.__name__
                    self.log_bus.publish_log(asset_id, f"[Controller Error] {err_msg}")
                    try:
                        m = self.repo.load(asset_id)
                        if m.status in {
                            JobStatus.GENERATING,
                            JobStatus.OPTIMIZING,
                            JobStatus.RIGGING,
                            JobStatus.VERIFYING_LOD,
                        }:
                            m.status = JobStatus.FAILED
                            m.last_error = ErrorRecord(
                                stage=start_stage,
                                error_code="E9000_UNHANDLED_EXCEPTION",
                                message=err_msg,
                            )
                            self.repo.save_atomic(m)
                    except Exception:
                        pass
                    self.log_bus.publish_status(asset_id, "FAILED", err_msg)
                finally:
                    with self._run_lock:
                        self._running_jobs.pop(asset_id, None)

            thread = threading.Thread(
                target=_worker,
                name=f"studio-job-{asset_id}",
                daemon=True,
            )
            self._running_jobs[asset_id] = thread
            thread.start()
            return True

    def cancel_job(self, asset_id: str) -> bool:
        cancelled = self.orchestrator.cancel_active_job(asset_id)
        if cancelled:
            self.log_bus.publish_log(asset_id, "[Controller] Cancel signal sent to active job")
        return cancelled

    def open_manual_edit(self, asset_id: str) -> dict[str, object]:
        pid = self.orchestrator.open_manual_edit(asset_id)
        manifest = self.repo.load(asset_id)
        export_target = (self.repo.workspace_dir(asset_id) / "03_rigged" / f"{manifest.slug}_rigged.glb").as_posix()
        self.log_bus.publish_log(asset_id, f"[ManualEdit] Blender GUI PID={pid} | export target: {export_target}")
        self.log_bus.publish_status(asset_id, manifest.status.value, f"blender_pid={pid}")
        return {
            "asset_id": asset_id,
            "pid": pid,
            "status": manifest.status.value,
            "export_target": export_target,
        }

    def sync_manual_edit(self, asset_id: str) -> AssetManifest:
        manifest = self.orchestrator.sync_manual_edit(
            asset_id=asset_id,
            on_log=lambda line: self.log_bus.publish_log(asset_id, line),
        )
        self.log_bus.publish_status(asset_id, manifest.status.value, "manual_edit_synced")
        return manifest

    def publish_job(
        self,
        asset_id: str,
        target_project_dir: Optional[Path] = None,
        relative_subdir: str = "assets/generated",
    ) -> AssetManifest:
        manifest = self.orchestrator.publish_asset(
            asset_id=asset_id,
            target_project_dir=target_project_dir,
            relative_subdir=relative_subdir,
        )
        self.log_bus.publish_status(
            asset_id,
            manifest.status.value,
            manifest.artifacts.published_target_path,
        )
        return manifest

    def get_logs_text(self, asset_id: str) -> str:
        lines = self.log_bus.get_log_lines(asset_id)
        if lines:
            return "\n".join(lines)
        ws_logs = self.repo.workspace_dir(asset_id) / "logs"
        if not ws_logs.is_dir():
            return ""
        chunks: list[str] = []
        for log_file in sorted(ws_logs.glob("*.log")):
            chunks.append(f"=== {log_file.name} ===")
            chunks.append(log_file.read_text(encoding="utf-8", errors="replace").strip())
        return "\n".join(chunks)

    def resolve_asset_file(self, asset_id: str, rel_path: str) -> Path:
        return self.sandbox.resolve_asset_file(asset_id, rel_path)
