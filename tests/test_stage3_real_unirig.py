"""Real UniRig Python 3.11 CUDA venv E2E test (honestly skips as BLOCKED if not installed)."""
from __future__ import annotations

from pathlib import Path
import threading

import pytest

from plugin_app.adapters import BlenderAdapter, UniRigAdapter
from plugin_app.core_schemas import PresetLoader, Stage3Config
from plugin_app.job_orchestrator import SubprocessRunner

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.real_unirig
def test_real_unirig_and_stage3b_e2e(tmp_path: Path) -> None:
    env_yaml = REPO_ROOT / "configs" / "runtime_env.yaml"
    cfg_path = env_yaml if env_yaml.is_file() else (REPO_ROOT / "configs" / "runtime_env.example.yaml")
    env_cfg = PresetLoader.load_runtime_env(cfg_path)

    if not env_cfg.paths.unirig_python_exe.is_file() or not env_cfg.paths.unirig_repo_root.is_dir():
        pytest.skip(
            "BLOCKED: local UniRig venv/repo not found "
            f"(python={env_cfg.paths.unirig_python_exe}, repo={env_cfg.paths.unirig_repo_root})"
        )

    sample_dir = Path("E:/blender_plugin/lowpoly_remesher/assets_ready")
    candidates = sorted(sample_dir.glob("*.glb")) if sample_dir.is_dir() else []
    if not candidates:
        pytest.skip(f"BLOCKED: no sample lowpoly GLB found in {sample_dir}")

    runner = SubprocessRunner()
    unirig = UniRigAdapter(env_cfg=env_cfg, runner=runner)
    blender = BlenderAdapter(env_cfg=env_cfg, runner=runner)

    ws_dir = tmp_path / "workspaces" / "hero_real_unirig_20261220_0001"
    out_dir = ws_dir / "03_rigged"
    out_dir.mkdir(parents=True, exist_ok=True)

    rig_res = unirig.predict_rig_and_skin(
        lowpoly_glb=candidates[0],
        output_dir=out_dir,
        slug="sample",
        config=Stage3Config(enabled=True, seed=42),
        cancel_event=threading.Event(),
    )
    assert rig_res.success is True and rig_res.data is not None

    norm_res = blender.normalize_rigged_asset(
        rigged_raw_fbx=rig_res.data,
        baked_glb=candidates[0],
        output_glb=out_dir / "sample_rigged.glb",
        report_json=out_dir / "rig_report.json",
        engine_used="unirig",
        seed_used=42,
        cancel_event=threading.Event(),
    )
    assert norm_res.success is True and norm_res.data is not None and norm_res.data.gate_passed is True
