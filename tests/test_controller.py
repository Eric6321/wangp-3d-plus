"""Unit and FastAPI TestClient tests for StaticAssetSandbox, SseLogBus, and StudioController."""
from __future__ import annotations

from pathlib import Path
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from plugin_app.controller import (
    SseLogBus,
    StaticAssetSandbox,
    StudioController,
    create_studio_router,
)
from plugin_app.core_schemas import AssetCategory, PresetLoader
from plugin_app.frontend import STATIC_DIR
from tests.conftest import OrchestratorHarness

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_controller(harness: OrchestratorHarness) -> StudioController:
    presets = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
    return StudioController(
        repo=harness.repo,
        env_cfg=harness.env_cfg,
        presets_cfg=presets,
        orchestrator=harness.orchestrator,
    )


class TestStaticAssetSandbox:
    def test_valid_relative_path_and_negative_traversal_defenses(self, tmp_path: Path) -> None:
        ws_root = tmp_path / "workspaces"
        asset_id = "prop_box_20261220_1234"
        glb = ws_root / asset_id / "01_raw" / "box_raw.glb"
        glb.parent.mkdir(parents=True, exist_ok=True)
        glb.write_bytes(b"glTF-data")

        secret_py = ws_root / asset_id / "01_raw" / "secret.py"
        secret_py.write_text("print('nope')", encoding="utf-8")
        outside_yaml = tmp_path / "presets.yaml"
        outside_yaml.write_text("secret: true\n", encoding="utf-8")

        sandbox = StaticAssetSandbox(ws_root)
        assert sandbox.resolve_asset_file(asset_id, "01_raw/box_raw.glb") == glb.resolve()

        for bad_rel in (
            "../../presets.yaml",
            "../other_asset/01_raw/box_raw.glb",
            "/etc/passwd",
            "C:/Windows/win.ini",
            "01_raw/secret.py",
            "01_raw/bad\x00.glb",
        ):
            with pytest.raises(PermissionError):
                sandbox.resolve_asset_file(asset_id, bad_rel)

        with pytest.raises(PermissionError):
            sandbox.resolve_asset_file("../escape", "01_raw/box_raw.glb")

        with pytest.raises(FileNotFoundError):
            sandbox.resolve_asset_file(asset_id, "01_raw/missing.glb")


class TestSseLogBus:
    def test_multi_subscriber_broadcast_and_ring_history(self) -> None:
        bus = SseLogBus(max_history=3)
        q1, unsub1 = bus.subscribe("job_1")
        q2, unsub2 = bus.subscribe("job_1")

        bus.publish_log("job_1", "line 1")
        bus.publish_log("job_1", "line 2")
        bus.publish_status("job_1", "OPTIMIZED", "done")
        bus.publish_log("job_1", "line 3")

        assert len(bus.get_history("job_1")) == 3  # Ring buffer capped at 3
        assert q1.get_nowait().payload["line"] == "line 1"
        assert q2.get_nowait().payload["line"] == "line 1"

        frame = bus.format_sse("log", {"line": "hello"})
        assert frame.startswith("event: log\ndata: ")
        assert frame.endswith("\n\n")

        unsub1()
        unsub2()


class TestStudioControllerApiRouter:
    def test_full_sd_4_1_routes_and_security(
        self,
        orchestrator_harness: OrchestratorHarness,
        tmp_path: Path,
    ) -> None:
        controller = _make_controller(orchestrator_harness)
        app = FastAPI()
        app.include_router(create_studio_router(controller, STATIC_DIR))
        client = TestClient(app)

        # 1. Create job
        resp = client.post(
            "/studio/jobs",
            json={
                "name": "Test Knight",
                "category": AssetCategory.HERO.value,
                "stage3_config": {"enabled": True, "seed": 42},
            },
        )
        assert resp.status_code == 200
        job = resp.json()
        asset_id = job["asset_id"]
        assert job["status"] == "CREATED"

        # 2. List & Get
        assert any(item["asset_id"] == asset_id for item in client.get("/studio/jobs").json())
        assert client.get(f"/studio/jobs/{asset_id}").status_code == 200
        assert client.get("/studio/jobs/nonexistent_0000").status_code == 404

        # 3. Run async & wait completion
        run_resp = client.post(
            f"/studio/jobs/{asset_id}/run",
            json={"start_stage": "stage1_generate"},
        )
        assert run_resp.status_code == 200
        assert run_resp.json()["job_accepted"] is True

        deadline = time.monotonic() + 5.0
        while controller.is_job_running(asset_id) and time.monotonic() < deadline:
            time.sleep(0.05)

        detail = client.get(f"/studio/jobs/{asset_id}").json()
        assert detail["status"] == "VERIFIED"

        # 4. SSE snapshot + history stream
        sse_resp = client.get(f"/studio/jobs/{asset_id}/logs/stream?once=true")
        assert sse_resp.status_code == 200
        assert "text/event-stream" in sse_resp.headers["content-type"]
        assert "event: snapshot" in sse_resp.text

        # 5. Sandboxed static asset access & 403 traversal block
        raw_rel = detail["artifacts"]["raw_highpoly_glb"]
        asset_resp = client.get(f"/studio/assets/{asset_id}/{raw_rel}")
        assert asset_resp.status_code == 200
        assert asset_resp.content == b"glTF-raw"

        bad_ext_resp = client.get(f"/studio/assets/{asset_id}/01_raw/forbidden.py")
        assert bad_ext_resp.status_code == 403

        # 6. Manual edit open + sync
        open_resp = client.post(f"/studio/jobs/{asset_id}/manual-edit/open")
        assert open_resp.status_code == 200
        assert open_resp.json()["pid"] == 42420

        sync_resp = client.post(f"/studio/jobs/{asset_id}/manual-edit/sync")
        assert sync_resp.status_code == 200
        assert sync_resp.json()["status"] == "RIGGED"

        # 7. Re-run Stage 4B then Publish
        client.post(f"/studio/jobs/{asset_id}/run", json={"start_stage": "stage4b_godot_lod"})
        deadline = time.monotonic() + 5.0
        while controller.is_job_running(asset_id) and time.monotonic() < deadline:
            time.sleep(0.05)

        pub_resp = client.post(
            f"/studio/jobs/{asset_id}/publish",
            json={"target_project_dir": str(tmp_path / "pub_proj"), "relative_subdir": "assets/heroes"},
        )
        assert pub_resp.status_code == 200
        assert pub_resp.json()["status"] == "PUBLISHED"

        # 8. Cancel on idle job returns False safely
        cancel_resp = client.post(f"/studio/jobs/{asset_id}/cancel")
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["cancelled"] is False
