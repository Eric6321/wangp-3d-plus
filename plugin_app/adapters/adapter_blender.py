"""Module 4: Blender 4.2.1 adapter for Stage 2 baking, Stage 3b normalization, and GUI handoff."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import threading
from typing import Optional, Sequence

from plugin_app.core_schemas import (
    AdapterResult,
    RemeshEngine,
    RigReport,
    RuntimeEnvConfig,
    Stage2Config,
    Stage2MetricsReport,
)

from .base import IBlenderAdapter, ISubprocessRunner, LogCallback
from .native_env import apply_env_overrides, build_native_env_overrides


class BlenderAdapter(IBlenderAdapter):
    """橋接本機 Blender 4.2.1 LTS 無頭管線與非阻塞人工精修 GUI。"""

    def __init__(
        self,
        env_cfg: RuntimeEnvConfig,
        runner: ISubprocessRunner,
        remesh_fallback_order: Optional[Sequence[RemeshEngine]] = None,
    ) -> None:
        self._env_cfg = env_cfg
        self._runner = runner
        self._remesh_fallback_order: list[str] = [
            e.value for e in (remesh_fallback_order or (RemeshEngine.REQUAD, RemeshEngine.AUTOREMESHER, RemeshEngine.QUADRIFLOW))
        ]

    def _build_headless_cmd(self, script_path: Path, extra_args: list[str]) -> list[str]:
        cmd = [str(self._env_cfg.paths.blender_exe)]
        if self._env_cfg.blender_runtime.use_factory_startup:
            cmd.append("--factory-startup")
        cmd.extend(["--background", "--python", str(script_path), "--"])
        cmd.extend(extra_args)
        return cmd

    def run_retopo_and_bake(
        self,
        raw_glb: Path,
        output_dir: Path,
        slug: str,
        config: Stage2Config,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[tuple[Path, Path, Stage2MetricsReport]]:
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        baked_glb = out_dir / f"{slug}_baked.glb"
        work_blend = out_dir / f"{slug}_work.blend"
        report_json = out_dir / "metrics_stage2.json"
        job_json = out_dir / "stage2_job.json"
        log_file = out_dir.parent / "logs" / "stage2_optimize.log"

        job_payload = {
            "lowpoly_remesher_root": str(self._env_cfg.paths.lowpoly_remesher_root),
            "raw_glb": str(Path(raw_glb)),
            "baked_glb": str(baked_glb),
            "work_blend": str(work_blend),
            "report_json": str(report_json),
            "budget_max_triangles": config.budget_max_triangles,
            "remesh_fallback_order": list(self._remesh_fallback_order),
            "stage2_config": config.model_dump(mode="json"),
        }
        job_json.write_text(
            json.dumps(job_payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        entry_script = self._env_cfg.paths.engine_scripts_root / "blender" / "stage2_entry.py"
        cmd = self._build_headless_cmd(entry_script, ["--job-json", str(job_json)])

        run_res = self._runner.run(
            cmd=cmd,
            cwd=out_dir,
            log_file=log_file,
            timeout_sec=float(self._env_cfg.execution.stage2_timeout_sec),
            cancel_event=cancel_event,
            on_log=on_log,
            env_overrides=build_native_env_overrides(),
        )

        if run_res.status == "timeout":
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E9001_STAGE_TIMEOUT",
                error_message=f"Stage 2 Blender 逾時（>{self._env_cfg.execution.stage2_timeout_sec}s）",
                log_path=log_file,
            )

        if run_res.status == "cancelled":
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E9002_USER_CANCELLED",
                error_message="Stage 2 Blender 已被使用者取消",
                log_path=log_file,
            )

        if run_res.exit_code == 1 or not report_json.is_file():
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E2001_BLENDER_CRASH",
                error_message=(
                    f"Blender 執行失敗或缺少 metrics_stage2.json（exit_code={run_res.exit_code}）"
                ),
                log_path=log_file,
            )

        try:
            report = Stage2MetricsReport.model_validate_json(
                report_json.read_text(encoding="utf-8")
            )
        except Exception as exc:
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E2001_BLENDER_CRASH",
                error_message=f"metrics_stage2.json 解析失敗: {exc}",
                log_path=log_file,
            )

        if report.gate_passed and run_res.exit_code == 0:
            return AdapterResult(
                success=True,
                exit_code=0,
                duration_sec=run_res.duration_sec,
                data=(baked_glb, work_blend, report),
                log_path=log_file,
            )

        has_black_tex = not (
            report.albedo_non_black
            and report.normal_non_black
            and report.roughness_non_black
        )
        if has_black_tex:
            error_code = "E2003_BLACK_TEXTURE_GATE1"
            error_msg = "Gate 1 失敗：偵測到全黑或缺失的烘焙貼圖通道"
        elif report.triangle_count > report.budget_limit:
            error_code = "E2002_BUDGET_EXCEEDED"
            error_msg = (
                f"Gate 1 失敗：三角面數 {report.triangle_count} 超過預算上限 {report.budget_limit}"
            )
        else:
            error_code = "E2001_BLENDER_CRASH"
            warn_str = "; ".join(report.warnings) if report.warnings else "Gate 1 驗證未通過"
            error_msg = f"Gate 1 失敗：{warn_str}"

        return AdapterResult(
            success=False,
            exit_code=run_res.exit_code,
            duration_sec=run_res.duration_sec,
            data=(baked_glb, work_blend, report),
            error_code=error_code,
            error_message=error_msg,
            log_path=log_file,
        )

    def _run_gate2_script(
        self,
        *,
        script_name: str,
        job_json: Path,
        job_payload: dict,
        report_json: Path,
        log_file: Path,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback],
    ) -> AdapterResult[RigReport]:
        job_json.parent.mkdir(parents=True, exist_ok=True)
        job_json.write_text(
            json.dumps(job_payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        script = self._env_cfg.paths.engine_scripts_root / "blender" / script_name
        cmd = self._build_headless_cmd(script, ["--job-json", str(job_json)])

        run_res = self._runner.run(
            cmd=cmd,
            cwd=job_json.parent,
            log_file=log_file,
            timeout_sec=float(self._env_cfg.execution.stage3_timeout_sec),
            cancel_event=cancel_event,
            on_log=on_log,
            env_overrides=build_native_env_overrides(),
        )

        if run_res.status == "timeout":
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E9001_STAGE_TIMEOUT",
                error_message=f"Stage 3b Blender 逾時（>{self._env_cfg.execution.stage3_timeout_sec}s）",
                log_path=log_file,
            )
        if run_res.status == "cancelled":
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E9002_USER_CANCELLED",
                error_message="Stage 3b Blender 已被使用者取消",
                log_path=log_file,
            )
        if run_res.exit_code == 1 or not report_json.is_file():
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E2001_BLENDER_CRASH",
                error_message=f"Blender Stage 3b 執行失敗或缺少 rig_report.json（exit_code={run_res.exit_code}）",
                log_path=log_file,
            )

        try:
            report = RigReport.model_validate_json(report_json.read_text(encoding="utf-8"))
        except Exception as exc:
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E2001_BLENDER_CRASH",
                error_message=f"rig_report.json 解析失敗: {exc}",
                log_path=log_file,
            )

        if report.gate_passed and run_res.exit_code == 0:
            return AdapterResult(
                success=True,
                exit_code=0,
                duration_sec=run_res.duration_sec,
                data=report,
                log_path=log_file,
            )

        if report.bone_count == 0:
            error_code = "E3002_EMPTY_SKELETON"
            error_msg = "Gate 2 失敗：未偵測到任何有效變形骨骼（bone_count=0）"
        else:
            error_code = "E3003_RIG_NORMALIZE_GATE2_FAIL"
            warn_str = "; ".join(report.warnings) if report.warnings else "Gate 2 骨架驗收未通過"
            error_msg = f"Gate 2 失敗：{warn_str}"

        return AdapterResult(
            success=False,
            exit_code=run_res.exit_code,
            duration_sec=run_res.duration_sec,
            data=report,
            error_code=error_code,
            error_message=error_msg,
            log_path=log_file,
        )

    def normalize_rigged_asset(
        self,
        rigged_raw_fbx: Path,
        baked_glb: Path,
        output_glb: Path,
        report_json: Path,
        engine_used: str,
        seed_used: int,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
        preserve_textures: bool = True,
    ) -> AdapterResult[RigReport]:
        out_dir = Path(output_glb).parent
        job_json = out_dir / "stage3b_normalize_job.json"
        log_file = out_dir.parent / "logs" / "stage3b_normalize.log"
        payload = {
            "rigged_raw_fbx": str(Path(rigged_raw_fbx)),
            "baked_glb": str(Path(baked_glb)),
            "output_glb": str(Path(output_glb)),
            "report_json": str(Path(report_json)),
            "engine_used": engine_used,
            "seed_used": seed_used,
            "preserve_textures": bool(preserve_textures),
        }
        return self._run_gate2_script(
            script_name="normalize_rig_for_godot.py",
            job_json=job_json,
            job_payload=payload,
            report_json=Path(report_json),
            log_file=log_file,
            cancel_event=cancel_event,
            on_log=on_log,
        )

    def verify_manual_rig_glb(
        self,
        rigged_glb: Path,
        report_json: Path,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[RigReport]:
        out_dir = Path(report_json).parent
        job_json = out_dir / "stage3b_manual_verify_job.json"
        log_file = out_dir.parent / "logs" / "stage3b_manual_verify.log"
        payload = {
            "rigged_glb": str(Path(rigged_glb)),
            "report_json": str(Path(report_json)),
            "engine_used": "manual_blender",
            "seed_used": 0,
        }
        return self._run_gate2_script(
            script_name="verify_manual_rig.py",
            job_json=job_json,
            job_payload=payload,
            report_json=Path(report_json),
            log_file=log_file,
            cancel_event=cancel_event,
            on_log=on_log,
        )

    def launch_manual_edit_gui(
        self,
        work_blend: Path,
        target_export_glb: Path,
    ) -> int:
        helper_script = (
            self._env_cfg.paths.engine_scripts_root / "blender" / "manual_edit_helper.py"
        )
        cmd = [str(self._env_cfg.paths.blender_exe), str(Path(work_blend))]
        if self._env_cfg.blender_runtime.use_factory_startup:
            cmd.insert(1, "--factory-startup")
        if helper_script.is_file():
            cmd.extend(["--python", str(helper_script), "--", "--export-target", str(target_export_glb)])

        popen_kwargs: dict[str, object] = {
            "cwd": str(Path(work_blend).parent),
            "env": apply_env_overrides(os.environ, build_native_env_overrides()),
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        proc = subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[arg-type]
        return proc.pid
