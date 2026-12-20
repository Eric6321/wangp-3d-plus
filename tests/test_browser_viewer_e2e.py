"""Real Chromium Playwright browser E2E tests for Gradio 6 tab and Three.js viewer."""
from __future__ import annotations

from pathlib import Path
import shutil
import socket
import threading
import time

from fastapi import FastAPI
import httpx
import pytest
from starlette.routing import Mount
import uvicorn

from plugin_app.controller import StudioController, create_studio_router
from plugin_app.core_schemas import AssetCategory, PresetLoader
from plugin_app.frontend import STATIC_DIR, create_standalone_app
from tests.conftest import OrchestratorHarness

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_SAMPLE_GLB = Path(
    "E:/blender_plugin/lowpoly_remesher/assets_ready/2026-12-05-23h08m49s_seed1234_human_peasant.glb"
)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.real_browser
def test_real_chromium_gradio_and_threejs_viewer_e2e(
    orchestrator_harness: OrchestratorHarness,
) -> None:
    from playwright.sync_api import sync_playwright

    presets = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
    controller = StudioController(
        repo=orchestrator_harness.repo,
        env_cfg=orchestrator_harness.env_cfg,
        presets_cfg=presets,
        orchestrator=orchestrator_harness.orchestrator,
    )

    manifest = controller.create_job(name="Browser Peasant", category=AssetCategory.UNIT)
    ws_dir = controller.repo.workspace_dir(manifest.asset_id)
    raw_glb_dst = ws_dir / "01_raw" / f"{manifest.slug}_raw.glb"
    if REAL_SAMPLE_GLB.is_file():
        shutil.copy2(REAL_SAMPLE_GLB, raw_glb_dst)
    else:
        raw_glb_dst.write_bytes(b"glTF" + b"\x02\x00\x00\x00" + b"\x00" * 256)

    manifest.artifacts.raw_highpoly_glb = f"01_raw/{manifest.slug}_raw.glb"
    controller.repo.save_atomic(manifest)

    app = create_standalone_app(controller)
    # Mount /studio_3d BEFORE Gradio's catch-all "/" mount (mirrors Wan2GP register_web_app order)
    sub_app = FastAPI(title="WanGP 3D SubApp")
    sub_app.include_router(create_studio_router(controller, STATIC_DIR))
    app.router.routes.insert(0, Mount("/studio_3d", app=sub_app))

    port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 15.0
        ready = False
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{base_url}/studio/jobs", timeout=1.0).status_code == 200:
                    ready = True
                    break
            except httpx.HTTPError:
                time.sleep(0.15)
        assert ready, f"Live server failed to start on {base_url}"

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            page = context.new_page()

            gradio_page_errors: list[str] = []
            gradio_console_errors: list[str] = []
            page.on("pageerror", lambda err: gradio_page_errors.append(str(err)))
            page.on(
                "console",
                lambda msg: gradio_console_errors.append(msg.text)
                if msg.type == "error"
                else None,
            )

            # Test A: Real Gradio 6 root page rendering (active gr.Timer prevents networkidle)
            page.goto(f"{base_url}/", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("text=WanGP 3D Asset Studio", timeout=15000)
            page.wait_for_selector("iframe[title='WanGP 3D Asset Viewer']", timeout=15000)
            iframe_count = page.locator("iframe[title='WanGP 3D Asset Viewer']").count()
            body_text = page.locator("body").inner_text()
            print(f"\n[Browser Test A] Gradio 6 loaded | iframe_count={iframe_count}")
            print(f"[Browser Test A] pageerrors={gradio_page_errors}")
            print(f"[Browser Test A] console_errors={gradio_console_errors}")

            assert gradio_page_errors == [], f"Gradio pageerrors: {gradio_page_errors}"
            assert "WanGP 3D Asset Studio" in body_text
            assert "Stage 1" in body_text
            assert iframe_count >= 1

            # Test B: Direct Three.js viewer.html + dual-file ES Modules
            viewer_page = context.new_page()
            viewer_page_errors: list[str] = []
            viewer_console_errors: list[str] = []
            viewer_page.on("pageerror", lambda err: viewer_page_errors.append(str(err)))
            viewer_page.on(
                "console",
                lambda msg: viewer_console_errors.append(msg.text)
                if msg.type == "error"
                else None,
            )

            viewer_url = (
                f"{base_url}/studio/static/viewer.html"
                f"?asset_id={manifest.asset_id}&version=raw"
            )
            viewer_page.goto(viewer_url, wait_until="domcontentloaded", timeout=30000)
            # Wait for Three.js CDN + GLB load or offline fallback banner
            viewer_page.wait_for_timeout(4500)

            hud_verts = viewer_page.locator("#hud-verts").inner_text().strip()
            hud_tris = viewer_page.locator("#hud-tris").inner_text().strip()
            hud_bones = viewer_page.locator("#hud-bones").inner_text().strip()
            hud_bbox = viewer_page.locator("#hud-bbox").inner_text().strip()
            banner_text = viewer_page.locator("#status-banner").inner_text().strip()
            canvas_count = viewer_page.locator("#canvas-host canvas").count()

            # Click render mode buttons and version button to verify zero JS runtime errors
            viewer_page.locator("button[data-mode='wireframe']").click()
            viewer_page.locator("button[data-mode='albedo']").click()
            viewer_page.locator("button[data-mode='pbr']").click()
            viewer_page.locator("button[data-version='raw']").click()
            viewer_page.wait_for_timeout(300)

            print(
                f"[Browser Test B] viewer.html | canvas={canvas_count} | "
                f"HUD verts={hud_verts}, tris={hud_tris}, bones={hud_bones}, bbox={hud_bbox}"
            )
            print(f"[Browser Test B] banner={banner_text!r}")
            print(f"[Browser Test B] pageerrors={viewer_page_errors}")
            print(f"[Browser Test B] console_errors={viewer_console_errors}")

            assert viewer_page_errors == [], f"Viewer JS pageerrors: {viewer_page_errors}"
            assert not any("SyntaxError" in e for e in viewer_console_errors), (
                f"JS SyntaxError detected: {viewer_console_errors}"
            )
            # Either real WebGL + GLB loaded (tris > 0) OR friendly offline banner shown (never blank crash)
            loaded_ok = int(hud_tris or "0") > 0 and canvas_count >= 1
            offline_banner_ok = bool(banner_text)
            assert loaded_ok or offline_banner_ok, "Viewer neither loaded GLB nor showed status banner"

            # Test C: Subpath mounted viewer (/studio_3d/studio/static/viewer.html)
            sub_page = context.new_page()
            sub_page_errors: list[str] = []
            sub_console_errors: list[str] = []
            sub_page.on("pageerror", lambda err: sub_page_errors.append(str(err)))
            sub_page.on(
                "console",
                lambda msg: sub_console_errors.append(msg.text)
                if msg.type == "error"
                else None,
            )

            sub_url = (
                f"{base_url}/studio_3d/studio/static/viewer.html"
                f"?asset_id={manifest.asset_id}&version=raw"
            )
            sub_page.goto(sub_url, wait_until="domcontentloaded", timeout=30000)
            sub_page.wait_for_timeout(4500)

            sub_tris = sub_page.locator("#hud-tris").inner_text().strip()
            sub_verts = sub_page.locator("#hud-verts").inner_text().strip()
            sub_canvas = sub_page.locator("#canvas-host canvas").count()
            print(
                f"[Browser Test C] /studio_3d subpath | canvas={sub_canvas} | "
                f"HUD verts={sub_verts}, tris={sub_tris}"
            )
            print(f"[Browser Test C] pageerrors={sub_page_errors}")
            print(f"[Browser Test C] console_errors={sub_console_errors}")

            assert sub_page_errors == [], f"Subpath viewer pageerrors: {sub_page_errors}"
            assert not any("SyntaxError" in e for e in sub_console_errors)
            assert sub_canvas >= 1 and int(sub_tris or "0") == int(hud_tris or "0")

            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
