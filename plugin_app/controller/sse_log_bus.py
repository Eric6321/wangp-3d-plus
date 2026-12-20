"""Thread-safe SSE log and job status event bus with per-asset ring buffers."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import queue
import threading
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class SseEvent:
    """Single structured event carried over SSE."""

    event_type: str
    payload: dict[str, Any]


class SseLogBus:
    """按 asset_id 維護有限長度歷史緩衝並支援多訂閱者即時廣播的 SSE 匯流排。"""

    def __init__(self, max_history: int = 500) -> None:
        self._max_history = max_history
        self._lock = threading.Lock()
        self._history: dict[str, deque[SseEvent]] = {}
        self._subscribers: dict[str, list[queue.Queue[SseEvent]]] = {}

    @staticmethod
    def format_sse(event_type: str, payload: dict[str, Any]) -> str:
        """將事件格式化為標準 Server-Sent Events 訊框。"""
        data = json.dumps(payload, ensure_ascii=False)
        return f"event: {event_type}\ndata: {data}\n\n"

    def _publish(self, asset_id: str, event: SseEvent) -> None:
        with self._lock:
            buf = self._history.setdefault(asset_id, deque(maxlen=self._max_history))
            buf.append(event)
            queues = list(self._subscribers.get(asset_id, ()))

        for sub_q in queues:
            try:
                sub_q.put_nowait(event)
            except queue.Full:
                try:
                    sub_q.get_nowait()
                    sub_q.put_nowait(event)
                except queue.Empty:
                    pass

    def publish_log(self, asset_id: str, line: str) -> None:
        event = SseEvent(
            event_type="log",
            payload={
                "asset_id": asset_id,
                "line": line,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )
        self._publish(asset_id, event)

    def publish_status(
        self,
        asset_id: str,
        status: str,
        detail: Optional[str] = None,
    ) -> None:
        payload: dict[str, Any] = {
            "asset_id": asset_id,
            "status": status,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if detail is not None:
            payload["detail"] = detail
        self._publish(asset_id, SseEvent(event_type="status", payload=payload))

    def get_history(self, asset_id: str) -> list[SseEvent]:
        with self._lock:
            return list(self._history.get(asset_id, ()))

    def get_log_lines(self, asset_id: str) -> list[str]:
        return [
            str(ev.payload.get("line", ""))
            for ev in self.get_history(asset_id)
            if ev.event_type == "log"
        ]

    def subscribe(
        self,
        asset_id: str,
        maxsize: int = 256,
    ) -> tuple[queue.Queue[SseEvent], Callable[[], None]]:
        """註冊新訂閱者，回傳獨立 Queue 與取消訂閱函式。"""
        sub_q: queue.Queue[SseEvent] = queue.Queue(maxsize=maxsize)
        with self._lock:
            self._subscribers.setdefault(asset_id, []).append(sub_q)

        def _unsubscribe() -> None:
            with self._lock:
                subs = self._subscribers.get(asset_id)
                if subs and sub_q in subs:
                    subs.remove(sub_q)
                    if not subs:
                        self._subscribers.pop(asset_id, None)

        return sub_q, _unsubscribe
