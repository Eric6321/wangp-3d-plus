"""Global GPU mutex with cooldown and VRAM release hook for 16GB VRAM isolation."""
from __future__ import annotations

from contextlib import contextmanager
import threading
import time
from typing import Callable, Iterator, Optional

from plugin_app.core_schemas import PipelineStage


class GpuMutexManager:
    """確保同一時間僅有一個 GPU 重載階段執行，並在釋放前提供冷卻時間。"""

    def __init__(
        self,
        cooldown_sec: float = 1.5,
        vram_release_hook: Optional[Callable[[], None]] = None,
        vram_restore_hook: Optional[Callable[[], None]] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if cooldown_sec < 0:
            raise ValueError("cooldown_sec 不可為負數")
        self.cooldown_sec = cooldown_sec
        self._vram_release_hook = vram_release_hook
        self._vram_restore_hook = vram_restore_hook
        self._sleep_fn = sleep_fn
        self._lock = threading.Lock()
        self._meta_lock = threading.Lock()
        self._holder: Optional[tuple[str, PipelineStage]] = None
        self._release_hook_ran: bool = False

    def current_holder(self) -> Optional[tuple[str, PipelineStage]]:
        """回傳目前持有 GPU 鎖的 (job_id, stage)；未鎖定時回傳 None。"""
        with self._meta_lock:
            return self._holder

    def acquire(
        self,
        job_id: str,
        stage: PipelineStage,
        timeout: float = -1.0,
        release_external_vram: bool = True,
    ) -> bool:
        """取得全域 GPU 鎖；僅當 release_external_vram=True 時觸發外部主程式 VRAM 釋放回呼。"""
        acquired = self._lock.acquire(timeout=timeout)
        if not acquired:
            return False

        with self._meta_lock:
            self._holder = (job_id, stage)
            self._release_hook_ran = False

        if release_external_vram and self._vram_release_hook is not None:
            try:
                self._vram_release_hook()
                self._release_hook_ran = True
            except Exception:
                with self._meta_lock:
                    self._holder = None
                    self._release_hook_ran = False
                self._lock.release()
                raise

        return True

    def release(self) -> None:
        """等待顯存冷卻後呼叫 vram_restore_hook，最後清除持有者並釋放底層鎖。"""
        should_restore = self._release_hook_ran
        self._release_hook_ran = False
        try:
            if self.cooldown_sec > 0:
                self._sleep_fn(self.cooldown_sec)
        finally:
            try:
                if should_restore and self._vram_restore_hook is not None:
                    self._vram_restore_hook()
            finally:
                with self._meta_lock:
                    self._holder = None
                if self._lock.locked():
                    self._lock.release()

    @contextmanager
    def hold(
        self,
        job_id: str,
        stage: PipelineStage,
        timeout: float = -1.0,
        release_external_vram: bool = True,
    ) -> Iterator[None]:
        """以 context manager 安全持有 GPU 鎖，保證任何異常下皆執行 release()。"""
        if not self.acquire(
            job_id=job_id,
            stage=stage,
            timeout=timeout,
            release_external_vram=release_external_vram,
        ):
            raise TimeoutError(
                f"無法於 {timeout} 秒內取得 GPU 鎖（job_id={job_id}, stage={stage.value}）"
            )
        try:
            yield
        finally:
            self.release()
