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

    def test_paired_vram_release_and_restore_hooks_even_on_exception(self) -> None:
        events: list[str] = []
        mutex = GpuMutexManager(
            cooldown_sec=0.0,
            vram_release_hook=lambda: events.append("release"),
            vram_restore_hook=lambda: events.append("restore"),
        )
        with mutex.hold("job_ok", PipelineStage.STAGE2_OPTIMIZE):
            events.append("work")
        assert events == ["release", "work", "restore"]

        events.clear()
        with pytest.raises(RuntimeError, match="boom"):
            with mutex.hold("job_fail", PipelineStage.STAGE2_OPTIMIZE):
                events.append("work_fail")
                raise RuntimeError("boom")
        assert events == ["release", "work_fail", "restore"]
        assert mutex.current_holder() is None

        # Restore hook error must not leave lock deadlocked
        def bad_restore() -> None:
            raise RuntimeError("restore boom")

        mutex2 = GpuMutexManager(
            cooldown_sec=0.0,
            vram_release_hook=lambda: None,
            vram_restore_hook=bad_restore,
        )
        with pytest.raises(RuntimeError, match="restore boom"):
            with mutex2.hold("job_r", PipelineStage.STAGE2_OPTIMIZE):
                pass
        assert mutex2.current_holder() is None
        assert mutex2.acquire("job_after", PipelineStage.STAGE2_OPTIMIZE, timeout=0.2) is True
        mutex2._vram_restore_hook = None
        mutex2.release()

    def test_release_external_vram_false_skips_host_hooks(self) -> None:
        events: list[str] = []
        mutex = GpuMutexManager(
            cooldown_sec=0.0,
            vram_release_hook=lambda: events.append("release"),
            vram_restore_hook=lambda: events.append("restore"),
        )
        with mutex.hold("job_s1", PipelineStage.STAGE1_GENERATE, release_external_vram=False):
            assert mutex.current_holder() == ("job_s1", PipelineStage.STAGE1_GENERATE)
        assert events == []
        assert mutex.current_holder() is None

        with mutex.hold("job_s2", PipelineStage.STAGE2_OPTIMIZE, release_external_vram=True):
            assert events == ["release"]
        assert events == ["release", "restore"]
