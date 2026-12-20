"""Module 5: UniRig standalone Python 3.11 CUDA venv rigger adapter (Stage 3a)."""
from __future__ import annotations

import json
from pathlib import Path
import threading
from typing import Optional

from plugin_app.core_schemas import AdapterResult, RuntimeEnvConfig, Stage3Config

from .base import IRiggerAdapter, ISubprocessRunner, LogCallback


class UniRigAdapter(IRiggerAdapter):
    """透過獨立 Python 3.11 CUDA venv 子程序執行 UniRig 骨架與蒙皮權重推論。"""

    def __init__(
        self,
        env_cfg: RuntimeEnvConfig,
        runner: ISubprocessRunner,
    ) -> None:
        self._env_cfg = env_cfg
        self._runner = runner

    def predict_rig_and_skin(
        self,
        lowpoly_glb: Path,
        output_dir: Path,
        slug: str,
        config: Stage3Config,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[Path]:
        python_exe = self._env_cfg.paths.unirig_python_exe
        repo_root = self._env_cfg.paths.unirig_repo_root

        if not python_exe.is_file():
            return AdapterResult(
                success=False,
                exit_code=1,
                error_code="E3002_EMPTY_SKELETON",
                error_message=f"UniRig Python 虛擬環境執行檔不存在: {python_exe}",
            )
        if not repo_root.is_dir():
            return AdapterResult(
                success=False,
                exit_code=1,
                error_code="E3002_EMPTY_SKELETON",
                error_message=f"UniRig 模型倉儲目錄不存在: {repo_root}",
            )

        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        output_fbx = out_dir / f"{slug}_rigged_raw.fbx"
        job_json = out_dir / "stage3_unirig_job.json"
        log_file = out_dir.parent / "logs" / "stage3a_unirig.log"

        job_payload = {
            "input_glb": str(Path(lowpoly_glb)),
            "output_fbx": str(output_fbx),
            "seed": config.seed,
            "unirig_repo_root": str(repo_root),
            "work_dir": str(out_dir),
        }
        job_json.write_text(
            json.dumps(job_payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        worker_script = self._env_cfg.paths.engine_scripts_root / "unirig" / "unirig_worker.py"
        cmd = [str(python_exe), str(worker_script), "--job-json", str(job_json)]

        captured_lines: list[str] = []

        def _relay_log(line: str) -> None:
            captured_lines.append(line)
            if on_log is not None:
                on_log(line)

        run_res = self._runner.run(
            cmd=cmd,
            cwd=out_dir,
            log_file=log_file,
            timeout_sec=float(self._env_cfg.execution.stage3_timeout_sec),
            cancel_event=cancel_event,
            on_log=_relay_log,
        )

        if run_res.status == "timeout":
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E9001_STAGE_TIMEOUT",
                error_message=f"Stage 3a UniRig 推論逾時（>{self._env_cfg.execution.stage3_timeout_sec}s）",
                log_path=log_file,
            )

        if run_res.status == "cancelled":
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E9002_USER_CANCELLED",
                error_message="Stage 3a UniRig 推論已被使用者取消",
                log_path=log_file,
            )

        log_text = "\n".join(captured_lines)
        if log_file.is_file():
            try:
                log_text += "\n" + log_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                pass

        lower_log = log_text.lower()
        if "cuda out of memory" in lower_log or "[unirig_cuda_oom]" in lower_log:
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E3001_UNIRIG_CUDA_OOM",
                error_message="Stage 3a UniRig 發生 CUDA VRAM 不足（OOM）",
                log_path=log_file,
            )

        if run_res.exit_code != 0 or not output_fbx.is_file() or output_fbx.stat().st_size <= 0:
            return AdapterResult(
                success=False,
                exit_code=run_res.exit_code,
                duration_sec=run_res.duration_sec,
                error_code="E3002_EMPTY_SKELETON",
                error_message=(
                    f"UniRig 推論失敗或未產出有效 FBX（exit_code={run_res.exit_code}）"
                ),
                log_path=log_file,
            )

        return AdapterResult(
            success=True,
            exit_code=0,
            duration_sec=run_res.duration_sec,
            data=output_fbx,
            log_path=log_file,
        )
