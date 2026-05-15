from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

TraceStage = Literal["OBSERVE", "RESOLVE", "EXECUTE", "VERIFY", "RECOVER"]


@dataclass
class TraceEvent:
    seq: int
    stage: TraceStage
    name: str
    detail: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)
    ts: str = ""

    def __post_init__(self) -> None:
        if not self.ts:
            self.ts = datetime.now(timezone.utc).isoformat()


class BrowserTraceLogger:
    """In-memory trace buffer for browser-agent stages (dashboard/replay reads this shape)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: list[TraceEvent] = []
        self._seq = 0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._seq = 0

    def append(
        self,
        *,
        stage: TraceStage,
        name: str,
        detail: str = "",
        evidence: dict[str, Any] | None = None,
    ) -> TraceEvent:
        with self._lock:
            self._seq += 1
            event = TraceEvent(
                seq=self._seq,
                stage=stage,
                name=name,
                detail=detail,
                evidence=dict(evidence or {}),
            )
            self._events.append(event)
            return event

    def events(self) -> list[TraceEvent]:
        with self._lock:
            return list(self._events)

    def to_serializable(self) -> list[dict[str, Any]]:
        return [asdict(e) for e in self.events()]


_GLOBAL_TRACE = BrowserTraceLogger()


def default_browser_trace_logger() -> BrowserTraceLogger:
    return _GLOBAL_TRACE
