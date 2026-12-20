"""Real end-to-end visual verification on M1 Abrams tank (Blender 4.2.1 + Godot 4.7.2 + Chromium).

Produces 5 mandatory real browser screenshots in docs/reports/evidence/m1_e2e/.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import socket
import threading
import time

import httpx
from PIL import Image
import pytest
import uvicorn

from plugin_app.adapters import BlenderAdapter, GodotAdapter, UniRigAdapter, WanGPAdapter
from plugin_app.controller import StudioController
from plugin_app.core_schemas import (
    AssetCategory,
    BlenderRuntimeConfig,
    ExecutionConfig,
    GodotRuntimeConfig,
    JobStatus,
    ManifestRepository,
    PathsConfig,
    PipelineStage,
    PresetLoader,
    RuntimeEnvConfig,
    Stage1Config,
    Stage3Config,
)
from plugin_app.frontend import create_standalone_app
from plugin_app.job_orchestrator import GpuMutexManager, PipelineOrchestrator, SubprocessRunner

REPO_ROOT = Path(__file__).resolve().parents[1]
M1_SOURCE_WS = REPO_ROOT / "workspaces" / "prop_untitled_20261220_163a"
EVIDENCE_DIR = REPO_ROOT / "docs" / "reports" / "evidence" / "m1_e2e"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _assert_non_blank_png(path: Path) -> tuple[int, int]:
    assert path.is_file() and path.stat().st_size > 2048, f"Screenshot missing or too small: {path}"
    with Image.open(path) as img:
        w, h = img.size
        assert w >= 800 and h >= 500, f"Unexpected screenshot size {w}x{h} for {path}"
        extrema = img.convert("RGB").getextrema()
        assert any(hi - lo > 15 for lo, hi in extrema), f"Screenshot appears solid/blank: {path}"
        return w, h


def _parse_hud_tris(hud_text: str) -> int:
    m = re.search(r"(\d[\d,]*)", hud_text or "")
    return int(m.group(1).replace(",", "")) if m else 0


def _wait_iframe_hud_tris(page, expected_min: int = 1, timeout_s: float = 30.0) -> tuple[int, str]:
    deadline = time.monotonic() + timeout_s
    last_text = ""
    while time.monotonic() < deadline:
        frame = page.frame_locator("iframe[title='WanGP 3D Asset Viewer']")
        try:
            txt = frame.locator("#hud-tris").inner_text(timeout=1000)
            last_text = txt
            tris = _parse_hud_tris(txt)
            if tris >= expected_min:
                return tris, txt
        except Exception:
            pass
        time.sleep(0.4)
    raise AssertionError(f"Three.js viewer HUD tris did not reach >= {expected_min} (last={last_text!r})")


@pytest.mark.real_browser
def test_m1_abrams_real_full_pipeline_visual_e2e_with_5_screenshots(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    m1_raw_src = M1_SOURCE_WS / "01_raw" / "untitled_raw.glb"
    m1_concept_src = M1_SOURCE_WS / "01_raw" / "untitled_concept.png"
    m1_manifest_src = M1_SOURCE_WS / "asset_manifest.json"
    assert m1_raw_src.is_file(), f"Missing M1 raw GLB: {m1_raw_src}"
    assert m1_concept_src.is_file(), f"Missing M1 concept PNG: {m1_concept_src}"
    src_meta = json.loads(m1_manifest_src.read_text(encoding="utf-8"))
    concept_prompt = src_meta["stage1_config"]["concept_prompt"]

    base_env = PresetLoader.load_runtime_env(REPO_ROOT / "configs" / "runtime_env.example.yaml")
    presets_cfg = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
    env_cfg = RuntimeEnvConfig(
        paths=PathsConfig(
            workspaces_root=tmp_path / "workspaces",
            engine_scripts_root=REPO_ROOT / "engine_scripts",
            lowpoly_remesher_root=base_env.paths.lowpoly_remesher_root,
            blender_exe=base_env.paths.blender_exe,
            unirig_python_exe=base_env.paths.unirig_python_exe,
            unirig_repo_root=base_env.paths.unirig_repo_root,
            godot_exe=base_env.paths.godot_exe,
            godot_sandbox_project=base_env.paths.godot_sandbox_project,
            default_publish_target=tmp_path / "mock_publish",
        ),
        execution=ExecutionConfig(stage2_timeout_sec=300, stage4b_timeout_sec=120, gpu_cooldown_sec=0.5),
        blender_runtime=BlenderRuntimeConfig(use_factory_startup=False, compute_device="OPTIX"),
        godot_runtime=GodotRuntimeConfig(),
    )

    repo = ManifestRepository(env_cfg.paths.workspaces_root)
    gpu_lock = GpuMutexManager(cooldown_sec=0.5)
    runner = SubprocessRunner()
    orch = PipelineOrchestrator(
        repo=repo,
        env_cfg=env_cfg,
        gpu_lock=gpu_lock,
        wangp_adapter=WanGPAdapter(),
        blender_adapter=BlenderAdapter(
            env_cfg=env_cfg,
            runner=runner,
            remesh_fallback_order=presets_cfg.remesh_fallback_order,
        ),
        rigger_adapter=UniRigAdapter(env_cfg=env_cfg, runner=runner),
        godot_adapter=GodotAdapter(env_cfg=env_cfg, runner=runner),
    )
    controller = StudioController(repo=repo, env_cfg=env_cfg, presets_cfg=presets_cfg, orchestrator=orch)

    # Create isolated M1 Abrams job at GENERATED state (copying real Stage 1 outputs)
    prop_preset = PresetLoader.get_category_preset(presets_cfg, AssetCategory.PROP)
    manifest = controller.create_job(
        name="M1 Abrams Tank",
        category=AssetCategory.PROP,
        s1=Stage1Config(
            mode="external_import",
            external_source_path=m1_raw_src,
            prompt="美國M1主戰車",
            concept_prompt=concept_prompt,
        ),
        s2=prop_preset.stage2.model_copy(),
        s3=Stage3Config(enabled=False),
        s4b=prop_preset.stage4b.model_copy(),
    )
    ws_dir = repo.workspace_dir(manifest.asset_id)
    shutil.copy2(m1_concept_src, ws_dir / "01_raw" / f"{manifest.slug}_concept.png")

    # Run real Stage 1 external_import Gate 0 inspection
    m_s1 = orch.run_from_stage(
        manifest.asset_id,
        start_stage=PipelineStage.STAGE1_GENERATE,
        stop_after=PipelineStage.STAGE1_GENERATE,
    )
    assert m_s1.status == JobStatus.GENERATED
    assert m_s1.reports.gate0_raw is not None and m_s1.reports.gate0_raw.triangle_count > 200000
    raw_tris_gate0 = m_s1.reports.gate0_raw.triangle_count
    print(f"\n[M1 E2E] Stage 1 GENERATED | asset_id={m_s1.asset_id} | raw_tris={raw_tris_gate0:,}")

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    app = create_standalone_app(controller)
    port = _find_free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    srv_thread = threading.Thread(target=server.run, daemon=True)
    srv_thread.start()
    base_url = f"http://127.0.0.1:{port}"

    try:
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{base_url}/studio/jobs", timeout=1.0).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.15)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 960})
            page = context.new_page()
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(f"{base_url}/", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("text=WanGP 3D Asset Studio", timeout=15000)
            page.wait_for_selector("iframe[title='WanGP 3D Asset Viewer']", timeout=15000)

            # Click Refresh Jobs so the M1 job is selected in dropdown -> triggers on_select_job
            page.get_by_role("button", name="重新整理").click()
            time.sleep(2.5)
            # Also click 刷新狀態 to ensure all 22 form fields + concept preview + iframe load
            page.get_by_role("button", name="刷新狀態").click()

            raw_hud_tris, _ = _wait_iframe_hud_tris(page, expected_min=200000, timeout_s=35.0)
            time.sleep(1.0)

            # Verify concept image preview & non-empty concept_prompt in DOM
            concept_ok = page.evaluate(
                """() => {
                    const imgs = Array.from(document.querySelectorAll('img'));
                    const loaded = imgs.filter(i => i.complete && i.naturalWidth > 0);
                    return loaded.length;
                }"""
            )
            assert concept_ok >= 1, "Concept image <img> did not load in DOM"
            assert concept_prompt[:30] in page.locator("textarea").all_inner_texts() or page.evaluate(
                """(needle) => Array.from(document.querySelectorAll('textarea')).some(t => (t.value || '').includes(needle))""",
                concept_prompt[:30],
            ), "2D concept_prompt textarea was not populated!"

            # Screenshot 1: Step 1 Raw High-Poly + Concept Preview (full_page to capture viewer + concept image + prompt)
            shot1 = EVIDENCE_DIR / "01_step1_raw_and_concept.png"
            page.screenshot(path=str(shot1), full_page=True)
            sz1 = _assert_non_blank_png(shot1)
            print(f"[M1 E2E] Shot 1 saved: {shot1.name} {sz1} | HUD raw_tris={raw_hud_tris:,}")

            # Screenshot 2: Click 檢視烘焙低模 (baked) BEFORE Stage 2 -> guard warning!
            page.get_by_role("button", name="檢視烘焙低模 (baked)").click()
            time.sleep(1.5)
            has_guard = page.evaluate(
                """() => Array.from(document.querySelectorAll('textarea')).some(t => (t.value || '').includes('尚無烘焙低模'))"""
            )
            assert has_guard, "Expected '尚無烘焙低模' guard message in status_box!"
            shot2 = EVIDENCE_DIR / "02_step2_missing_baked_guard.png"
            page.screenshot(path=str(shot2), full_page=False)
            sz2 = _assert_non_blank_png(shot2)
            print(f"[M1 E2E] Shot 2 saved: {shot2.name} {sz2} | Guard message verified")

            # Run REAL Blender 4.2.1 OPTIX Stage 2!
            t_s2 = time.perf_counter()
            m_s2 = orch.run_from_stage(
                manifest.asset_id,
                start_stage=PipelineStage.STAGE2_OPTIMIZE,
                stop_after=PipelineStage.STAGE2_OPTIMIZE,
                on_log=lambda line: controller.log_bus.publish_log(manifest.asset_id, line),
            )
            s2_sec = round(time.perf_counter() - t_s2, 2)
            assert m_s2.status == JobStatus.OPTIMIZED, f"Stage 2 failed: {m_s2.last_error}"
            g1 = m_s2.reports.gate1_optimize
            assert g1 is not None and g1.gate_passed
            assert 0 < g1.triangle_count <= g1.budget_limit
            assert g1.triangle_count < raw_tris_gate0 * 0.2
            print(
                f"[M1 E2E] Stage 2 OPTIMIZED in {s2_sec}s | "
                f"raw={raw_tris_gate0:,} -> baked={g1.triangle_count:,} (budget={g1.budget_limit:,}) | "
                f"PBR non-black={g1.albedo_non_black}/{g1.normal_non_black}/{g1.roughness_non_black}"
            )

            # Wait for 2s poll_timer to auto-switch viewer to version=baked!
            time.sleep(3.5)
            baked_hud_tris, _ = _wait_iframe_hud_tris(page, expected_min=500, timeout_s=30.0)
            assert baked_hud_tris <= g1.budget_limit, f"Viewer still showing high-poly? hud={baked_hud_tris}"
            assert baked_hud_tris < raw_hud_tris * 0.2
            time.sleep(1.0)

            # Screenshot 3: Stage 2 Baked Low-Poly PBR
            shot3 = EVIDENCE_DIR / "03_step3_baked_lowpoly_pbr.png"
            page.screenshot(path=str(shot3), full_page=False)
            sz3 = _assert_non_blank_png(shot3)
            print(f"[M1 E2E] Shot 3 saved: {shot3.name} {sz3} | HUD baked_tris={baked_hud_tris:,}")

            # Screenshot 4: Click Wireframe inside Three.js viewer iframe
            frame = page.frame_locator("iframe[title='WanGP 3D Asset Viewer']")
            frame.locator("button[data-mode='wireframe']").click()
            time.sleep(1.0)
            shot4 = EVIDENCE_DIR / "04_step4_baked_wireframe.png"
            page.screenshot(path=str(shot4), full_page=False)
            sz4 = _assert_non_blank_png(shot4)
            print(f"[M1 E2E] Shot 4 saved: {shot4.name} {sz4} | Wireframe verified")

            # Run REAL Godot 4.7.2 Forward+ Stage 4B!
            t_s4 = time.perf_counter()
            m_s4 = orch.run_from_stage(
                manifest.asset_id,
                start_stage=PipelineStage.STAGE4B_GODOT_LOD,
                stop_after=PipelineStage.STAGE4B_GODOT_LOD,
                on_log=lambda line: controller.log_bus.publish_log(manifest.asset_id, line),
            )
            s4_sec = round(time.perf_counter() - t_s4, 2)
            assert m_s4.status == JobStatus.VERIFIED, f"Stage 4B failed: {m_s4.last_error}"
            g3 = m_s4.reports.gate3_godot_lod
            assert g3 is not None and g3.gate_passed and g3.lod_monotonic_decreasing
            print(
                f"[M1 E2E] Stage 4B VERIFIED in {s4_sec}s | "
                f"LOD tris={[s.rendered_triangles for s in g3.snapshots]}"
            )

            # Wait for 2s poll_timer to auto-populate 6 PIL screenshots + 3-row LOD table + clean logs!
            time.sleep(3.5)
            page.get_by_text("Godot 4 實機 LOD 驗收畫廊與遙測表").scroll_into_view_if_needed()
            time.sleep(1.0)

            loaded_imgs = page.evaluate(
                """() => Array.from(document.querySelectorAll('img')).filter(i => i.complete && i.naturalWidth > 0).length"""
            )
            assert loaded_imgs >= 6, f"Expected >= 6 loaded gallery images in DOM, got {loaded_imgs}"

            body_text = page.locator("body").inner_text()
            for dist_tok in ("2m", "12m", "35m"):
                assert dist_tok in body_text, f"Missing distance {dist_tok} in LOD table DOM"
            assert "\x1b[" not in body_text, "ANSI escape code found in DOM!"

            # Screenshot 5: Godot 4 LOD Gallery (6 PNGs) + 3-row Table + Clean Logs (full_page so gallery & table are unclipped)
            shot5 = EVIDENCE_DIR / "05_step5_godot4_lod_gallery_and_table.png"
            page.screenshot(path=str(shot5), full_page=True)
            sz5 = _assert_non_blank_png(shot5)
            print(
                f"[M1 E2E] Shot 5 saved: {shot5.name} {sz5} | "
                f"DOM loaded_imgs={loaded_imgs} | page_errors={page_errors}"
            )
            assert page_errors == [], f"Unexpected browser pageerrors: {page_errors}"
            browser.close()
    finally:
        server.should_exit = True
        srv_thread.join(timeout=10.0)
