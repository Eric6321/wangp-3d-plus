"""Tests for plugin_info.json, WanGP3DStudioPlugin shell, and Gradio tab construction."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
import gradio as gr

import plugin
from plugin_app.controller import StudioController
from plugin_app.core_schemas import PresetLoader
from plugin_app.frontend import build_studio_tab
from tests.conftest import OrchestratorHarness

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestPluginAndGradioTab:
    def test_plugin_info_json_contract(self) -> None:
        info_path = REPO_ROOT / "plugin_info.json"
        assert info_path.is_file()
        data = json.loads(info_path.read_text(encoding="utf-8"))
        assert data["name"] == "WanGP 3D Asset Studio"
        assert data["id"] == "wangp-3d-plus"
        assert data["author"]
        assert data["entry_point"] == "plugin.py"
        assert data["plugin_class"] == "WanGP3DStudioPlugin"
        assert data["requires_gradio"] is True
        assert "tagline" in data["info_card"]

    def test_plugin_shell_standalone_instantiation_web_app_and_vram_hooks(self) -> None:
        plug = plugin.WanGP3DStudioPlugin()

        # Paired hooks degrade gracefully in standalone mode
        plug.vram_release_hook()
        plug.vram_restore_hook()

        plug.setup_ui()
        assert "state" in plug._component_requests
        assert len(plug.registered_tabs) == 1
        assert plug.registered_tabs[0]["tab_id"] == "wangp_3d_studio"
        assert plug.registered_tabs[0]["label"] == "3D Asset Studio"

        assert len(plug.registered_web_apps) == 1
        mount_path, factory = plug.registered_web_apps[0]
        assert mount_path == "/studio_3d"

        sub_app = factory()
        client = TestClient(sub_app)
        assert client.get("/studio/static/viewer.html").status_code == 200
        assert client.get("/studio/jobs").status_code == 200

    def test_build_studio_tab_constructs_gradio_blocks_and_subpath_iframe(
        self,
        orchestrator_harness: OrchestratorHarness,
    ) -> None:
        presets = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
        controller = StudioController(
            repo=orchestrator_harness.repo,
            env_cfg=orchestrator_harness.env_cfg,
            presets_cfg=presets,
            orchestrator=orchestrator_harness.orchestrator,
        )
        with gr.Blocks() as demo:
            components = build_studio_tab(controller, api_base_url="/studio_3d")

        assert demo is not None
        assert "viewer_html" in components
        assert "/studio_3d/studio/static/viewer.html" in components["viewer_html"].value
        assert "lod_gallery" in components
        assert "lod_table" in components
        assert "log_console" in components
        assert "btn_create_run" in components
