"""Real-process tests for SubprocessRunner (streaming, timeout tree kill, cancel)."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from plugin_app.job_orchestrator import SubprocessRunner


def _is_pid_alive(pid: int) -> bool:
    """Check whether a real OS PID is still alive without mocking."""
    if os.name == "nt":
        proc = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True,
            text=True,
            check=False,
        )
        return str(pid) in proc.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _wait_pid_dead(pid: int, timeout_sec: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if not _is_pid_alive(pid):
            return True
        time.sleep(0.1)
    return not _is_pid_alive(pid)


class TestSubprocessRunnerRealProcesses:
    def test_completed_streams_stdout_and_stderr_to_file_and_callback(self, tmp_path: Path) -> None:
        runner = SubprocessRunner()
        log_file = tmp_path / "logs" / "ok.log"
        lines: list[str] = []

        script = (
            "import sys; "
            "print('LINE_1', flush=True); "
            "print('ERR_2', file=sys.stderr, flush=True); "
            "print('LINE_3', flush=True)"
        )
        result = runner.run(
            cmd=[sys.executable, "-c", script],
            cwd=tmp_path,
            log_file=log_file,
            timeout_sec=10.0,
            cancel_event=threading.Event(),
            on_log=lines.append,
        )

        assert result.status == "completed"
        assert result.exit_code == 0
        assert result.pid > 0
        assert log_file.is_file()
        file_content = log_file.read_text(encoding="utf-8")
        for expected in ("LINE_1", "ERR_2", "LINE_3"):
            assert expected in file_content
            assert expected in lines

    def test_timeout_kills_parent_and_grandchild_process_tree(self, tmp_path: Path) -> None:
        runner = SubprocessRunner()
        log_file = tmp_path / "logs" / "timeout.log"
        child_pid_file = tmp_path / "grandchild.pid"

        # Spawn a real grandchild python process that sleeps for 60s
        script = (
            "import subprocess, sys, time, pathlib; "
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            f"pathlib.Path(r'{child_pid_file}').write_text(str(p.pid), encoding='utf-8'); "
            "print(f'CHILD_PID={p.pid}', flush=True); "
            "time.sleep(60)"
        )

        result = runner.run(
            cmd=[sys.executable, "-c", script],
            cwd=tmp_path,
            log_file=log_file,
            timeout_sec=1.2,
            cancel_event=threading.Event(),
        )

        assert result.status == "timeout"
        assert child_pid_file.is_file(), "Grandchild process did not start before timeout"
        child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())

        assert _wait_pid_dead(result.pid), f"Parent PID {result.pid} still alive after timeout"
        assert _wait_pid_dead(child_pid), f"Grandchild PID {child_pid} still alive after tree kill"

    def test_cancel_event_terminates_running_process_tree(self, tmp_path: Path) -> None:
        runner = SubprocessRunner()
        log_file = tmp_path / "logs" / "cancel.log"
        cancel_event = threading.Event()
        started_event = threading.Event()

        def on_log(line: str) -> None:
            if "READY" in line:
                started_event.set()

        def trigger_cancel() -> None:
            if started_event.wait(timeout=5.0):
                cancel_event.set()

        canceller = threading.Thread(target=trigger_cancel, daemon=True)
        canceller.start()

        script = "import time; print('READY', flush=True); time.sleep(60)"
        result = runner.run(
            cmd=[sys.executable, "-c", script],
            cwd=tmp_path,
            log_file=log_file,
            timeout_sec=30.0,
            cancel_event=cancel_event,
            on_log=on_log,
        )
        canceller.join(timeout=2.0)

        assert result.status == "cancelled"
        assert _wait_pid_dead(result.pid), f"Cancelled PID {result.pid} still alive"
