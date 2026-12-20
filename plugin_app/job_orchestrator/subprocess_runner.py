"""Subprocess runner with real-time log streaming, timeout, and Windows process-tree kill."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import signal
import subprocess
import threading
import time
from typing import Literal, Mapping, Optional, Sequence

from plugin_app.adapters.base import LogCallback
from plugin_app.adapters.native_env import apply_env_overrides


@dataclass(frozen=True)
class SubprocessRunResult:
    """單次外部子程序執行的結構化結果。"""

    exit_code: int
    duration_sec: float
    status: Literal["completed", "timeout", "cancelled"]
    pid: int


class SubprocessRunner:
    """統一管理外部引擎子程序的啟動、即時日誌串流、逾時與整棵進程樹終止。"""

    POLL_INTERVAL_SEC = 0.05

    @staticmethod
    def kill_process_tree(pid: int) -> None:
        """強制終止指定 PID 及其所有子孫進程，不拋出未捕捉例外。"""
        if pid <= 0:
            return
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=15,
                )
            else:
                try:
                    os.killpg(os.getpgid(pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
                except Exception:
                    os.kill(pid, signal.SIGKILL)
        except Exception:
            pass

    def run(
        self,
        cmd: Sequence[str],
        cwd: Path,
        log_file: Path,
        timeout_sec: float,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
        env_overrides: Optional[Mapping[str, str]] = None,
    ) -> SubprocessRunResult:
        """執行外部指令，逐行串流 stdout/stderr 至 log_file 與 on_log，支援逾時與取消。"""
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

        env = apply_env_overrides(os.environ, env_overrides)

        popen_kwargs: dict[str, object] = {
            "cwd": str(cwd),
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
            "env": env,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            popen_kwargs["start_new_session"] = True

        start_monotonic = time.monotonic()
        proc = subprocess.Popen(list(cmd), **popen_kwargs)  # type: ignore[arg-type]

        def _stream_output() -> None:
            assert proc.stdout is not None
            with open(log_path, "w", encoding="utf-8", newline="\n") as fh:
                for raw_line in proc.stdout:
                    fh.write(raw_line)
                    fh.flush()
                    if on_log is not None:
                        try:
                            on_log(raw_line.rstrip("\r\n"))
                        except Exception:
                            pass

        reader = threading.Thread(target=_stream_output, daemon=True)
        reader.start()

        status: Literal["completed", "timeout", "cancelled"] = "completed"
        try:
            while True:
                if proc.poll() is not None:
                    status = "completed"
                    break
                if cancel_event.is_set():
                    status = "cancelled"
                    self.kill_process_tree(proc.pid)
                    break
                if timeout_sec > 0 and (time.monotonic() - start_monotonic) >= timeout_sec:
                    status = "timeout"
                    self.kill_process_tree(proc.pid)
                    break
                time.sleep(self.POLL_INTERVAL_SEC)
        finally:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.kill_process_tree(proc.pid)
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except Exception:
                    pass
            reader.join(timeout=5)

        duration = round(time.monotonic() - start_monotonic, 4)
        exit_code = proc.returncode if proc.returncode is not None else -1
        return SubprocessRunResult(
            exit_code=exit_code,
            duration_sec=duration,
            status=status,
            pid=proc.pid,
        )
