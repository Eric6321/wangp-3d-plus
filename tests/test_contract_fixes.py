"""Regression tests for full-pipeline P0/P1/P2 data contract fixes."""
from __future__ import annotations

from pathlib import Path

import pytest

from plugin import build_wan2gp_task_settings, select_generated_glb
from plugin_app.controller import StudioController
from plugin_app.core_schemas import (
    AssetCategory,
    JobStatus,
    PipelineStage,
    PresetLoader,
    RemeshEngine,
    RiggerEngine,
    Stage1Config,
    Stage2Config,
    Stage3Config,
    Stage4BConfig,
)
from plugin_app.frontend.tab_state_sync import (
    build_stage_configs_from_form,
    extract_form_values_from_manifest,
    format_manual_edit_guidance,
    parse_distances,
    validate_stage1_form,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestP0Stage1Wan2GPContracts:
    def test_stage1_defaults_aligned_to_hunyuan3d_with_deepy_and_pbr_paint(self) -> None:
        cfg = Stage1Config()
        assert cfg.generator_model == "hunyuan3d_21_shape"
        assert cfg.enable_pbr_paint is True
        assert cfg.use_deepy_planner is True
        assert cfg.auto_concept_t2i is True

    @pytest.mark.parametrize(
        ("model", "expected_upsampler"),
        [
            ("hunyuan3d_21_shape", "hunyuan3d_paint"),
            ("hunyuan3d_v2", "hunyuan3d_paint"),
            ("pixal3d", "supratex"),
            ("trellis2_shape", "trellis2_texture"),
        ],
    )
    def test_image_to_3d_models_attach_pbr_paint_upsampler_when_enabled(
        self, tmp_path: Path, model: str, expected_upsampler: str
    ) -> None:
        ref = tmp_path / "ref.png"
        ref.write_bytes(b"png")
        cfg = Stage1Config(
            mode="wangp_generate",
            generator_model=model,
            reference_image_path=ref,
            enable_pbr_paint=True,
            seed=7,
        )
        settings = build_wan2gp_task_settings(cfg)
        assert settings["image_refs"] == [str(ref)]
        assert settings["temporal_upsampling"] == expected_upsampler

        cfg_no_paint = cfg.model_copy(update={"enable_pbr_paint": False})
        settings_no_paint = build_wan2gp_task_settings(cfg_no_paint)
        assert "temporal_upsampling" not in settings_no_paint

    def test_qwen35_glb_coder_text_only_vs_vision_mode(self, tmp_path: Path) -> None:
        cfg_text = Stage1Config(mode="wangp_generate", generator_model="qwen35_glb_coder", prompt="wooden crate")
        s_text = build_wan2gp_task_settings(cfg_text)
        assert s_text["model_type"] == "qwen35_glb_coder"
        assert "config" not in s_text
        assert "image_refs" not in s_text

        ref = tmp_path / "crate.png"
        ref.write_bytes(b"png")
        cfg_vis = Stage1Config(
            mode="wangp_generate",
            generator_model="qwen35_glb_coder",
            prompt="wooden crate",
            reference_image_path=ref,
        )
        s_vis = build_wan2gp_task_settings(cfg_vis)
        assert s_vis["config"] == "input=vision"
        assert s_vis["image_refs"] == [str(ref)]

    def test_select_generated_glb_filters_mixed_outputs_and_rejects_non_glb(self) -> None:
        picked = select_generated_glb(
            ["C:/out/preview.png", "C:/out/raw_shape.glb", "C:/out/painted_final.glb", "C:/out/splat.ply"]
        )
        assert picked == Path("C:/out/painted_final.glb")

        with pytest.raises(RuntimeError, match="未產出 .glb"):
            select_generated_glb(["C:/out/preview.png", "C:/out/splat.ply"])


class TestP1Stage3RoutingAndOptions:
    def test_stage3_preserve_textures_passed_through_to_blender_adapter(self, orchestrator_harness) -> None:
        m = orchestrator_harness.orchestrator.create_job(
            name="NoTexRig",
            category=AssetCategory.HERO,
            s1=Stage1Config(mode="wangp_generate", prompt="knight"),
            s3=Stage3Config(enabled=True, engine=RiggerEngine.UNIRIG, preserve_textures=False),
        )
        final_m = orchestrator_harness.orchestrator.run_from_stage(
            m.asset_id, PipelineStage.STAGE1_GENERATE, stop_after=PipelineStage.STAGE3_RIG
        )
        assert final_m.status == JobStatus.RIGGED
        assert orchestrator_harness.blender.last_preserve_textures is False

    def test_stage3_auto_normalize_false_skips_blender_normalize(self, orchestrator_harness) -> None:
        m = orchestrator_harness.orchestrator.create_job(
            name="SkipNorm",
            category=AssetCategory.HERO,
            s1=Stage1Config(mode="wangp_generate", prompt="knight"),
            s3=Stage3Config(enabled=True, engine=RiggerEngine.UNIRIG, auto_normalize_blender=False),
        )
        final_m = orchestrator_harness.orchestrator.run_from_stage(
            m.asset_id, PipelineStage.STAGE1_GENERATE, stop_after=PipelineStage.STAGE3_RIG
        )
        assert final_m.status == JobStatus.RIGGED
        assert orchestrator_harness.rigger.calls == 1
        assert orchestrator_harness.blender.normalize_calls == 0

    @pytest.mark.parametrize(
        ("engine", "expected_code"),
        [
            (RiggerEngine.MANUAL_BLENDER, "E3004_MANUAL_RIG_REQUIRED"),
            (RiggerEngine.AUTO_RIG_PRO, "E3005_ENGINE_NOT_SUPPORTED"),
        ],
    )
    def test_stage3_non_unirig_engines_route_honestly_without_calling_unirig(
        self, orchestrator_harness, engine: RiggerEngine, expected_code: str
    ) -> None:
        m = orchestrator_harness.orchestrator.create_job(
            name=f"Rig_{engine.value}",
            category=AssetCategory.HERO,
            s1=Stage1Config(mode="wangp_generate", prompt="knight"),
            s3=Stage3Config(enabled=True, engine=engine),
        )
        final_m = orchestrator_harness.orchestrator.run_from_stage(
            m.asset_id, PipelineStage.STAGE1_GENERATE, stop_after=PipelineStage.STAGE3_RIG
        )
        assert final_m.status == JobStatus.FAILED
        assert final_m.last_error is not None
        assert final_m.last_error.error_code == expected_code
        assert orchestrator_harness.rigger.calls == 0


class TestP2HistorySyncResumeAndGuidance:
    def test_controller_update_job_configs_persists_before_resume(self, orchestrator_harness) -> None:
        presets = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
        ctrl = StudioController(
            repo=orchestrator_harness.repo,
            env_cfg=orchestrator_harness.env_cfg,
            presets_cfg=presets,
            orchestrator=orchestrator_harness.orchestrator,
        )
        m = ctrl.create_job(
            name="ResumeEdit",
            category=AssetCategory.PROP,
            s1=Stage1Config(mode="wangp_generate", prompt="crate", seed=1),
        )
        updated = ctrl.update_job_configs(
            m.asset_id,
            stage2_config=m.stage2_config.model_copy(update={"target_faces": 3333, "use_optix": False}),
            stage3_config=m.stage3_config.model_copy(update={"enabled": True, "seed": 99}),
        )
        reloaded = ctrl.get_job(m.asset_id)
        assert updated.stage2_config.target_faces == 3333
        assert reloaded.stage2_config.target_faces == 3333
        assert reloaded.stage2_config.use_optix is False
        assert reloaded.stage3_config.enabled is True
        assert reloaded.stage3_config.seed == 99

    def test_form_extract_build_validation_and_manual_guidance(self, orchestrator_harness, tmp_path: Path) -> None:
        presets = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
        preset = PresetLoader.get_category_preset(presets, AssetCategory.HERO)
        ref = tmp_path / "hero.png"
        ref.write_bytes(b"png")

        s1, s2, s3, s4b = build_stage_configs_from_form(
            preset=preset,
            s1_mode="wangp_generate",
            s1_ext="",
            s1_model="hunyuan3d_21_shape",
            s1_prompt="armored knight",
            s1_ref_image=str(ref),
            s1_pbr_paint=True,
            s1_use_deepy=True,
            s1_auto_t2i=True,
            s1_concept_prompt="armored knight white studio background",
            s1_seed=123,
            s2_faces=4500,
            s2_budget=11000,
            s2_engine=RemeshEngine.QUADRIFLOW.value,
            s2_tex=2048,
            s2_optix=False,
            s3_en=True,
            s3_seed=77,
            s4b_dist="2.0,15.0,40.0",
            s4b_thresh=1.2,
            s4b_no_lod=True,
        )
        m = orchestrator_harness.orchestrator.create_job(
            name="Knight",
            category=AssetCategory.HERO,
            s1=s1,
            s2=s2,
            s3=s3,
            s4b=s4b,
        )
        vals = extract_form_values_from_manifest(m)
        assert len(vals) == 22
        assert vals[0] == "Knight"
        assert vals[4] == "hunyuan3d_21_shape"
        assert vals[6] == str(ref)
        assert vals[7] is True
        assert vals[8] is True  # use_deepy_planner
        assert vals[9] is True  # auto_concept_t2i
        assert vals[16] is False  # use_optix
        assert vals[18] == 77  # s3_seed

        with pytest.raises(ValueError, match="測試距離格式錯誤"):
            parse_distances("2.0, abc")

        err = validate_stage1_form(
            s1_mode="wangp_generate",
            s1_ext="",
            s1_model="trellis2_shape",
            s1_prompt="statue",
            s1_ref_image=None,
            s1_auto_concept_t2i=False,
        )
        assert err is not None and "參考圖" in err
        # With auto_concept_t2i=True, prompt alone is valid without manual reference image!
        assert (
            validate_stage1_form(
                s1_mode="wangp_generate",
                s1_ext="",
                s1_model="hunyuan3d_21_shape",
                s1_prompt="civic ek9",
                s1_ref_image=None,
                s1_auto_concept_t2i=True,
            )
            is None
        )

        guide = format_manual_edit_guidance(
            {"pid": 9999, "status": "MANUAL_EDITING", "export_target": "D:/ws/03_rigged/knight_rigged.glb"}
        )
        assert "knight_rigged.glb" in guide
        assert "Gate 2" in guide


class TestNativeEnvAndVramRelease:
    def test_native_env_strips_pinokio_pollution_and_restores_temp(self) -> None:
        from plugin_app.adapters.native_env import apply_env_overrides, build_native_env_overrides

        polluted = {
            "VIRTUAL_ENV": "D:\\pinokio\\api\\wan.git\\app\\venv",
            "PYTHONHOME": "D:\\pinokio\\bin\\miniconda",
            "PYTHONPATH": "D:\\pinokio\\api\\wan.git\\app",
            "TMPDIR": "D:\\pinokio\\cache\\TMPDIR",
            "TEMP": "D:\\pinokio\\cache\\TMPDIR",
            "TMP": "D:\\pinokio\\cache\\TMPDIR",
            "LOCALAPPDATA": "C:\\Users\\it\\AppData\\Local",
            "PATH": "D:\\pinokio\\api\\wan.git\\app\\venv\\Scripts;C:\\Windows\\System32;D:\\pinokio\\bin",
        }
        overrides = build_native_env_overrides(polluted)
        cleaned = apply_env_overrides(polluted, overrides)
        assert "VIRTUAL_ENV" not in cleaned
        assert "PYTHONHOME" not in cleaned
        assert "PYTHONPATH" not in cleaned
        assert "TMPDIR" not in cleaned
        assert cleaned["PYTHONUNBUFFERED"] == "1"
        assert "pinokio" not in cleaned["PATH"].lower()
        assert "System32" in cleaned["PATH"]
        assert cleaned["TEMP"].endswith("Temp") and "pinokio" not in cleaned["TEMP"].lower()

    def test_plugin_vram_release_hook_calls_release_model_and_pairs_restore(self, tmp_path: Path) -> None:
        from plugin import WanGP3DStudioPlugin

        plug = WanGP3DStudioPlugin()
        called: list[str] = []
        plug.release_model = lambda: called.append("release_model")  # type: ignore[attr-defined]
        plug._acquire_host_gpu()
        plug._release_host_gpu()
        assert called == ["release_model"]

