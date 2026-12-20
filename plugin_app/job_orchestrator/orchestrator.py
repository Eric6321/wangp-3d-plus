"""Main pipeline orchestrator coordinating FSM, GPU mutex, and engine adapters."""
from __future__ import annotations

from pathlib import Path
import threading
from typing import Optional

from plugin_app.adapters.base import (
    IBlenderAdapter,
    IGodotAdapter,
    IModelSourceAdapter,
    IRiggerAdapter,
    LogCallback,
)
from plugin_app.core_schemas import (
    AssetCategory,
    AssetManifest,
    ErrorRecord,
    JobStatus,
    ManifestRepository,
    PipelineStage,
    RigReport,
    RiggerEngine,
    RuntimeEnvConfig,
    Stage1Config,
    Stage2Config,
    Stage3Config,
    Stage4BConfig,
)

from .gpu_mutex import GpuMutexManager
from .state_machine import (
    InvalidStateTransitionError,
    JobStateMachine,
    PrerequisiteMissingError,
)


class PipelineOrchestrator:
    """串接 Stage 1~4B、斷點續跑、GPU 鎖隔離、人工精修與單鍵發佈的主排程器。"""

    def __init__(
        self,
        repo: ManifestRepository,
        env_cfg: RuntimeEnvConfig,
        gpu_lock: GpuMutexManager,
        wangp_adapter: IModelSourceAdapter,
        blender_adapter: IBlenderAdapter,
        rigger_adapter: IRiggerAdapter,
        godot_adapter: IGodotAdapter,
    ) -> None:
        self.repo = repo
        self.env_cfg = env_cfg
        self.gpu_lock = gpu_lock
        self.wangp_adapter = wangp_adapter
        self.blender_adapter = blender_adapter
        self.rigger_adapter = rigger_adapter
        self.godot_adapter = godot_adapter
        self._cancel_lock = threading.Lock()
        self._active_cancels: dict[str, threading.Event] = {}

    def create_job(
        self,
        name: str,
        category: AssetCategory,
        s1: Optional[Stage1Config] = None,
        s2: Optional[Stage2Config] = None,
        s3: Optional[Stage3Config] = None,
        s4b: Optional[Stage4BConfig] = None,
    ) -> AssetManifest:
        return self.repo.create_workspace(
            asset_name=name,
            category=category,
            stage1_config=s1,
            stage2_config=s2,
            stage3_config=s3,
            stage4b_config=s4b,
        )

    def cancel_active_job(self, asset_id: str) -> bool:
        with self._cancel_lock:
            event = self._active_cancels.get(asset_id)
            if event is None:
                return False
            event.set()
            return True

    def run_from_stage(
        self,
        asset_id: str,
        start_stage: PipelineStage,
        stop_after: Optional[PipelineStage] = None,
        on_log: Optional[LogCallback] = None,
    ) -> AssetManifest:
        manifest = self.repo.load(asset_id)
        ws_dir = self.repo.workspace_dir(asset_id)
        stages = self._build_stage_sequence(manifest, start_stage, stop_after)

        JobStateMachine.validate_stage_prerequisites(manifest, ws_dir, stages[0])

        cancel_event = threading.Event()
        with self._cancel_lock:
            self._active_cancels[asset_id] = cancel_event

        try:
            for stage in stages:
                JobStateMachine.validate_stage_prerequisites(manifest, ws_dir, stage)
                ok = self._execute_single_stage(
                    manifest=manifest,
                    ws_dir=ws_dir,
                    stage=stage,
                    cancel_event=cancel_event,
                    on_log=on_log,
                )
                if not ok:
                    return manifest
            return manifest
        finally:
            with self._cancel_lock:
                self._active_cancels.pop(asset_id, None)

    def open_manual_edit(self, asset_id: str) -> int:
        manifest = self.repo.load(asset_id)
        ws_dir = self.repo.workspace_dir(asset_id)
        work_rel = manifest.artifacts.work_blend
        if not work_rel or not (ws_dir / work_rel).is_file():
            raise PrerequisiteMissingError(
                PipelineStage.STAGE3_RIG,
                f"work_blend ({work_rel!r})",
            )

        JobStateMachine.transition(manifest, JobStatus.MANUAL_EDITING)
        self.repo.save_atomic(manifest)

        target_export_glb = ws_dir / "03_rigged" / f"{manifest.slug}_rigged.glb"
        return self.blender_adapter.launch_manual_edit_gui(
            work_blend=ws_dir / work_rel,
            target_export_glb=target_export_glb,
        )

    def sync_manual_edit(
        self,
        asset_id: str,
        on_log: Optional[LogCallback] = None,
    ) -> AssetManifest:
        manifest = self.repo.load(asset_id)
        ws_dir = self.repo.workspace_dir(asset_id)
        rigged_rel = f"03_rigged/{manifest.slug}_rigged.glb"
        rigged_glb = ws_dir / rigged_rel
        if not rigged_glb.is_file():
            raise PrerequisiteMissingError(PipelineStage.STAGE3_RIG, rigged_rel)

        report_json = ws_dir / "03_rigged" / "rig_report.json"
        res = self.blender_adapter.verify_manual_rig_glb(
            rigged_glb=rigged_glb,
            report_json=report_json,
            cancel_event=threading.Event(),
            on_log=on_log,
        )

        if res.data is not None:
            res.data.is_manual_edited = True
            manifest.reports.gate2_rig = res.data

        if res.success and res.data is not None and res.data.gate_passed:
            manifest.artifacts.rigged_final_glb = rigged_rel
            manifest.last_error = None
            JobStateMachine.transition(manifest, JobStatus.RIGGED)
            self.repo.save_atomic(manifest)
            return manifest

        return self._record_failure(
            manifest=manifest,
            ws_dir=ws_dir,
            stage=PipelineStage.STAGE3_RIG,
            error_code=res.error_code or "E3003_RIG_NORMALIZE_GATE2_FAIL",
            message=res.error_message or "人工精修後 Gate 2 驗收未通過",
            log_path=res.log_path,
        )

    def publish_asset(
        self,
        asset_id: str,
        target_project_dir: Optional[Path] = None,
        relative_subdir: str = "assets/generated",
    ) -> AssetManifest:
        manifest = self.repo.load(asset_id)
        if manifest.status not in {JobStatus.VERIFIED, JobStatus.PUBLISHED}:
            raise InvalidStateTransitionError(
                manifest.status,
                JobStatus.PUBLISHED,
                f"僅允許於 VERIFIED 或 PUBLISHED 狀態執行發佈，目前狀態為 {manifest.status.value}",
            )

        ws_dir = self.repo.workspace_dir(asset_id)
        delivery_rel = manifest.active_delivery_glb()
        if not delivery_rel or not (ws_dir / delivery_rel).is_file():
            raise PrerequisiteMissingError(
                PipelineStage.STAGE4B_GODOT_LOD,
                f"active_delivery_glb ({delivery_rel!r})",
            )

        target_root = target_project_dir or self.env_cfg.paths.default_publish_target
        if target_root is None:
            raise ValueError("未指定發佈目標專案目錄且 runtime_env.default_publish_target 為空")

        published_path = self.godot_adapter.publish_to_project(
            delivery_glb=ws_dir / delivery_rel,
            manifest=manifest,
            target_project_dir=Path(target_root),
            relative_subdir=relative_subdir,
        )
        manifest.artifacts.published_target_path = Path(published_path).as_posix()
        manifest.last_error = None
        JobStateMachine.transition(manifest, JobStatus.PUBLISHED)
        self.repo.save_atomic(manifest)
        return manifest

    @staticmethod
    def _build_stage_sequence(
        manifest: AssetManifest,
        start_stage: PipelineStage,
        stop_after: Optional[PipelineStage],
    ) -> list[PipelineStage]:
        if manifest.stage3_config.enabled:
            full_order = [
                PipelineStage.STAGE1_GENERATE,
                PipelineStage.STAGE2_OPTIMIZE,
                PipelineStage.STAGE3_RIG,
                PipelineStage.STAGE4B_GODOT_LOD,
            ]
        else:
            full_order = [
                PipelineStage.STAGE1_GENERATE,
                PipelineStage.STAGE2_OPTIMIZE,
                PipelineStage.STAGE4B_GODOT_LOD,
            ]

        if start_stage not in full_order:
            raise ValueError(
                f"階段 {start_stage.value} 未啟用（stage3_config.enabled={manifest.stage3_config.enabled}）"
            )
        start_idx = full_order.index(start_stage)
        if stop_after is None:
            return full_order[start_idx:]
        if stop_after not in full_order:
            raise ValueError(f"無效的 stop_after 階段：{stop_after.value}")
        stop_idx = full_order.index(stop_after)
        if stop_idx < start_idx:
            raise ValueError("stop_after 不可早於 start_stage")
        return full_order[start_idx : stop_idx + 1]

    def _execute_single_stage(
        self,
        manifest: AssetManifest,
        ws_dir: Path,
        stage: PipelineStage,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback],
    ) -> bool:
        try:
            if stage == PipelineStage.STAGE1_GENERATE:
                return self._run_stage1(manifest, ws_dir, cancel_event, on_log)
            if stage == PipelineStage.STAGE2_OPTIMIZE:
                return self._run_stage2(manifest, ws_dir, cancel_event, on_log)
            if stage == PipelineStage.STAGE3_RIG:
                return self._run_stage3(manifest, ws_dir, cancel_event, on_log)
            if stage == PipelineStage.STAGE4B_GODOT_LOD:
                return self._run_stage4b(manifest, ws_dir, cancel_event, on_log)
            raise ValueError(f"未知階段: {stage}")
        except Exception as exc:
            msg = str(exc) or exc.__class__.__name__
            if on_log is not None:
                on_log(f"[{stage.value}][ERROR] {msg}")
            self._record_failure(
                manifest=manifest,
                ws_dir=ws_dir,
                stage=stage,
                error_code="E9002_USER_CANCELLED" if cancel_event.is_set() else "E9000_UNHANDLED_EXCEPTION",
                message=msg,
                log_path=None,
            )
            return False

    def _record_stage_error(
        self,
        manifest: AssetManifest,
        ws_dir: Path,
        stage: PipelineStage,
        res: object,
        default_code: str,
        default_msg: str,
    ) -> bool:
        self._record_failure(
            manifest,
            ws_dir,
            stage,
            getattr(res, "error_code", None) or default_code,
            getattr(res, "error_message", None) or default_msg,
            getattr(res, "log_path", None),
        )
        return False

    def _run_stage1(
        self,
        manifest: AssetManifest,
        ws_dir: Path,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback],
    ) -> bool:
        JobStateMachine.transition(manifest, JobStatus.GENERATING)
        self.repo.save_atomic(manifest)

        if manifest.stage1_config.mode == "wangp_generate":
            # Stage 1 runs inside Wan2GP's own queue: hold local lock only, never grab external VRAM hook
            with self.gpu_lock.hold(
                manifest.asset_id,
                PipelineStage.STAGE1_GENERATE,
                release_external_vram=False,
            ):
                res = self.wangp_adapter.acquire_raw_model(
                    ws_dir, manifest.slug, manifest.stage1_config, cancel_event, on_log
                )
        else:
            res = self.wangp_adapter.acquire_raw_model(
                ws_dir, manifest.slug, manifest.stage1_config, cancel_event, on_log
            )

        concept_png = ws_dir / "01_raw" / f"{manifest.slug}_concept.png"
        if concept_png.is_file():
            manifest.artifacts.concept_image_png = self._to_rel_posix(ws_dir, concept_png)

        if res.data is not None:
            raw_path, metrics = res.data
            manifest.artifacts.raw_highpoly_glb = self._to_rel_posix(ws_dir, raw_path)
            manifest.reports.gate0_raw = metrics

        if self._check_cancelled(manifest, ws_dir, PipelineStage.STAGE1_GENERATE, cancel_event, res, "Stage 1"):
            return False
        if not res.success or res.data is None or not res.data[1].gate_passed:
            return self._record_stage_error(
                manifest, ws_dir, PipelineStage.STAGE1_GENERATE, res,
                "E1001_STAGE1_GATE0_FAIL", "Stage 1 原始高模 Gate 0 驗收未通過",
            )
        return self._mark_stage_done(manifest, JobStatus.GENERATED)

    def _run_stage2(
        self,
        manifest: AssetManifest,
        ws_dir: Path,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback],
    ) -> bool:
        JobStateMachine.transition(manifest, JobStatus.OPTIMIZING)
        self.repo.save_atomic(manifest)

        assert manifest.artifacts.raw_highpoly_glb is not None
        raw_glb = ws_dir / manifest.artifacts.raw_highpoly_glb
        out_dir = ws_dir / "02_baked"

        with self.gpu_lock.hold(manifest.asset_id, PipelineStage.STAGE2_OPTIMIZE):
            res = self.blender_adapter.run_retopo_and_bake(
                raw_glb, out_dir, manifest.slug, manifest.stage2_config, cancel_event, on_log
            )

        if res.data is not None:
            baked_glb, work_blend, report = res.data
            manifest.artifacts.lowpoly_baked_glb = self._to_rel_posix(ws_dir, baked_glb)
            manifest.artifacts.work_blend = self._to_rel_posix(ws_dir, work_blend)
            manifest.reports.gate1_optimize = report

        if self._check_cancelled(manifest, ws_dir, PipelineStage.STAGE2_OPTIMIZE, cancel_event, res, "Stage 2"):
            return False
        if not res.success or res.data is None or not res.data[2].gate_passed:
            return self._record_stage_error(
                manifest, ws_dir, PipelineStage.STAGE2_OPTIMIZE, res,
                "E2001_STAGE2_GATE1_FAIL", "Stage 2 重拓撲與烘焙 Gate 1 驗收未通過",
            )
        return self._mark_stage_done(manifest, JobStatus.OPTIMIZED)

    def _run_stage3(
        self,
        manifest: AssetManifest,
        ws_dir: Path,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback],
    ) -> bool:
        JobStateMachine.transition(manifest, JobStatus.RIGGING)
        self.repo.save_atomic(manifest)

        assert manifest.artifacts.lowpoly_baked_glb is not None
        baked_glb = ws_dir / manifest.artifacts.lowpoly_baked_glb
        out_dir = ws_dir / "03_rigged"

        rig_engine = manifest.stage3_config.engine
        if rig_engine == RiggerEngine.MANUAL_BLENDER:
            self._record_failure(
                manifest, ws_dir, PipelineStage.STAGE3_RIG,
                "E3004_MANUAL_RIG_REQUIRED",
                "Stage 3 引擎設定為 manual_blender，請按「在 Blender 精修」完成綁定匯出後再點「同步精修檔」",
                None,
            )
            return False
        if rig_engine in {RiggerEngine.AUTO_RIG_PRO, RiggerEngine.SKINTOKENS}:
            self._record_failure(
                manifest, ws_dir, PipelineStage.STAGE3_RIG,
                "E3005_ENGINE_NOT_SUPPORTED",
                f"綁定引擎 '{rig_engine.value}' 尚未提供自動化 Adapter，請改選 unirig 或使用「在 Blender 精修」手動綁定",
                None,
            )
            return False

        with self.gpu_lock.hold(manifest.asset_id, PipelineStage.STAGE3_RIG):
            rig_res = self.rigger_adapter.predict_rig_and_skin(
                baked_glb, out_dir, manifest.slug, manifest.stage3_config, cancel_event, on_log
            )
        if rig_res.data is not None:
            manifest.artifacts.rigged_raw_fbx = self._to_rel_posix(ws_dir, rig_res.data)
        if self._check_cancelled(manifest, ws_dir, PipelineStage.STAGE3_RIG, cancel_event, rig_res, "Stage 3a"):
            return False
        if not rig_res.success or rig_res.data is None:
            return self._record_stage_error(
                manifest, ws_dir, PipelineStage.STAGE3_RIG, rig_res,
                "E3001_UNIRIG_FAILED", "Stage 3a UniRig 骨架推論失敗",
            )

        if not manifest.stage3_config.auto_normalize_blender:
            warn_msg = "auto_normalize_blender=False：已跳過 Stage 3b Blender 標準化與 Gate 2 驗收"
            if on_log is not None:
                on_log(f"[Stage3][WARN] {warn_msg}")
            manifest.reports.gate2_rig = RigReport(
                engine_used=rig_engine.value,
                seed_used=manifest.stage3_config.seed,
                bone_count=0,
                root_bone_names=[],
                unskinned_vertex_ratio=0.0,
                textures_preserved=manifest.stage3_config.preserve_textures,
                gate_passed=True,
                warnings=[warn_msg],
            )
            return self._mark_stage_done(manifest, JobStatus.RIGGED)

        output_glb = out_dir / f"{manifest.slug}_rigged.glb"
        report_json = out_dir / "rig_report.json"
        norm_res = self.blender_adapter.normalize_rigged_asset(
            rigged_raw_fbx=rig_res.data,
            baked_glb=baked_glb,
            output_glb=output_glb,
            report_json=report_json,
            engine_used=rig_engine.value,
            seed_used=manifest.stage3_config.seed,
            cancel_event=cancel_event,
            on_log=on_log,
            preserve_textures=manifest.stage3_config.preserve_textures,
        )
        if norm_res.data is not None:
            manifest.reports.gate2_rig = norm_res.data
        if self._check_cancelled(manifest, ws_dir, PipelineStage.STAGE3_RIG, cancel_event, norm_res, "Stage 3b"):
            return False
        if not norm_res.success or norm_res.data is None or not norm_res.data.gate_passed:
            return self._record_stage_error(
                manifest, ws_dir, PipelineStage.STAGE3_RIG, norm_res,
                "E3003_RIG_NORMALIZE_GATE2_FAIL", "Stage 3b 骨架標準化 Gate 2 驗收未通過",
            )

        manifest.artifacts.rigged_final_glb = self._to_rel_posix(ws_dir, output_glb)
        return self._mark_stage_done(manifest, JobStatus.RIGGED)

    def _run_stage4b(
        self,
        manifest: AssetManifest,
        ws_dir: Path,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback],
    ) -> bool:
        JobStateMachine.transition(manifest, JobStatus.VERIFYING_LOD)
        self.repo.save_atomic(manifest)

        delivery_rel = manifest.active_delivery_glb()
        assert delivery_rel is not None
        delivery_glb = ws_dir / delivery_rel
        out_dir = ws_dir / "04_godot_verify"

        with self.gpu_lock.hold(manifest.asset_id, PipelineStage.STAGE4B_GODOT_LOD):
            res = self.godot_adapter.verify_and_capture_lod(
                delivery_glb, out_dir, manifest.slug, manifest.stage4b_config, cancel_event, on_log
            )
        if res.data is not None:
            manifest.reports.gate3_godot_lod = res.data
        if self._check_cancelled(manifest, ws_dir, PipelineStage.STAGE4B_GODOT_LOD, cancel_event, res, "Stage 4B"):
            return False
        if not res.success or res.data is None or not res.data.gate_passed:
            return self._record_stage_error(
                manifest, ws_dir, PipelineStage.STAGE4B_GODOT_LOD, res,
                "E4001_GODOT_LOD_GATE3_FAIL", "Stage 4B Godot LOD Gate 3 驗收未通過",
            )
        return self._mark_stage_done(manifest, JobStatus.VERIFIED)

    def _check_cancelled(
        self,
        manifest: AssetManifest,
        ws_dir: Path,
        stage: PipelineStage,
        cancel_event: threading.Event,
        res: object,
        label: str,
    ) -> bool:
        error_code = getattr(res, "error_code", None)
        if not cancel_event.is_set() and error_code != "E9002_USER_CANCELLED":
            return False
        self._record_failure(
            manifest, ws_dir, stage,
            "E9002_USER_CANCELLED",
            getattr(res, "error_message", None) or f"使用者取消 {label}",
            getattr(res, "log_path", None),
        )
        return True

    def _mark_stage_done(self, manifest: AssetManifest, target: JobStatus) -> bool:
        manifest.last_error = None
        JobStateMachine.transition(manifest, target)
        self.repo.save_atomic(manifest)
        return True

    def _record_failure(
        self,
        manifest: AssetManifest,
        ws_dir: Path,
        stage: PipelineStage,
        error_code: str,
        message: str,
        log_path: Optional[Path],
    ) -> AssetManifest:
        if log_path is None:
            fallback_log = ws_dir / "logs" / f"{stage.value}.log"
            fallback_log.parent.mkdir(parents=True, exist_ok=True)
            with open(fallback_log, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(f"[{error_code}] {message}\n")
            log_path = fallback_log
        log_rel = self._to_rel_posix(ws_dir, log_path)
        manifest.last_error = ErrorRecord(
            stage=stage,
            error_code=error_code,
            message=message,
            log_rel_path=log_rel,
        )
        JobStateMachine.transition(manifest, JobStatus.FAILED)
        self.repo.save_atomic(manifest)
        return manifest

    @staticmethod
    def _to_rel_posix(ws_dir: Path, target: Path) -> str:
        try:
            return Path(target).resolve().relative_to(Path(ws_dir).resolve()).as_posix()
        except ValueError:
            return Path(target).as_posix()
