"""Unit tests for JobStateMachine transitions and stage prerequisite checks."""
from __future__ import annotations

from pathlib import Path

import pytest

from plugin_app.core_schemas import (
    ArtifactPaths,
    AssetCategory,
    AssetManifest,
    JobStatus,
    PipelineStage,
    Stage3Config,
)
from plugin_app.job_orchestrator import (
    InvalidStateTransitionError,
    JobStateMachine,
    PrerequisiteMissingError,
)


def _make_manifest(
    status: JobStatus = JobStatus.CREATED,
    rig_enabled: bool = False,
) -> AssetManifest:
    return AssetManifest(
        asset_id="hero_knight_20261220_abcd",
        asset_name="Knight",
        slug="knight",
        category=AssetCategory.HERO,
        status=status,
        last_valid_status=status if status in JobStateMachine.STABLE_MILESTONES else JobStatus.CREATED,
        stage3_config=Stage3Config(enabled=rig_enabled),
    )


class TestJobStateMachineTransitions:
    def test_full_happy_path_updates_last_valid_status(self) -> None:
        m = _make_manifest(JobStatus.CREATED, rig_enabled=True)
        path = [
            JobStatus.GENERATING,
            JobStatus.GENERATED,
            JobStatus.OPTIMIZING,
            JobStatus.OPTIMIZED,
            JobStatus.RIGGING,
            JobStatus.RIGGED,
            JobStatus.VERIFYING_LOD,
            JobStatus.VERIFIED,
            JobStatus.PUBLISHED,
        ]
        for target in path:
            JobStateMachine.transition(m, target)
            assert m.status == target
            if target in JobStateMachine.STABLE_MILESTONES:
                assert m.last_valid_status == target

    def test_failed_preserves_last_valid_status_and_allows_resume(self) -> None:
        m = _make_manifest(JobStatus.CREATED)
        JobStateMachine.transition(m, JobStatus.GENERATING)
        JobStateMachine.transition(m, JobStatus.GENERATED)
        JobStateMachine.transition(m, JobStatus.OPTIMIZING)
        JobStateMachine.transition(m, JobStatus.OPTIMIZED)
        JobStateMachine.transition(m, JobStatus.RIGGING)
        JobStateMachine.transition(m, JobStatus.FAILED)

        assert m.status == JobStatus.FAILED
        assert m.last_valid_status == JobStatus.OPTIMIZED

        # Resume directly into RIGGING
        JobStateMachine.transition(m, JobStatus.RIGGING)
        JobStateMachine.transition(m, JobStatus.RIGGED)
        assert m.last_valid_status == JobStatus.RIGGED

    @pytest.mark.parametrize(
        ("start", "illegal_target"),
        [
            (JobStatus.CREATED, JobStatus.OPTIMIZING),
            (JobStatus.CREATED, JobStatus.VERIFIED),
            (JobStatus.CREATED, JobStatus.PUBLISHED),
            (JobStatus.GENERATED, JobStatus.RIGGING),
            (JobStatus.OPTIMIZED, JobStatus.PUBLISHED),
            (JobStatus.RIGGED, JobStatus.PUBLISHED),
            (JobStatus.MANUAL_EDITING, JobStatus.VERIFIED),
            (JobStatus.GENERATING, JobStatus.OPTIMIZED),
        ],
    )
    def test_illegal_transitions_raise_error(
        self,
        start: JobStatus,
        illegal_target: JobStatus,
    ) -> None:
        m = _make_manifest(start)
        with pytest.raises(InvalidStateTransitionError) as exc_info:
            JobStateMachine.transition(m, illegal_target)
        assert exc_info.value.error_code == "E9004_INVALID_STATE_TRANSITION"
        assert m.status == start


class TestStagePrerequisites:
    def test_missing_prerequisites_raise_error(self, tmp_path: Path) -> None:
        m = _make_manifest(JobStatus.CREATED, rig_enabled=True)

        # Stage 1 needs no prior artifact
        JobStateMachine.validate_stage_prerequisites(m, tmp_path, PipelineStage.STAGE1_GENERATE)

        for stage in (
            PipelineStage.STAGE2_OPTIMIZE,
            PipelineStage.STAGE3_RIG,
            PipelineStage.STAGE4B_GODOT_LOD,
        ):
            with pytest.raises(PrerequisiteMissingError) as exc_info:
                JobStateMachine.validate_stage_prerequisites(m, tmp_path, stage)
            assert exc_info.value.error_code == "E9003_PREREQUISITE_MISSING"

    def test_existing_prerequisites_pass(self, tmp_path: Path) -> None:
        (tmp_path / "01_raw").mkdir()
        (tmp_path / "02_baked").mkdir()
        (tmp_path / "03_rigged").mkdir()
        (tmp_path / "01_raw" / "knight_raw.glb").write_bytes(b"raw")
        (tmp_path / "02_baked" / "knight_baked.glb").write_bytes(b"baked")
        (tmp_path / "03_rigged" / "knight_rigged.glb").write_bytes(b"rigged")

        m = _make_manifest(JobStatus.RIGGED, rig_enabled=True)
        m.artifacts = ArtifactPaths(
            raw_highpoly_glb="01_raw/knight_raw.glb",
            lowpoly_baked_glb="02_baked/knight_baked.glb",
            rigged_final_glb="03_rigged/knight_rigged.glb",
        )

        JobStateMachine.validate_stage_prerequisites(m, tmp_path, PipelineStage.STAGE2_OPTIMIZE)
        JobStateMachine.validate_stage_prerequisites(m, tmp_path, PipelineStage.STAGE3_RIG)
        JobStateMachine.validate_stage_prerequisites(m, tmp_path, PipelineStage.STAGE4B_GODOT_LOD)
