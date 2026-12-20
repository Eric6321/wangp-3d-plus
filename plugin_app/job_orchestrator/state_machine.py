"""Finite state machine and stage prerequisite validation for asset pipeline jobs."""
from __future__ import annotations

from pathlib import Path

from plugin_app.core_schemas import AssetManifest, JobStatus, PipelineStage


class InvalidStateTransitionError(ValueError):
    """嘗試執行不在白名單內的非法狀態轉換。"""

    error_code = "E9004_INVALID_STATE_TRANSITION"

    def __init__(self, current: JobStatus, target: JobStatus, message: str | None = None) -> None:
        self.current = current
        self.target = target
        detail = message or f"不允許從 {current.value} 轉換至 {target.value}"
        super().__init__(detail)


class PrerequisiteMissingError(FileNotFoundError):
    """嘗試從指定階段啟動或續跑，但必要前驅產物缺失。"""

    error_code = "E9003_PREREQUISITE_MISSING"

    def __init__(self, stage: PipelineStage, missing_desc: str) -> None:
        self.stage = stage
        self.missing_desc = missing_desc
        super().__init__(f"階段 {stage.value} 缺少必要前驅產物：{missing_desc}")


STABLE_MILESTONES: frozenset[JobStatus] = frozenset(
    {
        JobStatus.CREATED,
        JobStatus.GENERATED,
        JobStatus.OPTIMIZED,
        JobStatus.RIGGED,
        JobStatus.VERIFIED,
        JobStatus.PUBLISHED,
    }
)

ALLOWED_TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    JobStatus.CREATED: frozenset({JobStatus.GENERATING, JobStatus.FAILED}),
    JobStatus.GENERATING: frozenset({JobStatus.GENERATED, JobStatus.FAILED}),
    JobStatus.GENERATED: frozenset(
        {JobStatus.GENERATING, JobStatus.OPTIMIZING, JobStatus.FAILED}
    ),
    JobStatus.OPTIMIZING: frozenset({JobStatus.OPTIMIZED, JobStatus.FAILED}),
    JobStatus.OPTIMIZED: frozenset(
        {
            JobStatus.GENERATING,
            JobStatus.OPTIMIZING,
            JobStatus.RIGGING,
            JobStatus.MANUAL_EDITING,
            JobStatus.VERIFYING_LOD,
            JobStatus.FAILED,
        }
    ),
    JobStatus.RIGGING: frozenset({JobStatus.RIGGED, JobStatus.FAILED}),
    JobStatus.RIGGED: frozenset(
        {
            JobStatus.GENERATING,
            JobStatus.OPTIMIZING,
            JobStatus.RIGGING,
            JobStatus.MANUAL_EDITING,
            JobStatus.VERIFYING_LOD,
            JobStatus.FAILED,
        }
    ),
    JobStatus.MANUAL_EDITING: frozenset({JobStatus.RIGGED, JobStatus.FAILED}),
    JobStatus.VERIFYING_LOD: frozenset({JobStatus.VERIFIED, JobStatus.FAILED}),
    JobStatus.VERIFIED: frozenset(
        {
            JobStatus.GENERATING,
            JobStatus.OPTIMIZING,
            JobStatus.RIGGING,
            JobStatus.MANUAL_EDITING,
            JobStatus.VERIFYING_LOD,
            JobStatus.PUBLISHED,
            JobStatus.FAILED,
        }
    ),
    JobStatus.PUBLISHED: frozenset(
        {
            JobStatus.GENERATING,
            JobStatus.OPTIMIZING,
            JobStatus.RIGGING,
            JobStatus.MANUAL_EDITING,
            JobStatus.VERIFYING_LOD,
            JobStatus.PUBLISHED,
            JobStatus.FAILED,
        }
    ),
    JobStatus.FAILED: frozenset(
        {
            JobStatus.GENERATING,
            JobStatus.OPTIMIZING,
            JobStatus.RIGGING,
            JobStatus.MANUAL_EDITING,
            JobStatus.VERIFYING_LOD,
            JobStatus.FAILED,
        }
    ),
}


class JobStateMachine:
    """維護任務合法狀態轉移與各階段前驅產物檢核。"""

    ALLOWED_TRANSITIONS = ALLOWED_TRANSITIONS
    STABLE_MILESTONES = STABLE_MILESTONES

    @classmethod
    def can_transition(cls, current: JobStatus, target: JobStatus) -> bool:
        return target in cls.ALLOWED_TRANSITIONS.get(current, frozenset())

    @classmethod
    def transition(cls, manifest: AssetManifest, target: JobStatus) -> None:
        if not cls.can_transition(manifest.status, target):
            raise InvalidStateTransitionError(manifest.status, target)
        manifest.status = target
        if target in cls.STABLE_MILESTONES:
            manifest.last_valid_status = target

    @staticmethod
    def validate_stage_prerequisites(
        manifest: AssetManifest,
        workspace_dir: Path,
        stage: PipelineStage,
    ) -> None:
        ws = Path(workspace_dir)
        if stage == PipelineStage.STAGE1_GENERATE:
            return

        if stage == PipelineStage.STAGE2_OPTIMIZE:
            rel = manifest.artifacts.raw_highpoly_glb
            if not rel or not (ws / rel).is_file():
                raise PrerequisiteMissingError(stage, f"raw_highpoly_glb ({rel!r})")
            return

        if stage == PipelineStage.STAGE3_RIG:
            rel = manifest.artifacts.lowpoly_baked_glb
            if not rel or not (ws / rel).is_file():
                raise PrerequisiteMissingError(stage, f"lowpoly_baked_glb ({rel!r})")
            return

        if stage == PipelineStage.STAGE4B_GODOT_LOD:
            rel = manifest.active_delivery_glb()
            if not rel or not (ws / rel).is_file():
                raise PrerequisiteMissingError(stage, f"active_delivery_glb ({rel!r})")
            return
