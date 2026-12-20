"""End-to-end orchestration tests covering Flows A, B, C, static branching, and negative cases."""
from __future__ import annotations

from pathlib import Path
import threading

import pytest

from plugin_app.core_schemas import (
    AssetCategory,
    JobStatus,
    PipelineStage,
    Stage1Config,
    Stage3Config,
)
from plugin_app.job_orchestrator import InvalidStateTransitionError
from tests.conftest import OrchestratorHarness


class TestOrchestratorFlows:
    def test_flow_a_rigged_character_full_pipeline_to_published(
        self,
        orchestrator_harness: OrchestratorHarness,
    ) -> None:
        h = orchestrator_harness
        manifest = h.orchestrator.create_job(
            name="Vampire Knight",
            category=AssetCategory.HERO,
            s1=Stage1Config(mode="wangp_generate", prompt="vampire knight"),
            s3=Stage3Config(enabled=True, seed=42),
        )

        final_m = h.orchestrator.run_from_stage(manifest.asset_id, PipelineStage.STAGE1_GENERATE)
        assert final_m.status == JobStatus.VERIFIED
        assert final_m.last_valid_status == JobStatus.VERIFIED
        assert final_m.reports.gate0_raw is not None and final_m.reports.gate0_raw.gate_passed
        assert final_m.reports.gate1_optimize is not None and final_m.reports.gate1_optimize.gate_passed
        assert final_m.reports.gate2_rig is not None and final_m.reports.gate2_rig.gate_passed
        assert final_m.reports.gate3_godot_lod is not None and final_m.reports.gate3_godot_lod.gate_passed

        # GPU lock boundaries verified
        assert h.wangp.gpu_held_during_call == [True]
        assert h.blender.stage2_gpu_held == [True]
        assert h.rigger.gpu_held_during_call == [True]
        assert h.blender.normalize_gpu_held == [False]  # Stage 3b pure CPU
        assert h.godot.gpu_held_during_verify == [True]
        assert h.gpu_lock.current_holder() is None
        assert h.godot.last_delivery_glb is not None
        assert h.godot.last_delivery_glb.name.endswith("_rigged.glb")

        published = h.orchestrator.publish_asset(manifest.asset_id)
        assert published.status == JobStatus.PUBLISHED
        assert published.artifacts.published_target_path is not None
        assert Path(published.artifacts.published_target_path).is_file()

    def test_static_prop_skips_stage3_and_external_import_skips_gpu_lock(
        self,
        orchestrator_harness: OrchestratorHarness,
        tmp_path: Path,
    ) -> None:
        h = orchestrator_harness
        ext_glb = tmp_path / "external_crate.glb"
        ext_glb.write_bytes(b"glTF-ext")

        manifest = h.orchestrator.create_job(
            name="Iron Crate",
            category=AssetCategory.PROP,
            s1=Stage1Config(mode="external_import", external_source_path=ext_glb),
            s3=Stage3Config(enabled=False),
        )
        final_m = h.orchestrator.run_from_stage(manifest.asset_id, PipelineStage.STAGE1_GENERATE)

        assert final_m.status == JobStatus.VERIFIED
        assert h.wangp.gpu_held_during_call == [False]  # external_import does not hold GPU
        assert h.rigger.calls == 0
        assert h.blender.normalize_calls == 0
        assert h.godot.verify_calls == 1
        assert h.godot.last_delivery_glb is not None
        assert h.godot.last_delivery_glb.name.endswith("_baked.glb")

    def test_flow_b_stage3_failure_preserves_optimized_and_resumes_with_new_seed(
        self,
        orchestrator_harness: OrchestratorHarness,
    ) -> None:
        h = orchestrator_harness
        h.rigger.succeed = False

        manifest = h.orchestrator.create_job(
            name="Blood Paladin",
            category=AssetCategory.UNIT,
            s3=Stage3Config(enabled=True, seed=42),
        )
        failed_m = h.orchestrator.run_from_stage(manifest.asset_id, PipelineStage.STAGE1_GENERATE)

        assert failed_m.status == JobStatus.FAILED
        assert failed_m.last_valid_status == JobStatus.OPTIMIZED
        assert failed_m.last_error is not None
        assert failed_m.last_error.stage == PipelineStage.STAGE3_RIG
        assert h.wangp.calls == 1
        assert h.blender.stage2_calls == 1
        assert h.godot.verify_calls == 0

        # Update seed and resume from Stage 3 only
        failed_m.stage3_config.seed = 99
        h.repo.save_atomic(failed_m)
        h.rigger.succeed = True

        resumed_m = h.orchestrator.run_from_stage(manifest.asset_id, PipelineStage.STAGE3_RIG)
        assert resumed_m.status == JobStatus.VERIFIED
        assert resumed_m.last_error is None
        assert h.wangp.calls == 1
        assert h.blender.stage2_calls == 1
        assert h.rigger.seeds_seen == [42, 99]
        assert h.godot.verify_calls == 1

    def test_flow_c_manual_blender_edit_and_sync_then_stage4b(
        self,
        orchestrator_harness: OrchestratorHarness,
    ) -> None:
        h = orchestrator_harness
        manifest = h.orchestrator.create_job(
            name="Yokai Fox",
            category=AssetCategory.CREATURE,
            s3=Stage3Config(enabled=True),
        )
        opt_m = h.orchestrator.run_from_stage(
            manifest.asset_id,
            PipelineStage.STAGE1_GENERATE,
            stop_after=PipelineStage.STAGE2_OPTIMIZE,
        )
        assert opt_m.status == JobStatus.OPTIMIZED

        pid = h.orchestrator.open_manual_edit(manifest.asset_id)
        assert pid == 42420
        assert h.blender.gui_gpu_held == [False]
        assert h.repo.load(manifest.asset_id).status == JobStatus.MANUAL_EDITING

        # Simulate artist exporting manually rigged GLB in Blender
        ws_dir = h.repo.workspace_dir(manifest.asset_id)
        manual_glb = ws_dir / "03_rigged" / f"{opt_m.slug}_rigged.glb"
        manual_glb.write_bytes(b"glTF-manual-arp")

        synced = h.orchestrator.sync_manual_edit(manifest.asset_id)
        assert synced.status == JobStatus.RIGGED
        assert synced.reports.gate2_rig is not None
        assert synced.reports.gate2_rig.is_manual_edited is True
        assert h.blender.manual_verify_gpu_held == [False]

        verified = h.orchestrator.run_from_stage(manifest.asset_id, PipelineStage.STAGE4B_GODOT_LOD)
        assert verified.status == JobStatus.VERIFIED


