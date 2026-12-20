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


class TestUiAutoRefreshAndAnsiStrip:
    def test_strip_ansi_codes_removes_godot_terminal_colors(self) -> None:
        from plugin_app.frontend.tab_state_sync import strip_ansi_codes

        raw = "\x1b[92m[ DONE ]\x1b[39m reimport\n\x1b[33mWARN\x1b[0m ok"
        assert strip_ansi_codes(raw) == "[ DONE ] reimport\nWARN ok"

    def test_poll_timer_updates_pil_gallery_table_concept_once_then_skips(
        self, orchestrator_harness, tmp_path: Path
    ) -> None:
        import gradio as gr
        from PIL import Image
        from plugin_app.core_schemas import GodotLodReport, LodSnapshotMetric
        from plugin_app.frontend import build_studio_tab

        presets = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
        ctrl = StudioController(
            repo=orchestrator_harness.repo,
            env_cfg=orchestrator_harness.env_cfg,
            presets_cfg=presets,
            orchestrator=orchestrator_harness.orchestrator,
        )
        m = ctrl.create_job(
            name="AutoRefreshCar",
            category=AssetCategory.PROP,
            s1=Stage1Config(mode="wangp_generate", prompt="civic ek9"),
        )
        ws = orchestrator_harness.repo.workspace_dir(m.asset_id)

        # Write real valid PNG files for concept image and 6 Godot LOD screenshots
        concept_path = ws / "01_raw" / f"{m.slug}_concept.png"
        Image.new("RGB", (64, 64), (240, 240, 240)).save(concept_path)

        snaps: list[LodSnapshotMetric] = []
        for dist, tris, ratio in ((2.0, 5010, 0.0), (12.0, 2504, 0.5), (35.0, 1252, 0.75)):
            s_rel = f"04_godot_verify/{m.slug}_lod_{int(dist)}m_shaded.png"
            w_rel = f"04_godot_verify/{m.slug}_lod_{int(dist)}m_wire.png"
            Image.new("RGB", (64, 64), (100, 150, 200)).save(ws / s_rel)
            Image.new("RGB", (64, 64), (50, 200, 50)).save(ws / w_rel)
            snaps.append(
                LodSnapshotMetric(
                    distance_m=dist,
                    shaded_png_rel=s_rel,
                    wireframe_png_rel=w_rel,
                    rendered_triangles=tris,
                    reduction_ratio=ratio,
                )
            )

        m.status = JobStatus.VERIFIED
        m.last_valid_status = JobStatus.VERIFIED
        m.stage1_config.concept_prompt = "isolated white background civic ek9"
        m.artifacts.concept_image_png = f"01_raw/{m.slug}_concept.png"
        m.artifacts.lowpoly_baked_glb = f"02_baked/{m.slug}_baked.glb"
        m.reports.gate3_godot_lod = GodotLodReport(
            godot_version="4.7.2",
            import_errors_count=0,
            memory_leaks_count=0,
            lod_threshold=1.0,
            base_triangles=5010,
            bound_materials=["Mat_Baked"],
            snapshots=snaps,
            lod_monotonic_decreasing=True,
            gate_passed=True,
        )
        orchestrator_harness.repo.save_atomic(m)
        ctrl.log_bus.publish_log(m.asset_id, "\x1b[92m[ DONE ]\x1b[39m reimport")

        with gr.Blocks():
            comps = build_studio_tab(ctrl, api_base_url="/studio_3d")
        poll_fn = comps["on_poll_status"]
        switch_fn = comps["on_switch_viewer_version"]

        # First tick with empty signature -> updates all visual artifacts + concept_prompt
        status_txt, log_txt, concept_img, concept_prompt_txt, gallery, table, viewer_html, new_sig = poll_fn(
            m.asset_id, ""
        )
        assert "VERIFIED" in status_txt
        assert "\x1b[" not in log_txt and "[ DONE ] reimport" in log_txt
        assert isinstance(concept_img, Image.Image) and concept_img.size == (64, 64)
        assert concept_prompt_txt == "isolated white background civic ek9"
        assert len(gallery) == 6
        assert all(isinstance(im, Image.Image) and isinstance(cap, str) for im, cap in gallery)
        assert table == [
            ["2m", "5010", "0.0%", "PASS"],
            ["12m", "2504", "50.0%", "PASS"],
            ["35m", "1252", "75.0%", "PASS"],
        ]
        assert "version=baked" in viewer_html and new_sig != ""

        # Second tick with same signature -> status_box & visual widgets return gr.skip() (preserves user alerts & no flicker!)
        skip_sentinel = getattr(gr, "skip", gr.update)()
        s2, l2, c2, cp2, g2, t2, v2, sig2 = poll_fn(m.asset_id, new_sig)
        assert s2 == skip_sentinel and "[ DONE ] reimport" in l2
        assert c2 == skip_sentinel
        assert cp2 == skip_sentinel
        assert g2 == skip_sentinel
        assert t2 == skip_sentinel
        assert v2 == skip_sentinel
        assert sig2 == new_sig

        # Guard when rigged_final_glb does not exist -> explicit Chinese message, never silent lie
        iframe_guard, guard_msg = switch_fn(m.asset_id, "rigged")
        assert "尚無最終綁定模型" in guard_msg
        assert "version=baked" in iframe_guard


