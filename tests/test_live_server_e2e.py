"""Real local FastAPI + Gradio live server E2E test using real TCP/HTTP requests via httpx."""
from __future__ import annotations

from pathlib import Path
import shutil
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from plugin_app.controller import StudioController
from plugin_app.core_schemas import AssetCategory, PresetLoader
from plugin_app.frontend import create_standalone_app
from tests.conftest import OrchestratorHarness

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_SAMPLE_GLB = Path(
    "E:/blender_plugin/lowpoly_remesher/assets_ready/2026-12-05-23h08m49s_seed1234_human_peasant.glb"
)
_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.real_ui
def test_real_live_server_http_glb_sse_and_traversal_defense(
    orchestrator_harness: OrchestratorHarness,
) -> None:
    presets = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
    controller = StudioController(
        repo=orchestrator_harness.repo,
        env_cfg=orchestrator_harness.env_cfg,
        presets_cfg=presets,
        orchestrator=orchestrator_harness.orchestrator,
    )

    manifest = controller.create_job(name="Live Peasant", category=AssetCategory.UNIT)
    ws_dir = controller.repo.workspace_dir(manifest.asset_id)
    raw_glb_dst = ws_dir / "01_raw" / f"{manifest.slug}_raw.glb"
    if REAL_SAMPLE_GLB.is_file():
        shutil.copy2(REAL_SAMPLE_GLB, raw_glb_dst)
        print(f"\n[Live E2E] Using real GLB: {REAL_SAMPLE_GLB} ({raw_glb_dst.stat().st_size:,} bytes)")
    else:
        raw_glb_dst.write_bytes(b"glTF" + b"\x02\x00\x00\x00" + b"\x00" * 256)
        print(f"\n[Live E2E] Using fallback GLB ({raw_glb_dst.stat().st_size:,} bytes)")

    expected_glb_size = raw_glb_dst.stat().st_size
    png_dst = ws_dir / "04_godot_verify" / f"{manifest.slug}_lod_2m_shaded.png"
    png_dst.write_bytes(_PNG_BYTES)

    manifest.artifacts.raw_highpoly_glb = f"01_raw/{manifest.slug}_raw.glb"
    controller.repo.save_atomic(manifest)

    app = create_standalone_app(controller)
    port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    try:
        # Wait until live server is accepting TCP connections
        deadline = time.monotonic() + 15.0
        ready = False
        while time.monotonic() < deadline:
            try:
                r = httpx.get(f"{base_url}/studio/jobs", timeout=1.0)
                if r.status_code == 200:
                    ready = True
                    break
            except httpx.HTTPError:
                time.sleep(0.15)
        assert ready, f"Live Uvicorn server did not become ready on {base_url}"
        print(f"[Live E2E] Server ready at {base_url}")

        with httpx.Client(base_url=base_url, timeout=10.0) as client:
            # 1. Gradio root page
            root_resp = client.get("/")
            assert root_resp.status_code == 200
            assert len(root_resp.text) > 100
            print(f"[Live E2E] GET / -> HTTP {root_resp.status_code} ({len(root_resp.text):,} chars)")

            # 2. Static Three.js viewer files
            for fname in ("viewer.html", "viewer_state.js", "asset_viewer_bridge.js", "viewer.css"):
                s_resp = client.get(f"/studio/static/{fname}")
                assert s_resp.status_code == 200 and len(s_resp.content) > 0
                print(f"[Live E2E] GET /studio/static/{fname} -> HTTP 200 ({len(s_resp.content):,} bytes)")

            # 3. Real GLB binary streaming
            glb_resp = client.get(f"/studio/assets/{manifest.asset_id}/01_raw/{manifest.slug}_raw.glb")
            assert glb_resp.status_code == 200
            assert len(glb_resp.content) == expected_glb_size
            print(f"[Live E2E] GET real GLB -> HTTP 200 ({len(glb_resp.content):,} bytes matched)")

            # 4. Path traversal defenses (plain and URL-encoded)
            for evil_path in (
                f"/studio/assets/{manifest.asset_id}/../../configs/presets.yaml",
                f"/studio/assets/{manifest.asset_id}/%2e%2e%2f%2e%2e%2fconfigs/presets.yaml",
            ):
                evil_resp = client.get(evil_path)
                assert evil_resp.status_code in (400, 403, 404), f"Unexpected {evil_resp.status_code} for {evil_path}"
                assert "remesh_fallback_order" not in evil_resp.text
                print(f"[Live E2E] Traversal blocked {evil_path} -> HTTP {evil_resp.status_code}")

            # 5. Live SSE real-time push test
            def _push_later() -> None:
                time.sleep(0.2)
                controller.log_bus.publish_log(manifest.asset_id, "LIVE_SSE_PING_OK")

            pusher = threading.Thread(target=_push_later, daemon=True)
            pusher.start()

            received_chunks: list[str] = []
            with client.stream(
                "GET",
                f"/studio/jobs/{manifest.asset_id}/logs/stream?max_events=3",
            ) as sse_stream:
                assert sse_stream.status_code == 200
                assert "text/event-stream" in sse_stream.headers.get("content-type", "")
                for line in sse_stream.iter_lines():
                    received_chunks.append(line)
                    if "LIVE_SSE_PING_OK" in line:
                        break
            pusher.join(timeout=2.0)

            full_sse = "\n".join(received_chunks)
            assert "event: snapshot" in full_sse
            assert "LIVE_SSE_PING_OK" in full_sse
            print("[Live E2E] Live SSE stream received snapshot + LIVE_SSE_PING_OK")
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
