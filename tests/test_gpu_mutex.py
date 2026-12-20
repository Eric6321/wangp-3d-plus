"""Unit tests for GpuMutexManager concurrency, cooldown, and release-on-error."""
from __future__ import annotations

import threading
import time

import pytest

from plugin_app.core_schemas import PipelineStage
from plugin_app.job_orchestrator import GpuMutexManager


class TestGpuMutexManager:
    def test_multithreaded_strict_serialization_zero_overlap(self) -> None:
        mutex = GpuMutexManager(cooldown_sec=0.0)
        active = 0
        max_concurrent = 0
        counter_lock = threading.Lock()
        errors: list[Exception] = []

        def worker(idx: int) -> None:
            nonlocal active, max_concurrent
            try:
                with mutex.hold(f"job_{idx}", PipelineStage.STAGE2_OPTIMIZE):
                    assert mutex.current_holder() == (f"job_{idx}", PipelineStage.STAGE2_OPTIMIZE)
                    with counter_lock:
                        active += 1
                        max_concurrent = max(max_concurrent, active)
                    time.sleep(0.03)
                    with counter_lock:
                        active -= 1
            except Exception as exc:  # pragma: no cover - assert empty below
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)

        assert not errors
        assert max_concurrent == 1
        assert mutex.current_holder() is None

    def test_vram_release_hook_called_and_failure_does_not_deadlock(self) -> None:
        calls: list[str] = []

        def ok_hook() -> None:
            calls.append("released")

        mutex_ok = GpuMutexManager(cooldown_sec=0.0, vram_release_hook=ok_hook)
        with mutex_ok.hold("job_a", PipelineStage.STAGE1_GENERATE):
            assert calls == ["released"]
        assert mutex_ok.current_holder() is None

        def bad_hook() -> None:
            raise RuntimeError("VRAM hook boom")

        mutex_bad = GpuMutexManager(cooldown_sec=0.0, vram_release_hook=bad_hook)
        with pytest.raises(RuntimeError, match="VRAM hook boom"):
            mutex_bad.acquire("job_b", PipelineStage.STAGE2_OPTIMIZE)

        # Must be unlocked and holder cleared so a subsequent acquire succeeds
        assert mutex_bad.current_holder() is None
        mutex_bad._vram_release_hook = None
        assert mutex_bad.acquire("job_c", PipelineStage.STAGE2_OPTIMIZE, timeout=0.2) is True
        mutex_bad.release()
        assert mutex_bad.current_holder() is None

    def test_exception_inside_hold_still_releases_and_runs_cooldown(self) -> None:
        slept: list[float] = []
        mutex = GpuMutexManager(cooldown_sec=1.25, sleep_fn=slept.append)

        with pytest.raises(ValueError, match="stage crash"):
            with mutex.hold("job_err", PipelineStage.STAGE3_RIG):
                assert mutex.current_holder() == ("job_err", PipelineStage.STAGE3_RIG)
                raise ValueError("stage crash")

        assert slept == [1.25]
        assert mutex.current_holder() is None
        assert mutex.acquire("job_next", PipelineStage.STAGE4B_GODOT_LOD, timeout=0.2) is True
        mutex.release()
        assert slept == [1.25, 1.25]
