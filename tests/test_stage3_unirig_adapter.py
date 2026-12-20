"""Unit and orchestrator-level tests for UniRigAdapter and Stage 3 seed resume."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import threading
from typing import Literal, Mapping, Optional, Sequence

import pytest

from plugin_app.adapters import UniRigAdapter
from plugin_app.adapters.base import LogCallback
from plugin_app.core_schemas import (
    AssetCategory,
    BlenderRuntimeConfig,
    ExecutionConfig,
    GodotRuntimeConfig,
    JobStatus,
    PathsConfig,
    PipelineStage,
    RuntimeEnvConfig,
    Stage3Config,
)
from tests.conftest import OrchestratorHarness


@dataclass(frozen=True)
class _FakeRunResult:
    exit_code: int
    duration_sec: float
    status: Literal["completed", "timeout", "cancelled"]
    pid: int = 33333


class _FakeUniRigRunner:
    def __init__(
        self,
        result: _FakeRunResult,
        *,
        write_fbx_bytes: Optional[bytes] = None,
        log_output: str = "",
    ) -> None:
        self.result = result
        self.write_fbx_bytes = write_fbx_bytes
        self.log_output = log_output
        self.called = False
        self.last_cmd: list[str] = []

    def run(
        self,
        cmd: Sequence[str],
        cwd: Path,
        log_file: Path,
        timeout_sec: float,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
        env_overrides: Optional[Mapping[str, str]] = None,
    ) -> _FakeRunResult:
        self.called = True
        self.last_cmd = list(cmd)
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log_file.write_text(self.log_output, encoding="utf-8")
        if on_log and self.log_output:
            for line in self.log_output.splitlines():
                on_log(line)
        if self.write_fbx_bytes is not None:
            job_idx = self.last_cmd.index("--job-json") + 1
            job = json.loads(Path(self.last_cmd[job_idx]).read_text(encoding="utf-8"))
            out_fbx = Path(job["output_fbx"])
            out_fbx.parent.mkdir(parents=True, exist_ok=True)
            out_fbx.write_bytes(self.write_fbx_bytes)
        return self.result

    def kill_process_tree(self, pid: int) -> None:
        pass


def _make_env(tmp_path: Path, *, create_unirig: bool = True) -> RuntimeEnvConfig:
    py_exe = tmp_path / "unirig_py311" / "python.exe"
    repo_root = tmp_path / "UniRig"
    if create_unirig:
        py_exe.parent.mkdir(parents=True, exist_ok=True)
        py_exe.write_bytes(b"stub-py")
        repo_root.mkdir(parents=True, exist_ok=True)
    return RuntimeEnvConfig(
        paths=PathsConfig(
            workspaces_root=tmp_path / "workspaces",
            engine_scripts_root=tmp_path / "engine_scripts",
            lowpoly_remesher_root=tmp_path / "lowpoly_remesher",
            blender_exe=tmp_path / "blender.exe",
            unirig_python_exe=py_exe,
            unirig_repo_root=repo_root,
            godot_exe=tmp_path / "godot.exe",
            godot_sandbox_project=tmp_path / "godot_sandbox",
        ),
        execution=ExecutionConfig(stage3_timeout_sec=120),
        blender_runtime=BlenderRuntimeConfig(),
        godot_runtime=GodotRuntimeConfig(),
    )


class TestUniRigAdapter:
    def test_missing_unirig_env_fails_fast_without_spawning_subprocess(self, tmp_path: Path) -> None:
        env_cfg = _make_env(tmp_path, create_unirig=False)
        runner = _FakeUniRigRunner(_FakeRunResult(exit_code=0, duration_sec=0.1, status="completed"))
        adapter = UniRigAdapter(env_cfg=env_cfg, runner=runner)

        res = adapter.predict_rig_and_skin(
            lowpoly_glb=tmp_path / "baked.glb",
            output_dir=tmp_path / "ws" / "03_rigged",
            slug="hero",
            config=Stage3Config(enabled=True, seed=42),
            cancel_event=threading.Event(),
        )
        assert res.success is False
        assert res.error_code == "E3002_EMPTY_SKELETON"
        assert runner.called is False

    def test_job_json_written_and_valid_fbx_succeeds(self, tmp_path: Path) -> None:
        env_cfg = _make_env(tmp_path, create_unirig=True)
        runner = _FakeUniRigRunner(
            _FakeRunResult(exit_code=0, duration_sec=4.2, status="completed"),
            write_fbx_bytes=b"Kaydara FBX Binary  \x00\x1a\x00",
        )
        adapter = UniRigAdapter(env_cfg=env_cfg, runner=runner)

        out_dir = tmp_path / "ws" / "03_rigged"
        res = adapter.predict_rig_and_skin(
            lowpoly_glb=tmp_path / "baked.glb",
            output_dir=out_dir,
            slug="knight",
            config=Stage3Config(enabled=True, seed=77),
            cancel_event=threading.Event(),
        )
        assert res.success is True
        assert res.data == out_dir / "knight_rigged_raw.fbx"

        job = json.loads((out_dir / "stage3_unirig_job.json").read_text(encoding="utf-8"))
        assert job["seed"] == 77
        assert job["output_fbx"].endswith("knight_rigged_raw.fbx")
        assert job["unirig_repo_root"] == str(env_cfg.paths.unirig_repo_root)

    @pytest.mark.parametrize(
        ("run_result", "fbx_bytes", "log_text", "expected_code"),
        [
            (
                _FakeRunResult(exit_code=3, duration_sec=2.0, status="completed"),
                None,
                "RuntimeError: CUDA out of memory. Tried to allocate 2.00 GiB",
                "E3001_UNIRIG_CUDA_OOM",
            ),
            (
                _FakeRunResult(exit_code=0, duration_sec=1.5, status="completed"),
                b"",
                "finished with empty file",
                "E3002_EMPTY_SKELETON",
            ),
            (
                _FakeRunResult(exit_code=1, duration_sec=1.5, status="completed"),
                None,
                "inference crashed",
                "E3002_EMPTY_SKELETON",
            ),
            (
                _FakeRunResult(exit_code=-1, duration_sec=120.0, status="timeout"),
                None,
                "",
                "E9001_STAGE_TIMEOUT",
            ),
            (
                _FakeRunResult(exit_code=-1, duration_sec=0.5, status="cancelled"),
                None,
                "",
                "E9002_USER_CANCELLED",
            ),
        ],
    )
    def test_error_code_mapping(
        self,
        tmp_path: Path,
        run_result: _FakeRunResult,
        fbx_bytes: Optional[bytes],
        log_text: str,
        expected_code: str,
    ) -> None:
        env_cfg = _make_env(tmp_path, create_unirig=True)
        runner = _FakeUniRigRunner(run_result, write_fbx_bytes=fbx_bytes, log_output=log_text)
        adapter = UniRigAdapter(env_cfg=env_cfg, runner=runner)

        res = adapter.predict_rig_and_skin(
            lowpoly_glb=tmp_path / "baked.glb",
            output_dir=tmp_path / "ws" / "03_rigged",
            slug="hero",
            config=Stage3Config(enabled=True, seed=42),
            cancel_event=threading.Event(),
        )
        assert res.success is False
        assert res.error_code == expected_code

    def test_seed_change_resumes_stage3_without_rerunning_stage1_or_stage2(
        self,
        orchestrator_harness: OrchestratorHarness,
    ) -> None:
        h = orchestrator_harness
        manifest = h.orchestrator.create_job(
            name="Seed Resume Hero",
            category=AssetCategory.HERO,
            s3=Stage3Config(enabled=True, seed=42),
        )
        first = h.orchestrator.run_from_stage(
            manifest.asset_id,
            start_stage=PipelineStage.STAGE1_GENERATE,
            stop_after=PipelineStage.STAGE3_RIG,
        )
        assert first.status == JobStatus.RIGGED
        assert h.wangp.calls == 1
        assert h.blender.stage2_calls == 1
        assert h.rigger.seeds_seen == [42]

        first.stage3_config.seed = 1234
        h.repo.save_atomic(first)

        second = h.orchestrator.run_from_stage(
            manifest.asset_id,
            start_stage=PipelineStage.STAGE3_RIG,
            stop_after=PipelineStage.STAGE3_RIG,
        )
        assert second.status == JobStatus.RIGGED
        assert h.wangp.calls == 1
        assert h.blender.stage2_calls == 1
        assert h.rigger.seeds_seen == [42, 1234]