class TestOrchestratorNegativeCases:
    def test_stage2_gate1_fail_blocks_stage3(
        self,
        orchestrator_harness: OrchestratorHarness,
    ) -> None:
        h = orchestrator_harness
        h.blender.stage2_gate_passed = False

        manifest = h.orchestrator.create_job(
            name="Overbudget Boss",
            category=AssetCategory.HERO,
            s3=Stage3Config(enabled=True),
        )
        result_m = h.orchestrator.run_from_stage(manifest.asset_id, PipelineStage.STAGE1_GENERATE)

        assert result_m.status == JobStatus.FAILED
        assert result_m.last_valid_status == JobStatus.GENERATED
        assert result_m.last_error is not None
        assert result_m.last_error.error_code == "E2001_STAGE2_GATE1_FAIL"
        assert h.rigger.calls == 0
        assert h.godot.verify_calls == 0

    def test_cancel_active_job_records_e9002_and_releases_gpu_lock(
        self,
        orchestrator_harness: OrchestratorHarness,
    ) -> None:
        h = orchestrator_harness
        stage2_entered = threading.Event()
        h.blender.block_stage2_until_cancel = stage2_entered

        manifest = h.orchestrator.create_job(
            name="Cancel Target",
            category=AssetCategory.PROP,
            s3=Stage3Config(enabled=False),
        )

        outcome: list = []

        def run_worker() -> None:
            outcome.append(
                h.orchestrator.run_from_stage(manifest.asset_id, PipelineStage.STAGE1_GENERATE)
            )

        t = threading.Thread(target=run_worker, daemon=True)
        t.start()

        assert stage2_entered.wait(timeout=5.0), "Stage 2 did not start"
        assert h.orchestrator.cancel_active_job(manifest.asset_id) is True
        t.join(timeout=5.0)

        assert len(outcome) == 1
        cancelled_m = outcome[0]
        assert cancelled_m.status == JobStatus.FAILED
        assert cancelled_m.last_valid_status == JobStatus.GENERATED
        assert cancelled_m.last_error is not None
        assert cancelled_m.last_error.error_code == "E9002_USER_CANCELLED"
        assert h.gpu_lock.current_holder() is None
        assert h.godot.verify_calls == 0

    def test_publish_before_verified_is_rejected(
        self,
        orchestrator_harness: OrchestratorHarness,
    ) -> None:
        h = orchestrator_harness
        manifest = h.orchestrator.create_job(name="Unverified", category=AssetCategory.PROP)
        h.orchestrator.run_from_stage(
            manifest.asset_id,
            PipelineStage.STAGE1_GENERATE,
            stop_after=PipelineStage.STAGE2_OPTIMIZE,
        )
        with pytest.raises(InvalidStateTransitionError):
            h.orchestrator.publish_asset(manifest.asset_id)
        assert h.godot.publish_calls == 0
