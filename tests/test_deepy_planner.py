"""Unit tests for DeepyPromptPlanner, two-stage T2I->I23D+Paint pipeline, and /studio/plan-prompt."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import threading
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import gradio as gr
import pytest

from plugin_app.adapters import (
    DEFAULT_CONCEPT_T2I_MODEL,
    DeepyPromptPlanner,
    build_t2i_task_settings,
    run_wan2gp_stage1_pipeline,
    select_generated_image,
)
from plugin_app.controller import StudioController, create_studio_router
from plugin_app.core_schemas import AssetCategory, PresetLoader, Stage1Config
from plugin_app.frontend import STATIC_DIR, build_studio_tab

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass
class _FakeJobResult:
    success: bool
    generated_files: list[str]
    cancelled: bool = False
    errors: list[str] | None = None


class _FakeWan2GPJob:
    def __init__(self, res: _FakeJobResult) -> None:
        self.done = True
        self._res = res
        self.cancelled_called = False

    def cancel(self) -> None:
        self.cancelled_called = True

    def result(self) -> _FakeJobResult:
        return self._res


class TestDeepyPromptPlanner:
    def test_strips_think_tags_and_markdown_fences_to_parse_plan(self) -> None:
        raw_llm = (
            "<think>Let's analyze the user prompt carefully...</think>\n"
            "```json\n"
            "{\n"
            '  "asset_name": "Civic EK9 Racer",\n'
            '  "category": "PROP",\n'
            '  "rig_enabled": false,\n'
            '  "optimized_3d_prompt": "Honda Civic EK9 Type R hatchback game car, white paint, clean topology",\n'
            '  "concept_image_prompt": "Honda Civic EK9 Type R, isolated single subject, pure white studio background, front three-quarter view, even diffuse lighting, no text",\n'
            '  "recommended_generator_model": "hunyuan3d_21_shape",\n'
            '  "rationale": "載具歸類為道具且不需骨架，採用 Hunyuan3D 2.1 + Paint。"\n'
            "}\n"
            "```"
        )
        planner = DeepyPromptPlanner(
            enhance_fn=lambda texts, inst, max_tok, seed: [raw_llm],
            available_fn=lambda: True,
        )
        plan = planner.plan("civic ek9 低模遊戲車", seed=123)
        assert plan.asset_name == "Civic EK9 Racer"
        assert plan.category == AssetCategory.PROP
        assert plan.rig_enabled is False
        assert plan.recommended_generator_model == "hunyuan3d_21_shape"
        assert "pure white studio background" in plan.concept_image_prompt

    def test_graceful_fallback_when_unavailable_or_garbage_output(self) -> None:
        offline = DeepyPromptPlanner(enhance_fn=None, available_fn=lambda: False)
        p1 = offline.plan("中世紀吸血鬼騎士", seed=7)
        assert p1.category == AssetCategory.HERO
        assert p1.rig_enabled is True
        assert "pure white studio background" in p1.concept_image_prompt
        assert "降級" in p1.rationale

        broken = DeepyPromptPlanner(
            enhance_fn=lambda *args: ["NOT VALID JSON AT ALL"],
            available_fn=lambda: True,
        )
        p2 = broken.plan("木箱道具", seed=7)
        assert p2.category == AssetCategory.PROP
        assert p2.rig_enabled is False
        assert "非合法 JSON" in p2.rationale


class TestTwoStageWan2GPStage1Pipeline:
    def test_full_chain_deepy_to_t2i_to_hunyuan3d_paint_and_concept_save(self, tmp_path: Path) -> None:
        t2i_out = tmp_path / "wan_out_concept.png"
        t2i_out.write_bytes(b"\x89PNG\r\n\x1a\nfake_png")
        glb_out = tmp_path / "wan_out_painted.glb"
        glb_out.write_bytes(b"glTF_fake_glb")

        submitted: list[dict[str, Any]] = []

        def fake_submit(settings: dict[str, Any]) -> _FakeWan2GPJob:
            submitted.append(settings)
            if settings["model_type"] == DEFAULT_CONCEPT_T2I_MODEL:
                return _FakeWan2GPJob(_FakeJobResult(True, [str(t2i_out)]))
            return _FakeWan2GPJob(_FakeJobResult(True, [str(tmp_path / "preview.png"), str(glb_out)]))

        planner = DeepyPromptPlanner(available_fn=lambda: False)
        cfg = Stage1Config(
            mode="wangp_generate",
            prompt="civic ek9 低模遊戲車",
            generator_model="hunyuan3d_21_shape",
            enable_pbr_paint=True,
            use_deepy_planner=True,
            auto_concept_t2i=True,
            seed=42,
        )
        dest_glb = tmp_path / "ws" / "01_raw" / "civic_ek9_raw.glb"
        logs: list[str] = []

        result_path = run_wan2gp_stage1_pipeline(
            config=cfg,
            dest_glb=dest_glb,
            cancel_event=threading.Event(),
            on_log=logs.append,
            submit_task_fn=fake_submit,
            planner=planner,
        )

        assert result_path == glb_out
        assert len(submitted) == 2
        # Step 1B: 8-step Z-Image Turbo 1024x1024
        assert submitted[0]["model_type"] == "z_image"
        assert submitted[0]["num_inference_steps"] == 8
        assert submitted[0]["resolution"] == "1024x1024"
        # Step 1C: Hunyuan3D 2.1 Shape + hunyuan3d_paint with saved concept image
        concept_saved = dest_glb.parent / "civic_ek9_concept.png"
        assert concept_saved.is_file()
        assert submitted[1]["model_type"] == "hunyuan3d_21_shape"
        assert submitted[1]["temporal_upsampling"] == "hunyuan3d_paint"
        assert submitted[1]["image_refs"] == [str(concept_saved)]
        assert cfg.concept_prompt != ""

    def test_manual_reference_image_skips_t2i_and_cancel_aborts_before_3d(self, tmp_path: Path) -> None:
        manual_ref = tmp_path / "manual.png"
        manual_ref.write_bytes(b"png")
        glb_out = tmp_path / "out.glb"
        glb_out.write_bytes(b"glb")

        calls_manual: list[dict[str, Any]] = []
        cfg_manual = Stage1Config(
            mode="wangp_generate",
            prompt="robot",
            reference_image_path=manual_ref,
            generator_model="hunyuan3d_21_shape",
            auto_concept_t2i=True,
        )
        res = run_wan2gp_stage1_pipeline(
            config=cfg_manual,
            dest_glb=tmp_path / "01_raw" / "bot_raw.glb",
            cancel_event=threading.Event(),
            on_log=None,
            submit_task_fn=lambda s: (calls_manual.append(s) or _FakeWan2GPJob(_FakeJobResult(True, [str(glb_out)]))),
            planner=DeepyPromptPlanner(available_fn=lambda: False),
        )
        assert res == glb_out
        assert len(calls_manual) == 1
        assert calls_manual[0]["model_type"] == "hunyuan3d_21_shape"

        # Cancel immediately after T2I -> 3D stage must NOT be submitted
        cancel_ev = threading.Event()
        calls_cancel: list[dict[str, Any]] = []

        def submit_and_cancel(settings: dict[str, Any]) -> _FakeWan2GPJob:
            calls_cancel.append(settings)
            cancel_ev.set()
            return _FakeWan2GPJob(_FakeJobResult(True, [str(manual_ref)]))

        cfg_cancel = Stage1Config(mode="wangp_generate", prompt="sword", generator_model="hunyuan3d_21_shape")
        with pytest.raises(RuntimeError, match="取消"):
            run_wan2gp_stage1_pipeline(
                config=cfg_cancel,
                dest_glb=tmp_path / "01_raw" / "sword_raw.glb",
                cancel_event=cancel_ev,
                on_log=None,
                submit_task_fn=submit_and_cancel,
                planner=DeepyPromptPlanner(available_fn=lambda: False),
            )
        assert len(calls_cancel) == 1  # Only T2I ran; 3D never submitted


class TestPlanPromptApiAndUi:
    def test_plan_prompt_endpoint_and_gradio_deepy_widgets(self, orchestrator_harness) -> None:
        presets = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
        ctrl = StudioController(
            repo=orchestrator_harness.repo,
            env_cfg=orchestrator_harness.env_cfg,
            presets_cfg=presets,
            orchestrator=orchestrator_harness.orchestrator,
            planner=DeepyPromptPlanner(available_fn=lambda: False),
        )
        app = FastAPI()
        app.include_router(create_studio_router(ctrl, STATIC_DIR))
        client = TestClient(app)

        resp = client.post("/studio/plan-prompt", json={"prompt": "中世紀吸血鬼騎士", "seed": 42})
        assert resp.status_code == 200
        body = resp.json()
        assert body["category"] == "hero"
        assert body["rig_enabled"] is True
        assert body["recommended_generator_model"] == "hunyuan3d_21_shape"

        with gr.Blocks():
            comps = build_studio_tab(ctrl, api_base_url="")
        for key in ("btn_deepy_plan", "s1_use_deepy", "s1_auto_concept_t2i", "s1_concept_prompt", "s1_concept_preview"):
            assert key in comps

        assert select_generated_image(["a.glb", "b.png"]) == Path("b.png")
        t2i = build_t2i_task_settings("", "test cube", seed=9)
        assert t2i["model_type"] == "z_image" and t2i["num_inference_steps"] == 8
