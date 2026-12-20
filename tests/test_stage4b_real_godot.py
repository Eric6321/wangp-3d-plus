"""Real Godot 4.7.2 two-pass LOD verification & publish E2E tests (no mocking of Godot)."""
from __future__ import annotations

import json
from pathlib import Path
import threading

import pytest

from plugin_app.adapters import GodotAdapter
from plugin_app.core_schemas import (
    AssetCategory,
    AssetManifest,
    BlenderRuntimeConfig,
    ExecutionConfig,
    GodotRuntimeConfig,
    PathsConfig,
    PresetLoader,
    RuntimeEnvConfig,
    Stage4BConfig,
)
from plugin_app.job_orchestrator import SubprocessRunner

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSETS_READY_DIR = Path("E:/blender_plugin/lowpoly_remesher/assets_ready")
ASSETS_RAW_DIR = Path("E:/blender_plugin/lowpoly_remesher/assets_raw")
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _pick_real_glb() -> Path:
    preferred = ASSETS_READY_DIR / "2026-12-05-23h08m49s_seed1234_human_peasant.glb"
    if preferred.is_file():
        return preferred
    if ASSETS_READY_DIR.is_dir():
        ready = sorted(ASSETS_READY_DIR.glob("*.glb"))
        if ready:
            return ready[0]
    fallback = ASSETS_RAW_DIR / "2026-12-05-23h08m49s_seed1234_human_peasant.glb"
    assert fallback.is_file(), f"No real GLB found in {ASSETS_READY_DIR} or {ASSETS_RAW_DIR}"
    return fallback


def _build_real_godot_env(tmp_path: Path) -> RuntimeEnvConfig:
    base_cfg = PresetLoader.load_runtime_env(REPO_ROOT / "configs" / "runtime_env.example.yaml")
    return RuntimeEnvConfig(
        paths=PathsConfig(
            workspaces_root=tmp_path / "workspaces",
            engine_scripts_root=REPO_ROOT / "engine_scripts",
            lowpoly_remesher_root=base_cfg.paths.lowpoly_remesher_root,
            blender_exe=base_cfg.paths.blender_exe,
            unirig_python_exe=base_cfg.paths.unirig_python_exe,
            unirig_repo_root=base_cfg.paths.unirig_repo_root,
            godot_exe=base_cfg.paths.godot_exe,
            godot_sandbox_project=REPO_ROOT / "engine_scripts" / "godot_sandbox",
            default_publish_target=tmp_path / "mock_godot_project",
        ),
        execution=ExecutionConfig(stage4b_timeout_sec=120),
        blender_runtime=BlenderRuntimeConfig(),
        godot_runtime=GodotRuntimeConfig(
            offscreen_position=(-32000, -32000),
            default_resolution=(1024, 1024),
        ),
    )


