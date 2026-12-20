"""Unit tests for BlenderAdapter stage2_job.json mapping, CLI flags, and error codes."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import threading
from typing import Literal, Mapping, Optional, Sequence

import pytest

from plugin_app.adapters import BlenderAdapter
from plugin_app.adapters.base import LogCallback
from plugin_app.core_schemas import (
    BlenderRuntimeConfig,
    ExecutionConfig,
    GodotRuntimeConfig,
    PathsConfig,
    RuntimeEnvConfig,
    Stage2Config,
    Stage2MetricsReport,
)


@dataclass(frozen=True)
class _FakeRunResult:
    exit_code: int
    duration_sec: float
    status: Literal["completed", "timeout", "cancelled"]
    pid: int = 12345


class _RecordingRunner:
    def __init__(
        self,
        result: _FakeRunResult,
        report_to_write: Optional[Stage2MetricsReport] = None,
    ) -> None:
        self.result = result
        self.report_to_write = report_to_write
        self.last_cmd: list[str] = []
        self.last_log_file: Optional[Path] = None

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
        self.last_cmd = list(cmd)
        self.last_log_file = Path(log_file)
        if self.report_to_write is not None:
            job_idx = self.last_cmd.index("--job-json") + 1
            job = json.loads(Path(self.last_cmd[job_idx]).read_text(encoding="utf-8"))
            Path(job["report_json"]).write_text(
                self.report_to_write.model_dump_json(indent=2),
                encoding="utf-8",
            )
        return self.result

    def kill_process_tree(self, pid: int) -> None:
        pass


def _make_env(tmp_path: Path, use_factory_startup: bool = False) -> RuntimeEnvConfig:
    return RuntimeEnvConfig(
        paths=PathsConfig(
            workspaces_root=tmp_path / "workspaces",
            engine_scripts_root=tmp_path / "engine_scripts",
            lowpoly_remesher_root=tmp_path / "lowpoly_remesher",
            blender_exe=tmp_path / "blender.exe",
            unirig_python_exe=tmp_path / "python.exe",
            unirig_repo_root=tmp_path / "UniRig",
            godot_exe=tmp_path / "godot.exe",
            godot_sandbox_project=tmp_path / "godot_sandbox",
        ),
        execution=ExecutionConfig(stage2_timeout_sec=180),
        blender_runtime=BlenderRuntimeConfig(use_factory_startup=use_factory_startup),
        godot_runtime=GodotRuntimeConfig(),
    )


def _sample_report(
    *,
    gate_passed: bool = True,
    tris: int = 4000,
    budget: int = 5500,
    albedo_ok: bool = True,
    normal_ok: bool = True,
    roughness_ok: bool = True,
) -> Stage2MetricsReport:
    return Stage2MetricsReport(
        triangle_count=tris,
        vertex_count=2200,
        budget_limit=budget,
        uv_channels=1,
        origin_bottom_offset_m=0.0,
        albedo_non_black=albedo_ok,
        normal_non_black=normal_ok,
        roughness_non_black=roughness_ok,
        texture_resolution=(1024, 1024),
        gate_passed=gate_passed,
    )


class TestBlenderAdapterMapper:
    def test_job_json_mapping_and_no_factory_startup_by_default(self, tmp_path: Path) -> None:
        env_cfg = _make_env(tmp_path, use_factory_startup=False)
        runner = _RecordingRunner(
            result=_FakeRunResult(exit_code=0, duration_sec=2.5, status="completed"),
            report_to_write=_sample_report(gate_passed=True),
        )
        adapter = BlenderAdapter(env_cfg=env_cfg, runner=runner)

        out_dir = tmp_path / "workspaces" / "prop_box_20261220_aaaa" / "02_baked"
        raw_glb = out_dir.parent / "01_raw" / "box_raw.glb"
        raw_glb.parent.mkdir(parents=True, exist_ok=True)
        raw_glb.write_bytes(b"raw")

        cfg = Stage2Config(preset="prop", target_faces=2500, budget_max_triangles=5500, texture_size=1024)
        res = adapter.run_retopo_and_bake(
            raw_glb=raw_glb,
            output_dir=out_dir,
            slug="box",
            config=cfg,
            cancel_event=threading.Event(),
        )

        assert res.success is True
        assert "--factory-startup" not in runner.last_cmd
        assert "--background" in runner.last_cmd
        assert runner.last_log_file == out_dir.parent / "logs" / "stage2_optimize.log"

        job = json.loads((out_dir / "stage2_job.json").read_text(encoding="utf-8"))
        assert job["lowpoly_remesher_root"] == str(env_cfg.paths.lowpoly_remesher_root)
        assert job["budget_max_triangles"] == 5500
        assert job["baked_glb"].endswith("box_baked.glb")
        assert job["work_blend"].endswith("box_work.blend")
        assert job["stage2_config"]["texture_size"] == 1024

    @pytest.mark.parametrize(
        ("run_result", "report", "expected_code"),
        [
            (
                _FakeRunResult(exit_code=-1, duration_sec=180.0, status="timeout"),
                None,
                "E9001_STAGE_TIMEOUT",
            ),
            (
                _FakeRunResult(exit_code=-1, duration_sec=1.0, status="cancelled"),
                None,
                "E9002_USER_CANCELLED",
            ),
            (
                _FakeRunResult(exit_code=1, duration_sec=3.0, status="completed"),
                None,
                "E2001_BLENDER_CRASH",
            ),
            (
                _FakeRunResult(exit_code=2, duration_sec=5.0, status="completed"),
                _sample_report(gate_passed=False, tris=9000, budget=5500),
                "E2002_BUDGET_EXCEEDED",
            ),
            (
                _FakeRunResult(exit_code=2, duration_sec=5.0, status="completed"),
                _sample_report(gate_passed=False, tris=9000, budget=5500, albedo_ok=False),
                "E2003_BLACK_TEXTURE_GATE1",
            ),
        ],
    )
    def test_error_code_mapping(
        self,
        tmp_path: Path,
        run_result: _FakeRunResult,
        report: Optional[Stage2MetricsReport],
        expected_code: str,
    ) -> None:
        env_cfg = _make_env(tmp_path)
        runner = _RecordingRunner(result=run_result, report_to_write=report)
        adapter = BlenderAdapter(env_cfg=env_cfg, runner=runner)

        out_dir = tmp_path / "ws" / "02_baked"
        res = adapter.run_retopo_and_bake(
            raw_glb=tmp_path / "raw.glb",
            output_dir=out_dir,
            slug="unit",
            config=Stage2Config(budget_max_triangles=5500),
            cancel_event=threading.Event(),
        )
        assert res.success is False
        assert res.error_code == expected_code
        if report is not None:
            assert res.data is not None
            assert res.data[2].gate_passed is False