@pytest.mark.real_godot
def test_real_godot_two_pass_lod_publish_and_corrupt_negative(tmp_path: Path) -> None:
    env_cfg = _build_real_godot_env(tmp_path)
    assert env_cfg.paths.godot_exe.is_file(), f"Missing Godot console exe: {env_cfg.paths.godot_exe}"

    real_glb = _pick_real_glb()
    print(f"\n[Godot E2E] Selected real GLB: {real_glb} ({real_glb.stat().st_size:,} bytes)")

    adapter = GodotAdapter(env_cfg=env_cfg, runner=SubprocessRunner())
    ws_dir = tmp_path / "workspaces" / "unit_peasant_20261220_0001"
    out_dir = ws_dir / "04_godot_verify"

    cfg = Stage4BConfig(
        distances_m=[2.0, 15.0, 40.0],
        mesh_lod_threshold=1.0,
        resolution=(1024, 1024),
        disable_lod_for_export=False,
        clean_import_cache=True,
        import_template="static_prop.import.tmpl",
    )

    # 1. Positive real Godot 4.7.2 Pass 1 + Pass 2
    res = adapter.verify_and_capture_lod(
        delivery_glb=real_glb,
        output_dir=out_dir,
        slug="peasant",
        config=cfg,
        cancel_event=threading.Event(),
    )

    import_log = ws_dir / "logs" / "stage4b_godot_import.log"
    lod_log = ws_dir / "logs" / "stage4b_godot_lod.log"
    if not res.success:
        if import_log.is_file():
            print("\n[Godot E2E] Pass 1 log:\n" + import_log.read_text(encoding="utf-8", errors="replace"))
        if lod_log.is_file():
            print("\n[Godot E2E] Pass 2 log:\n" + lod_log.read_text(encoding="utf-8", errors="replace"))

    assert res.success is True, f"Real Godot E2E failed: {res}"
    assert res.data is not None
    report = res.data
    assert report.gate_passed is True
    assert report.import_errors_count == 0
    assert report.memory_leaks_count == 0
    assert report.lod_monotonic_decreasing is True
    assert len(report.snapshots) == 3
    assert report.snapshots[0].rendered_triangles > report.snapshots[-1].rendered_triangles

    print("\n[Godot E2E] lod_report.json:")
    print((out_dir / "lod_report.json").read_text(encoding="utf-8"))
    print("\n[Godot E2E] Captured PNGs:")
    for snap in report.snapshots:
        for rel in (snap.shaded_png_rel, snap.wireframe_png_rel):
            png_path = ws_dir / rel
            assert png_path.is_file() and png_path.stat().st_size > 0
            assert png_path.read_bytes()[:8] == _PNG_MAGIC
            print(f"  {rel} -> {png_path.stat().st_size:,} bytes")

    # 2. One-click publish to isolated tmp_path project (never touches D:/game_center/wc4)
    mock_project = tmp_path / "mock_godot_project"
    manifest = AssetManifest(
        asset_id="unit_peasant_20261220_0001",
        asset_name="Peasant",
        slug="peasant",
        category=AssetCategory.UNIT,
        stage4b_config=cfg,
    )
    published_glb = adapter.publish_to_project(
        delivery_glb=real_glb,
        manifest=manifest,
        target_project_dir=mock_project,
        relative_subdir="assets/generated",
    )
    published_import = mock_project / "assets" / "generated" / "peasant.glb.import"
    assert published_glb.is_file() and published_glb.stat().st_size == real_glb.stat().st_size
    assert published_import.is_file()
    import_text = published_import.read_text(encoding="utf-8")
    assert 'source_file="res://assets/generated/peasant.glb"' in import_text
    assert "{{" not in import_text and "}}" not in import_text
    print(f"\n[Godot E2E] Published cleanly to tmp_path: {published_glb} + {published_import.name}")

    # 3. Negative real Godot 4.7.2 Pass 1 with corrupted GLB bytes -> E4001_GODOT_IMPORT_FAIL
    try:
        corrupt_glb = tmp_path / "corrupt_input.glb"
        corrupt_glb.write_bytes(b"CORRUPT_NOT_A_GLB_" * 128)
        neg_ws = tmp_path / "workspaces" / "prop_corrupt_20261220_0002"
        neg_res = adapter.verify_and_capture_lod(
            delivery_glb=corrupt_glb,
            output_dir=neg_ws / "04_godot_verify",
            slug="corrupt",
            config=cfg,
            cancel_event=threading.Event(),
        )
        neg_log = neg_ws / "logs" / "stage4b_godot_import.log"
        print(f"\n[Godot E2E Negative] error_code={neg_res.error_code}, data={neg_res.data}")
        if neg_log.is_file():
            print("[Godot E2E Negative] Pass 1 log tail:")
            for line in neg_log.read_text(encoding="utf-8", errors="replace").splitlines()[-10:]:
                print("  " + line)

        assert neg_res.success is False
        assert neg_res.error_code == "E4001_GODOT_IMPORT_FAIL"
        assert neg_res.data is not None and neg_res.data.gate_passed is False
        assert json.loads((out_dir / "lod_report.json").read_text(encoding="utf-8"))["gate_passed"] is True
    finally:
        GodotAdapter._clean_sandbox_cache(env_cfg.paths.godot_sandbox_project)
